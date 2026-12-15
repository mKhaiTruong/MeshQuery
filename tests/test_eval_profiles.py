"""catalog/eval_profiles.yaml + eval/profiles.py: profiles validated against the flags registry, applied over .env."""

import pytest

from eval import profiles
from eval.profiles import ProfileError, apply_profile, profile_flags
from src import flags
from src.flags import flag, registry


@pytest.fixture
def isolated_env(monkeypatch):
    """apply_profile writes os.environ: register every flag env with monkeypatch so it is restored afterwards."""
    for spec in registry().values():
        monkeypatch.delenv(spec.env, raising=False)
    return monkeypatch


@pytest.fixture
def profiles_file(monkeypatch, tmp_path):
    def write(text):
        path = tmp_path / "eval_profiles.yaml"
        path.write_text(text, encoding="utf-8")
        monkeypatch.setattr(profiles, "PROFILES_PATH", path)
        profiles.profiles.cache_clear()
        return path

    yield write
    profiles.profiles.cache_clear()


def test_shipped_profiles_load():
    loaded = profiles.profiles()
    assert {"baseline", "mini_only", "rag_off"} <= set(loaded)
    base = loaded["baseline"]
    assert base["rag_enabled"] is True and base["rag_examples"] is True and base["cascade_model"] == "gpt-4.1-mini"
    assert loaded["mini_only"] == {**base, "cascade_model": "", "junk_filter": False}
    assert loaded["rag_off"] == {**base, "rag_enabled": False, "rag_examples": False}


@pytest.mark.parametrize(
    ("text", "match"),
    [("p:\n  what: x\n  flags: {rag_enabeld: on}\n", "unknown flag 'rag_enabeld'"),
     ("p:\n  what: x\n  flags: {rag_enabled: maybe}\n", "not a valid bool"),
     ("p:\n  what: x\n  flags: {rag_max_per_group: two}\n", "not a valid int"),
     ("p:\n  what: x\n  flags: {junk_model: ''}\n", "cannot be empty"),
     ("p:\n  what: x\n  extends: nope\n  flags: {}\n", "unknown profile 'nope'"),
     ("a:\n  what: x\n  extends: b\nb:\n  what: y\n  extends: a\n", "extends cycle"),
     ("p:\n  flags: {}\n", "needs 'what'")],
)
def test_bad_profiles_fail_loudly(profiles_file, text, match):
    profiles_file(text)
    with pytest.raises(ProfileError, match=match):
        profiles.profiles()


def test_unknown_profile_name():
    with pytest.raises(ProfileError, match="unknown eval profile 'basline'"):
        profile_flags("basline")


def test_profile_beats_env_file_and_process_env(isolated_env, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("PLANNER_RAG_ENABLED=0\nPLANNER_CASCADE_MODEL=gpt-4o\n", encoding="utf-8")
    isolated_env.setattr(flags, "ENV_FILE", env_file)
    isolated_env.setenv("PLANNER_RAG_EXAMPLES", "0")
    assert flag("rag_enabled") is False and flag("rag_examples") is False

    pinned = apply_profile("baseline")
    assert {name: flag(name) for name in pinned} == pinned
    assert flag("rag_enabled") is True and flag("rag_examples") is True and flag("cascade_model") == "gpt-4.1-mini"


def test_mini_only_empties_cascade(isolated_env):
    apply_profile("mini_only")
    assert flag("cascade_model") == "" and flag("junk_filter") is False and flag("rag_examples") is True
