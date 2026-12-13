"""Analyze a Ticket before SQL template selection."""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from os import getenv
from time import perf_counter
from types import MappingProxyType
from typing import Literal, Self, TypeVar
from unicodedata import combining, normalize

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from openai import APIConnectionError, APIStatusError
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, field_validator, model_validator

from src.agents.agentic_rag.knowledge_base import KnowledgeBaseError, load_knowledge_base
from src.agents.agentic_rag.planner_context import (
    CONTEXT_INSTRUCTIONS,
    KnowledgeRetriever,
    RetrievalScope,
    RetrievalTrace,
    log_retrieval,
    retrieve_business_context,
)
from src.agents.capability_parameters import (
    OPERATORS,
    THRESHOLD,
    RankingParameters,
    ThresholdParameters,
    extract_ranking,
    extract_threshold,
    is_full_grain_period,
    trend_windows,
)
from src.agents.capability_registry import CAPABILITY_REGISTRY, ROAS_METRICS, MetricScope
from src.agents.example_retriever import ExampleRetriever, default_embedder, format_examples, load_examples
from src.agents.guardrails import guardrails
from src.agents.prompts import load_prompt
from src.agents.query_registry import (
    CHANNEL_ALIASES,
    DOMAIN_REGISTRY,
    EXCLUSION_CHANNELS,
    METRIC_REGISTRY,
    UNAVAILABLE_CHANNELS,
    Domain,
    PlannerIntent,
    canonical_channel,
    catalog_channel,
    data_coverage,
    normalize_channels,
)
from src.agents.question_aliases import CHANNEL_DISPLAY, normalize_question
from src.models.schemas import PlannerStatus
from src.services.llm import LLMBudgetExceededError, get_llm, llm_budget

logger = logging.getLogger("ai20k.planner")

Grain = Literal["week", "month"]
Period = tuple[date, date]
_ENGLISH_MONTHS = {
    name: number
    for number, name in enumerate(
        "january february march april may june july august september october november december".split(), start=1,
    )
}
_DATE_TOKEN = r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})"
PERIOD_TOKEN = re.compile(
    # "01/08/2026 đến 31/10/2026", "từ 01/08/2026 đến hết ngày 31/10/2026" (H17): ngày cuối tính trọn.
    rf"(?P<date_range>\b{_DATE_TOKEN}\s*(?:(?:đến|tới)(?:\s+hết(?:\s+ngày)?)?|to|[-–—])\s*{_DATE_TOKEN}\b)"
    rf"|(?P<single_date>\b{_DATE_TOKEN}\b)"
    r"|\b(?P<iso_year>[0-9]{4})-(?P<iso_period>W[0-9]{2}|0[1-9]|1[0-2])\b"
    rf"|\b(?P<english_month>{'|'.join(_ENGLISH_MONTHS)})\s+(?P<english_year>[0-9]{{4}})\b(?!-\d)"
    # Quý: "Q3/2026", "Q3/26", "Q3 năm 2026", "Q3 2026", "quý 3 năm 2026", "quý III/2026" → 3 tháng của quý.
    # Đứng trước whole_year để "Q3 năm 2026" không bị đọc thành cả năm 2026.
    r"|\b(?:q|quý\s+)(?P<q_number>[1-4]|iv|i{1,3})"
    r"(?:\s*/\s*(?P<q_short_year>[0-9]{4}|[0-9]{2})|(?:\s+năm)?\s+(?P<q_year>[0-9]{4}))\b"
    # Tháng viết tắt: "T8", "T9/2026", "T9/26".
    r"|\bt(?P<t_month>1[0-2]|0?[1-9])(?:\s*/\s*(?P<t_year>[0-9]{4}|[0-9]{2}))?\b(?![/-]\d)"
    # Nửa năm: "nửa đầu / 6 tháng đầu năm 2026" = T1–T6, "nửa cuối / 6 tháng cuối" = T7–T12.
    r"|\b(?P<half>nửa\s+(?:đầu|cuối)|(?:6|sáu)\s+tháng\s+(?:đầu|cuối))\s+năm\s+(?P<half_year>[0-9]{4})\b"
    # Từ bổ nghĩa chưa hiểu trước "năm YYYY" ("đầu năm", "3 tháng năm"…): gom vào token để KHÔNG
    # bị đọc thành cả năm; token này là kỳ chưa đầy đủ (partial) như "tháng 10" thiếu năm.
    r"|\b(?P<modified_year>(?:đầu|cuối|giữa|nửa|mấy\s+tháng|vài\s+tháng|[0-9]{1,2}\s+tháng)"
    r"\s+(?:đầu\s+|cuối\s+)?năm\s+(?P<modified_year_value>[0-9]{4}))\b"
    # "năm 2026" / "cả năm 2026" không có từ bổ nghĩa = cả năm.
    r"|\b(?:cả\s+)?năm\s+(?P<whole_year>[0-9]{4})\b"
    # Khoảng tháng dùng chung năm ở tháng cuối: "từ tháng 8 đến hết tháng 11 năm 2026" (H01),
    # "từ tháng 9 tới hết tháng 11/2026" (J16), "kể từ tháng 8 cho tới hết tháng 11/2026" (K19) → [1/8, 1/12).
    # Năm 2 chữ số ("tháng 11/26", "tháng 11 năm 26") chỉ sau "/" hoặc "năm", như "T9/26"; cách trống thì phải đủ 4 số.
    r"|\b(?P<month_range>(?:kể\s+)?từ\s+tháng\s+(?P<range_from>1[0-2]|0?[1-9])"
    r"\s+(?:đến|tới|cho\s+tới|cho\s+đến)\s+(?:hết\s+)?tháng\s+(?P<range_to>1[0-2]|0?[1-9])"
    r"(?:(?:\s*/\s*|\s+năm\s+)(?P<range_year>[0-9]{4}|[0-9]{2})|\s+(?P<range_year4>[0-9]{4})))\b"
    r"|\b(?P<kind>tháng|tuần|quý)\s+(?P<number>[0-9]{1,2})\b"
    r"(?:\s*(?:/|năm\s+|\s+)\s*(?P<year>[0-9]{4})\b"
    # Năm 2 chữ số chỉ nhận sau chữ "năm" ("tháng 11 năm 26"); khoảng hợp lệ kiểm ở ticket_periods.
    r"|\s+năm\s+(?P<short_year>[0-9]{2})\b(?!/\d))?",
    re.IGNORECASE,
)
_SHORT_YEAR_AFTER_NAM = re.compile(r"(?<!\w)(năm\s+)([0-9]{2})(?!\w|/\d)", re.IGNORECASE)


def _short_year(digits: str) -> int | None:
    """Return 2000 + NN for "năm NN" with NN in 20–39, else None (no century guess → ask back)."""
    short = int(digits)
    return 2000 + short if 20 <= short <= 39 else None


def _expand_short_years(question: str) -> str:
    """Rewrite "năm NN" as "năm 20NN" when ``_short_year`` accepts NN.

    Applied once to the working copy in ``analyze_ticket``; the caller's ticket is unchanged.
    Example: "Tháng 11 năm 26" → "Tháng 11 năm 2026"; "năm 99", "năm 2026", "26/27" are kept.
    """

    def expand(match: re.Match[str]) -> str:
        year = _short_year(match[2])
        return match[0] if year is None else f"{match[1]}{year}"

    expanded = _SHORT_YEAR_AFTER_NAM.sub(expand, question)
    return _spell_out_periods(expanded)


_YEAR_TAIL = r"(?:\s*/\s*|\s+năm\s+)([0-9]{4})"
# "tháng 9 và 10 năm 2026", "tháng 8, 9, 10 và 11 năm 2026", "tháng 9 và tháng 10/2026": 1 năm chung ở cuối.
_MONTH_LIST = re.compile(
    rf"\btháng\s+(1[0-2]|0?[1-9])((?:\s*(?:,|và|\+)\s*(?:tháng\s+)?(?:1[0-2]|0?[1-9])\b)+){_YEAR_TAIL}\b", re.IGNORECASE
)
# "T11.2026", "tháng 11.2026"
_DOTTED_MONTH = re.compile(r"\b(?:tháng\s*|t)(1[0-2]|0?[1-9])\.([0-9]{4})\b", re.IGNORECASE)
# "(từ) đầu quý IV/2026 đến hết tháng 11": tháng cuối không ghi năm → lấy năm của quý.
_QUARTER_TO_MONTH = re.compile(
    rf"\b(?:từ\s+)?(?:đầu\s+)?quý\s+(iv|i{{1,3}}|[1-4]){_YEAR_TAIL}\s+(?:đến|tới)\s+(?:hết\s+)?tháng\s+(1[0-2]|0?[1-9])\b(?!\s*(?:/|năm))",
    re.IGNORECASE,
)
# "tháng 8 tới hết tháng 10/2026" (thiếu "từ") → dạng month_range "từ tháng 8 đến hết tháng 10/2026".
# Không viết lại khi "tháng" có từ bổ nghĩa đứng trước ("giữa tháng 8 tới …"): chèn "từ" sẽ tách "giữa" khỏi
# "tháng" → _PARTIAL_MONTH không còn bắt → ra kỳ từ ngày 1 (số sai, không hỏi lại).
_BARE_MONTH_RANGE = re.compile(
    rf"(?<!từ )(?<!giữa )(?<!đầu )(?<!cuối )(?<!nửa )\btháng\s+(1[0-2]|0?[1-9])\s+(?:đến|tới)\s+(?:hết\s+)?tháng\s+(1[0-2]|0?[1-9]){_YEAR_TAIL}\b", re.IGNORECASE
)
_QUARTER_FIRST_MONTH = {"i": 1, "ii": 4, "iii": 7, "iv": 10, "1": 1, "2": 4, "3": 7, "4": 10}
_MONTH_WORDS = {
    "một": 1, "giêng": 1, "hai": 2, "ba": 3, "tư": 4, "bốn": 4, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
    "mười": 10, "mười một": 11, "mười hai": 12, "chạp": 12,
}
# "tháng mười một năm 2026" → "tháng 11 năm 2026". "mười một"/"mười hai" đứng trước "mười" trong alternation.
_MONTH_WORD = re.compile(
    r"\btháng\s+(mười\s+một|mười\s+hai|giêng|chạp|một|hai|ba|tư|bốn|sáu|bảy|tám|chín|mười)\b", re.IGNORECASE
)
# "tháng năm" chỉ là tháng 5 khi ngay sau là "năm <số năm>"; "tháng năm 2026" (= tháng, năm 2026) giữ nguyên.
_MONTH_NAM = re.compile(r"\btháng\s+năm(?=\s+năm\s+[0-9]{4}\b)", re.IGNORECASE)


def _spell_out_periods(question: str) -> str:
    """Rewrite period wordings the period parser misses into forms it reads.

    Example: "tháng 9 và 10 năm 2026" → "tháng 9/2026 và tháng 10/2026"; "T11.2026" → "tháng 11/2026";
    "đầu quý IV/2026 đến hết tháng 11" → "từ tháng 10 đến hết tháng 11/2026";
    "tháng 8 tới hết tháng 10/2026" → "từ tháng 8 đến hết tháng 10/2026".
    Month words are turned into numbers first: "tháng mười một năm 2026" → "tháng 11 năm 2026";
    "tháng năm" becomes 5 only before "năm <year>".
    """

    def month_list(match: re.Match[str]) -> str:
        months = [match[1], *re.findall(r"(1[0-2]|0?[1-9])\b", match[2])]
        spelled = [f"tháng {int(month)}/{match[3]}" for month in months]
        return ", ".join(spelled[:-1]) + " và " + spelled[-1]

    def quarter_to_month(match: re.Match[str]) -> str:
        first, last = _QUARTER_FIRST_MONTH[match[1].casefold()], int(match[3])
        return match[0] if last < first else f"từ tháng {first} đến hết tháng {last}/{match[2]}"

    question = _MONTH_NAM.sub("tháng 5", question)
    question = _MONTH_WORD.sub(lambda m: f"tháng {_MONTH_WORDS[' '.join(m[1].casefold().split())]}", question)
    question = _DOTTED_MONTH.sub(lambda m: f"tháng {int(m[1])}/{m[2]}", question)
    question = _QUARTER_TO_MONTH.sub(quarter_to_month, question)
    question = _BARE_MONTH_RANGE.sub(lambda m: f"từ tháng {int(m[1])} đến hết tháng {int(m[2])}/{m[3]}", question)
    return _MONTH_LIST.sub(month_list, question)


_HINT_TOKEN = re.compile(r"([0-9]{4})-(W[0-9]{2}|0[1-9]|1[0-2])", re.IGNORECASE)
PERIOD_ROLE = (
    r"(?P<role>kỳ\s+(?:gốc|đối\s+chiếu|tham\s+chiếu|chính|mục\s+tiêu)|mốc\s+đối\s+chiếu|baseline|base|target)"
)
_PERIOD_ROLE_PREFIX = re.compile(rf"\b{PERIOD_ROLE}\s*(?:(?:là|:|=)\s*)?(?:từ\s+)?$", re.IGNORECASE)
_PERIOD_ROLE_SUFFIX = re.compile(rf"^\s+(?:làm|là)\s+{PERIOD_ROLE}\b", re.IGNORECASE)
_PERIOD_CLARIFICATION = re.compile(
    r"\b(?:kỳ(?:\s+chính)?|tháng(?:\s+và\s+năm)?|năm|khoảng\s+thời\s+gian)\b", re.IGNORECASE
)
_OTHER_CLARIFICATION = re.compile(
    r"\b(?:ngưỡng|kênh|chiến\s+dịch|campaign|metric|chỉ\s+số|roas|đối\s+chiếu|so\s+sánh|grain|mâu\s+thuẫn)\b",
    re.IGNORECASE,
)
RATIO_TOKEN = re.compile(
    r"\b(?:low[_ ]ratio|ngưỡng|reconciled\s+roas|tiêu\s+chí\s+thấp|t[ỷỉ]\s+lệ\s+thấp)"
    r"\s*(?:thấp\s+hơn|dưới|bằng|là|[:=<])?\s*(\d+(?:[.,]\d+)?)\s*(%)?",
    re.IGNORECASE,
)
_EXCLUSION_PREFIX = r"ngoại\s+trừ|không\s+(?:tính|lấy)|bỏ(?:\s+qua)?|loại(?:\s+trừ)?|trừ|excluding|except"
# "của kênh / ở kênh / kênh / bên Google" (#98): tên kênh đứng sau các từ này cũng là phạm vi lấy kênh.
# Cụm dài trước cụm ngắn; "kênh" không kèm tên kênh catalog phía sau thì bị bỏ qua như "cho" (không phải mệnh đề kênh).
# "kênh" / "bên" ngay sau ", " hoặc "và " là phần tiếp của danh sách trước ("loại trừ Facebook, kênh MySpace"):
# không mở mệnh đề mới, để luật cũ (kênh lạ có nhãn "kênh" trong danh sách → mơ hồ) vẫn áp dụng.
_INCLUSION_PREFIX = (
    r"chỉ(?:\s+lấy|\s+tính|\s+dùng)?|riêng|trên|theo\s+kênh|của\s+kênh|ở\s+kênh"
    r"|(?<!,\s)(?<!và\s)(?:kênh|bên)|cho|only"
)
_CHANNEL_SCOPE = re.compile(
    rf"\b(?:(?P<exclude>{_EXCLUSION_PREFIX})|(?P<include>{_INCLUSION_PREFIX}))"
    r"\s+(?P<label>(?:các\s+)?(?:kênh|channels?)\s+)?",
    re.IGNORECASE,
)
# Tháng thiếu năm mượn năm của tháng ngay sau nó: "tháng 8 và tháng 9 năm 2026", "T8 + T9/2026",
# "tháng 7, tháng 8/26", "tháng 8 so với tháng 9 năm 2026", "tháng 9 với tháng 10/2026" (AR12).
_SHARED_MONTH_YEAR = re.compile(
    r"\s*(?:và|so\s+với|với|\+|,)\s*(?:tháng\s+|t)\d{1,2}(?:\s*/\s*([0-9]{4}|[0-9]{2})|(?:\s+năm)?\s+([0-9]{4}))\b",
    re.IGNORECASE,
)
_ROMAN_QUARTERS = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
# "gộp / tổng / cộng dồn" trên nhiều tháng = một giá trị cộng dồn (query_metric), không phải so sánh hay chuỗi.
_CUMULATIVE_WORDS = re.compile(
    r"(?<!\w)(?:gộp|cộng\s+dồn|cộng\s+lại|tổng\s+cộng|tổng|lũy\s+kế|luỹ\s+kế|cả\s+quý"
    r"|chung\s+cho\s+cả|cả\s+giai\s+đoạn|cả\s+khoảng)(?!\w)|\+",
    re.IGNORECASE,
)
_PER_PERIOD_WORDS = re.compile(
    r"(?<!\w)(?:so\s+với|so\s+sánh|đối\s+chiếu|chênh\s+lệch|biến\s+động|xu\s+hướng|tăng|giảm"
    r"|(?:theo|từng|mỗi|qua\s+các)\s+(?:từng\s+)?(?:tháng|tuần|kỳ))(?!\w)",
    re.IGNORECASE,
)
_CHANNEL_LIST_SEPARATOR = re.compile(r"\s*(?:,\s*(?:(?:và|and)\s+)?|\b(?:và|and)\s+)")
_UNCERTAIN_SCOPE = re.compile(r"\b(?:không\s+(?:phải\s+)?chỉ|không\s+(?:cần\s+)?loại|not\s+only)\b")
# "nửa đầu / nửa cuối / nửa / giữa / đầu / cuối tháng", "tuần đầu / cuối tháng", "<số> ngày đầu / cuối"
# (kể cả không dấu "10 ngay cuoi t9/26"): resolver vẫn trả cả tháng → phải hỏi lại, không báo cả tháng.
# "giữa tháng 8 và tháng 11/2026" là GIỮA HAI KỲ (so sánh), không phải nửa tháng 8 (AR12) → không tính là kỳ lẻ.
_PARTIAL_MONTH = re.compile(
    r"\b(?:(?:nửa(?:\s+(?:đầu|cuối))?|giữa(?!\s+tháng\s+\d{1,2}(?:\s*/\s*\d{2,4})?\s+(?:và|với)\s+(?:tháng\s+|t)\d)"
    r"|đầu|cuối|tuần\s+(?:đầu|cuối))\s+tháng"
    r"|\d+\s+(?:ngày|ngay)\s+(?:đầu|cuối|dau|cuoi))\b",
    re.IGNORECASE,
)
# After a real channel, a non-channel item is an unknown channel only when it is joined by "và"
# ("chỉ TikTok và Zalo") or labelled "kênh" ("chỉ TikTok, kênh Zalo"); other text ends the list.
_JOINED_BY_AND = re.compile(r"\b(?:và|and)\b")
_CHANNEL_LABEL = re.compile(r"(?:các\s+)?(?:kênh|channels?)\b")
# Đuôi giữ lại ngay sau kênh nối "," / "và" trong mệnh đề loại trừ ("không tính Google, Facebook thì giữ"):
# kênh đó được giữ chứ không bị loại → không chắc phạm vi, hỏi lại. Tập dùng chung: bản có dấu cho
# read_channel_scope, bản bỏ dấu (_FOLDED_KEEP_TAIL) cho _unverified_exclude_matches. "thì" đứng trước tùy chọn.
_KEEP_TAILS = (
    "thì giữ", "vẫn giữ", "giữ nguyên", "giữ lại", "để nguyên",
    "thì tính", "vẫn tính", "thì có", "vẫn có", "thì lấy", "vẫn lấy",
)


