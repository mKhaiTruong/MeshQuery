""" "chi phí" without "quảng cáo" is the ad spend in rankings, filters and trends too, unless the next word names another cost."""

import pytest

from src.agents.capability_parameters import extract_ranking
from src.agents.planner import analyze_ticket
from src.agents.planner_metrics import _metric_text, _plain_ad_spend
from src.agents.planner_models import PlannerTicket
from src.agents.query_registry import PlannerIntent
from tests.test_agents.planner.support import metric_output, provider

RANK, FILTER, TREND = PlannerIntent.RANK_METRIC, PlannerIntent.FILTER_METRIC, PlannerIntent.TREND_ANALYSIS


@pytest.mark.parametrize(("question", "intent"), [
    ("top 5 campaign chi phí cao nhất tháng 9/2026", RANK),
    ("3 chiến dịch có chi phí thấp nhất tháng 10/2026", RANK),
    ("campaign nào chi phí ít nhất tháng 10/2026", RANK),
    ("campaign nào của Facebook chi phí cao nhất tháng 11/2026", RANK),
    ("campaign nào chi phí trên 200 triệu tháng 10/2026", FILTER),
    ("chiến dịch nào có chi phí hơn 300 triệu trong tháng 11/2026", FILTER),
    ("xu hướng chi phí từ tháng 8 đến tháng 11/2026", TREND),
    ("xu huong chi phi tu thang 8 den thang 11/2026", TREND),
    ("xu hướng chi phí của Facebook từ tháng 8 đến tháng 11/2026", TREND),
    ("chi phí theo từng tháng từ tháng 8/2026 đến tháng 10/2026", TREND),
    ("chi phí tuần 36/2026 đến tuần 41/2026 biến động ra sao", TREND),
])
def test_plain_spend_is_ad_spend(question, intent):
    assert _plain_ad_spend(_metric_text(question), intent)


@pytest.mark.parametrize("cost", [
    "nhân sự", "vận hành", "sản xuất", "tiền lương", "thuê KOL", "trên mỗi đơn hàng", "của công ty", "của phòng nhân sự", "cho nhân viên",
    # trùng chữ với từ được phép khi bỏ dấu
    "IT", "tư vấn", "từ thiện", "cố định", "bao bì", "giảm giá", "tăng ca", "biến đổi", "thang máy", "tuần tra", "trong nước", "hàng hoá",
])
def test_another_cost_is_not_ad_spend(cost):
    for question, intent in ((f"xu hướng chi phí {cost} từ tháng 8 đến tháng 11/2026", TREND), (f"top 5 campaign chi phí {cost} cao nhất tháng 9/2026", RANK)):
        assert not _plain_ad_spend(_metric_text(question), intent), question


@pytest.mark.parametrize("who", ["phòng ban", "cửa hàng", "nhà cung cấp", "nhân viên"])
def test_a_list_of_something_else_is_refused(who):
    assert not _plain_ad_spend(_metric_text(f"top 5 {who} có chi phí cao nhất tháng 9/2026"), RANK)


async def test_ranking_by_plain_spend_reaches_a_plan_and_another_cost_does_not():
    output = metric_output("rank_metric", "ad_spend", ["marketing"], period_start="2026-09-01", period_end="2026-10-01")
    run = await analyze_ticket(PlannerTicket(question="top 5 campaign chi phí cao nhất tháng 9/2026"), llm=provider(output))
    assert (run.analysis.status, run.analysis.metrics, run.analysis.ranking.limit) == ("ready", ["ad_spend"], 5)
    run = await analyze_ticket(PlannerTicket(question="top 5 campaign chi phí nhân sự cao nhất tháng 9/2026"), llm=provider(output))
    assert run.analysis.status == "unsupported"


@pytest.mark.parametrize(("question", "intent"), [
    ("liệt kê chiến dịch chi hơn 200 triệu tháng 10/2026", FILTER),
    ("những chiến dịch tiêu dưới 200 triệu tháng 10/2026", FILTER),
    ("chiến dịch nào chi không quá 100 triệu trong tháng 10/2026", FILTER),
    ("chiến dịch nào ăn nhiều tiền quảng cáo nhất tháng 11/2026", RANK),
    ("3 chiến dịch rót tiền nhiều nhất tháng 10/2026", RANK),
    ("chiến dịch nào tiêu tốn nhất tháng 9/2026", RANK),
    ("chien dich nao ton tien nhat thang 9/2026", RANK),
    ("kênh nào tốn nhất tháng 9/2026", RANK),
    ("chi tiêu Facebook từ tháng 8/2026 đến tháng 11/2026 thay đổi thế nào", TREND),
])
def test_spending_verbs_are_ad_spend(question, intent):
    assert _plain_ad_spend(_metric_text(question), intent)


@pytest.mark.parametrize(("question", "intent"), [
    ("chiến dịch nào chi nhiều tiền lương nhất tháng 10/2026", RANK),
    ("chiến dịch nào tốn nhân sự nhất tháng 10/2026", RANK),
    ("chiến dịch nào tốn nhất cho nhân sự tháng 10/2026", RANK),
    ("chiến dịch nào kiếm nhiều tiền nhất tháng 10/2026", RANK),
    ("chiến dịch nào mang về nhiều tiền nhất tháng 10/2026", RANK),
    ("chiến dịch nào đạt mục tiêu cao nhất tháng 10/2026", RANK),
    ("chiến dịch nào có chỉ tiêu cao nhất tháng 10/2026", RANK),
    ("chiến dịch nào có ngân sách cao nhất tháng 10/2026", RANK),  # ngân sách được giao, không phải tiền đã chi
    ("chiến dịch nào có đợt giảm giá cao nhất tháng 10/2026", RANK),
    ("chiến dịch nào tồn kho cao nhất tháng 10/2026", RANK),
    ("phòng ban nào tốn nhất tháng 10/2026", RANK),
    ("kênh phân phối nào tốn nhất tháng 10/2026", RANK),
    ("xu hướng chi tiền điện từ tháng 8 đến tháng 11/2026", TREND),
    ("chiến dịch nào hiệu quả nhất tháng 10/2026", RANK),
])
def test_other_money_and_other_lists_are_not_ad_spend(question, intent):
    assert not _plain_ad_spend(_metric_text(question), intent)


@pytest.mark.parametrize(("question", "ranking"), [
    ("chiến dịch nào tiêu tốn nhất tháng 9/2026", (1, "desc")), ("chiến dịch nào đốt tiền nhất tháng 9/2026", (1, "desc")),
    ("chiến dịch nào tốn nhiều nhất", (1, "desc")), ("chiến dịch nào tốn ít nhất", (1, "asc")), ("chiến dịch nào tốn ít tiền nhất", (1, "asc")),
])
def test_costly_is_highest_first(question, ranking):
    found = extract_ranking(question)
    assert found and (found.limit, found.direction) == ranking
