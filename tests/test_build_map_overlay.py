import zipfile

import pytest
from theaxiom.map_conversion import gdal_source


@pytest.mark.parametrize("members,suffix", [
    (["Release.gdb/a00000001.gdbtable"], "/Release.gdb"),
    (["Shape/Trans_TrailSegment.shp", "Shape/Trans_RoadSegment.shp"], "/Shape"),
    (["trail.shp"], "/trail.shp"),
])
def test_usgs_zip_dataset_path(tmp_path, members, suffix):
    archive = tmp_path / "product.zip"
    with zipfile.ZipFile(archive, "w") as stream:
        for member in members:
            stream.writestr(member, b"fixture")
    assert gdal_source(archive) == "/vsizip/" + str(archive) + suffix


def test_rejects_unsafe_gis_archive_members(tmp_path):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as stream:
        stream.writestr("../escape.gdb/a00000001.gdbtable", b"fixture")
    with pytest.raises(ValueError, match="Unsafe"):
        gdal_source(archive)


@pytest.mark.parametrize("members,suffix", [
    (["Release.GDB/a00000001.gdbtable"], "/Release.GDB"),
    (["Shape/Trans_TrailSegment.shp", "Shape/Trans_RoadSegment.shp"], "/Shape"),
    (["trails.gpkg"], "/trails.gpkg"),
])
def test_extensionless_staged_zip_dataset_path(tmp_path, members, suffix):
    archive = tmp_path / ".download-fixture"
    with zipfile.ZipFile(archive, "w") as stream:
        for member in members:
            stream.writestr(member, b"fixture")
    assert gdal_source(archive, force_zip=True) == "/vsizip/{" + str(archive) + "}" + suffix
