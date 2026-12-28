"""The Manager changes the metric or the channel while the app is asking (poc/2026-12-28-changed-subject)."""

import pytest

from src.agents.changed_subject import replace_changed_subject


@pytest.mark.parametrize(
    ("talk", "becomes"),
    [
        ("roas tháng 10/2026\nthôi cho xem chi phí quảng cáo", "chi phí quảng cáo tháng 10/2026"),
        ("doanh thu tháng 10/2026\nà nhầm, roas bc", "ROAS báo cáo tháng 10/2026"),
        ("doanh thu tháng 8/2026\nđổi sang chi phí", "chi phí quảng cáo tháng 8/2026"),
        ("roas thang 11/2026\num nham roi, dt quy gan", "doanh thu quy gán quảng cáo thang 11/2026"),
        ("chi phí quảng cáo facebook tháng 10\nđổi sang tiktok\ntháng 10/2026", "chi phí quảng cáo tiktok tháng 10\ntháng 10/2026"),
        ("chi phí quảng cáo tiktok tháng 8\nà không, google tháng 8/2026", "chi phí quảng cáo google tháng 8\ntháng 8/2026"),
        ("doanh thu facebook tháng 9/2026\nnhầm, tiktok, doanh thu quy gán", "doanh thu quy gán quảng cáo tiktok tháng 9/2026"),
        # The kind picked for the old metric goes with it.
        ("roas tháng 10\nDùng ROAS báo cáo.\nthôi xem chi phí đi\ntháng 10/2026", "chi phí quảng cáo tháng 10\ntháng 10/2026"),
        # Twice in one talk: the last word counts.
        ("roas tháng 10/2026\nthôi xem chi phí\nà nhầm, doanh thu đối soát", "doanh thu đối soát tháng 10/2026"),
    ],
)
def test_the_new_subject_takes_the_place_of_the_old_one(talk, becomes):
    assert replace_changed_subject(talk) == becomes


@pytest.mark.parametrize(
    "answer",
    [
        "và tiktok", "thêm cả tiktok", "không phải tiktok", "không tiktok", "đừng đổi sang tiktok", "tiktok thì sao nhỉ", "đổi sang tiktok thì sao?",
        "nhầm, không phải tiktok", "thôi không lấy tiktok", "thôi bỏ tiktok", "không, cả tiktok nữa", "thôi so với tiktok", "thôi facebook",
        "chi phí thì tôi biết rồi", "không phải chi phí", "sao chi phí cao thế", "thôi khỏi chi phí", "thôi chi phí hay roas báo cáo", "thôi",
    ],
)
def test_an_answer_that_is_not_clearly_a_swap_stays_as_typed(answer):
    talk = f"roas facebook tháng 10/2026\n{answer}"
    assert replace_changed_subject(talk) == talk


@pytest.mark.parametrize(
    "talk",
    [
        "chi phí quảng cáo tháng 10\nđổi sang tiktok",  # no channel yet: a filter is added, nothing is replaced
        "chi phí quảng cáo facebook và google tháng 10\nđổi sang tiktok",  # which of the two?
        "chi phí quảng cáo trừ facebook tháng 10\nđổi sang tiktok",  # "all but Facebook" would become "all but TikTok"
        "so sánh chi phí quảng cáo facebook tháng 9 với tháng 10\nthôi tiktok",
        "chi phí và doanh thu tháng 10\nthôi roas báo cáo",
        "thôi cho xem chi phí quảng cáo tháng 10/2026",  # the first line is the question itself
    ],
)
def test_a_question_without_exactly_one_thing_to_replace_stays_as_typed(talk):
    assert replace_changed_subject(talk) == talk
