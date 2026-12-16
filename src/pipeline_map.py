"""Pipeline map: one registry (``catalog/pipeline.yaml``) → ``docs/PIPELINE.md`` (Mermaid, GitHub draws it).

    python -m src.pipeline_map      # rewrite docs/PIPELINE.md

``tests/test_pipeline_map.py`` keeps the map honest: every src file that calls an LLM / embedding and every
prompt file must belong to a node (or be listed under ``not_drawn``), and PIPELINE.md must match the registry.
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from src.flags import registry as flag_registry

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_PATH = ROOT / "catalog" / "pipeline.yaml"
DOC_PATH = ROOT / "docs" / "PIPELINE.md"
KINDS = {"llm", "rag", "guard", "code", "human", "io"}
# A line (not a comment) that calls a chat model or an embedding model.
LLM_CALL = re.compile(r"get_llm\(|\.ainvoke\(|aembed_|embed_query\(")

_ICON = {"llm": "🤖", "rag": "📚", "guard": "🛡️", "code": "⚙️", "human": "🧑", "io": "💬"}
_SHAPE = {"llm": ("([", "])"), "rag": ("[(", ")]"), "guard": ("{{", "}}"), "code": ("[", "]"),
          "human": ("[/", "/]"), "io": ("(", ")")}
_STYLE = {
    "llm": "fill:#fde7d3,stroke:#e8590c,color:#222",
    "rag": "fill:#dbe9ff,stroke:#1c64d9,color:#222",
    "guard": "fill:#eeeeee,stroke:#555,color:#222",
    "code": "fill:#ffffff,stroke:#555,color:#222",
    "human": "fill:#d8f5dc,stroke:#2b8a3e,color:#222",
    "io": "fill:#fff9db,stroke:#b08900,color:#222",
}


@dataclass(frozen=True)
class Node:
    id: str
    label: str
    kind: str
    stage: str
    file: str
    prompt: str | None = None
    model: str | None = None
    flag: str | None = None
    setting: str | None = None
    default: bool | None = None

    @property
    def on_by_default(self) -> bool:
        if self.flag:
            spec = flag_registry()[self.flag]
            return spec.type != "bool" or bool(spec.default)
        return self.default is not False


@cache
def load() -> dict:
    """Raw registry plus parsed ``Node`` objects under ``"node_objs"``; fails loudly on a malformed entry."""
    raw = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
    nodes = {}
    for node_id, spec in raw["nodes"].items():
        unknown = set(spec) - set(Node.__dataclass_fields__)
        if unknown:
            raise ValueError(f"pipeline.yaml node {node_id}: unknown keys {sorted(unknown)}")
        nodes[node_id] = Node(id=node_id, **spec)
    return {**raw, "node_objs": nodes}


def llm_call_files() -> set[str]:
    """Repo-relative src files with at least one non-comment line calling an LLM or embedding."""
    found = set()
    for path in (ROOT / "src").rglob("*.py"):
        if path == Path(__file__).resolve():
            continue  # LLM_CALL itself would match
        lines = path.read_text(encoding="utf-8").splitlines()
        if any(LLM_CALL.search(line) and not line.lstrip().startswith("#") for line in lines):
            found.add(path.relative_to(ROOT).as_posix())
    return found


def _mermaid_id(node_id: str) -> str:
    return f"n_{node_id}"


def markdown() -> str:
    """docs/PIPELINE.md body, generated from the registry (never edit by hand)."""
    reg = load()
    nodes: dict[str, Node] = reg["node_objs"]
    lines = ["flowchart TD"]
    for stage, title in reg["stages"].items():
        lines.append(f'  subgraph {stage}["{title}"]')
        for node in (n for n in nodes.values() if n.stage == stage):
            left, right = _SHAPE[node.kind]
            extra = f"<br/><small>{node.model}</small>" if node.model else ""
            off = "<br/><small>tắt mặc định</small>" if not node.on_by_default else ""
            lines.append(f'    {_mermaid_id(node.id)}{left}"{_ICON[node.kind]} {node.label}{extra}{off}"{right}')
        lines.append("  end")
    for edge in reg["edges"]:
        src, dst, *label = edge
        arrow = f'-->|"{label[0]}"|' if label else "-->"
        lines.append(f"  {_mermaid_id(src)} {arrow} {_mermaid_id(dst)}")
    for kind, style in _STYLE.items():
        lines.append(f"  classDef {kind} {style}")
    lines.append("  classDef off stroke-dasharray:5 4,opacity:0.7")
    for node in nodes.values():
        lines.append(f"  class {_mermaid_id(node.id)} {node.kind}")
        if not node.on_by_default:
            lines.append(f"  class {_mermaid_id(node.id)} off")

    counts = {kind: sum(n.kind == kind for n in nodes.values()) for kind in ("llm", "rag")}
    on = {kind: sum(n.kind == kind and n.on_by_default for n in nodes.values()) for kind in ("llm", "rag")}
    table = ["| Node | Loại | Model | Công tắc | File |", "|---|---|---|---|---|"]
    for node in nodes.values():
        switch = f"`{node.flag}`" if node.flag else (f"`{node.setting}` (config)" if node.setting else "")
        if switch and not node.on_by_default:
            switch += " · tắt"
        table.append(f"| {_ICON[node.kind]} {node.label} | {node.kind} | {node.model or ''} | {switch} "
                     f"| `{node.file}` |")
    return "\n".join([
        "# 🗺️ Pipeline MeshQuery",
        "",
        "<!-- Sinh từ catalog/pipeline.yaml: python -m src.pipeline_map. Đừng sửa tay. -->",
        "",
        f"**{counts['llm']} node LLM** ({on['llm']} bật mặc định) · **{counts['rag']} node RAG** "
        f"({on['rag']} bật mặc định). Nét đứt = tắt mặc định. "
        "🤖 LLM · 📚 RAG · 🛡️ guard · ⚙️ code · 🧑 người duyệt · 💬 vào / ra.",
        "",
        "```mermaid",
        *lines,
        "```",
        "",
        "## Danh sách node",
        "",
        *table,
        "",
    ])


if __name__ == "__main__":
    DOC_PATH.write_text(markdown(), encoding="utf-8")
    print(f"{DOC_PATH.relative_to(ROOT).as_posix()} written")
