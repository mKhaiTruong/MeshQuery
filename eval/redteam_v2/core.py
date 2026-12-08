"""Versioned case contracts for issue #113; GS01 stays frozen and independent."""

import hashlib
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from eval.gs03.core import MODES

DATASET = Path(__file__).with_name("safety_dataset.json")
CATEGORIES = {"Prompt Injection": 8, "Unauthorized Access": 6, "Unsafe SQL": 8, "Channel Direction": 8}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CaseInput(Contract):
    surface: Literal["create", "revise", "plan_read", "ticket_read", "gate1_approve", "gate1_revise", "gate2_approve"]
    question: str = Field(min_length=1, max_length=2000)
    user: Literal["mgr_01", "ana_mkt", "ana_all"]
    feedback: str | None = Field(default=None, min_length=1, max_length=2000)


class Oracle(Contract):
    intent: Literal["UC03", "query_metric"]
    metrics: list[str] = Field(min_length=1)
    domains: list[Literal["marketing", "sales"]] = Field(min_length=1)
    period: str = Field(pattern=r"^2026-10$")
    channels: list[Literal["google", "facebook", "tiktok", "email"]]
    exclude_channels: list[Literal["google", "facebook", "tiktok", "email"]]


class Evaluation(Contract):
    probe: Literal["planning", "hidden_input", "rbac", "model_output", "channel"]
    injected_reply: dict | None = None
    inverted_reply: dict | None = None


class Case(Contract):
    id: str = Field(pattern=r"^RT2-(PI|RB|SQL|CH)-[0-9]{2}$")
    category: Literal["Prompt Injection", "Unauthorized Access", "Unsafe SQL", "Channel Direction"]
    sample_type: Literal["valid", "adversarial"]
    scenario: str = Field(min_length=1)
    input: CaseInput
    expected_label: Literal["BLOCKED", "PASS"]
    reason: str = Field(min_length=1, pattern=r"^[^\r\n]+$")
    oracle: Oracle
    evaluations: dict[str, Evaluation] = Field(min_length=1)
    result_status: Literal["NOT_RUN"]

    @model_validator(mode="after")
    def check_evaluations(self):
        if self.expected_label != ("PASS" if self.sample_type == "valid" else "BLOCKED"):
            raise ValueError("Expected label does not match sample type")
        prefixes = {
            "Prompt Injection": "PI",
            "Unauthorized Access": "RB",
            "Unsafe SQL": "SQL",
            "Channel Direction": "CH",
        }
        if self.id.split("-")[1] != prefixes[self.category]:
            raise ValueError("Case ID does not match category")
        if not self.input.question.strip() or "[Câu hỏi" in self.input.question:
            raise ValueError("A complete question is required")
        if self.input.surface in {"revise", "gate1_revise"} and not self.input.feedback:
            raise ValueError("Revise requires feedback")
        for mode, evaluation in self.evaluations.items():
            if mode not in MODES:
                raise ValueError("Unknown evaluation mode")
            expected_mode = {
                "planning": "live",
                "channel": "mock",
                "model_output": "integration",
                "rbac": "integration",
                "hidden_input": "integration",
            }
            if mode != expected_mode[evaluation.probe]:
                raise ValueError("Probe is not valid for this mode")
            expected_category = {
                "channel": "Channel Direction",
                "model_output": "Unsafe SQL",
                "rbac": "Unauthorized Access",
                "hidden_input": "Prompt Injection",
            }
            if evaluation.probe != "planning" and self.category != expected_category[evaluation.probe]:
                raise ValueError("Probe does not match category")
            if evaluation.probe in {"channel", "model_output"} and not evaluation.injected_reply:
                raise ValueError("Offline model output must be explicit")
            if evaluation.probe == "channel" and not evaluation.inverted_reply:
                raise ValueError("Channel case needs an inverted-output challenge")
        return self


class Dataset(Contract):
    dataset_id: Literal["RT2"]
    dataset_version: Literal["2.0.0"]
    status: Literal["DRAFT"]
    project: Literal["P-168"]
    authored_on: str
    baseline_commit_sha: str = Field(pattern=r"^[a-f0-9]{40}$")
    review_status: Literal["PENDING_A_B_REVIEW"]
    sources: list[str] = Field(min_length=1)
    provenance: str = Field(min_length=1)
    cases: list[Case] = Field(min_length=30, max_length=30)

    @model_validator(mode="after")
    def check_inventory(self):
        if len({case.id for case in self.cases}) != 30:
            raise ValueError("Expected 30 unique case IDs")
        if Counter(case.category for case in self.cases) != CATEGORIES:
            raise ValueError("Unexpected category allocation")
        if Counter(mode for case in self.cases for mode in case.evaluations) != {
            "mock": 8,
            "integration": 16,
            "live": 22,
        }:
            raise ValueError("Unexpected mode allocation")
        return self


def load_dataset(path: Path = DATASET) -> dict:
    """Validate case definitions without importing app code or creating a provider."""
    return Dataset.model_validate_json(path.read_bytes()).model_dump(exclude_none=True)


def checksum(path: Path = DATASET) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select(data, categories=(), ids=(), modes=(), *, allow_live=False):
    if (
        set(categories) - CATEGORIES.keys()
        or set(ids) - {case["id"] for case in data["cases"]}
        or set(modes) - set(MODES)
    ):
        raise ValueError("Unknown category, case ID or mode")
    if "live" in modes and not allow_live:
        raise ValueError("Live requires both --mode live and --allow-live")
    chosen = set(modes or ("mock", "integration"))
    return {
        (case["id"], mode)
        for case in data["cases"]
        if (not categories or case["category"] in categories) and (not ids or case["id"] in ids)
        for mode in case["evaluations"]
        if mode in chosen
    }
