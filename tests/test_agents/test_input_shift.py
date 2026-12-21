"""Tín hiệu lệch phân phối: vùng điểm top-1, retriever báo điểm cao nhất, ghi monitor không bao giờ làm hỏng request."""

import pytest

from src.agents import input_shift
from src.agents.example_retriever import ExampleRetriever, PlannerExample
from src.services.pipeline_monitor import MONITOR


@pytest.fixture(autouse=True)
def _monitor():
    MONITOR.reset()
    yield
    MONITOR.reset()


@pytest.mark.parametrize(("score", "zone"), [(0.0, "low"), (0.449, "low"), (0.45, "mid"), (0.599, "mid"),
                                             (0.6, "high"), (1.0, "high")])
def test_bucket_edges(score, zone):
    assert input_shift.bucket(score) == zone


def test_record_counts_zone():
    input_shift.record(0.2)
    input_shift.record(0.7)
    input_shift.record(0.8)
    assert MONITOR.snapshot()[input_shift.STAGE] == {"low": 1, "high": 2}


def test_record_never_raises(monkeypatch, caplog):
    def boom(*_args):
        raise RuntimeError("monitor down")

    monkeypatch.setattr(input_shift.MONITOR, "record", boom)
    input_shift.record(0.5)  # không ném
    assert "input_shift_record_failed" in caplog.text


async def test_retriever_reports_best_cosine():
    bank = [PlannerExample("a", "a", None, "{}"), PlannerExample("b", "b", None, "{}")]
    vectors = {"a": [1.0, 0.0], "b": [0.6, 0.8], "q": [0.0, 1.0]}

    async def embed(texts):
        return [vectors[t] for t in texts]

    seen = []
    found = await ExampleRetriever(bank, embed).search("q", k=1, on_top_score=seen.append)
    assert [e.id for e in found] == ["b"]
    assert seen == [pytest.approx(0.8)]