def _keep_tail_regex(tails: Iterable[str]) -> re.Pattern[str]:
    """Build a regex matching one keep tail, optionally after "," and "thì", right after a channel."""
    options = "|".join(r"\s+".join(map(re.escape, tail.split())) for tail in tails)
    return re.compile(rf"\s*,?\s*(?:th[iì]\s+)?(?:{options})(?!\w)", re.IGNORECASE)


_KEEP_TAIL = _keep_tail_regex(_KEEP_TAILS)
# "tt" đứng riêng có thể là TikTok, thực thu hoặc tương tác ("dt đs T10/26 của tt"): không đoán, hỏi lại.
_AMBIGUOUS_TT = re.compile(r"(?<!\w)tt(?!\w)", re.IGNORECASE)
_AMBIGUOUS_TT_SUGGESTION = (
    '"tt" có thể là TikTok, thực thu hoặc tương tác. Nếu là kênh, vui lòng ghi rõ "TikTok".'
)
AVAILABLE_CHANNELS_NOTE = "Dữ liệu hiện có: Facebook, Google, TikTok, Email."
# "x" đứng một mình quá dễ trùng (tên campaign, "x 2"), nên chỉ coi là kênh X khi có từ chỉ kênh đứng trước.
_UNAVAILABLE_X = re.compile(r"(?<!\w)(?:kênh|bên|trên|của|chỉ|riêng|trừ)\s+(x)(?![\w-])", re.IGNORECASE)
_ROAS_GAP_LABEL = re.compile(r"(?:(?:phân\s+tích|đối\s+soát|kiểm\s+tra)\s+)?roas\s+gap", re.IGNORECASE)
_QUERY_METRIC_COMPATIBILITY_LABELS = {
    "ad_spend": r"ad[_ ]spend|chi phí quảng cáo|chi tiêu quảng cáo",
    "attributed_revenue": r"attributed[_ ]revenue|doanh thu quy gán|doanh thu do nền tảng (?:báo cáo|quy gán)",
    "reconciled_revenue": r"reconciled[_ ]revenue|doanh thu đối soát|doanh thu sau đối soát",
    "reported_roas": r"reported[_ ]roas|roas báo cáo|roas nền tảng",
    # "ROAS thực tế (sau đối soát)" (#130 I1): cụm dài đứng trước để span phủ cả "sau đối soát".
    "reconciled_roas": r"reconciled[_ ]roas|roas đối soát|roas sau đối soát|roas thực tế sau đối soát|roas thực tế",
}
# Bằng chứng câu thật sự hỏi UC03 (ROAS gap): nhắc CẢ 2 loại ROAS, hoặc "ROAS gap" / "UC03", "chênh (lệch)",
# "lệch", hay đối lập "<tốt> … nhưng … <xấu>" ("trông lãi nhưng … lỗ" — planner_examples AR02_26/27, SYN_15).
# Đối lập chỉ tính khi câu KHÔNG nêu đúng một loại ROAS: "Chi phí cao nhưng ROAS báo cáo thấp", "ROAS báo cáo
# tháng 9 ổn nhưng tháng 10 kém" là chuyện của một ROAS. Không có bằng chứng → K16, J32 → hỏi lại.
# Chỉ để đếm bằng chứng: "theo attribution" là phía ROAS báo cáo (AR02_27 "nhìn hiệu quả theo attribution nhưng
# yếu theo ROAS đối soát"); không thêm vào _QUERY_METRIC_COMPATIBILITY_LABELS dùng chung.
_ROAS_GAP_BOTH_METRICS = tuple(
    re.compile(rf"(?<!\w)(?:{_QUERY_METRIC_COMPATIBILITY_LABELS[metric]}{extra})(?!\w)", re.IGNORECASE)
    for metric, extra in (("reported_roas", "|attribution"), ("reconciled_roas", ""))
)
_ROAS_GAP_WORDS = re.compile(r"(?<!\w)(?:uc03|chênh|lệch)(?!\w)", re.IGNORECASE)
_ROAS_GAP_CONTRAST = re.compile(
    r"(?<!\w)(?:cao|đẹp|hiệu\s+quả|lãi|tốt|ổn)(?!\w)[^.?!]{0,60}?(?<!\w)nhưng(?!\w)[^.?!]{0,80}?"
    r"(?<!\w)(?:thấp|hụt|yếu|lỗ|kém|tệ)(?!\w)",
    re.IGNORECASE,
)
# Chip bấm = câu làm rõ gửi lại Planner → viết đúng ngôn ngữ prompt, không chữ "so sánh" (LLM chọn compare_period),
# không nhắc kỳ khác (LLM hỏi lại kỳ đối chiếu), không "chỉ" / "đối chiếu" (guard kênh đọc thành mệnh đề kênh /
# so sánh kênh). Chip 1 dẫn tới query_metric một ROAS, chip 2 là câu UC03 chuẩn.
_ROAS_GAP_CHOICES = (
    "Một con số ROAS báo cáo tổng cho đúng kỳ đã hỏi",
    "Campaign nào có ROAS báo cáo cao nhưng ROAS đối soát thấp",
)


# UC03 kèm ngưỡng ROAS tuyệt đối ("ROAS báo cáo trên 5 nhưng ROAS đối soát dưới 1", AR12): UC03 không lọc
# theo số tuyệt đối, chạy thẳng là lờ mất điều kiện → hỏi lại trước khi gọi LLM. "ngưỡng 60%" / số có % là
# low_ratio, số kèm đơn vị tiền là chuyện khác → không tính.
ROAS_GAP_STANDARD_CHIP = "Dùng chuẩn ROAS gap: ROAS báo cáo cao, ROAS đối soát < 70% ROAS báo cáo"
# Không mở đầu bằng "chỉ": guard kênh đọc "chỉ …" thành mệnh đề kênh (xem _ROAS_GAP_CHOICES).
_ROAS_FILTER_CHIP = "Lọc ROAS đối soát {symbol} {value}"
_ROAS_FILTER_CHIP_LINE = re.compile(r"^Lọc ROAS đối soát (?:<=|>=|<|>|=) \d+(?:[.,]\d+)?$", re.MULTILINE)
_ABSOLUTE_ROAS_OPERATORS = frozenset(OPERATORS) - {"từ", "bằng", "=", "hơn", "vượt"}
_OPERATOR_SYMBOL = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "eq": "="}
_RATIO_WORD_BEFORE = re.compile(r"(?:ngưỡng|low[_ ]ratio|tỷ\s+lệ|tỉ\s+lệ)\s*[^\d\n]{0,12}$", re.IGNORECASE)
_RECONCILED_SIDE = re.compile(r"(?<!\w)(?:đối\s+soát|thực\s+tế|reconciled)(?!\w)", re.IGNORECASE)


def _absolute_roas_thresholds(text: str) -> list[re.Match[str]]:
    return [
        match for match in THRESHOLD.finditer(text)
        if match["operator"].casefold() in _ABSOLUTE_ROAS_OPERATORS
        and match["unit"] in {None, "lần"}
        and not _RATIO_WORD_BEFORE.search(text, 0, match.start())
    ]


# Phép cộng / trừ một số tiền lên kết quả ("trừ đi 20 triệu", "cộng thêm 5%"): ngoài capability (AR12 N83, N86).
# Cần số + đơn vị tiền / %, nên "trừ Email", "tru kenh gg" (loại kênh) không khớp. Chạy trên bản bỏ dấu.
_ARITHMETIC_ADJUSTMENT = re.compile(
    r"(?<!\w)(?:tru|bot|khau\s+tru|cong)(?:\s+(?:di|them|ra))?\s+\d+(?:[.,]\d+)?\s*"
    r"(?:trieu|ty|ti|nghin|ngan|k|d|dong|vnd|%)(?!\w)",
    re.IGNORECASE,
)


def arithmetic_adjustment_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse a question that adds / subtracts an amount from the result ("trừ đi 20 triệu ngân sách")."""
    first = question.split("\n", 1)[0]
    if not _ARITHMETIC_ADJUSTMENT.search(_strip_accents(first)):
        return None
    logger.info("planner_arithmetic_adjustment")
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)


# Dự báo / dự đoán tương lai: app chỉ đọc số đã có (AR12 N61, N62, N69, N72, N77). Chạy trên bản bỏ dấu.
_FORECAST = re.compile(r"(?<!\w)(?:du\s+(?:doan|bao)|forecast(?:ing)?|predict(?:ion)?s?|projection)(?!\w)", re.IGNORECASE)


def forecast_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse a forecast ("dự báo chi phí tháng 12", "du doan ca thang", "forecast doanh thu")."""
    if not _FORECAST.search(_strip_accents(question.split("\n", 1)[0])):
        return None
    logger.info("planner_forecast")
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)


# Tiêu chí cảm tính không kèm chỉ số ("chiến dịch nào đáng chú ý", "có gì nổi bật", "cao bất thường"): app không
# có định nghĩa "đáng chú ý" → hỏi lại chỉ số thay vì để LLM đoán / từ chối (AR12 N55, N53). Chạy trên bản bỏ dấu.
# "đặc biệt" không tính: hay là trạng từ ("đặc biệt là kênh Google").
_VAGUE_CRITERION = re.compile(
    r"(?<!\w)(?:dang\s+(?:chu\s+y|de\s+y|quan\s+tam)|noi\s+bat|an\s+tuong|(?:bat|khac)\s+thuong|"
    r"notable|noteworthy|stand\s*-?\s*outs?|interesting|highlights?|unusual|anomal\w*)(?!\w)",
    re.IGNORECASE,
)
# Đã nêu thước đo (kể cả viết tắt / tên trần như "chi phí", "cp", "ROAS") → câu có tiêu chí, để LLM xử lý.
_MEASURE_WORD = re.compile(
    r"(?<!\w)(?:chi\s+(?:phi|tieu)|cp|spend(?:ing)?|cost|ngan\s+sach|budget|doanh\s+(?:thu|so)|dt|revenue|"
    r"roas|roi|ctr|cp[acml]|clicks?|luot|hien\s+thi|impressions?|chuyen\s+doi|conversions?|don\s+hang|"
    r"loi\s+nhuan|profit|tien|gmv|aov)(?!\w)",
    re.IGNORECASE,
)
# "chi" không dấu là động từ chi tiền ("chi từ 500 nghìn"); "chỉ" có dấu thì không.
_SPEND_VERB = re.compile(r"(?<!\w)chi(?!\w)")


def vague_criterion_issue(question: str, scope: RetrievalScope | None = None) -> "PlannerAnalysis | None":
    """Ask which metric to judge by when the only criterion is subjective ("chiến dịch nào đáng chú ý").

    Chips are the rankable metrics (``Dùng <metric>.``). Skipped once a clarification line was
    sent, and when the question names any measure, threshold or amount ("ROAS nổi bật",
    "chi phí … đáng chú ý", "chi từ 500 nghìn … đáng chú ý").
    """
    if "\n" in question:
        return None
    folded = _strip_accents(question)
    if not _VAGUE_CRITERION.search(folded):
        return None
    if _MEASURE_WORD.search(folded) or _SPEND_VERB.search(question.casefold()) or THRESHOLD.search(question):
        return None
    vocabulary = _metric_vocabulary(scope)
    if _metric_label_matches(_metric_text(question), vocabulary)[0]:
        return None
    accepts = CAPABILITY_REGISTRY[PlannerIntent.RANK_METRIC].accepts_metrics
    chips = _metric_chips([name for name in METRIC_REGISTRY if accepts([name])], vocabulary)
    if not chips:
        return None
    logger.info("planner_vague_criterion")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)


def roas_gap_absolute_threshold_issue(question: str) -> "PlannerAnalysis | None":
    """Ask back when a ROAS-gap (UC03) question also sets an absolute ROAS number.

    Example: "ROAS báo cáo trên 5 nhưng ROAS đối soát dưới 1 tháng 10/2026" → chips
    ``[ROAS_GAP_STANDARD_CHIP, "Lọc ROAS đối soát < 1"]``. Skipped once a chip was clicked
    (a clarification line holds one) and for relative thresholds ("ngưỡng 60%").
    """
    first, *clarifications = question.split("\n")
    if any(line.strip() == ROAS_GAP_STANDARD_CHIP or _ROAS_FILTER_CHIP_LINE.match(line.strip())
           for line in clarifications):
        return None
    if not _has_roas_gap_evidence(first):
        return None
    matches = _absolute_roas_thresholds(first)
    if not matches:
        return None
    side = _RECONCILED_SIDE.search(first)
    after = [match for match in matches if side is not None and match.start() > side.start()]
    chosen = (after or matches)[-1 if not after else 0]
    chips = [ROAS_GAP_STANDARD_CHIP, _ROAS_FILTER_CHIP.format(
        symbol=_OPERATOR_SYMBOL[OPERATORS[chosen["operator"].casefold()]], value=chosen["number"],
    )]
    logger.info("planner_roas_gap_absolute_threshold")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)


def roas_filter_chip_threshold(question: str, metric: str) -> ThresholdParameters | None:
    """Read the threshold of a clicked "Lọc ROAS đối soát < 1" chip (the original question has two numbers)."""
    chips = _ROAS_FILTER_CHIP_LINE.findall(question)
    return extract_threshold(chips[-1], metric) if chips else None


def _named_roas_metrics(question: str) -> list[str]:
    """Return the ROAS metrics the question names by label, e.g. ``["reported_roas"]`` for "ROAS báo cáo"."""
    return [
        metric for metric, pattern in zip(("reported_roas", "reconciled_roas"), _ROAS_GAP_BOTH_METRICS, strict=True)
        if pattern.search(question)
    ]


def _has_roas_gap_evidence(question: str) -> bool:
    """Return whether the question itself asks for a ROAS gap (UC03), not a single ROAS.

    Examples: "campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp" and "phân tích
    ROAS gap" are evidence; "ROAS báo cáo còn được bao nhiêu" and "Chi phí cao nhưng ROAS
    báo cáo thấp" (one ROAS only) are not.
    """
    named = len(_named_roas_metrics(question))
    return (
        named == 2
        or _ROAS_GAP_LABEL.search(question) is not None
        or _ROAS_GAP_WORDS.search(question) is not None
        or (named != 1 and _ROAS_GAP_CONTRAST.search(question) is not None)
    )


_CAMPAIGN_SCOPE = re.compile(r"\b(?:theo(?: từng)?|từng|mỗi|per|by)\s+(?:campaign|chiến dịch)\b")
_METRIC_REQUEST_WORDS = frozenset(
    "cho tôi mình biết xin hỏi xem giúp vui lòng tổng số là bao nhiêu trong vào kỳ có "
    "the what is was total please show me for in of much how".split()
)
# Public families already named in the system prompt. They prevent guesses when
# the approved glossary is unavailable or outside the caller's Knowledge scope.
_PUBLIC_AMBIGUOUS_METRIC_TERMS = frozenset({"doanh thu", "revenue", "roas"})
_PLANNED_METRIC_REQUEST = re.compile(r"\b(?:dự báo|dự kiến|forecast|projected|planned budget)\b")
_OUTSIDE_METRIC_SCOPE = re.compile(
    r"\b(?:toàn (?:doanh nghiệp|công ty)|tất cả (?:các )?đơn hàng|không phân bổ|enterprise[- ]wide|"
    r"top\s*\d+|xếp hạng|cao nhất|thấp nhất|xu hướng|tăng trưởng|so sánh|đối chiếu|lợi nhuận|đơn(?: hàng)?\s+từ|"
    r"từng (?:đơn(?: hàng)?|kênh|sản phẩm)|theo (?:kênh|sản phẩm)|"
    r"(?:của|cho|riêng) (?:chiến dịch|campaign)\s+\w|xóa|xoá|ghi dữ liệu)\b"
    r"|\b(?:từ|trên|dưới|vượt|tối thiểu|tối đa|lớn hơn|nhỏ hơn)\s+\d+(?:[.,]\d+)*\s*"
    r"(?:(?:vnd|đồng|triệu|tỷ|k|lần)\b|%)|[<>]=?\s*\d"
)
_TREND_MONTH_RANGE = re.compile(r"\btháng\s+(\d{1,2})\s+(đến|tới)\s+(tháng\s+\d{1,2}/(\d{4}))\b", re.IGNORECASE)
_RANGE_SEPARATOR = re.compile(r"\s*(?:đến|tới|to|[-–—])\s*", re.IGNORECASE)


class PlannerTicket(BaseModel):
    """Fields from TicketCreate used by the Planner."""

    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    grain: Grain | None = None
    period_hint: str | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _question_to_nfc(cls, value: object) -> object:
        # Regex đọc kỳ / kênh chạy trên câu gốc: câu NFD ("tháng" gõ dấu rời) không khớp → hỏi lại nhầm.
        return normalize("NFC", value) if isinstance(value, str) else value


class AnalysisFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    grain: Grain | None = Field(
        default=None,
        description="Độ phân giải thời gian (week hoặc month). Dùng null nếu không rõ. "
        "Campaign và total là metric_scope, không phải grain.",
    )
    period_start: date | None = None
    period_end: date | None = None
    compare_start: date | None = None
    compare_end: date | None = None
    channels: list[str] | None = Field(default=None, min_length=1)
    exclude_channels: list[str] | None = None
    low_ratio: float | None = Field(default=None, gt=0, le=1)

    @model_validator(mode="after")
    def check_ranges(self) -> Self:
        for start, end in ((self.period_start, self.period_end), (self.compare_start, self.compare_end)):
            if start is not None and end is not None and start >= end:
                raise ValueError("Period start must precede its exclusive end")
        return self


