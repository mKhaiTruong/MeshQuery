"""Manifest mẫu SQL đọc 1 lần mỗi process; sửa file thì phải thấy bản mới ngay, file hỏng thì không được nhớ."""

import shutil

import pytest

from src.agents import template_selector
from src.agents.template_selector import DEFAULT_MANIFEST, TemplateError, TemplateSelector


@pytest.fixture
def manifest(tmp_path):
    return shutil.copy(DEFAULT_MANIFEST, tmp_path / "manifest.yaml")


def test_an_unchanged_manifest_is_parsed_once(manifest, monkeypatch):
    first = TemplateSelector(manifest).manifest
    monkeypatch.setattr(template_selector.yaml, "safe_load", lambda _: pytest.fail("đọc lại file không đổi"))
    assert TemplateSelector(manifest).manifest == first


def test_a_changed_or_broken_manifest_is_never_hidden_by_the_cache(manifest):
    good = manifest.read_text(encoding="utf-8")
    TemplateSelector(manifest)
    manifest.write_text("version: 2\n", encoding="utf-8")
    for _ in range(2):  # lỗi không được nhớ thành kết quả
        with pytest.raises(TemplateError, match="invalid_template_manifest"):
            TemplateSelector(manifest)
    manifest.write_text(good.replace("sales_net_sales_by_campaign_linear\n", "sales_renamed\n", 1), encoding="utf-8")
    assert "sales_renamed" in {item.template_id for item in TemplateSelector(manifest).manifest.templates}
    manifest.unlink()
    with pytest.raises(TemplateError):
        TemplateSelector(manifest)
