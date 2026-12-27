"""Every ask-back has something to press, one missing thing at a time, and a pressed button is never asked again."""

import json
import re
from pathlib import Path

import pytest

from src.agents.ask_back_buttons import PROMPT_STARTS, is_prompt, with_buttons
from src.agents.capability_parameters import extract_ranking, ranking_buttons
from src.agents.planner import _working_copy, analyze_ticket
from src.agents.planner_guards import run_pre_llm_guards
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.models.schemas import PlannerStatus
from tests.test_agents.planner.support import provider

pytestmark = pytest.mark.real_coverage
PROSE = "Vui lòng cung cấp rõ kỳ và chỉ số cần xem."  # câu văn LLM hay viết
METRICS = ["Dùng chi phí quảng cáo.", "Dùng doanh thu quy gán quảng cáo.", "Dùng doanh thu đối soát.", "Dùng ROAS báo cáo.", "Dùng ROAS đối soát."]


def _prose(intent=None, metrics=()):
    domains = {"ad_spend": ["marketing"], "reconciled_revenue": ["sales"]}
    return {"status": "needs_clarification", "intent": intent, "metrics": list(metrics), "suggestions": [PROSE],
            "domains": sorted({name for metric in metrics for name in domains.get(metric, ["marketing", "sales"])})}


@pytest.mark.parametrize(("question", "reading", "buttons"), [
    # chưa nói chỉ số: hỏi chỉ số trước, kể cả khi LLM đoán là chi phí
    ("so sánh facebook t8 vs t9", _prose("compare_period", ["ad_spend"]), METRICS),
    ("lọc mấy camp đang tệ", _prose(), METRICS),
    # nói rồi thì hỏi kỳ
    ("kênh nào đốt nhiều nhất", _prose("rank_metric", ["ad_spend"]), ["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"]),
    # chỉ thiếu năm
    ("cp tiktok t8 vs t9", _prose("compare_period", ["ad_spend"]), ["Tháng 8/2026 và tháng 9/2026"]),
    # so sánh mà mới có 1 kỳ
    ("cp tháng 10/2026 so với hồi trước", _prose("compare_period", ["ad_spend"]), ["So với tháng 9/2026", "So với tháng 8/2026"]),
    ("cp tháng 8/2026 so với hồi khác", _prose("compare_period", ["ad_spend"]), ["So với tháng 9/2026", "So với tháng 10/2026"]),
    # xếp hạng thiếu "mấy cái", đã nói chiều
    ("xếp hạng cp thấp nhất tháng 9/2026", _prose("rank_metric", ["ad_spend"]), ["5 chiến dịch thấp nhất", "10 chiến dịch thấp nhất"]),
])
async def test_prose_becomes_buttons_for_the_first_missing_thing(question, reading, buttons):
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(reading))
    assert (run.analysis.status, run.analysis.suggestions) == ("needs_clarification", buttons)


@pytest.mark.parametrize("question", [
    "cp trong tuần này",                              # tuần chưa hết: dữ liệu chưa có
    "cp mấy tháng gần đây của năm 2026",               # đã nói kỳ, code không đọc được
    "campaign nào có chi phí quảng cáo cao tháng 10/2026",  # thiếu ngưỡng: Manager phải tự gõ số
])
async def test_the_llm_sentence_stays_when_code_cannot_tell(question):
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(_prose("filter_metric", ["ad_spend"])))
    assert run.analysis.suggestions == [PROSE]


def test_a_real_conflict_named_by_code_is_not_replaced():
    prompt = "Xác nhận kênh nào cần lấy và kênh nào cần loại trừ. Hai danh sách phải tách biệt."
    result = PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[prompt])
    raw = PlannerAnalysis.model_validate_json(json.dumps(_prose("query_metric", ["ad_spend"])))
    assert with_buttons(result, PlannerTicket(question="lấy riêng fb nhưng bỏ fb, cp t10"), None, raw) is result


async def test_period_outside_the_data_offers_months_under_the_note():
    question = PlannerTicket(question="chi phí quảng cáo Google năm 2027")
    assert run_pre_llm_guards(question.question).suggestions[0].startswith("Dữ liệu hiện có từ")
    chips = (await analyze_ticket(question, llm=provider())).analysis.suggestions
    assert chips[0].startswith("Dữ liệu hiện có từ") and chips[1:] == ["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"]


async def test_a_trend_outside_the_data_offers_a_range_not_one_month():
    question = "xu hướng chi phí quảng cáo từ tháng 1 đến tháng 7/2026"
    reading = {"status": "ready", "intent": "trend_analysis", "metrics": ["ad_spend"], "domains": ["marketing"]}
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(reading))
    assert run.analysis.suggestions[1:] == ["Tháng 8/2026 đến tháng 11/2026"]
    answered = f"{question}\n{run.analysis.suggestions[1]}"
    run = await analyze_ticket(PlannerTicket(question=answered), llm=provider(reading))
    assert (run.analysis.status, len(run.analysis.trend_periods)) == ("ready", 4)


async def test_a_pressed_metric_is_never_asked_again():
    # HO1 K32: câu đầu lẫn 2 họ (ROAS + doanh thu) nên bấm xong vẫn bị hỏi lại y câu cũ, 3 lần liền.
    question = "roas hay doanh thu ds gì đó t11\nDùng doanh thu đối soát."
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(_prose("query_metric", ["reconciled_revenue"])))
    assert not set(run.analysis.suggestions) & set(METRICS)


def test_the_example_the_app_gives_is_an_answer_it_accepts():
    question = "xu hướng chi phí theo tuần trong tháng 10/2026\nTuần 41/2026 đến tuần 43/2026"
    assert _working_copy(PlannerTicket(question=question))[0].question == "xu hướng chi phí theo tuần trong tuần 41/2026 đến tuần 43/2026"
    kept = "chi phí tháng 9/2026 so với tháng 10/2026\nTháng 8/2026 đến tháng 10/2026"  # 2 kỳ: không biết thay kỳ nào
    assert _working_copy(PlannerTicket(question=kept))[0].question == kept


@pytest.mark.parametrize("question", ["xếp hạng campaign t9", "chi phí thấp nhất t9", "xếp hạng 7 chiến dịch", "top chiến dịch doanh thu"])
def test_every_ranking_button_completes_the_ranking(question):
    buttons = ranking_buttons(question)
    assert buttons and all(extract_ranking(f"{question}\n{button}") for button in buttons)


def test_the_web_tells_prompts_from_buttons_the_same_way():
    source = (Path(__file__).resolve().parents[2] / "web" / "lib" / "ask-back.ts").read_text(encoding="utf-8")
    assert re.search(r"const isPrompt = .*\^\(([^)]*)\) /i", source)[1] == PROMPT_STARTS
    assert is_prompt("Bạn muốn xem kỳ nào?") and not any(map(is_prompt, [*METRICS, "Tháng 9/2026", "So với tháng 9/2026", "Cao nhất"]))