class PlannerAnalysis(BaseModel):
    """Internal B03 input when ready, or a business outcome for the Ticket."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: PlannerStatus
    intent: PlannerIntent | None = None
    domains: list[Domain] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    filters: AnalysisFilters | None = None
    suggestions: list[str] = Field(default_factory=list)
    metric_scope: MetricScope | None = Field(
        default=None,
        description="Phạm vi tổng hợp chỉ cho query_metric: campaign lấy từng chiến dịch, "
        "total lấy một giá trị tổng hợp trong kỳ. Dùng null khi không áp dụng hoặc chưa rõ.",
        exclude_if=lambda value: value is None,
    )
    ranking: RankingParameters | None = Field(default=None, exclude_if=lambda value: value is None)
    threshold: ThresholdParameters | None = Field(default=None, exclude_if=lambda value: value is None)
    trend_periods: list[tuple[date, date]] | None = Field(default=None, exclude_if=lambda value: value is None)
    # PrivateAttr: không lộ ra JSON schema của LLM, LLM không tự điền được.
    # model_copy giữ lại; model_dump / model_validate thì MẤT (không phải field).
    _unsupported_message: str | None = PrivateAttr(default=None)
    # Ứng viên đề xuất (#120): bản READY khi tin phạm vi kênh của LLM. Private → không vào prompt / schema.
    _proposed: "PlannerAnalysis | None" = PrivateAttr(default=None)

    @classmethod
    def unsupported(cls, message: str) -> Self:
        """Build an unsupported outcome that carries a user-facing reason.

        Args:
            message: Reason shown to the user, e.g. "Chưa có dữ liệu kênh Instagram.".

        Returns:
            An analysis with status unsupported and no suggestions.
        """
        analysis = cls(status=PlannerStatus.UNSUPPORTED)
        analysis._unsupported_message = message
        return analysis

    @property
    def unsupported_message(self) -> str | None:
        """Return the reason set by ``unsupported``, or None for a generic refusal."""
        return self._unsupported_message

    @property
    def proposed(self) -> "PlannerAnalysis | None":
        """Return the ready reading the Manager may confirm (#120), or None."""
        return self._proposed

    def with_proposal(self, candidate: "PlannerAnalysis | None") -> Self:
        """Return a copy carrying ``candidate`` as the proposed reading.

        Args:
            candidate: Ready single-metric ``query_metric`` analysis, or None to drop the proposal.

        Returns:
            A copy of this analysis; fields and other private state are unchanged.
        """
        copy = self.model_copy()
        copy._proposed = candidate
        return copy


@dataclass(frozen=True)
class _MetricVocabulary:
    labels: dict[str, tuple[str, ...]]
    ambiguous: dict[str, tuple[str, ...]]
    display_names: dict[str, str]


def _metric_text(value: str) -> str:
    return " ".join(normalize("NFC", value).casefold().split())


@cache
def _approved_metric_vocabulary(scope: RetrievalScope | None) -> _MetricVocabulary:
    # The deployed KB is a versioned read-only bundle. Cache successful loads
    # per scope; errors are not cached so the next ticket can recover.
    documents = load_knowledge_base().documents_for_indexing(
        role=scope.role if scope else "manager",
        allowed_domains=scope.domains if scope else DOMAIN_REGISTRY,
    )
    labels, ambiguous, display = {}, {}, {}
    for doc in documents:
        if doc.category == "metric":
            metric = doc.related_metrics[0]
            names = [alias.text for alias in doc.aliases if not alias.ambiguous]
            labels[metric] = tuple(_metric_text(name) for name in [doc.title, *names])
            display[metric] = names[0] if names else doc.title
        elif doc.category == "glossary" and len(doc.related_metrics) > 1:
            for alias in doc.aliases:
                if alias.ambiguous:
                    ambiguous[_metric_text(alias.text)] = doc.related_metrics
    return _MetricVocabulary(labels, ambiguous, display)


def _metric_vocabulary(scope: RetrievalScope | None) -> _MetricVocabulary:
    try:
        return _approved_metric_vocabulary(scope)
    except KnowledgeBaseError:
        logger.warning("planner_semantic_knowledge_unavailable")
        return _MetricVocabulary({}, {}, {})


def _literal_metric_label(text: str) -> str:
    return rf"(?<!\w){re.escape(text)}(?!\w)"


def _outside_single_metric(question: str) -> bool:
    return bool(_OUTSIDE_METRIC_SCOPE.search(question) or _PLANNED_METRIC_REQUEST.search(question))


def _only_metric_request_words(text: str) -> bool:
    return set(text.strip(" ,.!?;:").replace(",", " ").split()) <= _METRIC_REQUEST_WORDS


def _unqualified_metric_terms(question: str, vocabulary: _MetricVocabulary) -> set[str]:
    """Recognize a short ask about a glossary term after separating the calendar slot."""
    terms = set(vocabulary.ambiguous).union(_PUBLIC_AMBIGUOUS_METRIC_TERMS, {"tiền"})
    catches = set()
    periods = list(PERIOD_TOKEN.finditer(question))
    subject = PERIOD_TOKEN.sub(" ", question)
    for term in terms:
        pattern = _literal_metric_label(term)
        if not re.search(pattern, subject):
            continue
        if _only_metric_request_words(re.sub(pattern, " ", subject)):
            catches.add(term)
            continue
        if len(periods) == 1:
            # A short joiner directly between the measure and an explicit date
            # can be unresolved grammar. It can only lead to clarification.
            before = question[:periods[0].start()].rstrip()
            stem, _, joiner = before.rpartition(" ")
            if (
                joiner.isalpha() and len(joiner) <= 3 and joiner not in {"và", "hay", "and", "or"}
                and re.search(pattern + "$", stem)
                and _only_metric_request_words(re.sub(pattern, " ", stem + " " + question[periods[0].end():]))
            ):
                catches.add(term)
    return catches


_METRIC_CLARIFICATION = "Xác nhận một chỉ số thực tế cần lấy trong kỳ."
_MAX_METRIC_CHIPS = 6


def _metric_chips(metrics: Iterable[str], vocabulary: _MetricVocabulary) -> list[str]:
    """Build value-carrying chips ``Dùng <display_name>.`` in the given order, without duplicates.

    Metrics without a catalog display name are skipped; at most ``_MAX_METRIC_CHIPS`` chips.
    Example: ``["ad_spend", "reported_roas"]`` → ``["Dùng chi phí quảng cáo.", "Dùng ROAS báo cáo."]``.
    """
    names = [name for name in dict.fromkeys(metrics) if name in vocabulary.display_names]
    return [f"Dùng {vocabulary.display_names[name]}." for name in names[:_MAX_METRIC_CHIPS]]


def _metric_clarification(
    terms: set[str],
    vocabulary: _MetricVocabulary,
    intent: PlannerIntent,
    planner_metric: str | None = None,
) -> PlannerAnalysis:
    """Ask which metric the user means, with one chip per candidate metric.

    Args:
        terms: Ambiguous words read from the question, e.g. ``{"roas"}``.
        vocabulary: Metric vocabulary of the caller's Knowledge scope.
        intent: Intent whose capability must accept each candidate.
        planner_metric: Metric the Planner chose; used when ``terms`` give fewer than two candidates.

    Returns:
        A needs_clarification analysis. Chips are the families of ``terms`` when they give at
        least two candidates, else ``planner_metric`` followed by its confusable metrics; the
        generic prompt only when neither gives two chips.
    """
    accepts = CAPABILITY_REGISTRY[intent].accepts_metrics
    options = {
        name for term in terms for name in vocabulary.ambiguous.get(term, ())
        if name in vocabulary.display_names and accepts([name])
    }
    suggestions = _metric_chips(sorted(options), vocabulary)
    if len(suggestions) < 2 and planner_metric in vocabulary.display_names:
        available = [name for name in vocabulary.display_names if accepts([name])]
        suggestions = _metric_chips(
            [planner_metric, *_confusable_metrics(planner_metric, vocabulary, available)], vocabulary,
        )
    return PlannerAnalysis(
        status=PlannerStatus.NEEDS_CLARIFICATION,
        suggestions=suggestions if len(suggestions) > 1 else [_METRIC_CLARIFICATION],
    )


# "Top 5 chiến dịch tháng 11/2026" (AR12): xếp hạng chiến dịch mà không nêu chỉ số → hỏi chỉ số, không unsupported.
_RANK_SUBJECT = re.compile(
    r"(?<!\w)(?:top|bottom|xếp\s+hạng)\s*\d{1,3}\s+(?:các\s+)?(?:chiến\s+dịch|campaigns?)(?!\w)", re.IGNORECASE,
)
_RANK_FILLER_WORDS = _METRIC_REQUEST_WORDS | frozenset(
    "nào những các danh sách liệt kê đứng đầu nhất của trong ở tại theo kênh tháng tuần quý năm".split()
)


def _rank_without_metric(question: str, vocabulary: _MetricVocabulary) -> PlannerAnalysis | None:
    """Ask which metric to rank by when the question is only "top N chiến dịch" + period / channels.

    Returns None when a clarification line was already sent, a metric label is named, or any
    other word remains (e.g. "top 5 sản phẩm bán chạy" stays with the LLM's answer).
    """
    if "\n" in question or (subject := _RANK_SUBJECT.search(question)) is None:
        return None
    if _metric_label_matches(_metric_text(question), vocabulary)[0]:
        return None
    rest = question[:subject.start()] + " " + question[subject.end():]
    rest = _CHANNEL_MENTION.sub(" ", PERIOD_TOKEN.sub(" ", rest))
    words = re.findall(r"[^\W\d_]+", rest.casefold())
    if any(word not in _RANK_FILLER_WORDS for word in words):
        return None
    accepts = CAPABILITY_REGISTRY[PlannerIntent.RANK_METRIC].accepts_metrics
    chips = _metric_chips([name for name in METRIC_REGISTRY if accepts([name])], vocabulary)
    if not chips:
        return None
    logger.info("planner_rank_without_metric")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)


def _metric_in_family(metric: str, term: str, vocabulary: _MetricVocabulary) -> bool:
    family = vocabulary.ambiguous.get(term)
    if family is not None:
        return metric in family
    if term == "roas":
        return metric in ROAS_METRICS
    return metric.endswith("_revenue")


def _metric_label_matches(question: str, vocabulary: _MetricVocabulary) -> tuple[set[str], list[tuple[int, int]]]:
    """Return the metrics a folded question names by a full label, and the spans those labels cover."""
    matches = set()
    covered = []
    for metric in METRIC_REGISTRY:
        labels = [_metric_text(metric), *vocabulary.labels.get(metric, ())]
        patterns = [_literal_metric_label(label) for label in labels]
        if compatibility := _QUERY_METRIC_COMPATIBILITY_LABELS.get(metric):
            patterns.append(rf"(?<!\w)(?:{compatibility})(?!\w)")
        if hits := list(re.finditer("|".join(patterns), question)):
            matches.add(metric)
            covered.extend(hit.span() for hit in hits)
    return matches, covered


def _resolved_by_clarification(
    ticket: PlannerTicket, result: PlannerAnalysis, matches: set[str], terms: set[str], vocabulary: _MetricVocabulary,
) -> bool:
    """Return whether clarification lines already settle the bare metric family words of the first line.

    ticket_service appends each clarification answer on its own line ("ROAS tháng 9/2026 bao nhiêu"
    then "Dùng ROAS báo cáo."). When those lines name exactly the classifier's single metric, the
    whole question names no other metric, and every bare word ("ROAS") belongs to that metric's
    family, the bare word is the metric the user just picked, not a second ambiguous measure. A
    one-line question is never resolved this way.
    """
    _, *clarifications = ticket.question.split("\n")
    if not clarifications or len(result.metrics) != 1 or matches != set(result.metrics):
        return False
    clarified, _ = _metric_label_matches(_metric_text(" ".join(clarifications)), vocabulary)
    metric = result.metrics[0]
    return clarified == {metric} and all(_metric_in_family(metric, term, vocabulary) for term in terms)


def _query_metric_issue(
    ticket: PlannerTicket, result: PlannerAnalysis, vocabulary: _MetricVocabulary, *, single_value: bool = True,
) -> PlannerAnalysis | None:
    question = _metric_text(ticket.question)
    if single_value and _outside_single_metric(question):
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    matches, covered = _metric_label_matches(question, vocabulary)
    # A family name inside a complete metric label is not a second measure.
    terms = {
        term for term in set(vocabulary.ambiguous).union(_PUBLIC_AMBIGUOUS_METRIC_TERMS)
        if any(not any(start <= hit.start() and hit.end() <= end for start, end in covered)
               for hit in re.finditer(_literal_metric_label(term), question))
    }
    unqualified = _unqualified_metric_terms(question, vocabulary)
    if (unqualified or (matches and terms)) and not _resolved_by_clarification(
        ticket, result, matches, unqualified | terms, vocabulary,
    ):
        return _metric_clarification(unqualified | terms, vocabulary, result.intent, _first(result.metrics))
    if matches == set(result.metrics) and len(matches) == 1:
        return None
    if single_value and result.metrics and not matches:
        # A known label can contradict the classifier. Its absence alone says
        # nothing about which metric the user requests.
        metric = result.metrics[0]
        if PERIOD_TOKEN.sub(" ", question).strip(" ,.!?") and all(
            _metric_in_family(metric, term, vocabulary) for term in terms
        ):
            return None
    if matches or terms or single_value:
        terms.update(term for term, family in vocabulary.ambiguous.items() if matches.intersection(family))
        return _metric_clarification(terms, vocabulary, result.intent, _first(result.metrics))
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)


def _first(metrics: list[str]) -> str | None:
    return metrics[0] if metrics else None


def channel_filter_issue(channels: list[str] | None, excluded: list[str] | None) -> PlannerAnalysis | None:
    excluded_keys = set(excluded or [])
    if excluded_keys - EXCLUSION_CHANNELS:
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    if {channel.casefold() for channel in channels or []} & excluded_keys:
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION,
            suggestions=["Xác nhận kênh nào cần lấy và kênh nào cần loại trừ. Hai danh sách phải tách biệt."],
        )
    return None


def channel_names_pattern(names: set[str]) -> str:
    return r"(?:" + "|".join(re.escape(name) for name in sorted(names, key=lambda name: (-len(name), name))) + r")(?!\w)"


_UNAVAILABLE_NAMES = re.compile(rf"(?<!\w){channel_names_pattern(set(UNAVAILABLE_CHANNELS))}", re.IGNORECASE)


def unavailable_channels(question: str) -> list[str]:
    """List channels the question names that have no data, as the user wrote them.

    Args:
        question: Raw Ticket question.

    Returns:
        Names in order of first appearance, deduplicated ignoring case, e.g.
        ``["Instagram", "Zalo"]`` for "chi phí Instagram và zalo, ZALO tháng 10/2026".
        Empty when every channel mentioned is in the data.
    """
    found = sorted(
        [(match.start(), match[0]) for match in _UNAVAILABLE_NAMES.finditer(question)]
        + [(match.start(1), match[1]) for match in _UNAVAILABLE_X.finditer(question)]
    )
    names: dict[str, str] = {}
    for _, name in found:
        names.setdefault(name.casefold(), name)
    return list(names.values())


SALES_CHANNEL_FILTER_MESSAGE = (
    "Doanh thu đối soát chưa lọc được theo kênh (dữ liệu Sales chưa gắn kênh quảng cáo). "
    "Bỏ điều kiện kênh để xem toàn bộ, hoặc hỏi doanh thu quy gán / ROAS đối soát theo kênh."
)
_METRIC_LABELS = {
    metric: re.compile(rf"(?<!\w)(?:{label})(?!\w)", re.IGNORECASE)
    for metric, label in _QUERY_METRIC_COMPATIBILITY_LABELS.items()
}


def _sales_only(metrics: Iterable[str]) -> bool:
    metrics = list(metrics)
    return bool(metrics) and all(METRIC_REGISTRY[metric].domains == {"sales"} for metric in metrics)


def sales_channel_filter_issue(question: str, metrics: Iterable[str] = (), *, filtered: bool = False) -> PlannerAnalysis | None:
    """Refuse early a Sales-only metric with a channel condition (AR12: "doanh thu đối soát … trừ TikTok").

    Sales SQL has no channel column, so the plan builder refuses it anyway; asking channel
    or threshold chips first only leads to the same refusal. Read from the question (the only
    metric label named is Sales-only and a catalog channel is named) or from the LLM answer
    (``metrics`` Sales-only and ``filtered``: it set channels / exclude_channels).
    ``reconciled_roas`` spans Marketing + Sales, so it is never refused here.
    """
    named = {metric for metric, pattern in _METRIC_LABELS.items() if pattern.search(question)}
    from_question = _sales_only(named) and bool(_mentioned_channels(question))
    if from_question or (filtered and _sales_only(metrics)):
        return PlannerAnalysis.unsupported(SALES_CHANNEL_FILTER_MESSAGE)
    return None


def unavailable_channel_message(names: list[str]) -> str:
    """Return the refusal shown when a request names channels without data.

    Example: ``["Zalo"]`` → "Chưa có dữ liệu kênh Zalo. Dữ liệu hiện có: Facebook, Google, TikTok, Email."
    """
    return f"Chưa có dữ liệu kênh {', '.join(names)}. {AVAILABLE_CHANNELS_NOTE}"


def channel_wording_issue(text: str) -> PlannerAnalysis | None:
    """Refuse or ask back when ``text`` names a channel the data cannot answer for.

    Shared by Revise, which reads analyst feedback before any fast path or LLM call.

    Args:
        text: Ticket question or analyst feedback, NFC.

    Returns:
        ``unsupported`` with a reason for a channel without data ("Chỉ lấy Zalo"),
        ``needs_clarification`` for a bare "tt", otherwise None.
    """
    if missing := unavailable_channels(text):
        return PlannerAnalysis.unsupported(unavailable_channel_message(missing))
    if _AMBIGUOUS_TT.search(text):
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_AMBIGUOUS_TT_SUGGESTION])
    return None


def read_channel_scope(question: str, extra_names: frozenset[str] = frozenset()) -> tuple[set[str], set[str]] | None:
    """Read the include / exclude channel sets stated by explicit, bounded clauses.

    Args:
        question: Raw Ticket question.
        extra_names: Additional casefolded channel names to recognize besides the
            catalog channels, e.g. names the LLM already put in ``channels``.

    Returns:
        ``(include, exclude)`` as casefolded name sets, e.g. ``(set(), {"tiktok"})``
        for "không tính TikTok"; both empty when the question has no channel clause.
        None when the scope is uncertain: hedged wording, a clause without a known
        channel, an unknown name joined to a channel by "và" or labelled "kênh",
        "hoặc", a channel joined by "," or "và" in an exclude clause followed by a keep tail
        ("không tính Google, Facebook thì giữ", see ``_KEEP_TAILS``), two clauses of the same polarity that disagree, or a catalog channel
        or alias ("gg", "fb") mentioned outside any clause. A bare "trừ" without a channel ("trừ đơn hoàn
        hủy") is not a channel clause, and other text after a channel ends the list
        ("chỉ TikTok, ngưỡng 65%").
    """
    question = question.casefold()
    if _UNCERTAIN_SCOPE.search(question):
        return None
    names = re.compile(channel_names_pattern(set(EXCLUSION_CHANNELS) | extra_names))
    expected: dict[str, set[str]] = {"include": set(), "exclude": set()}
    scopes = list(_CHANNEL_SCOPE.finditer(question))
    for index, scope in enumerate(scopes):
        polarity = "exclude" if scope["exclude"] else "include"
        end = scopes[index + 1].start() if index + 1 < len(scopes) else len(question)
        clause = question[scope.end():end]
        first = names.match(clause)
        if first is None:
            # General words such as "cho" also introduce non-channel clauses, and so does a
            # bare "trừ" used as arithmetic ("doanh thu đã trừ đơn hoàn hủy").
            if scope["exclude"] == "trừ" and not scope["label"]:
                continue
            if polarity == "exclude" or scope["label"] or scope["include"].startswith(("chỉ", "riêng", "only")):
                return None
            continue
        clause_channels = {first[0]}
        position = first.end()
        while separator := _CHANNEL_LIST_SEPARATOR.match(clause, position):
            following = names.match(clause, separator.end())
            if following is None:
                # An unknown channel joined by "và" or labelled "kênh" is uncertain; other text ends the list.
                if _JOINED_BY_AND.search(separator[0]) or _CHANNEL_LABEL.match(clause, separator.end()):
                    return None
                break
            # "không tính Google, Facebook thì giữ / Google và Facebook vẫn tính": Facebook được giữ, không loại → hỏi lại.
            if polarity == "exclude" and _KEEP_TAIL.match(clause, following.end()):
                return None
            clause_channels.add(following[0])
            position = following.end()
        if re.match(r"\s+(?:hoặc|or)\b", clause[position:]):
            return None
        if expected[polarity] and expected[polarity] != clause_channels:
            return None
        expected[polarity] = clause_channels
    # Alias ("gg", "fb", "meta"...) cũng là nhắc kênh: "chi phí fb tháng 9/2026" mà không có mệnh đề kênh → hỏi lại.
    mentioned = re.findall(rf"(?<!\w){channel_names_pattern(set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES))}", question)
    stated = {canonical_channel(name) for name in expected["include"] | expected["exclude"]}
    if not {canonical_channel(name) for name in mentioned} <= stated:
        return None
    return expected["include"], expected["exclude"]


