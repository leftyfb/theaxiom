# National Park Service offline maps

The starter scope uses individual, operator-selected PDFs from the National Park Service, without a special map adapter or network dependencies for viewing/searching installed content. The [NPS map catalog](https://www.nps.gov/subjects/gisandmapping/nps-maps.htm) lists over 1,000 maps; this is a bounded starting set, not a complete mirror. The [Harpers Ferry Center policy](https://www.nps.gov/subjects/hfc/map-information.htm) identifies its cartographic maps as public domain. Preserve original maps, attribution and embedded warnings; no NPS logo is bundled separately.

| Reference | Edition | Scope and size evidence |
| --- | --- | --- |
| [NPS — National Trails System Map](https://www.nps.gov/subjects/nationaltrailssystem/maps.htm) | September 2024 | Official screen-viewable map, one page; publisher lists 3 MB (rounded). |
| [NPS — Yellowstone and Grand Teton Maps](https://www.nps.gov/yell/planyourvisit/maps.htm) | July 2023 | Official printable two-page park map; exact byte count not supplied. |
| [NPS — Grand Canyon Area Map](https://www.nps.gov/grca/planyourvisit/maps.htm) | February 2015 | Official one-page area map; publisher lists 2.5 MB (rounded). |

All three direct PDFs were opened and visually checked from their official URLs. Exact raw byte counts and publisher digests were not available during research; do not mistake rounded sizes for pins. The generic bounded PDF acquisition computes local size and SHA-256, rejects content over 16 MiB or invalid PDF data, and requires verification before publication. No PDF is bundled, downloaded to production or automatically published. HEAD checks notify on changed validators; inspect revised content and rights before applying an update.

Default organization: Maps collection, Maps & Navigation category, Navigation, Offline maps, Travel and Public domain tags. Existing installations receive these memberships only when a new source is added to an existing default group. No old membership is changed and removed groups are not recreated.

The offline PDF reader provides zoom, page navigation and search of extractable text. Catalog metadata remains searchable even when a map is image-based (Grand Canyon area map); no OCR, geospatial positioning, routing, live closure/condition information or detailed backcountry navigation is promised. Maps are dated orientation references, not current safety or access advice. The Yellowstone map specifically warns against hiking/winter planning. More park-specific maps can use the same source workflow following per-item provenance/rights checks.

CI uses local generated PDF fixtures for catalog, reader and publication-gated search checks. Actual byte validation, acquisition and operator reading/search acceptance of the real maps remain separate.
