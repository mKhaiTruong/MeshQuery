"""Star ledger: retired case that fails → retirement revoked, stars back to 0 (Khuê 2026-12-14)."""

import json

from eval import stars


def _run(tmp_path, name: str, verdicts: dict[str, str]) -> str:
    path = tmp_path / f"{name}.json"
    cases = [{"source_id": sid, "group": "clear", "style": "L1", "verdict": v} for sid, v in verdicts.items()]
    path.write_text(json.dumps({"mode": "live", "cases": cases}), encoding="utf-8")
    return str(path)


def _ledger_after(tmp_path, runs: list[dict[str, str]]) -> dict:
    for index, verdicts in enumerate(runs):
        stars.update(tmp_path, _run(tmp_path, f"r{index}", verdicts))
    return stars.load(tmp_path)


def test_five_passes_retire(tmp_path):
    ledger = _ledger_after(tmp_path, [{"A": "PASS"}] * 5)
    assert ledger["cases"]["A"]["stars"] == 5
    assert stars.active_ids(ledger) == []


def test_retired_case_that_fails_resets_to_zero(tmp_path, capsys):
    ledger = _ledger_after(tmp_path, [{"A": "PASS"}] * 5 + [{"A": "FAIL"}])
    row = ledger["cases"]["A"]
    assert row["stars"] == 0 and row["history"] == "✓✓✓✓✓✗" and row["reset_at"] == 6
    assert stars.active_ids(ledger) == ["A"]
    assert "TƯỚC NGHỈ HƯU" in capsys.readouterr().out


def test_flaky_retired_case_is_also_revoked_and_must_earn_five_again(tmp_path):
    ledger = _ledger_after(tmp_path, [{"A": "PASS"}] * 5 + [{"A": "FLAKY"}] + [{"A": "PASS"}] * 4)
    assert ledger["cases"]["A"]["stars"] == 4 and stars.active_ids(ledger) == ["A"]
    stars.update(tmp_path, _run(tmp_path, "last", {"A": "PASS"}))
    assert stars.active_ids(stars.load(tmp_path)) == []


def test_active_case_failing_keeps_old_stars(tmp_path):
    ledger = _ledger_after(tmp_path, [{"A": "PASS"}] * 3 + [{"A": "FAIL"}])
    assert ledger["cases"]["A"]["stars"] == 3 and "reset_at" not in ledger["cases"]["A"]


def test_retired_case_not_run_keeps_retirement(tmp_path):
    ledger = _ledger_after(tmp_path, [{"A": "PASS", "B": "PASS"}] * 5 + [{"B": "FAIL"}])
    assert stars.active_ids(ledger) == ["B"]
    assert ledger["cases"]["A"]["stars"] == 5
