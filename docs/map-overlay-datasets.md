# Offline topography and USGS trails: source and conversion record

Issue #258 tracks the integration. The map reader combines independently
published regional overlays with the existing OSM basemap. The OSM World
admin card manages the underlying packages; no geographic coordinates are
required in the normal selection flow.

On a fresh installation, run `scripts/install_map_conversion_tools.sh` on
the application host before acquiring GIS archives. It checks each existing
executable before installing anything, builds PMTiles for the host architecture
if needed, then validates ogr2ogr, tippecanoe and pmtiles. A compatible Go
toolchain is required if PMTiles is absent or incompatible. The application
also checks all three tools before starting each GIS acquisition and reports
which dependency failed. Do not copy an AMD64 executable to an ARM64 host.

## Source selection

| Overlay | Official downloadable product | Region | Input | Updates |
| --- | --- | --- | --- | --- |
| Trails | USGS National Transportation Dataset, including National Digital Trails | State or national | Shapefile, FileGDB or GeoPackage archive | Compare individual product timestamps/identifiers through the TNM Access products API; USGS integrates contributors on varying schedules |
| Contours | USGS 3DEP 1:24,000 scale contour product | 1×1 degree tile | Shapefile or FileGDB | Compare individual product timestamps/identifiers through the TNM Access products API |

Start from the [USGS Trails access guide](https://www.usgs.gov/national-digital-trails/how-access-or-view-usgs-trails-dataset-0), [USGS elevation formats](https://www.usgs.gov/faqs/what-types-elevation-datasets-are-available-what-formats-do-they-come-and-where-can-i-download), and the [TNM Access API](https://tnmaccess.nationalmap.gov/api/v1/). Choose a concrete product through its metadata, not by guessing a staged URL. Both products are USGS public domain data; retain the product metadata and credit USGS and its contributing agencies. Trails are an aggregated data set, so a missing segment does not establish that no trail exists. Neither trail geometry nor contours establishes current public access, safety or navigability. The source release and product timestamp should be shown separately from the downloaded date.

Do not estimate regional storage from the nationwide OSM archive. Query product sizes through TNM Access and record each original archive and converted PMTiles size before displaying a storage estimate. Reserve space for original download, conversion intermediates, current published overlay, replacement candidate and rollback. A state Transportation package includes roads and other features; extract only the selected trails feature class. Contour packages require multiple tiles for most regions. A single state footprint cannot be assumed to map to a single contour product.

As checked against the TNM Access products API on 2026-12-05, the Massachusetts
Transportation GeoPackage release dated 2026-02-12 is 140,362,383 bytes
(about 134 MiB compressed). A Boston E 1×1 degree contour FileGDB release
dated 2024-11-09 is 41,271,394 bytes (about 39 MiB compressed). These are
download sizes for one product each. They exclude conversion workspace,
additional contour tiles, the resulting PMTiles, and replacement/rollback
editions. The product URLs and release dates must be rechecked before an
acquisition because the staged filenames can stay the same across releases.
The Massachusetts Shapefile product reports 122,211,533 bytes through TNM
Access, while its official object returned 116,760,048 bytes and an HTTP ETag
when checked on 2026-12-05. Treat the API size as an estimate and compare the
actual transfer with the object's response metadata. A missing publisher
checksum still requires a measured local SHA-256 and stable ETag/length on
the downloaded bytes before conversion.

## Conversion checkpoint

`scripts/build_map_overlay.py` accepts a local GIS file or geodatabase and an
explicit input feature class. It runs GDAL `ogr2ogr` to stream WGS84 GeoJSONSeq
into `tippecanoe`, converts MBTiles with the `pmtiles` CLI, checks the PMTiles
envelope, and writes a SHA-256 manifest containing the input, output layer and
provenance. Example, after verifying the downloaded input independently:

```sh
PYTHONPATH=src python3 scripts/build_map_overlay.py TRAN_Massachusetts_State_Shape.zip trails.pmtiles \
  --input-layer Trans_TrailSegment --output-layer trails \
  --provenance 'USGS TNM product URL and release timestamp'
```

The input feature class varies with the product. Inspect `ogrinfo` output
before conversion. The script never downloads a product, adds a basemap or
publishes an archive. The converter currently uses automatic zoom selection and
fails if the tile limit is exceeded; inspect output geometry and feature coverage
before use for navigation. Never silently drop trail or contour features.
Named trails and trailheads require separate verified
feature class mapping and an offline search index. The current PMTiles reader
uses a Protomaps v4 basemap and accepts separate publication-gated PMTiles
overlays with declared vector layer names. Product archives still need
automatic conversion before those overlays can be published.

The checked Massachusetts Transportation Shapefile ZIP contains the
`Trans_TrailSegment` feature class under `Shape/`, with fields including
`name`, `maplabel`, `nationaltr`, `routetype`, `trailtype`, `trailsurfa`,
`seasonopen`, and source dates. The checked Boston E contour FileGDB ZIP
contains `Elev_Contour`, with `contourelevation`, `contourunits`, and
`contourinterval`. The Transportation extract did not contain a trailhead
point layer. Trailheads need a separately verified source rather than inferred
endpoints labeled as official trailheads.

## Required recurring acquisition path

The converter is an internal preparation stage, not a one-time operator task.
For each selected regional product, periodic and manual update discovery must
compare the official product identity and timestamp. On selection, the existing
candidate job must download and checksum the original archive, convert the
selected feature classes automatically, validate the resulting PMTiles and
record both original and converted hashes with product provenance. Only then
may the new overlay be marked ready for explicit publication. Conversion
failure or cancellation must retain the current published overlay and rollback
version. Each region must have its own selection, version and deletion state;
the library view should combine published regions without duplicating the OSM
basemap. Until that workflow exists, do not advertise a supported source or
deploy a manual-import workaround as an update solution.
