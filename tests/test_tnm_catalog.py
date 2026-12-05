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


def test_rejects_invalid_region_and_unbounded_or_failed_response():
    with pytest.raises(ValueError, match="region"):
        tnm_catalog.list_products("contours", [-71, 43, -73, 42])
    with pytest.raises(ValueError, match="unavailable"):
        tnm_catalog.list_products("contours", [-73, 41, -69, 44], fetch=lambda _: {"errors": ["down"]})


def test_admin_product_selection_endpoint(app, monkeypatch):
    request, _ = app
    monkeypatch.setattr(admin_api.tnm_catalog, "list_products", lambda role, bbox: [
        {"id": product()["sourceId"], "role": role, "size": product()["sizeInBytes"]}])
    selected = request("/api/map-products?role=trails&bbox=-73.5,41.2,-69.9,42.9")
    assert selected["products"][0]["size"] == 140362383
    request("/api/map-products?role=trails&bbox=0,0,-1,1", status=400)
