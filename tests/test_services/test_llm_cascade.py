"""Test cascade router — model rẻ cho task rẻ, model mạnh cho task mạnh."""

import pytest

from src.config import get_settings
from src.services.llm import get_llm


@pytest.fixture(autouse=True)
def _fresh_settings(monkeypatch):
    """Mỗi test đọc lại Settings từ env — không dính cache của test khác."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("MODEL_CLASSIFY", "gpt-4o-mini")
    monkeypatch.setenv("MODEL_GENERATE", "gpt-4o")
    monkeypatch.setenv("MODEL_JUDGE", "gpt-4o-mini")
    # Rỗng tường minh (không delenv): delenv để pydantic đọc lại .env thật (có thể đang trỏ OpenRouter).
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_classify_uses_cheap_model():
    assert get_llm("classify").model_name == "gpt-4o-mini"


def test_generate_uses_strong_model():
    assert get_llm("generate").model_name == "gpt-4o"


def test_judge_uses_configured_model():
    assert get_llm("judge").model_name == "gpt-4o-mini"


def test_judge_same_model_as_generator_raises():
    get_settings.cache_clear()
    import os
    os.environ["MODEL_JUDGE"] = "gpt-4o"  # trùng MODEL_GENERATE
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="self-preference"):
        get_llm("judge")
    os.environ.pop("MODEL_JUDGE")


def test_classify_and_judge_run_at_low_temperature():
    settings = get_settings()
    settings.llm_temperature = 0.9  # generate có thể nóng
    assert get_llm("classify").temperature == 0.0
    assert get_llm("judge").temperature == 0.0
    assert get_llm("generate").temperature == 0.9


async def test_stub_planner_llm_drives_real_planner_without_network():
    """Kiểm tra stub cho Planner thật (analyze_ticket) ra UC03 ready, kỳ lấy từ câu hỏi; không cần API key."""
    from datetime import date

    from src.agents.planner import PlannerTicket, analyze_ticket
    from src.services.llm import stub_planner_llm

    run = await analyze_ticket(
        PlannerTicket(question="Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"),
        llm=stub_planner_llm(),
    )

    assert (run.analysis.status, run.analysis.intent, run.attempts) == ("ready", "UC03", 1)
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == (date(2026, 10, 1), date(2026, 11, 1))


async def test_stub_planner_llm_still_asks_when_period_missing():
    """Kiểm tra stub không bịa kỳ: câu thiếu kỳ vẫn ra needs_clarification như Planner thật."""
    from src.agents.planner import PlannerTicket, analyze_ticket
    from src.services.llm import stub_planner_llm

    run = await analyze_ticket(PlannerTicket(question="Campaign nào ROAS lệch?"), llm=stub_planner_llm())

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions


def test_default_base_url_is_openai(monkeypatch):
    """Không set LLM_BASE_URL → hành vi cũ, gọi api.openai.com."""
    for name in ("OPENAI_BASE_URL", "OPENAI_API_BASE"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    assert str(get_llm("classify").root_client.base_url).startswith("https://api.openai.com/")


@pytest.mark.parametrize("task", ["classify", "generate", "judge"])
def test_llm_base_url_routes_every_task_to_compatible_provider(monkeypatch, task):
    """LLM_BASE_URL đổi provider OpenAI-compatible (vd Groq) cho mọi task, không sửa code."""
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    get_settings.cache_clear()
    assert str(get_llm(task).root_client.base_url).startswith("https://api.groq.com/openai/v1")


def test_empty_llm_base_url_falls_back_to_openai(monkeypatch):
    """`LLM_BASE_URL=` (trống như .env.example) không được thành base_url rỗng."""
    monkeypatch.setenv("LLM_BASE_URL", "")
    for name in ("OPENAI_BASE_URL", "OPENAI_API_BASE"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    assert str(get_llm("generate").root_client.base_url).startswith("https://api.openai.com/")


def test_openrouter_pins_openai_models_to_openai(monkeypatch):
    """OpenRouter: openai/* chỉ chạy trên server OpenAI, không fallback → so được với baseline gọi thẳng OpenAI."""
    monkeypatch.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("MODEL_CLASSIFY", "openai/gpt-4o-mini")
    get_settings.cache_clear()
    llm = get_llm("classify", model="openai/gpt-4.1-mini")
    assert llm.model_name == "openai/gpt-4.1-mini"
    assert llm.extra_body == {"provider": {"only": ["openai"], "allow_fallbacks": False}}
    assert get_llm("classify").extra_body == {"provider": {"only": ["openai"], "allow_fallbacks": False}}


@pytest.mark.parametrize(
    ("base_url", "model"),
    [("", "gpt-4o-mini"), ("https://api.groq.com/openai/v1", "openai/gpt-4o-mini"),
     ("https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct")],
)
def test_no_provider_routing_outside_openrouter_openai(monkeypatch, base_url, model):
    monkeypatch.setenv("LLM_BASE_URL", base_url)
    get_settings.cache_clear()
    assert get_llm("classify", model=model).extra_body is None


def test_act_eval_prices_openrouter_model_names():
    from src.services.llm_cost import price_of

    assert price_of("openai/gpt-4o-mini") == price_of("gpt-4o-mini-2024-07-18") == (0.15, 0.075, 0.60)
    assert price_of("openai/gpt-4.1-mini") == (0.40, 0.10, 1.60)


@pytest.mark.parametrize(
    ("base_url", "openrouter_key", "expected"),
    [("https://openrouter.ai/api/v1", "sk-or-x", "sk-or-x"),   # OpenRouter → key riêng
     ("https://openrouter.ai/api/v1", "", "sk-test"),           # chưa có key riêng → key chung
     ("", "sk-or-x", "sk-test")],                               # gọi thẳng OpenAI → key OpenAI
)
def test_llm_api_key_picks_key_for_endpoint(monkeypatch, base_url, openrouter_key, expected):
    monkeypatch.setenv("LLM_BASE_URL", base_url)
    monkeypatch.setenv("OPENROUTER_API_KEY", openrouter_key)
    get_settings.cache_clear()
    assert get_llm("classify").openai_api_key.get_secret_value() == expected


def test_openrouter_bare_model_names_get_openai_prefix_and_pinning(monkeypatch):
    """Lỗi thật 2026-12-15: tên trần từ cờ (gpt-4.1-mini) đi OpenRouter mà không bị ép provider OpenAI."""
    monkeypatch.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
    get_settings.cache_clear()
    llm = get_llm("classify", model="gpt-4.1-mini")
    assert llm.model_name == "openai/gpt-4.1-mini"
    assert llm.extra_body == {"provider": {"only": ["openai"], "allow_fallbacks": False}}
    assert get_llm("classify").model_name == "openai/gpt-4o-mini"


def test_bare_model_names_untouched_without_openrouter():
    assert get_llm("classify", model="gpt-4.1-mini").model_name == "gpt-4.1-mini"
