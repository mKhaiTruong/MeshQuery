"""Bench biến thể tự động (metamorphic testing): mỗi câu AR12 + HO1 → các biến thể GIỮ NGHĨA sinh bằng code, $0.

Luật: biến thể giữ nghĩa → app phải trả CÙNG verdict với câu gốc. Đo = tỉ lệ bất biến theo từng phép
(`invariance.py`). Tổng quát hoá 2 bench viết tay CDKD (có dấu / không dấu) + VTDD (viết tắt / đầy đủ).

Mỗi câu gốc → family ``VAR_<bộ>_<id>``: bản gốc (style ``goc``) + mọi phép làm câu ĐỔI chữ (phép không đổi gì thì bỏ).
Nhãn kế thừa nguyên từ câu gốc. Chạy lại ra y hệt (không ngẫu nhiên).

Phép biến đổi (``TRANSFORMS``), ``strict`` = chắc chắn giữ nghĩa theo luật app; ``plausible`` = người đọc hiểu như
nhau nhưng app có thể chưa hỗ trợ (rớt = ứng viên 🟡, cần duyệt trước khi coi là bug):

- khongdau (strict)  bỏ dấu tiếng Việt                    "Doanh thu tháng 10" → "Doanh thu thang 10"
- viettat  (strict)  chữ tắt user thật đã gõ (bảng VTDD)  "doanh thu Facebook" → "dt fb"
- thuong   (strict)  chữ thường                            "ROAS" → "roas"
- hoa      (strict)  CHỮ HOA                               "tháng 10" → "THÁNG 10"
- tudem    (strict)  thêm từ đệm đầu / cuối câu            "… thấp?" → "Cho mình hỏi … thấp ạ?"
- daucau   (strict)  bỏ dấu câu cuối + khoảng trắng đôi    "a b c?" → "a  b  c"
- tien     (strict)  tiền kiểu nói: số + triệu → củ, số + nghìn / ngàn → k   "5 triệu" → "5 củ"
- ky       (plausible) kỳ viết số: "tháng 10/2026", "tháng 10 năm 2026" → "10/2026". Câu không còn chữ "tháng" nào thì app hỏi
                       tháng, tuần hay quý (Khuê 2026-12-25) → thêm dòng trả lời = nút Manager bấm ("Tháng 10/2026")

KHÔNG có (không chắc giữ nghĩa): "5m" (app cố ý hỏi lại: mét / phút / triệu?), typo (có thể đổi nghĩa thật),
đổi thứ tự cụm. Đó là stress test, không phải bất biến.

    python eval/variants/build_dataset.py      # ghi variants_v1.yaml
"""

import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from eval.viettat_vs_daydu.build_dataset import abbreviate  # noqa: E402  (1 bảng chữ tắt dùng chung với VTDD)

SOURCES = {"AR12": ROOT / "eval/ar12/planner_unseen_v2.yaml", "HO1": ROOT / "eval/ho1/ho1_v1.yaml"}
OUT = Path(__file__).with_name("variants_v1.yaml")


def khong_dau(text: str) -> str:
    stripped = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return unicodedata.normalize("NFC", stripped.replace("đ", "d").replace("Đ", "D"))


def _lower_first(text: str) -> str:
    """Hạ chữ đầu câu, trừ khi là chữ viết hoa cả cụm (ROAS, TikTok giữ nguyên)."""
    if len(text) >= 2 and text[0].isupper() and text[1].islower():
        return text[0].lower() + text[1:]
    return text


def tu_dem(text: str) -> str:
    core = text.rstrip().rstrip("?.!").rstrip()
    return f"Cho mình hỏi {_lower_first(core)} ạ?"


def dau_cau(text: str) -> str:
    return re.sub(r"\s+", "  ", text.strip().rstrip("?.!").rstrip())


_MONEY = re.compile(r"(?<=\d)\s*(triệu|nghìn|ngàn)(?!\w)", re.IGNORECASE)


def tien(text: str) -> str:
    return _MONEY.sub(lambda m: " củ" if m.group(1).lower() == "triệu" else "k", text)


_PERIOD = re.compile(r"(?<!\w)tháng\s+(\d{1,2})(?:\s*/\s*|\s+năm\s+)(\d{4})(?!\d)", re.IGNORECASE)


def ky(text: str) -> str:
    bare = _PERIOD.sub(lambda m: f"{m.group(1)}/{m.group(2)}", text)
    if bare == text or re.search(r"(?<!\w)tháng(?!\w)", bare, re.IGNORECASE):
        return bare
    chip = " và ".join(f"tháng {int(m.group(1))}/{m.group(2)}" for m in _PERIOD.finditer(text))
    return f"{bare}\n{chip[0].upper()}{chip[1:]}"


# style → (hàm, loại). Style không có "_" (id case = <family>_<style>).
TRANSFORMS: dict[str, tuple[Callable[[str], str], str]] = {
    "khongdau": (khong_dau, "strict"),
    "viettat": (lambda t: abbreviate(t)[0], "strict"),
    "thuong": (str.lower, "strict"),
    "hoa": (str.upper, "strict"),
    "tudem": (tu_dem, "strict"),
    "daucau": (dau_cau, "strict"),
    "tien": (tien, "strict"),
    "ky": (ky, "plausible"),
}


def variants(question: str) -> dict[str, str]:
    """``{style: câu}`` gồm ``goc`` + mọi phép làm câu đổi chữ."""
    out = {"goc": question}
    for style, (fn, _) in TRANSFORMS.items():
        changed = fn(question)
        if changed != question:
            out[style] = changed
    return out


def build() -> dict:
    expectations: dict[str, dict] = {}
    cases = []
    for name, path in SOURCES.items():
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for case in data["cases"]:
            family = f"VAR_{name}_{case['id']}"
            expectation = None
            if "expectation" in case:
                expectation = f"{name}_{case['expectation']}"
                expectations[expectation] = data["expectations"][case["expectation"]]
            for style, text in variants(case["ticket"]["question"]).items():
                item = {
                    "id": f"{family}_{style}",
                    "split": "held_out",
                    "family": family,
                    "category": case["category"],
                    "style": style,
                    "source_id": f"{case['source_id']}_{style}",
                    "origin": f"{name}:{case['id']}",
                    "ticket": {"question": text},
                    "expected_status": case["expected_status"],
                    "label_reason": case["label_reason"],
                }
                if expectation:
                    item["expectation"] = expectation
                cases.append(item)
    return {
        "version": 1,
        "dataset_id": "VARIANTS_v1",
        "authored_on": "2026-12-21",
        "review_status": "labels_inherited",
        "label_basis": "Bench biến thể tự động: mỗi câu AR12 + HO1 (nhãn gốc) + các biến thể giữ nghĩa sinh bằng code "
        f"({', '.join(f'{s} ({kind})' for s, (_, kind) in TRANSFORMS.items())}). Xem build_dataset.py + README.md.",
        "expectations": expectations,
        "cases": cases,
    }


def main() -> int:
    dataset = build()
    OUT.write_text(yaml.safe_dump(dataset, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
    per_style = Counter(c["style"] for c in dataset["cases"])
    print(f"{len(dataset['cases'])} cases, {per_style['goc']} families -> {OUT.relative_to(ROOT)}")
    print("  " + ", ".join(f"{s}={n}" for s, n in per_style.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
