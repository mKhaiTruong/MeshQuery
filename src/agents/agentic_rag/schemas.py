"""Versioned schemas for business metadata. They convey no execution authority."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Version = Annotated[int, Field(strict=True, ge=1)]
Category = Literal["glossary", "metric", "use_case", "domain_metadata", "capability_policy", "question_example"]
KnowledgeRole = Literal["manager", "analyst"]


class KnowledgeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class KnowledgeAlias(KnowledgeModel):
    text: Text
    ambiguous: bool = Field(strict=True)


class SourceReference(KnowledgeModel):
    path: Text
    locator: Text


class KnowledgeDocument(KnowledgeModel):
    document_id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+$")]
    title: Text
    content: Text
    category: Category
    domains: tuple[Domain, ...] = Field(min_length=1)
    related_intents: tuple[PlannerIntent, ...]
    related_metrics: tuple[Text, ...]
    aliases: tuple[KnowledgeAlias, ...]
    source_refs: tuple[SourceReference, ...] = Field(min_length=1)
    owner: Text
    version: Version
    approval_status: Literal["pending_review", "approved"]
    access_scope: Literal["manager_analyst", "analyst_only"]
    capabilities: tuple[PlannerIntent, ...] = ()
    integration_status: Literal["runtime_supported", "integration_pending", "domain_dependent"] | None = None

    @model_validator(mode="after")
    def check_references(self) -> Self:
        for field in ("domains", "related_intents", "related_metrics", "capabilities"):
            values = getattr(self, field)
            if len(values) != len(set(values)):
                raise ValueError(f"Duplicate values in {field}")
        for metric in self.related_metrics:
            if metric not in METRIC_REGISTRY:
                raise ValueError(f"Unknown metric: {metric}")
            if not METRIC_REGISTRY[metric].domains.issubset(self.domains):
                raise ValueError(f"Missing registry domains for metric: {metric}")
        if self.category == "metric" and (
            len(self.related_metrics) != 1 or set(self.domains) != METRIC_REGISTRY[self.related_metrics[0]].domains
        ):
            raise ValueError("Metric documents require one registered metric and its exact domains")
        if bool(self.capabilities) != (self.category == "capability_policy"):
            raise ValueError("Only capability policies declare capability IDs, and each must declare at least one")
        if not set(self.capabilities).issubset(CAPABILITY_REGISTRY):
            raise ValueError("Capability IDs must be registered for execution")
        if not set(self.capabilities).issubset(self.related_intents):
            raise ValueError("Capability IDs must also be listed in related_intents")
        if self.integration_status == "runtime_supported" and (
            not self.related_intents
            or any(CAPABILITY_REGISTRY[intent].availability(set(self.domains)) != "runtime_supported"
                   for intent in self.related_intents)
        ):
            raise ValueError("Knowledge cannot mark an unavailable capability as runtime supported")
        alias_keys = {" ".join(alias.text.casefold().split()) for alias in self.aliases}
        if len(alias_keys) != len(self.aliases):
            raise ValueError("Duplicate aliases")
        if any(alias.ambiguous for alias in self.aliases) and (self.related_intents or self.capabilities):
            raise ValueError("Ambiguous aliases cannot be mapped to an intent or capability")
        return self


class KnowledgeFile(KnowledgeModel):
    schema_version: Literal[1]
    bundle_version: Version
    documents: tuple[KnowledgeDocument, ...] = Field(min_length=1)
