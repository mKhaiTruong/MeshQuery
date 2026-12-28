"""Unit tests for the regex-based parameter extractors in capability_parameters."""

import unicodedata
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.agents.capability_parameters import (
    RankingParameters,
    ThresholdParameters,
    extract_ranking,
    extract_threshold,
    inclusive_operator_hint,
    normalize_money,
    trend_windows,
)

# --------------------------------------------------------------------------- extract_ranking


@pytest.mark.parametrize(
    ("text", "limit", "direction"),
    [
        ("bottom 5 campaign", 5, "asc"),
        ("Xếp hạng 10 chiến dịch giảm dần", 10, "desc"),
        ("TOP 3 CAMPAIGN CAO NHẤT", 3, "desc"),
        ("Top 100 chiến dịch cao nhất", 100, "desc"),
        ("1 chiến dịch có chi phí quảng cáo thấp nhất tháng 10/2026", 1, "asc"),
    ],
)
def test_ranking_happy_paths(text, limit, direction):
    # Keyword or bare "<n> chiến dịch" forms yield the exact limit and direction, case-insensitive.
    assert extract_ranking(text) == RankingParameters(limit=limit, direction=direction)


@pytest.mark.parametrize(
    "text",
    [
        "Top 3 chiến dịch thấp nhất",  # "top" (desc) conflicts with "thấp nhất" (asc)
        "Bottom 3 chiến dịch cao nhất",  # "bottom" (asc) conflicts with "cao nhất" (desc)
        "top 3 chiến dịch, top 5 chiến dịch cao nhất",  # two limits
        "3 chiến dịch và 5 chiến dịch cao nhất",  # two bare limits
        "top3 chiến dịch cao nhất",  # keyword glued to the number
        "Những chiến dịch nào chi phí cao nhất tháng 10/2026",  # plural without a count: how many?
        "Top 3 chiến dịch chi ít nhất",  # "top" (desc) conflicts with "ít nhất" (asc)
        "Chiến dịch nào chi ít nhất 5 triệu",  # "ít nhất 5" is a threshold, not a direction
    ],
)
def test_ranking_rejects_conflicting_or_missing_limits(text):
    # Ambiguous direction, multiple limits or no limit at all must not produce a ranking.
    assert extract_ranking(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "tháng 10 chiến dịch nào chi phí cao nhất",
        "tuần 3 chiến dịch nào chi phí cao nhất",
        "quý 2 chiến dịch nào chi phí thấp nhất",
    ],
)
def test_ranking_ignores_period_number_before_campaign(text):
    # A period number ("tháng 10", "tuần 3", "quý 2") followed by "chiến dịch" is not a top-N limit:
    # the singular "chiến dịch nào … nhất" gives 1 (human ladder Q03).
    assert extract_ranking(text).limit == 1


def test_ranking_period_number_does_not_hide_real_limit():
    # "tháng 10" is skipped while the real bare count "3 chiến dịch" is still read.
    assert extract_ranking("tháng 10/2026, 3 chiến dịch có chi phí thấp nhất") == RankingParameters(
        limit=3, direction="asc"
    )


@pytest.mark.parametrize(
    "text",
    [
        "Từ 1/10 đến 31/10 chiến dịch nào chi phí cao nhất",  # day/month after "/"
        "ngày 15 chiến dịch nào chi phí cao nhất",  # day number
        "kỳ 2 chiến dịch nào chi phí cao nhất",  # period number
        "tháng  10 chiến dịch nào chi phí cao nhất",  # double space must not bypass the lookbehind
    ],
)
def test_ranking_ignores_date_and_period_numbers(text):
    # Fix 3: numbers that belong to a date or period are never a top-N limit; the singular question means top 1.
    assert extract_ranking(text) == RankingParameters(limit=1, direction="desc")


