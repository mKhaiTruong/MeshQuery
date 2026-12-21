"""eval/human_ladder: questions and labels agree, and expected_v1.json matches the golden SQL run on the seed."""

import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LADDER = ROOT / "eval" / "human_ladder"


def _load(name: str):
    return yaml.safe_load((LADDER / name).read_text(encoding="utf-8"))


def test_every_intent_has_four_levels_and_one_label():
    questions = _load("questions_v1.yaml")
    labels = {item["id"]: item for item in _load("labels_v1.yaml")["intents"]}
    ids = [intent["id"] for intent in questions["intents"]]
    assert len(ids) == len(set(ids)) == len(labels)
    assert set(ids) == set(labels)
    for intent in questions["intents"]:
        assert [q["level"] for q in intent["questions"]] == questions["levels"], intent["id"]
        assert {q["source"] for q in intent["questions"]} <= {"khue", "claude_mimic"}


def test_label_values_and_rag_sql_have_sql():
    for item in _load("labels_v1.yaml")["intents"]:
        assert item["template"] in {"yes", "partial", "no"}, item["id"]
        assert item["expect"] in {"ready", "needs_clarification", "unsupported"}, item["id"]
        assert item.get("warning") in {None, "period_cap"}, item["id"]
        assert not item.get("warning") or item["expect"] == "ready", f"{item['id']}: warning chỉ đi với ready"
        assert item.get("sql") or not item["rag_sql"], f"{item['id']}: rag_sql ⇒ có sql"


def test_expected_results_are_fresh(tmp_path):
    """Sửa SQL chuẩn mà quên chạy build_expected.py → kết quả lưu sẽ lệch → đỏ."""
    out = tmp_path / "expected.json"
    subprocess.run([sys.executable, str(LADDER / "build_expected.py"), "--output", str(out)], cwd=ROOT,
                   check=True, capture_output=True)
    fresh = json.loads(out.read_text(encoding="utf-8"))["results"]
    stored = json.loads((LADDER / "expected_v1.json").read_text(encoding="utf-8"))["results"]
    assert fresh == stored, "Chạy lại: python eval/human_ladder/build_expected.py"


def test_act_eval_dataset_is_fresh_and_loads():
    """Sửa nhãn / câu mà quên dựng lại ladder_v1.yaml → đỏ; dataset phải đọc được bằng loader của act_eval."""
    from eval.run_ticket_semantics import load_cases

    check = subprocess.run([sys.executable, str(LADDER / "build_dataset.py"), "--check"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8")
    assert check.returncode == 0, "Chạy lại: python eval/human_ladder/build_dataset.py"
    cases = load_cases(LADDER / "ladder_v1.yaml")
    assert len(cases) == 160
    beyond = {c["source_id"] for c in cases if c.get("beyond_template")}
    assert beyond == {"Q01", "Q10"}
