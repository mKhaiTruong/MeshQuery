"""ExampleRetriever tests with a fake embedder (no API calls)."""

import json
from pathlib import Path

import pytest
import yaml

from src.agents.example_retriever import (
    ExampleRetriever,
    PlannerExample,
    format_examples,
    load_examples,
    select_diverse,
)
from src.agents.planner import PlannerAnalysis, PlannerTicket, _validate_analysis
from src.services.llm_cache import LLMCacheMissError

TICKET_SEMANTICS = Path(__file__).resolve().parents[2] / "eval" / "datasets" / "ticket_semantics.yaml"

# Each axis counts one keyword, so questions sharing keywords get close vectors.
_AXES = ("roas", "tuần", "facebook", "doanh thu")


class FakeEmbedder:
    """Keyword-count embedder that records every call."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [[float(text.casefold().count(axis)) for axis in _AXES] for text in texts]


def _example(id_: str, question: str, grain: str | None = None) -> PlannerExample:
    return PlannerExample(id=id_, question=question, grain=grain, output='{"status":"ready"}')


BANK = (
    _example("roas", "Chênh ROAS tháng 10/2026"),
    _example("week", "So sánh doanh thu tuần 1 với tuần 2", grain="week"),
    _example("facebook", "Chi phí Facebook tháng 5"),
)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # Exact keyword match first; zero-similarity ties keep bank order.
        ("Doanh thu tuần 3 so với tuần 4", ["week", "roas", "facebook"]),
        ("Facebook tháng 6", ["facebook", "roas", "week"]),
        # ROAS + Facebook: both partial matches beat the unrelated weekly example.
        ("ROAS Facebook tháng 7", ["roas", "facebook", "week"]),
    ],
)
async def test_search_ranks_closest_question_first(question, expected):
    retriever = ExampleRetriever(BANK, FakeEmbedder())

    result = await retriever.search(question, k=3)

    assert [example.id for example in result] == expected


async def test_search_limits_results_to_k():
    retriever = ExampleRetriever(BANK, FakeEmbedder())

    assert len(await retriever.search("ROAS Facebook", k=2)) == 2
    assert len(await retriever.search("ROAS Facebook", k=10)) == len(BANK)
    assert await retriever.search("ROAS Facebook", k=0) == []


async def test_bank_embedded_once_across_searches():
    embed = FakeEmbedder()
    retriever = ExampleRetriever(BANK, embed)

    for question in ("ROAS", "tuần", "Facebook"):
        await retriever.search(question)

    bank_calls = [call for call in embed.calls if len(call) == len(BANK)]
    assert len(bank_calls) == 1
    assert len(embed.calls) == 1 + 3  # one bank embedding + one per query


def test_format_matches_prompt_style():
    text = format_examples([BANK[0], BANK[1]])

    first, second = text.split("\n\n")
    assert first == 'Ví dụ Ticket `{"question":"Chênh ROAS tháng 10/2026"}`:\n`{"status":"ready"}`'
    assert second.startswith('Ví dụ Ticket `{"question":"So sánh doanh thu tuần 1 với tuần 2","grain":"week"}`:\n')


def test_load_examples_reads_bank():
    examples = {example.id: example for example in load_examples()}

    assert len(examples) >= 24
    assert examples["AR02_04"].grain == "week"
    assert examples["AR02_01"].grain is None
    assert json.loads(examples["AR02_01"].output)["status"] == "ready"


def test_bank_only_uses_ar02_development_split():
    # AR02 rule: few-shot examples must never leak held-out cases into the prompt.
    cases = yaml.safe_load(TICKET_SEMANTICS.read_text(encoding="utf-8"))["cases"]
    development = {case["id"] for case in cases if case["split"] == "development"}
    dataset_questions = {case["ticket"]["question"].casefold() for case in cases}

    examples = load_examples()
    ids = [example.id for example in examples]
    assert len(ids) == len(set(ids))
    ar02_ids = {id_ for id_ in ids if id_.startswith("AR02_")}
    assert ar02_ids <= development, sorted(ar02_ids - development)
    # Every other entry is a synthetic SYN_* case whose question is not copied from AR02.
    synthetic = [example for example in examples if example.id not in ar02_ids]
    assert all(example.id.startswith("SYN_") for example in synthetic), [example.id for example in synthetic]
    copied = [example.id for example in synthetic if example.question.casefold() in dataset_questions]
    assert not copied, copied


@pytest.mark.parametrize("example", load_examples(), ids=lambda example: example.id)
def test_example_output_survives_planner_validation(example):
    # A few-shot answer the validator would rewrite teaches the LLM a plan the Planner never returns.
    expected = json.loads(example.output)

    result = _validate_analysis(
        PlannerAnalysis.model_validate_json(example.output),
        PlannerTicket(question=example.question, grain=example.grain, period_hint=example.period_hint),
    )

    assert result.status == expected["status"]
    if expected["status"] == "ready":
        assert result.intent == expected["intent"]
        assert result.metrics == expected["metrics"]
        assert result.metric_scope == expected.get("metric_scope")
        filters = result.filters.model_dump(mode="json", exclude_none=True)
        assert filters == {key: value for key, value in expected["filters"].items() if value is not None}


def _grouped(id_: str, intent: str | None, status: str) -> PlannerExample:
    output = json.dumps({"status": status, "intent": intent})
    return PlannerExample(id=id_, question=id_, grain=None, output=output)


# Ranked by similarity: three UC03 first, then one compare and one unsupported.
RANKED = (
    _grouped("gap1", "UC03", "ready"),
    _grouped("gap2", "UC03", "ready"),
    _grouped("gap3", "UC03", "ready"),
    _grouped("cmp1", "compare_period", "ready"),
    _grouped("uns1", None, "unsupported"),
)


def test_group_reads_intent_and_status_from_output():
    assert RANKED[0].group == ("UC03", "ready")
    assert RANKED[4].group == (None, "unsupported")


def test_select_diverse_caps_each_group_and_keeps_rank_order():
    chosen = select_diverse(RANKED, k=4, max_per_group=2)

    # gap3 is the 3rd UC03 and is skipped; lower-ranked groups fill the slots in order.
    assert [example.id for example in chosen] == ["gap1", "gap2", "cmp1", "uns1"]


@pytest.mark.parametrize("cap", [0, -1])
def test_select_diverse_without_cap_is_plain_top_k(cap):
    assert [example.id for example in select_diverse(RANKED, k=3, max_per_group=cap)] == ["gap1", "gap2", "gap3"]


def test_select_diverse_is_strict_without_backfill():
    only_uc03 = RANKED[:3]

    assert [example.id for example in select_diverse(only_uc03, k=4, max_per_group=2)] == ["gap1", "gap2"]


@pytest.mark.parametrize("k", [0, -2])
def test_select_diverse_non_positive_k_returns_nothing(k):
    assert select_diverse(RANKED, k=k, max_per_group=2) == []


async def test_search_applies_group_cap():
    # Every BANK output is {"status":"ready"}: one group, so a cap of 1 keeps only the closest.
    retriever = ExampleRetriever(BANK, FakeEmbedder())

    result = await retriever.search("Doanh thu tuần 3 so với tuần 4", k=3, max_per_group=1)

    assert [example.id for example in result] == ["week"]


def test_ticket_json_includes_period_hint_only_when_set():
    with_hint = PlannerExample(id="h", question="Q", grain=None, output="{}", period_hint="2026-04")

    assert with_hint.ticket_json() == '{"question":"Q","period_hint":"2026-04"}'
    assert BANK[0].ticket_json() == '{"question":"Chênh ROAS tháng 10/2026"}'


def test_format_does_not_render_note():
    # Notes document the bank only; rendered notes did not stop status copying.
    noted = PlannerExample(id="n", question="Q", grain=None, output='{"status":"unsupported"}', note="Metric không có trong catalog.")

    assert format_examples([noted]) == 'Ví dụ Ticket `{"question":"Q"}`:\n`{"status":"unsupported"}`'


def test_load_examples_reads_period_hint_and_note():
    examples = {example.id: example for example in load_examples()}

    assert examples["SYN_21"].period_hint == "2026-04"
    assert examples["AR02_42"].note
    assert examples["AR02_01"].period_hint is None and examples["AR02_01"].note is None


def test_every_non_ready_example_explains_its_rule():
    # A non-ready answer without its rule teaches the LLM to copy the status by wording alone.
    missing = [
        example.id for example in load_examples()
        if json.loads(example.output)["status"] != "ready" and not example.note
    ]

    assert not missing, missing


# Ranked: a non-ready example first, then ready ones mixed with another non-ready one.
MIXED = (
    _grouped("uns_top", None, "unsupported"),
    _grouped("gap1", "UC03", "ready"),
    _grouped("clar", None, "needs_clarification"),
    _grouped("cmp1", "compare_period", "ready"),
    _grouped("gap2", "UC03", "ready"),
)


def test_non_ready_example_kept_only_at_rank_one():
    chosen = select_diverse(MIXED, k=4, max_per_group=2, non_ready_top_only=True)

    # uns_top ranks first and stays; clar (rank 3) is dropped and gap2 takes its slot.
    assert [example.id for example in chosen] == ["uns_top", "gap1", "cmp1", "gap2"]


def test_non_ready_below_top_dropped_when_ready_ranks_first():
    chosen = select_diverse(MIXED[1:], k=4, max_per_group=2, non_ready_top_only=True)

    assert [example.id for example in chosen] == ["gap1", "cmp1", "gap2"]  # strict: no backfill


def test_non_ready_rule_off_keeps_rank_order():
    chosen = select_diverse(MIXED, k=4, max_per_group=2)

    assert [example.id for example in chosen] == ["uns_top", "gap1", "clar", "cmp1"]


async def test_search_applies_non_ready_rule():
    bank = (
        PlannerExample(id="ready_week", question="tuần tuần", grain=None, output='{"status":"ready","intent":"compare_period"}'),
        PlannerExample(id="uns_week", question="tuần", grain=None, output='{"status":"unsupported"}'),
    )
    retriever = ExampleRetriever(bank, FakeEmbedder())

    assert [e.id for e in await retriever.search("tuần 3", k=2, non_ready_top_only=True)] == ["ready_week"]
    assert [e.id for e in await retriever.search("tuần 3", k=2)] == ["ready_week", "uns_week"]


async def test_without_leaves_out_ids_and_reuses_bank_embedding():
    embed = FakeEmbedder()
    retriever = ExampleRetriever(BANK, embed)

    loo = await retriever.without({"week", "unknown_id"})
    result = await loo.search("Doanh thu tuần 3 so với tuần 4", k=3)

    assert [example.id for example in result] == ["roas", "facebook"]  # "week" left out, order kept
    assert sum(len(call) == len(BANK) for call in embed.calls) == 1  # bank embedded once, by the parent
    assert [example.id for example in await retriever.search("tuần", k=1)] == ["week"]  # parent unchanged


def test_bank_ids_unique_and_syn_qm_outputs_parse():
    """Kiểm tra id trong bank không trùng và 15 ví dụ SYN_QM_* parse được thành PlannerAnalysis query_metric."""
    examples = load_examples()
    ids = [example.id for example in examples]
    assert len(ids) == len(set(ids))

    syn_qm = [example for example in examples if example.id.startswith("SYN_QM_")]
    assert [example.id for example in syn_qm] == [f"SYN_QM_{index:02d}" for index in range(1, 16)]
    for example in syn_qm:
        analysis = PlannerAnalysis.model_validate_json(example.output)
        assert (analysis.status, analysis.intent) == ("ready", "query_metric"), example.id


async def test_warm_embeds_bank_once_and_search_reuses_it():
    """Kiểm tra warm() embed bank đúng 1 lần; search sau đó chỉ embed câu hỏi, không embed lại bank."""
    embed = FakeEmbedder()
    retriever = ExampleRetriever(BANK, embed)

    await retriever.warm()
    assert embed.calls == [[example.question for example in BANK]]

    await retriever.search("ROAS")
    assert embed.calls[1:] == [["ROAS"]]


class FailingEmbedder(FakeEmbedder):
    """Embedder that records the call, then fails like a provider outage."""

    async def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        raise RuntimeError("embedding provider down")


async def test_warm_example_bank_skips_embedder_when_rag_off(monkeypatch):
    """Kiểm tra PLANNER_RAG_EXAMPLES tắt → warm_example_bank không gọi embedder."""
    from src.agents import planner

    embed = FakeEmbedder()
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")
    monkeypatch.setattr(planner, "_default_retriever", lambda: ExampleRetriever(BANK, embed))

    await planner.warm_example_bank()

    assert embed.calls == []


async def test_warm_example_bank_logs_and_swallows_embedder_error(monkeypatch, caplog):
    """Kiểm tra embedder ném lỗi lúc warm → chỉ log planner_rag_warm_failed, startup không bị raise."""
    from src.agents import planner

    embed = FailingEmbedder()
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    monkeypatch.setattr(planner, "_default_retriever", lambda: ExampleRetriever(BANK, embed))

    with caplog.at_level("WARNING", logger="ai20k.planner"):
        await planner.warm_example_bank()

    assert len(embed.calls) == 1  # đã thử embed thật, rồi nuốt lỗi
    assert "planner_rag_warm_failed" in caplog.messages


def test_default_embedder_follows_llm_base_url_and_model_env(monkeypatch):
    """OpenRouter etc.: the embedder uses LLM_BASE_URL and EMBEDDING_MODEL like the chat model."""
    from types import SimpleNamespace

    from src.agents import example_retriever

    captured = {}

    class FakeEmbeddings:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def aembed_documents(self, texts):
            return [[0.0] for _ in texts]

    settings = SimpleNamespace(openai_api_key="k", openrouter_api_key="or", llm_base_url="https://openrouter.ai/api/v1")
    monkeypatch.setattr(example_retriever, "get_settings", lambda: settings)
    monkeypatch.setattr(example_retriever, "OpenAIEmbeddings", FakeEmbeddings)
    monkeypatch.setenv("EMBEDDING_MODEL", "openai/text-embedding-3-small")
    example_retriever.default_embedder()
    assert captured["base_url"] == "https://openrouter.ai/api/v1"
    assert captured["model"] == "openai/text-embedding-3-small"
    assert captured["check_embedding_ctx_length"] is False

    settings.llm_base_url = None
    monkeypatch.delenv("EMBEDDING_MODEL")
    example_retriever.default_embedder()
    assert captured["base_url"] is None
    assert captured["model"] == example_retriever.EMBEDDING_MODEL
    assert captured["check_embedding_ctx_length"] is True


async def test_default_embedder_checks_kill_switch_on_every_call(monkeypatch):
    """The retriever caches the embedder, so the kill switch must be checked per call, not only when built."""
    from types import SimpleNamespace

    from src.agents import example_retriever
    from src.services.llm import LLMKillSwitchError

    calls = []

    class FakeEmbeddings:
        def __init__(self, **kwargs):
            pass

        async def aembed_documents(self, texts):
            calls.append(texts)
            return [[0.0] for _ in texts]

    settings = SimpleNamespace(openai_api_key="k", openrouter_api_key="or", llm_base_url=None)
    monkeypatch.setattr(example_retriever, "get_settings", lambda: settings)
    monkeypatch.setattr(example_retriever, "OpenAIEmbeddings", FakeEmbeddings)
    embed = example_retriever.default_embedder()
    assert await embed(["a"]) == [[0.0]]
    monkeypatch.setenv("LLM_KILL_SWITCH", "1")
    with pytest.raises(LLMKillSwitchError):
        await embed(["b"])
    assert calls == [["a"]]


async def test_replay_mode_never_embeds_over_the_network(monkeypatch):
    """LLM_CACHE=replay hứa $0 và không gọi mạng: câu lạ từng vẫn gọi embedding thật (thấy 2026-12-25)."""
    from src.agents import example_retriever

    calls = []

    class FakeEmbeddings:
        def __init__(self, **kwargs):
            pass

        async def aembed_documents(self, texts):
            calls.append(texts)
            return [[1.0] for _ in texts]

    monkeypatch.setattr(example_retriever, "OpenAIEmbeddings", FakeEmbeddings)
    monkeypatch.setenv("PLANNER_RAG_EMBED_CACHE_DIR", "")
    monkeypatch.setenv("LLM_CACHE", "replay")
    embed = example_retriever.default_embedder()
    with pytest.raises(LLMCacheMissError):
        await embed(["câu chưa từng ghi"])
    assert calls == []
    monkeypatch.setenv("LLM_CACHE", "readwrite")
    assert await embed(["câu chưa từng ghi"]) == [[1.0]] and len(calls) == 1
