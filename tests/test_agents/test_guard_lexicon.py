"""catalog/guard_lexicon.yaml: guards match on accent-stripped text, so entries must be plain lowercase ASCII."""

import pytest

from src.agents.planner_guards.lexicon import _lexicon, word_pattern
from src.agents.planner_patterns import _strip_accents

AS_TYPED = {"wall_abuse"}  # so trên câu còn dấu: bỏ dấu thì "ngủ" = "ngu"


@pytest.mark.parametrize("key", sorted(_lexicon()))
def test_entries_are_folded_and_unique(key):
    words = _lexicon()[key]
    if key not in AS_TYPED:
        assert all(word == _strip_accents(word).casefold() for word in words), "write entries without accents"
    assert len(words) == len(set(words))


def test_word_pattern_matches_whole_words_and_flexible_spaces():
    pattern = word_pattern("forecast")
    assert pattern.search("du  bao chi phi")
    assert pattern.search("Forecast ad spend")
    assert not pattern.search("forecasted")  # whole word only
    assert not pattern.search("du tru")


# --- Cú pháp gọn: nhóm theo khái niệm, "(s)" tuỳ chọn, "[iy]" chọn 1 chữ ---

from src.agents.planner_guards import lexicon as lexicon_module  # noqa: E402
from src.agents.planner_guards.lexicon import expand_entry  # noqa: E402


@pytest.mark.parametrize(("entry", "words"), [
    ("click", ["click"]),
    ("click(s)", ["click", "clicks"]),
    ("recent(ly)", ["recent", "recently"]),
    ("t[iy] le thoat", ["ti le thoat", "ty le thoat"]),
    ("t[iy] le click(s)", ["ti le click", "ti le clicks", "ty le click", "ty le clicks"]),
    ("  phone   number(s) ", ["phone number", "phone numbers"]),
])
def test_expand_entry(entry, words):
    assert expand_entry(entry) == words


def _load(tmp_path, monkeypatch, text):
    path = tmp_path / "lexicon.yaml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(lexicon_module, "LEXICON_PATH", path)
    lexicon_module._lexicon.cache_clear()
    try:
        return lexicon_module._lexicon()
    finally:
        lexicon_module._lexicon.cache_clear()


def test_groups_are_flattened_in_order(tmp_path, monkeypatch):
    data = _load(tmp_path, monkeypatch, "k:\n  a: [x(s)]\n  b: ['t[iy]']\n")
    assert data == {"k": ["x", "xs", "ti", "ty"]}


@pytest.mark.parametrize("text", [
    "k:\n  a: [click]\n  b: [click(s)]\n",  # cùng từ ở 2 nhóm
    "k: [ti le, 't[iy] le']\n",  # biến thể trùng từ viết tay
])
def test_repeated_word_is_an_error(tmp_path, monkeypatch, text):
    with pytest.raises(ValueError, match="repeats"):
        _load(tmp_path, monkeypatch, text)


@pytest.mark.parametrize("text", ["k: []\n", "k:\n  a: []\n", "k: [x, '']\n"])
def test_empty_entries_are_an_error(tmp_path, monkeypatch, text):
    with pytest.raises(ValueError):
        _load(tmp_path, monkeypatch, text)
