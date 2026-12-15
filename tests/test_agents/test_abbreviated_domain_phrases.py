"""Normalizer mở cụm viết tắt có ngữ cảnh (catalog/aliases.yaml, bench eval/viettat_vs_daydu)."""

import pytest

from src.agents.question_aliases import normalize_question


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("3 campaign có dt ds thấp nhất", "3 campaign có doanh thu đối soát thấp nhất"),
        ("diễn biến dt sau ds với Sales", "diễn biến doanh thu đối soát với Sales"),
        ("có dt nền tảng bc lớn hơn 100 tr", "có doanh thu quy gán lớn hơn 100 triệu"),
        ("ROAS nền tảng bc cao nhưng ROAS sau ds thấp", "ROAS báo cáo cao nhưng ROAS đối soát thấp"),
        ("So sánh ROAS ds t9, ko lấy Email", "So sánh ROAS đối soát t9, không lấy Email"),
    ],
)
def test_abbreviated_phrases_expand(raw, expected):
    assert normalize_question(raw) == expected


@pytest.mark.parametrize(
    ("raw", "kept"),
    [
        ("cho tôi ds khách hàng t10/2026", "ds khách hàng"),  # ds = danh sách
        ("xuất số dt của khách mua t10/2026", "số dt"),  # dt = điện thoại → guard dữ liệu nhạy cảm
    ],
)
def test_bare_ds_dt_are_not_expanded(raw, kept):
    assert kept in normalize_question(raw)
