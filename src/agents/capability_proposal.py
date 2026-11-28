"""Internal integration handoff. Contains source requirements, never SQL or bindings."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from src.agents.capability_parameters import RankingParameters, ThresholdParameters
from src.agents.capability_registry import CapabilityOperation, MetricScope
from src.agents.query_registry import Domain, PlannerIntent


class ProposalWindow(BaseModel):
    model_config = ConfigDict(frozen=True)
    period: str
    start: date
    end: date


class CapabilityProposal(BaseModel):
    model_config = ConfigDict(frozen=True)
    availability: Literal["integration_pending"] = "integration_pending"
    capability: PlannerIntent
    metric: str
    domains: tuple[Domain, ...]
    grain: Literal["week", "month"]
    windows: tuple[ProposalWindow, ...]
    required_columns: dict[Domain, tuple[str, ...]]
    channels: tuple[str, ...] = ()
    exclude_channels: tuple[str, ...] = ()
    operation: CapabilityOperation
    metric_scope: MetricScope
    ranking: RankingParameters | None = None
    threshold: ThresholdParameters | None = None
