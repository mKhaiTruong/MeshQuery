"""Không bịa số: mọi con số trong insight phải là (làm tròn của) 1 giá trị trong verified claim catalog."""

import pytest

from eval.gr06_insights import CASES, replay_case
from eval.gr06_numbers.run import evaluate, summary
from src.models.schemas import InsightContent
from src.services.business_insights import insight_verdict
from src.services.insight_numbers import unverified_numbers
from src.services.verified_claim_catalog import build_verified_claim_catalog


@pytest.fixture(scope="module")
def catalog():
    intent, metrics, _ = CASES[0]  # query_metric: alpha 1,5tr / 56,6% chi phí, tổng 2,65tr
    plan, draft = replay_case(intent, metrics)
    return build_verified_claim_catalog(plan, draft.evidence)


@pytest.mark.parametrize("text", [
    "Alpha chiếm 56,6% chi phí.",
    "Alpha chiếm 57% chi phí.",
    "Alpha chiếm gần 60% chi phí.",  # từ ước lượng → nới 10%
    "Alpha chi 1,5 triệu đồng.",
    "Alpha chi 1.500.000 đ.",
    "Alpha chi 1.5 triệu.",  # dấu thập phân kiểu Anh
    "Alpha chi 1500k, gấp 15 lần delta.",
    "Tháng 10/2026, top 3 chiến dịch, 2026-10, quý 4, 3 chiến dịch.",  # không phải số liệu
    "Cần đối chiếu thêm với Sales.",
    "Alpha chi 1,5triệu.",  # số thật dính đơn vị vẫn khớp
])
def test_true_numbers_and_non_metrics_pass(catalog, text):
    assert unverified_numbers(text, catalog) == []


@pytest.mark.parametrize(("text", "bad"), [
    ("Alpha chiếm 80% chi phí.", ["80%"]),
    ("Alpha chi 2,5 triệu đồng.", ["2,5 triệu"]),
    ("Alpha chiếm 56,6% chi phí, tổng 3,2 triệu.", ["3,2 triệu"]),
    ("Alpha chiếm 50% chi phí.", ["50%"]),  # không có từ ước lượng → không nới
    ("Alpha chi 9triệu.", ["9triệu"]),  # số dính đơn vị không được coi là identifier
    ("Alpha chi 2tỷ, gấp 7lần delta.", ["2tỷ", "7lần"]),
])
def test_made_up_numbers_are_listed(catalog, text, bad):
    assert unverified_numbers(text, catalog) == bad


def test_verdict_unsupported_when_text_or_next_analysis_invents_a_number(catalog):
    ref = (catalog.claims[0].claim_id,)
    assert insight_verdict(InsightContent(text="Alpha chiếm 56,6% chi phí.", claim_refs=ref), catalog) == "uncertain"
    assert insight_verdict(InsightContent(text="Alpha chiếm 80% chi phí.", claim_refs=ref), catalog) == "unsupported"
    edited = InsightContent(text="Alpha dẫn đầu.", next_analysis="Xem vì sao tăng 300%.", claim_refs=ref)
    assert insight_verdict(edited, catalog) == "unsupported"


def test_trap_set_floor():
    """eval/gr06_numbers: baseline 0/21 bắt, 0/27 chặn nhầm → @2026-12-15 17/21, 0/27. Không được tụt."""
    rows = evaluate()
    new = summary(rows, "new")
    assert new["blocked"] == 0, [r["text"] for r in rows if r["new"] and not r["trap"]]
    assert new["caught"] >= 17
    assert all(r["collision"] for r in rows if r["trap"] and not r["new"]), "câu bẫy lọt mà không phải trùng số"
