"""Unit tests for draft generation and regeneration using precomputed evidence."""

import json
from unittest.mock import AsyncMock, Mock

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from src.models.schemas import Comparison, DomainResult, DraftReport, EvidenceBundle, EvidenceRow, QueryPlan
from src.services.report_generator import InvalidEvidenceError, build_draft
from src.services.report_grounding import validate_final_report_grounding, validate_report_grounding
from src.services.report_regeneration import ReportRegenerationError, regenerate_report

PERIOD = "2026-10"


@pytest.fixture
def plan():
    return QueryPlan.model_validate(
        {
            "status": "approved",
            "revision": 1,
            "domains": ["marketing", "sales"],
            "metrics": ["reported_roas", "reconciled_roas"],
            "operations": [{"op": "flag_roas_gap", "args": {}}],
            "params": {
                "period_start": "2026-10-01",
                "period_end": "2026-11-01",
                "attribution": "linear",
                "currency": "VND",
            },
            "summary": "UC03",
            "queries": [
                {
                    "query_id": f"q_{domain}_1",
                    "domain": domain,
                    "period": PERIOD,
                    "source": "postgres",
                    "template_id": template_id,
                    "template_version": 1,
                    "kind": "template",
                    "sql": "SELECT 1",
                    "est_cost": {"rows_scanned": 0},
                }
                for domain, template_id in [
                    ("marketing", "mkt_spend_by_campaign"),
                    ("sales", "sales_net_sales_by_campaign_linear"),
                ]
            ],
        }
    )


def _row(campaign, channel, spend, attributed, reconciled, reported_roas, reconciled_roas, *, high, low, flagged):
    return EvidenceRow(
        period=PERIOD,
        campaign_id=campaign,
        campaign_name=campaign.replace("_", " ").title(),
        channel=channel,
        ad_spend=spend,
        attributed_revenue=attributed,
        reconciled_revenue=reconciled,
        reported_roas=reported_roas,
        reconciled_roas=reconciled_roas,
        reported_high=high,
        reconciled_low=low,
        flagged=flagged,
        currency="VND",
    )


def _bundle(rows, *, median=None, campaigns_with_spend=0):
    marketing = DomainResult(
        query_id="q_marketing_1",
        domain="marketing",
        status="ok",
        elapsed_ms=5,
        columns=["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"],
        rows=[[r.period, r.campaign_id, r.campaign_name, r.channel, r.ad_spend, r.attributed_revenue] for r in rows],
    )
    sales = DomainResult(
        query_id="q_sales_1",
        domain="sales",
        status="ok",
        elapsed_ms=7,
        columns=["period", "campaign_id", "reconciled_revenue"],
        rows=[[r.period, r.campaign_id, r.reconciled_revenue] for r in rows if r.reconciled_revenue]
        + [[PERIOD, "email_organic", 100]],
    )
    return EvidenceBundle.model_validate(
        {
            "plan_revision": 1,
            "domain_results": [marketing, sales],
            "rows": rows,
            "thresholds": None
            if median is None
            else {
                PERIOD: {
                    "reported_roas_median": median,
                    "low_ratio": 0.7,
                    "campaigns_with_spend": campaigns_with_spend,
                },
            },
            "checks": {"grain": "pass", "number": "skipped"},
        }
    )


_LEFT_OUT_LINE = "Chưa tính 100 VND doanh thu của nguồn không chạy quảng cáo trong kỳ: email_organic."
_WIDEST_LINE = (
    "- Fb Prospect (fb_prospect): Reported ROAS 5.0, Reconciled ROAS 0.0. Chênh lớn nhất, nhưng không đánh cờ vì Reported ROAS dưới trung vị."
)


