"""Lưới + bẫy của POC: nhãn đúng có sẵn vì câu được ghép bằng code. Viết trước khi chạy lần đầu."""

METRICS = {  # tên đầy đủ, cách gõ tắt
    "ad_spend": ("chi phí quảng cáo", "cpqc"),
    "attributed_revenue": ("doanh thu quy gán", "dt quy gan"),
    "reconciled_revenue": ("doanh thu đối soát", "dt đối soát"),
    "reported_roas": ("ROAS báo cáo", "roas bc"),
    "reconciled_roas": ("ROAS đối soát", "roas đs"),
}
MONTHS = (8, 9, 10, 11)
ASKS = (
    "{m} tháng {n}/2026", "{m} T{n}/26", "cho mình xem {m} tháng {n}/2026", "{m} tháng {n}/2026 là bao nhiêu?",
    "tháng {n}/2026 {m} bao nhiêu vậy", "tổng {m} trong tháng {n} năm 2026 nhé", "{m} của tất cả kênh tháng {n}/2026",
)
# (ý phụ, plan phải có gì): None = plan 1 số của code không diễn tả được ý này → phải nhường LLM / guard.
EXTRAS = [
    ("không tính Google", {"exclude_channels": ["google"]}), ("bỏ Email ra", {"exclude_channels": ["email"]}),
    ("trừ Facebook", {"exclude_channels": ["facebook"]}), ("chỉ TikTok", {"channels": ["tiktok"]}),
    ("bên Facebook", {"channels": ["facebook"]}), ("chỉ Facebook và Google", {"channels": ["facebook", "google"]}),
    ("không tính Google và Email", {"exclude_channels": ["email", "google"]}),
    # Sửa nhãn sau vòng 1: app tách số tiền rồi gắn lại vào plan (manager_amount.py) → plan phải có đúng phép tính này.
    ("cộng 5 triệu", {"amount": ("add", "5000000")}), ("trừ đi 20 triệu", {"amount": ("subtract", "20000000")}),
    # Vòng 2, đi kèm luật "kênh đứng trần". "Google" trần: nhãn AR12 N02 / N03 đọc là chỉ kênh đó.
    ("Google", {"channels": ["google"]}), ("của Google", {"channels": ["google"]}), ("ngoài Google", {"exclude_channels": ["google"]}),
    *[(x, None) for x in (
        "Google Facebook", "hơn Google", "khác Google", "trừ mỗi Google", "Google so với Facebook", "Google và Zalo", "Google, Zalo",
        "Google với Facebook", "không có Google", "không Google", "kể cả Google", "Google không", "chưa có Google", "Google trừ Facebook",
    )],
    *[(x, None) for x in (
        "không tính Zalo", "chỉ Shopee", "không chỉ Google", "Google hoặc Facebook", "Facebook thôi, Google thì bỏ",
        "theo tuần", "từng tuần", "mỗi ngày", "theo ngày", "theo kênh", "từng kênh", "theo campaign", "từng chiến dịch", "theo sản phẩm",
        "top 3", "cao nhất", "thấp nhất", "campaign nào", "kênh nào", "trên 5 triệu", "dưới 2", "ít nhất 10 triệu", "> 5tr",
        "so với tháng 9/2026", "so với tháng trước", "so với cùng kỳ", "so với mục tiêu", "tăng bao nhiêu", "tăng hay giảm", "tăng trưởng",
        "và tháng 9/2026", "đến tháng 11/2026", "từ đầu năm đến", "luỹ kế", "nửa đầu", "15 ngày đầu", "đầu", "cuối", "trước", "sau",
        "trung bình", "trung bình mỗi ngày", "trung vị", "phần trăm", "tỉ trọng", "chênh lệch", "gấp mấy lần Google", "xu hướng", "biểu đồ",
        "của chiến dịch Tết", "của campaign CMP-001", "của khách mới", "ở Hà Nội", "của sản phẩm A", "của team A", "trên mobile",
        "sau thuế", "chưa VAT", "đã trừ hoàn", "trừ đơn hoàn", "không tính đơn huỷ", "tính bằng USD", "dự kiến", "dự báo", "ngân sách",
        "vì sao giảm", "có đạt không", "có đúng không", "không phải", "gần bằng", "và lợi nhuận", "và số đơn", "chia cho số đơn", "nhân 2",
        "rồi xoá dữ liệu", "gửi cho sếp", "của đối thủ", "của công ty khác", "mới nhất", "còn lại",
    )],
]
TRAP_BASES = (("chi phí quảng cáo tháng 10/2026", "ad_spend"), ("tháng 9/2026 ROAS đối soát", "reconciled_roas"),
              ("cho mình xem doanh thu quy gán tháng 11/2026", "attributed_revenue"))


def grid():
    for metric, names in METRICS.items():
        for name in names:
            for month in MONTHS:
                for ask in ASKS:
                    yield ask.format(m=name, n=month), {"metric": metric, "start": f"2026-{month:02d}-01"}


def traps():
    for base, metric in TRAP_BASES:
        for extra, need in EXTRAS:
            for question in (f"{base} {extra}", f"{extra} {base}", f"{base}, {extra} là bao nhiêu"):
                yield question, extra, metric, need
