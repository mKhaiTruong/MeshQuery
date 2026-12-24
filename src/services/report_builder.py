"""Ranh giới DomainResult → DraftReport giữa A (API), engine của C và writer của B.

`ReportBuilder` là Protocol: service Gate 1 chỉ biết interface này, nên aggregator thật
(DuckDB join `period × campaign_id` + tính ROAS + đánh cờ, contract mục 1 #9, #18) của C
cắm vào thay `RawReportBuilder` mà không phải sửa route / service.

Mặc định production dùng `ReconciledReportBuilder`; `RawReportBuilder` giữ lại cho
plan đơn domain và test interface, chỉ đóng gói bảng thô:
- `rows = []`: chưa join nên không có ROAS nào, kể cả số giả.
- `summary_text`: sinh bằng template code (không gọi LLM), chỉ nêu số query / số dòng thô.
- `checks.grain`: kiểm thật trên bảng thô; `checks.number = "skipped"` vì lời không chứa số liệu ROAS.
"""

from collections.abc import Callable, Sequence
from typing import Protocol
from uuid import uuid4

from src.agents.query_registry import Domain
from src.models.schemas import CheckResult, DomainResult, DraftReport, EvidenceBundle, QueryPlan, SourceRef

JOIN_KEYS = ("period", "campaign_id")

DOMAIN_LABELS: dict[Domain, str] = {Domain.MARKETING: "Marketing", Domain.SALES: "Sales"}

# Định nghĩa metric hiện cho Manager ở PublishedReport.sources (chốt 21/11).
METRIC_DEFINITIONS: dict[Domain, str] = {
    Domain.MARKETING: "Reported ROAS = attributed_revenue / spend (doanh thu do nền tảng ads tự báo)",
    Domain.SALES: (
        "Reconciled ROAS = Net Sales × credit_weight / spend; "
        "Net Sales = gross − discount − refund (≤ 30 ngày, ≤ as_of_date), attribution Linear"
    ),
}
# Chỉ số không phải ROAS: hỏi chi phí mà chân báo cáo ghi công thức ROAS thì người đọc rối (Khuê thử 2026-12-24).
_AMOUNTS: dict[Domain, dict[str, str]] = {
    Domain.MARKETING: {
        "ad_spend": "Chi phí quảng cáo = tổng spend theo ngày chi",
        "attributed_revenue": "Doanh thu nền tảng = attributed_revenue (do nền tảng ads tự báo)",
    },
    Domain.SALES: {
        "reconciled_revenue": (
            "Doanh thu đối soát = Net Sales × credit_weight; "
            "Net Sales = gross − discount − refund (≤ 30 ngày, ≤ as_of_date), attribution Linear"
        ),
    },
}
_ROAS = {Domain.MARKETING: "reported_roas", Domain.SALES: "reconciled_roas"}


def metric_definition(domain: Domain, metrics: Sequence[str]) -> str:
    """Định nghĩa đúng chỉ số plan này tính, theo nguồn: `("marketing", ["ad_spend"])` → "Chi phí quảng cáo = …"."""
    parts = [text for name, text in _AMOUNTS[domain].items() if name in metrics]
    return METRIC_DEFINITIONS[domain] if _ROAS[domain] in metrics or not parts else " · ".join(parts)


