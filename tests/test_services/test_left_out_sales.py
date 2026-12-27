"""ROAS đối soát phải nói phần doanh thu nó không tính (issue #7): nguồn không chạy quảng cáo trong kỳ.

Hợp đồng `sales_without_marketing_spend: exclude_from_roas_but_report_unmatched` (catalog/data_products.yaml) có từ đầu,
nhưng tới 2026-12-27 code chỉ làm nửa "exclude".
"""

from decimal import Decimal

import pytest

from src.models.schemas import QueryPlan
from src.services.metric_evidence import build_metric_evidence, left_out_sales
from src.services.metric_report import LeftOut, left_out_names, render_metric_summary, validate_metric_summary
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.report_generator import build_draft
from src.services.report_grounding import validate_final_report_grounding
from src.services.report_regeneration import _Presentation, _render_regenerated_summary, regenerate_report
from src.services.ticket_adapters import _ground_edited_summary
from tests.test_services.test_comparison_report import build, compare
from tests.test_services.test_metric_evidence import MKT_ROWS, make_plan, marketing_result, sales_result
from tests.test_services.test_report_generator import _LEFT_OUT_LINE, _feedback_llm, october, plan  # noqa: F401
from tests.test_services.test_trend_report import mkt, sales, trend_plan

SALES = [["2026-10", "fb_1024", 400], ["2026-10", "email_organic", "150000000"], ["2026-10", "seo", 20], ["2026-10", "zero", 0]]


def with_channels(plan: QueryPlan, **channels) -> QueryPlan:  # noqa: F811
    return plan.model_copy(update={"params": plan.params.model_copy(update=channels)})


@pytest.mark.parametrize("scope", ["total", "campaign", "channel"])
def test_a_reconciled_roas_names_the_revenue_it_does_not_count(scope):
    evidence = build_metric_evidence(make_plan("reconciled_roas", scope), [marketing_result(MKT_ROWS), sales_result(SALES)])
    text = render_metric_summary(evidence)
    note = " Chưa tính 150.000.020 VND doanh thu của nguồn không chạy quảng cáo trong kỳ: email_organic, seo."
    assert text.endswith(note)  # "zero" không có đồng nào thì không nhắc
    assert validate_metric_summary(text, evidence).passed
    assert validate_metric_summary(text.removesuffix(note), evidence).passed  # nháp viết trước 2026-12-27 vẫn gửi được
    assert not validate_metric_summary(text.replace("150.000.020", "150.000.021"), evidence).passed


def test_nothing_is_said_when_every_sale_is_in_the_roas_or_channels_are_filtered():
    asked = make_plan("reconciled_roas")
    results = [marketing_result(MKT_ROWS), sales_result(SALES)]
    assert left_out_sales(asked, [results[0], sales_result(SALES[:1])], [{"2026-10"}]) is None
    # Dòng Sales không ghi kênh: lọc Facebook thì đơn của Google cũng "không có quảng cáo", nói ra là sai.
    for channels in ({"channels": ["facebook"]}, {"exclude_channels": ["google"]}):
        assert left_out_sales(with_channels(asked, **channels), results, [{"2026-10"}]) is None


def test_other_metrics_stay_as_they_are():
    for metric, results in (("reported_roas", [marketing_result(MKT_ROWS)]), ("reconciled_revenue", [sales_result(SALES)])):
        assert "Chưa tính" not in render_metric_summary(build_metric_evidence(make_plan(metric), results))


def test_a_trend_gives_the_amount_of_each_period():
    asked = trend_plan("reconciled_roas")
    results = [
        mkt(1, "2026-08", [("fb_1", "FB A", 100, 500)]), sales(1, "2026-08", [("fb_1", 200), ("email", 3000)]),
        mkt(2, "2026-09", [("fb_1", "FB A", 100, 500)]), sales(2, "2026-09", [("fb_1", 200)]),
        mkt(3, "2026-10", []), sales(3, "2026-10", [("fb_1", 9000), ("email", 4000)]),
    ]
    draft = build(asked, results)
    # fb_1 không chi đồng nào ở tháng 10 → doanh thu tháng đó cũng nằm ngoài ROAS, gọi bằng tên biết từ tháng khác.
    line = "- Chưa tính doanh thu của nguồn không chạy quảng cáo trong kỳ (FB A, email): 3.000 → không có → 13.000 VND"
    assert draft.summary_text.endswith(f"\n{line}")
    assert _ground_edited_summary(draft.summary_text, draft, asked).passed
    assert _ground_edited_summary(draft.summary_text.removesuffix(f"\n{line}"), draft, asked).passed
    assert not _ground_edited_summary(draft.summary_text.replace("13.000", "14.000"), draft, asked).passed


