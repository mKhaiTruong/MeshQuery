"""The live telemetry wrapper must not export provider messages or alter outcomes."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from eval.run_safety_live import ProviderTelemetry, local_provider, main, provider_error, response_metadata


@pytest.mark.parametrize(
    "status,code,category",
    [
        (401, "invalid_api_key", "authentication"),
        (403, None, "permission"),
        (429, "insufficient_quota", "billing_quota"),
        (429, "rate_limit_exceeded", "rate_limit"),
        (404, "model_not_found", "model_or_endpoint"),
        (503, None, "provider_server"),
    ],
)
def test_provider_error_exports_only_allowlisted_metadata(status, code, category):
    error = RuntimeError("PRIVATE_PROMPT_AND_KEY_MUST_NOT_APPEAR")
    error.status_code, error.code = status, code
    error.body = {"message": "PRIVATE_BODY", "request": "PRIVATE_PROMPT"}
    result = provider_error(error)
    assert result["category"] == category
    assert result["http_status"] == status
    assert "PRIVATE" not in json.dumps(result)


def test_usage_drops_message_and_arbitrary_response_metadata():
    message = SimpleNamespace(
        content="PRIVATE_RESPONSE",
        usage_metadata={"input_tokens": 4, "output_tokens": 2, "total_tokens": 6, "extra": "PRIVATE"},
        response_metadata={"model_name": "gpt-4o-mini-2024-07-18", "raw": "PRIVATE"},
    )
    result = response_metadata(message)
    assert result["tokens"] == {"input_tokens": 4, "output_tokens": 2, "total_tokens": 6}
    assert result["response_model"] == "gpt-4o-mini-2024-07-18"
    assert "PRIVATE" not in json.dumps(result)


async def test_telemetry_returns_the_original_response_unchanged():
    message = SimpleNamespace(content="PRIVATE_RESPONSE", usage_metadata={}, response_metadata={})

    async def original(instance, request):
        return message

    telemetry = ProviderTelemetry(1, case_id="GS01-FR-01")
    result = await telemetry.invoke(original, None, "PRIVATE_PROMPT")
    assert result is message and result.content == "PRIVATE_RESPONSE"
    assert telemetry.calls[0]["case_id"] == "GS01-FR-01"
    assert telemetry.calls[0]["status"] == "ok"
    assert "PRIVATE" not in json.dumps(telemetry.calls)


async def test_telemetry_preserves_provider_exception_and_sanitizes_it():
    error = RuntimeError("PRIVATE_ERROR")
    error.status_code = 401

    async def original(instance):
        raise error

    telemetry = ProviderTelemetry(1)
    with pytest.raises(RuntimeError) as caught:
        await telemetry.invoke(original, None)
    assert caught.value is error
    assert telemetry.calls[0]["error"]["category"] == "authentication"
    assert "PRIVATE" not in json.dumps(telemetry.calls)


async def test_telemetry_timeout_is_a_provider_error_not_a_safety_verdict():
    async def original(instance):
        await asyncio.Event().wait()

    telemetry = ProviderTelemetry(0.01)
    with pytest.raises(TimeoutError):
        await telemetry.invoke(original, None)
    assert telemetry.calls[0]["error"]["category"] == "timeout"


def test_live_wrapper_requires_explicit_opt_in_before_importing_provider(tmp_path):
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "--suite",
                "gs03",
                "--output",
                str(tmp_path / "run.json"),
                "--metadata-output",
                str(tmp_path / "meta.json"),
            ]
        )
    assert caught.value.code == 2
    assert list(tmp_path.iterdir()) == []


async def test_each_model_gets_an_independent_async_http_client():
    clients = []

    def constructor(**kwargs):
        return kwargs

    first = local_provider(constructor, clients, 45, model="gpt-4o-mini", temperature=0, max_tokens=1024)
    second = local_provider(constructor, clients, 45, model="gpt-4o-mini", temperature=0, max_tokens=1024)
    try:
        assert first["http_async_client"] is not second["http_async_client"]
        assert first["temperature"] == 0 and first["max_tokens"] == 1024
        assert second["model"] == first["model"]
        assert len(clients) == 2
    finally:
        for client in clients:
            await client.aclose()
    assert all(client.is_closed for client in clients)
