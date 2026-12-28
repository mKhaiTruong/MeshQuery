"""Deal out what goes into each line of a batch, at the rates counted in the first two lines Khuê types per meaning (marks.py).

Dealt like cards, not rolled per line: a batch of 20 always gets 10 lines with English, never 5 or 15 by bad luck.
"""

import random

RATES = {"subject": 0.42, "english": 0.50, "slang": 0.23, "chatter": 0.21, "symbol": 0.08}
ENGLISH = ["need", "check", "compare", "last week / last month", "sum", "revenue", "so (= nên)", "but", "every", "send", "only", "find", "remove", "money", "total"]
SLANG = ["ngốn hoặc đốt (thay cho tốn, chi)", "củ (thay cho triệu)", "láo láo (thay cho đáng ngờ)", "nổ số (thay cho báo số cao hơn thật)", "nhiêu (thay cho bao nhiêu)"]
CHATTER = ["thêm vài chữ nghi ngờ", "thêm vài chữ than mệt", "thêm vài chữ giục", "thêm vài chữ nói cần để làm gì"]
OPENERS = ["tôi cần", "tôi muốn", "a cần", "a muốn biết", "t cần", "tôi cần check"]


def deal(count: int, rng: random.Random) -> list[list[str]]:
    hands = {}
    for name, rate in RATES.items():
        cards = [i < round(rate * count) for i in range(count)]
        rng.shuffle(cards)
        hands[name] = cards
    batch = []
    for i in range(count):
        parts = [f'mở đầu đúng bằng "{rng.choice(OPENERS)}"' if hands["subject"][i] else "bỏ chủ từ" + (", bỏ luôn động từ" if rng.random() < 0.5 else "")]
        if hands["english"][i]:
            parts.append("chen 1 hoặc 2 từ tiếng Anh thay cho từ tiếng Việt cùng nghĩa, chọn trong: " + ", ".join(rng.sample(ENGLISH, 5)))
        else:
            parts.append("không chen tiếng Anh")
        if hands["slang"][i]:
            parts.append("đổi 1 chữ có sẵn trong ý thành từ lóng, đừng thêm vế mới; chọn từ hợp nghĩa: " + "; ".join(SLANG))
        if hands["chatter"][i]:
            parts.append(rng.choice(CHATTER) + ", không nhắc chỉ số hay việc nào khác")
        if hands["symbol"][i]:
            parts.append("dùng ký hiệu = hoặc -> thay cho chữ")
        batch.append(parts)
    return batch
