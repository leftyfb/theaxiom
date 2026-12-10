# Food preservation source review (#25)

Reviewed 2026-12-01. Operator selected all twelve proposed documents, including all eight USDA canning PDFs and four supplemental PDFs. Require successful exact-SHA CI, documented rights and size preflight, and guarded deployment. The application ships metadata and existing local identification artwork only, not the publications. No new adapter or publisher-specific code is necessary. Use the generic PDF acquisition (16 MiB per document), verification, local PDF.js reader, publication gates, document index and search. The existing Guide 1 ID and pin are retained. New entries are additive through the existing generic seed manifest version, with no new migration logic.

## Proposed packages

| Source | Edition / pages | Size evidence |
| --- | --- | --- |
| [Introduction](https://nchfp.uga.edu/papers/guide/INTRO_HomeCanrev0715.pdf) | 2015 / 12 | 467 KB (publisher rounded) |
| [Guide 1](https://nchfp.uga.edu/papers/guide/GUIDE01_HomeCan_rev0715.pdf) | 2015 / 40 | 3,794,234 bytes (existing repository pin, not remeasured) |
| [USDA — Canning Fruit and Fruit Products](https://nchfp.uga.edu/papers/guide/GUIDE02_HomeCan_rev0715.pdf) | 2015 / 32 | 1 MB (publisher rounded) |
| [USDA — Canning Tomatoes and Tomato Products](https://nchfp.uga.edu/papers/guide/GUIDE03_HomeCan_rev0715.pdf) | 2015 / 26 | 1 MB (publisher rounded) |
| [USDA — Canning Vegetables and Vegetable Products](https://nchfp.uga.edu/papers/guide/GUIDE04_HomeCan_rev0715.pdf) | 2015 / 22 | 2 MB (publisher rounded) |
| [USDA — Canning Poultry, Red Meats and Seafood](https://nchfp.uga.edu/papers/guide/GUIDE05_HomeCan_rev0715.pdf) | 2015 / 16 | 1 MB (publisher rounded) |
| [USDA — Fermented Foods and Pickled Vegetables](https://nchfp.uga.edu/papers/guide/GUIDE06_HomeCan_rev0715.pdf) | 2015 / 36 | 3 MB (publisher rounded) |
| [USDA — Canning Jams and Jellies](https://nchfp.uga.edu/papers/guide/GUIDE07_HomeCan_rev0715.pdf) | 2015 / 13 | 1 MB (publisher rounded) |
| [Freezing](https://newt.fcs.uga.edu/nchfp/putitup/Method%204%20-%20Freezing%202015rev.pdf) | 2015 / 30 | Unknown |
| [Drying](https://newt.fcs.uga.edu/nchfp/putitup/Method%205%20-%20Drying%202015rev.pdf) | 2015 / 26 | Unknown |
| [Cold Food Storage](https://www.foodsafety.gov/print/pdf/node/15) | page reviewed 2023-09-19 / 3 | Unknown |
| [Food Safety During Power Outage](https://www.foodsafety.gov/print/pdf/node/16) | page reviewed 2024-08-08 / 4 | Unknown |

The USDA [official index](https://nchfp.uga.edu/resources/entry/about-the-usda-guide-to-home-canning-2015-revision) identifies all eight PDFs as one edition; recommend selecting them together. Publisher-rounded chapter sizes are informational, not exact verification pins. The existing Guide 1 digest is 60d1e1a74a9fe61c19e6f5312a76d291905a8ca51b28d0def04c677294416d86. No independent publisher digest was found for new files. HTTP metadata HEAD could not be checked from the development session (DNS resolution unavailable); exact sizes, content types, validators, transport and hashes remain acquisition preflight prerequisites. Do not present an observed hash as a publisher-authenticated checksum. After approval, compute size and SHA-256 on acquisition, verify format and preserve original bytes; compare publisher metadata if available. Check each unknown size against the 16 MiB cap before download.

## Rights and limitations

- USDA [NAL attribution](https://www.nal.usda.gov/exhibits/ipd/canning/items/show/101) identifies USDA as creator of the 2015 bulletin. The introduction includes university contributor acknowledgments. [NAL copyright guidance](https://www.nal.usda.gov/research-tools/food-safety-research-projects/national-center-home-food-processing-and-preservation) and [US government copyright guidance](https://www.usa.gov/government-copyright) distinguish government works from third-party material. Preserve the whole document, acknowledgment, notices and any third-party restrictions. No broad rights clearance for individual third-party contributions.
- [NCHFP curriculum](https://newt.fcs.uga.edu/nchfp/putitup/) expressly permits not-for-profit personal/educational copying with attribution requirements. These two modules are youth/educational lessons, not exhaustive freezing/drying guides. Keep author and institutional credit. Do not treat this as a general commercial redistribution license.
- FoodSafety.gov [cold storage](https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts) and [outage](https://www.foodsafety.gov/food-safety-charts/food-safety-during-power-outage) are official federal guidance; preserve attribution and notices. The query-free print exports were inspected and include the complete tables, though the layout differs from the specifically formatted query-string links. The existing transport deliberately rejects queries; no security exception is needed. No separately stated document-specific license found; confirm any non-federal content rights prior to sharing. Manual review of dynamically generated charts avoids treating rendering changes as editions.
- CDC [Eat Safe Food After a Power Outage](https://www.cdc.gov/food-safety/communication-resources/eat-safe-food-after-a-power-outage.html) is a 2 MB one-page infographic dated 2024-03-21; not selected because the more detailed FoodSafety.gov charts cover the topic. FDA [food and water safety](https://www.fda.gov/food/buy-store-serve-safe-food/food-and-water-safety-during-power-outages-and-floods) also covers flooding; optional separate scope, not selected to avoid overlapping guidance.
- NCHFP's comprehensive website includes further freezing, drying, storage and safety material; the full-site archive, commercial books, comprehensive pantry/shelf-stable storage and extensive meat/vegetable drying remain gaps. No official full-site archive or blanket commercial reuse permission was verified. Do not scrape, convert or add a service without a separate decision.
- Fixed edition PDFs use generic notify-only HEAD checks when a strong acquisition-time ETag is available; compare official edition listings manually for changed URLs. No release cadence guaranteed. No automatic replacement of safety advice. Dynamic chart entries use manual checks.

## Search and acceptance (#46)

The generic document index extracts local text by PDF page, supports title/description and page-level text results, and links to the published reader with a page fragment. Reader preserves recipes, warnings, illustrations and tables as authored; search snippets are not standalone safety instructions and table extraction can lose column alignment. No OCR; image-only pages are not full-text searchable. See tests for synthetic offline fixtures (no actual safety recipe instructions). After approval validate the actual files by querying representative methods, recipe titles and warnings, following page links, verifying full tables and images offline, and verifying exclusion after unpublish. Keep #25 open.

## Update policy follow-up (#260)

The two 2015 Put It Up! Freezing and Drying modules default to disabled update discovery. Production metadata requests repeatedly timed out; the newer curriculum requires access through the official educator page, and a reliable public automated edition feed was not established. Retain the installed documents and manually review authorized newer editions. The versioned catalog policy change affects only matching legacy records with the previous notify policy; other settings and installed identity remain intact. USDA canning guides retain their existing policies.