@pytest.fixture
def october():
    # Precomputed October values and flags from the UC03 specification and B04_01.
    return _bundle(
        [
            _row("fb_prospect", "facebook", 100, 500, 0, 5.0, 0.0, high=False, low=True, flagged=False),
            _row("fb_ret", "facebook", 300, 1800, 1400, 6.0, 4.67, high=True, low=False, flagged=False),
            _row("gg_brand", "google", 1000, 3500, 2975, 3.5, 2.98, high=False, low=False, flagged=False),
            _row("tt_awareness", "tiktok", 100, 650, 260, 6.5, 2.6, high=True, low=True, flagged=True),
        ],
        median=5.5,
        campaigns_with_spend=4,
    )


def test_one_flagged_campaign_and_provenance(plan, october):
    draft = build_draft(plan, october)

    assert draft.report_id.startswith("rp_")
    assert draft.summary_text == (
        "Kỳ 2026-10:\nĐánh cờ khi Reported ROAS từ trung vị 5.5 trở lên và Reconciled ROAS "
        "nhỏ hơn 0.7 × Reported ROAS.\n"
        "- Tt Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6.\n" + _WIDEST_LINE + "\n" + _LEFT_OUT_LINE
    )
    assert draft.evidence.model_dump(exclude={"checks"}) == october.model_dump(exclude={"checks"})
    assert draft.evidence.checks.number == "pass"
    assert october.checks.number == "pass"
    assert draft.evidence.domain_results[0] is not october.domain_results[0]


def test_multiple_flagged_campaigns_in_stable_order(plan):
    rows = [
        _row("z", "tiktok", 100, 500, 200, 5.0, 2.0, high=True, low=True, flagged=True),
        _row("a", "facebook", 100, 500, 250, 5.0, 2.5, high=True, low=True, flagged=True),
    ]
    first = build_draft(plan, _bundle(rows, median=5.0, campaigns_with_spend=2))
    second = build_draft(plan, _bundle(rows[::-1], median=5.0, campaigns_with_spend=2))

    assert first.summary_text == second.summary_text
    assert first.summary_text.index("(a)") < first.summary_text.index("(z)")


def test_no_matching_campaigns_with_facebook_filter(plan, october):
    plan.params.channels = ["facebook"]
    evidence = _bundle(october.rows[:2], median=5.5, campaigns_with_spend=2)

    draft = build_draft(plan, evidence)

    assert draft.evidence.checks.number == "pass"
    assert draft.summary_text.endswith("Không có campaign thỏa tiêu chí UC03.\n" + _WIDEST_LINE)
    assert "(fb_ret)" not in draft.summary_text


@pytest.mark.parametrize(("rows", "says"), [
    # chênh lớn nhất đã có cờ → không thêm dòng nào
    ([("a", 700, 100, True, True), ("b", 500, 100, False, True)], None),
    # chênh lớn nhất nhưng đối soát vẫn ≥ 0,7 lần: không phải chuyện đáng báo
    ([("a", 500, 420, False, False), ("b", 400, 390, True, False)], None),
    ([("a", 600, 300, True, True), ("b", 500, 100, False, True), ("c", 450, 200, False, True)], "(b)"),
    # bằng nhau: có cờ thì thôi
    ([("a", 600, 200, True, True), ("b", 500, 100, False, True)], None),
])
def test_the_widest_gap_is_named_when_it_has_no_flag(plan, rows, says):
    made = [_row(name, "facebook", 100, r, d, r / 100, d / 100, high=high, low=low, flagged=high and low) for name, r, d, high, low in rows]
    text = build_draft(plan, _bundle(made, median=5.5, campaigns_with_spend=len(made))).summary_text
    widest = [line for line in text.split("\n") if "Chênh lớn nhất" in line]
    assert (len(widest) == 0) if says is None else (len(widest) == 1 and says in widest[0])


