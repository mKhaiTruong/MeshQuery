"""File-size ratchet: source files stay small enough to read in one go (people and coding agents).

New files: at most MAX_LINES. Files already over it are listed in OVERSIZED with their current size as a
ceiling: they may shrink, never grow. When one drops to MAX_LINES or below, delete its entry; after
shrinking one, lower its ceiling so it cannot grow back.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MAX_LINES = 800
SOURCES = [("src", "*.py"), ("tests", "*.py"), ("web/components", "*.tsx"), ("web/lib", "*.ts"), ("web/app", "*.tsx")]
OVERSIZED = {
    "src/models/schemas.py": 990,
    # tests/ vào ratchet từ 2026-12-16 (trước đó không quét → phình tự do); tách theo chủ đề, to nhất trước.
    "tests/test_agents/test_planner.py": 4212,
    "tests/test_services/test_ticket_service.py": 2422,
    "tests/test_agents/test_plan_revision.py": 1324,
    "tests/test_api/test_ticket_gates.py": 946,
    "tests/test_api/test_routes.py": 828,
}


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def _sources() -> dict[str, int]:
    files = {}
    for folder, pattern in SOURCES:
        for path in (ROOT / folder).rglob(pattern):
            if not {"node_modules", ".next", "__pycache__"} & set(path.parts):
                files[path.relative_to(ROOT).as_posix()] = _line_count(path)
    return files


def test_no_source_file_grows_past_its_ceiling():
    too_big = {
        name: f"{lines} > {OVERSIZED.get(name, MAX_LINES)}"
        for name, lines in _sources().items() if lines > OVERSIZED.get(name, MAX_LINES)
    }
    assert not too_big, f"split these files (ceiling {MAX_LINES} lines, see OVERSIZED): {too_big}"


@pytest.mark.parametrize("name", sorted(OVERSIZED))
def test_oversized_entry_is_still_needed(name):
    path = ROOT / name
    assert path.exists(), f"{name} is gone: delete it from OVERSIZED"
    assert _line_count(path) > MAX_LINES, f"{name} is now <= {MAX_LINES} lines: delete it from OVERSIZED"


@pytest.mark.parametrize("name", sorted(OVERSIZED))
def test_oversized_ceiling_is_tight(name):
    """Ratchet chỉ vặn 1 chiều: file nhỏ đi mà quên hạ trần thì nó có thể phình lại tới trần cũ."""
    lines = _line_count(ROOT / name)
    assert OVERSIZED[name] == lines, f"{name} is now {lines} lines: lower its OVERSIZED ceiling to {lines}"
