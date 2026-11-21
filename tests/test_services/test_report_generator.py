"""Unit tests for the B04 report handoff using precomputed evidence."""

import pytest

from src.models.schemas import Comparison, DomainResult, EvidenceBundle, EvidenceRow, QueryPlan
from src.services import report_generator
from src.services.report_generator import InvalidEvidenceError, build_draft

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
        "Kỳ 2026-10:\nTrung vị Reported ROAS 5.5, hệ số ngưỡng thấp 0.7.\n"
        "- Tt Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6."
    )
    assert draft.evidence.model_dump(exclude={"checks"}) == october.model_dump(exclude={"checks"})
    assert draft.evidence.checks.number == "pass"
    assert october.checks.number == "skipped"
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
    assert draft.summary_text.endswith("Không có campaign thỏa tiêu chí UC03.")
    assert "(fb_" not in draft.summary_text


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
    assert draft.summary_text == "Kỳ 2026-10:\nKhông có campaign thỏa tiêu chí UC03."
    assert draft.evidence.rows[0].reported_roas is None


def test_empty_marketing_is_valid_evidence(plan):
    draft = build_draft(plan, _bundle([]))

    assert draft.evidence.checks.number == "pass"
    assert draft.summary_text.endswith("Không có campaign thỏa tiêu chí UC03.")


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


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("Reconciled ROAS 2.6", "Reconciled ROAS 4.67"),
        ("Tt Awareness (tt_awareness)", "Fb Ret (fb_ret)"),
        ("Tt Awareness (tt_awareness)", "Unknown (unknown)"),
    ],
)
def test_invalid_summary_preserves_evidence_and_requires_analyst_text(
    plan, october, monkeypatch, original, replacement
):
    render = report_generator._render_summary
    monkeypatch.setattr(
        report_generator,
        "_render_summary",
        lambda evidence, periods: render(evidence, periods).replace(original, replacement),
    )

    draft = build_draft(plan, october)

    assert draft.summary_text is None
    assert draft.evidence.checks.model_dump() == {"grain": "pass", "number": "fail"}
    assert draft.evidence.model_dump(exclude={"checks"}) == october.model_dump(exclude={"checks"})