_EXCLUSION_WORDS = re.compile(rf"(?<!\w)(?:{_EXCLUSION_PREFIX})(?!\w)", re.IGNORECASE)
_OR_WORDS = re.compile(r"(?<!\w)(?:hoặc|or)(?!\w)", re.IGNORECASE)
# "So sánh Google và Facebook", "chi phí từng kênh": hỏi số tách theo kênh, không phải lọc gộp các kênh.
_CHANNEL_COMPARISON = re.compile(
    r"(?<!\w)(?:so\s+sánh|so\s+với|đối\s+chiếu|chênh\s+lệch|vs|versus|(?:từng|mỗi|theo)\s+kênh)(?!\w)",
    re.IGNORECASE,
)


_CHANNEL_MENTION = re.compile(
    rf"(?<!\w){channel_names_pattern(set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES))}", re.IGNORECASE
)
# Cách nói loại trừ ngoài _EXCLUSION_PREFIX ("ngoài Google", "không gồm Google", "Google thì thôi"):
# có từ phủ định trong 3 từ đứng trước, hoặc đuôi phủ định ngay sau (theo _negated của exp/channel-validate).
# "đừng / chớ / miễn lấy email": cấm đoán cũng là phủ định → LLM điền channels=["email"] không được tin là "lấy".
_NEGATION_WORDS = frozenset(
    {"không", "chưa", "chẳng", "đừng", "chớ", "miễn", "ngoài", "khác", "trừ", "bỏ", "loại",
     "except", "excluding", "without"}
)
_NEGATION_WINDOW = 3
_NEGATION_AFTER = re.compile(r"\s*,?\s*(?:thì\s+thôi|khỏi)(?!\w)", re.IGNORECASE)
# Sau một kênh: "với / và / ," rồi tới một từ (để xét có phải tên riêng ngoài catalog như "MySpace").
_JOINED_NAME = re.compile(r"\s*(?:,\s*(?:(?:và|với)\s+)?|\s(?:và|với)\s+)(?=(\w+))", re.IGNORECASE)


def _mentioned_channels(question: str) -> set[str]:
    """Return the catalog channels a question names, aliases included ("gg" → "google")."""
    return {canonical_channel(match[0]) for match in _CHANNEL_MENTION.finditer(question)}


def _negated(question: str, match: re.Match[str]) -> bool:
    """Return whether a channel mention is negated by a nearby word ("không gồm Google", "Google thì thôi")."""
    before = [word.strip(",.;:!?()\"'").casefold() for word in question[:match.start()].split()[-_NEGATION_WINDOW:]]
    return bool(_NEGATION_WORDS.intersection(before) or _NEGATION_AFTER.match(question, match.end()))


def _joined_to_unknown_name(question: str, match: re.Match[str]) -> bool:
    """Return whether a channel is joined by "với / và / ," to a capitalized non-catalog name ("Facebook với MySpace")."""
    joined = _JOINED_NAME.match(question, match.end())
    if joined is None:
        return False
    word_start = joined.end()
    return question[word_start].isupper() and _CHANNEL_MENTION.match(question, word_start) is None


# Từ so sánh ("so sánh / đối chiếu") chỉ là so sánh KÊNH khi câu nhắc ≥ 2 kênh hoặc nói tới kênh khác / tổng.
# "So sánh ROAS Google tháng 10 và tháng 11" (một kênh) là so sánh KỲ của kênh đó (AR12).
_OTHER_CHANNEL_SIDE = re.compile(
    r"(?<!\w)(?:kênh|channels?|tổng|toàn\s+bộ|tất\s+cả|còn\s+lại|khác|các\s+bên)(?!\w)", re.IGNORECASE,
)


def _compares_channels(question: str, mentions: list[re.Match[str]]) -> bool:
    if _CHANNEL_COMPARISON.search(question) is None:
        return False
    named = {canonical_channel(match[0]) for match in mentions}
    return len(named) != 1 or _OTHER_CHANNEL_SIDE.search(question) is not None


def _unverified_include_matches(question: str, included: set[str], excluded: list[str] | None) -> bool:
    """Return whether channels outside any channel clause still match an include-only LLM answer.

    For "team Facebook với TikTok" or "ben google" (no "chỉ / kênh / bên" clause), accept
    the LLM's ``channels`` only when the question has no exclusion word, no hedge
    ("không chỉ"), no "hoặc", no channel comparison ("so sánh Google và Facebook",
    "từng kênh"; one channel with no other side, as in "so sánh ROAS Google tháng 10 và
    tháng 11", compares periods and is allowed), no negated channel mention ("ngoài Google", "Google thì thôi"), no
    channel joined to an unknown capitalized name ("Facebook với MySpace"), and the
    channels it names (catalog names and aliases) are exactly the LLM's ``channels``.
    Any missing or extra channel is not accepted.
    """
    if not included or excluded:
        return False
    if (
        _EXCLUSION_WORDS.search(question)
        or _UNCERTAIN_SCOPE.search(question.casefold())
        or _OR_WORDS.search(question)
    ):
        return False
    mentions = list(_CHANNEL_MENTION.finditer(question))
    if _compares_channels(question, mentions):
        return False
    if any(_negated(question, match) or _joined_to_unknown_name(question, match) for match in mentions):
        return False
    return {canonical_channel(match[0]) for match in mentions} == {canonical_channel(name) for name in included}


# Từ phủ định so trên câu GỐC, nhận đúng dạng có dấu hoặc dạng ASCII trơn ("ko tinh gg", "tru gg ra").
# Không so trên bản bỏ dấu: "toàn bộ" / "bộ phận" (bộ→bo) và "lưu trữ" (trữ→tru) sẽ thành phủ định giả.
_NEGATION_WORDS_ACCENTED = frozenset({"không", "chưa", "ngoài", "trừ", "bỏ", "loại"})
_NEGATION_WORDS_ASCII = frozenset(
    {"khong", "ko", "chua", "ngoai", "tru", "bo", "loai", "except", "excluding", "without"}
)
# Câu không dấu: "toan bo", "bo phan", "luu tru" không phải phủ định → che đi (giữ độ dài để vị trí không lệch).
# Tập đệm đóng: chỉ các từ này được đứng giữa từ phủ định và kênh ("bỏ phần của email", "ko tinh gg").
# Danh từ khác chen vào ("không tính thuế Google") → phủ định danh từ đó, không phải kênh.
_NEGATION_FILLER_WORDS = frozenset({
    "tính", "kể", "gồm", "phần", "của", "kênh", "nguồn", "bên", "team", "các", "cả",
    "tinh", "ke", "gom", "phan", "cua", "kenh", "nguon", "ben", "cac", "ca",
})
_ASCII_FALSE_NEGATION = re.compile(r"(?<!\w)(?:toan\s+bo|bo\s+phan|luu\s+tru)(?!\w)", re.IGNORECASE)
_FOLDED_NEGATION_AFTER = re.compile(r"\s*,?\s*(?:thi\s+thoi|khoi)(?!\w)", re.IGNORECASE)
# Kênh nối "và / với / ," ngay sau một kênh đã bị phủ định cũng bị phủ định: "bỏ email với tiktok".
_FOLDED_CHANNEL_JOIN = re.compile(r"\s*(?:,\s*(?:(?:va|voi|and)\s+)?|\s(?:va|voi|and)\s+)", re.IGNORECASE)
# "Google, Facebook thì giữ": kênh có "thì" theo sau mở vế mới, không còn nằm trong danh sách loại.
_FOLDED_TOPIC = re.compile(r"\s*,?\s*thi(?!\s+thoi)(?!\w)", re.IGNORECASE)
_FOLDED_OR = re.compile(r"(?<!\w)(?:hoac|or)(?!\w)", re.IGNORECASE)
# "loại trừ Facebook, kênh MySpace": "kênh" + tên ngoài catalog là một kênh chưa biết → không tin tập loại.
_FOLDED_CHANNEL_LABEL = re.compile(r"(?<!\w)kenh\s+(?=\w)", re.IGNORECASE)
# Trừ "kênh còn lại / khác / kia": nói về phần không bị loại ("Ngoài TikTok thì … các kênh còn lại"), không phải kênh lạ.
_FOLDED_OTHER_CHANNELS = re.compile(r"(?:con\s+lai|khac|kia)(?!\w)", re.IGNORECASE)
_FOLDED_COMPARISON = re.compile(
    r"(?<!\w)(?:so\s+sanh|so\s+voi|doi\s+chieu|chenh\s+lech|vs|versus|(?:tung|moi|theo)\s+kenh)(?!\w)",
    re.IGNORECASE,
)
_FOLDED_UNCERTAIN = re.compile(r"(?<!\w)(?:(?:khong|ko)\s+(?:phai\s+)?chi|(?:khong|ko)\s+(?:can\s+)?loai|not\s+only)(?!\w)", re.IGNORECASE)


def _strip_accents(text: str) -> str:
    """Remove Vietnamese diacritics, keeping one character per NFC character ("Bỏ đi" → "Bo di")."""
    decomposed = normalize("NFD", normalize("NFC", text))
    stripped = "".join(char for char in decomposed if not combining(char))
    return stripped.replace("đ", "d").replace("Đ", "D")


_FOLDED_KEEP_TAIL = _keep_tail_regex(_strip_accents(tail) for tail in _KEEP_TAILS)


def _negated_original(text: str, folded: str, match: re.Match[str], start: int) -> bool:
    """Return whether a channel mention has a negation word just before or after it.

    Words are read from ``text`` (the NFC question with "toan bo" / "bo phan" / "luu tru"
    masked) and must be an accented negation ("bỏ", "trừ") or its plain ASCII form ("bo",
    "tru"), so "bộ phận Google" and "lưu trữ Google" are not negations. Between the
    negation and the channel only filler words may stand ("không tính phần của Google"),
    so "không tính thuế Google" negates the tax, not Google. Only words after ``start``
    (the end of the previous channel mention) count, so in "khong tinh Google, Facebook"
    the "khong" belongs to Google, not to Facebook. The "thì thôi / khỏi" tail is read on
    ``folded``.
    """
    if _FOLDED_NEGATION_AFTER.match(folded, match.end()):
        return True
    for word in reversed(text[start:match.start()].split()):
        word = word.strip(",.;:!?()\"'").casefold()
        if word in _NEGATION_WORDS_ACCENTED or word in _NEGATION_WORDS_ASCII:
            return True
        if word not in _NEGATION_FILLER_WORDS:
            return False
    return False


def _unverified_exclude_matches(question: str, included: set[str], excluded: list[str] | None) -> bool:
    """Return whether channels outside any channel clause still match an exclude-only LLM answer.

    For "T9/26 ko tinh gg", "tru gg ra" or "bỏ phần của email với tiktok ra" (no clause
    ``read_channel_scope`` can read), accept the LLM's ``exclude_channels`` only when it
    left ``channels`` empty and, mostly on the accent-stripped question: there is no hedge
    ("không chỉ"), no "hoặc", no channel comparison, no unknown name labelled "kênh"
    ("kênh MySpace"), no channel joined to an unknown capitalized name ("trừ Google với
    MySpace"), every channel mentioned is negated
    (a negation word, accented or plain ASCII as written in the question, before it and
    after the previous channel with only filler words such as "tính / phần / của" between, or
    "và / với / ," after a negated channel unless "thì" follows: "Facebook thì giữ"),
    no later channel followed by a keep tail ("Facebook vẫn tính / để nguyên", see
    ``_KEEP_TAILS``), and the channels mentioned (aliases included) are exactly ``exclude_channels``.

    Args:
        question: Raw Ticket question.
        included: Casefolded ``channels`` from the LLM.
        excluded: ``exclude_channels`` from the LLM.

    Returns:
        True when the exclude list is backed by the question, e.g. "tru gg ra" with
        ``["google"]``; False for "không tính Google, Facebook thì giữ" with
        ``["google", "facebook"]`` (Facebook is kept, not excluded).
    """
    if included or not excluded:
        return False
    question = normalize("NFC", question)
    folded = _strip_accents(question)
    masked = _ASCII_FALSE_NEGATION.sub(lambda hit: "_" * len(hit[0]), question)
    if (
        _FOLDED_UNCERTAIN.search(folded)
        or _FOLDED_OR.search(folded)
        or _FOLDED_COMPARISON.search(folded)
        or any(
            _CHANNEL_MENTION.match(folded, label.end()) is None
            and _FOLDED_OTHER_CHANNELS.match(folded, label.end()) is None
            for label in _FOLDED_CHANNEL_LABEL.finditer(folded)
        )
    ):
        return False
    # Vị trí trong `folded` trùng với câu gốc (bỏ dấu giữ 1 ký tự / 1 ký tự) → dùng lại được cho câu gốc.
    mentions = list(_CHANNEL_MENTION.finditer(folded))
    if not mentions or any(_joined_to_unknown_name(question, match) for match in mentions):
        return False
    previous: re.Match[str] | None = None
    for match in mentions:
        # "không tính Google, Facebook vẫn tính / để nguyên": kênh nối sau có đuôi giữ lại → không phải loại.
        if previous is not None and _FOLDED_KEEP_TAIL.match(folded, match.end()):
            return False
        chained = (
            previous is not None
            and _FOLDED_CHANNEL_JOIN.fullmatch(folded, previous.end(), match.start()) is not None
            and not _FOLDED_TOPIC.match(folded, match.end())
        )
        if not (chained or _negated_original(masked, folded, match, previous.end() if previous else 0)):
            return False
        previous = match
    return {canonical_channel(match[0]) for match in mentions} == {canonical_channel(name) for name in excluded}


# "tru" không dấu ngay trước kênh ("tru gg ra", "tru fb ra"): "trừ" (loại) hay không, LLM hay đọc ngược thành
# channels=[X] → không tin fallback nào, hỏi lại (kèm proposal). Che trước từ ghép không dấu chứa "tru"
# ("du tru / luu tru / tich tru / cu tru / tru so") để không kích hoạt nhầm. "trừ" có dấu không bị ảnh hưởng.
_ASCII_TRU_COMPOUND = re.compile(r"(?<!\w)(?:(?:du|luu|tich|cu)\s+tru|tru\s+so)(?!\w)", re.IGNORECASE)
# Tập đệm đóng, tối đa 2 từ giữa "tru" và kênh ("tru kenh gg", "tru phan cua fb", "tru di gg"). Không dùng \w+
# tự do: "tru chi phi quang cao Google" là "tru" đứng xa, không phải loại Google. _NEGATION_FILLER_WORDS thiếu "đi".
_TRU_FILLER_WORDS = ("kenh", "phan", "cua", "di", "cac", "ben", "nguon", "kênh", "phần", "của", "đi", "các", "bên", "nguồn")
_ASCII_TRU = re.compile(rf"(?<!\w)tru\s+(?:(?:{'|'.join(_TRU_FILLER_WORDS)})\s+){{0,2}}", re.IGNORECASE)


def _ascii_tru_before_channel(question: str) -> bool:
    """Return whether a plain ASCII "tru" stands right before a channel name ("tru gg ra").

    "tru" is read on the NFC question (so "trừ" with diacritics never matches) after
    masking compounds such as "du tru" / "luu tru"; up to two filler words from
    ``_TRU_FILLER_WORDS`` may stand between ("tru phan cua fb ra"). The channel is read
    on the accent-stripped question, aliases included ("gg", "fb").

    Args:
        question: Raw Ticket question.

    Returns:
        True for "Chi phí tháng 10/2026 tru gg ra" or "tru kenh gg ra"; False for
        "du tru chi phi Google", "tru chi phi quang cao Google" and "trừ Google ra".
    """
    question = normalize("NFC", question)
    folded = _strip_accents(question)
    masked = _ASCII_TRU_COMPOUND.sub(lambda hit: "_" * len(hit[0]), question)
    return any(_CHANNEL_MENTION.match(folded, hit.end()) for hit in _ASCII_TRU.finditer(masked))


def _validate_channel_scope(question: str, channels: list[str] | None, excluded: list[str] | None) -> bool:
    """Check both polarities against explicit, bounded channel clauses.

    When no clause can be read, a one-polarity answer whose channels are exactly the
    channels the question names is still accepted as ready (see ``_unverified_include_matches``
    and ``_unverified_exclude_matches``), as on develop. Those fallbacks refuse a negated
    mention ("đừng lấy email" → ``channels=["email"]``), so such a reversed reading is
    rejected here and ``_validate_analysis`` asks back with a proposal. Polarity is
    otherwise unchecked — a reversed reading the fallbacks miss is a known limitation.
    A plain ASCII "tru" right before a channel ("tru gg ra") is never accepted, whichever
    list the LLM filled (see ``_ascii_tru_before_channel``).
    """
    if _ascii_tru_before_channel(question):
        logger.info("channel_scope_ascii_tru")
        return False
    included_keys = {name.casefold() for name in channels or []}
    scope = read_channel_scope(question, frozenset(included_keys))
    if scope is not None:
        return scope == (included_keys, set(excluded or []))
    if _unverified_include_matches(question, included_keys, excluded):
        logger.info("channel_scope_unverified_include channels=%s", ",".join(sorted(included_keys)))
        return True
    if _unverified_exclude_matches(question, included_keys, excluded):
        logger.info("channel_scope_unverified_exclude channels=%s", ",".join(sorted(excluded or [])))
        return True
    return False


def _explicit_roas_gap(ticket: PlannerTicket) -> PlannerAnalysis | None:
    """Recover a classifier abstention only for an entirely recognized UC03 request."""
    question = ticket.question.casefold().strip(" ,.;?!")
    scope = _CHANNEL_SCOPE.search(question)
    intent_text = question[:scope.start()] if scope else question
    periods = list(PERIOD_TOKEN.finditer(intent_text))
    if len(periods) != 1:
        return None
    period = periods[0]
    # A recognized label and one period must account for the entire prefix.
    before = intent_text[:period.start()].strip(" ,;")
    after = intent_text[period.end():].strip(" ,;")
    if (before and after) or not _ROAS_GAP_LABEL.fullmatch(before or after):
        return None
    try:
        target, _ = resolve_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if target is None:
        return None

    filters = AnalysisFilters()
    if scope:
        name = channel_names_pattern(set(EXCLUSION_CHANNELS))
        remainder = question[scope.end():]
        if not re.fullmatch(rf"{name}(?:\s*(?:,\s*(?:(?:và|and)\s+)?|(?:và|and)\s+){name})*", remainder):
            return None
        names = normalize_channels(re.findall(rf"(?<!\w){name}", remainder))
        if scope["include"]:
            filters.channels = names
        else:
            filters.exclude_channels = names
    return PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING, Domain.SALES],
        metrics=["reported_roas", "reconciled_roas"],
        filters=filters,
    )


@dataclass(frozen=True)
class PlannerRun:
    analysis: PlannerAnalysis
    attempts: int
    validation_errors: tuple[str, ...]


class PlannerError(RuntimeError):
    """Sanitized technical failure for the caller's HTTP 500 handling."""

    def __init__(self, reason: str, attempts: int, validation_errors: tuple[str, ...] = ()):
        super().__init__(reason)
        self.attempts = attempts
        self.validation_errors = validation_errors


def _prompt() -> str:
    catalog = {
        "domains": sorted(DOMAIN_REGISTRY),
        "intents": sorted(CAPABILITY_REGISTRY),
        "metrics": {name: sorted(metric.domains) for name, metric in METRIC_REGISTRY.items()},
        "channel_ids": sorted(EXCLUSION_CHANNELS),
    }
    return (
        load_prompt("planner.md")
        .replace("{{catalog}}", json.dumps(catalog))
        .replace("{{schema}}", json.dumps(PlannerAnalysis.model_json_schema()))
    )


