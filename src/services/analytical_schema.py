"""Internal contracts for analytical facts and future grounded report content."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.agents.query_registry import Domain

FactState = Literal["observed", "missing", "undefined", "imputed_zero", "includes_imputation"]
Relation = Literal[
    "eq", "gt", "gte", "lt", "lte", "difference", "member_of", "ordered_before", "asserts", "ratio", "share",
    "peak", "trough",
]
FactUnit = Literal["VND", "ratio", "count", "position", "boolean"]
FactKind = Literal[
    "metric_value", "total", "rank", "filter_threshold", "match_count",
    "base_value", "target_value", "difference", "median", "eligible_count", "low_ratio", "uc03_flag",
    "excluded_value", "directional_change_total",
]
ClaimOperation = Literal[
    "assertion", "comparison", "difference", "ratio", "contribution_share", "threshold", "ranking", "trend",
    "endpoint_change", "roas_gap", "reversal", "threshold_relation", "uc03_condition", "change_share",
]


class _InternalModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FactValue(_InternalModel):
    value: Decimal | None = Field(allow_inf_nan=False)
    state: FactState = "observed"

    @model_validator(mode="after")
    def check_state(self):
        if (self.value is None) != (self.state in {"missing", "undefined"}):
            raise ValueError("Only missing or undefined measures have no numeric value")
        if self.state == "imputed_zero" and self.value != 0:
            raise ValueError("An imputed zero must equal zero")
        return self


class FactSource(_InternalModel):
    query_id: str = Field(min_length=1)
    domain: Domain
    period: str
    role: Literal["value", "numerator", "denominator", "base", "target", "population"]


class AnalyticalScope(_InternalModel):
    plan_key: str
    plan_revision: int = Field(ge=1)
    intent: Literal["query_metric", "compare_period", "rank_metric", "filter_metric", "trend_analysis", "UC03"]
    domains: tuple[Domain, ...]
    periods: tuple[str, ...] = Field(min_length=1)
    channels: tuple[str, ...] = ()
    exclude_channels: tuple[str, ...] = ()
    metric_scope: Literal["total", "campaign"] | None = None
    rank_limit: int | None = Field(default=None, ge=1)
    rank_direction: Literal["asc", "desc"] | None = None


class AnalyticalFact(_InternalModel):
    fact_id: str = Field(min_length=1)
    kind: FactKind
    metric: str
    subject: str = Field(min_length=1)
    subject_kind: Literal["campaign", "population"]
    periods: tuple[str, ...] = Field(min_length=1)
    scope: AnalyticalScope
    unit: FactUnit
    measure: FactValue | None = None
    numerator: FactValue | None = None
    denominator: FactValue | None = None
    relation: Relation | None = None
    decision: bool | None = None
    provenance: tuple[FactSource, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def check_measure(self):
        if self.unit == "boolean":
            if self.decision is None or self.measure is not None:
                raise ValueError("A boolean fact requires a decision")
        elif self.measure is None or self.decision is not None:
            raise ValueError("A numeric fact requires a measure")
        if (self.numerator is None) != (self.denominator is None):
            raise ValueError("Ratio inputs must be supplied together")
        return self


class AnalyticalFactSet(_InternalModel):
    schema_version: Literal[1] = 1
    evidence_id: str
    scope: AnalyticalScope
    facts: tuple[AnalyticalFact, ...]


class ClaimOperand(_InternalModel):
    """Explicit interpretation of a fact reference, in the order used by the claim."""

    kind: FactKind
    metric: str
    subject: str = Field(min_length=1)
    subject_kind: Literal["campaign", "population"]
    periods: tuple[str, ...] = Field(min_length=1)
    unit: FactUnit
    provenance: tuple[FactSource, ...] = Field(min_length=1)


class ClaimRatioInputs(_InternalModel):
    """Named operands for a ratio whose components already belong to one fact."""

    numerator_metric: str
    denominator_metric: str
    numerator: FactValue
    denominator: FactValue


class AnalyticalClaim(_InternalModel):
    """Candidate relationship with ordered operands. This schema does not verify truth."""

    claim_id: str = Field(min_length=1)
    relation: Relation
    fact_ids: tuple[str, ...] = Field(min_length=1)
    operation: ClaimOperation | None = None
    evidence_id: str | None = None
    operands: tuple[ClaimOperand, ...] = ()
    expected: FactValue | None = None
    expected_decision: bool | None = None
    result_metric: str | None = None
    result_unit: FactUnit | None = None
    ratio_inputs: ClaimRatioInputs | None = None
    allow_imputed: bool = False

    @model_validator(mode="after")
    def check_references(self):
        if any(not key.strip() for key in self.fact_ids) or len(set(self.fact_ids)) != len(self.fact_ids):
            raise ValueError("Claim fact references must be nonempty and distinct")
        if len(self.fact_ids) < 2 and self.relation not in {"asserts", "ratio"}:
            raise ValueError("A relationship requires at least two facts")
        return self


class GroundedContent(_InternalModel):
    """Reserved server-side record for a future claim validator and approved content."""

    schema_version: Literal[1] = 1
    policy_version: str = Field(min_length=1)
    report_id: str = Field(min_length=1)
    draft_revision: int = Field(ge=1)
    plan_revision: int = Field(ge=1)
    evidence_id: str = Field(min_length=1)
    claims: tuple[AnalyticalClaim, ...]
    content: str = Field(min_length=1, pattern=r"\S")
