"""Shared fixtures: no real API calls; LLMs are faked at the seam (monkeypatch get_llm / inject a stub)."""

from datetime import date
from types import MappingProxyType

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


@pytest.fixture(autouse=True)
def wide_data_coverage(request, monkeypatch):
    """Widen the Planner's data coverage to 2000-01 → 2100-12 unless the test is marked ``real_coverage``.

    Old tests use periods outside the seed months (7/2025, Q3/2026…) to check period /
    channel parsing, not coverage. Tests of the coverage rule opt into the catalog
    with ``@pytest.mark.real_coverage``.
    """
    if request.node.get_closest_marker("real_coverage"):
        return
    from src.agents import planner_periods
    from src.agents.query_registry import DataCoverage, Domain

    wide = MappingProxyType({domain: DataCoverage(date(2000, 1, 1), date(2100, 12, 1)) for domain in Domain})
    monkeypatch.setattr(planner_periods, "data_coverage", lambda: wide)  # the coverage rule lives here


@pytest_asyncio.fixture
async def client():
    """Async HTTP client for testing API endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


# Import cuối file để tránh circular import khi conftest được load sớm.
from src.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def flags_ignore_env_file(monkeypatch):
    """Flags read the real ``.env`` in dev (switches like PLANNER_CASCADE_MODEL); tests must not see it."""
    from src import flags

    monkeypatch.setattr(flags, "ENV_FILE", None)


@pytest.fixture(autouse=True)
def single_model_planner(monkeypatch):
    """Turn the Planner cascade off: tests mock one model and count its calls.

    Production default is on (``DEFAULT_CASCADE_MODEL``); tests/test_agents/test_planner_cascade.py
    sets ``PLANNER_CASCADE_MODEL`` itself.
    """
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "")


@pytest.fixture(autouse=True)
def junk_gate_off(monkeypatch):
    """Junk gate off in tests: its agent would read the real key from ``.env``.

    Production default is on; tests/test_agents/test_planner_junk_input.py turns it on with a fake agent.
    """
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "0")


@pytest.fixture(autouse=True)
def decision_model_off(monkeypatch):
    """One-pass decision model off: it would read the real key from ``.env`` and go to the network.

    Production default is on; tests/test_services/test_decisions.py turns it on with a fake endpoint.
    """
    monkeypatch.setenv("PLANNER_DECISION_MODEL", "")


@pytest.fixture(autouse=True)
def question_frames_off(monkeypatch):
    """Question-frame memory off: a reading remembered by one test must not answer the next one.

    Production default is on; tests/test_agents/test_question_frames.py turns it on with a fresh store.
    """
    monkeypatch.setenv("PLANNER_QUESTION_FRAMES", "0")


@pytest.fixture(autouse=True)
def planner_rag_off(monkeypatch):
    """Pin both Planner RAG layers off: tests stay offline ($0, no real embeddings, no 1.5 s few-shot timeout).

    Shipping default is ON (catalog/flags.yaml: default = shipping config = eval baseline). Tests that exercise
    RAG turn a layer on themselves with ``monkeypatch.setenv("PLANNER_RAG_ENABLED" / "PLANNER_RAG_EXAMPLES", "1")``.
    """
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "0")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")


@pytest.fixture(autouse=True)
def auth_mock_headers(monkeypatch):
    """Accept the X-Role / X-User headers most API tests send.

    Shipping default is ``AUTH_MODE=jwt`` (Bearer only); tests/test_api/test_auth.py sets ``jwt`` itself and
    checks that the headers are refused there.
    """
    monkeypatch.setenv("AUTH_MODE", "mock")
