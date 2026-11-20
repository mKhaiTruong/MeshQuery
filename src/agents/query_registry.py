"""Planning catalog for the Marketing and Sales demo (API Contract v2.2)."""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType


class Domain(StrEnum):
    MARKETING = "marketing"
    SALES = "sales"


class PlannerIntent(StrEnum):
    """Internal identifiers for the documented demo use cases."""

    ROAS_GAP = "UC03"
    COMPARE_PERIOD = "compare_period"


@dataclass(frozen=True)
class MetricDefinition:
    domains: frozenset[Domain]
    inputs: tuple[str, ...] = ()


DOMAIN_REGISTRY = frozenset(Domain)
INTENT_REGISTRY = frozenset(PlannerIntent)
METRIC_REGISTRY = MappingProxyType(
    {
        "ad_spend": MetricDefinition(frozenset({Domain.MARKETING})),
        "attributed_revenue": MetricDefinition(frozenset({Domain.MARKETING})),
        "reconciled_revenue": MetricDefinition(frozenset({Domain.SALES})),
        "reported_roas": MetricDefinition(frozenset({Domain.MARKETING}), ("attributed_revenue", "ad_spend")),
        "reconciled_roas": MetricDefinition(DOMAIN_REGISTRY, ("reconciled_revenue", "ad_spend")),
    }
)
