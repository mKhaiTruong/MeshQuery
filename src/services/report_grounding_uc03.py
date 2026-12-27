"""Grounding policy for the ROAS gap report."""

import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from itertools import product
from math import isfinite

from src.agents.query_registry import Domain
from src.models.schemas import EvidenceBundle, OperationType, QueryPlan
from src.services.metric_report import shown_roas
from src.services.report_grounding import GroundingResult

_PERIOD = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2]|W(?:0[1-9]|[1-4][0-9]|5[0-3]))")
_HEADING = re.compile(r"Kỳ(?: phân tích| báo cáo)? ([^:]+):")
_NUMBER = r"-?[0-9]+(?:[.,][0-9]+)?"
_METRICS = {
    "Reported ROAS": "reported_roas",
    "ROAS nền tảng": "reported_roas",
    "ROAS nền tảng báo cáo": "reported_roas",
    "Reconciled ROAS": "reconciled_roas",
    "ROAS sau đối soát": "reconciled_roas",
}
_METRIC = "|".join(map(re.escape, _METRICS))
_CAMPAIGN = re.compile(
    rf"[-*] (?P<name>.+) \((?P<campaign>[^()]+)\): "
    rf"(?P<first>{_METRIC})\s*[:=]?\s+(?P<first_value>{_NUMBER})[,;]\s+"
    rf"(?P<second>{_METRIC})\s*[:=]?\s+(?P<second_value>{_NUMBER})\."
    rf"(?P<widest> Chênh lớn nhất, nhưng không đánh cờ vì (?:{_METRIC}) dưới trung vị\.)?"
)
_THRESHOLD = re.compile(
    rf"Đánh cờ khi Reported ROAS từ trung vị (?P<median>{_NUMBER}) trở lên và Reconciled ROAS "
    rf"(?:nhỏ hơn|thấp hơn) (?P<ratio>{_NUMBER}) (?:×|lần) Reported ROAS\."
)
_NO_FLAGS = {
    "Không có campaign thỏa tiêu chí UC03.",
    "Không có chiến dịch được đánh dấu trong bằng chứng.",
}


@dataclass(frozen=True)
class _CampaignClaim:
    period: str
    campaign_id: str
    campaign_name: str
    metrics: tuple[tuple[str, Decimal], ...]


@dataclass(frozen=True)
class _ThresholdClaim:
    period: str
    median: Decimal
    low_ratio: Decimal


def _decimal(value: str) -> Decimal:
    return Decimal(value.replace(",", "."))


def _states(claimed: Decimal, value: float) -> bool:
    """Tell whether a number in the text is this ROAS: rounded as the report writes it, or in full as older drafts did."""
    return claimed in (Decimal(str(value)), Decimal(str(shown_roas(value))))


def _widest_unflagged(evidence: EvidenceBundle, period: str) -> str | None:
    """Campaign whose reconciled ROAS falls furthest below the reported one, when the flag leaves it out. Read from the money, not the flags' text."""
    gaps = {
        row.campaign_id: (Decimal(str(row.attributed_revenue)) - Decimal(str(row.reconciled_revenue))) / Decimal(str(row.ad_spend))
        for row in evidence.rows if row.period == period and row.reconciled_low and row.ad_spend > 0
    }
    top = max(gaps.values(), default=None)
    leaders = {row.campaign_id for row in evidence.rows if row.period == period and gaps.get(row.campaign_id) == top and top is not None}
    flagged = {row.campaign_id for row in evidence.rows if row.period == period and row.flagged}
    return min(leaders) if leaders and not leaders & flagged else None


def _check_controlled_summary(summary: str, evidence: EvidenceBundle, periods: list[str], plan: QueryPlan | None) -> GroundingResult:
    from src.services.report_generator import _left_out_line

    rows = {(row.period, row.campaign_id): row for row in evidence.rows if row.flagged is True}
    every_row = {(row.period, row.campaign_id): row for row in evidence.rows}
    thresholds = evidence.thresholds or {}
    seen_rows, seen_widest, seen_left_out = set(), set(), set()
    seen_periods = set()
    seen_thresholds = set()
    no_flags = set()
    period = None
    for number, line in enumerate(summary.splitlines(), 1):
        if not line.strip():
            continue
        heading = _HEADING.fullmatch(line)
        if heading:
            period = heading[1]
            if period not in periods or period in seen_periods:
                return GroundingResult(False, "unsupported_period", f"Unknown or repeated period on line {number}.")
            seen_periods.add(period)
            continue
        if period is None:
            return GroundingResult(False, "unsupported_claim", f"Line {number} is outside a supported period section.")
        campaign = _CAMPAIGN.fullmatch(line)
        threshold = _THRESHOLD.fullmatch(line)
        if campaign:
            claim = _CampaignClaim(
                period,
                campaign["campaign"],
                campaign["name"],
                (
                    (_METRICS[campaign["first"]], _decimal(campaign["first_value"])),
                    (_METRICS[campaign["second"]], _decimal(campaign["second_value"])),
                ),
            )
            key = (claim.period, claim.campaign_id)
            widest = bool(campaign["widest"])
            if widest and (period in seen_widest or claim.campaign_id != _widest_unflagged(evidence, period)):
                return GroundingResult(False, "unsupported_claim", f"Line {number} does not name the widest gap left without a flag.")
            row = (every_row if widest else rows).get(key)
            if row is not None and key not in seen_rows and claim.campaign_name == row.campaign_name:
                stated = dict(claim.metrics)
                if len(stated) == 2 and all(_states(value, getattr(row, name)) for name, value in stated.items()):
                    if widest:
                        seen_widest.add(period)
                    else:
                        seen_rows.add(key)
                    continue
        elif threshold:
            claim = _ThresholdClaim(period, _decimal(threshold["median"]), _decimal(threshold["ratio"]))
            observed = thresholds.get(claim.period)
            if (
                observed
                and observed.campaigns_with_spend
                and claim.period not in seen_thresholds
                and (
                    _states(claim.median, observed.reported_roas_median)
                    and claim.low_ratio == Decimal(str(observed.low_ratio))
                )
            ):
                seen_thresholds.add(claim.period)
                continue
        elif line in _NO_FLAGS and period not in no_flags:
            no_flags.add(period)
            continue
        elif period not in seen_left_out and [line] == _left_out_line(evidence, period, plan):
            seen_left_out.add(period)  # may be missing (drafts from before 2026-12-27), never different
            continue
        return GroundingResult(False, "unsupported_claim", f"Line {number} does not match a supported evidence claim.")
    if (
        seen_periods == set(periods)
        and seen_rows == set(rows)
        and no_flags == seen_periods.difference(period for period, _ in rows)
    ):
        return GroundingResult(True)
    return GroundingResult(
        False, "unsupported_claim", "Period sections or flagged findings are incomplete or inconsistent."
    )