@pytest.mark.parametrize(
    "text",
    [
        "trong 3 chiến dịch, chiến dịch nào chi phí cao nhất",
        "giữa 2 chiến dịch, chiến dịch nào chi phí thấp nhất",
    ],
)
def test_ranking_ignores_set_size(text):
    # Fix 4: "trong/giữa <n> chiến dịch" is the size of the compared set, not top-N; "chiến dịch nào" asks for one.
    assert extract_ranking(text).limit == 1


@pytest.mark.parametrize(
    ("text", "direction"),
    [
        ("campaign nào chi nhiều nhất?", "desc"),
        ("Tháng 10/2026 chiến dịch nào chi phí cao nhất", "desc"),
        ("chiến dịch nào tiêu nhiều tiền quảng cáo nhất?", "desc"),
        ("chiến dịch quảng cáo nào chi ít nhất tháng 10/2026", "asc"),
    ],
)
def test_ranking_singular_question_is_top_one(text, direction):
    assert extract_ranking(text) == RankingParameters(limit=1, direction=direction)


def test_ranking_accepts_nfd_input():
    # Fix 7: decomposed (NFD) Vietnamese is normalised before matching.
    text = unicodedata.normalize("NFD", "Top 3 chiến dịch cao nhất")
    assert extract_ranking(text) == RankingParameters(limit=3, direction="desc")


def test_ranking_parameters_reject_out_of_range_limit():
    # The model itself enforces 1..100 even if a caller bypasses extract_ranking.
    with pytest.raises(ValidationError, match="less than or equal to 100"):
        RankingParameters(limit=101, direction="desc")


# --------------------------------------------------------------------------- extract_threshold


@pytest.mark.parametrize(
    ("text", "metric", "operator", "value", "unit"),
    [
        ("chi phí >= 2 tỷ", "ad_spend", "gte", Decimal("2000000000"), "VND"),
        ("chi phí vượt quá 5 triệu", "ad_spend", "gt", Decimal("5000000"), "VND"),
        ("chi phí hơn 5 triệu", "ad_spend", "gt", Decimal("5000000"), "VND"),
        ("chi phí vượt 5 triệu", "ad_spend", "gt", Decimal("5000000"), "VND"),
        ("ROAS trên 2", "reported_roas", "gt", Decimal("2"), "ratio"),
        ("ROAS không vượt quá 2,5 lần", "reported_roas", "lte", Decimal("2.5"), "ratio"),
    ],
)
def test_threshold_happy_paths(text, metric, operator, value, unit):
    # Operator, scaled value and unit are parsed exactly; comma decimals become dots.
    assert extract_threshold(text, metric) == ThresholdParameters(operator=operator, value=value, unit=unit)


def test_threshold_ignores_hon_without_number():
    # "cao hơn tháng trước" has no number after "hơn", so only "trên 5 triệu" counts.
    assert extract_threshold("chi phí cao hơn tháng trước, trên 5 triệu", "ad_spend") == ThresholdParameters(
        operator="gt", value=Decimal("5000000"), unit="VND"
    )


@pytest.mark.parametrize(
    ("text", "metric"),
    [
        ("chi phí nhiều hơn tháng trước", "ad_spend"),  # "hơn" alone, no threshold at all
        ("chi phí trên 5 triệu và dưới 10 triệu", "ad_spend"),  # two thresholds in one question
        ("chi phí trên 5.000", "ad_spend"),  # "5.000" without unit is ambiguous for currency
        ("chi phí trên 5 lần", "ad_spend"),  # ratio unit on a currency metric
        ("ROAS trên 5 triệu", "reported_roas"),  # currency unit on a ratio metric
        ("ROAS hơn 3", "reported_roas"),  # bare "hơn" needs a money unit to be an operator
    ],
)
def test_threshold_rejects_missing_multiple_or_mismatched(text, metric):
    # Missing, duplicated or unit-incompatible thresholds must not produce a filter.
    assert extract_threshold(text, metric) is None


