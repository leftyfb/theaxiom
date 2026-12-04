"""Managed source catalog selection stays private and does not acquire content."""
from theaxiom import item_catalog, nps_catalog, publication, acquisition_queue
from test_source_profiles_http import app, source  # noqa: F401
from test_item_catalog import response


def test_managed_catalog_browse_select_and_bulk(app):  # noqa: F811
    request, _ = app
    sid = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 5), 1, 5)
    item_catalog.replace(sid, rows)
    catalog = request("/api/sources")
    assert source(catalog, sid)["adapter"] == "catalog"
    assert not source(catalog, sid)["installed_verified"]
    assert "data-item-catalog" in request("/admin")
    def action(name, **fields):
        return request("/api/item-catalog", dict(source_id=sid, action=name, **fields))
    result = action("browse", query="Alaska", count=2)
    assert result["match_count"] == 3 and len(result["items"]) == 2
    selected = action("select-matching", revision=result["revision"], enabled=True,
                      filters={"query":"Alaska"})
    assert selected["selected_count"] == 3
    result = action("browse", selected_only=True, page=2, count=2)
    assert len(result["items"]) == 1
    result = action("select", revision=result["revision"], ids=[result["items"][0]["id"]], enabled=False)
    assert result["selected_count"] == 2
    assert not acquisition_queue.status() and not publication.load()
    assert "National Park Service Maps" not in request("/")
    request("/api/item-catalog", dict(source_id=sid, action="browse"), origin="", status=403)
