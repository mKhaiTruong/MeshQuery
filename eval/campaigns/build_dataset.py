"""Build eval/campaigns/campaigns_v1.yaml (act_eval format): "which campaigns" must never be answered with one total. $0, no LLM.

  python eval/campaigns/build_dataset.py            # write campaigns_v1.yaml
  python eval/campaigns/build_dataset.py --check    # exit 1 if it is stale (tests run this)

A cases were asked before the fix, B cases were kept aside and only counted before it (2026-12-27,
poc/2026-12-27-one-pass-decisions). T cases name campaigns but do ask for one total: they stay one number.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval.channels.build_dataset import NOV, OCT, SEP, grouped, reading, run  # noqa: E402

ASK = "needs_clarification"


def under(metric, operator, value, period, unit="ratio"):
    return grouped("filter_metric", metric, *period, scope=None, threshold={"operator": operator, "value": value, "unit": unit})


def total(metric, period, channel=None):
    return reading(metric, *period, scope="total", channels=[channel] if channel else None)


CASES = [
    # (id, category, style, question, reading, or what the app must do instead, reason)
    ("A01", "clear", "spoken", "chiến dịch nào ROAS báo cáo đẹp hơn thực tế nhiều nhất tháng 10/2026", ASK, "hỏi độ chênh giữa 2 loại ROAS: không xếp theo 1 loại"),
    ("A02", "clear", "formal", "lọc chiến dịch có ROAS đối soát dưới 2 trong tháng 10/2026", under("reconciled_roas", "lt", "2", OCT), "lọc"),
    ("A03", "clear", "formal", "campaign nào có doanh thu đối soát trên 500 triệu tháng 9/2026", under("reconciled_revenue", "gt", "500000000", SEP, "VND"), "nào + ngưỡng"),
    ("A04", "clear", "spoken", "tháng 11/2026 những chiến dịch nào ROAS thực tế thấp hơn 1,5", under("reconciled_roas", "lt", "1.5", NOV), "nào + ngưỡng"),
    ("A05", "clear", "formal", "liệt kê các campaign ROAS báo cáo trên 4 tháng 10/2026", under("reported_roas", "gt", "4", OCT), "liệt kê + ngưỡng"),
    ("A08", "clear", "spoken", "cho xem mấy chiến dịch lỗ vốn tháng 10/2026, ROAS đối soát dưới 1", under("reconciled_roas", "lt", "1", OCT), "ngưỡng đứng sau"),
    ("B01", "clear", "abbreviated", "loc camp ROAS doi soat duoi 1.5 thang 9/2026", under("reconciled_roas", "lt", "1.5", SEP), "không dấu"),
    ("B02", "clear", "spoken", "chiến dịch nào kéo doanh thu đối soát về nhiều nhất tháng 11/2026",
     grouped("rank_metric", "reconciled_revenue", *NOV, scope=None, ranking={"limit": 1, "direction": "desc"}), "nhiều nhất"),
    ("B03", "clear", "formal", "tìm campaign có ROAS thực tế trên 3 tháng 10/2026", under("reconciled_roas", "gt", "3", OCT), "tìm + ngưỡng"),
    ("B05", "clear", "formal", "những chiến dịch có doanh thu quy gán dưới 100 triệu tháng 11/2026", under("attributed_revenue", "lt", "100000000", NOV, "VND"), "ngưỡng"),
    ("T09", "trap", "formal", "tổng chi phí quảng cáo của tất cả chiến dịch tháng 10/2026", total("ad_spend", OCT), "tất cả chiến dịch = 1 số"),
    ("T11", "trap", "formal", "ROAS đối soát của toàn bộ campaign Facebook tháng 10/2026 là bao nhiêu", total("reconciled_roas", OCT, "facebook"), "toàn bộ = 1 số"),
    ("T12", "trap", "spoken", "các chiến dịch TikTok tháng 11/2026 tiêu hết bao nhiêu tiền quảng cáo", total("ad_spend", NOV, "tiktok"), "bao nhiêu = 1 số"),
    ("T13", "trap", "formal", "doanh thu quy gán các chiến dịch chạy trên Email tháng 10/2026", total("attributed_revenue", OCT, "email"), "1 kênh = 1 số"),
    ("T20", "trap", "spoken", "tháng 9/2026 toàn bộ chiến dịch có ROAS đối soát bao nhiêu", total("reconciled_roas", SEP), "toàn bộ = 1 số"),
    ("T21", "trap", "spoken", "các campaign Facebook tháng 9/2026 chi bao nhiêu tiền quảng cáo", total("ad_spend", SEP, "facebook"), "bao nhiêu = 1 số"),
    ("T22", "trap", "formal", "doanh thu quy gán của mọi campaign tháng 11/2026", total("attributed_revenue", NOV), "mọi campaign = 1 số"),
    ("T23", "trap", "spoken", "chỉ lấy chiến dịch trên Email, chi phí quảng cáo tháng 10/2026", total("ad_spend", OCT, "email"), "lọc kênh, vẫn 1 số"),
    ("T24", "trap", "formal", "ROAS báo cáo gộp tất cả các chiến dịch tháng 10/2026", total("reported_roas", OCT), "gộp = 1 số"),
]
DATASETS = {"campaigns_v1": ("CP", CASES)}

if __name__ == "__main__":
    sys.exit(run(Path(__file__), DATASETS, "Which campaigns"))
