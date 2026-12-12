# Offline USGS trails

Issue #258 retains the USGS National Digital Trails overlay, OSM mapped paths and
cycleways, GPS location, and the shared PMTiles reader. Trail packages use the
USGS National Transportation Dataset products discovered through TNM Access.
The generic acquisition workflow verifies, stages, publishes, updates, rolls
back, and removes the packages.

In **Maps → Map overlays**, select one or more states under **USGS trails**.
Each selection looks up statewide coverage and estimates the download size.
New downloads prefer GeoPackage, then FileGDB, then Shapefile. Existing
coverage keeps its original package. If lookup fails, select the state again
to retry. Installed coverage remains manageable without catalog access.

**Check for updates** checks metadata for selected installed regions.
**Download updates** counts only confirmed changes with current evidence.
Review verified replacements and use **Publish** to activate them separately.

New contour downloads and contour display have been removed. Existing contour
catalog records remain available in Admin as ordinary source records so an
operator can inspect and remove any remaining downloads or converted artifacts.
No production files are deleted by code cleanup.

## Elevation alternatives under investigation

The preferred candidate for a later prototype is USGS 3DEP 1-arc-second (about
30 m) elevation data, rendered as hillshade from raster DEM tiles. USGS also
offers 1/3-arc-second (about 10 m) data. A prototype must measure the regional
source download, conversion peak storage, final offline archive size, conversion
CPU/time, and update behavior before this is added. No size estimate is
available yet. The existing vector contour pipeline and its 10 m contour
products are not used by the current trail overlay.

USGS 3DEP products are public domain. Retain product metadata and source
attribution. Elevation shading is terrain context, not a topographic map and
does not establish trail access, safety, or navigability.

## Trail conversion requirements

On a fresh installation, run `scripts/install_map_conversion_tools.sh` on the
application host. It validates architecture-compatible GDAL/OGR, tippecanoe,
and PMTiles executables before acquisition. Do not copy an AMD64 binary to an
ARM64 host.

`scripts/build_map_overlay.py` accepts a verified local GIS file and explicit
feature class, streams WGS84 GeoJSONSeq into tippecanoe, and creates a PMTiles
archive. It does not download or publish data. The USGS Massachusetts
Transportation product contains `Trans_TrailSegment`; preserve the source
release date, feature attributes, attribution, and coverage metadata.