def test_a_comparison_without_any_ads_still_says_what_was_sold():
    """Bộ soát số bắt được: 2 kỳ đều không có quảng cáo thì báo cáo dừng ở "không có dữ liệu"."""
    asked = compare("reconciled_roas", ["reported_roas", "reconciled_roas"])
    results = [mkt(1, "2026-10", []), sales(1, "2026-10", [("email", 5000)]), mkt(2, "2026-11", []), sales(2, "2026-11", [])]
    text = build(asked, results).summary_text
    assert text.endswith("không có dữ liệu.\n- Chưa tính doanh thu của nguồn không chạy quảng cáo trong kỳ (email): 5.000 VND → không có")
    assert text.count("Chưa tính") == 1  # Reported ROAS không dùng số của Sales


async def test_the_roas_gap_report_says_it_and_keeps_it_when_rewritten(plan, october):  # noqa: F811
    draft = build_draft(plan, october)
    assert draft.summary_text.endswith(_LEFT_OUT_LINE)
    assert validate_final_report_grounding(draft.summary_text, draft, plan=plan).passed
    assert validate_final_report_grounding(draft.summary_text.removesuffix(f"\n{_LEFT_OUT_LINE}"), draft, plan=plan).passed
    for wrong in (draft.summary_text.replace("Chưa tính 100", "Chưa tính 900"), f"{draft.summary_text}\n{_LEFT_OUT_LINE}"):
        assert not validate_final_report_grounding(wrong, draft, plan=plan).passed
    for layout in ("bullets", "paragraph", "table"):
        again = await regenerate_report(
            draft, draft.evidence, "Viết ngắn gọn", revision=2, plan=plan, llm=_feedback_llm(detail="concise", layout=layout),
        )
        assert again.draft.summary_text.endswith(_LEFT_OUT_LINE)
        assert validate_final_report_grounding(again.draft.summary_text, again.draft, plan=plan).passed


def test_the_roas_gap_report_stays_silent_on_a_channel_filter(plan, october):  # noqa: F811
    style = _Presentation(detail="standard", language="technical", layout="bullets")
    assert "Chưa tính" in _render_regenerated_summary(october, style, plan)
    assert "Chưa tính" not in _render_regenerated_summary(october, style, with_channels(plan, channels=["facebook"]))


def test_many_sources_are_cut_and_a_name_cannot_fake_a_line():
    assert left_out_names(LeftOut(values=(Decimal(1),), sources=("a", "b", "c", "d", "e"))) == "a, b, c và 2 nguồn khác"
    rows = [marketing_result(MKT_ROWS), sales_result([["2026-10", "x\n- Tổng: 999 VND", 5000]])]
    evidence = build_metric_evidence(make_plan("reconciled_roas"), rows)
    assert "\n" not in render_metric_summary(evidence)


def test_the_seed_gap_between_revenue_and_roas_is_explained():
    """Tháng 10/2026: 3.110 triệu nằm trong ROAS 3.11, 150 triệu của email_organic nằm ngoài, cộng lại đúng 3.260 triệu."""
    spend = [["2026-10", "all_ads", "Ads", "facebook", 1_000_000_000, 5_000_000_000]]
    earned = [["2026-10", "all_ads", 3_110_000_000], ["2026-10", "email_organic", 150_000_000]]
    asked = make_plan("reconciled_roas")
    draft = ReportBuilderAdapter(lambda *_: pytest.fail("không phải UC03"), fallback=ReconciledReportBuilder()).build(
        asked, [marketing_result(spend), sales_result(earned)],
    )
    assert "3.11 lần. Chưa tính 150.000.000 VND" in draft.summary_text
