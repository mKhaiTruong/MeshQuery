"""Verify Gate 2 summaries against deterministic, evidence-backed renderings."""

import re
from collections import Counter
from dataclasses import dataclass
from itertools import product
from math import isfinite
from typing import Literal

from pydantic import ValidationError

from src.agents.query_registry import Domain
from src.models.schemas import DraftReport, EvidenceBundle, OperationType, QueryPlan

GroundingCode = Literal[
    "invalid_schema",
    "empty_summary",
    "evidence_mismatch",
    "invalid_evidence",
    "invalid_provenance",
    "unsupported_period",
    "unsupported_claim",
]

_PERIOD = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2]|W(?:0[1-9]|[1-4][0-9]|5[0-3]))")


@dataclass(frozen=True)
class GroundingResult:
    passed: bool
    code: GroundingCode | None = None
    detail: str | None = None


def _has_provenance(evidence: EvidenceBundle, plan: QueryPlan | None) -> bool:
    sources = evidence.domain_results
    pairs = {(source.query_id, source.domain) for source in sources}
    if len(pairs) != len(sources) or any(source.status != "ok" or not source.query_id.strip() for source in sources):
        return False
    if plan is not None and pairs != {(query.query_id, query.domain) for query in plan.queries}:
        return False

    # Reconciled ROAS relies on both successful sources. A valid Sales result
    # may be empty when no attributed sales match the Marketing campaigns.
    if evidence.rows or evidence.thresholds:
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


def validate_report_grounding(
    draft: DraftReport,
    evidence: EvidenceBundle,
    *,
    plan: QueryPlan | None = None,
) -> GroundingResult:
    """Check the final text against a trusted evidence snapshot before Gate 2.

    Supplying the originating plan also verifies query provenance and periods
    for empty result sets. Business-data assertions outside supported renderings
    fail closed, including free-text claims containing otherwise valid numbers.
    """
    from src.services.report_builder import _grain_check, _summary
    from src.services.report_generator import InvalidEvidenceError, _render_summary, _validate_evidence
    from src.services.report_regeneration import _evidence_periods, _Presentation, _render_regenerated_summary

    try:
        # Revalidate instances too: callers can mutate a Pydantic model after construction.
        checked = DraftReport.model_validate(
            draft.model_dump(warnings=False) if isinstance(draft, DraftReport) else draft
        )
        trusted = EvidenceBundle.model_validate(
            evidence.model_dump(warnings=False) if isinstance(evidence, EvidenceBundle) else evidence
        )
    except ValidationError as exc:
        fields = sorted({".".join(map(str, item["loc"])) or "report" for item in exc.errors(include_input=False)})
        return GroundingResult(False, "invalid_schema", f"Invalid fields: {', '.join(fields)}")
    if not checked.summary_text or not checked.summary_text.strip():
        return GroundingResult(False, "empty_summary", "A grounded summary is required.")
    if checked.evidence != trusted:
        return GroundingResult(False, "evidence_mismatch", "Draft evidence differs from the supplied snapshot.")
    if trusted.checks.grain != "pass" or trusted.checks.number == "fail":
        return GroundingResult(False, "invalid_evidence", "The evidence has a failed grain or Number Check.")
    if not _has_provenance(trusted, plan):
        return GroundingResult(
            False, "invalid_provenance", "Required domain results or campaign source keys are missing or invalid."
        )

    plan_is_uc03 = plan is not None and any(op.op == OperationType.FLAG_ROAS_GAP for op in plan.operations)
    try:
        if plan is not None:
            if trusted.plan_revision != plan.revision:
                raise InvalidEvidenceError("Evidence revision does not match the plan")
            if _grain_check(plan, trusted.domain_results) != "pass":
                raise InvalidEvidenceError("Source periods or keys do not match the plan")
        if plan_is_uc03:
            periods = _validate_evidence(plan, trusted)
        else:
            periods = sorted({q.period for q in plan.queries}) if plan is not None else _evidence_periods(trusted)
            _validate_regeneration_evidence(trusted)
    except InvalidEvidenceError as exc:
        return GroundingResult(False, "invalid_evidence", str(exc))

    summary = checked.summary_text.strip()
    for match in re.finditer(r"^Kỳ (.*):$", summary, re.MULTILINE):
        if match[1] not in periods:
            return GroundingResult(False, "unsupported_period", f"Summary period is outside the evidence: {match[1]}")
    has_uc03_evidence = trusted.thresholds is not None or any(row.flagged is not None for row in trusted.rows)
    if (plan_is_uc03 or has_uc03_evidence) and summary == _render_summary(trusted, periods):
        return GroundingResult(True)
    if plan is not None and not plan_is_uc03 and summary == _summary(plan, trusted.domain_results, "pass"):
        return GroundingResult(True)
    for detail, language, layout in product(
        ("concise", "standard", "explain"), ("technical", "plain"), ("bullets", "paragraph", "table")
    ):
        presentation = _Presentation(detail=detail, language=language, layout=layout)
        if summary == _render_regenerated_summary(trusted, presentation):
            return GroundingResult(True)
    return GroundingResult(
        False,
        "unsupported_claim",
        "Summary differs from the supported campaign, ROAS, flag, threshold, or source statements.",
    )


def _validate_regeneration_evidence(evidence: EvidenceBundle) -> None:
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