def test_uneven_roas_is_written_with_two_decimals_and_older_full_numbers_still_pass(plan):
    """Dữ liệu mẫu toàn số tròn nên trước đây không ai thấy "Reported ROAS 38.09378487616059"."""
    made = [_row("a", "facebook", 300, 2000, 100, 2000 / 300, 100 / 300, high=True, low=True, flagged=True)]
    bundle = _bundle(made, median=2000 / 300, campaigns_with_spend=1)
    draft = build_draft(plan, bundle)
    assert "trung vị 6.67 trở lên" in draft.summary_text and "Reported ROAS 6.67, Reconciled ROAS 0.33." in draft.summary_text
    older = draft.summary_text.replace("6.67", str(2000 / 300)).replace("0.33", str(100 / 300))
    for text, passes in ((draft.summary_text, True), (older, True), (draft.summary_text.replace("6.67", "6.66"), False)):
        assert validate_report_grounding(draft.model_copy(update={"summary_text": text}), bundle, plan=plan).passed is passes


def test_every_rewrite_keeps_the_widest_gap_and_passes_the_check(plan, october):
    from src.services.report_regeneration import _Presentation, _render_regenerated_summary

    for language in ("technical", "plain"):
        text = _render_regenerated_summary(october, _Presentation(detail="concise", language=language, layout="bullets"))
        draft = build_draft(plan, october).model_copy(update={"summary_text": text})
        assert "Chênh lớn nhất" in text and validate_report_grounding(draft, october, plan=plan).passed


def test_strict_threshold_boundary_uses_supplied_flags(plan):
    evidence = _bundle(
        [
            _row("exact", "facebook", 100, 500, 350, 5.0, 3.5, high=True, low=False, flagged=False),
            _row("below", "facebook", 100, 500, 349, 5.0, 3.49, high=True, low=True, flagged=True),
        ],
        median=5.0,
        campaigns_with_spend=2,
    )

    draft = build_draft(plan, evidence)

    assert "(below)" in draft.summary_text
    assert "(exact)" not in draft.summary_text


def test_zero_spend_has_no_roas_claim(plan):
    evidence = _bundle(
        [
            _row("zero", "facebook", 0, 0, 0, None, None, high=False, low=False, flagged=False),
        ]
    )

    draft = build_draft(plan, evidence)

    assert draft.evidence.checks.number == "pass"
    assert draft.summary_text == f"Kỳ 2026-10:\nKhông có campaign thỏa tiêu chí UC03.\n{_LEFT_OUT_LINE}"
    assert draft.evidence.rows[0].reported_roas is None
    assert validate_final_report_grounding(draft.summary_text, draft, plan=plan).passed


def test_empty_marketing_is_valid_evidence(plan):
    draft = build_draft(plan, _bundle([]))

    assert draft.evidence.checks.number == "pass"
    assert draft.summary_text.endswith(f"Không có campaign thỏa tiêu chí UC03.\n{_LEFT_OUT_LINE}")
    assert validate_final_report_grounding(draft.summary_text, draft, plan=plan).passed


def test_preserves_precomputed_comparisons(plan, october):
    data = plan.model_dump()
    data["operations"].append(
        {
            "op": "compare_period",
            "args": {"base": "2026-09", "target": PERIOD, "metrics": ["reconciled_roas"]},
        }
    )
    data["params"].update(compare_start="2026-09-01", compare_end="2026-10-01")
    data["queries"].extend(
        [{**query.model_dump(), "query_id": f"base_{query.query_id}", "period": "2026-09"} for query in plan.queries]
    )
    plan = QueryPlan.model_validate(data)
    october.domain_results.extend(
        [
            result.model_copy(update={"query_id": f"base_{result.query_id}", "rows": []})
            for result in october.domain_results
        ]
    )
    october.comparisons = [
        Comparison(
            campaign_id=row.campaign_id,
            metric="reconciled_roas",
            base_period="2026-09",
            target_period=PERIOD,
            base_value=None,
            target_value=row.reconciled_roas,
            diff=None,
        )
        for row in october.rows
    ]

    draft = build_draft(plan, october)

    assert draft.evidence.comparisons == october.comparisons
    assert draft.summary_text.startswith("Kỳ 2026-09:\nKhông có campaign thỏa tiêu chí UC03.")
    assert validate_final_report_grounding(draft.summary_text, draft, plan=plan).passed
    october_only = draft.summary_text[draft.summary_text.index("Kỳ 2026-10:"):]
    assert validate_final_report_grounding(october_only, draft, plan=plan).code == "unsupported_claim"


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"plan_revision": 2}, "revision"),
        ({"rows": []}, "cover exactly"),
        ({"thresholds": None}, "Threshold periods"),
        ({"checks": {"grain": "fail", "number": "skipped"}, "rows": []}, "grain"),
    ],
)
def test_invalid_evidence_never_produces_a_draft(plan, october, change, error):
    evidence = EvidenceBundle.model_validate({**october.model_dump(), **change})

    with pytest.raises(InvalidEvidenceError, match=error):
        build_draft(plan, evidence)


