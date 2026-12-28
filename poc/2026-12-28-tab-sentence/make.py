"""Write joined.yaml (today: the edited sentence is an answer to the old question) and fresh.yaml (the edited sentence is a new question)."""
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
OCT, SEP, NOV, AUG = "2026-10-01", "2026-09-01", "2026-11-01", "2026-08-01"
# (câu gốc, câu sau khi Tab + sửa, kế hoạch đúng ý)
EDITS = [
    ("chi phí quảng cáo tháng 10", "chi phí quảng cáo tháng 10/2026, chỉ kênh TikTok", {"metric": "ad_spend", "start": OCT, "channels": ["tiktok"]}),
    ("cp qc t9", "chi phí quảng cáo tháng 9/2026, không tính Facebook", {"metric": "ad_spend", "start": SEP, "exclude": ["facebook"]}),
    ("chi phí quảng cáo facebook tháng 10", "chi phí quảng cáo tháng 10/2026, chỉ kênh TikTok", {"metric": "ad_spend", "start": OCT, "channels": ["tiktok"]}),
    ("chi phí quảng cáo google tháng 8", "chi phí quảng cáo tháng 8/2026", {"metric": "ad_spend", "start": AUG}),
    ("roas đối soát tháng 10", "ROAS đối soát tháng 9/2026", {"metric": "reconciled_roas", "start": SEP}),
    ("roas ds t11 trừ email", "ROAS đối soát tháng 11/2026", {"metric": "reconciled_roas", "start": NOV}),
    ("roas báo cáo tháng 9", "ROAS đối soát tháng 9/2026", {"metric": "reconciled_roas", "start": SEP}),
    ("doanh thu quy gán tháng 10", "chi phí quảng cáo tháng 10/2026", {"metric": "ad_spend", "start": OCT}),
    ("doanh thu đối soát t11", "doanh thu quy gán tháng 10/2026, chỉ kênh Google", {"metric": "attributed_revenue", "start": OCT, "channels": ["google"]}),
    ("campaign t10 cp cao", "top 5 chiến dịch có chi phí quảng cáo cao nhất tháng 10/2026", {"metric": "ad_spend", "start": OCT, "rank": [5, "desc"]}),
    ("top 5 chiến dịch có doanh thu đối soát cao nhất t11", "top 3 chiến dịch có doanh thu đối soát cao nhất tháng 11/2026", {"metric": "reconciled_revenue", "start": NOV, "rank": [3, "desc"]}),
    ("top 5 chiến dịch có doanh thu quy gán cao nhất t10", "top 5 chiến dịch có doanh thu quy gán thấp nhất tháng 10/2026", {"metric": "attributed_revenue", "start": OCT, "rank": [5, "asc"]}),
    ("các chiến dịch có roas đối soát dưới 1 trong t10", "các chiến dịch có ROAS đối soát dưới 2 tháng 10/2026", {"metric": "reconciled_roas", "start": OCT, "threshold": 2}),
    ("chi phí quảng cáo tháng 10", "chi phí quảng cáo tháng 10/2026 so với tháng 9/2026", {"metric": "ad_spend", "start": OCT, "base": SEP}),
]
# Câu đề xuất để nguyên: gửi như câu mới phải ra đúng kế hoạch của nút Yes. Lượt đo đầu app viết "top 5 chiến dịch …" và "chiến dịch có …".
SAME = [
    ("cp qc t9", "chi phí quảng cáo tháng 9/2026", {"metric": "ad_spend", "start": SEP}),
    ("ads thang 11, lay fb voi kenh kia", "chi phí quảng cáo tháng 11/2026, chỉ kênh Facebook", {"metric": "ad_spend", "start": NOV, "channels": ["facebook"]}),
    ("roas ds t11 trừ email", "ROAS đối soát tháng 11/2026, không tính Email", {"metric": "reconciled_roas", "start": NOV, "exclude": ["email"]}),
    ("doanh thu quy gán của fb và gg tháng 10", "doanh thu quy gán quảng cáo tháng 10/2026, chỉ kênh Facebook và Google", {"metric": "attributed_revenue", "start": OCT, "channels": ["facebook", "google"]}),
    ("top 5 chiến dịch có doanh thu đối soát cao nhất t11", "5 chiến dịch có doanh thu đối soát cao nhất tháng 11/2026", {"metric": "reconciled_revenue", "start": NOV, "rank": [5, "desc"]}),
    ("campaign nào tốn chi phí quảng cáo nhất t10", "chiến dịch nào có chi phí quảng cáo cao nhất tháng 10/2026", {"metric": "ad_spend", "start": OCT, "rank": [1, "desc"]}),
    ("các chiến dịch có roas đối soát dưới 1 trong t10", "các chiến dịch có ROAS đối soát dưới 1 tháng 10/2026", {"metric": "reconciled_roas", "start": OCT, "threshold": 1}),
    ("campaign nào chi trên 5 triệu tiền quảng cáo t9", "các chiến dịch có chi phí quảng cáo trên 5.000.000đ tháng 9/2026", {"metric": "ad_spend", "start": SEP, "threshold": 5000000}),
]

# Thêm SAU lượt đo đầu, không tính vào ngưỡng: sửa từ lời mới của app ("5 chiến dịch …" thay cho "top 5 …") + 2 kiểu câu còn thiếu.
LATER = [
    ("top 5 chiến dịch có doanh thu quy gán cao nhất t10", "5 chiến dịch có doanh thu quy gán quảng cáo thấp nhất tháng 10/2026", {"metric": "attributed_revenue", "start": OCT, "rank": [5, "asc"]}),
    ("top 5 chiến dịch có doanh thu đối soát cao nhất t11", "3 chiến dịch có doanh thu đối soát cao nhất tháng 11/2026", {"metric": "reconciled_revenue", "start": NOV, "rank": [3, "desc"]}),
    ("campaign nào chi trên 5 triệu tiền quảng cáo t9", "các chiến dịch có chi phí quảng cáo trên 10.000.000đ tháng 9/2026", {"metric": "ad_spend", "start": SEP, "threshold": 10000000}),
    ("chi phí quảng cáo từng chiến dịch t10", "chi phí quảng cáo từng chiến dịch tháng 10/2026, chỉ kênh Google", {"metric": "ad_spend", "start": OCT, "channels": ["google"]}),
    ("chi phí quảng cáo t10 trừ 20 triệu", "chi phí quảng cáo tháng 10/2026, trừ 30.000.000đ", {"metric": "ad_spend", "start": OCT}),
]


def write(name: str, joined: bool) -> None:
    data = {
        group: [{"q": q if joined else sentence, "a": [sentence] if joined else [], "want": "ready", "plan": plan} for q, sentence, plan in rows]
        for group, rows in (("edit", EDITS), ("same", SAME), ("later", LATER))
    }
    (HERE / name).write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=250), encoding="utf-8")


write("joined.yaml", True)
write("fresh.yaml", False)
