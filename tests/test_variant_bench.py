"""Bench biến thể (eval/variants): phép biến đổi giữ nghĩa, dataset khớp code sinh, đếm bất biến đúng."""

from pathlib import Path

import pytest
import yaml

from eval.variants import build_dataset as bench
from eval.variants.invariance import summarize
from src.agents.bare_periods import bare_period_chips

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("style", "question", "expected"),
    [
        ("khongdau", "Đối soát doanh thu tháng 10", "Doi soat doanh thu thang 10"),
        ("viettat", "Doanh thu Facebook tháng 10 bao nhiêu?", "dt fb t10 bn?"),
        ("tudem", "Doanh thu tháng 10?", "Cho mình hỏi doanh thu tháng 10 ạ?"),
        ("tudem", "ROAS tháng 10?", "Cho mình hỏi ROAS tháng 10 ạ?"),  # không hạ "ROAS" thành "rOAS"
        ("daucau", "Chi phí tháng 10?", "Chi  phí  tháng  10"),
        ("tien", "trên 20 triệu, dưới 500 nghìn", "trên 20 củ, dưới 500k"),
        ("tien", "triệu đô", "triệu đô"),  # chỉ đổi khi đứng sau số
        ("ky", "tháng 10/2026 và tháng 9 năm 2026", "10/2026 và 9/2026\nTháng 10/2026 và tháng 9/2026"),
        ("ky", "tháng 8 đến tháng 10/2026", "tháng 8 đến 10/2026"),  # còn chữ "tháng" → app không hỏi
        ("ky", "tháng 10", "tháng 10"),  # thiếu năm → "10" trơ trọi mơ hồ, không đổi
    ],
)
def test_transform_examples(style, question, expected):
    fn, _ = bench.TRANSFORMS[style]
    assert fn(question) == expected


def test_variants_keep_base_and_drop_no_op_transforms():
    out = bench.variants("roas 5")
    assert out["goc"] == "roas 5"
    assert "khongdau" not in out and "thuong" not in out and "ky" not in out
    assert out["hoa"] == "ROAS 5"


def test_styles_have_no_underscore():
    """id case = <family>_<style>, invariance.py tách bằng rsplit('_', 1)."""
    assert all("_" not in style for style in bench.TRANSFORMS)


def test_dataset_file_matches_generator():
    """variants_v1.yaml cũ (đổi phép / đổi AR12, HO1 mà quên sinh lại) → đỏ: chạy python eval/variants/build_dataset.py."""
    on_disk = yaml.load(bench.OUT.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    assert on_disk == bench.build()


def test_period_variants_click_a_chip_the_app_really_offers():
    texts = [case["ticket"]["question"] for case in bench.build()["cases"] if case["style"] == "ky"]
    asked = [text.split("\n") for text in texts if "\n" in text]
    assert len(asked) > 20
    for question, answer in asked:
        assert answer in bare_period_chips(question)


def _row(case_id, ok, expected="ready", kind="ready"):
    return {"id": case_id, "expected": expected, "question": case_id, "repeats": [{"pass": ok, "kind": kind}]}


def test_invariance_counts_only_families_whose_base_passes():
    rows = [
        _row("VAR_A_1_goc", True), _row("VAR_A_1_hoa", True), _row("VAR_A_1_ky", False, kind="needs_clarification"),
        _row("VAR_A_2_goc", False), _row("VAR_A_2_hoa", False),  # gốc rớt → không tính
    ]
    summary = summarize(rows)
    assert summary["base_fail"] == ["VAR_A_2"]
    assert (summary["styles"]["hoa"]["kept"], summary["styles"]["hoa"]["checked"]) == (1, 1)
    flips = summary["styles"]["ky"]["flips"]
    assert [(f["family"], f["got"]) for f in flips] == [("VAR_A_1", "needs_clarification")]
