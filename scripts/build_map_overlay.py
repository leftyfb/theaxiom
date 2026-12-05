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
import subprocess
import tempfile


def build(source, output, *, input_layer, output_layer, provenance):
    source, output = Path(source).resolve(), Path(output).resolve()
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
        ogr = subprocess.Popen(["ogr2ogr", "-f", "GeoJSONSeq", "/vsistdout/",
                                str(source), input_layer, "-t_srs", "EPSG:4326"],
                               stdout=subprocess.PIPE)
        try:
            tiles = subprocess.run(["tippecanoe", "-o", str(mbtiles), "-l", output_layer,
                                    "-zg", "--drop-densest-as-needed", "-"],
                                   stdin=ogr.stdout, check=False, capture_output=True)
        finally:
            ogr.stdout.close()
        if ogr.wait() or tiles.returncode:
            raise RuntimeError("GIS conversion failed: " + tiles.stderr.decode(errors="replace")[-2000:])
        subprocess.run(["pmtiles", "convert", str(mbtiles), str(archive)], check=True)
        with archive.open("rb") as stream:
            from theaxiom.pmtiles_source import check_header
            check_header(stream.read(127), archive.stat().st_size)
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        manifest = {"source": str(source), "input_layer": input_layer,
                    "tile_layer": output_layer, "provenance": provenance,
                    "sha256": digest.hexdigest(), "bytes": archive.stat().st_size}
        os.replace(archive, output)
        (output.parent / (output.name + ".json")).write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="Local GIS file or geodatabase directory")
    parser.add_argument("output", help="New PMTiles path")
    parser.add_argument("--input-layer", required=True)
    parser.add_argument("--output-layer", required=True)
    parser.add_argument("--provenance", required=True, help="Publisher URL and release date")
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output, input_layer=args.input_layer,
                           output_layer=args.output_layer, provenance=args.provenance), indent=2))
