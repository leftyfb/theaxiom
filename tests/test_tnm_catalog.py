import pytest

from theaxiom import admin_api, tnm_catalog
from test_source_profiles_http import app


def product():
    return {"title": "USGS National Transportation Dataset for Massachusetts",
            "sourceId": "62a96b8ad34ec53d2770f28f", "publicationDate": "2026-02-12",
            "lastUpdated": "2026-02-13T20:20:07.634-07:00", "sizeInBytes": 140362383,
            "extent": "State", "format": "GeoPackage",
            "downloadURL": "https://prd-tnm.s3.amazonaws.com/StagedProducts/Tran/GPKG/TRAN_Massachusetts_State_GPKG.zip",
            "boundingBox": {"minX": -73.5, "maxX": -69.9, "minY": 41.2, "maxY": 42.9}}


def test_selects_bounded_official_region_and_preserves_release_identity():
    requests = []
    def fetch(url):
        requests.append(url)
        return {"items": [product()], "errors": []}
    items = tnm_catalog.list_products("trails", [-73.5, 41.2, -69.9, 42.9], fetch=fetch)
    assert len(items) == 1
    assert items[0]["id"] == product()["sourceId"]
    assert items[0]["size"] == 140362383
    assert items[0]["updated"] == product()["lastUpdated"]
    assert "National+Transportation+Dataset" in requests[0]
    assert "bbox=-73.5%2C41.2%2C-69.9%2C42.9" in requests[0]


@pytest.mark.parametrize("url", ["http://prd-tnm.s3.amazonaws.com/StagedProducts/x.zip",
                                  "https://other.example/StagedProducts/x.zip",
                                  "https://prd-tnm.s3.amazonaws.com/StagedProducts/x.zip?token=x"])
def test_rejects_untrusted_download_endpoint(url):
    with pytest.raises(ValueError, match="Untrusted"):
        tnm_catalog.normalize(dict(product(), downloadURL=url), "trails")


def test_contour_products_are_no_longer_supported():
    with pytest.raises(ValueError, match="selection"):
        tnm_catalog.list_products("contours", [-73, 41, -69, 44])


def test_admin_product_selection_endpoint(app, monkeypatch):
    request, _ = app
    monkeypatch.setattr(admin_api.tnm_catalog, "list_products", lambda role, bbox: [
        {"id": product()["sourceId"], "role": role, "size": product()["sizeInBytes"]}])
    selected = request("/api/map-products?role=trails&bbox=-73.5,41.2,-69.9,42.9")
    assert selected["products"][0]["size"] == 140362383
    request("/api/map-products?role=trails&bbox=0,0,-1,1", status=400)


def test_admin_contour_catalog_request_is_rejected(app):
    request, _ = app
    request("/api/map-products?role=contours&bbox=-72,42,-71,43", status=400)


@pytest.mark.parametrize("status,tag,state", [
    (304, "", "up_to_date"),
    (200, '"old"', "up_to_date"),
    (200, '"new"', "update_available"),
    (200, "", "unable_to_determine"),
])
def test_regional_archive_representation(status, tag, state):
    from theaxiom import update_check_store
    url = product()["downloadURL"]
    installed = dict(source_url=url, verified=True, etag='"old"')
    def probe(target, *, if_none_match):
        assert target == url and if_none_match == '"old"'
        return dict(source_url=url, reachable=True, status=status, etag=tag,
                    content_length="140362383", last_modified="Fri, 13 Feb 2026 20:20:07 GMT")
    result = tnm_catalog.check_archive_representation(installed, probe=probe)
    assert result["state"] == state
    if state == "update_available":
        assert "candidate_sha256" not in result
        update_check_store._validated("regional-map", "a" * 64, 1800000000, result)
        fields = admin_api._reviewed_update_fields(result, result["candidate_token"])
        assert fields["map_etag"] == tag
        assert fields["sha256"] == ""
        assert fields["source_url"] == url


def test_official_gis_periodic_policy():
    from theaxiom import update_discovery_config
    config = dict(format="zip", source_url=product()["downloadURL"], update_policy="automatic")
    assert update_discovery_config.settings(config)["method"] == "gis"
    with pytest.raises(ValueError):
        update_discovery_config.settings(dict(config, source_url="https://example.org/file.zip"))


@pytest.mark.parametrize("name", ["Washington", "Arizona", "Alaska"])
def test_statewide_catalog_timeout_uses_verified_archive_headers(app, monkeypatch, name):
    from theaxiom import pdf_transport
    request, _ = app
    calls = []

    def timeout(url, *, timeout, attempts):
        assert attempts == 1 and 0 < timeout <= 8
        calls.append("catalog")
        raise TimeoutError()

    def headers(url, *, total_seconds):
        assert 0 < total_seconds <= 7
        calls.append(url)
        return dict(status=200, reachable=True, source_url=url, content_length="12345678")

    monkeypatch.setattr(tnm_catalog, "_fetch", timeout)
    monkeypatch.setattr(pdf_transport, "probe_document_metadata", headers)
    endpoint = f"/api/map-products?role=trails&bbox=-180,30,-100,72&region={name}"
    [item] = request(endpoint)["products"]
    assert calls == ["catalog", f"https://prd-tnm.s3.amazonaws.com/StagedProducts/Tran/GPKG/TRAN_{name}_State_GPKG.zip"]
    assert item["size"] == 12345678 and item["url"] == calls[1]
    assert item["format"] == "GeoPackage" and item["identity"] == "archive"
    assert request(endpoint)["products"][0]["id"] == item["id"]


def test_statewide_lookup_never_offers_an_unconfirmed_archive(monkeypatch):
    from theaxiom import pdf_transport

    def unavailable(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(tnm_catalog, "_fetch", unavailable)
    monkeypatch.setattr(pdf_transport, "probe_document_metadata",
                        lambda *args, **kwargs: dict(status=404, reachable=False))
    with pytest.raises(ValueError, match="unavailable"):
        tnm_catalog.statewide_products("trails", [-125, 45, -116, 49], "Washington")
    with pytest.raises(ValueError, match="region"):
        tnm_catalog.statewide_products("trails", [-125, 45, -116, 49], "../Washington")