class ReportBuilder(Protocol):
    """Biến kết quả query của 1 plan thành `DraftReport` + nguồn số liệu cho `PublishedReport`."""

    def build(self, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        """Dựng `DraftReport` chờ Gate 2 từ plan đã chạy.

        Args:
            plan: Plan đã qua Gate 1, `revision` ghi vào `evidence.plan_revision`.
            domain_results: Kết quả `execute_plan`, đủ 1 phần tử cho mỗi `plan.queries`.

        Returns:
            Draft có `evidence.checks.grain = "fail"` nếu không ghép được theo
            `period × campaign_id` (service đổi ticket thành `failed` + `grain_error`).
        """
        ...

    def sources(self, plan: QueryPlan) -> list[SourceRef]:
        """Liệt kê nguồn số liệu (không có SQL) theo domain của plan, cho `PublishedReport.sources`."""
        ...


class RawReportBuilder:
    """Đóng gói bảng thô thật thành `DraftReport` cho plan đơn domain / test interface.

    Args:
        new_report_id: Hàm sinh `report_id`; mặc định `rp_<12 hex>`, test thay bằng id cố định.
    """

    def __init__(self, new_report_id: Callable[[], str] | None = None):
        self._new_report_id = new_report_id or (lambda: f"rp_{uuid4().hex[:12]}")

    def build(self, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        """Dựng `DraftReport` với `rows = []` và lời tóm tắt bằng template.

        Args:
            plan: Plan đã qua Gate 1.
            domain_results: Kết quả `execute_plan` của đúng plan này.

        Returns:
            Draft, vd `summary_text = "Đã chạy 2 truy vấn kỳ 2026-10 theo kế hoạch revision 1:
            Marketing 4 dòng, Sales 3 dòng. ..."`, `checks = {grain: pass, number: skipped}`.

        Raises:
            ValueError: `domain_results` không khớp 1–1 với `plan.queries` (bug ghép nối).
        """
        _check_matches_plan(plan, domain_results)
        grain = _grain_check(plan, domain_results)
        evidence = EvidenceBundle(
            plan_revision=plan.revision,
            domain_results=list(domain_results),
            rows=[],
            checks={"grain": grain, "number": "skipped"},
        )
        return DraftReport(
            report_id=self._new_report_id(),
            summary_text=_summary(plan, domain_results, grain),
            evidence=evidence,
        )

    def sources(self, plan: QueryPlan) -> list[SourceRef]:
        """Liệt kê 1 `SourceRef` / domain theo thứ tự `plan.domains`.

        `tables = []` vì `catalog/template_manifest.yaml` chưa khai báo bảng của mẫu.
        """
        # TODO(C): thêm `tables` vào template manifest rồi điền ở đây (contract mục 5 › PublishedReport).
        template_by_domain = {query.domain: query.template_id for query in plan.queries}
        return [
            SourceRef(
                domain=domain,
                tables=[],
                metric_definition=metric_definition(domain, plan.metrics),
                template_id=template_by_domain[domain],
            )
            for domain in plan.domains
        ]


def _check_matches_plan(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> None:
    expected = [(query.query_id, query.domain) for query in plan.queries]
    actual = [(result.query_id, result.domain) for result in domain_results]
    if sorted(expected) != sorted(actual):
        raise ValueError(f"domain_results {actual} không khớp plan.queries {expected}")


def _grain_check(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> CheckResult:
    """Kiểm bảng thô ghép được theo `period × campaign_id` (decision B, 21/11).

    Pass khi mọi result `ok`, có đủ 2 cột key, và cột `period` của mọi dòng = `query.period`
    (tránh SQL mẫu GROUP BY sai grain, vd ra `2026-W43` trong plan theo tháng).
    """
    period_by_query = {query.query_id: query.period for query in plan.queries}
    for result in domain_results:
        if result.status != "ok" or not set(JOIN_KEYS) <= set(result.columns):
            return "fail"
        period_index = result.columns.index("period")
        if any(row[period_index] != period_by_query[result.query_id] for row in result.rows):
            return "fail"
    return "pass"


def _query_result_counts(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> str:
    """Describe the query periods and counts of source rows."""
    periods = ", ".join(sorted({query.period for query in plan.queries}))
    counts = {domain: 0 for domain in plan.domains}
    for result in domain_results:
        counts[result.domain] += len(result.rows)
    per_domain = ", ".join(f"{DOMAIN_LABELS[domain]} {count} dòng" for domain, count in counts.items())

    return (
        f"Đã chạy {len(domain_results)} truy vấn kỳ {periods} theo kế hoạch revision {plan.revision}: "
        f"{per_domain}."
    )


def _summary(plan: QueryPlan, domain_results: Sequence[DomainResult], grain: CheckResult) -> str:
    """Viết lời tóm tắt bằng template; chỉ chứa số query / số dòng, không chứa ROAS."""
    text = (
        f"{_query_result_counts(plan, domain_results)} "
        "Chưa ghép 2 domain và chưa tính Reported / Reconciled ROAS; "
        "xem bảng thô từng domain trong phần bằng chứng."
    )
    if grain == "fail":
        text += " Cảnh báo: bảng thô không ghép được theo kỳ × campaign_id."
    return text