def applies(evidence: EvidenceBundle, plan: QueryPlan | None) -> bool:
    if plan is not None:
        return any(op.op == OperationType.FLAG_ROAS_GAP for op in plan.operations)
    return bool(evidence.thresholds) or any(row.flagged is not None for row in evidence.rows)


def _has_uc03_provenance(evidence: EvidenceBundle) -> bool:
    sources = evidence.domain_results
    # Reconciled ROAS relies on both successful sources. A valid Sales result
    # may be empty when no attributed sales match the Marketing campaigns.
    from src.services.report_generator import RAW_COLUMNS

    if {source.domain for source in sources} != {Domain.MARKETING, Domain.SALES}:
        return False
    marketing_keys = set()
    for source in sources:
        columns = set(source.columns)
        if len(columns) != len(source.columns) or not RAW_COLUMNS[source.domain] <= columns:
            return False
        period, campaign = source.columns.index("period"), source.columns.index("campaign_id")
        keys = set()
        for row in source.rows:
            if not isinstance(row[period], str) or not _PERIOD.fullmatch(row[period]):
                return False
            if not isinstance(row[campaign], str) or not row[campaign].strip():
                return False
            key = (row[period], row[campaign])
            if key in keys or (source.domain == Domain.MARKETING and key in marketing_keys):
                return False
            keys.add(key)
        if source.domain == Domain.MARKETING:
            marketing_keys.update(keys)
    if marketing_keys != {(row.period, row.campaign_id) for row in evidence.rows}:
        return False
    return True


def _validate_uc03_evidence(evidence: EvidenceBundle) -> None:
    from src.services.report_generator import InvalidEvidenceError, _validate_row

    row_keys = {(row.period, row.campaign_id) for row in evidence.rows}
    if len(row_keys) != len(evidence.rows):
        raise InvalidEvidenceError("Duplicate reconciled evidence key")
    spend_counts = Counter(row.period for row in evidence.rows if row.ad_spend > 0)
    thresholds = evidence.thresholds or {}
    for period, threshold in thresholds.items():
        if (
            period not in spend_counts
            or not isfinite(threshold.reported_roas_median)
            or not 0 < threshold.low_ratio <= 1
            or threshold.campaigns_with_spend != spend_counts[period]
        ):
            raise InvalidEvidenceError("Invalid threshold metadata")
    for row in evidence.rows:
        if row.flagged is not None:
            _validate_row(row, row.currency)
            if row.ad_spend > 0 and row.period not in thresholds:
                raise InvalidEvidenceError("Missing threshold for a flagged-analysis period")


def validate_uc03_summary(
    summary: str, evidence: EvidenceBundle, plan: QueryPlan | None, *, require_all_periods: bool = False
) -> GroundingResult:
    from src.services.report_generator import InvalidEvidenceError, _validate_evidence
    from src.services.report_regeneration import _evidence_periods, _Presentation, _render_regenerated_summary

    if not _has_uc03_provenance(evidence):
        return GroundingResult(False, "invalid_provenance", "Required UC03 source results or keys are invalid.")
    try:
        if plan is None:
            _validate_uc03_evidence(evidence)
            periods = _evidence_periods(evidence)
        else:
            periods = _validate_evidence(plan, evidence)
    except InvalidEvidenceError as exc:
        return GroundingResult(False, "invalid_evidence", str(exc))

    controlled = _check_controlled_summary(summary, evidence, periods, plan)
    if controlled.passed:
        return controlled
    if require_all_periods and evidence.rows and set(_evidence_periods(evidence)) != set(periods):
        # Regeneration only renders periods present in the evidence rows.
        # For publication, a populated report must also cover empty periods.
        return controlled
    # Preserve supported B07 paragraph/table/text renderings, including the
    # plain-language criterion and explanation of the eligible population.
    for detail, language, layout in product(
        ("concise", "standard", "explain"), ("technical", "plain"), ("bullets", "paragraph", "table")
    ):
        presentation = _Presentation(detail=detail, language=language, layout=layout)
        if summary in {_render_regenerated_summary(evidence, presentation, known) for known in (plan, None)}:
            return GroundingResult(True)
    return controlled
