# Structured-data sources

The generic JSON and CSV adapter uses the existing managed archive acquisition,
checksum, resumable HTTP transport, staged replacement, rollback, storage and
publication lifecycle. It does not generate source-specific code or bundle
publisher data.

Add a source in Admin → Sources, select JSON data or CSV data, and enter the
direct HTTPS URL, provenance, edition and appropriate rights note. A publisher
SHA-256 or expected size can be pinned when available. Download and publish
are separate operations. A locally calculated digest identifies the acquired
bytes but is not a publisher signature.

JSON expects an array of objects at the top level, or at the configured
dot-separated record path. CSV expects UTF-8 comma-separated text with a unique
header row. Columns can be selected in display order with a comma-separated
list. JSON nested scalar columns may use dot-separated paths. If omitted, the
adapter discovers top-level scalar fields or CSV headers. A record title field
is optional. Only displayed scalar fields are searchable. Nested objects and
arrays are not executed, fetched, or rendered as HTML.

For ordinary JSON and unindexed CSV snapshots the adapter is bounded to
16 MiB, 50,000 records, 48 displayed columns, one million displayed cells
and 4,096 characters per cell. An explicitly configured indexed CSV profile
instead streams plain, gzip-compressed or ZIP-contained CSV/TSV into a private
SQLite index, with archive SHA-256 and projection digest binding. It supports
bounded pages, local record links and declarative ZIP relationships/dictionary
joins without extracting archive contents. Limits include 8 GiB compressed,
64 GiB expanded, 50 million source records and 64 GiB of derived index;
storage reserve and cancellation checks apply. ZIP entry basenames are accepted
only if they uniquely identify a safe non-encrypted member, including within
a publisher's dated enclosing directory. No publisher data is bundled.
Indexed mode never reuses an index for a changed archive or projection.
The reader renders escaped plain text in responsive cards or a scrollable table,
with local search, 20-record pages, source attribution, and digest-bound record
links; global search uses the same records and respects publication and search
opt-out. No browser network access to upstream data is needed. Record links to
a replaced dataset stop resolving rather than pointing to unrelated records.

Update discovery is manual or guarded metadata-only HEAD for HTTPS sources. To prepare a replacement, edit the
candidate URL or pin an independently verified changed SHA-256/size and use
the existing staged replacement controls. Resume requires a stable publisher
validator, and rollback retains the previous verified snapshot. HEAD discovery reports only unchanged/changed publisher representation when an exact-URL strong ETag was recorded during the verified acquisition. An ETag change alone cannot authorize a transfer. Unattended updates also require an explicit policy, a verified matching installation and current evidence with an exact size. A source with an unchanged URL and no changed pin is not
automatically treated as a new edition.

Optional numeric range labels use a JSON array `["field","label",[[0,10,"Low"],[10,20,"Medium"]]]`.
Intervals are ordered, nonoverlapping, lower-inclusive and upper-exclusive.
The source field must be an explicitly displayed column. Unmatched values
produce an empty label; the derived column is searchable and rendered as text.

