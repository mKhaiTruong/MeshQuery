"""POC: đọc câu đơn giản thành plan bằng code. Trả None = nhường LLM. Bỏ đi được, không được `src/` import."""

import re

from src.agents.planner_channels import _mentioned_channels, read_channel_scope
from src.agents.planner_metrics import _metric_label_matches, _metric_text, _metric_vocabulary
from src.agents.planner_models import PlannerTicket
from src.agents.planner_patterns import _CHANNEL_MENTION, _CHANNEL_SCOPE, PERIOD_TOKEN
from src.agents.planner_periods import ticket_periods
from src.agents.query_registry import METRIC_REGISTRY

# Từ đệm: danh sách ĐÓNG, chọn trên AR12 (dev). Cụm trước, từ sau. Cố ý không có: "so" / "với" / "toi" đứng riêng (so với, tới),
# "không", "theo", "từng", "từ", "đến", "các", "nào".
PHRASES = re.compile(
    r"(?<!\w)(?:cho (?:tôi|toi|mình|minh|em|anh|chị|chi|sếp|sep)(?: (?:xem|biết|biet|hỏi|hoi))?|vui lòng|vui long|bao nhiêu(?: tiền)?|bao nhieu(?: tien)?|"
    r"(?:của |cua )?(?:tất cả|tat ca|toàn bộ|toan bo)(?: các| cac)? (?:kênh|kenh|chiến dịch|chien dich|campaigns?)|vừa rồi|vua roi)(?!\w)"
)
WORDS = frozenset(
    "cho xem xin hỏi hoi biết biet giúp giup mình minh tôi tổng tong là la trong của cua vào vao kỳ nhé nhe nha ạ vậy vay tính "
    "the what is was total please show me for in of much how".split()
)
CHANNEL_WORDS = frozenset("ra kênh kenh và va".split())
BARE_WORDS = frozenset("kênh kenh".split())  # vòng 2: kênh đứng trần, không có "ra" / "và" thừa
BARE_JOIN = re.compile(r"\s*(?:,|&|(?<!\w)(?:và|va)(?!\w))\s*")


def _bare_channels(rest: str) -> tuple[set[str], str] | None:
    """Vòng 2: "doanh thu quy gán Facebook tháng 9" = chỉ Facebook, như nhãn AR12 N02 / N03.

    Chỉ nhận 1 kênh, hoặc 1 danh sách liền nhau nối bằng "và" / ",". Trong câu còn mệnh đề kênh nào khác → None.
    """
    hits = list(_CHANNEL_MENTION.finditer(rest))
    if any(_CHANNEL_MENTION.match(rest, m.end()) for m in _CHANNEL_SCOPE.finditer(rest)):
        return None
    if not all(BARE_JOIN.fullmatch(rest[a.end():b.start()]) for a, b in zip(hits, hits[1:], strict=False)):
        return None
    return _mentioned_channels(rest), rest[:hits[0].start()] + " " + rest[hits[-1].end():]


def code_plan(question: str, *, channels: bool) -> tuple[dict | None, str]:
    """Return (raw analysis, "ok") for a question whose every word is accounted for, else (None, why not)."""
    if "\n" in question:
        return None, "nhiều dòng"
    text = _metric_text(question)
    tokens = list(PERIOD_TOKEN.finditer(text))
    windows, partial, hint, roles = ticket_periods(PlannerTicket(question=text), False)
    if len(tokens) != 1 or len(windows) != 1 or partial or hint or roles:
        return None, "kỳ"
    start, end = windows[0]
    grain = "week" if (end - start).days == 7 else "month" if start.day == 1 and 28 <= (end - start).days <= 31 else None
    if grain is None:
        return None, "kỳ không phải tháng / tuần"
    metrics, spans = _metric_label_matches(text, _metric_vocabulary(None))
    if len(metrics) != 1:
        return None, "chỉ số"
    metric = metrics.pop()
    rest = list(text)
    for a, b in [*spans, tokens[0].span()]:
        rest[a:b] = " " * (b - a)
    rest = "".join(rest)
    include, exclude = set(), set()
    words = WORDS
    if _CHANNEL_MENTION.search(rest):
        scope = read_channel_scope(text) if channels else None
        if channels and not (scope and any(scope)) and (bare := _bare_channels(rest)):
            scope, words = (bare[0], set()), WORDS | BARE_WORDS
            rest = bare[1]
        elif scope is None or bool(scope[0]) == bool(scope[1]):
            return None, "kênh"
        else:
            words = WORDS | CHANNEL_WORDS
        include, exclude = scope
        # Chỉ xoá "không tính / chỉ / bên" khi ngay sau nó là tên kênh; "trừ đơn hoàn" phải còn lại để bị coi là từ lạ.
        rest = _CHANNEL_SCOPE.sub(lambda m: " " if _CHANNEL_MENTION.match(rest, m.end()) else m[0], rest)
        rest = _CHANNEL_MENTION.sub(" ", rest)
    rest = " ".join(PHRASES.sub(" ", re.sub(r"[\s,.?!:]+", " ", rest)).split())
    if left := [w for w in rest.split() if w not in words]:
        return None, "còn từ: " + " ".join(left)
    return {
        "status": "ready", "intent": "query_metric", "domains": sorted(METRIC_REGISTRY[metric].domains),
        "metrics": [metric], "metric_scope": "total", "suggestions": [],
        "filters": {"grain": grain, "period_start": str(start), "period_end": str(end), "compare_start": None, "compare_end": None,
                    "channels": sorted(include) or None, "exclude_channels": sorted(exclude) or None, "low_ratio": None},
    }, "ok"
