"""Eval profiles: one registry (``catalog/eval_profiles.yaml``), one accessor.

    from eval.profiles import apply_profile
    apply_profile("baseline")   # before any flag is read; beats .env

A profile pins flags from ``catalog/flags.yaml`` so two eval runs measure the same config (2026-12-15: a live
smoke ran with RAG off from ``.env`` while the baseline had it on -> fake regressions). Unknown profile / flag
names, values that do not fit the flag's type, and ``extends`` cycles raise ``ProfileError`` at load.
"""

import os
from functools import cache
from pathlib import Path

import yaml

from src.flags import FlagError, FlagValue, flag, parse_value, registry

PROFILES_PATH = Path(__file__).resolve().parents[1] / "catalog" / "eval_profiles.yaml"


class ProfileError(ValueError):
    """Unknown profile, malformed entry, or a flag the registry does not know / cannot parse."""


def _resolve(name: str, data: dict, seen: tuple[str, ...] = ()) -> dict[str, FlagValue]:
    if name not in data:
        raise ProfileError(f"eval_profiles.yaml: unknown profile {name!r}; known: {sorted(data)}")
    if name in seen:
        raise ProfileError(f"eval_profiles.yaml: extends cycle {' -> '.join((*seen, name))}")
    entry = data[name] or {}
    extra = set(entry) - {"what", "extends", "flags"}
    if extra or not entry.get("what") or not isinstance(entry.get("flags", {}), dict):
        raise ProfileError(f"eval_profiles.yaml: {name} needs 'what' + 'flags' mapping (unexpected keys {sorted(extra)})")
    flags = _resolve(entry["extends"], data, (*seen, name)) if entry.get("extends") else {}
    for flag_name, raw in (entry.get("flags") or {}).items():
        try:
            flags[flag_name] = parse_value(flag_name, raw, f"eval_profiles.yaml:{name}.{flag_name}")
        except FlagError as exc:
            raise ProfileError(str(exc)) from None
    return flags


@cache
def profiles() -> dict[str, dict[str, FlagValue]]:
    """{profile: {flag: value}} with ``extends`` merged, all validated against the flags registry."""
    data = yaml.safe_load(PROFILES_PATH.read_text(encoding="utf-8")) or {}
    return {name: _resolve(name, data) for name in data}


def profile_flags(name: str) -> dict[str, FlagValue]:
    """Pinned flags of profile ``name``; ``ProfileError`` if unknown."""
    try:
        return dict(profiles()[name])
    except KeyError:
        raise ProfileError(f"unknown eval profile {name!r}; declare it in catalog/eval_profiles.yaml "
                           f"(known: {sorted(profiles())})") from None


def _env_text(value: FlagValue) -> str:
    return ("1" if value else "0") if isinstance(value, bool) else str(value)


def apply_profile(name: str) -> dict[str, FlagValue]:
    """Write profile ``name``'s flags into ``os.environ`` (process env beats ``.env``; child processes inherit it).

    Returns the pinned flags. Raises ``ProfileError`` if any flag then still resolves to something else.
    """
    pinned = profile_flags(name)
    for flag_name, value in pinned.items():
        os.environ[registry()[flag_name].env] = _env_text(value)
    if drift := profile_drift(pinned):
        raise ProfileError(f"profile {name!r} did not take effect: {drift} (now, profile)")
    return pinned


def profile_drift(pinned: dict[str, FlagValue]) -> dict[str, tuple[FlagValue, FlagValue]]:
    """Flags whose effective value differs from ``pinned`` -> {name: (now, pinned)}."""
    return {name: (flag(name), want) for name, want in pinned.items() if flag(name) != want}
