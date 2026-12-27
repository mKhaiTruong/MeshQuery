"""Bộ câu sinh bằng script (theo tuần, theo kênh): sửa nhãn mà quên dựng lại YAML → đỏ."""

import subprocess
import sys
from pathlib import Path

import pytest

from eval.run_ticket_semantics import load_cases

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("folder", "dataset", "count"), [("weeks", "weeks_v1", 15), ("channels", "channels_v1", 20), ("channels", "channels_v2", 20), ("spending", "spending_v1", 24), ("campaigns", "campaigns_v1", 19)])
def test_dataset_is_fresh_and_loads(folder, dataset, count):
    script = ROOT / "eval" / folder / "build_dataset.py"
    check = subprocess.run([sys.executable, str(script), "--check"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert check.returncode == 0, f"Chạy lại: python eval/{folder}/build_dataset.py"
    assert len(load_cases(ROOT / "eval" / folder / f"{dataset}.yaml")) == count
