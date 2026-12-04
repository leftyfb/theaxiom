import io
import stat
import zipfile

import pytest

from theaxiom import catalog_asset, pdf_source
from test_pdf_sources import disk  # noqa: F401


def segment(marker, body):
    return b"\xff" + bytes([marker]) + (len(body)+2).to_bytes(2, "big") + body


def jpeg(width=12132, height=9021):
    # Minimal marker-structure fixture; not a decoded pixel fixture.
    return (b"\xff\xd8" + segment(0xdb, b"\x00" + b"\x01"*64)
            + segment(0xc4, b"\x00\x01" + b"\x00"*15 + b"\x00")
            + segment(0xc0, b"\x08" + height.to_bytes(2,"big") + width.to_bytes(2,"big") + b"\x01\x01\x11\x00")
            + segment(0xda, b"\x01\x01\x00\x00\x3f\x00")
            + b"\x1f\xff\x00\xff\xd0\x01\xff\xd9")


def archive(name="map.ai", data=b"original production document"):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as z:
        info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, data)
    return result.getvalue()


def test_jpeg_large_map_dimensions_and_integrity():
    assert catalog_asset.jpeg_dimensions(io.BytesIO(jpeg())) == (12132,9021)


@pytest.mark.parametrize("data", [b"not a jpeg", jpeg()[:-1], jpeg()+b"trailing",
    jpeg(20001, 5), jpeg(15000, 15000), jpeg(0, 50)])
def test_jpeg_rejects_invalid_structure_or_size(data):
    with pytest.raises(ValueError):
        catalog_asset.jpeg_dimensions(io.BytesIO(data))


@pytest.mark.parametrize("name", ["../map.ai", "/map.ai", "C:/map.ai", "a\\\\map.ai"])
def test_zip_rejects_unsafe_paths(name):
    with pytest.raises(ValueError):
        catalog_asset.verify_zip(io.BytesIO(archive(name)))


def test_zip_verifies_crc_and_bounded_original():
    catalog_asset.verify_zip(io.BytesIO(archive()))
    data = bytearray(archive())
    name_size = int.from_bytes(data[26:28], "little")
    extra_size = int.from_bytes(data[28:30], "little")
    data[30+name_size+extra_size] ^= 0xff
    with pytest.raises(ValueError):
        catalog_asset.verify_zip(io.BytesIO(data))


def test_zip_rejects_symlink_and_expansion(monkeypatch):
    output = io.BytesIO()
    info = zipfile.ZipInfo("linked")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(output, "w") as z:
        z.writestr(info, "outside")
    with pytest.raises(ValueError):
        catalog_asset.verify_zip(io.BytesIO(output.getvalue()))
    monkeypatch.setattr(catalog_asset, "MAX_ZIP_UNCOMPRESSED", 8)
    with pytest.raises(ValueError, match="expanded"):
        catalog_asset.verify_zip(io.BytesIO(archive()))


@pytest.mark.parametrize("kind,data", [("jpeg",jpeg()),("zip",archive())])
def test_catalog_asset_install_original_and_verify_pin(disk,kind,data):  # noqa: F811
    sid = "catalog-item-" + "a"*48
    artifact = catalog_asset.install_stream(sid,kind,io.BytesIO(data))
    pin = catalog_asset.pin(sid, dict(format=kind,source_url="https://publisher.org/map."+kind,
        license="Public domain",provenance="Official original",
        sha256=artifact["sha256"],expected_size_bytes=str(len(data))))
    assert catalog_asset.ready(pin,verify=True)
    with catalog_asset.installed(pin,verify=True) as stream:
        assert stream.read() == data
    with pdf_source.downloaded_documents(sid,kind,max_bytes=catalog_asset.MAX_BYTES) as (_,files):
        assert len(files)==1 and files[0][0]==artifact["filename"]


def real_jpeg():
    import base64
    return base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAMABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD0aiiivUPNP//Z")


def test_real_jpeg_fixture():
    assert catalog_asset.jpeg_dimensions(io.BytesIO(real_jpeg())) == (16, 12)


def wide_jpeg():
    import base64
    return base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8lJCIfIiEmKzcvJik0KSEiMEExNDk7Pj4+JS5ESUM8SDc9Pjv/wAALCAAQBAABAREA/8QAFQABAQAAAAAAAAAAAAAAAAAAAAL/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAA/AKAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAf/9k=")
