# Offline topography and USGS trails: source and conversion record

Issue #258 tracks the integration. This document records the selected official
upstreams and the current conversion tool; the application does **not yet**
download, publish or display either overlay.

## Source selection

| Overlay | Official downloadable product | Region | Input | Updates |
| --- | --- | --- | --- | --- |
| Trails | USGS National Transportation Dataset, including National Digital Trails | State or national | Shapefile, FileGDB or GeoPackage archive | Compare individual product timestamps/identifiers through the TNM Access products API; USGS integrates contributors on varying schedules |
| Contours | USGS 3DEP 1:24,000 scale contour product | 1×1 degree tile | Shapefile or FileGDB | Compare individual product timestamps/identifiers through the TNM Access products API |

Start from the [USGS Trails access guide](https://www.usgs.gov/national-digital-trails/how-access-or-view-usgs-trails-dataset-0), [USGS elevation formats](https://www.usgs.gov/faqs/what-types-elevation-datasets-are-available-what-formats-do-they-come-and-where-can-i-download), and the [TNM Access API](https://tnmaccess.nationalmap.gov/api/v1/). Choose a concrete product through its metadata, not by guessing a staged URL. Both products are USGS public domain data; retain the product metadata and credit USGS and its contributing agencies. Trails are an aggregated data set, so a missing segment does not establish that no trail exists. Neither trail geometry nor contours establishes current public access, safety or navigability. The source release and product timestamp should be shown separately from the downloaded date.

Do not estimate regional storage from the nationwide OSM archive. Query product sizes through TNM Access and record each original archive and converted PMTiles size before displaying a storage estimate. Reserve space for original download, conversion intermediates, current published overlay, replacement candidate and rollback. A state Transportation package includes roads and other features; extract only the selected trails feature class. Contour packages require multiple tiles for most regions. A single state footprint cannot be assumed to map to a single contour product.

## Conversion checkpoint

`scripts/build_map_overlay.py` accepts a local GIS file or geodatabase and an
explicit input feature class. It runs GDAL `ogr2ogr` to stream WGS84 GeoJSONSeq
into `tippecanoe`, converts MBTiles with the `pmtiles` CLI, checks the PMTiles
envelope, and writes a SHA-256 manifest containing the input, output layer and
provenance. Example, after verifying the downloaded input independently:

```sh
PYTHONPATH=src python3 scripts/build_map_overlay.py extracted.gdb trails.pmtiles \
  --input-layer TRAIL --output-layer trails \
  --provenance 'USGS TNM product URL and release timestamp'
```

The input feature class varies with the product. Inspect `ogrinfo` output
before conversion. The script never downloads a product, adds a basemap or
publishes an archive. The converter currently uses automatic zoom selection and
`--drop-densest-as-needed`; inspect output geometry and feature coverage before
use for navigation. Named trails and trailheads require separate verified
feature class mapping and an offline search index. The current PMTiles reader
expects Protomaps v4 basemap schema; an overlay cannot simply replace its map
URL. A separately authenticated, publication-gated overlay route and style
layers must be added before exposing converted archives to readers.
