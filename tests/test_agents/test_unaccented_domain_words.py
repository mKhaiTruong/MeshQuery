"""Normalizer thêm dấu cho từ nghiệp vụ (catalog/aliases.yaml unaccented_words, bench eval/codau_vs_khongdau)."""

import pytest

from src.agents.question_aliases import normalize_question


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("liet ke cac chien dich", "liet ke cac chiến dịch"),
        ("ROAS sau doi soat voi Sales", "ROAS sau đối soát với Sales"),
        ("ROAS nen tang bao cao cao", "ROAS nền tảng báo cáo cao"),  # đi cặp với "đối soát" (AR12_102)
        ("toan bo chien dich", "toàn bộ chiến dịch"),
        ("chi lay Facebook", "chỉ lấy Facebook"),
        ("chi xet Google", "chỉ xét Google"),
    ],
)
def test_domain_words_get_diacritics(raw, expected):
    assert normalize_question(raw) == expected


@pytest.mark.parametrize("raw", ["chi phi qc thang 10/2026", "chi tieu cua Facebook"])
def test_bare_chi_is_not_turned_into_chi_only(raw):
    """"chi" đứng một mình là chi phí / chi tiêu, không phải "chỉ"."""
    assert "chỉ" not in normalize_question(raw)


def test_ambiguous_tru_is_left_for_the_guard():
    assert "trừ" not in normalize_question("chi phi thang 10/2026 tru gg ra")


def test_toan_bo_becomes_toan_bo_not_exclusion():
    """"toan bo Google" = toàn bộ (cả) Google; "bo" không được đọc thành "bỏ" (loại kênh) — ý cũ của test toan_bo AR12."""
    kept = normalize_question("chi phi toan bo Google")
    assert kept == "chi phi toàn bộ Google"
    assert "bỏ" not in kept