@pytest.mark.parametrize(
    "text",
    [
        "chi phí không vượt 5 triệu",
        "chi phí không thấp hơn 5 triệu",
        "chi phí không lớn hơn 5 triệu",
        "chi phí không trên 5 triệu",
    ],
)
def test_threshold_rejects_unlisted_negation(text):
    # Fix 1: "không" before an operator that is not a listed phrase is not inverted, it is rejected.
    assert extract_threshold(text, "ad_spend") is None


@pytest.mark.parametrize(
    "text",
    [
        "chi phí từ 10 - 50 triệu tháng 10/2026",  # dash range, unitless lower bound
        "chi phí từ 5 triệu - 10 triệu tháng 10/2026",  # dash range, both bounds with unit
        "chi phí hơn 5 triệu – 10 triệu",  # en dash range
    ],
)
def test_threshold_rejects_dash_range(text):
    # Fix 2: a range written with a dash is rejected like "từ X đến Y".
    assert extract_threshold(text, "ad_spend") is None


def test_threshold_rejects_unitless_money_value():
    # Fix 6: "trên 50" on a money metric has no unit, so it is not read as 50 VND.
    assert extract_threshold("chi phí quảng cáo trên 50 tháng 10/2026", "ad_spend") is None


def test_threshold_ignores_bare_hon_before_duration():
    # Fix 5: "hơn 3 tuần" has no money unit, so it does not count as a second threshold.
    assert extract_threshold("chi phí trên 10 triệu trong hơn 3 tuần", "ad_spend") == ThresholdParameters(
        operator="gt", value=Decimal("10000000"), unit="VND"
    )


def test_threshold_accepts_nfd_input():
    # Fix 7: decomposed (NFD) "không dưới" still maps to gte instead of failing to match.
    text = unicodedata.normalize("NFD", "chi phí không dưới 5 triệu")
    assert extract_threshold(text, "ad_spend") == ThresholdParameters(
        operator="gte", value=Decimal("5000000"), unit="VND"
    )


@pytest.mark.parametrize(
    "text",
    [
        "chi phí quảng cáo từ 10 đến 50 triệu tháng 10/2026",  # lower bound without unit
        "chi phí quảng cáo từ 10 triệu tới 50 triệu tháng 10/2026",  # both bounds with unit
    ],
)
def test_threshold_rejects_range_with_upper_bound(text):
    # A range has two bounds; reducing it to a single gte would silently drop the upper limit.
    assert extract_threshold(text, "ad_spend") is None


def test_threshold_keeps_den_followed_by_period():
    # "đến" followed by a period word (not a number) is not an upper bound.
    assert extract_threshold("chi phí từ 10 triệu đến tháng 10/2026", "ad_spend") == ThresholdParameters(
        operator="gte", value=Decimal("10000000"), unit="VND"
    )


def test_threshold_negated_hon_is_lte():
    # "không hơn 5 triệu" means at most 5 million, so it maps to lte, never gt.
    assert extract_threshold("chi phí không hơn 5 triệu", "ad_spend") == ThresholdParameters(
        operator="lte", value=Decimal("5000000"), unit="VND"
    )


def test_threshold_unknown_metric_raises_key_error():
    # The metric must already be validated against METRIC_REGISTRY by the caller.
    with pytest.raises(KeyError, match="unknown_metric"):
        extract_threshold("trên 5 triệu", "unknown_metric")


def test_threshold_parameters_reject_nan():
    # NaN is not a usable threshold value.
    with pytest.raises(ValidationError):
        ThresholdParameters(operator="gt", value=Decimal("NaN"), unit="VND")


# --------------------------------------------------------------------------- trend_windows


def test_trend_windows_rolls_over_december():
    # Monthly buckets cross the year boundary without gaps.
    assert trend_windows(date(2025, 11, 1), date(2026, 2, 1), "month", minimum=3, maximum=12) == [
        (date(2025, 11, 1), date(2025, 12, 1)),
        (date(2025, 12, 1), date(2026, 1, 1)),
        (date(2026, 1, 1), date(2026, 2, 1)),
    ]