@pytest.mark.parametrize("mismatch", ["missing", "query_id", "domain"])
def test_query_provenance_must_match_plan(plan, october, mismatch):
    if mismatch == "missing":
        october.domain_results.pop()
    elif mismatch == "query_id":
        october.domain_results[0].query_id = "unknown"
    else:
        october.domain_results[0].domain = october.domain_results[1].domain

    with pytest.raises(InvalidEvidenceError, match="query_id/domain"):
        build_draft(plan, october)


def test_duplicate_evidence_key_is_rejected(plan, october):
    october.rows.append(october.rows[0])

    with pytest.raises(InvalidEvidenceError, match="Duplicate reconciled evidence key"):
        build_draft(plan, october)


def test_missing_flag_is_rejected(plan, october):
    october.rows[0].flagged = None

    with pytest.raises(InvalidEvidenceError, match="ROAS or flags"):
        build_draft(plan, october)


def test_wrong_raw_period_is_rejected(plan, october):
    october.domain_results[0].rows[0][0] = "2026-W43"

    with pytest.raises(InvalidEvidenceError, match="invalid period"):
        build_draft(plan, october)


def _feedback_llm(status="ready", *, detail="standard", language="technical", layout="bullets"):
    response = {"status": status}
    if status == "ready":
        response["presentation"] = {"detail": detail, "language": language, "layout": layout}
    return Mock(ainvoke=AsyncMock(return_value=AIMessage(content=json.dumps(response))))


async def test_regenerates_concise_summary_without_database_or_executor(plan, october, monkeypatch):
    from src.services import executor, reconciliation, ticket_service

    forbidden = Mock(side_effect=AssertionError("Regeneration must use existing evidence"))
    monkeypatch.setattr(executor, "execute_plan", forbidden)
    monkeypatch.setattr(ticket_service, "execute_plan", forbidden)
    monkeypatch.setattr(reconciliation.duckdb, "connect", forbidden)
    draft = build_draft(plan, october)
    llm = _feedback_llm(detail="concise")
    result = await regenerate_report(draft, october, "Viết ngắn gọn", revision=2, llm=llm)

    assert result.status == "ready"
    assert result.revision == 2
    assert result.draft.report_id != draft.report_id
    assert len(result.draft.summary_text) < len(draft.summary_text)
    assert result.draft.summary_text == (
        "Kỳ 2026-10:\n- Tt Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6.\n" + _WIDEST_LINE
    )
    assert result.draft.evidence == october == draft.evidence
    assert result.draft.evidence is not october
    assert result.draft.evidence.rows[0] is not october.rows[0]
    assert result.draft.evidence.plan_revision == 1
    assert "trung vị" in draft.summary_text
    context = json.loads(llm.ainvoke.call_args.args[0][1].content)
    assert context == {"current_summary": draft.summary_text, "analyst_feedback": "Viết ngắn gọn"}
    forbidden.assert_not_called()


async def test_regenerates_in_plain_language(plan, october):
    draft = build_draft(plan, october)
    result = await regenerate_report(
        draft,
        october,
        "Giải thích dễ hiểu trong một đoạn",
        revision=2,
        llm=_feedback_llm(language="plain", layout="paragraph"),
    )
    assert "ROAS nền tảng báo cáo 6.5, ROAS sau đối soát 2.6" in result.draft.summary_text
    assert "thấp hơn 0.7 lần" in result.draft.summary_text
    assert "- Tt Awareness" not in result.draft.summary_text


