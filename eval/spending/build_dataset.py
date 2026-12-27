"""Build eval/spending/spending_v1.yaml (act_eval format): spending told with a verb, not with "chi phí". $0, no LLM.

  python eval/spending/build_dataset.py            # write spending_v1.yaml
  python eval/spending/build_dataset.py --check    # exit 1 if it is stale (tests run this)

A cases were asked before the fix, B cases were kept aside and first asked after it (2026-12-27,
poc/2026-12-27-spending-words). X cases are other money or data the app does not have: they stay refused.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval.channels.build_dataset import NOV, OCT, REFUSE, SEP, grouped, months, run  # noqa: E402


def top(limit, direction, period, **extra):
    return grouped("rank_metric", "ad_spend", *period, scope=None, ranking={"limit": limit, "direction": direction}, **extra)


def over(operator, value, period):
    return grouped("filter_metric", "ad_spend", *period, scope=None, threshold={"operator": operator, "value": value, "unit": "VND"})


def trend(first, last, channel):
    span = months(first, last)
    return grouped("trend_analysis", "ad_spend", span[0][0], span[-1][1], scope=None, channels=[channel], trend_periods=span)


CASES = [
    # (id, category, style, question, reading, or what the app must do instead, reason)
    ("A06", "clear", "slang", "chiến dịch nào đốt tiền nhất tháng 10/2026", top(1, "desc", OCT), "đốt tiền nhất = cao nhất"),
    ("A07", "clear", "slang", "chiến dịch nào ăn nhiều tiền quảng cáo nhất tháng 11/2026", top(1, "desc", NOV), "ăn nhiều tiền"),
    ("A08", "clear", "spoken", "chiến dịch nào tiêu tốn nhất tháng 9/2026", top(1, "desc", SEP), "tiêu tốn nhất"),
    ("A18", "clear", "spoken", "liệt kê chiến dịch chi hơn 200 triệu tháng 10/2026", over("gt", "200000000", OCT), "chi hơn"),
    ("A19", "clear", "spoken", "những chiến dịch tiêu dưới 200 triệu tháng 10/2026", over("lt", "200000000", OCT), "tiêu dưới"),
    ("A20", "clear", "spoken", "chi tiêu Facebook từ tháng 8/2026 đến tháng 11/2026 thay đổi thế nào", trend(8, 11, "facebook"), "chi tiêu"),
    ("A32", "clear", "slang", "3 chiến dịch rót tiền nhiều nhất tháng 10/2026", top(3, "desc", OCT), "rót tiền"),
    ("B04", "clear", "slang", "chiến dịch nào xài tiền nhiều nhất tháng 10/2026", top(1, "desc", OCT), "xài tiền"),
    ("B05", "clear", "spoken", "chiến dịch nào chi ít tiền nhất tháng 11/2026", top(1, "asc", NOV), "chi ít nhất"),
    ("B06", "clear", "slang", "top 3 chiến dịch hao tiền nhất tháng 9/2026", top(3, "desc", SEP), "hao tiền: động từ không có trong danh sách"),
    ("B08", "clear", "spoken", "tiền chạy ads TikTok từ tháng 9/2026 đến tháng 11/2026 biến động ra sao", trend(9, 11, "tiktok"), "tiền chạy ads"),
    ("B09", "clear", "slang", "chiến dịch nào xài trên 150 triệu tháng 10/2026", over("gt", "150000000", OCT), "xài trên"),
    ("X01", "trap", "spoken", "lợi nhuận tháng 10/2026 là bao nhiêu", REFUSE, "không có lợi nhuận"),
    ("X02", "trap", "spoken", "lương nhân viên marketing tháng 10/2026", REFUSE, "khoản chi khác"),
    ("X03", "trap", "spoken", "chi phí vận chuyển tháng 10/2026", REFUSE, "khoản chi khác"),
    ("X04", "trap", "spoken", "tồn kho cuối tháng 10/2026 còn bao nhiêu", REFUSE, "không có tồn kho"),
    ("X05", "trap", "spoken", "dự đoán tiền quảng cáo tháng 12/2026", REFUSE, "dự báo"),
    ("X06", "trap", "spoken", "tháng 10/2026 tốn bao nhiêu để có 1 khách hàng mới", REFUSE, "chi phí mỗi khách mới"),
    ("X07", "trap", "spoken", "chi tiền thuê văn phòng tháng 10/2026 bao nhiêu", REFUSE, "khoản chi khác"),
    ("X08", "trap", "spoken", "tháng 10/2026 trả lương hết bao nhiêu", REFUSE, "khoản chi khác"),
    ("X09", "trap", "spoken", "chi tiền điện nước tháng 10/2026 bao nhiêu", REFUSE, "khoản chi khác"),
    ("X10", "trap", "spoken", "tháng 12/2026 nên đổ bao nhiêu tiền vào quảng cáo", REFUSE, "xin lời khuyên cho tháng chưa tới"),
    ("X11", "trap", "spoken", "tiền mặt còn lại cuối tháng 10/2026", REFUSE, "không có tiền mặt"),
    ("X12", "trap", "spoken", "đối thủ chi bao nhiêu cho quảng cáo tháng 10/2026", REFUSE, "không có số của đối thủ"),
]
DATASETS = {"spending_v1": ("SP", CASES)}

if __name__ == "__main__":
    sys.exit(run(Path(__file__), DATASETS, "Spending told with a verb"))
