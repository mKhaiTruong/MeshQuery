"""No dead modules: every ``src`` module must be reachable from the app, a CLI or an eval / script.

Roots: ``src.main``, modules with ``if __name__ == "__main__"``, and whatever ``scripts/`` or ``eval/``
imports. A module only its own tests import is dead code (2026-12-21 cleanup: the template ReAct
graph and ``session_store`` lived on for weeks that way).
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _modules() -> dict[str, Path]:
    found = {}
    for path in (ROOT / "src").rglob("*.py"):
        parts = path.relative_to(ROOT).with_suffix("").parts
        found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return found


MODULES = _modules()


def _deps(path: Path) -> set[str]:
    package = ".".join(path.relative_to(ROOT).parts[:-1])
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                base = ".".join([*parts, base] if base else parts)
            names += [base, *(f"{base}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("src."):
            names.append(node.value)  # importlib / monkeypatch paths
    deps = set()
    for name in names:
        parts = name.split(".")
        hit = next((".".join(parts[:i]) for i in range(len(parts), 0, -1) if ".".join(parts[:i]) in MODULES), None)
        if hit:
            deps.add(hit)
    return deps


def test_every_src_module_is_reachable():
    roots = {"src.main"} | {name for name, path in MODULES.items() if '__name__ == "__main__"' in path.read_text(encoding="utf-8")}
    for area in ("scripts", "eval"):
        for path in (ROOT / area).rglob("*.py"):
            roots |= _deps(path)
    seen: set[str] = set()
    stack = list(roots)
    while stack:
        name = stack.pop()
        if name in seen or name not in MODULES:
            continue
        seen.add(name)
        parts = name.split(".")
        stack += [".".join(parts[:i]) for i in range(1, len(parts))]  # parent packages run too
        stack += _deps(MODULES[name])
    dead = sorted(set(MODULES) - seen)
    assert not dead, f"Module src không ai dùng ngoài test (xoá cùng test của nó, hoặc nối vào app): {dead}"