async def test_explains_threshold_from_evidence_in_table_layout(plan, october):
    draft = build_draft(plan, october)
    result = await regenerate_report(
        draft,
        october,
        "Dùng bảng và giải thích thêm về ngưỡng",
        revision=5,
        current_revision=4,
        llm=_feedback_llm(detail="explain", layout="table"),
    )
    assert result.revision == 5
    assert "| Tt Awareness (tt_awareness) | 6.5 | 2.6 |" in result.draft.summary_text
    assert "trung vị 5.5" in result.draft.summary_text
    assert "4 chiến dịch có chi tiêu" in result.draft.summary_text
    assert result.draft.evidence == draft.evidence


@pytest.mark.parametrize(
    ("feedback", "status"),
    [
        ("Chuyển kỳ sang tháng 11/2026", "requires_replan"),
        ("Đổi SQL để thêm một bảng", "requires_replan"),
        ("Viết ngắn hơn và tính lại ROAS", "requires_replan"),
        ("Sửa giúp", "needs_clarification"),
    ],
)
async def test_feedback_business_outcomes(plan, october, feedback, status):
    draft = build_draft(plan, october)
    result = await regenerate_report(draft, october, feedback, revision=2, llm=_feedback_llm(status))
    assert result.status == status
    assert result.draft is None and result.revision is None
    assert result.message


@pytest.mark.parametrize(("current_revision", "revision"), [(1, 1), (1, 3), (1, "2"), (True, 2), (0, 1)])
async def test_invalid_report_revision_prevents_llm_call(plan, october, current_revision, revision):
    draft = build_draft(plan, october)
    llm = _feedback_llm()
    with pytest.raises(ValueError, match="invalid_report_revision"):
        await regenerate_report(
            draft, october, "Viết ngắn", revision=revision, current_revision=current_revision, llm=llm
        )
    llm.ainvoke.assert_not_called()


async def test_different_evidence_prevents_regeneration(plan, october):
    draft = build_draft(plan, october)
    october.rows[0].ad_spend = 999
    llm = _feedback_llm()
    with pytest.raises(InvalidEvidenceError, match="does not match"):
        await regenerate_report(draft, october, "Viết ngắn", revision=2, llm=llm)
    llm.ainvoke.assert_not_called()


@pytest.mark.parametrize(
    "content",
    [
        "not JSON",
        '{"status":"ready"}',
        '{"status":"ready","summary_text":"ROAS 999 và TikTok gây sụt giảm doanh thu."}',
        '{"status":"ready","presentation":{"detail":"standard","layout":"table","language":"plain","roas":999}}',
    ],
)
async def test_invalid_or_ungrounded_llm_output_is_rejected(plan, october, content):
    draft = build_draft(plan, october)
    llm = Mock(ainvoke=AsyncMock(return_value=AIMessage(content=content)))
    with pytest.raises(ReportRegenerationError, match="invalid_regeneration_output"):
        await regenerate_report(draft, october, "Viết dễ hiểu", revision=2, llm=llm)
    assert llm.ainvoke.await_count == 2


async def test_blocked_route_is_reported_as_busy(plan, october):
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    blocked = openai.PermissionDeniedError(
        "This model is not available in your region.", response=httpx.Response(403, request=request), body=None
    )
    draft = build_draft(plan, october)
    with pytest.raises(ReportRegenerationError, match="^provider_busy$"):
        await regenerate_report(draft, october, "Viết ngắn", revision=2, llm=Mock(ainvoke=AsyncMock(side_effect=blocked)))