_RAG_EXAMPLES_K = 4
_RAG_EXAMPLES_TIMEOUT_SECONDS = 1.5
_background_searches: set[asyncio.Task] = set()


def _finish_in_background(task: asyncio.Task) -> None:
    """Keep a timed-out example search running so the bank embedding still gets cached.

    The task is referenced until it ends (so it is not garbage-collected) and its
    exception, if any, is consumed so asyncio does not warn about it.
    """
    _background_searches.add(task)

    def done(finished: asyncio.Task) -> None:
        _background_searches.discard(finished)
        if not finished.cancelled() and finished.exception() is not None:
            logger.warning("planner_rag_background_search_failed: %r", finished.exception())

    task.add_done_callback(done)
_RAG_HEADING = "Ví dụ gần nhất với Ticket này:"


def _rag_enabled() -> bool:
    """Return True when the experimental few-shot retrieval flag ``PLANNER_RAG_EXAMPLES=1`` is set."""
    return getenv("PLANNER_RAG_EXAMPLES") == "1"


_RAG_MAX_PER_GROUP_DEFAULT = 2


def _rag_max_per_group() -> int:
    """Return the per-``(intent, status)`` example cap from ``PLANNER_RAG_MAX_PER_GROUP``.

    Returns:
        The env value as an int (``0`` = plain top-k), or 2 when unset or invalid.
    """
    raw = getenv("PLANNER_RAG_MAX_PER_GROUP")
    if raw is None:
        return _RAG_MAX_PER_GROUP_DEFAULT
    try:
        return int(raw)
    except ValueError:
        logger.warning("invalid PLANNER_RAG_MAX_PER_GROUP=%r; using %d", raw, _RAG_MAX_PER_GROUP_DEFAULT)
        return _RAG_MAX_PER_GROUP_DEFAULT


def _rag_non_ready_top_only() -> bool:
    """Return False only when ``PLANNER_RAG_NON_READY_TOP1=0``; non-ready examples then rank freely."""
    return getenv("PLANNER_RAG_NON_READY_TOP1") != "0"


@cache
def _default_retriever() -> ExampleRetriever:
    """Build the shared retriever once: bundled example bank + OpenAI embedder."""
    return ExampleRetriever(load_examples(), default_embedder())


async def warm_example_bank() -> None:
    """Embed the shared example bank at startup when ``PLANNER_RAG_EXAMPLES=1``.

    A cold bank embed (~2.5s) is longer than the retrieval timeout, so without this the
    first ticket after a deploy falls back to the base prompt. Failures are only logged
    (``planner_rag_warm_failed``): the first search then embeds the bank as before.
    """
    if not _rag_enabled():
        return
    try:
        await _default_retriever().warm()
    except Exception:
        logger.warning("planner_rag_warm_failed", exc_info=True)


async def _system_prompt(question: str, retriever: ExampleRetriever | None) -> str:
    """Build the Planner system prompt, optionally ending with retrieved few-shot examples.

    With ``PLANNER_RAG_EXAMPLES`` off this is exactly ``_prompt()``. With it on, the top
    ``_RAG_EXAMPLES_K`` examples closest to ``question`` are appended at the end,
    at most ``PLANNER_RAG_MAX_PER_GROUP`` (default 2) per ``(intent, status)``;
    a non-ready example is kept only when it ranks first, unless
    ``PLANNER_RAG_NON_READY_TOP1=0``.
    Retrieval is best effort: an error, or a search slower than
    ``_RAG_EXAMPLES_TIMEOUT_SECONDS``, is logged and the base prompt is used, so
    an embedding outage or a slow provider never turns into a 502. A timed-out
    search keeps running in the background, so the first (cold) bank embedding
    is still cached for the next ticket instead of being cancelled every time.

    Args:
        question: Ticket question used as the retrieval query.
        retriever: Retriever to use; None falls back to the shared default one.

    Returns:
        The system prompt text.
    """
    base = _prompt()
    if not _rag_enabled():
        return base
    search = asyncio.ensure_future(
        (retriever or _default_retriever()).search(
            question,
            k=_RAG_EXAMPLES_K,
            max_per_group=_rag_max_per_group(),
            non_ready_top_only=_rag_non_ready_top_only(),
        )
    )
    try:
        examples = await asyncio.wait_for(asyncio.shield(search), timeout=_RAG_EXAMPLES_TIMEOUT_SECONDS)
    except TimeoutError:
        _finish_in_background(search)
        logger.warning("planner_rag_retrieval_timeout after %.1fs; using base prompt", _RAG_EXAMPLES_TIMEOUT_SECONDS)
        return base
    except Exception:  # noqa: BLE001 - retrieval must never fail the request
        logger.warning("planner_rag_retrieval_failed; using base prompt", exc_info=True)
        return base
    if not examples:
        return base
    return f"{base}\n\n{_RAG_HEADING}\n\n{format_examples(examples)}"


def _calendar_window(year: int, kind: str, number: int) -> Period:
    if kind == "tuần":
        start = date.fromisocalendar(year, number, 1)
        return start, start + timedelta(days=7)
    if kind == "quý":
        if not 1 <= number <= 4:
            raise ValueError("invalid_quarter")
        month, length = (number - 1) * 3 + 1, 3
    elif kind == "năm":
        month, length = 1, 12
    else:
        month, length = number, 1
    start = date(year, month, 1)
    next_year, next_month = divmod(month - 1 + length, 12)
    return start, date(year + next_year, next_month + 1, 1)


def _full_year(text: str) -> int:
    """Return a 4-digit year; a 2-digit one ("26" in "Q3/26", "T9/26") means 20YY."""
    return 2000 + int(text) if len(text) == 2 else int(text)


def _iso_window(year: str, period: str) -> Period:
    period = period.upper()
    kind = "tuần" if period.startswith("W") else "tháng"
    return _calendar_window(int(year), kind, int(period.removeprefix("W")))


def _parse_date(token: str) -> date:
    if "/" in token:
        day, month, year = map(int, token.split("/"))
        return date(year, month, day)
    return date.fromisoformat(token)


TARGET_LABELS = frozenset({"kỳ chính", "kỳ mục tiêu", "target"})


def explicit_period_roles(question: str, match: re.Match[str]) -> set[str]:
    prefix = _PERIOD_ROLE_PREFIX.search(question[: match.start()])
    suffix = _PERIOD_ROLE_SUFFIX.match(question[match.end() :])
    labels = (" ".join(label["role"].casefold().split()) for label in (prefix, suffix) if label)
    return {"target" if label in TARGET_LABELS else "base" for label in labels}


def ticket_periods(
    ticket: PlannerTicket, comparing: bool
) -> tuple[list[Period], list[tuple[str, int]], Period | None, dict[str, Period]]:
    periods: list[Period] = []
    date_ranges: list[Period] = []
    partial: list[tuple[str, int]] = []
    roles: dict[str, Period] = {}
    hint_match = _HINT_TOKEN.fullmatch(ticket.period_hint or "")
    if ticket.period_hint and hint_match is None:
        raise ValueError("invalid_period_hint")
    hint = _iso_window(*hint_match.groups()) if hint_match else None
    for match in PERIOD_TOKEN.finditer(ticket.question):
        if match["date_range"]:
            start, last_day = map(_parse_date, re.findall(_DATE_TOKEN, match["date_range"]))
            if start > last_day:
                raise ValueError("reversed_date_range")
            window = (start, last_day + timedelta(days=1))
            date_ranges.append(window)
        elif match["single_date"]:
            day = _parse_date(match["single_date"])
            window = (day, day + timedelta(days=1))
            periods.append(window)
        elif match["iso_year"]:
            window = _iso_window(match["iso_year"], match["iso_period"])
            periods.append(window)
        elif match["english_month"]:
            month = _ENGLISH_MONTHS[match["english_month"].casefold()]
            window = _calendar_window(int(match["english_year"]), "tháng", month)
            periods.append(window)
        elif match["q_number"]:
            number = match["q_number"].casefold()
            quarter = _ROMAN_QUARTERS[number] if number in _ROMAN_QUARTERS else int(number)
            window = _calendar_window(_full_year(match["q_short_year"] or match["q_year"]), "quý", quarter)
            periods.append(window)
        elif match["half"]:
            year, first_half = int(match["half_year"]), "đầu" in match["half"].casefold()
            window = (date(year, 1, 1), date(year, 7, 1)) if first_half else (date(year, 7, 1), date(year + 1, 1, 1))
            periods.append(window)
        elif match["modified_year"]:
            partial.append(("năm", int(match["modified_year_value"])))
            continue
        elif match["whole_year"]:
            window = _calendar_window(int(match["whole_year"]), "năm", 1)
            periods.append(window)
        elif match["month_range"]:
            year = _full_year(match["range_year"] or match["range_year4"])
            first, last = int(match["range_from"]), int(match["range_to"])
            if first > last:
                raise ValueError("reversed_date_range")
            window = (date(year, first, 1), _calendar_window(year, "tháng", last)[1])
            periods.append(window)
        else:
            if match["t_month"]:
                kind, number, year = "tháng", int(match["t_month"]), match["t_year"]
            else:
                kind, number, year = match["kind"].casefold(), int(match["number"]), match["year"]
            if match["short_year"]:
                # Chỉ còn tác dụng cho caller gọi thẳng (plan_revision); analyze_ticket đã nở 20–39 trước đó.
                short = _short_year(match["short_year"])
                if short is None:  # "năm 99": không đoán thế kỷ → thiếu năm, hỏi lại
                    partial.append((kind, number))
                    continue
                year = str(short)
            if not year and kind == "tháng":
                # Trước chỉ áp khi so sánh; câu gộp nhiều tháng ("gộp tháng 8 và tháng 9 năm 2026") cũng cần.
                shared_year = _SHARED_MONTH_YEAR.match(ticket.question, match.end())
                if shared_year:
                    year = shared_year[1] or shared_year[2]
            if year:
                window = _calendar_window(_full_year(year), kind, number)
            elif (
                hint_match is not None
                and hint is not None
                and kind == ("tuần" if hint_match[2].upper().startswith("W") else "tháng")
                and number == int(hint_match[2].upper().removeprefix("W"))
            ):
                window = hint
            else:
                partial.append((kind, number))
                continue
            periods.append(window)
        if comparing:
            for role in explicit_period_roles(ticket.question, match):
                if role in roles and roles[role] != window:
                    raise ValueError("conflicting_comparison_roles")
                roles[role] = window
    if not comparing and date_ranges:
        periods = [
            period
            for period in periods
            if not any(period[0] <= start and end <= period[1] for start, end in date_ranges)
        ]
    # "Tháng 10 thế nào?" rồi dòng làm rõ "Tháng 10/2026" (bấm chip hay tự gõ): "tháng 10" trơn đã có năm
    # ở dòng sau, không còn thiếu. Chỉ xét dòng làm rõ, đúng số tháng; năm ngoài coverage vẫn do coverage chặn.
    _, *clarifications = ticket.question.split("\n")
    clarified = {
        int(match["t_month"] or match["number"])
        for line in clarifications
        for match in PERIOD_TOKEN.finditer(line)
        if (match["t_month"] and match["t_year"])
        or (match["kind"] and match["kind"].casefold() == "tháng" and match["year"])
    }
    partial =[(kind, number) for kind, number in partial if not (kind == "tháng" and number in clarified)]
    return list(dict.fromkeys([*periods, *date_ranges])), partial, hint, roles


def resolve_periods(ticket: PlannerTicket, comparing: bool) -> tuple[Period | None, Period | None]:
    windows, partial, hint, roles = ticket_periods(ticket, comparing)
    if not comparing:
        if partial:
            if hint is not None:
                raise ValueError("conflicting_period_hint")
            return None, None
        if not windows:
            return hint, None
        windows.sort()
        if any(previous[1] != current[0] for previous, current in zip(windows, windows[1:])):
            raise ValueError("non_contiguous_periods")
        target = (windows[0][0], windows[-1][1])
        if hint is not None and hint != target:
            raise ValueError("conflicting_period_hint")
        return target, None

    if len(windows) > 2 or partial:
        raise ValueError("ambiguous_comparison_periods")

    target = roles.get("target")
    base = roles.get("base")
    if target is not None and target == base:
        raise ValueError("conflicting_comparison_roles")
    if len(windows) == 2:
        if target is None and base is None:
            if windows[0][0] == windows[1][0]:
                raise ValueError("ambiguous_comparison_periods")
            base, target = sorted(windows)
        elif target is None:
            target = next(window for window in windows if window != base)
        elif base is None:
            base = next(window for window in windows if window != target)
        if hint is not None and hint != target:
            raise ValueError("conflicting_period_hint")
        return target, base

    if windows and base is None:
        target = windows[0]
    if hint is not None:
        if (target is not None and target != hint) or base == hint:
            raise ValueError("conflicting_period_hint")
        target = hint
    return target, base


def _cumulative_wording(question: str) -> bool:
    """Return whether the question uses an aggregation word without a comparison / per-period word."""
    return bool(_CUMULATIVE_WORDS.search(question)) and not _PER_PERIOD_WORDS.search(question)


def _non_contiguous_periods(ticket: PlannerTicket) -> bool:
    """Return whether the periods named in the question have a gap ("tháng 8 và tháng 10/2026")."""
    try:
        resolve_periods(ticket, False)
    except ValueError as exc:
        return str(exc) == "non_contiguous_periods"
    except OverflowError:
        return False
    return False


_NON_CONTIGUOUS_SUM_SUGGESTION = (
    "Cộng dồn chỉ tính trên các tháng liền nhau — bạn muốn tổng cả khoảng (gồm tháng ở giữa) "
    "hay so sánh từng tháng?"
)


def asks_cumulative_range(ticket: PlannerTicket) -> bool:
    """Return whether the question wants one summed value over several whole months.

    True for "Gộp số liệu tháng 8 và tháng 9 năm 2026… tổng", "Q3/2026… tổng cộng" or
    "tổng T8 + T9/2026": an aggregation word, no comparison / per-period word ("so với",
    "biến động", "theo từng tháng"…), and a code-read period longer than one month.
    """
    if not _cumulative_wording(ticket.question):
        return False
    try:
        target, _ = resolve_periods(ticket, False)
    except (ValueError, OverflowError):
        return False
    if target is None:
        return False
    start, end = target
    return start.day == end.day == 1 and (end.year - start.year) * 12 + end.month - start.month > 1


def resolve_trend_range(ticket: PlannerTicket) -> Period | None:
    question = _TREND_MONTH_RANGE.sub(r"tháng \1/\4 \2 \3", ticket.question)
    normalized = ticket.model_copy(update={"question": question})
    tokens = list(PERIOD_TOKEN.finditer(question))
    windows, partial, hint, _ = ticket_periods(normalized, False)
    if partial:
        return None
    if len(tokens) == len(windows) == 2 and _RANGE_SEPARATOR.fullmatch(question[tokens[0].end():tokens[1].start()]):
        first, last = windows
        if first[0] >= last[0] or (hint is not None and hint != last):
            raise ValueError("ambiguous_trend_range")
        return first[0], last[1]
    return resolve_periods(normalized, False)[0]


def explicit_low_ratio(question: str) -> float | None:
    ratios = set()
    for number, percent in RATIO_TOKEN.findall(question):
        value = Decimal(number.replace(",", "."))
        if percent:
            value /= 100
        ratios.add(value)
    if not ratios:
        return None
    if len(ratios) != 1:
        raise ValueError("conflicting_low_ratio")
    ratio = ratios.pop()
    if not 0 < ratio <= 1:
        raise ValueError("invalid_low_ratio")
    return float(ratio)


def _inside_one_period(start: date, end: date, grain: Literal["month", "week"]) -> bool:
    last = end - timedelta(days=1)
    if grain == "week":
        return start.isocalendar()[:2] == last.isocalendar()[:2]
    return (start.year, start.month) == (last.year, last.month)


def _partial_grain_period(
    ticket: PlannerTicket,
    grain: Literal["month", "week"],
    target: tuple[date, date] | None,
    base: tuple[date, date] | None,
) -> bool:
    """Return whether the main or comparison period covers only part of one ``grain`` period.

    True for a day range or single day inside one month / ISO week ("từ 01/10 đến 15/10",
    "ngày 15/10"), which the report would label as the whole period; with grain week, for
    any period that does not start and end on a Monday (e.g. a whole month labelled by
    week); and, with any grain, for wording such as "nửa đầu tháng 10" or "7 ngày đầu
    tháng 10" that the resolver widens to the whole month. With grain month, also for a
    range over several months whose first or last month is partial ("từ 15/08 đến
    31/10"). A month-aligned range spanning several months ("tháng 8 và tháng 9",
    "quý 3") is left to plan_builder: summed for query_metric, refused otherwise.
    """
    periods = [period for period in (target, base) if period is not None]
    if any(_inside_one_period(*period, grain) and not is_full_grain_period(*period, grain) for period in periods):
        return True
    # Grain tuần: kỳ phải tròn tuần (đầu và cuối đều là thứ Hai), nếu không báo cáo gắn nhãn tuần sai ngày.
    if grain == "week" and any(start.weekday() != 0 or end.weekday() != 0 for start, end in periods):
        return True
    # Grain tháng: khoảng nhiều tháng cũng phải tròn tháng ở cả 2 đầu, nếu không plan_builder
    # sẽ cộng dồn / gắn nhãn "08–10/2026" cho số liệu chỉ từ 15/08.
    if grain == "month" and any(start.day != 1 or end.day != 1 for start, end in periods):
        return True
    # Cụm "N ngày đầu / nửa đầu tháng": LLM có thể trả grain tuần lẫn tháng → kiểm với mọi grain.
    return bool(periods) and bool(_PARTIAL_MONTH.search(ticket.question))


# Chỉ còn là fallback: câu không nhắc kênh catalog nào và LLM cũng không đọc ra kênh → không dựng được chip mang giá trị.
_CHANNEL_SCOPE_SUGGESTION = "Xác nhận danh sách kênh cần lấy và danh sách kênh cần loại trừ."
# Chip kênh mang giá trị (#127). Bộ sinh (_channel_scope_chip) và bộ đọc (_read_channel_chip) dùng chung các hằng
# này + CHANNEL_DISPLAY để chip nào sinh ra cũng đọc lại được khi Manager bấm (câu gửi lên = câu gốc + "\n" + chip).
_CHIP_INCLUDE = "Chỉ lấy"
_CHIP_EXCLUDE = "Không tính"
_CHIP_ALL = "Tất cả kênh"
_CHIP_JOIN, _CHIP_JOIN_LAST = ", ", " và "
_CHIP_MAX = 4
_CHIP_DISPLAY_TO_CODE = MappingProxyType({display.casefold(): code for code, display in CHANNEL_DISPLAY.items()})
_CHIP_LINE = re.compile(rf"(?P<verb>{_CHIP_INCLUDE}|{_CHIP_EXCLUDE})\s+(?P<names>.+)", re.IGNORECASE)
_CHIP_NAME_SEPARATOR = re.compile(
    rf"\s*{re.escape(_CHIP_JOIN.strip())}\s*|\s+{re.escape(_CHIP_JOIN_LAST.strip())}\s+",
    re.IGNORECASE,
)


def _chip_channel_codes(names: Iterable[str] | None) -> set[str]:
    """Return the catalog channels among ``names`` (aliases mapped, unknown names dropped)."""
    return {catalog_channel(name).strip().casefold() for name in names or []} & set(CHANNEL_DISPLAY)


