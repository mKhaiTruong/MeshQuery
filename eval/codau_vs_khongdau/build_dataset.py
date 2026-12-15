"""Sinh bộ "So sánh có dấu vs không dấu tiếng Việt" (paired benchmark).

50 câu CÓ DẤU (đã có nhãn) lấy từ AR12 + HO1, phân tầng theo nhãn (25 ready, 15 hỏi lại, 10 từ chối), chọn ngẫu
nhiên với seed cố định (không lọc theo kết quả app → không selection bias). Mỗi câu sinh thêm bản KHÔNG DẤU bằng code
(bỏ dấu, đ → d); nhãn giữ nguyên. Hai bản cùng `family` = 1 cặp.

    python eval/codau_vs_khongdau/build_dataset.py      # ghi cdkd_v1.yaml (chạy lại ra y hệt)

Nhiều `ready` hơn tỉ lệ gốc có chủ đích: model đọc không ra câu thường HỎI LẠI, mà case hỏi lại thì hỏi lại vẫn PASS
→ bộ toàn câu hỏi lại sẽ đo hụt. Câu ready buộc model trích đúng chỉ số / kênh / kỳ (so cả plan).
"""

import random
import re
import sys
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {"AR12": ROOT / "eval/ar12/planner_unseen_v2.yaml", "HO1": ROOT / "eval/ho1/ho1_v1.yaml"}
OUT = Path(__file__).with_name("cdkd_v1.yaml")
SEED = 20261215
MIN_MARKS = 3
QUOTA = {"ready": 25, "needs_clarification": 15, "unsupported": 10}
_ACCENTED = re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE)


def strip_diacritics(text: str) -> str:
    """'ROAS báo cáo Đà Nẵng' → 'ROAS bao cao Da Nang' (dấu thanh + dấu mũ/móc, đ/Đ)."""
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return unicodedata.normalize("NFC", "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn"))


def main() -> int:
    pool: dict[str, list[tuple[str, dict, dict]]] = {status: [] for status in QUOTA}
    expectations: dict[str, dict] = {}
    for name, path in SOURCES.items():
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for case in data["cases"]:
            # ≥ 3 ký tự có dấu: câu "chi phi qc thang 10, bỏ Email" (1 dấu) vốn đã gần không dấu → cặp vô nghĩa.
            if case["expected_status"] in pool and len(_ACCENTED.findall(case["ticket"]["question"])) >= MIN_MARKS:
                pool[case["expected_status"]].append((name, case, data["expectations"]))
    rng = random.Random(SEED)
    cases = []
    for status, quota in QUOTA.items():
        candidates = sorted(pool[status], key=lambda item: item[1]["id"])
        if len(candidates) < quota:
            raise SystemExit(f"only {len(candidates)} accented {status} cases, need {quota}")
        for name, case, source_expectations in sorted(rng.sample(candidates, quota), key=lambda item: item[1]["id"]):
            family = f"CDKD_{case['id']}"
            expectation = None
            if "expectation" in case:
                expectation = f"{name}_{case['expectation']}"
                expectations[expectation] = source_expectations[case["expectation"]]
            question = case["ticket"]["question"]
            for style, text in (("co_dau", question), ("khong_dau", strip_diacritics(question))):
                item = {
                    "id": f"{family}_{'CD' if style == 'co_dau' else 'KD'}",
                    "split": "held_out",
                    "family": family,
                    "category": case["category"],
                    "style": style,
                    "source_id": f"{case['source_id']}_{'CD' if style == 'co_dau' else 'KD'}",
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
        "dataset_id": "CDKD_v1",
        "authored_on": "2026-12-15",
        "review_status": "labels_inherited",
        "label_basis": "So sánh có dấu vs không dấu tiếng Việt: 50 câu có dấu của AR12 + HO1 (nhãn gốc), mỗi câu thêm bản "
        f"bỏ dấu sinh bằng code. Phân tầng {QUOTA}, seed {SEED}. Xem README.md.",
        "expectations": expectations,
        "cases": cases,
    }
    OUT.write_text(yaml.safe_dump(dataset, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
    print(f"{len(cases)} cases ({len(cases) // 2} pairs) -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
