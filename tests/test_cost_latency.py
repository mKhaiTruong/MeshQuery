import json

import httpx
import pytest
from openai import AsyncOpenAI

from eval.cost_latency import (
    attempt_cost,
    cost_markdown,
    distribution,
    load_pricing,
    measure_case,
    measure_suite,
    response_usage,
    span,
    summarize_cost,
)

PRICING = {"models": {"fixture-chat": {"rates": {"input": 2, "cached_input": 0.5, "output": 8}},
                      "fixture-embed": {"rates": {"embedding": 1}}}}


def event(stage="intent_classifier", *, retry=0, cached=20, status=200):
    embedding = stage == "embedding"
    usage = response_usage({
        "usage": {"prompt_tokens": 100, "completion_tokens": 10,
                  "prompt_tokens_details": {"cached_tokens": cached}, "total_tokens": 100 if embedding else 110}
    }, embedding)
    return {"stage": stage, "duration_ms": 5, "sdk_retry": retry, "status": status, "failure": None,
            "endpoint": "embeddings" if embedding else "completions",
            "model": "fixture-embed" if embedding else "fixture-chat", "usage": usage}


def row(verdict, events):
    return {"verdict": verdict, "latency_ms": 30, "telemetry": {
        "requests": [{"stage": "create_ticket", "duration_ms": 20}],
        "spans": [{"stage": "planner", "duration_ms": 15}, {"stage": "intent_classifier", "duration_ms": 10}],
        "provider_attempts": events,
    }}


def test_cached_retry_failed_and_embedding_cost():
    failed = event(status=500)
    retried = event(retry=1, cached=0)
    embedding = event("embedding")
    failed_usage_cost = (80 * 2 + 20 * 0.5 + 10 * 8) / 1e6
    assert sum(attempt_cost(failed, PRICING).values()) == pytest.approx(failed_usage_cost)
    report = summarize_cost([row("ERROR", [failed]), row("PASS", [retried, embedding])], PRICING)
    assert report["provider"]["tokens"] == {"input": 200, "output": 20, "cached_input": 20, "embedding": 100, "total": 320}
    assert report["provider"]["cost_usd_complete"] == pytest.approx(.00063)
    assert report["average_cost_usd_per_case"] == pytest.approx(.000315)
    assert report["average_cost_usd_per_successful_case"] == pytest.approx(.00038)
    assert report["total_cost_usd_per_pass"] == pytest.approx(.00063)
    assert report["reliability"]["retry"]["hits"] == report["reliability"]["infrastructure_error"]["hits"] == 1
    assert report["automated_api_latency_per_case"]["mean_ms"] == 20
    assert report["stages"]["planner"]["latency"]["mean_ms"] == 15


def test_missing_usage_does_not_produce_complete_cost():
    assert attempt_cost(event(cached=None), PRICING) is None
    missing = {**event("business_insight_generation"), "usage": response_usage({})}
    report = summarize_cost([row("FAIL", [event(), missing])], PRICING)
    assert report["provider"]["cost_usd_complete"] is None
    assert report["provider"]["cost_usd_observed"] == pytest.approx(.00025)
    assert report["average_tokens_per_case"] is None
    assert report["stages"]["business_insight_generation"]["provider"]["tokens"]["total"] is None


def test_distributions_and_markdown():
    assert distribution([10, 20, 30]) == {
        "count": 3, "mean_ms": 20, "min_ms": 10, "max_ms": 30, "p50_ms": 20, "p95_ms": 29,
    }
    assert distribution([])["p95_ms"] is None
    report = {"git_commit": "abc", "models": {}, "mode": "mock", "dataset_sha256": "sha",
              "pricing_configuration": None, "cost_latency": summarize_cost([row("PASS", [])])}
    markdown = cost_markdown(report)
    assert "Cost & Latency" in markdown and "business_insight_generation" in markdown and "abc" in markdown


def test_pricing_requires_source_date_and_known_units(tmp_path):
    config = tmp_path / "pricing.json"
    payload = {"currency": "USD", "unit": "per_million_tokens", "models": {
        "fixture-chat": {"rates": {"input": 1, "output": 2}, "source": "https://example.invalid/prices",
                         "effective_on": "2026-12-12"},
    }}
    config.write_text(json.dumps(payload))
    assert load_pricing(config) == payload
    payload["models"]["fixture-chat"]["rates"]["cached_input"] = -1
    config.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        load_pricing(config)


@pytest.mark.asyncio
async def test_actual_sdk_usage_and_retries_without_network():
    calls = 0

    def respond(_):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(500, json={"error": {"message": "retry fixture"}})
        return httpx.Response(200, json={"id": "fixture", "object": "chat.completion", "created": 0,
                                        "model": "fixture-chat", "choices": [], "usage": {
                                            "prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110,
                                            "prompt_tokens_details": {"cached_tokens": 20},
                                        }})

    @measure_case
    async def one():
        async with AsyncOpenAI(api_key="test", max_retries=1,
                               http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond))) as client:
            with span("business_insight_generation"):
                await client.chat.completions.with_raw_response.create(model="fixture-chat", messages=[])
        return {"verdict": "PASS", "latency_ms": 0}

    @measure_suite
    async def suite(cases, mode):
        return {"cases": [await one()]}

    result = await suite([], "live")
    events = result["cases"][0]["telemetry"]["provider_attempts"]
    assert [event["sdk_retry"] for event in events] == [0, 1]
    assert [event["status"] for event in events] == [500, 200]
    assert events[1]["usage"]["cached_input"] == 20
    assert {event["stage"] for event in events} == {"business_insight_generation"}


@pytest.mark.asyncio
async def test_report_regeneration_has_own_timing_and_no_mock_tokens():
    from eval.run_backend_e2e import load_dataset, run_suite

    cases, _ = load_dataset()
    result = await run_suite([{**cases[0], "report_regeneration": True}], "mock", 1, 15)
    row_result = result["cases"][0]
    assert row_result["verdict"] == "PASS"
    metrics = summarize_cost([row_result])
    assert metrics["stages"]["report_regeneration"]["latency"]["count"] == 1
    assert metrics["stages"]["business_insight_generation"]["latency"]["count"] == 1
    assert metrics["provider"]["attempts"] == 0