HearHam is a preconfigured opt-in source using the publisher's live JSON API.
On 2026-11-27 the export contained 24,813 records (10,308,065 bytes; SHA-256
`135828c4deb505cecb311272e325b51c4c140a6d24d088b812f711b3c4025d5c`).
The default deliberately does not pin that mutable snapshot. The source
includes nominal band labels based on frequency in Hz; these do not establish
local transmission authorization. The endpoint did not advertise a strong ETag. An administrator may explicitly select bounded content comparison and Notify for this small export. See the publisher's
[application-use permission](https://hearham.com/repeaters) and
[terms](https://hearham.com/terms). No dataset is bundled or downloaded
automatically.


## Food data reference profiles (issue #42)

The two opt-in defaults have separate attribution and indexes. OFF is configured with notify-only HEAD checks (once an installed archive has a strong capture-time ETag); USDA has manual release review because its dated ZIP requires an independently verified new URL and checksum:

* Open Food Facts — reduced English `en.openfoodfacts.org.products.csv.gz`,
  a mutable gzip-compressed tab-separated export. The profile projects
  product code, name, brand, ingredients and categories, without images.
  The source and contributors require ODbL 1.0 and Database Contents License
  attribution and any applicable database share-alike obligations.
* USDA FoodData Central — official October 29, 2026 full CSV ZIP, published as
  version 16.0 (publisher lists 463 MB compressed, 3.1 GB expanded). The
  primary `food.csv` rows link to `food_nutrient.csv` and `nutrient.csv`
  through generic bounded relationships. A unique dated ZIP top-directory
  is supported without hardcoding its name. USDA data is generally public
  domain; acknowledge USDA and respect third-party content notices.

The initial source profiles deliberately do not pin a guessed byte count
or SHA-256. Installation computes a content SHA-256 and validates the schema;
independent publisher authenticity requires an authoritative published
checksum or equivalent. Archive header names, current OFF export recency,
USDA member layout, and source response validators must be checked against
actual publisher bytes at acquisition; the included synthetic fixtures
exercise the declared schemas but are not a substitute for live verification.
The defaults authorize no automatic acquisition, publication, image download, or claims of food
safety/medical fitness are made. A food composition reference is not
validated food-safety or food-preservation guidance.

### Bounded structured content comparison

For small verified CSV/JSON archives, explicitly select Compare content and an enabled policy. Each check may transfer up to 16 MiB from the exact configured HTTPS URL, with a 30-second transport deadline and the existing per-source worker deadline. It streams a SHA-256 digest without saving the publisher response or modifying the installed archive. A differing digest indicates changed representation, not independently verified newer data. Larger installed archives, disabled policies and mismatched endpoints are rejected before transfer. HEAD and endpoint tests remain metadata-only.

### Reviewing mutable snapshot updates

A changed bounded digest, or a changed strong ETag accompanied by an exact supported size, offers an explicit Download update action. The staged archive is checked against that digest or conditional GET validator, verified and indexed by the existing structured adapter before publication. The serving snapshot stays searchable throughout preparation. The atomic switch preserves publication intent and retains the previous verified snapshot for rollback. A changed file can contain older data. Use Notify only when release order matters.

In Updates, choose Edit update policy for an installed dataset. Disabled stops periodic checks. Notify only leaves download and publication to the operator. Automatic and Scheduled opt into verification and activation of changed snapshots at the exact installed URL. Scheduled requires fresh evidence within the server-local window and can check independently of the global cadence. Work started inside the window may finish after it closes. Global pause blocks new unattended checks and starts. No policy changes on upgrade.

HEAD requires a strong acquisition validator, a different strong publisher ETag and an exact supported length. Compare content requires the bounded SHA-256 check above. Neither method discovers a different release URL. A dated archive with manual discovery still requires release review. Missing or mismatched installation, import settings or pins prevent unattended transfer. The queue reserves space, retries transient transfers and records a durable attempt per representation. Failed or cancelled attempts and explicit rollbacks require operator review before trying that representation again.


### Index performance benchmark

The opt-in synthetic benchmark compares the unchanged production baseline
(500 rows, 32 MiB cache) with larger batches and cache sizes in isolated
processes. Run on a disposable scratch directory with adequate free space:
```sh
PYTHONPATH=src python3 scripts/benchmark_structured_index.py --directory /path/to/scratch --rows 100000 --repeats 2
```
Use a separate scratch directory on each storage type to compare local and
network storage; never point it at live index files. Each build reports wall
time, CPU seconds, peak RSS (Linux KiB), index size, throughput, and a query
sample signature; SQLite quick_check and equal sample results are mandatory.
Runs use deterministic synthetic product-like rows, not publisher archives.
Results are not evidence of production NFS throughput or complete search
equivalence. Production defaults are unchanged pending measurements.


The first benchmark (run 48791954163) measured 13,243 rows/s at the existing
500-row / 32 MiB baseline. Increasing batch size or cache changed throughput
by less than 1% except the combined configuration, which was slower. Keep
those defaults. The next experiment compares 4, 8, 16 and 32 KiB SQLite page
sizes at the existing batch and cache sizes. The production page size remains
4 KiB. Index progress reports distinct preparation, rows, relationships,
finalization, syncing and promotion phases; no guessed row total or ETA.


### Equivalent structured replacements

Queued indexed CSV updates with unchanged exact origin and import projection
may compare complete expanded plain/gzip content before building a search index.
The installed compressed archive is independently hashed and its existing index
must have the exact archive/projection binding. When expanded byte identity
matches, a durable no-op candidate record binds the reviewed representation to
the original serving archive; the queue restores the original catalog pins and
removes only the matching staged inode. Later discovery recognizes that verified
representation without changing the original acquisition ETag. A new or changed
representation still requires verification. Expanded ZIP comparisons
are not yet supported.


### Managed writer timing breakdown

Successful new index builds emit one `structured_index_timing` journal record
with counts, index bytes, elapsed seconds for decoding/projection, records and
FTS insertion, finalization, sync and retention, plus mount and capacity-check
counts and elapsed time. The latter are subsets of the progress and total times;
do not add overlapping fields. No publisher data or paths are logged. Reused
indexes are not new builds. Existing storage guard frequency and index budgets
remain unchanged.

Use `--profile --rows 500000 --repeats 2` with the benchmark command above to
compare direct versus managed index preparation on the same deterministic input
and filesystem, reversing run order. The managed test performs real mount and
free-space checks at the existing batch cadence on its private scratch directory;
it does not read production configuration, invoke the live worker, or access the
published library. Both modes retain search signature and integrity checks.
Scratch needs at least 2 GiB above a 256 MiB reserve. The reported CPU, wall and
phase measurements distinguish parsing, FTS writes, sync and storage checks;
repeat on the same hardware with a dedicated network-storage scratch directory
before attributing production latency to NFS. No production tuning is enabled.


### FTS storage-layout experiment

The 500k-row local baseline (run 48833738471) spent ~62% of managed build
time in FTS insertion. `--fts --rows 500000 --repeats 2` compares stored
trigram FTS against a contentless trigram table in disposable direct builds.
The contentless experiment retains full trigram detail and reconstructs the
exact casefolded newline-joined projection from the existing record JSON for
literal filtering. Short queries scan records instead of the FTS content
copy. Compare build time, peak RSS, index bytes, integrity, sampled signatures
and per-query latency (including absent short queries); a smaller index alone
is not enough to justify changing the default. Production writer remains
stored-layout; no migration/rebuild or existing-index filename changes.


### Paired local disk / NFS experiment

The contentless FTS experiment (48840240034) reduced size 24.5% but improved
build throughput only 2.5% and made an absent short-query workload 9.6x slower.
Keep stored FTS. Compare managed direct NFS writes against a managed local
build followed by a verified, fsynced copy on the same host. Both read the
same synthetic archive from NFS, use existing index settings and guard
cadence, and validate the final target binding, quick_check and query results.
The copy time includes an independent SHA-256 readback. Use only dedicated
existing scratch parents, never live content directories:

```sh
PYTHONPATH=src python3 scripts/benchmark_structured_index.py --compare-storage --local-directory /path/to/local-scratch --network-directory /path/to/nfs-scratch --rows 100000 --repeats 2
```

Refuse same-filesystem comparisons, symlink scratch parents and read-only
mounts. Limit builds to 512 MiB and preserve a 256 MiB scratch reserve.
Only unique private temporary children are written; clean up on normal
completion or handled failure. Hard NFS hangs and abrupt termination can
leave temporary children, so run only under an approved bounded execution
procedure. No production storage settings or archive ledgers are modified.
This is experimental tooling, not an enabled alternate publication path.
