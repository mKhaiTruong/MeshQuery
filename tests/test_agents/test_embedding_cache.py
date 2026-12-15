"""EmbeddingCache tests: fake embedder counting calls, tmp_path disk cache (no API calls)."""

import asyncio
import sqlite3

import pytest

from src.agents.embedding_cache import EmbeddingCache, cache_key
from src.agents.example_retriever import ExampleRetriever, PlannerExample


class CountingEmbedder:
    """Returns ``[len(text), 1.0]`` per text and records every batch it is asked for."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[float(len(text)), 1.0] for text in texts]


BANK = (
    PlannerExample(id="a", question="ROAS tháng 10", grain=None, output='{"status":"ready"}'),
    PlannerExample(id="b", question="Doanh thu tuần 2", grain=None, output='{"status":"ready"}'),
)


def test_lru_hit_skips_second_call():
    fake = CountingEmbedder()
    embed = EmbeddingCache("m").wrap(fake)
    first = asyncio.run(embed(["x", "yy"]))
    second = asyncio.run(embed(["yy", "x"]))
    assert fake.calls == [["x", "yy"]]
    assert second == [first[1], first[0]]


def test_only_misses_go_to_network_deduplicated():
    fake = CountingEmbedder()
    embed = EmbeddingCache("m").wrap(fake)
    asyncio.run(embed(["x"]))
    asyncio.run(embed(["x", "new", "new"]))
    assert fake.calls == [["x"], ["new"]]


def test_lru_evicts_oldest():
    fake = CountingEmbedder()
    embed = EmbeddingCache("m", lru_size=1).wrap(fake)
    asyncio.run(embed(["a"]))
    asyncio.run(embed(["b"]))
    asyncio.run(embed(["a"]))
    assert fake.calls == [["a"], ["b"], ["a"]]


def test_disk_round_trip_bank_and_query_across_instances(tmp_path):
    first = CountingEmbedder()
    retriever = ExampleRetriever(BANK, EmbeddingCache("openai/emb", tmp_path).wrap(first))
    asyncio.run(retriever.search("ROAS tháng 11", k=1))
    assert len(first.calls) == 2  # bank + query
    assert (tmp_path / "openai_emb.sqlite").is_file()

    second = CountingEmbedder()
    again = ExampleRetriever(BANK, EmbeddingCache("openai/emb", tmp_path).wrap(second))
    assert [e.id for e in asyncio.run(again.search("ROAS tháng 11", k=1))] == [
        e.id for e in asyncio.run(retriever.search("ROAS tháng 11", k=1))
    ]
    assert second.calls == []  # bank and query both served from disk


def test_disk_key_includes_model(tmp_path):
    asyncio.run(EmbeddingCache("m1", tmp_path).wrap(CountingEmbedder())(["x"]))
    fake = CountingEmbedder()
    # Same directory, other model → other file and other key: never reuse another model's vectors.
    asyncio.run(EmbeddingCache("m2", tmp_path).wrap(fake)(["x"]))
    assert fake.calls == [["x"]]
    assert cache_key("m1", "x") != cache_key("m2", "x")


def test_corrupt_file_is_ignored(tmp_path, caplog):
    (tmp_path / "m.sqlite").write_bytes(b"this is not a sqlite database at all" * 100)
    fake = CountingEmbedder()
    cache = EmbeddingCache("m", tmp_path)
    with caplog.at_level("WARNING", logger="ai20k.embedding_cache"):
        assert asyncio.run(cache.wrap(fake)(["x"])) == [[1.0, 1.0]]
    assert fake.calls == [["x"]]
    assert cache.path is None  # disk layer off for this cache, LRU still works
    assert "embedding_cache_disk_disabled" in caplog.text


def test_bad_row_is_ignored(tmp_path):
    conn = sqlite3.connect(tmp_path / "m.sqlite")
    conn.execute("CREATE TABLE embeddings (key TEXT PRIMARY KEY, vector TEXT NOT NULL)")
    conn.execute("INSERT INTO embeddings VALUES (?, ?)", (cache_key("m", "x"), "{not json"))
    conn.commit()
    conn.close()
    fake = CountingEmbedder()
    assert asyncio.run(EmbeddingCache("m", tmp_path).wrap(fake)(["x"])) == [[1.0, 1.0]]
    assert fake.calls == [["x"]]


@pytest.mark.parametrize("cache_dir", [None, ""])
def test_no_dir_means_no_disk_io(tmp_path, monkeypatch, cache_dir):
    monkeypatch.chdir(tmp_path)

    def boom(*_args, **_kwargs):
        raise AssertionError("disk layer must stay off")

    monkeypatch.setattr(sqlite3, "connect", boom)
    cache = EmbeddingCache("m", cache_dir)
    assert cache.path is None
    asyncio.run(cache.wrap(CountingEmbedder())(["x"]))
    assert list(tmp_path.iterdir()) == []


def test_wrong_vector_count_raises():
    async def short(texts):
        return []

    with pytest.raises(ValueError):
        asyncio.run(EmbeddingCache("m").wrap(short)(["x"]))


def test_default_embedder_uses_flag_dir(tmp_path, monkeypatch):
    from src.agents import example_retriever

    monkeypatch.setenv("PLANNER_RAG_EMBED_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(example_retriever, "OpenAIEmbeddings", lambda **_kwargs: object())
    captured = {}
    real_init = EmbeddingCache.__init__

    def spy(self, model, cache_dir=None, lru_size=4096):
        captured["dir"] = cache_dir
        real_init(self, model, cache_dir, lru_size)

    monkeypatch.setattr(example_retriever.EmbeddingCache, "__init__", spy)
    example_retriever.default_embedder()
    assert captured["dir"] == str(tmp_path)
