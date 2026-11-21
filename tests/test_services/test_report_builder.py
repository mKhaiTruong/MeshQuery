"""Test RawReportBuilder: đóng gói bảng thô thật thành DraftReport, không tính / bịa số ROAS."""

import pytest

from src.models.schemas import DomainResult, QueryPlan
from src.services.report_builder import METRIC_DEFINITIONS, RawReportBuilder

MKT_COLUMNS = ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
SALES_COLUMNS = ["period", "campaign_id", "reconciled_revenue"]


def _query(domain, period, index=1):
    return {
        "query_id": f"q_{domain}_{index}", "domain": domain, "period": period, "source": "postgres",
        "template_id": f"tpl_{domain}", "template_version": 1, "kind": "template", "sql": "SELECT 1",
        "est_cost": {"rows_scanned": 0},
    }


def _plan(revision=1, compare=False):
    operations = [{"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}}]
    params = {"period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"}
    queries = [_query("marketing", "2026-10"), _query("sales", "2026-10")]
    if compare:
        operations.append({"op": "compare_period", "args": {"base": "2026-09", "target": "2026-10"}})
        params |= {"compare_start": "2026-09-01", "compare_end": "2026-10-01"}
        queries += [_query("marketing", "2026-09", 2), _query("sales", "2026-09", 2)]
    return QueryPlan.model_validate({
        "status": "awaiting_approval", "revision": revision, "domains": ["marketing", "sales"],
        "metrics": ["reconciled_roas"], "operations": operations, "params": params,
        "summary": "Reconciled ROAS theo campaign", "queries": queries,
    })


def _mkt(period="2026-10", n=2, index=1, columns=MKT_COLUMNS):
    rows = [[period, f"cmp_{i}", f"Campaign {i}", "facebook", 100.0, 500.0][: len(columns)] for i in range(n)]
    return DomainResult(
        query_id=f"q_marketing_{index}", domain="marketing", status="ok", columns=columns, rows=rows, elapsed_ms=5,
    )


def _sales(period="2026-10", n=1, index=1):
    rows = [[period, f"cmp_{i}", 260.0] for i in range(n)]
    return DomainResult(
        query_id=f"q_sales_{index}", domain="sales", status="ok", columns=SALES_COLUMNS, rows=rows, elapsed_ms=7,
    )


@pytest.fixture
def builder():
    return RawReportBuilder(new_report_id=lambda: "rp_test")


def test_build_wraps_real_results_without_numbers(builder):
    """Kiểm tra draft giữ nguyên bảng thô, rows rỗng (không ROAS giả), check grain pass + number skipped."""
    plan, results = _plan(revision=3), [_mkt(n=4), _sales(n=3)]

    draft = builder.build(plan, results)

    assert draft.report_id == "rp_test"
    assert draft.evidence.plan_revision == 3
    assert draft.evidence.domain_results == results
    assert draft.evidence.rows == []
    assert draft.evidence.checks.model_dump() == {"grain": "pass", "number": "skipped"}
    assert draft.evidence.comparisons is None and draft.evidence.thresholds is None


def test_summary_is_template_with_row_counts_only(builder):
    """Kiểm tra summary sinh bằng template: đúng số query / số dòng, nói rõ chưa tính ROAS."""
    draft = builder.build(_plan(), [_mkt(n=4), _sales(n=3)])

    assert draft.summary_text == (
        "Đã chạy 2 truy vấn kỳ 2026-10 theo kế hoạch revision 1: Marketing 4 dòng, Sales 3 dòng. "
        "Chưa ghép 2 domain và chưa tính Reported / Reconciled ROAS; xem bảng thô từng domain trong phần bằng chứng."
    )


def test_summary_counts_both_periods_when_comparing(builder):
    """Kiểm tra plan compare_period (4 query): liệt kê 2 kỳ tăng dần, cộng dòng theo domain."""
    results = [_mkt(n=2), _sales(n=1), _mkt("2026-09", n=3, index=2), _sales("2026-09", n=0, index=2)]

    draft = builder.build(_plan(compare=True), results)

    assert draft.summary_text.startswith("Đã chạy 4 truy vấn kỳ 2026-09, 2026-10 theo kế hoạch revision 1:")
    assert "Marketing 5 dòng, Sales 1 dòng." in draft.summary_text
    assert draft.evidence.checks.grain == "pass"


def test_empty_results_still_pass_grain(builder):
    """Kiểm tra query chạy đúng nhưng 0 dòng (kỳ không có dữ liệu) vẫn là grain pass, summary ghi 0 dòng."""
    draft = builder.build(_plan(), [_mkt(n=0), _sales(n=0)])

    assert draft.evidence.checks.grain == "pass"
    assert "Marketing 0 dòng, Sales 0 dòng." in draft.summary_text


@pytest.mark.parametrize(
    "results",
    [
        [_mkt(columns=["period", "campaign_name"]), _sales()],  # thiếu key campaign_id
        [_mkt(period="2026-W43"), _sales()],  # GROUP BY sai grain so với query.period
        [_mkt(), _sales(period="2026-09")],  # period lệch kỳ của query
        [
            _mkt(),
            DomainResult(query_id="q_sales_1", domain="sales", status="source_error", columns=[], rows=[], elapsed_ms=1),
        ],
    ],
)
def test_grain_fails_when_results_cannot_join(builder, results):
    """Kiểm tra grain=fail khi bảng thô không ghép được theo period × campaign_id; summary có cảnh báo."""
    draft = builder.build(_plan(), results)

    assert draft.evidence.checks.grain == "fail"
    assert draft.evidence.rows == []
    assert draft.summary_text.endswith("Cảnh báo: bảng thô không ghép được theo kỳ × campaign_id.")


@pytest.mark.parametrize(
    "results",
    [
        [_mkt()],  # thiếu kết quả Sales
        [_mkt(), _sales(), _sales(index=2)],  # thừa query không có trong plan
        [_mkt(index=9), _sales()],  # sai query_id
    ],
)
def test_build_rejects_results_not_matching_plan(builder, results):
    """Kiểm tra domain_results không khớp 1–1 với plan.queries → ValueError (bug ghép nối, không im lặng)."""
    with pytest.raises(ValueError, match="không khớp plan.queries"):
        builder.build(_plan(), results)


def test_default_report_ids_are_unique():
    """Kiểm tra report_id mặc định có prefix rp_ và mỗi lần build 1 id mới."""
    builder = RawReportBuilder()
    ids = {builder.build(_plan(), [_mkt(), _sales()]).report_id for _ in range(3)}

    assert len(ids) == 3
    assert all(report_id.startswith("rp_") for report_id in ids)


def test_sources_one_per_domain_with_agreed_definitions(builder):
    """Kiểm tra sources theo thứ tự plan.domains, đúng template_id, định nghĩa metric đã chốt, không có SQL."""
    sources = builder.sources(_plan(compare=True))

    assert [s.model_dump(mode="json") for s in sources] == [
        {"domain": "marketing", "tables": [], "metric_definition": METRIC_DEFINITIONS["marketing"],
         "template_id": "tpl_marketing"},
        {"domain": "sales", "tables": [], "metric_definition": METRIC_DEFINITIONS["sales"], "template_id": "tpl_sales"},
    ]
    assert METRIC_DEFINITIONS["marketing"].startswith("Reported ROAS = attributed_revenue / spend")
    assert "attribution Linear" in METRIC_DEFINITIONS["sales"]
