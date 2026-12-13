"""catalog/guard_lexicon.yaml: guards match on accent-stripped text, so entries must be plain lowercase ASCII."""

import pytest

from src.agents.planner_guards.lexicon import _lexicon, word_pattern
from src.agents.planner_patterns import _strip_accents


@pytest.mark.parametrize("key", sorted(_lexicon()))
def test_entries_are_folded_and_unique(key):
    words = _lexicon()[key]
    assert all(word == _strip_accents(word).casefold() for word in words), "write entries without accents"
    assert len(words) == len(set(words))


def test_word_pattern_matches_whole_words_and_flexible_spaces():
    pattern = word_pattern("forecast")
    assert pattern.search("du  bao chi phi")
    assert pattern.search("Forecast ad spend")
    assert not pattern.search("forecasted")  # whole word only
    assert not pattern.search("du tru")
