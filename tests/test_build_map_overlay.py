import zipfile
import subprocess

import pytest
from theaxiom.map_conversion import gdal_source, validate_tools
from theaxiom import zim_source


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


def test_converter_preflight_reports_missing_and_incompatible_binary():
    with pytest.raises(ValueError, match="tippecanoe installed"):
        validate_tools(which=lambda name: "/bin/" + name if name == "ogr2ogr" else None,
                       run=lambda *a, **kw: subprocess.CompletedProcess(a, 0))
    def incompatible(args, **kwargs):
        if args[0].endswith("pmtiles"):
            raise OSError(8, "Exec format error")
        return subprocess.CompletedProcess(args, 0)
    with pytest.raises(ValueError, match="pmtiles cannot run on this server architecture"):
        validate_tools(which=lambda name: "/bin/" + name, run=incompatible)


def test_complete_usgs_archive_with_strong_validator_reuses_bytes():
    config = {"format": "zip", "source_url":
              "https://prd-tnm.s3.amazonaws.com/StagedProducts/fixture.zip",
              "expected_size_bytes": "", "sha256": ""}
    assert zim_source.complete_pinned_staging(config, 120, validator='"strong-etag"',
                                               observed_total=120)
    assert not zim_source.complete_pinned_staging(config, 119, validator='"strong-etag"',
                                                   observed_total=120)
    assert not zim_source.complete_pinned_staging(config, 120, validator='W/"weak"',
                                                   observed_total=120)
    assert not zim_source.complete_pinned_staging({**config, "source_url":
                 "https://example.org/fixture.zip"}, 120, validator='"strong-etag"',
                                                   observed_total=120)
