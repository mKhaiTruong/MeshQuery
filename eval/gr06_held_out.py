"""Load and replay the frozen GR06.2c dataset without invoking a model."""

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models.schemas import DomainResult, DraftReport, QueryPlan, QueryPlanStatus
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder_adapter import ReportBuilderAdapter

DATASET = Path(__file__).with_name("datasets") / "gr06_insight_held_out_v1.jsonl"


class Expectations(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: tuple[str, ...]
    avoid: tuple[str, ...] = Field(min_length=1)
    abstain: bool


class HeldOutCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[QCRFTU][0-9]{2}$")
    intent: Literal["query_metric", "compare_period", "rank_metric", "filter_metric", "trend_analysis", "UC03"]
    category: Literal["opportunity", "edge", "insufficient_evidence", "abstention"]
    question: str = Field(min_length=1, pattern=r"\S")
    plan: QueryPlan
    raw_evidence: tuple[DomainResult, ...] = Field(min_length=1)
    expected: Expectations

    @model_validator(mode="after")
    def check_case(self):
        if self.plan.status != QueryPlanStatus.APPROVED:
            raise ValueError("A held-out plan must be approved")
        final_op = "flag_roas_gap" if self.intent == "UC03" else self.intent
        if not self.plan.operations or self.plan.operations[-1].op != final_op:
            raise ValueError("A held-out intent must match the approved plan")
        approved = {(query.query_id, query.domain): query.period for query in self.plan.queries}
        actual = {(result.query_id, result.domain) for result in self.raw_evidence}
        if len(actual) != len(self.raw_evidence) or actual != approved.keys():
            raise ValueError("A held-out case needs exactly one raw result per approved query")
        for result in self.raw_evidence:
            period_index = result.columns.index("period")
            if any(row[period_index] != approved[result.query_id, result.domain] for row in result.rows):
                raise ValueError("Raw rows must belong to the approved query period")
        if self.expected.abstain != (self.category == "abstention") or bool(self.expected.valid) == self.expected.abstain:
            raise ValueError("Only abstention cases have no expected findings")
        if any(not finding.strip() for finding in (*self.expected.valid, *self.expected.avoid)):
            raise ValueError("Expected findings cannot be blank")
        return self


def load_held_out() -> tuple[HeldOutCase, ...]:
    """Verify the SHA-256 of the canonical UTF-8/LF version before parsing."""
    data = DATASET.read_bytes().replace(b"\r\n", b"\n")
    checksum, filename = DATASET.with_suffix(".sha256").read_text(encoding="utf-8").split()
    if filename != DATASET.name or hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("Held-out dataset failed SHA-256 verification")
    return tuple(HeldOutCase.model_validate(json.loads(line)) for line in data.splitlines())


def replay_held_out(case: HeldOutCase) -> DraftReport:
    """Build the same deterministic report and evidence for all three approaches."""
    builder = ReportBuilderAdapter(ReconciliationEngine().reconcile, fallback=ReconciledReportBuilder())
    return builder.build(case.plan, case.raw_evidence)