async def test_retry_accepts_valid_presentation(plan, october):
    draft = build_draft(plan, october)
    llm = _feedback_llm(detail="concise")
    llm.ainvoke.side_effect = [AIMessage(content="invalid"), llm.ainvoke.return_value]
    result = await regenerate_report(draft, october, "Viết ngắn gọn", revision=2, llm=llm)
    assert result.status == "ready"
    assert llm.ainvoke.await_count == 2


def test_grounding_accepts_valid_initial_report_and_preserves_number_check(plan, october):
    october.checks.number = "pass"
    draft = build_draft(plan, october)
    result = validate_report_grounding(draft, october, plan=plan)
    assert result.passed
    assert result.code is None
    assert draft.evidence == october
    assert validate_final_report_grounding(draft.summary_text, draft, plan=plan).passed


@pytest.mark.parametrize(
    ("old", "new", "code"),
    [
        ("Tt Awareness (tt_awareness)", "Unknown Campaign (unknown)", "unsupported_claim"),
        ("Tt Awareness (tt_awareness)", "Fb Ret (fb_ret)", "unsupported_claim"),
        ("Kỳ 2026-10", "Kỳ 2026-11", "unsupported_period"),
        ("Reported ROAS 6.5", "Reconciled ROAS 6.5", "unsupported_claim"),
        ("Reported ROAS 6.5", "Reported ROAS 2.6", "unsupported_claim"),
        ("trung vị 5.5", "trung vị 6.5", "unsupported_claim"),
        ("0.7 ×", "0.8 ×", "unsupported_claim"),
        ("Reconciled ROAS 2.6.", "Reconciled ROAS 2.6. Do TikTok làm giảm doanh thu.", "unsupported_claim"),
        ("Reconciled ROAS 2.6.", "Reconciled ROAS 2.6. Nguồn: CRM.", "unsupported_claim"),
    ],
)
def test_grounding_rejects_unsupported_summary_claims(plan, october, old, new, code):
    draft = build_draft(plan, october)
    draft.summary_text = draft.summary_text.replace(old, new)
    result = validate_report_grounding(draft, october, plan=plan)
    assert not result.passed
    assert result.code == code
    assert result.detail


def test_grounding_requires_source_provenance(plan, october):
    draft = build_draft(plan, october)
    october.domain_results.pop()
    draft.evidence = october.model_copy(deep=True)
    assert validate_report_grounding(draft, october).code == "invalid_provenance"


def test_grounding_matches_source_query_ids_with_plan(plan, october):
    draft = build_draft(plan, october)
    october.domain_results[1].query_id = "unknown"
    draft.evidence = october.model_copy(deep=True)
    assert validate_report_grounding(draft, october, plan=plan).code == "invalid_provenance"


def test_grounding_requires_snapshot_match(plan, october):
    draft = build_draft(plan, october)
    draft.evidence.rows[0].ad_spend = 999
    result = validate_report_grounding(draft, october, plan=plan)
    assert result.code == "evidence_mismatch"
    assert october.rows[0].ad_spend == 100


@pytest.mark.parametrize(
    ("summary", "code"),
    [(None, "invalid_schema"), ("   ", "empty_summary"), ([42], "invalid_schema")],
)
def test_grounding_rechecks_draft_schema_and_summary(plan, october, summary, code):
    draft = build_draft(plan, october)
    draft.summary_text = summary
    assert validate_report_grounding(draft, october, plan=plan).code == code


