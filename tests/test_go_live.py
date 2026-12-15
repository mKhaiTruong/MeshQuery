"""GO_LIVE.md là scorecard: mọi bằng chứng nó trỏ tới phải còn tồn tại, bảng tóm tắt khớp từng mục."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "GO_LIVE.md").read_text(encoding="utf-8")
STATUS = "🟢🟡🔴"


def _paths():
    links = re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", DOC)
    ticks = [t for t in re.findall(r"`([^`\s]+)`", DOC) if "/" in t and not t.startswith(("GET", "/"))]
    return sorted(set(links + ticks))


def test_every_evidence_path_exists():
    missing = [p for p in _paths() if not any(ROOT.glob(p))]
    assert not missing, f"GO_LIVE.md trỏ tới đường dẫn không còn: {missing}"


def test_summary_status_matches_sections():
    summary = dict(re.findall(r"^\| (\d) \| [^|]+ \| ([🟢🟡🔴]) \|", DOC, flags=re.M))
    sections = dict(re.findall(r"^## (\d)\. .+ ([🟢🟡🔴])$", DOC, flags=re.M))
    assert summary and summary == sections


def test_red_blocks_go():
    if "🔴" in "".join(re.findall(r"^\| \d \| [^|]+ \| (\S+) \|", DOC, flags=re.M)):
        assert "NO-GO" in DOC.split("## 1.")[0]
