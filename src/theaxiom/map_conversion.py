#!/usr/bin/env python3
"""Convert one operator-selected GIS layer into a portable PMTiles overlay.

Requires GDAL ogr2ogr, tippecanoe and pmtiles CLI on the conversion host.
The resulting archive can be checked and distributed independently of a basemap.
This tool does not publish content or bypass Axiom's archive verification.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


def validate_tools(*, which=shutil.which, run=subprocess.run):
    """Fail before acquisition if a converter cannot run on this host."""
    for name, command in (("ogr2ogr", ["--version"]), ("tippecanoe", ["--version"]),
                          ("pmtiles", ["--help"])):
        executable = which(name)
        if not executable:
            raise ValueError(f"GIS conversion requires {name} installed on this server and available in PATH")
        try:
            result = run([executable, *command], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError(f"GIS converter {name} cannot run on this server architecture: {exc}") from exc
        if result.returncode != 0:
            raise ValueError(f"GIS converter {name} failed its startup check (exit {result.returncode}); install a compatible executable")


def verify_gis_zip(stream, *, stopped=lambda: False):
    """Check ZIP members, CRCs and a bounded expanded size before conversion."""
    stream.seek(0)
    total = 0
    try:
        with zipfile.ZipFile(stream) as archive:
            members = archive.infolist()
            if len(members) > 10000:
                raise ValueError("GIS archive has too many members")
            for member in members:
                name = member.filename
                if (name.startswith("/") or "\\" in name or ".." in name.split("/")
                        or member.file_size > 4 * 1024**3):
                    raise ValueError("Unsafe GIS archive member")
                total += member.file_size
                if total > 8 * 1024**3:
                    raise ValueError("GIS archive expands beyond supported size")
                with archive.open(member) as entry:
                    while entry.read(1024 * 1024):
                        if stopped():
                            raise InterruptedError("GIS archive verification cancelled")
            if not any(name.lower().endswith((".shp", ".gpkg")) or ".gdb/" in name.lower()
                       for name in (member.filename for member in members)):
                raise ValueError("GIS archive contains no supported feature data")
    except zipfile.BadZipFile as exc:
        raise ValueError("GIS archive failed ZIP integrity verification") from exc
    finally:
        stream.seek(0)


def gdal_source(source, *, force_zip=False):
    """Address a single packaged GIS dataset without extracting archive members."""
    if source.suffix.lower() != ".zip" and not force_zip:
        return str(source)
    with zipfile.ZipFile(source) as archive:
        members = archive.namelist()
    if any(name.startswith("/") or "\\" in name or ".." in name.split("/") for name in members):
        raise ValueError("Unsafe GIS archive member path")
    # GDAL requires braces for ZIP archives without a .zip filename, such as
    # the acquisition job's extensionless staging inode.
    prefix = "/vsizip/" + ("{" + str(source) + "}" if force_zip else str(source))
    geodatabases = {name[:name.lower().index(".gdb/") + 4] for name in members if ".gdb/" in name.lower()}
    if len(geodatabases) == 1:
        return prefix + "/" + geodatabases.pop()
    if geodatabases:
        raise ValueError("Select a ZIP containing one geodatabase")
    shapefiles = [name for name in members if name.lower().endswith(".shp")]
    if len(shapefiles) == 1:
        return prefix + "/" + shapefiles[0]
    if shapefiles:
        parents = {str(Path(name).parent) for name in shapefiles}
        if len(parents) == 1:
            parent = parents.pop()
            return prefix + ("/" + parent if parent != "." else "")
        raise ValueError("Select a ZIP with shapefiles in one directory")
    geopackages = [name for name in members if name.lower().endswith(".gpkg")]
    if len(geopackages) == 1:
        return prefix + "/" + geopackages[0]
    if geopackages:
        raise ValueError("Select a ZIP containing one GeoPackage")
    raise ValueError("ZIP does not contain a geodatabase or shapefile")


def wait_for_conversion(process, *, stopped, check_storage):
    """Poll the worker so the acquisition job can stop it or enforce its reserve."""
    while True:
        if stopped():
            raise InterruptedError("Map overlay conversion cancelled")
        check_storage()
        try:
            return process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            continue


def build(source, output, *, input_layer, output_layer, provenance,
          stopped=lambda: False, check_storage=lambda: None,
          source_is_zip=False, write_manifest=True, progress=lambda stage: None):
    validate_tools()
    # Preserve the parent process descriptor path for verified staged inputs.
    # Resolving /proc/self/fd can lose the pinned inode or produce a deleted pathname.
    source = Path(source)
    if str(source).startswith("/proc/self/fd/"):
        source = Path(f"/proc/{os.getpid()}/fd") / source.name
    else:
        source = source.resolve()
    output = Path(output).resolve()
    if not source.is_file() and not source.is_dir():
        raise ValueError("Input GIS dataset does not exist")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,62}", output_layer):
        raise ValueError("Invalid vector tile layer name")
    if not input_layer or len(input_layer) > 128 or not provenance:
        raise ValueError("Input layer and provenance are required")
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="map-overlay-", dir=output.parent) as tmp:
        mbtiles = Path(tmp) / "overlay.mbtiles"
        archive = Path(tmp) / "overlay.pmtiles"
        log = Path(tmp) / "conversion.log"
        progress("extracting")
        dataset = gdal_source(source, force_zip=source_is_zip)
        # FileGDB uses random access across compressed ZIP members; repeated
        # Repeated decompression can dominate conversion time for large GIS archives.
        # Materialize only the validated geodatabase members in job scratch.
        if dataset.startswith("/vsizip/") and dataset.lower().endswith(".gdb"):
            # Resolve the archive member independently of the VSI path syntax.
            with zipfile.ZipFile(source) as packed:
                names = packed.namelist()
                roots = {name[:name.lower().index(".gdb/") + 4]
                         for name in names if ".gdb/" in name.lower()}
                root = roots.pop()
                extracted = Path(tmp) / "dataset.gdb"
                extracted.mkdir()
                for member in packed.infolist():
                    if not member.filename.startswith(root + "/") or member.is_dir():
                        continue
                    relative = Path(member.filename[len(root) + 1:])
                    if relative.is_absolute() or ".." in relative.parts or "\\" in str(relative):
                        raise ValueError("Unsafe GIS archive member path")
                    target = extracted / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with packed.open(member) as stream, target.open("xb") as out:
                        while chunk := stream.read(1024 * 1024):
                            if stopped():
                                raise InterruptedError("Map overlay conversion cancelled")
                            check_storage()
                            out.write(chunk)
                dataset = str(extracted)
        progress("generating")
        with log.open("w+b") as diagnostics:
            with subprocess.Popen(
                ["ogr2ogr", "-f", "GeoJSONSeq", "/vsistdout/", dataset,
                 input_layer, "-t_srs", "EPSG:4326"],
                stdout=subprocess.PIPE, stderr=diagnostics,
            ) as ogr:
                try:
                    with subprocess.Popen(
                        ["tippecanoe", "-o", str(mbtiles), "-l", output_layer,
                         "-zg", "-q"], stdin=ogr.stdout, stderr=diagnostics,
                    ) as tiles:
                        ogr.stdout.close()
                        try:
                            result = wait_for_conversion(tiles, stopped=stopped,
                                                         check_storage=check_storage)
                        finally:
                            if tiles.poll() is None:
                                tiles.kill()
                    if result or wait_for_conversion(ogr, stopped=stopped,
                                                      check_storage=check_storage):
                        diagnostics.seek(max(0, log.stat().st_size - 2000))
                        raise RuntimeError("GIS conversion failed: " +
                                           diagnostics.read().decode(errors="replace"))
                finally:
                    if ogr.poll() is None:
                        ogr.kill()
            progress("packaging")
            with subprocess.Popen(["pmtiles", "convert", str(mbtiles), str(archive)],
                                  stdout=diagnostics, stderr=diagnostics) as converter:
                try:
                    if wait_for_conversion(converter, stopped=stopped, check_storage=check_storage):
                        diagnostics.seek(max(0, log.stat().st_size - 2000))
                        raise RuntimeError("PMTiles conversion failed: " +
                                           diagnostics.read().decode(errors="replace"))
                finally:
                    if converter.poll() is None:
                        converter.kill()
        with archive.open("rb") as stream:
            from theaxiom.pmtiles_source import check_header
            check_header(stream.read(127), archive.stat().st_size)
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                if stopped():
                    raise InterruptedError("Map overlay verification cancelled")
                digest.update(chunk)
        manifest = {"source": str(source), "input_layer": input_layer,
                    "tile_layer": output_layer, "provenance": provenance,
                    "sha256": digest.hexdigest(), "bytes": archive.stat().st_size}
        os.replace(archive, output)
        if write_manifest:
            (output.parent / (output.name + ".json")).write_text(
                json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Local GIS file or geodatabase directory")
    parser.add_argument("output", help="New PMTiles path")
    parser.add_argument("--input-layer", required=True)
    parser.add_argument("--output-layer", required=True)
    parser.add_argument("--provenance", required=True, help="Publisher URL and release date")
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output, input_layer=args.input_layer,
                           output_layer=args.output_layer, provenance=args.provenance), indent=2))


if __name__ == "__main__":
    main()

