"""Planner: planner metrics (split from planner.py, which re-exports it)."""

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from unicodedata import normalize

from src.agents.agentic_rag.knowledge_base import KnowledgeBaseError, shared_knowledge_base
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.capability_parameters import UNIT_WORDS
from src.agents.capability_registry import CAPABILITY_REGISTRY, ROAS_METRICS
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_patterns import (
    _CHANNEL_MENTION,
    _METRIC_CLARIFICATION,
    _METRIC_REQUEST_WORDS,
    _PUBLIC_AMBIGUOUS_METRIC_TERMS,
    _QUERY_METRIC_COMPATIBILITY_LABELS,
    PERIOD_TOKEN,
    _first,
    _strip_accents,
)
from src.agents.query_registry import (
    DOMAIN_REGISTRY,
    METRIC_REGISTRY,
    Domain,
    PlannerIntent,
)
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")
_PLANNED_METRIC_REQUEST = re.compile(r"\b(?:dự báo|dự kiến|forecast|projected|planned budget)\b")
_OUTSIDE_METRIC_SCOPE = re.compile(
    r"\b(?:toàn (?:doanh nghiệp|công ty)|tất cả (?:các )?đơn hàng|không phân bổ|enterprise[- ]wide|"
    r"top\s*\d+|xếp hạng|cao nhất|thấp nhất|xu hướng|tăng trưởng|so sánh|đối chiếu|lợi nhuận|đơn(?: hàng)?\s+từ|"
    r"từng (?:đơn(?: hàng)?|sản phẩm)|theo sản phẩm|"  # "từng kênh" → channel_split.py
    r"(?:của|cho|riêng) (?:chiến dịch|campaign)\s+\w|xóa|xoá|ghi dữ liệu)\b"
    r"|\b(?:từ|trên|dưới|vượt|tối thiểu|tối đa|lớn hơn|nhỏ hơn)\s+\d+(?:[.,]\d+)*\s*"
    rf"(?:(?:{UNIT_WORDS})\b|%)|[<>]=?\s*\d"
)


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
    documents = shared_knowledge_base().documents_for_indexing(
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


def named_metrics(question: str, vocabulary: _MetricVocabulary | None = None) -> set[str]:
    """Return the metrics a raw question names by a full label: the one metric-label reader for every guard.

    Folds the text itself (NFC + casefold + single spaces) and uses the approved KB vocabulary
    (manager scope) plus ``_QUERY_METRIC_COMPATIBILITY_LABELS``, e.g. "ROAS  Báo cáo" → ``{"reported_roas"}``.
    """
    return _metric_label_matches(_metric_text(question), vocabulary or _metric_vocabulary(None))[0]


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
    if clarified != {metric}:
        return False
    # Bấm đúng nút "Dùng <chỉ số>." = đã chọn, kể cả khi câu đầu lẫn 2 họ ("top55 roast doanh thu ds"): hỏi nữa là lặp (HO1 K32).
    pressed = _metric_text(f"Dùng {vocabulary.display_names.get(metric)}.")
    if any(_metric_text(line) == pressed for line in clarifications):
        return True
    return all(_metric_in_family(metric, term, vocabulary) for term in terms)


# Dấu vết định danh còn sót trong câu gõ sai / viết tắt (sau normalize_question), theo metric LLM chọn.
_METRIC_HINTS = {
    "reconciled_revenue": re.compile(r"(?<!\w)(?:đối\s*s\w*|doi\s*s\w*|\w*soát|\w*soat|ds|thực\s+tế|khớp|khop|reconciled|net|thuần|thuan)(?!\w)"),
    "reconciled_roas": re.compile(r"(?<!\w)(?:đối\s*s\w*|doi\s*s\w*|\w*soát|\w*soat|ds|thực\s+tế|khớp|khop|reconciled|net|thuần|thuan)(?!\w)"),
    "attributed_revenue": re.compile(r"(?<!\w)(?:quy\s*g\w*|qg|nền\s+tảng|ghi\s+nhận|attributed)(?!\w)"),
    "reported_roas": re.compile(r"(?<!\w)(?:báo\s*c\w*|bao\s*c\w*|bc|nền\s+tảng|reported)(?!\w)"),
}


# "chi phí" trơn = chi phí quảng cáo, vì app chỉ có loại chi phí này. Danh sách là những gì được đứng NGAY SAU nó (câu đã bỏ dấu, kỳ
# và tên kênh đã thành dấu phẩy); từ khác ("nhân sự", "vận hành", "trên mỗi đơn") = loại chi phí khác → vẫn từ chối. Bỏ dấu làm
# trùng chữ nên phải đọc cả cụm: "IT" / "ít", "tư vấn" / "từ", "cố định" / "có", "bao bì" / "bao nhiêu", "thang máy" / "tháng".
_TIME = r"(?:thang|tuan|quy|nam|ky)\s*(?:\d|,|$|nay|truoc|vua|nao|gan)"
_AFTER_PLAIN_SPEND = re.compile(
    r"\s*(?:(?:cua|tren|ben|cho|o|kenh)\s+)*(?:$|[,.?!;:<>=\d])"
    r"|\s+(?:(?:la|co|da|dang|rat|bi)\s+)?(?:"
    r"(?:cao|thap|lon|nho|nhieu|vuot|tang(?!\s+ca)|giam(?!\s+gia)|it\s+(?:nhat|hon)|thay\s+doi|bien\s+dong|bao\s+nhieu|toi\s+(?:thieu|da))(?!\w)"
    rf"|(?:(?:trong|tu|den|toi|hon|tren|duoi)\s*)?(?:{_TIME}|[\d,])|(?:tu|den|toi)\s+(?:dau|cuoi)\s+{_TIME}"
    r"|(?:theo|tung|hang|moi|theo\s+tung)\s+(?:thang|tuan|quy|nam|kenh|campaign|chien\s+dich)(?!\w))"
)
_CAMPAIGN_WORD = re.compile(r"(?<!\w)(?:campaigns?|camps?|chien\s+dich|kenh\s+(?:quang\s+cao\s+)?(?:nao|co|theo|chi|tieu|ton))(?!\w)")
# Hỏi ĐÚNG những chiến dịch nào, trên bản bỏ dấu: "chiến dịch nào", "lọc / liệt kê campaign", "campaign ROAS dưới 2", "chiến dịch tệ nhất".
# "các chiến dịch TikTok chi bao nhiêu", "tất cả chiến dịch", "chỉ tính các chiến dịch trên Google" vẫn là hỏi 1 số tổng.
_A_CAMPAIGN = r"(?:campaigns?|camps?|chien\s+dich)(?!\w)"
_PICKS_CAMPAIGNS = re.compile(
    rf"(?<!\w)(?:{_A_CAMPAIGN}(?:\s+quang\s+cao)?\s+nao(?!\w)|which\s+{_A_CAMPAIGN}"
    rf"|(?:loc|liet\s+ke|tim|chi\s+ra|list|top|bottom|xep\s+hang)(?!\w)(?:\s+(?!theo(?!\w))\w+){{0,4}}?\s+{_A_CAMPAIGN}"
    rf"|{_A_CAMPAIGN}[^.;?\n]{{0,60}}?(?<!\w)(?:nhat(?!\w)|(?:duoi|tren|hon|vuot|below|above|over|under)\s+\d[\d.,]*(?!\s*(?:kenh|channels?)(?!\w))))"
)


def picks_campaigns(question: str) -> bool:
    """Return whether the question asks for certain campaigns, so one total for all of them is not an answer."""
    line = question.split("\n", 1)[0]
    return bool(_PICKS_CAMPAIGNS.search(_strip_accents(PERIOD_TOKEN.sub(" , ", line)).casefold()))


def names_both_roas(question: str) -> bool:
    """Return whether the first line carries traces of the reported and of the reconciled ROAS ("ROAS báo cáo đẹp hơn thực tế")."""
    text = _metric_text(question.split("\n", 1)[0])
    return "roas" in text and all(_METRIC_HINTS[name].search(text) for name in ("reported_roas", "reconciled_roas"))


# Câu không nói "chi phí" mà kể chuyện tiêu tiền: "chi hơn 200 triệu", "rót tiền nhiều nhất", "tiêu tốn nhất" (2026-12-27: 6/32 cách nói
# bị từ chối dù LLM đọc đúng). Đọc trên câu CÒN dấu để "chỉ", "đợt", "tồn" không lẫn; "mục tiêu" / "chỉ tiêu" không phải tiêu tiền.
_SPENDING = re.compile(
    r"(?<!\w)(?:chi(?!\s+(?:phí|phi|tiết|tiet|nhánh|nhanh)(?!\w))|(?<!mục )(?<!muc )(?<!chỉ )(?<!chi )(?:tiêu|tieu)|tốn|ton|ngốn|đốt|dot|xài|xai"
    r"|đầu\s+tư|dau\s+tu|tiền|tien|spend|spent)(?!\w)"
)
# Sau động từ: vài chữ đệm (đọc hết, không lùi lại: "chi nhiều tiền lương" phải dừng ở "lương"), rồi như sau "chi phí" trơn, hoặc "nhất".
_AFTER_SPENDING = re.compile(
    r"(?:\s+(?:tieu|ton|ra|het|cho|vao|chay|tien|ngan\s+sach|quang\s+cao|ads|nhieu|it)(?!\w))*+"
    rf"(?:\s+nhat(?=\s*(?:$|[,.?!;:\d]|(?:trong|cua|o|tren|la|theo|kenh|tu)(?!\w)|{_TIME}))"
    rf"|\s+(?:khong\s+)?(?:qua|vuot\s+qua|duoi|hon)\s*[\d,]|{_AFTER_PLAIN_SPEND.pattern})"
)
_EARNING = re.compile(r"(?<!\w)(?:kiem|(?:mang|dem|thu|keo)\s+(?:ve|lai|duoc)|sinh\s+loi|loi\s+nhuan|ban\s+duoc)(?!\w)")


def _plain_ad_spend(question: str, intent: PlannerIntent | None) -> bool:
    """Whether every "chi phí" (or, without one, every spending verb) of the question stands alone, so it can only be the ad spend.

    "top 5 campaign chi phí cao nhất tháng 9/2026", "xu hướng chi phí Facebook" → True. "chi phí nhân sự", "chi phí trên mỗi đơn
    hàng", "phòng ban nào chi phí cao nhất" (a list of something the app does not have) → False. "chiến dịch chi hơn 200 triệu",
    "3 chiến dịch rót tiền nhiều nhất" → True; "tốn nhân sự nhất", "kiếm nhiều tiền nhất" → False.
    """
    typed = _CHANNEL_MENTION.sub(" , ", PERIOD_TOKEN.sub(" , ", question))
    text = _strip_accents(typed)
    if intent in {PlannerIntent.RANK_METRIC, PlannerIntent.FILTER_METRIC} and not _CAMPAIGN_WORD.search(text):
        return False
    spots = list(re.finditer(r"(?<!\w)chi\s+phi(?!\w)", text))
    if spots:
        return all(_AFTER_PLAIN_SPEND.match(text, spot.end()) for spot in spots)
    if len(text) != len(typed) or _EARNING.search(text):
        return False
    verbs = list(_SPENDING.finditer(typed))
    return bool(verbs) and all(_AFTER_SPENDING.match(text, verb.end()) for verb in verbs)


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
        # Từ họ chung chung ("doanh thu" / "ROAS" trơn) chỉ tin LLM khi câu còn dấu vết định danh khớp metric nó chọn
        # ("roas đối sát", "doanh thu dio691 soát"); không có → hỏi lại (HO1 K79 K82 K83: tự chọn quy gán / báo cáo).
        metric = result.metrics[0]
        hint = _METRIC_HINTS.get(metric)
        if hint is not None and not terms and not hint.search(question):
            # Chữ viết tắt lạ ("d.thu gg t9"): không từ họ nào khớp nên trước đây tin luôn loại LLM chọn → số có thể sai loại
            # (HO1 K80, 2026-12-27). Coi như câu nói họ của metric đó → hỏi loại nào.
            terms = {"roas" if metric in ROAS_METRICS else "doanh thu"}
        if PERIOD_TOKEN.sub(" ", question).strip(" ,.!?") and all(
            _metric_in_family(metric, term, vocabulary) for term in terms
        ) and (not terms or (hint is not None and hint.search(question))):
            return None
    if not single_value and not matches and not terms and result.metrics == ["ad_spend"] and _plain_ad_spend(question, result.intent):
        logger.info("planner_plain_ad_spend")  # hỏi 1 con số đã hiểu "chi phí" trơn / động từ tiêu tiền từ trước (nhánh single_value ở trên)
        return None
    if matches or terms or single_value:
        terms.update(term for term, family in vocabulary.ambiguous.items() if matches.intersection(family))
        return _metric_clarification(terms, vocabulary, result.intent, _first(result.metrics))
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)


def _sales_only(metrics: Iterable[str]) -> bool:
    metrics = list(metrics)
    return bool(metrics) and all(METRIC_REGISTRY[metric].domains == {"sales"} for metric in metrics)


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


def _confusable_metrics(metric: str, vocabulary: _MetricVocabulary, available: Iterable[str]) -> list[str]:
    """List metrics easily mistaken for ``metric``: its glossary families, else every other available metric.

    Example: "reconciled_revenue" → ["attributed_revenue"] (cùng họ "doanh thu");
    "ad_spend" không thuộc họ nào → mọi metric còn lại.
    """
    others = [name for name in available if name != metric]
    family = {name for names in vocabulary.ambiguous.values() if metric in names for name in names}
    return [name for name in others if name in family] or others


def metric_display_name(metric: str, scope: RetrievalScope | None = None) -> str:
    """Return the Vietnamese catalog name of a metric, e.g. "ROAS đối soát" for reconciled_roas.

    Args:
        metric: Metric key in ``METRIC_REGISTRY``.
        scope: Caller's Knowledge scope; None reads the manager view of every domain.

    Returns:
        The catalog display name, or ``metric`` itself when the catalog has none.
    """
    return _metric_vocabulary(scope).display_names.get(metric, metric)