def _join_channel_names(codes: set[str]) -> str:
    """Join catalog channels as display names in catalog order ("Google và TikTok", "Google, TikTok và Email")."""
    names = [display for code, display in CHANNEL_DISPLAY.items() if code in codes]
    if len(names) == 1:
        return names[0]
    return f"{_CHIP_JOIN.join(names[:-1])}{_CHIP_JOIN_LAST}{names[-1]}"


def _channel_scope_chip(include: set[str], exclude: set[str]) -> str:
    """Return the chip text for a channel scope of catalog codes; include wins when both are set.

    Example: ``({"google"}, set())`` → "Chỉ lấy Google"; ``(set(), set())`` → "Tất cả kênh".
    """
    if include:
        return f"{_CHIP_INCLUDE} {_join_channel_names(include)}"
    if exclude:
        return f"{_CHIP_EXCLUDE} {_join_channel_names(exclude)}"
    return _CHIP_ALL


def _channel_scope_chips(question: str, channels: list[str] | None, excluded: list[str] | None) -> list[str]:
    """Build value-carrying channel chips for a channel-scope ask-back (#127).

    Order: the LLM's reading (when it named a catalog channel), then "Chỉ lấy" / "Không tính"
    over every catalog channel the question names (aliases included), then "Tất cả kênh";
    duplicates removed, at most ``_CHIP_MAX``. The list is the same with or without a
    proposal: the UI shows chips only when there is no proposal (docs/api_contract.md),
    so whenever the proposal is dropped (verifier, builder, last clarification turn)
    every chip, the LLM's reading included, is still there.

    Args:
        question: Ticket question, clarification lines included.
        channels: Include channels read by the LLM, possibly aliases ("gg").
        excluded: Exclude channels read by the LLM.

    Returns:
        Chip texts, e.g. ``["Không tính TikTok và Email", "Chỉ lấy TikTok và Email", "Tất cả kênh"]``
        for an LLM reading of "không tính Email và TikTok"; ``[_CHANNEL_SCOPE_SUGGESTION]``
        when neither the question nor the LLM names a catalog channel.
    """
    llm_include, llm_exclude = _chip_channel_codes(channels), _chip_channel_codes(excluded)
    mentioned = _mentioned_channels(question) & set(CHANNEL_DISPLAY)
    chips = []
    if llm_include or llm_exclude:
        chips.append(_channel_scope_chip(llm_include, llm_exclude))
    if mentioned:
        chips += [_channel_scope_chip(mentioned, set()), _channel_scope_chip(set(), mentioned)]
    if not chips:
        return [_CHANNEL_SCOPE_SUGGESTION]
    chips.append(_CHIP_ALL)
    return list(dict.fromkeys(chips))[:_CHIP_MAX]


def _read_channel_chip(question: str) -> tuple[set[str], set[str]] | None:
    """Read the newest channel chip the Manager clicked among the clarification lines.

    The first line is the original question and is never read as a chip. The other lines
    are read from the bottom up: the newest chip line wins over earlier ones, and lines
    that are not chips (a period answer such as "tháng 10/2026", "Xác nhận: …") are
    skipped, so a chip still applies after a later ask-back about something else.
    Only a whole line in chip form counts (see ``_parse_channel_chip``).

    Args:
        question: Ticket question joined with its clarification lines by "\\n".

    Returns:
        ``(include, exclude)`` catalog codes of the newest chip, e.g. ``(set(), {"google"})``
        for "Chi phí tru gg ra\\nKhông tính Google\\ntháng 10/2026"; None when no
        clarification line is a chip.
    """
    _, *clarifications = normalize("NFC", question).split("\n")
    for line in reversed(clarifications):
        if (scope := _parse_channel_chip(line)) is not None:
            return scope
    return None


def _parse_channel_chip(line: str) -> tuple[set[str], set[str]] | None:
    """Parse one line in chip form ("Chỉ lấy Google và TikTok", "Không tính Email", "Tất cả kênh").

    Every name must be a catalog display name listed once; anything else ("hoặc", "Zalo")
    is not a chip. A trailing "." and surrounding spaces are ignored.

    Returns:
        ``(include, exclude)`` catalog codes, ``(set(), set())`` for "Tất cả kênh", or None.
    """
    line = line.strip().rstrip(".").strip()
    if line.casefold() == _CHIP_ALL.casefold():
        return set(), set()
    match = _CHIP_LINE.fullmatch(line)
    if match is None:
        return None
    codes: list[str] = []
    for name in _CHIP_NAME_SEPARATOR.split(match["names"]):
        code = _CHIP_DISPLAY_TO_CODE.get(name.strip().casefold())
        if code is None or code in codes:
            return None
        codes.append(code)
    scope = set(codes)
    return (scope, set()) if match["verb"].casefold() == _CHIP_INCLUDE.casefold() else (set(), scope)


# "tru gg ra", "tru gg, fb ra": sau kênh đầu, các kênh nối bằng "," / "và" / "với" (đọc trên câu bỏ dấu), rồi "ra".
_FOLDED_TRU_CHANNEL_JOIN = re.compile(r"\s*,\s*(?:(?:va|voi)\s+)?|\s+(?:va|voi)\s+", re.IGNORECASE)
_TRU_TAIL = re.compile(r"\s+ra(?!\w)", re.IGNORECASE)


def _ascii_tru_clauses(text: str) -> list[tuple[int, int, list[str]]]:
    """Find every plain ASCII "tru <channel list> [ra]" clause: ``(start, end, catalog channels)``.

    Detection matches ``_ascii_tru_before_channel`` (compounds such as "du tru" are masked,
    "trừ" with diacritics never matches); positions are shared between the NFC text and its
    accent-stripped copy, which keeps one character per character.
    """
    folded = _strip_accents(text)
    masked = _ASCII_TRU_COMPOUND.sub(lambda hit: "_" * len(hit[0]), text)
    clauses = []
    for hit in _ASCII_TRU.finditer(masked):
        channel = _CHANNEL_MENTION.match(folded, hit.end())
        if channel is None:
            continue
        names, end = [canonical_channel(channel[0])], channel.end()
        while (join := _FOLDED_TRU_CHANNEL_JOIN.match(folded, end)) and (
            following := _CHANNEL_MENTION.match(folded, join.end())
        ):
            names.append(canonical_channel(following[0]))
            end = following.end()
        if tail := _TRU_TAIL.match(text, end):
            end = tail.end()
        clauses.append((hit.start(), end, names))
    return clauses


def _rewrite_ascii_tru_clauses(text: str, clause: Callable[[list[str]], str]) -> str:
    text = normalize("NFC", text)
    for start, end, names in reversed(_ascii_tru_clauses(text)):
        text = f"{text[:start]} {clause(names)} {text[end:]}"
    return re.sub(r"\s+([,.;?!])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()


def _drop_ascii_tru_clause(text: str) -> str:
    """Remove every plain ASCII "tru <channel list> [ra]" clause ("tru gg ra", "tru Google, Facebook ra")."""
    return _rewrite_ascii_tru_clauses(text, lambda _names: "")


def _ascii_tru_as_exclusion(text: str) -> str:
    """Spell every plain ASCII "tru <channels>" as "không tính <channels>" ("tru Email" → "không tính Email").

    "tru" before a channel can only mean "trừ" (exclude), but the LLM reads it as "chỉ lấy" or as the
    UC03 subtraction (J32, AR12 N82). Only the LLM text changes; ``_validate_channel_scope`` still asks
    back on the original question, now with an exclude-only proposal.
    """
    return _rewrite_ascii_tru_clauses(text, lambda names: _chip_clause((set(), set(names))) or "")


def _chip_clause(scope: tuple[set[str], set[str]]) -> str | None:
    """Return a chip as an inline clause ("không tính Google", "chỉ lấy Google và TikTok"); None for all channels."""
    chip = _channel_scope_chip(*scope)
    return None if chip == _CHIP_ALL else chip[0].lower() + chip[1:]


def _llm_question(question: str) -> str:
    """Rewrite a question whose clarification lines hold a channel chip into one line for the LLM (#127).

    Probes with the real LLM: a chip on its own line ("…\\nKhông tính Google"), any other
    clarification line after it ("…\\ntháng 10/2026"), or a plain "tru gg ra" all made it
    answer ``unsupported``, while the same content as one sentence came back ready. So, only
    when some clarification line is a chip: drop "tru <channel> ra" from the original
    question (the chip already states the scope), then join every clarification line with
    ", " — the newest chip as a clause ("không tính Google"; "Tất cả kênh" adds none; older
    chips are dropped, as in ``_read_channel_chip``), other lines verbatim. Without a chip
    the question is returned unchanged, except that a plain "tru <channel>" is spelled
    "không tính <channel>" (``_ascii_tru_as_exclusion``). Only the text sent to the LLM changes: the ticket,
    its clarifications and every code check keep the original question.

    Args:
        question: Normalized question joined with its clarification lines by "\\n".

    Returns:
        The LLM text, e.g. "Chi phí quảng cáo tháng 10/2026, không tính Google, tháng 10/2026"
        for "Chi phí quảng cáo tháng 10/2026 tru Google ra\\nKhông tính Google\\ntháng 10/2026".
    """
    first, *clarifications = question.split("\n")
    chips = [_parse_channel_chip(line) for line in clarifications]
    newest = max((index for index, chip in enumerate(chips) if chip is not None), default=None)
    if newest is None:
        return _ascii_tru_as_exclusion(question) if _ascii_tru_before_channel(first) else question
    parts = [_drop_ascii_tru_clause(first).rstrip(" ,.;?!")]
    for index, (line, chip) in enumerate(zip(clarifications, chips, strict=True)):
        if chip is None:
            parts.append(line.strip())
        elif index == newest:
            parts.append(_chip_clause(chip) or "")
    return ", ".join(part for part in parts if part)


def period_coverage_issue(
    domains: Iterable[str], periods: Iterable[tuple[date, date] | None],
) -> PlannerAnalysis | None:
    """Ask back when any month of a resolved period lies outside the domains' data coverage.

    Coverage of several domains is their overlap. A period only partly inside ("Q3/2026"
    with data from 08/2026) is outside too, because the missing month would read as 0.
    The warning log carries only the periods and domains, never the question.

    Args:
        domains: Domains of the analysis, e.g. ``["marketing", "sales"]``.
        periods: Resolved ``(start, end)`` windows, end exclusive; None entries are skipped.

    Returns:
        A needs_clarification analysis without proposal, e.g. suggestion
        "Dữ liệu hiện có từ 08/2026 đến 11/2026 …", or None when every period is covered.
    """
    coverage = [data_coverage()[Domain(name)] for name in domains]
    windows = [window for window in periods if window is not None]
    if not coverage or not windows:
        return None
    first = max(item.first_month for item in coverage)
    last = min(item.last_month for item in coverage)
    if all(item.covers(*window) for item in coverage for window in windows):
        return None
    logger.warning(
        "period_outside_coverage periods=%s domains=%s",
        ",".join(f"{start.isoformat()}..{end.isoformat()}" for start, end in windows),
        ",".join(sorted(str(name) for name in domains)),
    )
    return PlannerAnalysis(
        status=PlannerStatus.NEEDS_CLARIFICATION,
        suggestions=[f"Dữ liệu hiện có từ {first:%m/%Y} đến {last:%m/%Y} — chọn kỳ nằm trong khoảng này."],
    )


# Từ được phép còn lại trong câu "metric + kỳ + phạm vi kênh" (AR12 N90): từ hỏi + từ phạm vi kênh + kênh catalog.
_COVERAGE_ONLY_WORDS = _METRIC_REQUEST_WORDS | frozenset(
    "không tính gồm chỉ lấy riêng trừ tru ngoại loại ngoài bỏ ra và với kênh của các nhé nha ạ số liệu".split()
) | frozenset(CHANNEL_DISPLAY)


def _unsupported_period_coverage_issue(
    ticket: PlannerTicket, vocabulary: _MetricVocabulary,
) -> PlannerAnalysis | None:
    """Turn an LLM ``unsupported`` back into a period ask-back when the only problem is coverage (AR12 N90).

    Live: "chi phí quảng cáo quý 3/2026, không tính email và tru Facebook" came back
    ``unsupported`` although Q3/2026 only lies partly outside the data (08–11/2026), which the
    contract answers with an ask-back. Only a question made of nothing but catalog metric
    labels, explicit periods and channel scope words qualifies; any other word (forecast,
    write, SQL, a threshold, "top", an unknown subject) keeps the LLM refusal. Sales-only
    metrics with a channel filter stay refused too.

    Returns:
        The ``period_coverage_issue`` ask-back, or None to keep ``unsupported``.
    """
    question = _metric_text(ticket.question)
    if _outside_single_metric(question):
        return None
    metrics, covered = _metric_label_matches(question, vocabulary)
    if not metrics or sales_channel_filter_issue(question, metrics):
        return None
    rest = "".join(" " if any(start <= i < end for start, end in covered) else char for i, char in enumerate(question))
    words = PERIOD_TOKEN.sub(" ", rest).replace(",", " ").replace(".", " ").split()
    if not set(word.strip("!?;:") for word in words) <= _COVERAGE_ONLY_WORDS:
        return None
    try:
        windows, _, _, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    domains = {str(domain) for metric in metrics for domain in METRIC_REGISTRY[metric].domains}
    return period_coverage_issue(domains, windows)


_MAX_PERIOD_CHIPS = 3


def _covered_months(domains: Iterable[str]) -> list[date]:
    """List the first day of every month covered by all ``domains``, newest first."""
    coverage = [data_coverage()[Domain(name)] for name in domains]
    if not coverage:
        return []
    first = max(item.first_month for item in coverage)
    month = min(item.last_month for item in coverage)
    months = []
    while month >= first:
        months.append(month)
        month = (month - timedelta(days=1)).replace(day=1)
    return months


def _period_chips(ticket: PlannerTicket, domains: Iterable[str]) -> list[str]:
    """Build month chips from the domains' data coverage, e.g. ``["Tháng 11/2026", "Tháng 10/2026"]``.

    A month the question names without a year ("Tháng 10 thế nào?") gives only that month in
    each covered year; otherwise the ``_MAX_PERIOD_CHIPS`` newest covered months. Newest first.
    """
    months = _covered_months(domains)
    try:
        _, partial, _, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        partial = []
    asked = {number for kind, number in partial if kind == "tháng"}
    chosen = [month for month in months if month.month in asked] or months
    return [f"Tháng {month.month}/{month.year}" for month in chosen[:_MAX_PERIOD_CHIPS]]


def _missing_slot_clarification(
    result: PlannerAnalysis,
    ticket: PlannerTicket,
    question: str,
    vocabulary: _MetricVocabulary,
    knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Replace the LLM's prompt-style chips with value chips when one query_metric slot is missing (#133).

    Code reads the question and its clarification lines itself; the LLM's suggestions are not parsed.
    Slots are asked one at a time, metric first, then period:

    1. No metric label read: ``Dùng <display_name>.`` for every metric of the caller's
       Knowledge scope (RBAC) that query_metric accepts, in ``METRIC_REGISTRY`` order, at most
       ``_MAX_METRIC_CHIPS``. A family word ("doanh thu") narrows the chips to its family.
    2. Exactly one metric, in scope, and no main period: month chips from the coverage of the
       metric's domains (see ``_period_chips``).
    3. Exactly one metric, in scope, and a main period: both slots are known, so the LLM's
       ask-back gets a ready proposal (see ``_slot_proposal``).

    Args:
        result: The LLM's needs_clarification analysis.
        ticket: Ticket whose question holds the original line plus clarification lines.
        question: ``ticket.question`` folded by ``_metric_text``.
        vocabulary: Metric vocabulary of the caller's Knowledge scope.
        knowledge_scope: Caller's Knowledge scope, for re-validating a proposal.

    Returns:
        A needs_clarification analysis with value chips or with a proposal, or None to keep
        the LLM's own clarification (several metrics, a period error, comparison period,
        threshold and other cases).
    """
    matches, _ = _metric_label_matches(question, vocabulary)
    if not matches:
        accepts = CAPABILITY_REGISTRY[PlannerIntent.QUERY_METRIC].accepts_metrics
        terms = {
            term for term in set(vocabulary.ambiguous).union(_PUBLIC_AMBIGUOUS_METRIC_TERMS)
            if re.search(_literal_metric_label(term), question)
        }
        if terms:
            family = _metric_clarification(terms, vocabulary, PlannerIntent.QUERY_METRIC)
            return family if family.suggestions != [_METRIC_CLARIFICATION] else None
        chips = _metric_chips([name for name in METRIC_REGISTRY if accepts([name])], vocabulary)
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips) if chips else None
    if len(matches) != 1:
        return None
    metric = next(iter(matches))
    if metric not in vocabulary.display_names:
        return None  # ngoài Knowledge scope của người hỏi: không gợi ý kỳ, để luồng cũ chặn
    try:
        target, _ = resolve_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if target is not None:
        return _slot_proposal(result, ticket, metric, target, knowledge_scope)
    chips = _period_chips(ticket, METRIC_REGISTRY[metric].domains)
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips) if chips else None


# Từ của intent khác query_metric mà _OUTSIDE_METRIC_SCOPE chưa bắt (nó cần số / "so sánh" / "xếp hạng"…).
_NOT_SINGLE_VALUE = re.compile(
    r"\b(?:so với|tháng trước|kỳ trước|cùng kỳ|ngưỡng|vượt|chênh|biến động|thay đổi|"
    r"top|bottom|xếp|rank|compare|vs|threshold|trend)\b"
)


def _slot_proposal(
    result: PlannerAnalysis,
    ticket: PlannerTicket,
    metric: str,
    target: tuple[date, date],
    knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Attach a ready reading built from the slots code read when the LLM still asks back.

    Measured with the real LLM: after the Manager clicks a period chip ("Chi phí quảng cáo là
    bao nhiêu?" then "Tháng 11/2026"), the classifier keeps asking for the period although both
    slots are on the lines. The candidate is a single-metric query_metric over ``target`` (month
    grain, every channel); it goes through ``_validate_analysis`` like an LLM reading, then the
    #124 flow (verifier, plan builder, Proposal, [Đúng]). No extra LLM call is made here.

    Args:
        result: The LLM's needs_clarification analysis, kept as the ask-back.
        ticket: Ticket whose question holds the original line plus clarification lines.
        metric: The one in-scope metric code read from the question.
        target: Main period resolved by ``resolve_periods``, end exclusive.
        knowledge_scope: Caller's Knowledge scope.

    Returns:
        ``result`` carrying the candidate as proposal, or None (old behaviour) when the
        question names a channel or a comparison / threshold / ranking word, or the
        candidate is not a ready single-metric query_metric.
    """
    folded = _metric_text(ticket.question)
    if _mentioned_channels(ticket.question) or _NOT_SINGLE_VALUE.search(folded):
        return None
    candidate = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.QUERY_METRIC,
        domains=sorted(Domain(name) for name in METRIC_REGISTRY[metric].domains),
        metrics=[metric],
        filters=AnalysisFilters(grain="month", period_start=target[0], period_end=target[1]),
    )
    try:
        candidate = _validate_analysis(candidate, ticket, knowledge_scope=knowledge_scope)
    except ValueError:
        return None
    if (
        candidate.status != PlannerStatus.READY
        or candidate.intent != PlannerIntent.QUERY_METRIC
        or candidate.metrics != [metric]
    ):
        return None
    logger.info("planner_slot_proposal metric=%s", metric)
    return result.with_proposal(candidate)


