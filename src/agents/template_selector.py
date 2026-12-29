"""Select and bind the versioned DATA-08 templates."""

import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from src.agents.query_registry import DATA_SCOPE, Domain
from src.models.schemas import PlanParams

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "catalog/template_manifest.yaml"
JOIN_KEYS = ("period", "campaign_id")
WINDOW_PARAMETERS = {"grain", "period_start", "period_end"}
DOMAIN_PARAMETERS = {Domain.MARKETING: {"channels", "exclude_channels"}, Domain.SALES: {"as_of_date"}}
BindValue = date | str | list[str] | None


class TemplateError(ValueError):
    """Invalid SQL bank configuration."""


class ExclusionNotSupportedError(TemplateError):
    """The selected Marketing template lacks the exclusion parameter."""


class Template(BaseModel):
    template_id: str = Field(min_length=1)
    template_version: int = Field(strict=True, ge=1)
    demo_query_id: str = Field(pattern=r"^q_[a-z][a-z0-9_]*_1$")
    domain: Domain
    source: Literal["postgres"]
    kind: Literal["template"]
    sql_file: Path
    output: set[str]
    tables: list[str] = Field(default_factory=list)


class Manifest(BaseModel):
    version: Literal[1]
    intent: Literal["UC03"]
    grain: tuple[Literal["period"], Literal["campaign_id"]]
    parameters: dict[str, dict]
    templates: list[Template] = Field(min_length=1)

    @model_validator(mode="after")
    def check_contract(self):
        expected = {
            "grain": {"type": "enum", "allowed": ["week", "month"], "default": "month"},
            "period_start": {"type": "date", "inclusive": True},
            "period_end": {"type": "date", "exclusive": True},
            "channels": {"type": "string[]", "nullable": True, "default": None},
            "exclude_channels": {"type": "string[]", "nullable": True, "default": None},
        }
        if any(self.parameters.get(name) != definition for name, definition in expected.items()):
            raise ValueError("Invalid window or channel parameter definition")
        as_of = self.parameters.get("as_of_date", {})
        if as_of.get("type") != "date" or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", str(as_of.get("default"))):
            raise ValueError("Invalid as_of_date definition")
        date.fromisoformat(str(as_of["default"]))
        if len({item.demo_query_id for item in self.templates}) != len(self.templates):
            raise ValueError("Duplicate demo query ID")
        if len({(item.template_id, item.template_version) for item in self.templates}) != len(self.templates):
            raise ValueError("Duplicate template version")
        return self


@lru_cache(maxsize=8)
def _read_manifest(path: Path, _modified_ns: int, _size: int) -> Manifest:
    """Parse a manifest once per process and again when the file changes; errors are not kept, the next call retries."""
    return Manifest.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class TemplateSelector:
    def __init__(self, manifest_path: Path = DEFAULT_MANIFEST, *, root: Path = ROOT):
        self.root = root.resolve()
        try:
            stat = manifest_path.stat()
            self.manifest = _read_manifest(manifest_path, stat.st_mtime_ns, stat.st_size)
        except (OSError, UnicodeError, yaml.YAMLError, ValidationError) as exc:
            raise TemplateError("invalid_template_manifest") from exc

    def select(self, domain: Domain, columns: set[str]) -> tuple[Template, str]:
        required = columns.union(JOIN_KEYS)
        matches = [item for item in self.manifest.templates if item.domain == domain and required <= item.output]
        if len(matches) != 1:
            raise TemplateError(f"missing_or_ambiguous_template:{domain}")
        template = matches[0]
        directory = (self.root / "golden/sql").resolve()
        path = (self.root / template.sql_file).resolve()
        if template.sql_file.is_absolute() or not path.is_relative_to(directory) or path.suffix != ".sql":
            raise TemplateError("invalid_template_path")
        try:
            sql = path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError) as exc:
            raise TemplateError("unreadable_template") from exc

        # The current bank uses named binds outside string literals and has no SQL comments.
        unquoted = re.sub(r"""'(?:''|[^'])*'|(?:"(?:""|[^"])*")""", "", sql)
        names = set(re.findall(r"(?<!:):([a-zA-Z_]\w*)", unquoted))
        expected = WINDOW_PARAMETERS | DOMAIN_PARAMETERS[domain]
        if domain == Domain.MARKETING and names == expected - {"exclude_channels"}:
            raise ExclusionNotSupportedError("template_exclusion_not_supported")
        if names != expected:
            raise TemplateError("template_bind_parameters_mismatch")
        return template, sql

    def bind(self, domain: Domain, params: PlanParams, start: date, end: date) -> dict[str, BindValue]:
        bind: dict[str, BindValue] = {"grain": params.grain, "period_start": start, "period_end": end}
        if domain == Domain.MARKETING:
            bind["channels"] = params.channels
            bind["exclude_channels"] = params.exclude_channels
        else:
            scope = DATA_SCOPE.get()  # a shop's refunds count up to the last day of its own files, not up to the company's snapshot
            bind["as_of_date"] = scope.as_of if scope else date.fromisoformat(str(self.manifest.parameters["as_of_date"]["default"]))
        return bind
