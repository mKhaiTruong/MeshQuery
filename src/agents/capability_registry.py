"""Rules shared by ticket analysis, plan building and revision."""

from collections.abc import Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent

MetricScope = Literal["total", "campaign", "channel"]  # channel: chỉ code chọn (channel_split.py), schema gửi LLM không có
CapabilityOperation = Literal[
    "flag_roas_gap", "compare_period", "query_metric", "rank_metric", "filter_metric", "trend_analysis",
]
CapabilityAvailability = Literal["runtime_supported", "integration_pending"]
ROAS_METRICS = frozenset({"reported_roas", "reconciled_roas"})


@dataclass(frozen=True)
class CapabilityDefinition:
    periods: int
    metric_count: int
    operation: CapabilityOperation
    summary_label: str
    required_metrics: frozenset[str] = frozenset()
    grains: frozenset[str] = frozenset({"week", "month"})
    channel_domain: Domain = Domain.MARKETING
    allows_low_ratio: bool = False
    metric_scopes: frozenset[MetricScope] = frozenset()
    max_periods: int | None = None
    runtime_domains: frozenset[frozenset[Domain]] = frozenset()

    def accepts_metrics(self, metrics: Sequence[str]) -> bool:
        names = set(metrics)
        return (
            len(metrics) == len(names) == self.metric_count
            and names <= METRIC_REGISTRY.keys()
            and (not self.required_metrics or names == self.required_metrics)
        )

    def accepts_scope(self, scope: MetricScope | None) -> bool:
        if self.metric_scopes:
            return scope in self.metric_scopes
        return scope is None or (scope == "channel" and not self.required_metrics)  # so sánh / xu hướng / xếp hạng / lọc theo kênh

    def availability(self, domains: set[Domain]) -> CapabilityAvailability:
        return "runtime_supported" if frozenset(domains) in self.runtime_domains else "integration_pending"


CAPABILITY_REGISTRY = MappingProxyType({
    PlannerIntent.ROAS_GAP: CapabilityDefinition(
        1, 2, "flag_roas_gap", "Đối soát ROAS", required_metrics=ROAS_METRICS, allows_low_ratio=True,
        runtime_domains=frozenset({frozenset(Domain)}),
    ),
    PlannerIntent.COMPARE_PERIOD: CapabilityDefinition(
        2, 1, "compare_period", "So sánh",
        runtime_domains=frozenset({frozenset({Domain.MARKETING}), frozenset({Domain.SALES}), frozenset(Domain)}),
    ),
    PlannerIntent.QUERY_METRIC: CapabilityDefinition(
        1, 1, "query_metric", "Truy vấn", metric_scopes=frozenset({"total", "campaign", "channel"}),
        runtime_domains=frozenset({frozenset({Domain.MARKETING}), frozenset({Domain.SALES}), frozenset(Domain)}),
    ),
    PlannerIntent.RANK_METRIC: CapabilityDefinition(
        1, 1, "rank_metric", "Xếp hạng",
        runtime_domains=frozenset({frozenset({Domain.MARKETING}), frozenset({Domain.SALES}), frozenset(Domain)}),
    ),
    PlannerIntent.FILTER_METRIC: CapabilityDefinition(
        1, 1, "filter_metric", "Lọc theo giá trị",
        runtime_domains=frozenset({frozenset({Domain.MARKETING}), frozenset({Domain.SALES}), frozenset(Domain)}),
    ),
    PlannerIntent.TREND_ANALYSIS: CapabilityDefinition(
        3, 1, "trend_analysis", "Chuỗi nhiều kỳ", max_periods=12,
        runtime_domains=frozenset({frozenset({Domain.MARKETING}), frozenset({Domain.SALES}), frozenset(Domain)}),
    ),
})
