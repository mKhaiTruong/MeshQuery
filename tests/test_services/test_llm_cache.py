"""Record / replay LLM cache: hits cost $0 and no network, replay never calls the model, repeats stay independent."""

import asyncio
from types import SimpleNamespace

import pytest
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from src.services import llm_cache
from src.services.llm import get_llm
from src.services.llm_cache import CACHE_SLOT, LLMCache, LLMCacheMissError, active_cache
from src.services.llm_cost import usage_usd


class CountingModel(BaseChatModel):
    """Stand-in for the provider: counts calls, answers with real-looking usage."""

    calls: int = 0
    temperature: float = 0.0

    @property
    def _llm_type(self) -> str:
        return "counting"

    @classmethod
    def is_lc_serializable(cls) -> bool:
        return True

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        message = AIMessage(
            content=f"answer#{self.calls}",
            usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110,
                            "input_token_details": {"cache_read": 80}},
            response_metadata={"model_name": "gpt-4o-mini"},
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.fixture(autouse=True)
def _fresh_stats():
    llm_cache.STATS.clear()
    yield
    llm_cache.STATS.clear()


def _model(tmp_path, mode="readwrite", **kw):
    return CountingModel(cache=LLMCache(tmp_path / "a.sqlite", mode), **kw)


def test_hit_is_free_and_skips_the_model(tmp_path):
    model = _model(tmp_path)
    first = model.invoke("Tháng 10/2026 chi phí?")
    with get_usage_metadata_callback() as usage:
        second = model.invoke("Tháng 10/2026 chi phí?")
    assert model.calls == 1
    assert second.content == first.content == "answer#1"
    assert second.response_metadata["llm_cache"] == "hit"
    assert usage_usd("gpt-4o-mini", usage.usage_metadata["gpt-4o-mini"]) == 0  # eval cost table / daily $ see $0
    assert dict(llm_cache.STATS) == {"miss": 1, "write": 1, "hit": 1}


def test_changed_prompt_or_params_pays_again(tmp_path):
    model = _model(tmp_path)
    model.invoke("câu A")
    model.invoke("câu B")
    hotter = CountingModel(cache=model.cache, temperature=0.7)
    hotter.invoke("câu A")
    assert model.calls == 2 and hotter.calls == 1


def test_each_repeat_slot_is_its_own_sample(tmp_path):
    model = _model(tmp_path)
    answers = []
    for slot in (0, 1, 0, 1):
        token = CACHE_SLOT.set(slot)
        try:
            answers.append(model.invoke("câu A").content)
        finally:
            CACHE_SLOT.reset(token)
    assert answers == ["answer#1", "answer#2", "answer#1", "answer#2"]


def test_replay_serves_recordings_and_refuses_misses(tmp_path):
    _model(tmp_path).invoke("đã ghi")
    replay = _model(tmp_path, mode="replay")  # new process reading the same file
    assert replay.invoke("đã ghi").content == "answer#1"
    with pytest.raises(LLMCacheMissError):
        replay.invoke("chưa ghi")
    assert replay.calls == 0
    assert llm_cache.STATS["miss"] == 2  # 1 while recording, 1 refused on replay


def test_async_path_uses_the_cache(tmp_path):
    model = _model(tmp_path)

    async def twice():
        return [(await model.ainvoke("câu A")).content for _ in range(2)]

    assert asyncio.run(twice()) == ["answer#1", "answer#1"]
    assert model.calls == 1


def test_active_cache_follows_the_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_CACHE", "")
    assert active_cache() is None
    assert get_llm("classify").cache is None

    monkeypatch.setenv("LLM_CACHE", "readwrite")
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path))
    cache = active_cache()
    assert isinstance(cache, LLMCache) and cache.path == tmp_path / "llm_answers.sqlite"
    assert active_cache() is cache
    assert get_llm("classify").cache is cache


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"LLM_CACHE": "record"}, "use one of"),
        ({"LLM_CACHE": "replay", "LLM_CACHE_DIR": ""}, "LLM_CACHE_DIR is empty"),
    ],
)
def test_bad_config_fails_loudly(monkeypatch, env, message):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=message):
        active_cache()


def test_never_in_production(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_CACHE", "readwrite")
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(llm_cache, "get_settings", lambda: SimpleNamespace(app_env="production"))
    with pytest.raises(ValueError, match="production"):
        active_cache()
