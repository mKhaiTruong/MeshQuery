"""eval/fingerprint.py: mỗi report eval mang dấu vân tay cấu hình; compare in khác biệt (no LLM, no network)."""

import json
from types import SimpleNamespace

from eval import fingerprint as fp
from eval.ar12 import act_eval
from src.flags import registry


def test_fingerprint_has_every_flag_and_masks_secrets(monkeypatch):
    monkeypatch.setenv("ALERT_DISCORD_WEBHOOK", "https://discord.example/hook/SECRET")
    data = fp.fingerprint()
    assert set(data["flags"]) == set(registry())
    secrets = [name for name, spec in registry().items() if spec.secret]
    assert secrets, "registry should have at least one secret flag"
    for name in secrets:
        assert data["flags"][name]["value"] == "***"
    assert data["flags"]["alert_discord_webhook"]["source"] == "env"
    assert "SECRET" not in json.dumps(data)
    assert set(data["models"]) >= {"planner", "cascade", "embedding", "llm_base_host"}
    assert set(data["git"]) == {"sha", "dirty"}
    assert any(k.startswith("prompts/") for k in data["hashes"])
    assert any(k.endswith("planner_examples.yaml") for k in data["hashes"])
    json.dumps(data)  # JSON-able


def test_flag_source_env_vs_default(monkeypatch):
    monkeypatch.delenv("PLANNER_JUNK_FILTER", raising=False)
    assert fp.flags_block()["junk_filter"] == {"value": True, "source": "default"}
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "0")
    assert fp.flags_block()["junk_filter"] == {"value": False, "source": "env"}


def test_base_url_keeps_host_only(monkeypatch):
    settings = SimpleNamespace(llm_base_url="https://user:key@openrouter.ai/api/v1?k=x", planner_llm="openai",
                               model_classify="openai/gpt-4o-mini")
    monkeypatch.setattr("src.config.get_settings", lambda: settings)
    models = fp.models_block()
    assert models["llm_base_host"] == "openrouter.ai"
    assert models["planner"] == "openai/gpt-4o-mini"


def test_hashes_change_when_a_file_changes(tmp_path):
    (tmp_path / "prompts").mkdir()
    (tmp_path / "catalog").mkdir()
    prompt = tmp_path / "prompts" / "planner.md"
    prompt.write_text("v1", encoding="utf-8")
    (tmp_path / "catalog" / "flags.yaml").write_text("a: 1", encoding="utf-8")
    dataset = tmp_path / "set.yaml"
    dataset.write_text("cases: []", encoding="utf-8")
    before = fp.hashes_block(dataset, root=tmp_path)
    assert len(before["prompts/planner.md"]) == 12
    prompt.write_text("v2", encoding="utf-8")
    after = fp.hashes_block(dataset, root=tmp_path)
    assert before["prompts/planner.md"] != after["prompts/planner.md"]
    assert before["catalog/flags.yaml"] == after["catalog/flags.yaml"]
    assert before["dataset:set.yaml"] == after["dataset:set.yaml"]


def test_git_dirty_ignores_eval_results(monkeypatch):
    outputs = {"rev-parse": "abc123\n", "status": " M eval/ar12/results/x.json\n?? eval/ho1/results/y.json\n"}

    def fake_run(cmd, **_):
        return SimpleNamespace(stdout=outputs[cmd[1]])

    monkeypatch.setattr(fp.subprocess, "run", fake_run)
    assert fp.git_block() == {"sha": "abc123", "dirty": False}
    outputs["status"] += " M src/flags.py\n"
    assert fp.git_block()["dirty"] is True


def _report(flags=None, hashes=None, models=None, sha="a", dirty=False):
    return {"fingerprint": {"flags": flags or {}, "hashes": hashes or {}, "models": models or {},
                            "git": {"sha": sha, "dirty": dirty}}}


def test_config_diff_identical_except_git_sha():
    flags = {"rag_enabled": {"value": True, "source": "env"}}
    lines = fp.config_diff_lines(_report(flags, sha="a"), _report(flags, sha="b"))
    assert lines == ["⚙️ config: identical (except git sha)"]


def test_config_diff_lists_flags_hashes_models():
    base = _report({"rag_enabled": {"value": True, "source": "env"}}, {"prompts/planner.md": "aaa"},
                   {"cascade": "gpt-4.1-mini"})
    new = _report({"rag_enabled": {"value": False, "source": ".env"}}, {"prompts/planner.md": "bbb"},
                  {"cascade": None}, dirty=True)
    text = "\n".join(fp.config_diff_lines(base, new))
    assert "flag rag_enabled: True (env) → False (.env)" in text
    assert "hash prompts/planner.md: aaa → bbb" in text
    assert "model cascade: gpt-4.1-mini → None" in text
    assert "git dirty: new" in text


def test_config_diff_falls_back_for_old_baseline():
    old = {"rag": {"PLANNER_RAG_ENABLED": "1", "PLANNER_RAG_EXAMPLES": "1"}, "cascade_model": "gpt-4.1-mini"}
    new = {**_report(), "rag": {"PLANNER_RAG_ENABLED": "0", "PLANNER_RAG_EXAMPLES": "1"},
           "cascade_model": "gpt-4.1-mini"}
    lines = fp.config_diff_lines(old, new)
    assert "no fingerprint" in lines[0]
    assert any("PLANNER_RAG_ENABLED: 1 → 0" in line for line in lines)


def test_compare_prints_config_diff_before_verdict(tmp_path, capsys):
    base = {**_report({"rag_examples": {"value": True, "source": "env"}}), "summary": {},
            "cases": [{"source_id": "N01", "verdict": "PASS"}]}
    new = {**_report({"rag_examples": {"value": False, "source": ".env"}}), "summary": {},
           "cases": [{"source_id": "N01", "verdict": "PASS"}]}
    (tmp_path / "b.json").write_text(json.dumps(base), encoding="utf-8")
    (tmp_path / "n.json").write_text(json.dumps(new), encoding="utf-8")
    (tmp_path / "c.yaml").write_text("N01: green\n", encoding="utf-8")
    act_eval.compare(SimpleNamespace(baseline=str(tmp_path / "b.json"), new=str(tmp_path / "n.json"),
                                     colors=str(tmp_path / "c.yaml")))
    out = capsys.readouterr().out
    assert "flag rag_examples: True (env) → False (.env)" in out
    assert out.index("⚙️ config diff") < out.index("VERDICT:")


def test_non_behaviour_flags_are_info_only():
    from eval.fingerprint import NON_BEHAVIOUR_FLAGS, config_diff_lines
    from src.flags import registry

    assert NON_BEHAVIOUR_FLAGS <= set(registry())  # renamed flag → this list must follow
    fp = lambda v: {"fingerprint": {"flags": {"rag_embedding_cache_dir": {"value": v, "source": "env"}},  # noqa: E731
                                    "hashes": {}, "models": {}, "git": {}}}
    lines = config_diff_lines(fp(""), fp("/tmp/cache"))
    assert any("ℹ️ flag rag_embedding_cache_dir" in line for line in lines)
    assert not any("⚠️" in line for line in lines)
