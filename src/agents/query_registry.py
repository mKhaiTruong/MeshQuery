"""Planning catalog for the Marketing and Sales demo (API Contract v2.2)."""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType


class Domain(StrEnum):
    MARKETING = "marketing"
    SALES = "sales"


class PlannerIntent(StrEnum):
    """Identifiers understood by the Planner, including pending capabilities."""

    ROAS_GAP = "UC03"
    COMPARE_PERIOD = "compare_period"
    QUERY_METRIC = "query_metric"
    RANK_METRIC = "rank_metric"
    FILTER_METRIC = "filter_metric"
    TREND_ANALYSIS = "trend_analysis"


@dataclass(frozen=True)
class MetricDefinition:
    domains: frozenset[Domain]
    inputs: tuple[str, ...] = ()


DOMAIN_REGISTRY = frozenset(Domain)
# Legacy runtime intent vocabulary. Per-request availability is checked in CapabilityDefinition.
INTENT_REGISTRY = frozenset({PlannerIntent.ROAS_GAP, PlannerIntent.COMPARE_PERIOD})
# Canonical channel IDs in the MVP2 Marketing seed. The data product's
# channel column is open text, so this is the demo's exclusion scope.
EXCLUSION_CHANNELS = frozenset({"facebook", "google", "tiktok", "email"})
# Tên gọi tắt / văn nói của kênh, chỉ dùng khi đọc tín hiệu trong góp ý (không đổi giá trị lọc SQL).
CHANNEL_ALIASES = MappingProxyType({
    "gg": "google", "gg ads": "google", "google ads": "google",
    "fb": "facebook", "meta": "facebook",
    "tt": "tiktok",
})


def canonical_channel(name: str) -> str:
    """Return the catalog name a channel alias refers to, casefolded.

    Args:
        name: Channel name as written, e.g. "GG Ads" or "Meta".

    Returns:
        The catalog channel for a known alias ("google" for "GG Ads"), otherwise the
        casefolded, single-spaced name itself.
    """
    folded = " ".join(name.casefold().split())
    return CHANNEL_ALIASES.get(folded, folded)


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