async def test_grounding_accepts_regenerated_report_with_or_without_plan(plan, october):
    current = build_draft(plan, october)
    result = await regenerate_report(
        current,
        october,
        "Giải thích thêm bằng bảng dễ hiểu",
        revision=2,
        llm=_feedback_llm(detail="explain", language="plain", layout="table"),
    )
    assert validate_report_grounding(result.draft, october).passed
    assert validate_report_grounding(result.draft, october, plan=plan).passed
    assert validate_final_report_grounding(result.draft.summary_text, result.draft, plan=plan).passed


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Reported ROAS 6.5, Reconciled ROAS 2.6", "Reported ROAS 999, Reconciled ROAS 2.6"),
        ("trung vị 5.5", "trung vị 6.5"),
        ("Tt Awareness (tt_awareness)", "Fb Ret (fb_ret)"),
        # dòng "chênh lớn nhất": sai số, sai chiến dịch, bỏ câu giải thích (thành ra khoe có cờ)
        ("Reported ROAS 5.0, Reconciled ROAS 0.0", "Reported ROAS 5.0, Reconciled ROAS 4.0"),
        ("Fb Prospect (fb_prospect): Reported ROAS 5.0, Reconciled ROAS 0.0", "Fb Ret (fb_ret): Reported ROAS 6.0, Reconciled ROAS 4.67"),
        (" Chênh lớn nhất, nhưng không đánh cờ vì Reported ROAS dưới trung vị.", ""),
    ],
)
def test_initial_generator_marks_unsupported_generated_text_failed(plan, october, monkeypatch, before, after):
    from src.services import report_generator

    original_render = report_generator._render_summary
    monkeypatch.setattr(
        report_generator,
        "_render_summary",
        lambda *args: original_render(*args).replace(before, after),
    )
    draft = build_draft(plan, october)
    assert draft.summary_text is None
    assert draft.evidence.checks.number == "fail"
    assert october.checks.number == "fail"


_FLAGGED_LINE = "- Tt Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6."
_THRESHOLD_LINE = "Đánh cờ khi Reported ROAS từ trung vị 5.5 trở lên và Reconciled ROAS nhỏ hơn 0.7 × Reported ROAS."


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Kỳ 2026-10:", "Kỳ phân tích 2026-10:"),
        ("Kỳ 2026-10:", "Kỳ báo cáo 2026-10:"),
        (_FLAGGED_LINE, "* Tt Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6."),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace(", Reconciled", "; Reconciled")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("ROAS 6.5", "ROAS: 6.5")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("ROAS 2.6", "ROAS = 2.6")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("6.5", "6.50")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("2.6", "2.600")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("Reported ROAS", "ROAS nền tảng")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("Reported ROAS", "ROAS nền tảng báo cáo")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("Reconciled ROAS", "ROAS sau đối soát")),
        (_FLAGGED_LINE, "- Tt Awareness (tt_awareness): Reconciled ROAS 2.6; Reported ROAS 6.5."),
        (
            _FLAGGED_LINE,
            _FLAGGED_LINE.replace("6.5", "6,5").replace("2.6", "2,6").replace(", Reconciled", "; Reconciled"),
        ),
        (_THRESHOLD_LINE, _THRESHOLD_LINE.replace("nhỏ hơn", "thấp hơn")),
        (_THRESHOLD_LINE, _THRESHOLD_LINE.replace("0.7 ×", "0.70 lần")),
    ],
)
def test_grounding_evaluation_positive(plan, october, before, after):
    draft = build_draft(plan, october)
    assert before in draft.summary_text
    summary = draft.summary_text.replace(before, after)
    assert validate_final_report_grounding(summary, draft, plan=plan).passed
    draft.summary_text = summary
    assert validate_report_grounding(draft, october, plan=plan).passed


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("6.5", "999")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("2.6", "2.61")),
        (_FLAGGED_LINE, ""),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("2.6", "6.5")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("6.5", "2.6").replace("Reconciled ROAS 2.6", "Reconciled ROAS 6.5")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("Reported ROAS", "CTR")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("Reported ROAS", "Reconciled ROAS")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("tt_awareness", "unknown")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("Tt Awareness", "Fb Ret")),
        (_FLAGGED_LINE, "- Fb Ret (fb_ret): Reported ROAS 6.0, Reconciled ROAS 4.67."),
        (_FLAGGED_LINE, "Không có campaign thỏa tiêu chí UC03."),
        (_FLAGGED_LINE, _FLAGGED_LINE + "\n" + _FLAGGED_LINE),
        ("Kỳ 2026-10:", "Kỳ phân tích 2026-11:"),
        ("Kỳ 2026-10:", "Kỳ 2026-11:\nKỳ 2026-10:"),
        (_THRESHOLD_LINE, _THRESHOLD_LINE.replace("5.5", "6.5")),
        (_THRESHOLD_LINE, _THRESHOLD_LINE.replace("0.7", "0.8")),
        (_THRESHOLD_LINE, _THRESHOLD_LINE.replace("nhỏ hơn", "không vượt quá")),
        (_THRESHOLD_LINE, _THRESHOLD_LINE.replace("trở lên", "trở xuống")),
        (_THRESHOLD_LINE, _THRESHOLD_LINE.replace("0.7 × Reported ROAS", "0.7 × Reconciled ROAS")),
        (_FLAGGED_LINE, _FLAGGED_LINE + " Chi phí tăng vì chất lượng quảng cáo giảm."),
        (_FLAGGED_LINE, _FLAGGED_LINE + "\nNguồn: CRM."),
        (_FLAGGED_LINE, _FLAGGED_LINE + " ROAS tăng 3.9 so với kỳ trước."),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("6.5", "6.50000000000000001")),
        (_FLAGGED_LINE, _FLAGGED_LINE.replace("Reported ROAS 6.5", "Reported ROAS không phải 6.5")),
    ],
)
def test_grounding_evaluation_negative(plan, october, before, after):
    draft = build_draft(plan, october)
    assert before in draft.summary_text
    summary = draft.summary_text.replace(before, after)
    assert not validate_final_report_grounding(summary, draft, plan=plan).passed
    draft.summary_text = summary
    assert not validate_report_grounding(draft, october, plan=plan).passed