@pytest.mark.parametrize(
    ("start", "end", "grain"),
    [
        (date(2026, 8, 1), date(2026, 10, 1), "month"),  # only 2 periods, below minimum
        (date(2026, 7, 1), date(2026, 9, 15), "month"),  # end is not a bucket boundary
        (date(2026, 7, 2), date(2026, 10, 1), "month"),  # start is not the 1st
    ],
)
def test_trend_windows_rejects_short_or_misaligned_ranges(start, end, grain):
    # Ranges that are too short or do not align to complete buckets return no windows.
    assert trend_windows(start, end, grain, minimum=3, maximum=12) == []


# --------------------------------------------------------------------------- spoken VND + inclusive operators


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Trên 1 tỷ 2", "trên 1.2 tỷ"),
        ("trên 1 tỷ rưỡi", "trên 1.5 tỷ"),
        ("dưới 90 củ", "dưới 90 triệu"),
        ("dưới 450tr", "dưới 450 triệu"),
        ("trên 1 tỷ 200 triệu", "trên 1 tỷ 200 triệu"),  # có đơn vị sau → không gộp thành 1.200 tỷ
        ("trên 5.000.000đ", "trên 5000000 đồng"),
        ("dưới 5,000,000 VND", "dưới 5000000 đồng"),
        ("từ 500000đ", "từ 500000 đồng"),
        ("trên 5.000", "trên 5.000"),  # không đơn vị: 5 nghìn hay 5,0?
        ("trên 1.5 triệu đồng", "trên 1.5 triệu đồng"),
        ("trên 2.5đ", "trên 2.5đ"),
    ],
)
def test_normalize_money_rewrites_spoken_amounts(text, expected):
    assert normalize_money(text) == expected


@pytest.mark.parametrize(
    ("question", "value"),
    [
        ("chi tiêu trên 1 tỷ 2", Decimal("1200000000")),
        ("chi tiêu trên 1 tỷ rưỡi", Decimal("1500000000")),
        ("chi tiêu trên 90 củ", Decimal("90000000")),
        ("chi tiêu trên 450tr", Decimal("450000000")),
    ],
)
def test_extract_threshold_reads_spoken_vnd(question, value):
    assert extract_threshold(question, "ad_spend") == ThresholdParameters(operator="gt", value=value, unit="VND")


@pytest.mark.parametrize(
    ("question", "operator"),
    [
        ("chi tiêu tối đa 300 triệu", "lte"),
        ("chi tiêu không quá 300 triệu", "lte"),
        ("chi tiêu tối thiểu 300 triệu", "gte"),
        ("chi tiêu dưới 300 triệu, bằng 300 triệu cũng lấy", "lte"),
        ("chi tiêu trên 300 triệu kể cả bằng", "gte"),
        ("chi tiêu trên 300 triệu", "gt"),  # không có cụm bao gồm → giữ toán tử nghiêm
    ],
)
def test_extract_threshold_operator_vocabulary(question, operator):
    assert extract_threshold(question, "ad_spend").operator == operator


@pytest.mark.parametrize(
    ("question", "operator"),
    [
        ("roas lớn hơn hoặc bằng 2", "gte"),
        ("roas cao hơn hoặc bằng 2", "gte"),
        ("roas nhỏ hơn hoặc bằng 2", "lte"),
        ("roas thấp hơn hoặc bằng 2", "lte"),
        ("roas ít hơn hoặc bằng 2", "lte"),
        ("roas lớn hơn 2", "gt"),  # cụm ngắn vẫn là toán tử nghiêm
    ],
)
def test_extract_threshold_or_equal_phrases(question, operator):
    # Was eq 2: chỉ "bằng 2" khớp vì "lớn hơn" không đứng ngay trước số.
    threshold = extract_threshold(question, "reported_roas")
    assert (threshold.operator, threshold.value) == (operator, Decimal("2"))


def test_inclusive_hint_needs_cung_or_ke_ca():
    assert inclusive_operator_hint("dưới 2, bằng 2 cũng xuất hiện")
    assert inclusive_operator_hint("đổi ngưỡng bằng 2") is None
