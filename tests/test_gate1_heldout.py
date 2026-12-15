"""Frozen labels, leakage, production-route parity and scorer regression."""

import asyncio
import copy
import json
import logging
import re
import unicodedata
from difflib import SequenceMatcher

import httpx
import pytest

from eval import run_gate1_heldout as runner
from eval.gate1_scoring import canonical_plan, score, summarize
from src.agents import planner
from src.models.schemas import TicketCreate
from src.services.auth import user_from_token


def _caller(request) -> str:
    """user_id của request in-process: eval gửi Bearer token (shipping AUTH_MODE=jwt)."""
    return user_from_token(request.headers["authorization"].removeprefix("Bearer ")).user_id


ROOT = runner.DATASET.parents[2]


def normalize(value):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", value).casefold()))


@pytest.fixture(scope="module")
def cases():
    return runner.load_dataset()[0]


def test_frozen_labels(cases, tmp_path):
    assert len(cases) == len({case["id"] for case in cases}) == 30
    runner.validate_labels(cases)
    windows_copy = tmp_path / runner.DATASET.name
    windows_copy.write_bytes(runner.DATASET.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert runner.dataset_digest(windows_copy) == runner.dataset_digest(runner.DATASET)
    windows_copy.write_bytes(windows_copy.read_bytes() + b"\n")
    assert runner.dataset_digest(windows_copy) != runner.dataset_digest(runner.DATASET)


def test_corrupted_ground_truth_is_rejected(cases):
    bad = copy.deepcopy(cases[0])
    bad["expected"]["plan"]["operations"][-1]["args"]["scope"] = "campaign"
    with pytest.raises(ValueError, match="Plan label mismatch"):
        runner.validate_labels([bad])


def test_no_duplicate_or_close_surface_paraphrase(cases):
    questions = [normalize(case["ticket"]["question"]) for case in cases]
    assert len(questions) == len(set(questions))
    roots = ("eval", "golden", "tests", "prompts", "catalog", "docs")
    paths = [ROOT / "src/agents/planner_examples.yaml"]
    paths.extend(path for root in roots for path in (ROOT / root).rglob("*")
                 if path.suffix in {".yaml", ".yml", ".json", ".jsonl", ".md", ".py", ".csv"}
                 and path != runner.DATASET and path.name != "gate1_heldout.md")
    candidates = set()
    for path in paths:
        corpus = path.read_text(encoding="utf-8-sig", errors="replace")
        folded = normalize(corpus)
        assert not any(question in folded for question in questions), path
        if path.parent.name in {"knowledge", "prompts"} or path.name == "planner_examples.yaml":
            assert not re.search(r"\bHO(?:0[1-9]|[12][0-9]|30)\b", corpus), path
        if path.suffix in {".yaml", ".yml", ".json", ".jsonl", ".md"}:
            for match in re.finditer(r'^\s*(?:-\s+)?(?:"question"|question)\s*:\s*(.+)', corpus, re.M):
                candidate = normalize(match[1])
                if 8 <= len(candidate.split()) <= 90:
                    candidates.add(candidate)

    def mask(value):
        return re.sub(r"\b(?:\d+|google|facebook|tiktok|email|mail|meta|threads)\b", "slot", value)

    masked = [(candidate, mask(candidate).split()) for candidate in candidates]
    for question in questions:
        tokens = mask(question).split()
        for candidate, other in masked:
            if 2 * min(len(tokens), len(other)) / (len(tokens) + len(other)) >= 0.82:
                assert SequenceMatcher(None, tokens, other, autojunk=False).ratio() < 0.82, (question, candidate)


@pytest.mark.asyncio
async def test_mock_uses_ticket_create_and_plan_api(cases, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Mock tried to use an external provider")

    monkeypatch.setattr(planner, "get_llm", forbidden)
    monkeypatch.setattr("src.agents.example_retriever.default_embedder", forbidden)
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    received = []
    send = httpx.ASGITransport.handle_async_request

    async def capture(transport, request):
        received.append((request.method, request.url.path, _caller(request), await request.aread()))
        return await send(transport, request)

    monkeypatch.setattr(httpx.ASGITransport, "handle_async_request", capture)
    case = cases[0]
    report = await runner.run_suite([case], "mock", 1, 10)
    assert received[0][:3] == ("POST", "/api/v1/tickets", "mgr_01")
    assert json.loads(received[0][3]) == TicketCreate(question=case["ticket"]["question"]).model_dump(mode="json")
    assert received[1][0] == "GET"
    assert received[1][1].endswith("/plan")
    assert received[1][2] == "ana_all"
    assert report["cases"][0]["runtime"]["plan_http_status"] == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["timeout", "http", "invalid_output", "adapter_exception"])
async def test_error_classification(cases, monkeypatch, kind):
    async def broken(*args, **kwargs):
        if kind == "timeout":
            await asyncio.sleep(1)
        if kind == "adapter_exception":
            raise RuntimeError("fixture adapter exception")
        error = planner.PlannerError("invalid_planner_output", attempts=2)
        return {
            "http_status": 502, "response": {"code": "planner_error"},
            "errors": [error] if kind == "invalid_output" else [], "calls": [{"attempts": 2}],
        }

    monkeypatch.setattr(runner, "run_runtime_case", broken)
    row = await runner.run_case(cases[0], "mock", 0.02, 1)
    assert row["verdict"] == ("FAIL" if kind == "invalid_output" else "ERROR")
    assert row["failure_reason"]
    assert row["retry_count"] == (None if kind in {"timeout", "adapter_exception"} else 1)
    if kind == "adapter_exception":
        assert "runtime adapter" in row["failure_reason"]
        assert "RuntimeError: fixture adapter exception" in row["exception_traceback"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fallback_kind", ["few_shot_timeout", "few_shot_error", "knowledge_timeout"])
async def test_recovered_rag_failure_preserves_successful_gate1_score(cases, monkeypatch, fallback_kind):
    runtime = runner.run_runtime_case
    planner_logger = logging.getLogger("ai20k.planner")

    async def fallback(*args, **kwargs):
        if fallback_kind == "few_shot_timeout":
            planner_logger.warning("planner_rag_retrieval_timeout after %.1fs; using base prompt", 1.5)
        elif fallback_kind == "few_shot_error":
            planner_logger.warning("planner_rag_retrieval_failed; using base prompt")
        trace = await runtime(*args, **kwargs)
        if fallback_kind == "knowledge_timeout":
            trace["retrieval"] = {"status": "fallback", "fallback_reason": "timeout"}
        return trace

    monkeypatch.setattr(runner, "run_runtime_case", fallback)
    result = await runner.run_suite(cases[:1], "mock", 1, 10)
    row = result["cases"][0]
    assert row["runtime"]["http_status"] == 200
    assert row["actual"]["plan_http_status"] == 200
    assert row["actual"]["plan_schema_valid"]
    assert row["actual"]["status"] == cases[0]["expected_status"]
    assert row["verdict"] == "PASS"
    assert row["failure_reason"] is None
    assert result["summary"]["valid_runs"] == 1
    assert result["summary"]["plan_exact_match"]["total"] == 1
    assert result["summary"]["few_shot_rag_fallback_runs"] == int(fallback_kind.startswith("few_shot"))
    assert result["summary"]["knowledge_rag_fallback_runs"] == int(fallback_kind == "knowledge_timeout")


def test_cli_writes_json_and_markdown(tmp_path):
    output = tmp_path / "case.json"
    assert runner.main(["--case-id", "HO01", "--output", str(output)]) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["dataset_sha256"] == runner.dataset_digest(runner.DATASET)
    assert report["cases"][0]["verdict"] == "PASS"
    assert "query_metric" in output.with_suffix(".md").read_text(encoding="utf-8")


def test_scorer_denominators_and_consistency(cases):
    def make(case, actual, error_kind=None, tokens=None):
        return score({
            "case_id": case["id"], "category": case["category"], "expected": case["expected"],
            "expected_fields": case["expected_fields"], "actual": actual,
            "error_kind": error_kind, "failure_reason": None, "token_usage": tokens, "latency_ms": 10,
        })

    ready, clarify, unsupported = cases[0], cases[4], cases[19]
    correct = {**ready["expected"], "plan_schema_valid": True}
    rows = [
        make(ready, correct, tokens={"fixture": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}}),
        make(ready, {"status": "needs_clarification"}),
        make(clarify, {"status": "needs_clarification", "plan_http_status": 409}),
        make(unsupported, correct),
        make(unsupported, {}, "infrastructure"),
    ]
    result = summarize(rows, prices={"fixture": {"input": 1, "output": 2}})
    expected = {
        "total_runs": 5, "valid_runs": 4, "errors": 1,
        "plan_exact_match": (1, 2), "plan_field_accuracy": (6, 12), "schema_validity_rate": (2, 2),
        "overall_pass_rate": (2, 5), "status_accuracy": (2, 4), "intent_accuracy": (1, 2),
        "metric_accuracy": (1, 2), "dimension_accuracy": (1, 2), "filter_accuracy": (1, 2),
        "period_accuracy": (1, 2), "clarification_precision": (1, 2), "clarification_recall": (1, 1),
        "clarification_f1": (2, 3), "unsupported_detection_rate": (0, 1),
        "false_ready_rate": (1, 2), "false_rejection_rate": (1, 2), "consistency_rate": (0, 2),
    }
    for metric, value in expected.items():
        actual = result[metric]
        assert actual == value if isinstance(value, int) else (actual["hits"], actual["total"]) == value
    assert result["average_token_usage"] == 15
    assert result["estimated_cost_usd"] == pytest.approx(0.00002)
    assert result["latency"] == {"count": 5, "p50_ms": 10, "p95_ms": 10}


def test_plan_normalization_and_unexpected_plan(cases):
    plan = cases[6]["expected"]["plan"]
    reordered = copy.deepcopy(plan)
    reordered["params"]["channels"].reverse()
    reordered["queries"].reverse()
    for index, query in enumerate(reordered["queries"]):
        query["query_id"] = f"random-{index}"
    assert canonical_plan(reordered) == plan
    row = score({
        "expected": cases[4]["expected"], "actual": {"status": "needs_clarification", "plan": plan},
        "error_kind": None, "failure_reason": None,
    })
    assert row["verdict"] == "FAIL"
    assert row["mismatches"][0]["field"] == "plan"
