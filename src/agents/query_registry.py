"""Planning catalog for the Marketing and Sales demo (API Contract v2.2)."""

from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import cache
from pathlib import Path
from types import MappingProxyType

import yaml

DATA_PRODUCTS_PATH = Path(__file__).resolve().parents[2] / "catalog" / "data_products.yaml"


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
# Tên gọi tắt / văn nói của kênh. Planner / Revise đổi alias về tên catalog trước khi ghi
# channels / exclude_channels (xem catalog_channel), vì cột channel chỉ chứa tên catalog.
CHANNEL_ALIASES = MappingProxyType({
    "gg": "google", "gg ads": "google", "google ads": "google",
    "fb": "facebook", "fb ads": "facebook", "facebook ads": "facebook", "meta": "facebook",
    "tiktok ads": "tiktok",
    "mail": "email", "e-mail": "email",
    # Không có "tt": dễ là thực thu / tương tác chứ không phải TikTok → Planner hỏi lại (xem _AMBIGUOUS_TT).
})
# Kênh người dùng hay nhắc nhưng dữ liệu chưa có. Không map về kênh gần nhất (ig → facebook)
# vì user sẽ hiểu nhầm số của Facebook là số Instagram → Planner trả unsupported.
# "x" chỉ tính khi đứng sau từ chỉ kênh ("kênh x", "trên X"), xem _UNAVAILABLE_X ở planner.
UNAVAILABLE_CHANNELS = frozenset({
    "ig", "insta", "instagram", "twitter", "threads", "youtube", "yt", "zalo", "shopee",
    # Sàn TMĐT (AR12): chưa có dữ liệu → báo thẳng, không hỏi lại.
    "lazada", "tiki", "sendo",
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


def catalog_channel(name: str) -> str:
    """Return the catalog channel for an alias ("fb" → "facebook"); other names unchanged.

    Args:
        name: Channel name as written, e.g. "GG" or "Zalo".

    Returns:
        "google" for "GG"; an unknown name such as "Zalo" keeps its original spelling,
        because the channel column is open text.
    """
    canonical = canonical_channel(name)
    return canonical if canonical in EXCLUSION_CHANNELS else name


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


def _month(text: str) -> date:
    """Parse a "YYYY-MM" month into its first day."""
    return date.fromisoformat(f"{text}-01")


@dataclass(frozen=True)
class DataCoverage:
    """Months a domain's seed data covers, both ends inclusive.

    Attributes:
        first_month: First day of the first covered month, e.g. 2026-08-01.
        last_month: First day of the last covered month, e.g. 2026-11-01.
    """

    first_month: date
    last_month: date

    @property
    def end(self) -> date:
        """Return the exclusive end of the coverage (first day of the month after ``last_month``)."""
        year, month = divmod(self.last_month.month, 12)
        return date(self.last_month.year + year, month + 1, 1)

    def covers(self, start: date, end: date) -> bool:
        """Return whether every day of ``[start, end)`` lies inside the covered months."""
        return self.first_month <= start and end <= self.end


@dataclass(frozen=True)
class DataScope:
    """What one shop's own files hold, in place of what the catalog says about the company's databases.

    Attributes:
        as_of: Last day the files know about.
        coverage: Whole months per domain; empty when the files hold no whole month.
        channels: Ads channels in the files, casefolded.
        no_sales: Why reconciled numbers cannot be given ("campaign", "range"), None when they can.
    """

    as_of: date
    coverage: Mapping[Domain, DataCoverage]
    channels: frozenset[str]
    no_sales: str | None = None


# Set per request (src/api/routes.py) from the OWNER of the ticket; None = the company's databases.
DATA_SCOPE: ContextVar[DataScope | None] = ContextVar("data_scope", default=None)


def channel_count() -> int:
    """Return how many channels a question about "every channel" may have to list."""
    scope = DATA_SCOPE.get()
    return max(len(EXCLUSION_CHANNELS), len(scope.channels) if scope else 0)


def as_of_date() -> date:
    """Return the last day of the data being asked about: the shop's own files, else the catalog's snapshot date."""
    scope = DATA_SCOPE.get()
    return scope.as_of if scope else _catalog_as_of_date()


def data_coverage() -> Mapping[Domain, DataCoverage]:
    """Return the months of the data being asked about: the shop's own files, else the catalog's."""
    scope = DATA_SCOPE.get()
    return scope.coverage if scope else _catalog_coverage()


@cache
def _catalog_as_of_date() -> date:
    """Return the data snapshot date ``shared_dimensions.as_of_date`` from ``catalog/data_products.yaml``.

    "Năm nay" / "tháng 11 này" in a question resolve against this year (2026-12-05 → 2026), not the wall clock.
    """
    catalog = yaml.safe_load(DATA_PRODUCTS_PATH.read_text(encoding="utf-8"))
    return date.fromisoformat(str(catalog["shared_dimensions"]["as_of_date"]))


@cache
def _catalog_coverage() -> Mapping[Domain, DataCoverage]:
    """Load each domain's data coverage from ``catalog/data_products.yaml``.

    Returns:
        Domain -> coverage, e.g. ``{Domain.MARKETING: DataCoverage(2026-08-01, 2026-11-01), ...}``.

    Raises:
        ValueError: A domain is missing ``coverage`` or its start is after its end.
    """
    catalog = yaml.safe_load(DATA_PRODUCTS_PATH.read_text(encoding="utf-8"))
    coverage = {}
    for name, product in catalog["data_products"].items():
        declared = product.get("coverage") or {}
        if "start" not in declared or "end" not in declared:
            raise ValueError(f"missing_coverage:{name}")
        first, last = _month(str(declared["start"])), _month(str(declared["end"]))
        if first > last:
            raise ValueError(f"inverted_coverage:{name}")
        coverage[Domain(name)] = DataCoverage(first, last)
    return MappingProxyType(coverage)
