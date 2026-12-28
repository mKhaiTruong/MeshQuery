"""READMEs are the way into each module, so a link in them must lead somewhere."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(
    {
        ROOT / "ARCHITECTURE.md",
        ROOT / "docs" / "SETUP.md",
        *(p for depth in ("", "*/", "src/*/") for p in ROOT.glob(f"{depth}README.md")),
    }
)
LINK = re.compile(r"\]\(([^)\s]+)\)")


def _links(page: Path) -> list[str]:
    links = LINK.findall(page.read_text(encoding="utf-8"))
    return [link.split("#")[0] for link in links if not link.startswith(("http", "#", "mailto:"))]


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_link_leads_to_a_file(page: Path) -> None:
    assert [link for link in _links(page) if not (page.parent / link).exists()] == []


def test_the_root_readme_points_to_every_module() -> None:
    linked = {(ROOT / link).resolve() for link in _links(ROOT / "README.md")}
    for module in ("src", "web", "catalog", "prompts", "db", "eval", "poc", "tests", "scripts", "docs"):
        assert ROOT / module / "README.md" in linked


def test_every_poc_card_is_listed() -> None:
    listed = {link.split("/")[0] for link in _links(ROOT / "poc" / "README.md")}
    cards = {p.parent.name for p in (ROOT / "poc").glob("*/README.md")}
    assert cards == listed
