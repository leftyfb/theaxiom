#!/usr/bin/env bash
# Run on the application host when enabling regional GIS map acquisition.
set -euo pipefail

case "$(uname -s):$(uname -m)" in
  Linux:x86_64|Linux:aarch64) ;;
  *) echo "Unsupported GIS conversion host: $(uname -s) $(uname -m)" >&2; exit 1 ;;
esac

sudo apt-get update
for tool in ogr2ogr tippecanoe; do
  if command -v "$tool" >/dev/null 2>&1 && "$tool" --version >/dev/null 2>&1; then
    echo "$tool already works; retaining installed version."
  else
    case "$tool" in
      ogr2ogr) sudo apt-get install -y gdal-bin ;;
      tippecanoe) sudo apt-get install -y tippecanoe ;;
    esac
  fi
done

if command -v pmtiles >/dev/null 2>&1 && pmtiles --help >/dev/null 2>&1; then
  echo "pmtiles already works on this architecture; retaining installed version."
else
  if ! command -v go >/dev/null 2>&1; then
    echo "Install Go on this host to build the PMTiles CLI for $(uname -m)." >&2
    exit 1
  fi
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  GOBIN="$tmp" go install github.com/protomaps/go-pmtiles@v1.31.0
  "$tmp/go-pmtiles" --help >/dev/null
  sudo install -m 0755 "$tmp/go-pmtiles" /usr/local/bin/pmtiles
fi

PYTHONPATH="$(dirname "$0")/../src" python3 -c 'from theaxiom.map_conversion import validate_tools; validate_tools()'
echo "GIS conversion tools work on $(uname -m)."
