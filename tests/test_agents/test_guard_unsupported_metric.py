"""Guard unsupported_metric: ad metrics the catalog lacks → unsupported (HO1 L10). Variants, not L10 verbatim."""

import pytest

from src.agents.planner_guards.unsupported_metric import unsupported_metric_issue, unsupported_words
from src.agents.question_aliases import normalize_question


@pytest.mark.parametrize("question", [
    "CTR của Facebook tháng 9/2026 là bao nhiêu?",
    "cpm gg t11/26",
    "chi phí và CPC của TikTok tháng 10/2026",  # lẫn chỉ số có + không có → vẫn từ chối (app strict)
    "lượt click quảng cáo fb tháng 8/2026",
    "Tỷ lệ chuyển đổi của các chiến dịch tháng 10/2026",
    "ty le chuyen doi cac kenh t10",
    "số impressions của Google tháng 11/2026",
    "reach và engagement của TikTok t9/2026",
    "lượt tiếp cận Facebook tháng 10/2026",
])
def test_metric_outside_catalog_is_refused(question):
    issue = unsupported_metric_issue(normalize_question(question))
    assert issue is not None and issue.status == "unsupported"


@pytest.mark.parametrize("question", [
    "chi phí quảng cáo các kênh tháng 10/2026",  # "các" bỏ dấu = "cac", không phải CAC
    "ROAS báo cáo vs ROAS đối soát của fb t10/2026",
    "doanh thu đối soát các chiến dịch tháng 9/2026",
    "cho tôi xem báo cáo chi phí tháng 10/2026",  # "xem" không phải lượt xem
    "ROI của Google tháng 10/2026",  # ROI hay dùng thay ROAS → để LLM / hỏi lại
    "top 5 chiến dịch tiêu nhiều tiền nhất t8/2026",
])
def test_catalog_metrics_pass_through(question):
    assert unsupported_metric_issue(normalize_question(question)) is None


def test_metric_added_to_catalog_is_no_longer_refused():
    words = unsupported_words("chi phi quang cao\nctr\nty le click")
    assert "ctr" not in words and "ty le click" not in words
    assert "cpm" in words


def test_only_first_line_is_read():
    """Lượt trả lời hỏi lại nối thêm dòng: chỉ dòng câu hỏi gốc quyết định."""
    assert unsupported_metric_issue("chi phí quảng cáo tháng 10/2026\nkhông cần CTR") is None
