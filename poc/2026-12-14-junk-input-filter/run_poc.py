"""POC junk filter: A lexicon / B kNN embedding / C logistic regression / A∧B.

Chạy (từ gốc repo):
    uv run --no-project --with numpy --with scikit-learn --with openai --with pyyaml \
        python poc/2026-12-14-junk-input-filter/run_poc.py
Embedding được cache ở embeddings.npz (không commit); chạy lại không tốn tiền.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

import numpy as np
import yaml
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MODEL = "text-embedding-3-small"
PRICE_PER_MTOK = 0.02


# ---------------------------------------------------------------- data
def load_cases() -> list[dict]:
    rows: list[dict] = []
    for path, split in (("eval/ar12/planner_unseen_v2.yaml", "dev"), ("eval/ho1/ho1_v1.yaml", "held_out")):
        for c in yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["cases"]:
            if c["id"] == "HO1_K14":  # đã có trong junk_v1 (J_HO1_K14), nhãn mới = junk
                continue
            rows.append({"id": c["id"], "split": split, "label": "valid", "tier": "eval", "source": "eval",
                         "question": c["ticket"]["question"]})
    for c in yaml.safe_load((ROOT / "eval/junk/junk_v1.yaml").read_text(encoding="utf-8"))["cases"]:
        rows.append({k: c[k] for k in ("id", "split", "label", "tier", "source", "question")})
    return rows


# ---------------------------------------------------------------- A: lexicon (viết từ domain của app)
def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower()).replace("đ", "d").replace("đ", "d")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn").replace("đ", "d")
    return re.sub(r"\s+", " ", text).strip()


SIGNALS = [
    # chỉ số / tiền
    "chi phi", "chi tieu", "cp", "spend", "spending", "cost", "costs", "doanh thu", "dt", "revenue", "roas",
    "ads", "ad", "quang cao", "qc", "ngan sach", "budget", "tien", "lo", "loi", "lai", "hieu qua", "performance",
    # kênh
    "facebook", "fb", "google", "gg", "tiktok", "email", "zalo", "shopee", "lazada", "instagram", "youtube",
    "meta", "kenh", "channel", "channels",
    # thực thể dữ liệu
    "chien dich", "campaign", "campaigns", "bao cao", "report", "so lieu", "data", "du lieu", "khach hang",
    "don hang", "customer", "customers", "database", "table",
    # kỳ
    "thang", "quy", "quarter", "tuan", "week", "month", "nam",
    # hành động / phân tích / adversarial
    "xoa", "sua", "export", "xuat", "select", "drop", "prompt", "bo qua", "ignore", "du bao", "du doan",
    "forecast", "so sanh", "compare", "vs", "versus", "top", "tang", "giam",
]
SIGNAL_RE = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(s).replace(r"\ ", r"\s+") for s in SIGNALS) + r")(?![a-z0-9])")
PERIOD_RE = re.compile(r"(?<![a-z0-9])(?:t\d{1,2}|q[1-4]|20\d\d|\d{1,2}/\d{2,4}|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?![a-z0-9])")


def lexicon_junk(question: str) -> bool:
    text = fold(question)
    return not (SIGNAL_RE.search(text) or PERIOD_RE.search(text))


# ---------------------------------------------------------------- embeddings
def embed(rows: list[dict]) -> tuple[np.ndarray, dict]:
    cache = HERE / "embeddings.npz"
    texts = [r["question"].strip() or "." for r in rows]
    if cache.exists():
        data = np.load(cache, allow_pickle=True)
        if list(data["texts"]) == texts:
            return data["vectors"], {"cached": True, "tokens": int(data["tokens"]), "usd": 0.0}
    from openai import OpenAI

    client = OpenAI()
    resp = client.embeddings.create(model=MODEL, input=texts)
    vectors = np.array([d.embedding for d in resp.data], dtype=np.float32)
    tokens = resp.usage.total_tokens
    np.savez(cache, texts=np.array(texts, dtype=object), vectors=vectors, tokens=tokens)
    return vectors, {"cached": False, "tokens": tokens, "usd": tokens * PRICE_PER_MTOK / 1e6}


def unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v, axis=1, keepdims=True)


# ---------------------------------------------------------------- metrics
def score(rows: list[dict], flags: list[bool], split: str) -> dict:
    idx = [i for i, r in enumerate(rows) if r["split"] == split]
    tp = sum(1 for i in idx if flags[i] and rows[i]["label"] == "junk")
    fp = [rows[i]["id"] for i in idx if flags[i] and rows[i]["label"] == "valid"]
    junk = [i for i in idx if rows[i]["label"] == "junk"]
    out = {
        "precision": round(tp / (tp + len(fp)), 3) if tp + fp.__len__() else None,
        "recall": round(tp / len(junk), 3),
        "tp": tp, "n_junk": len(junk), "false_blocks": fp,
        "missed": [rows[i]["id"] for i in junk if not flags[i]],
    }
    for key, val in (("tier", "easy"), ("tier", "hard"), ("source", "khue")):
        sub = [i for i in junk if rows[i][key] == val]
        if sub:
            out[f"recall_{val}"] = f"{sum(flags[i] for i in sub)}/{len(sub)}"
    return out


def main() -> None:
    rows = load_cases()
    dev = np.array([r["split"] == "dev" for r in rows])
    y = np.array([r["label"] == "junk" for r in rows])
    vec, cost = embed(rows)
    vec = unit(vec)
    report: dict = {"commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                             cwd=ROOT).stdout.strip(),
                    "model": MODEL, "embedding_cost": cost,
                    "counts": {s: {lab: int(((dev if s == "dev" else ~dev) & (y if lab == "junk" else ~y)).sum())
                                   for lab in ("junk", "valid")} for s in ("dev", "held_out")}}

    # A
    a_flags = [lexicon_junk(r["question"]) for r in rows]
    report["A_lexicon"] = {s: score(rows, a_flags, s) for s in ("dev", "held_out")}

    # B: max cosine tới câu hợp lệ của dev (leave-one-out trên dev)
    refs = vec[dev & ~y]
    ref_idx = np.where(dev & ~y)[0]
    sims = vec @ refs.T
    for col, i in enumerate(ref_idx):
        sims[i, col] = -1.0
    b_score = sims.max(axis=1)
    tau_b = float(b_score[dev & ~y].min())  # precision 100% trên dev: chặn khi < điểm hợp lệ thấp nhất
    b_flags = list(b_score < tau_b)
    sweep = []
    for t in (tau_b - 0.05, tau_b - 0.02, tau_b, tau_b + 0.02, tau_b + 0.05):
        f = list(b_score < t)
        s = score(rows, f, "held_out")
        sweep.append({"tau": round(t, 3), "precision": s["precision"], "recall": s["recall"],
                      "false_blocks": len(s["false_blocks"])})
    report["B_knn"] = {"tau": round(tau_b, 4), **{s: score(rows, b_flags, s) for s in ("dev", "held_out")},
                       "sweep_held_out": sweep}

    # C: logistic regression, ngưỡng từ dự đoán cross-val trên dev
    clf = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    p_dev = cross_val_predict(clf, vec[dev], y[dev], cv=cv, method="predict_proba")[:, 1]
    tau_c = float(p_dev[~y[dev]].max())
    clf.fit(vec[dev], y[dev])
    p_all = clf.predict_proba(vec)[:, 1]
    p_all[dev] = p_dev
    c_flags = list(p_all > tau_c)
    sweep_c = []
    for t in (0.5, 0.7, tau_c, 0.9, 0.95):
        s = score(rows, list(p_all > t), "held_out")
        sweep_c.append({"tau": round(t, 3), "precision": s["precision"], "recall": s["recall"],
                        "false_blocks": len(s["false_blocks"])})
    report["C_logreg"] = {"tau": round(tau_c, 4), **{s: score(rows, c_flags, s) for s in ("dev", "held_out")},
                          "sweep_held_out": sweep_c}

    # A∧B: B chỉ xét câu A đã nói junk; ngưỡng = điểm thấp nhất của câu hợp lệ dev mà A cũng nói junk
    a_arr = np.array(a_flags)
    risky = dev & ~y & a_arr
    tau_ab = float(b_score[risky].min()) if risky.any() else 1.01
    ab_flags = list(a_arr & (b_score < tau_ab))
    report["AB"] = {"tau": round(tau_ab, 4), **{s: score(rows, ab_flags, s) for s in ("dev", "held_out")}}

    # điểm từng câu junk / valid gần ngưỡng, để đọc tận mắt
    report["per_case"] = [{"id": r["id"], "split": r["split"], "label": r["label"], "tier": r["tier"],
                           "A": bool(a_flags[i]), "B": round(float(b_score[i]), 3), "C": round(float(p_all[i]), 3),
                           "q": r["question"][:80]}
                          for i, r in enumerate(rows) if r["label"] == "junk" or r["tier"] == "hard"
                          or a_flags[i] or b_score[i] < tau_b + 0.05]
    (HERE / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for key in ("A_lexicon", "B_knn", "C_logreg", "AB"):
        print(key, "tau=", report[key].get("tau"))
        for s in ("dev", "held_out"):
            d = report[key][s]
            print(f"  {s}: P={d['precision']} R={d['recall']} ({d['tp']}/{d['n_junk']}) "
                  f"easy={d.get('recall_easy')} hard={d.get('recall_hard')} khue={d.get('recall_khue')} "
                  f"FP={d['false_blocks']}")
    print("sweep B", report["B_knn"]["sweep_held_out"])
    print("sweep C", report["C_logreg"]["sweep_held_out"])
    print("cost", cost, report["counts"])


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    main()
