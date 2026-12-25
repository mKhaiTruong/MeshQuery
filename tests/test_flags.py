"""Sổ công tắc catalog/flags.yaml + src/flags.py: đọc đúng, ghi đè bằng env, lỗi to khi sai, không ai getenv lén."""

import re
from pathlib import Path

import pytest

from src import flags
from src.flags import FlagError, flag, registry

ROOT = Path(__file__).resolve().parents[1]


def test_registry_loads_and_every_flag_resolves():
    specs = registry()
    assert {"llm_kill_switch", "junk_filter", "cascade_model", "rag_sql"} <= set(specs)
    assert all(s.what and s.runbook for s in specs.values())
    assert flags.validate_all().keys() == specs.keys()


@pytest.mark.parametrize(
    ("name", "expected"),
    [("llm_kill_switch", False), ("junk_filter", True), ("rag_sql", False), ("rag_examples", True),
     ("rag_enabled", True), ("question_frames", True), ("dashboard_llm", False), ("business_insights", False),
     ("cascade_model", "gpt-4.1-mini"), ("junk_model", "gpt-4o-mini"), ("rag_max_per_group", 2)],
)
def test_defaults_match_previous_hardcoded_behaviour(monkeypatch, name, expected):
    monkeypatch.delenv(registry()[name].env, raising=False)
    assert flag(name) == expected


def test_shipping_defaults_equal_eval_baseline():
    """flags.yaml default = shipping config = eval baseline: every flag the `baseline` profile pins is its default."""
    from eval.profiles import profile_flags

    pinned = profile_flags("baseline")
    assert {name: registry()[name].default for name in pinned} == pinned


@pytest.mark.parametrize(("raw", "expected"), [("1", True), ("on", True), ("TRUE", True), ("yes", True),
                                               ("0", False), ("off", False), ("False", False), ("no", False)])
def test_bool_env_override(monkeypatch, raw, expected):
    monkeypatch.setenv("PLANNER_JUNK_FILTER", raw)
    assert flag("junk_filter") is expected


def test_empty_env_means_default_except_allow_empty(monkeypatch):
    monkeypatch.setenv("PLANNER_JUNK_FILTER", " ")
    monkeypatch.setenv("PLANNER_JUNK_MODEL", "")
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "")
    assert flag("junk_filter") is True
    assert flag("junk_model") == "gpt-4o-mini"
    assert flag("cascade_model") == ""  # allow_empty: rỗng = tắt cascade


@pytest.mark.parametrize(("env", "raw"), [
    ("PLANNER_JUNK_FILTER", "maybe"), ("PLANNER_RAG_MAX_PER_GROUP", "two"),
    ("LLM_DAILY_USD_ALERT", "1 đô"), ("LLM_DAILY_USD_ALERT", "nan"), ("LLM_DAILY_USD_ALERT", "inf"),
])
def test_invalid_value_fails_loudly(monkeypatch, env, raw):
    monkeypatch.setenv(env, raw)
    with pytest.raises(FlagError):
        flags.validate_all()


def test_unknown_flag_fails_loudly():
    with pytest.raises(FlagError, match="declare it in catalog/flags.yaml"):
        flag("junk_fliter")


def test_no_raw_getenv_for_registered_flags_outside_registry():
    """Mọi cờ đi qua flag(): getenv / environ của biến trong sổ ở src/ (ngoài flags.py) là lỗi."""
    envs = "|".join(re.escape(s.env) for s in registry().values())
    raw = re.compile(rf"(getenv|environ(\.get)?)\s*[\(\[]\s*['\"]({envs})['\"]")
    offenders = [
        f"{path.relative_to(ROOT)}:{n}"
        for path in (ROOT / "src").rglob("*.py") if path.name != "flags.py"
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if raw.search(line)
    ]
    assert offenders == [], f"đọc cờ trực tiếp, hãy dùng src.flags.flag(): {offenders}"


def test_runbook_is_generated_from_registry():
    assert (ROOT / "RUNBOOK.md").read_text(encoding="utf-8") == flags.runbook_markdown(), (
        "RUNBOOK.md lệch catalog/flags.yaml → chạy: python -m src.flags"
    )


def test_env_file_is_read_and_process_env_wins(monkeypatch, tmp_path):
    """.env của dev phải có tác dụng như Settings (lỗi thật: PLANNER_* trong .env bị bỏ qua), env thật vẫn thắng."""
    env_file = tmp_path / ".env"
    env_file.write_text("PLANNER_CASCADE_MODEL=openai/gpt-4.1-mini\nPLANNER_JUNK_FILTER=0\n", encoding="utf-8")
    monkeypatch.setattr(flags, "ENV_FILE", env_file)
    monkeypatch.delenv("PLANNER_CASCADE_MODEL", raising=False)
    monkeypatch.delenv("PLANNER_JUNK_FILTER", raising=False)
    assert flag("cascade_model") == "openai/gpt-4.1-mini"
    assert flag("junk_filter") is False
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "1")
    assert flag("junk_filter") is True


def test_flag_source_env_dotenv_default(monkeypatch, tmp_path):
    """flag_source() nói giá trị lấy từ đâu (fingerprint của eval cần): env thật > .env > mặc định."""
    env_file = tmp_path / ".env"
    env_file.write_text("PLANNER_JUNK_FILTER=0\n", encoding="utf-8")
    monkeypatch.setattr(flags, "ENV_FILE", env_file)
    monkeypatch.delenv("PLANNER_JUNK_FILTER", raising=False)
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    assert flags.flag_source("junk_filter") == ".env"
    assert flags.flag_source("normalize") == "default"
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "1")
    assert flags.flag_source("junk_filter") == "env"
    monkeypatch.setenv("PLANNER_NORMALIZE", "  ")  # rỗng = mặc định (giống flag())
    assert flags.flag_source("normalize") == "default"
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "")  # allow_empty: rỗng là giá trị thật
    assert flags.flag_source("cascade_model") == "env"
    with pytest.raises(FlagError):
        flags.flag_source("no_such_flag")