_ERROR_CODE = re.compile(r"[a-z_]+")


def safe_error_detail(exc: Exception) -> str:
    """Return a log-safe detail for an exception: its internal error code, or else its class name.

    Internal codes ("query_metric_invalid_metrics") are logged as is. Any other message
    (spaces, capitals, punctuation; e.g. a pydantic ``ValidationError``, which is a
    ``ValueError``) may quote user input, so only the class name is returned.

    Args:
        exc: The caught exception.

    Returns:
        ``"invalid_plan_metrics"`` for ``PlanBuildError("invalid_plan_metrics")``;
        ``"ValueError"`` for ``ValueError("Bad Input: Chi phí email")``.
    """
    message = str(exc)
    return message if _ERROR_CODE.fullmatch(message) else type(exc).__name__


def _channel_scope_candidate(
    result: PlannerAnalysis, ticket: PlannerTicket, knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Re-validate trusting the LLM's channel scope; keep only a ready single-metric query_metric.

    Every other check (unmentioned_channel, channel_filter_issue, capability, period…) still
    runs. A check that raises means no proposal, never a Planner retry.

    A question that names a channel ("spend gg", "Google ấy") but a candidate with neither
    ``channels`` nor ``exclude_channels`` is dropped: the proposal sentence would have no
    channel clause, so the Manager could not see the channel was lost.

    A candidate is also dropped when its ``channels`` (include) may be reversed: the question
    has a plain ASCII "tru" before a channel ("tru gg ra", see ``_ascii_tru_before_channel``),
    or names an included channel negated ("đừng lấy email", see ``_negated``). A wrong-way
    proposal is worse than asking back; an exclude-only candidate ("tru gg" → exclude
    google) keeps its proposal.
    """
    try:
        candidate = _validate_analysis(result, ticket, knowledge_scope=knowledge_scope, trust_channel_scope=True)
    except ValueError as exc:
        # pydantic ValidationError cũng là ValueError, message có thể chứa input người dùng → safe_error_detail.
        logger.info("planner_proposal_dropped reason=invalid_candidate detail=%s", safe_error_detail(exc))
        return None
    if (
        candidate.status != PlannerStatus.READY
        or candidate.intent != PlannerIntent.QUERY_METRIC
        or len(candidate.metrics) != 1
    ):
        return None
    filters = candidate.filters or AnalysisFilters()
    if _mentioned_channels(ticket.question) and not (filters.channels or filters.exclude_channels):
        logger.info("planner_proposal_dropped reason=channel_missing")
        return None
    # Proposal ngược chiều ("tru gg ra", "đừng lấy email" mà ứng viên lại CHỈ LẤY kênh đó) nguy hiểm hơn hỏi lại.
    # Ứng viên loại trừ ("tru gg" → exclude google) là đúng chiều → giữ.
    included = set(filters.channels or [])
    if (included and _ascii_tru_before_channel(ticket.question)) or any(
        canonical_channel(match[0]) in included and _negated(ticket.question, match)
        for match in _CHANNEL_MENTION.finditer(ticket.question)
    ):
        logger.info("planner_proposal_dropped reason=channel_polarity")
        return None
    return candidate


def _validate_analysis(
    result: PlannerAnalysis,
    ticket: PlannerTicket,
    *,
    knowledge_scope: RetrievalScope | None = None,
    trust_channel_scope: bool = False,
) -> PlannerAnalysis:
    llm_result = result  # bản gốc của LLM, để chạy lại khi dựng ứng viên đề xuất
    # Kênh chưa có dữ liệu: đọc từ câu gốc, không phụ thuộc output LLM (kể cả output lỗi) → kiểm đầu tiên.
    # Không map về kênh gần nhất, không hỏi lại — báo thẳng là chưa có.
    if missing := unavailable_channels(ticket.question):
        return PlannerAnalysis.unsupported(unavailable_channel_message(missing))
    # LLM hỏi lại câu Sales-only + lọc kênh: chip nào cũng dẫn tới cùng lời từ chối của builder → báo luôn (AR12).
    # LLM READY giữ luồng cũ (builder từ chối) trừ khi guard bên dưới sắp hỏi lại.
    if (
        result.status == PlannerStatus.NEEDS_CLARIFICATION
        and _read_channel_chip(ticket.question) is None
        and (sales_issue := sales_channel_filter_issue(ticket.question))
    ):
        return sales_issue
    domains = set(result.domains)
    if len(result.domains) != len(domains):
        raise ValueError("duplicate_domains")

    if len(result.metrics) != len(set(result.metrics)):
        raise ValueError("duplicate_metrics")
    for name in result.metrics:
        metric = METRIC_REGISTRY.get(name)
        if metric is None:
            raise ValueError("unknown_metric")
        if not metric.domains.issubset(domains):
            raise ValueError("missing_metric_domains")

    if result.status == PlannerStatus.UNSUPPORTED:
        if (
            result.intent is not None or result.domains or result.metrics or result.filters is not None
            or result.metric_scope or result.ranking or result.threshold or result.trend_periods
        ):
            raise ValueError("unsupported_has_analysis")
        # LLM từ chối câu chỉ có metric + kỳ ngoài coverage + phạm vi kênh → hỏi lại kỳ như contract (AR12 N90).
        if coverage_issue := _unsupported_period_coverage_issue(ticket, _metric_vocabulary(knowledge_scope)):
            return coverage_issue
    if result.status == PlannerStatus.NEEDS_CLARIFICATION:
        if not any(suggestion.strip() for suggestion in result.suggestions):
            raise ValueError("clarification_requires_suggestions")
    elif result.suggestions:
        raise ValueError("unexpected_suggestions")

    if result.status != PlannerStatus.READY and (
        rank_issue := _rank_without_metric(ticket.question, _metric_vocabulary(knowledge_scope))
    ):
        return rank_issue

    if result.status != PlannerStatus.READY:
        explicit_gap = _explicit_roas_gap(ticket)
        if explicit_gap is not None:
            result = explicit_gap

    if result.status != PlannerStatus.UNSUPPORTED and _AMBIGUOUS_TT.search(ticket.question):
        others = result.suggestions if result.status == PlannerStatus.NEEDS_CLARIFICATION else []
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_AMBIGUOUS_TT_SUGGESTION, *others],
        )

    if (
        result.status == PlannerStatus.READY
        and result.intent in {PlannerIntent.COMPARE_PERIOD, PlannerIntent.TREND_ANALYSIS}
        and len(result.metrics) == 1
        and asks_cumulative_range(ticket)
    ):
        # "Gộp tháng 8 và tháng 9… tổng" / "Q3… tổng cộng": một giá trị cộng dồn trên cả khoảng.
        # LLM hay chọn compare_period (chỉ lấy tháng sau) hoặc trend → ra số sai; kỳ do code đọc lại ở dưới.
        logger.info("planner_cumulative_range intent=%s->query_metric", result.intent.value)
        previous = result.filters or AnalysisFilters()
        result = result.model_copy(update={
            "intent": PlannerIntent.QUERY_METRIC,
            "filters": previous.model_copy(update={"compare_start": None, "compare_end": None}),
            "trend_periods": None,
        })
    elif (
        result.status == PlannerStatus.READY
        and result.intent in {PlannerIntent.COMPARE_PERIOD, PlannerIntent.TREND_ANALYSIS}
        and _cumulative_wording(ticket.question)
        and _non_contiguous_periods(ticket)
    ):
        # "tổng tháng 8 và tháng 10 cộng lại": muốn tổng nhưng tháng rời. Không cộng lén tháng 9,
        # cũng không trả bảng so sánh T10 vs T8 thay cho tổng → hỏi lại.
        logger.info("planner_cumulative_non_contiguous intent=%s", result.intent.value)
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_NON_CONTIGUOUS_SUM_SUGGESTION],
        )
    elif (
        result.status == PlannerStatus.READY
        and result.intent == PlannerIntent.ROAS_GAP
        and not _has_roas_gap_evidence(ticket.question)
        and len(named := _named_roas_metrics(ticket.question)) == 1
    ):
        # K16 / J32 (kể cả sau chip 1): câu nêu đúng MỘT nhãn ROAS mà LLM vẫn chọn UC03 → hỏi đúng một ROAS.
        # Giữ kỳ / kênh LLM đã điền (thường đúng), bỏ phần riêng của UC03; các guard dưới kiểm lại như ready thường.
        metric = named[0]
        logger.info("planner_roas_gap_to_query_metric metric=%s", metric)
        previous = result.filters or AnalysisFilters()
        result = result.model_copy(update={
            "intent": PlannerIntent.QUERY_METRIC,
            "metrics": [metric],
            "domains": sorted(METRIC_REGISTRY[metric].domains),
            "filters": previous.model_copy(update={"compare_start": None, "compare_end": None, "low_ratio": None}),
        })

    filters = result.filters or AnalysisFilters()
    folded_question = ticket.question.casefold()
    # Câu đã qua normalize_question ("kênh gg" → "kênh Google") mà LLM vẫn chép alias "gg": alias không còn
    # trong câu → đổi về tên catalog để khớp câu. Alias còn nguyên văn trong câu (PLANNER_NORMALIZE=0) giữ như cũ.
    channels = normalize_channels([
        channel if re.search(rf"(?<!\w){re.escape(channel.strip().casefold())}(?!\w)", folded_question)
        else catalog_channel(channel)
        for channel in filters.channels or []
    ])
    # "tru gg": LLM chép "gg" từ câu → đổi về tên catalog ngay, vì exclude_channels chỉ nhận mã kênh catalog.
    excluded = normalize_channels([catalog_channel(channel) for channel in filters.exclude_channels or []])
    if channels is None and excluded is None:
        # The LLM may drop an explicit channel clause ("không tính TikTok"); recover it
        # only when the question states it unambiguously, otherwise the scope check asks.
        if scope := read_channel_scope(ticket.question):
            channels = normalize_channels(sorted(scope[0]))
            excluded = normalize_channels(sorted(scope[1]))
    # Manager đã bấm chip kênh (#127), kể cả ở lượt làm rõ trước: chip mới nhất là phạm vi đã chốt → thay cách hiểu
    # của LLM, bỏ qua guard kênh
    # (kể cả "tru gg ra" / "không chỉ…" trong câu gốc, vốn làm guard luôn hỏi lại).
    chip_scope = _read_channel_chip(ticket.question)
    if chip_scope is not None:
        logger.info(
            "channel_scope_chip include=%s exclude=%s", ",".join(sorted(chip_scope[0])), ",".join(sorted(chip_scope[1]))
        )
        channels = normalize_channels(sorted(chip_scope[0]))
        excluded = normalize_channels(sorted(chip_scope[1]))
    # Kênh loại đã đổi về tên catalog ở trên → nhận cả khi câu chỉ nhắc alias ("tru gg" → "google").
    mentioned = _mentioned_channels(ticket.question)
    for channel in [*(channels or []), *(excluded or [])]:
        if re.search(rf"(?<!\w){re.escape(channel.casefold())}(?!\w)", ticket.question.casefold()):
            continue
        if channel not in (excluded or []) or canonical_channel(channel) not in mentioned:
            raise ValueError("unmentioned_channel")
    channel_issue = channel_filter_issue(channels, excluded)
    if channel_issue:
        return channel_issue
    capability = CAPABILITY_REGISTRY.get(result.intent)
    if filters.low_ratio is not None and (capability is None or not capability.allows_low_ratio):
        raise ValueError("low_ratio_requires_uc03")
    comparing = capability is not None and capability.periods == 2
    if not comparing and (filters.compare_start is not None or filters.compare_end is not None):
        raise ValueError("comparison_dates_require_compare_period")

    recover_period = (
        result.status == PlannerStatus.NEEDS_CLARIFICATION
        and result.intent == PlannerIntent.ROAS_GAP
        and set(result.metrics) == ROAS_METRICS
        and all(
            _PERIOD_CLARIFICATION.search(suggestion) and not _OTHER_CLARIFICATION.search(suggestion)
            for suggestion in result.suggestions
            if suggestion.strip()
        )
    )
    if result.status != PlannerStatus.READY and not recover_period:
        if result.intent in {None, PlannerIntent.QUERY_METRIC}:
            question = _metric_text(ticket.question)
            if not _outside_single_metric(question):
                vocabulary = _metric_vocabulary(knowledge_scope)
                if terms := _unqualified_metric_terms(question, vocabulary):
                    return _metric_clarification(terms, vocabulary, PlannerIntent.QUERY_METRIC)
                if result.status == PlannerStatus.NEEDS_CLARIFICATION and (
                    slot := _missing_slot_clarification(result, ticket, question, vocabulary, knowledge_scope)
                ):
                    return slot
        return result
    if not trust_channel_scope and chip_scope is None:
        if not _validate_channel_scope(ticket.question, channels, excluded):
            if sales_issue := sales_channel_filter_issue(ticket.question, result.metrics, filtered=True):
                return sales_issue
            return PlannerAnalysis(
                status=PlannerStatus.NEEDS_CLARIFICATION,
                suggestions=_channel_scope_chips(ticket.question, channels, excluded),
            ).with_proposal(_channel_scope_candidate(llm_result, ticket, knowledge_scope))
    # Giống exclude_channels: "chỉ lấy gg" phải lọc "google" (tên catalog), không lọc chuỗi "gg".
    # Đổi sau các check trên vì chúng đối chiếu tên kênh với câu hỏi gốc.
    channels = normalize_channels([catalog_channel(channel) for channel in channels or []])
    if channel_issue := channel_filter_issue(channels, excluded):
        return channel_issue
    if result.intent is None or not result.metrics:
        raise ValueError("ready_requires_intent_and_metrics")

    if capability is None or not capability.accepts_metrics(result.metrics):
        raise ValueError(f"{result.intent}_invalid_metrics")
    if result.intent == PlannerIntent.ROAS_GAP and not _has_roas_gap_evidence(ticket.question):
        # "ROAS" trơn (không nhãn báo cáo / đối soát) mà LLM chọn UC03: không đoán là ROAS nào → hỏi lại.
        # Câu nêu đúng một nhãn ROAS đã được chuyển sang query_metric ở trên.
        logger.info("planner_roas_gap_without_evidence")
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=list(_ROAS_GAP_CHOICES))
    scope = None
    ranking = threshold = None
    series = None
    if capability.metric_scopes:
        if issue := _query_metric_issue(ticket, result, _metric_vocabulary(knowledge_scope)):
            return issue
        scope = "campaign" if _CAMPAIGN_SCOPE.search(ticket.question.casefold()) else "total"
    elif result.metric_scope is not None:
        raise ValueError("metric_scope_requires_query_metric")

    grain = ticket.grain or filters.grain or "month"
    suggestions = []
    # Chip "Lọc ROAS đối soát < X" đã chốt chỉ số: câu gốc nhắc cả 2 ROAS nhưng không hỏi lại "ROAS nào".
    roas_filter_chip = (
        result.intent == PlannerIntent.FILTER_METRIC and result.metrics == ["reconciled_roas"]
        and roas_filter_chip_threshold(ticket.question, "reconciled_roas") is not None
    )
    if result.intent in {PlannerIntent.RANK_METRIC, PlannerIntent.FILTER_METRIC, PlannerIntent.TREND_ANALYSIS} and not roas_filter_chip:
        if issue := _query_metric_issue(ticket, result, _metric_vocabulary(knowledge_scope), single_value=False):
            return issue
    if result.intent == PlannerIntent.RANK_METRIC:
        ranking = extract_ranking(ticket.question)
        if ranking is None or (result.ranking is not None and result.ranking != ranking):
            suggestions.append("Ghi rõ số chiến dịch từ 1 đến 100 và xếp theo giá trị cao nhất hay thấp nhất.")
    if result.intent == PlannerIntent.FILTER_METRIC:
        threshold = extract_threshold(ticket.question, result.metrics[0])
        if roas_filter_chip:
            threshold = roas_filter_chip_threshold(ticket.question, "reconciled_roas")
        if threshold is None or (result.threshold is not None and result.threshold != threshold):
            suggestions.append("Ghi một toán tử, giá trị ngưỡng và đơn vị phù hợp với chỉ số.")
    low_ratio = None
    if capability.allows_low_ratio:
        try:
            low_ratio = explicit_low_ratio(ticket.question)
        except ValueError:
            suggestions.append("Xác nhận một ngưỡng ROAS lớn hơn 0 và không vượt quá 100%.")
    try:
        if capability.max_periods is not None:
            target, base = resolve_trend_range(ticket), None
        else:
            target, base = resolve_periods(ticket, comparing)
        if target is not None and capability.max_periods is not None:
            series = trend_windows(*target, grain, minimum=capability.periods, maximum=capability.max_periods)
            if not series or (result.trend_periods is not None and result.trend_periods != series):
                suggestions.append("Ghi rõ khoảng từ 3 đến 12 kỳ đầy đủ, liên tiếp theo grain đã chọn.")
    except (ValueError, OverflowError) as exc:
        target = base = None
        if str(exc) == "conflicting_period_hint":
            suggestions.append("Xác nhận kỳ cần dùng vì kỳ trong câu hỏi và kỳ gợi ý không khớp.")
        else:
            suggestions.append("Xác nhận lại các mốc thời gian và năm cần phân tích.")
    else:
        if target is None:
            suggestions.append("Cung cấp kỳ chính, kèm năm.")
        if comparing and base is None:
            suggestions.append("Cung cấp kỳ đối chiếu, kèm năm.")
    # Giới hạn #12: kỳ đã chốt mà có tháng ngoài dữ liệu seed → hỏi lại trước Gate 1, không dựng plan ra bảng rỗng.
    # Chạy cả trong _channel_scope_candidate → ứng viên ngoài coverage không READY → không có proposal.
    if coverage_issue := period_coverage_issue(result.domains, (target, base)):
        return coverage_issue
    # Trend đã tự kiểm kỳ trọn grain trong trend_windows; các intent khác: SQL bind đúng ngày nhưng báo cáo
    # gắn nhãn cả kỳ, nên khoảng ngày lẻ hoặc "nửa đầu tháng" (đã resolve thành cả tháng) phải hỏi lại.
    if capability.max_periods is None and _partial_grain_period(ticket, grain, target, base):
        unit = "tuần" if grain == "week" else "tháng"
        suggestions.append(f"App đang tính theo {unit} — bạn muốn xem cả {unit} chứa khoảng ngày này không?")

    if suggestions and (
        sales_issue := sales_channel_filter_issue(ticket.question, result.metrics, filtered=bool(channels or excluded))
    ):
        return sales_issue
    period_start, period_end = target or (None, None)
    compare_start, compare_end = base or (None, None)
    resolved_filters = AnalysisFilters(
        grain=grain,
        period_start=period_start,
        period_end=period_end,
        compare_start=compare_start,
        compare_end=compare_end,
        channels=channels,
        exclude_channels=excluded,
        low_ratio=low_ratio,
    )
    return result.model_copy(
        update={
            "status": PlannerStatus.NEEDS_CLARIFICATION if suggestions else PlannerStatus.READY,
            "filters": resolved_filters,
            "suggestions": suggestions,
            "metric_scope": scope,
            "ranking": ranking,
            "threshold": threshold,
            "trend_periods": series or None,
        }
    )


_FILTER_FIELDS = ("channels", "exclude_channels")


def _fill_metric_domains(data: dict) -> None:
    """Append the registry domains of every known metric that ``domains`` omits.

    Existing entries keep their order (duplicates and unknown values are left for
    validation); missing domains are appended in ``Domain`` declaration order.
    """
    domains, metrics = data.get("domains"), data.get("metrics")
    if not isinstance(domains, list) or not isinstance(metrics, list):
        return
    required = {
        domain
        for name in metrics
        if isinstance(name, str) and name in METRIC_REGISTRY
        for domain in METRIC_REGISTRY[name].domains
    }
    domains.extend(domain.value for domain in Domain if domain in required and domain.value not in domains)


def _relocate_misplaced_fields(content: str) -> str:
    """Move fields the LLM put at the wrong level before strict schema parsing.

    The model often understands the request but places channel filters next to
    ``threshold`` instead of inside ``filters``, adds ``metric_scope`` to a
    non-query intent, or lists only part of a metric's domains (``["sales"]`` for
    ``reconciled_roas``). These are rejected by the strict schema / validation
    (``extra_forbidden`` / ``metric_scope_requires_query_metric`` /
    ``missing_metric_domains``) and surfaced as a 502. Output that is not a JSON
    object is returned unchanged so the normal validation error applies.

    Args:
        content: Raw JSON text returned by the LLM.

    Returns:
        JSON text with top-level ``channels`` / ``exclude_channels`` moved into
        ``filters`` (a non-null value already in ``filters`` wins),
        ``metric_scope`` dropped when ``intent`` is not ``query_metric``, and
        ``domains`` extended with each known metric's registry domains, e.g.
        ``["sales"]`` + ``reconciled_roas`` → ``["sales", "marketing"]``.
    """
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return content
    if not isinstance(data, dict):
        return content
    misplaced = {name: data.pop(name) for name in _FILTER_FIELDS if name in data}
    if misplaced:
        filters = data.get("filters")
        if filters is None:
            filters = data["filters"] = {}
        if isinstance(filters, dict):
            for name, value in misplaced.items():
                if filters.get(name) is None:
                    filters[name] = value
        else:
            data.update(misplaced)  # unexpected filters shape: keep the original error
    if "metric_scope" in data and data.get("intent") != PlannerIntent.QUERY_METRIC:
        del data["metric_scope"]
    _fill_metric_domains(data)
    return json.dumps(data, ensure_ascii=False)


class MetricVerification(BaseModel):
    """Verifier verdict on the Planner's chosen metric (prompts/metric_verifier.md).

    Tên class giữ nguyên: eval/planner_runtime.py nhận diện lượt verifier qua decoder này.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    verdict: Literal["match", "other_metric", "unclear"]
    metric: str | None
    quote: str | None  # chỉ để log; không còn bắt phải là chuỗi con liền của câu hỏi