@pytest.mark.parametrize("summary", ["", " \n\t "])
def test_final_grounding_rejects_empty_replacement(plan, october, summary):
    draft = build_draft(plan, october)
    assert validate_final_report_grounding(summary, draft, plan=plan).code == "empty_summary"


@pytest.mark.parametrize(
    ("problem", "expected_code"),
    [
        (None, None),
        ("grain", "invalid_evidence"),
        ("revision", "invalid_evidence"),
        ("provenance", "invalid_provenance"),
        ("period", "invalid_evidence"),
        ("threshold", "invalid_evidence"),
        ("summary", "unsupported_claim"),
        ("schema", "invalid_schema"),
    ],
)
def test_final_grounding_rechecks_replacement_for_failed_draft(plan, october, problem, expected_code):
    original = build_draft(plan, october)
    summary = original.summary_text
    data = original.model_dump()
    data["summary_text"] = None
    data["evidence"]["checks"]["number"] = "fail"
    if problem == "grain":
        data["evidence"]["checks"]["grain"] = "fail"
        data["evidence"]["rows"] = []
    elif problem == "revision":
        data["evidence"]["plan_revision"] += 1
    elif problem == "provenance":
        data["evidence"]["domain_results"][0]["query_id"] = "unrelated_query"
    elif problem == "period":
        data["evidence"]["domain_results"][0]["rows"][0][0] = "2026-09"
    elif problem == "threshold":
        data["evidence"]["thresholds"][PERIOD]["low_ratio"] = 0.8
    elif problem == "summary":
        summary = summary.replace("Reported ROAS 6.5", "Reported ROAS 999")
    draft = DraftReport.model_validate(data)
    if problem == "schema":
        draft.evidence.domain_results[0].rows[0].pop()
    snapshot = draft.model_dump()
    plan_snapshot = plan.model_dump()

    result = validate_final_report_grounding(summary, draft, plan=plan)

    assert result.passed == (expected_code is None)
    assert result.code == expected_code
    assert draft.model_dump() == snapshot
    assert plan.model_dump() == plan_snapshot


def test_grounding_evaluation_negative_provenance(plan, october):
    draft = build_draft(plan, october)
    october.domain_results[1].query_id = "unknown_sales_query"
    draft.evidence = october.model_copy(deep=True)
    assert validate_report_grounding(draft, october, plan=plan).code == "invalid_provenance"
