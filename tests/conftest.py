"""Shared fixtures — mock LLM qua injection, KHÔNG gọi API thật.

Vì sao tồn tại: graph v2 nhận reason_fn/generate_fn injectable nên test
không cần monkeypatch ChatOpenAI — mock đúng tầng (tại seam), phần graph
được test thật 100%.
"""

from datetime import date
from types import MappingProxyType
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.memory import MemorySaver

from src.agents.graph import build_graph
from src.models.schemas import AgentDecision, FinalAnswer


class ScriptedReasoner:
    """Reason giả định — phát lần lượt các decision cho sẵn, đếm số lần gọi."""

    def __init__(self, decisions: list[AgentDecision]):
        self.decisions = list(decisions)
        self.calls = 0

    async def __call__(self, state) -> AgentDecision:
        self.calls += 1
        if not self.decisions:
            raise AssertionError("ScriptedReasoner hết decision — graph loop nhiều hơn dự kiến")
        return self.decisions.pop(0)


class AlwaysToolReasoner:
    """Luôn đòi gọi tool — dùng test escape hatch max_iterations."""

    def __init__(self):
        self.calls = 0

    async def __call__(self, state) -> AgentDecision:
        self.calls += 1
        return AgentDecision(
            thought=f"vòng {self.calls}: vẫn cần thêm dữ kiện",
            action="tool",
            tool_name="search_knowledge",
            tool_args={"query": state.get("query", "")},
            enough_data=False,
        )


async def fake_generate(state, partial: bool = False) -> FinalAnswer:
    """Generate giả định — gói tool trace + human decisions vào câu trả lời."""
    trace = state.get("tool_trace", [])
    outputs = "; ".join(f"{t['tool']}={t['output']}" for t in trace) or "no-tools"
    humans = "; ".join(f"human:{h['decision']}" for h in state.get("human_decisions", [])) or "human:none"
    return FinalAnswer(
        answer=f"FAKE ANSWER for {state.get('query', '')!r}. tools: {outputs}. {humans}.",
        confidence=0.9,
        used_tools=[t["tool"] for t in trace],
    )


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


@pytest_asyncio.fixture
def mock_llm():
    """Mock LLM to avoid calling OpenAI during tests."""
    mock = AsyncMock()
    mock.ainvoke.return_value = AsyncMock(content="Mocked LLM response")
    return mock


def make_test_graph(reasoner, max_iterations: int = 8, checkpointer=None):
    """Build graph với LLM giả — helper dùng chung các test agent."""
    return build_graph(
        reason_fn=reasoner,
        generate_fn=fake_generate,
        max_iterations=max_iterations,
        checkpointer=checkpointer if checkpointer is not None else MemorySaver(),
    )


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
