from pathlib import Path

from theaxiom import admin_api


def test_display_branding_default_and_override(monkeypatch):
    directory = Path(__file__).resolve().parents[1] / "templates"
    assert admin_api._template_environment(directory).globals["product_name"] == "The Axiom"
    monkeypatch.setattr(admin_api, "PRODUCT_NAME", "Example Library <test>")
    environment = admin_api._template_environment(directory)
    page = environment.get_template("admin-login.html.j2").render(error=None)
    assert "Example Library &lt;test&gt;" in page
    assert "The Axiom" not in page


def test_display_templates_use_shared_name():
    directory = Path(__file__).resolve().parents[1] / "templates"
    for name in ("admin-page", "admin-login", "library", "search", "epub-reader", "pdf-reader"):
        source = (directory / (name + ".html.j2")).read_text()
        assert "product_name" in source
