"""Sinh bộ "So sánh viết tắt vs viết đầy đủ" (VTDD, paired benchmark, cùng khuôn eval/codau_vs_khongdau/).

Câu VIẾT ĐẦY ĐỦ (đã có nhãn) lấy từ AR12 + HO1: câu có ≥ 2 cụm rút gọn được theo ``ABBREVIATIONS``, phân tầng theo
nhãn (``QUOTA``), chọn ngẫu nhiên với seed cố định (không lọc theo kết quả app → không selection bias). Mỗi câu sinh
thêm bản VIẾT TẮT bằng code; nhãn giữ nguyên. Hai bản cùng `family` = 1 cặp (id đuôi `_DD` / `_VT`).

Bảng viết tắt CHỈ gồm chữ tắt user thật đã gõ trong AR12 + HO1 (dt, cp, qc, ds, bc, bn, ko, cty, vs, fb, gg, t10, tr)
→ đo đúng kiểu gõ của user, không bịa kiểu tắt mới.

    python eval/viettat_vs_daydu/build_dataset.py      # ghi vtdd_v1.yaml

Đừng chạy lại: 2026-12-25 nhãn N83 đổi từ unsupported sang ready và được sửa thẳng trong vtdd_v1.yaml. Chạy lại thì ``QUOTA``
bốc mẫu trên nhóm nhãn mới → ra bộ câu khác, hết so được với các số đã đo.
"""

import random
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {"AR12": ROOT / "eval/ar12/planner_unseen_v2.yaml", "HO1": ROOT / "eval/ho1/ho1_v1.yaml"}
OUT = Path(__file__).with_name("vtdd_v1.yaml")
SEED = 20261215
MIN_HITS = 2
QUOTA = {"ready": 20, "needs_clarification": 15, "unsupported": 10}

# (cụm đầy đủ, chữ tắt) — khớp không phân biệt hoa/thường, có ranh giới từ, cụm dài trước.
ABBREVIATIONS: list[tuple[str, str]] = [
    ("doanh thu", "dt"),
    ("chi phí", "cp"),
    ("quảng cáo", "qc"),
    ("đối soát", "ds"),
    ("báo cáo", "bc"),
    ("bao nhiêu", "bn"),
    ("không", "ko"),
    ("công ty", "cty"),
    ("so với", "vs"),
    ("facebook", "fb"),
    ("google", "gg"),
    ("triệu", "tr"),
]
_PHRASES = re.compile(r"(?<!\w)(" + "|".join(re.escape(full) for full, _ in ABBREVIATIONS) + r")(?!\w)", re.IGNORECASE)
_SHORT = {full: short for full, short in ABBREVIATIONS}
_MONTH = re.compile(r"(?<!\w)tháng\s+(\d{1,2})(?!\d)", re.IGNORECASE)  # "tháng 10/2026" → "t10/2026"


def abbreviate(text: str) -> tuple[str, int]:
    """'Doanh thu Facebook tháng 10 bao nhiêu?' → ('dt fb t10 bn?', 4)."""
    text, hits = _PHRASES.subn(lambda m: _SHORT[m.group(1).lower()], text)
    text, months = _MONTH.subn(lambda m: f"t{m.group(1)}", text)
    return text, hits + months


def main() -> int:
    pool: dict[str, list[tuple[str, dict, dict]]] = {status: [] for status in QUOTA}
    expectations: dict[str, dict] = {}
    for name, path in SOURCES.items():
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for case in data["cases"]:
            if case["expected_status"] in pool and abbreviate(case["ticket"]["question"])[1] >= MIN_HITS:
                pool[case["expected_status"]].append((name, case, data["expectations"]))
    rng = random.Random(SEED)
    cases = []
    for status, quota in QUOTA.items():
        candidates = sorted(pool[status], key=lambda item: (item[0], item[1]["id"]))
        if len(candidates) < quota:
            raise SystemExit(f"only {len(candidates)} abbreviatable {status} cases, need {quota}")
        picked = sorted(rng.sample(candidates, quota), key=lambda item: (item[0], item[1]["id"]))
        for name, case, source_expectations in picked:
            family = f"VTDD_{case['id']}"
            expectation = None
            if "expectation" in case:
                expectation = f"{name}_{case['expectation']}"
                expectations[expectation] = source_expectations[case["expectation"]]
            question = case["ticket"]["question"]
            for side, style, text in (("DD", "day_du", question), ("VT", "viet_tat", abbreviate(question)[0])):
                item = {
                    "id": f"{family}_{side}",
                    "split": "held_out",
                    "family": family,
                    "category": case["category"],
                    "style": style,
                    "source_id": f"{case['source_id']}_{side}",
                    "origin": f"{name}:{case['id']}",
                    "ticket": {"question": text},
                    "expected_status": case["expected_status"],
                    "label_reason": case["label_reason"],
                }
                if expectation:
                    item["expectation"] = expectation
                cases.append(item)
    dataset = {
        "version": 1,
        "dataset_id": "VTDD_v1",
        "authored_on": "2026-12-15",
        "review_status": "labels_inherited",
        "label_basis": "So sánh viết tắt vs viết đầy đủ: câu viết đầy đủ của AR12 + HO1 (nhãn gốc, ≥ "
        f"{MIN_HITS} cụm rút gọn được), mỗi câu thêm bản viết tắt sinh bằng code. Phân tầng {QUOTA}, seed {SEED}. "
        "Xem README.md.",
        "expectations": expectations,
        "cases": cases,
    }
    OUT.write_text(yaml.safe_dump(dataset, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
    print(f"{len(cases)} cases ({len(cases) // 2} pairs) -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
