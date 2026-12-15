"""Feature flags: one registry (``catalog/flags.yaml``), one accessor.

    from src.flags import flag
    if flag("junk_filter"): ...

Resolution per call: process environment > ``.env`` file (same file pydantic ``Settings`` reads) > registry
``default``. The registry and ``.env`` are read once; the process environment on every call, so tests
(``monkeypatch.setenv``) and a restarted process see changes. Tests set ``ENV_FILE = None`` (tests/conftest.py) so a
developer's real ``.env`` never leaks into them.
An unknown flag name or an invalid value raises ``FlagError`` instead of silently counting as off; ``validate_all``
runs at app startup so a typo in Railway / ``.env`` stops the deploy rather than a request.
"""

import math
from dataclasses import dataclass
from functools import cache
from os import getenv
from pathlib import Path

import dotenv
import yaml

FLAGS_PATH = Path(__file__).resolve().parents[1] / "catalog" / "flags.yaml"
ENV_FILE: Path | None = Path(__file__).resolve().parents[1] / ".env"
_TRUE = {"1", "true", "on", "yes"}
_FALSE = {"0", "false", "off", "no"}
FlagValue = bool | str | int | float


class FlagError(ValueError):
    """Unknown flag, malformed registry entry, or an environment value that does not fit the flag's type."""


@dataclass(frozen=True)
class FlagSpec:
    """One registry entry."""

    name: str
    env: str
    type: str
    default: FlagValue
    what: str
    runbook: str
    allow_empty: bool = False
    secret: bool = False  # value never shown by snapshot() (/monitor/flags, startup log)


def _parse(spec: FlagSpec, raw: object, source: str) -> FlagValue:
    if spec.type == "bool":
        if isinstance(raw, bool):  # YAML on/off are already booleans
            return raw
        text = str(raw).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
    elif spec.type == "int":
        try:
            return int(str(raw).strip())
        except ValueError:
            pass
    elif spec.type == "float":
        try:
            value = float(str(raw).strip())
        except ValueError:
            pass
        else:
            if math.isfinite(value):
                return value
    elif spec.type == "str":
        return str(raw).strip()
    raise FlagError(f"{source}: {raw!r} is not a valid {spec.type} for flag {spec.name!r}")


@cache
def registry() -> dict[str, FlagSpec]:
    """All flags from ``catalog/flags.yaml``, validated (types, defaults, unique env names)."""
    data = yaml.safe_load(FLAGS_PATH.read_text(encoding="utf-8"))
    specs: dict[str, FlagSpec] = {}
    for name, entry in data.items():
        missing = {"env", "type", "default", "what", "runbook"} - set(entry)
        if missing:
            raise FlagError(f"flags.yaml: {name} is missing {sorted(missing)}")
        if entry["type"] not in {"bool", "str", "int", "float"}:
            raise FlagError(f"flags.yaml: {name} has unknown type {entry['type']!r}")
        spec = FlagSpec(name=name, **entry)
        specs[name] = FlagSpec(**{**spec.__dict__, "default": _parse(spec, spec.default, f"flags.yaml:{name}")})
    envs = [s.env for s in specs.values()]
    if len(envs) != len(set(envs)):
        raise FlagError("flags.yaml: two flags share one env variable")
    return specs


def parse_value(name: str, raw: object, source: str) -> FlagValue:
    """``raw`` parsed as flag ``name``'s type (for other registries that set flags, e.g. eval profiles).

    Raises:
        FlagError: unknown name, a value that does not fit the type, or empty for a flag without ``allow_empty``.
    """
    try:
        spec = registry()[name]
    except KeyError:
        raise FlagError(f"{source}: unknown flag {name!r}; declare it in catalog/flags.yaml") from None
    value = _parse(spec, raw, source)
    if value == "" and not spec.allow_empty:
        raise FlagError(f"{source}: flag {name!r} cannot be empty (empty means 'use the default')")
    return value


@cache
def _env_file_values(path: Path) -> dict[str, str | None]:
    return dotenv.dotenv_values(path) if path.is_file() else {}


def _raw(env: str) -> str | None:
    value = getenv(env)
    if value is None and ENV_FILE is not None:
        value = _env_file_values(ENV_FILE).get(env)
    return value


def flag(name: str) -> FlagValue:
    """Current value of flag ``name``: env (process, then ``.env``) if set and non-empty, else the registry default.

    Raises:
        FlagError: unknown name, or the env value does not parse as the flag's type.
    """
    try:
        spec = registry()[name]
    except KeyError:
        raise FlagError(f"unknown flag {name!r}; declare it in catalog/flags.yaml") from None
    raw = _raw(spec.env)
    if raw is None:
        return spec.default
    if not raw.strip():
        return "" if spec.allow_empty else spec.default
    return _parse(spec, raw, spec.env)


def flag_source(name: str) -> str:
    """Where ``flag(name)`` got its value: ``"env"`` (process), ``".env"`` (file) or ``"default"`` (registry).

    A blank env value counts as ``"default"`` unless the flag is ``allow_empty`` (same rule as ``flag``).
    """
    try:
        spec = registry()[name]
    except KeyError:
        raise FlagError(f"unknown flag {name!r}; declare it in catalog/flags.yaml") from None
    process = getenv(spec.env)
    raw, source = (process, "env") if process is not None else (_raw(spec.env), ".env")
    if raw is None or (not raw.strip() and not spec.allow_empty):
        return "default"
    return source


def snapshot() -> dict[str, FlagValue]:
    """Every flag's effective value (for the monitor endpoint and startup log); ``secret`` flags show ``***`` if set."""
    values = {name: flag(name) for name in registry()}
    return {name: ("***" if value else "") if registry()[name].secret else value for name, value in values.items()}


def validate_all() -> dict[str, FlagValue]:
    """Resolve every flag once; raises ``FlagError`` on the first bad value. Called at app startup."""
    return snapshot()


def runbook_markdown() -> str:
    """RUNBOOK.md body generated from the registry (never drifts from the code)."""
    lines = [
        "# 🚨 Runbook: triệu chứng → công tắc",
        "",
        "_Sinh tự động từ `catalog/flags.yaml` bằng `python -m src.flags`. Đừng sửa tay._",
        "",
        "Đổi biến môi trường trên Railway (hoặc `.env`) rồi restart; không cần sửa code / deploy.",
        "",
        "**Luật:** cột *Mặc định* = cấu hình shipping = cấu hình eval baseline (AR12 / HO1 live đo đúng các giá trị này).",
        "Env / `.env` chỉ để ghi đè local hoặc khẩn cấp; ghi đè lâu dài = app lệch baseline → đổi default + đo lại.",
        "",
        "| Cờ | Biến môi trường | Mặc định | Làm gì | Khi nào đụng tới |",
        "|---|---|---|---|---|",
    ]
    for spec in registry().values():
        default = {True: "bật", False: "tắt"}.get(spec.default, spec.default) if spec.type == "bool" else spec.default
        lines.append(f"| `{spec.name}` | `{spec.env}` | {default} | {spec.what} | {spec.runbook} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    (FLAGS_PATH.parents[1] / "RUNBOOK.md").write_text(runbook_markdown(), encoding="utf-8")
    print("RUNBOOK.md written")
