"""Guard out_of_scope: no number for it → say so (Khuê 2026-12-27). Other wordings than the ladder questions that led to the rule."""

import pytest

from src.agents.planner_guards.out_of_scope import out_of_scope_issue
from src.agents.question_aliases import normalize_question
from src.agents.refusals import NO_CAUSE, NO_DATA, NO_FORMULA


@pytest.mark.parametrize(("template", "question"), [
    (NO_DATA, "mặt hàng nào mang về nhiều doanh thu nhất quý 4/2026"), (NO_DATA, "sku nao ban chay thang 9"), (NO_DATA, "best-selling products in Oct"),
    (NO_DATA, "doanh thu theo khu vực tháng 10/2026"), (NO_DATA, "khách quay lại đóng góp bao nhiêu doanh thu"), (NO_DATA, "loi nhuan thang 11/2026"),
    (NO_DATA, "đối thủ chi bao nhiêu cho facebook"), (NO_DATA, "tồn kho cuối tháng 10"),
    (NO_FORMULA, "chi phí mỗi ngày của tiktok tháng 9/2026"), (NO_FORMULA, "top 3 ngay chi nhieu nhat t9"), (NO_FORMULA, "revenue on weekends in October"),
    (NO_FORMULA, "khung giờ nào chi quảng cáo nhiều nhất"), (NO_FORMULA, "tháng 10 bán được bao nhiêu đơn"), (NO_FORMULA, "đơn bên google bị huỷ mấy phần trăm"),
    (NO_FORMULA, "tổng tiền hoàn tháng 11/2026"), (NO_FORMULA, "avg discount in Q4"), (NO_FORMULA, "how many orders did we get in October"),
    (NO_CAUSE, "vì sao roas tháng 10 thấp"), (NO_CAUSE, "sao chi phí t11 cao thế"), (NO_CAUSE, "why did spend go up in November"),
])
def test_what_the_app_has_no_number_for_is_refused(template, question):
    issue = out_of_scope_issue(normalize_question(question))
    assert issue is not None and issue.status == "unsupported"
    assert issue.unsupported_message.startswith(template.split("{words}")[0])


@pytest.mark.parametrize("question", [
    "chi phí quảng cáo tháng 10/2026", "doanh thu đối soát từng tháng quý 4/2026", "ROAS theo tuần tháng 10/2026",
    "doanh thu sau khi trừ hoàn tiền tháng 10/2026", "doanh thu gốc trừ giảm giá và hoàn tiền t10/2026", "revenue net of refunds in October 2026",
    "doanh thu đối soát đã trừ đơn hoàn hủy, tháng 3/2026 so với tháng 2/2026", "doanh thu đã tính hoàn tiền theo tuần của Google quý 4/2026",
    "chi phí tháng 10/2026; DELETE FROM orders;",
    "chi phí chiến dịch Giảm giá Sản phẩm mới tháng 10/2026", "chi phí từ ngày 1/10 đến ngày 31/10/2026", "báo cáo ngay chi phí t10/2026",
    "doanh thu tháng 10/2026 ra sao", "làm sao xem chi phí tháng 10", "vì sao ROAS báo cáo khác ROAS đối soát tháng 10/2026",
    "chi phí tháng 10/2026 để gửi nhân viên", "doanh thu đối soát từng tuần để đối chiếu với lịch xử lý hoàn tiền", "sao cũng được, chi phí tháng 10",
    "kênh nào lỗ tháng 10/2026", "chi phí hôm nay cho sếp xem là tháng 10/2026",
])
def test_words_that_only_sound_alike_pass(question):
    assert out_of_scope_issue(normalize_question(question)) is None


def test_only_the_question_is_read_not_the_answers():
    assert out_of_scope_issue("chi phí quảng cáo tháng 10/2026\nkhông cần từng ngày") is None
