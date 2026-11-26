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
# Canonical channel IDs in the MVP2 Marketing seed. The data product's
# channel column is open text, so this is the demo's exclusion scope.
EXCLUSION_CHANNELS = frozenset({"facebook", "google", "tiktok", "email"})


def normalize_channels(channels: list[str] | None) -> list[str] | None:
    normalized = {}
    for raw in channels or []:
        channel = raw.strip()
        if not channel:
            raise ValueError("empty_channel")
        key = channel.casefold()
        normalized.setdefault(key, key if key in EXCLUSION_CHANNELS else channel)
    return list(normalized.values()) or None


METRIC_REGISTRY = MappingProxyType(
    {
        "ad_spend": MetricDefinition(frozenset({Domain.MARKETING})),
        "attributed_revenue": MetricDefinition(frozenset({Domain.MARKETING})),
        "reconciled_revenue": MetricDefinition(frozenset({Domain.SALES})),
        "reported_roas": MetricDefinition(frozenset({Domain.MARKETING}), ("attributed_revenue", "ad_spend")),
        "reconciled_roas": MetricDefinition(DOMAIN_REGISTRY, ("reconciled_revenue", "ad_spend")),
    }
)
