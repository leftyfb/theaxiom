"""Keep display branding separate from stable installation identifiers."""
from pathlib import Path

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
PAGES = (
    "admin-page", "admin-login", "library", "pdf-reader", "epub-reader",
    "document-page", "search", "morse", "map-reader", "structured-reader",
)


def test_display_pages_import_shared_branding():
    for page in PAGES:
        source = (TEMPLATES / f"{page}.html.j2").read_text()
        assert '{% from "branding.html.j2" import product_name %}' in source
        assert "{{ product_name }}" in source
        assert "The Axiom" not in source


def test_default_branding_is_unchanged():
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    page = env.get_template("admin-login.html.j2").render(error=None)
    assert '<title>Administrator sign in · The Axiom</title>' in page
    assert 'content="The Axiom"' in page


def test_alternate_display_name_escapes_html_without_changing_routes():
    env = Environment(loader=ChoiceLoader([
        DictLoader({"branding.html.j2": '{% set product_name = "Example & Library" %}'}),
        FileSystemLoader(TEMPLATES),
    ]), autoescape=True)
    page = env.get_template("admin-login.html.j2").render(error=None)
    assert '<title>Administrator sign in · Example &amp; Library</title>' in page
    assert 'content="Example &amp; Library"' in page
    assert "The Axiom" not in page
    default = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    assert page == default.get_template("admin-login.html.j2").render(error=None).replace(
        "The Axiom", "Example &amp; Library"
    )


def test_existing_service_and_cookie_identity_is_independent_of_display_name():
    from theaxiom.admin_sessions import COOKIE_NAME

    assert COOKIE_NAME == "theaxiom_session"
    service = (ROOT / "deploy/theaxiom.service").read_text()
    assert "User=theaxiom" in service
    assert "StateDirectory=theaxiom" in service
    assert "EnvironmentFile=/etc/theaxiom/server.env" in service
    assert "-m theaxiom.admin_api" in service
    assert "Unit=theaxiom-update-check.service" in (
        ROOT / "deploy/theaxiom-update-check.timer"
    ).read_text()