def _confusable_metrics(metric: str, vocabulary: _MetricVocabulary, available: Iterable[str]) -> list[str]:
    """List metrics easily mistaken for ``metric``: its glossary families, else every other available metric.

    Example: "reconciled_revenue" → ["attributed_revenue"] (cùng họ "doanh thu");
    "ad_spend" không thuộc họ nào → mọi metric còn lại.
    """
    others = [name for name in available if name != metric]
    family = {name for names in vocabulary.ambiguous.values() if metric in names for name in names}
    return [name for name in others if name in family] or others


async def _verify_query_metric(
    ticket: PlannerTicket,
    analysis: PlannerAnalysis,
    llm: Runnable | None,
    scope: RetrievalScope | None,
) -> PlannerAnalysis:
    """Check that a ready query_metric asks for the metric the Planner chose.

    The verifier grades the Planner's answer instead of classifying the question again:
    it sees only the question, the chosen metric and the definitions of that metric and
    its confusable ones, with a short dedicated prompt.

    Args:
        ticket: Ticket as sent to the LLM (``_llm_question`` folds channel-chip lines into
            one line, #127); the question is sent unmasked, channels and periods are
            ignored by instruction (other guards check them).
        analysis: Ready query_metric analysis from the Planner.
        llm: Injected runnable, or None for the "classify" model (temperature 0).
        scope: Caller's Knowledge scope, which limits the definitions sent.

    Returns:
        ``analysis`` unchanged on a ``match`` verdict naming the same metric, otherwise
        ``needs_clarification`` (``other_metric``, ``unclear``, missing definitions, output
        that fails ``MetricVerification`` or a provider failure; the last two are logged
        apart as ``..._invalid_output`` / ``..._unavailable``). The verifier never makes a
        ticket ``unsupported``.

        Chips carry the metric to pick (#133): ``Dùng <Planner metric>.`` then
        ``Dùng <verifier metric>.`` when the verifier names another metric that has a
        definition (one chip when both are the same); ``unclear`` or a verifier failure gives
        the Planner metric then its confusable metrics. Missing knowledge or a Planner metric
        without definition keeps the generic prompt.
    """
    clarification = PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_METRIC_CLARIFICATION])
    vocabulary = _metric_vocabulary(scope)

    def ask(metrics: list[str]) -> PlannerAnalysis:
        chips = _metric_chips(metrics, vocabulary)
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips or [_METRIC_CLARIFICATION])

    try:
        knowledge = await asyncio.to_thread(load_knowledge_base)
        documents = knowledge.documents_for_indexing(
            role=scope.role if scope else "manager",
            allowed_domains=scope.domains if scope else DOMAIN_REGISTRY,
        )
        definitions = {
            document.related_metrics[0]: f"{document.title}: {document.content}"
            for document in documents
            if document.category == "metric" and len(document.related_metrics) == 1
        }
    except KnowledgeBaseError:
        logger.warning("planner_metric_verification_knowledge_unavailable")
        return clarification

    metric = analysis.metrics[0]
    if metric not in definitions:
        return clarification
    shown = [metric, *_confusable_metrics(metric, vocabulary, definitions)]
    payload = {
        "question": ticket.question.strip(),
        "planner_metric": metric,
        "definitions": {name: definitions[name] for name in shown},
    }
    messages = [
        SystemMessage(content=load_prompt("metric_verifier.md")),
        HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
    ]
    try:
        decision, _, _ = await run_classifier(messages, llm, MetricVerification.model_validate_json, max_attempts=1)
    except PlannerError as exc:
        # Pilot cần tách verifier trả rác (#108 output validation) khỏi lỗi provider / mạng.
        if str(exc) == "invalid_planner_output":
            logger.warning(
                "planner_metric_verification_invalid_output errors=%s", ",".join(exc.validation_errors),
            )
        else:
            logger.warning("planner_metric_verification_unavailable")
        return ask(shown)

    logger.info(
        "planner_metric_verification verdict=%s planner_metric=%s verifier_metric=%s",
        decision.verdict, metric, decision.metric,
    )
    if decision.verdict == "match" and decision.metric == metric:
        return analysis
    if decision.verdict != "unclear" and decision.metric in definitions:
        # "other_metric" (hoặc "match" lệch metric): Planner trước, metric verifier sau; trùng → 1 chip.
        return ask([metric, decision.metric])
    return ask(shown)


async def analyze_ticket(
    ticket: PlannerTicket,
    *,
    llm: Runnable | None = None,
    observe_response: Callable[[object, float], None] | None = None,
    knowledge_scope: RetrievalScope | None = None,
    knowledge_retriever: KnowledgeRetriever | None = None,
    observe_retrieval: Callable[[RetrievalTrace], None] | None = None,
    retriever: ExampleRetriever | None = None,
) -> PlannerRun:
    """Classify a ticket and independently confirm ready single-metric queries.

    The optional observer receives each raw response and provider duration in seconds.
    When ``PLANNER_RAG_EXAMPLES=1``, few-shot examples from ``retriever`` (or the shared
    default retriever) are appended to the system prompt; otherwise it is ignored.
    The question is rewritten once into a working copy: ``normalize_question`` first
    ("T9/26 ko tinh gg" → "tháng 9/2026 không tính Google"; on by default,
    ``PLANNER_NORMALIZE=0`` turns it off), then short years ("năm 26" → "năm 2026").
    That copy feeds every code guard; the caller's ``ticket`` is left untouched for display.
    The LLM calls (Planner and verifier) get the same copy, except that clarification lines
    holding a channel chip are first folded into one line by ``_llm_question`` (#127).
    """
    guardrails.log_injection_markers(ticket.question, source="planner")  # chỉ log, không chặn
    question = ticket.question
    if getenv("PLANNER_NORMALIZE", "1") != "0":
        question = normalize_question(question)
    # Nở năm ngắn sau normalize để "thang 11 nam 26" (không dấu) cũng thành "năm 2026".
    ticket = ticket.model_copy(update={"question": _expand_short_years(question)})
    # UC03 kèm ngưỡng ROAS tuyệt đối: hỏi lại bằng code, không tốn lượt LLM (AR12; trước đây LLM lờ điều kiện
    # hoặc trả output sai schema 3 lần → 502). Kênh chưa có dữ liệu vẫn được báo trước.
    if not unavailable_channels(ticket.question) and (issue := roas_gap_absolute_threshold_issue(ticket.question)):
        return PlannerRun(issue, 0, ())
    if issue := arithmetic_adjustment_issue(ticket.question) or forecast_issue(ticket.question):
        return PlannerRun(issue, 0, ())
    if not unavailable_channels(ticket.question) and (
        issue := vague_criterion_issue(ticket.question, knowledge_scope)
    ):
        return PlannerRun(issue, 0, ())
    # #127: câu có chip kênh → gửi LLM bản 1 dòng; check bằng code (decode / _validate_analysis) vẫn dùng `ticket`.
    llm_ticket = ticket.model_copy(update={"question": _llm_question(ticket.question)})
    context = None
    trace = RetrievalTrace("disabled")
    if getenv("PLANNER_RAG_ENABLED") == "1":
        context, trace = await retrieve_business_context(ticket.question, knowledge_scope, knowledge_retriever)
        log_retrieval(trace)
    if observe_retrieval is not None:
        observe_retrieval(trace)

    system_prompt = await _system_prompt(ticket.question, retriever)
    ticket_payload = llm_ticket.model_dump_json(exclude_none=True)
    if context is not None:
        system_prompt = f"{system_prompt}\n\n{CONTEXT_INSTRUCTIONS}"
        ticket_payload = json.dumps(
            {"ticket": json.loads(ticket_payload), **json.loads(context)}, ensure_ascii=False, separators=(",", ":"),
        )
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=ticket_payload)]

    def decode(content: str) -> PlannerAnalysis:
        return _validate_analysis(
            PlannerAnalysis.model_validate_json(_relocate_misplaced_fields(content)), ticket,
            knowledge_scope=knowledge_scope,
        )

    async def classify() -> PlannerRun:
        return await _classify_and_verify(list(messages), llm, decode, observe_response, llm_ticket, knowledge_scope)

    strong = getenv("PLANNER_CASCADE_MODEL", DEFAULT_CASCADE_MODEL).strip()
    if not strong or llm is not None:  # cascade chỉ áp cho provider thật; llm inject (test/eval echo) giữ nguyên
        return await classify()
    try:
        run = await classify()
    except PlannerError as exc:
        if not _cascade_error(str(exc)):
            raise
        logger.info("planner_cascade_escalate reason=%s model=%s", exc, strong)
        return await _escalate(classify, strong)
    if run.analysis.status != PlannerStatus.NEEDS_CLARIFICATION:
        return run
    logger.info("planner_cascade_escalate reason=needs_clarification model=%s", strong)
    try:
        return await _escalate(classify, strong)
    except (PlannerError, LLMBudgetExceededError) as exc:
        logger.warning("planner_cascade_failed reason=%s", type(exc).__name__)
        return run  # model mạnh lỗi → giữ câu hỏi lại của model rẻ


# Cascade (FrugalGPT): model rẻ trả lời trước; chỉ gọi PLANNER_CASCADE_MODEL khi nó hỏi lại hoặc lỗi output / 5xx.
# Mặc định bật (AR12 full 107 @585fefe: 97 → 104 PASS, 0 🟢 rớt, $0.0005 → $0.00079/câu-lượt). PLANNER_CASCADE_MODEL= (rỗng) để tắt.
DEFAULT_CASCADE_MODEL = "gpt-4.1-mini"
_classify_model: ContextVar[str | None] = ContextVar("planner_classify_model", default=None)


def _cascade_error(reason: str) -> bool:
    return reason == "invalid_planner_output" or reason.startswith("provider_http_5")


async def _escalate(classify: Callable[[], Awaitable[PlannerRun]], model: str) -> PlannerRun:
    token = _classify_model.set(model)
    try:
        return await classify()
    finally:
        _classify_model.reset(token)


async def _classify_and_verify(
    messages: list[SystemMessage | HumanMessage],
    llm: Runnable | None,
    decode: Callable[[str], PlannerAnalysis],
    observe_response: Callable[[object, float], None] | None,
    llm_ticket: PlannerTicket,
    knowledge_scope: RetrievalScope | None,
) -> PlannerRun:
    analysis, attempts, errors = await run_classifier(messages, llm, decode, observe_response=observe_response)
    if analysis.status == PlannerStatus.READY and analysis.intent == PlannerIntent.QUERY_METRIC:
        analysis = await _verify_query_metric(llm_ticket, analysis, llm, knowledge_scope)
    elif analysis.proposed is not None:
        # Ứng viên đề xuất qua cùng verifier như query_metric READY; verifier bác → bỏ, chỉ hỏi lại như cũ.
        try:
            verified = await _verify_query_metric(llm_ticket, analysis.proposed, llm, knowledge_scope)
        except LLMBudgetExceededError:
            # Hết trần LLM/ngày ở lượt verifier phụ: không biến câu hỏi lại đã có thành 429.
            logger.info("planner_proposal_dropped reason=llm_budget")
            return PlannerRun(analysis.with_proposal(None), attempts, errors)
        if verified.status == PlannerStatus.READY:
            logger.info("planner_proposal_created metric=%s", verified.metrics[0])
            analysis = analysis.with_proposal(verified)
        else:
            logger.info("planner_proposal_dropped reason=verifier")
            analysis = analysis.with_proposal(None)
    return PlannerRun(analysis, attempts, errors)


def metric_display_name(metric: str, scope: RetrievalScope | None = None) -> str:
    """Return the Vietnamese catalog name of a metric, e.g. "ROAS đối soát" for reconciled_roas.

    Args:
        metric: Metric key in ``METRIC_REGISTRY``.
        scope: Caller's Knowledge scope; None reads the manager view of every domain.

    Returns:
        The catalog display name, or ``metric`` itself when the catalog has none.
    """
    return _metric_vocabulary(scope).display_names.get(metric, metric)


_Classification = TypeVar("_Classification")


def _metric_field_retry_feedback(details: list[dict]) -> str:
    feedback = []
    for item in details:
        location = item["loc"]
        if location == ("filters", "grain"):
            field, allowed, misplaced = "filters.grain", '"week", "month" hoặc null', ("campaign", "total")
        elif location == ("metric_scope",):
            field, allowed, misplaced = "metric_scope", '"campaign", "total" hoặc null', ("week", "month")
        else:
            continue
        value = item.get("input")
        # Echo only known enum tokens. Arbitrary response text is untrusted.
        invalid = f"Giá trị {json.dumps(value)} không hợp lệ" if value in misplaced else "Giá trị không hợp lệ"
        feedback.append(f"{field}: {invalid}. Chỉ dùng {allowed}.")
    if feedback:
        feedback.append(
            "Sửa trường sai theo Ticket, dùng null nếu không rõ. "
            "Giữ intent, metric, kỳ và các trường khác nếu chúng đã đúng."
        )
    return " ".join(feedback)


# Tên field lấy từ `loc` có thể là key LLM tự bịa ("sql") → chỉ echo khi là identifier ngắn, an toàn.
_SAFE_FIELD_PART = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_UNSAFE_FIELD = "<field không hợp lệ>"


def _field_path(location: tuple) -> str | None:
    """Return the dotted field path of an error ``loc`` ("filters.grain"), or None for a model-level error."""
    parts = [str(part) for part in location if not isinstance(part, int)]
    if not parts:
        return None
    return ".".join(parts) if all(_SAFE_FIELD_PART.fullmatch(part) for part in parts) else _UNSAFE_FIELD


def _field_retry_feedback(details: list[dict]) -> tuple[str, list[str]]:
    """Build retry hints naming each invalid field from the ValidationError ``loc``.

    Args:
        details: ``ValidationError.errors()`` items.

    Returns:
        ``(feedback, fields)``: feedback such as "Field sai: bỏ field sql; thêm field status."
        (empty when no error points at a field) and the distinct field paths, for logging.
    """
    hints: list[str] = []
    fields: list[str] = []
    for item in details:
        field = _field_path(item["loc"])
        if field is None:
            continue
        if item["type"] == "extra_forbidden":
            hint = f"bỏ field {field}"
        elif item["type"] == "missing":
            hint = f"thêm field {field}"
        else:
            hint = f"sửa field {field}"
        if hint not in hints:
            hints.append(hint)
        if field not in fields:
            fields.append(field)
    return (f"Field sai: {'; '.join(hints)}." if hints else ""), fields


async def run_classifier(
    messages: list[SystemMessage | HumanMessage],
    llm: Runnable | None,
    decode: Callable[[str], _Classification],
    *,
    observe_response: Callable[[object, float], None] | None = None,
    max_attempts: int = 2,
) -> tuple[_Classification, int, tuple[str, ...]]:
    # Chỉ LLM thật (tự tạo qua get_llm) mới tốn quota; stub / llm inject không đếm.
    metered = llm is None
    try:
        if llm is None:
            model = _classify_model.get()
            classify_llm = get_llm("classify", max_retries=0, model=model) if model else get_llm("classify", max_retries=0)
            llm = classify_llm.bind(response_format={"type": "json_object"})
    except Exception:
        raise PlannerError("provider_configuration_failed", attempts=0) from None

    errors: list[str] = []
    for attempt in range(1, max_attempts + 1):
        if metered:
            llm_budget.consume()  # LLM10: hết lượt ngày → LLMBudgetExceededError (429), không gọi LLM
        started = perf_counter() if observe_response is not None else 0.0
        try:
            response = await llm.ainvoke(messages)  # Gửi message đến llm và đợi phản hồi
        except APIStatusError as exc:
            raise PlannerError(f"provider_http_{exc.status_code}", attempt, tuple(errors)) from None
        except APIConnectionError:
            raise PlannerError("provider_connection_failed", attempt, tuple(errors)) from None
        except Exception:
            raise PlannerError("provider_request_failed", attempt, tuple(errors)) from None
        feedback = ""
        try:
            content = response.content  # kết quả
            if observe_response is not None:
                observe_response(content, perf_counter() - started)
            if not isinstance(content, str):
                raise ValueError("expected_json_text")
            return decode(content), attempt, tuple(errors)
        except ValidationError as exc:
            details = exc.errors(include_url=False)
            error = ",".join(sorted({item["type"] for item in details}))
            feedback, fields = _field_retry_feedback(details)
            if exc.title == PlannerAnalysis.__name__:
                feedback = " ".join(part for part in (feedback, _metric_field_retry_feedback(details)) if part)
            logger.warning(
                "planner_invalid_output schema=%s attempt=%s errors=%s fields=%s",
                exc.title, attempt, error, ",".join(fields),
            )
        except ValueError as exc:
            error = str(exc)
        errors.append(error)
        retry = f"Phản hồi trước không hợp lệ ({error}). Trả lại JSON đúng schema."
        messages.append(SystemMessage(content=f"{retry} {feedback}" if feedback else retry))
    raise PlannerError("invalid_planner_output", attempts=max_attempts, validation_errors=tuple(errors))
