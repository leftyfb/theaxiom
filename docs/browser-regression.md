# Browser-driven regression testing

`tests/ci_test_browser.py` runs a real Chromium browser against The Axiom's
actual local HTTP handler. It uses an ephemeral source catalog and administrator
credential file created inside a temporary directory, and binds to an assigned
127.0.0.1 port. It does **not** connect to the production host, touch NFS archives,
start downloads, publish sources, or use production credentials.

## Continuous integration

The `Application CI` workflow runs this check after the existing Python,
Kiwix, and Nginx tests. It installs Playwright, Chromium, and the pinned PDF.js distribution and exercises
1366×900 desktop, 390×844 mobile and 320×640 narrow viewports for the administrator suite,
and 1366×900, 768×1024, 390×844, and 320×640 reader viewports. A failed run uploads
screenshots and uncaught JavaScript errors as the
`browser-regression-failures` workflow artifact.

Current browser scenarios:

In addition, `tests/ci_test_readers_browser.py` runs with a pinned CI-local PDF.js
renderer. It generates a two-page searchable PDF with real PDF cross-reference
objects and a two-chapter EPUB ZIP package, writes those artifacts only to an
ephemeral, mounted test-storage directory and publishes them in a disposable
catalog. Four Chromium viewport sizes navigate the real reader HTTP routes.
These checks also use the real browser upload flow to import and remove
additional synthetic PDF and EPUB sources, exercise PDF highlights/print
preparation/download, EPUB keyboard and skip-link focus activation, PDF search focus
restoration and no-match recovery, and verify unpublished reader
URLs return 403. Bulk publish/unpublish/remove and tag/collection membership operations use
additional disposable catalog records only. Bulk publication tests also verify
real PDF/EPUB reader and download HTTP routes become forbidden on unpublish
and reachable again after republishing, with no live content involved. These checks never contact production, download source
material, or mutate operator publication state.

- Public homepage and search navigation
- Administrator sign-in boundary, incorrect password and valid login
- Administrator guide modal and expandable filter panel
- Creating, finding, editing and saving an isolated catalog source
- Filter behavior with matching and non-matching source names
- Source bulk-selection toggle behavior, without carrying out a bulk action
- Groupings and Settings navigation
- Horizontal overflow checks on public home/search and admin pages at all three administrator viewport widths
- Login failure isolation, cross-browser session isolation, multi-tab logout revocation, and session invalidation
- A rolled-back source shows the Automatic or Scheduled policy, next eligibility or pause status, and current update evidence without an extra authorization button or hold message.
- Uncaught browser JavaScript errors

These are **behavioral regression checks**, not screenshot-golden tests.
Intentional visual redesigns need not invalidate tests unless controls break,
disappear, overflow or become inaccessible.

## Running locally

On a development machine (never on the production instance):

```sh
python -m pip install -e '.[dev]'
python -m pip install 'playwright>=1.50,<2'
python -m playwright install chromium
python tests/ci_test_browser.py
# Reader journey additionally needs pdfjs-dist@6.5.438 locally.
npm install --no-save --prefix /tmp/axiom-pdfjs pdfjs-dist@6.5.438
AXIOM_TEST_PDFJS_ROOT=/tmp/axiom-pdfjs/node_modules/pdfjs-dist \
  python tests/ci_test_readers_browser.py
```

Playwright downloads its own test browser; it does not download ZIM or document
archives. The test harness starts and closes its own loopback-only server.

## Boundaries and expansion

The isolated Kiwix smoke test also starts actual kiwix-serve with a synthetic
two-article ZIM. Desktop and mobile Chromium navigate the generated article
link, open a native search result page and return using browser history; its
native search endpoint is also probed independently for server failures. The test also verifies Kiwix library reload
after synthetic publication changes. No installed production ZIM is inspected.

Chromium browser tests complement (do not replace) the independent real Nginx
publication/authentication tests, Kiwix fixture smoke test, and application
unit tests. They currently do not test production-specific Tailscale routing,
1Password browser integration, accessibility with a screen reader, actual
network interruptions, large downloads, or the operating-system print dialog.
The synthetic reader fixtures verify the print preparation path using a
browser-intercepted print call, but do not physically print. Screen-reader
accessibility and all keyboard/focus journeys remain incomplete.

Next browser coverage should use isolated small PDF, EPUB and ZIM fixtures to
exercise reader navigation and search, source publication controls and role
boundaries, grouping assignment and bulk actions, responsive layout at more
breakpoints, keyboard-only operation and accessibility audits. Never use live
Wikipedia or Ready.gov archives to generate browser test conditions.

## Closed-issue regression coverage audit (2026-11-21)

Reviewed **all 35 closed issues** as of this audit. "Partial" means a related
behavior has browser coverage, not that every acceptance criterion is proven.
"Unit/CI" means the behavior is covered by existing non-browser tests. This
matrix must not be mistaken for owner acceptance or a live production test.

| Closed issues | Regression contract | Current verification |
| --- | --- | --- |
| #1, #65, #82, #85 | Compact, initially collapsed source cards; contextual actions; avoid obsolete technical verification labels | Partial browser: source summary expand/edit and mobile overflow; template unit assertions |
| #3, #68 | Add, edit, validate, cancel, remove source profiles and persist across reloads | Browser: create, edit, metadata auto-populate, cancel, confirm/dismiss remove, persistence and mobile layout |
| #6 | Public library displays only eligible verified and published content | Unit/CI: publication gate; partial browser: public navigation |
| #13, #67 | Eight-character password policy, branded login/favicon, session logout | Unit/CI for password policy and icons; browser for login, incorrect password, logout; external 1Password remains owner-only |
| #15 | Separate Sources, Groupings and Settings routes with correct scripts | Browser navigation and page errors; template assertions prohibit Settings script on Groupings |
| #16, #44, #90–92, #97 | Shared Kiwix, UUID book identity, reader navigation/back, native search | Real isolated Kiwix CI fixture and native search/OPDS tests; desktop/mobile Chromium article links and browser-back verified; native search UI and article/back navigation covered by Chromium |
| #45 | Public homepage compact mobile layout, no overflow, navigable Getting Started | Partial browser: public home/search; further responsive tests needed |
| #69 | Discoverable offline content source guide | Browser modal open/dismiss and static template tests |
| #70, #75, #77 | PDF/EPUB URLs, local upload, metadata and language, reader navigation | Browser: real isolated PDF/EPUB fixture uploads, reload persistence and source removal, two-chapter EPUB reader/download |
| #71, #76, #78 | Group management, selection/bulk safety, publication independent filters, sorting, automatic unpublish | Browser: create/rename/delete grouping, filter/reset/ordering, mixed eligibility, source removal; eligible bulk publish/unpublish/remove with small fixtures (CI passed); browser grouping add/remove/replace with preserved collection memberships (CI verified) |
| #73 | Correct Bug-In Guide authorship/source choice | Catalog metadata/source unit validation; no live download |
| #74, #80, #81, #84 | Embedded PDF.js controls, search/matches, mobile toolbar | Unit/DOM tests; browser with two-page searchable PDF, highlights, match counts, navigation, zoom, thumbnails, print preparation and download (CI passed) |
| #83 | EPUB chapters, TOC, text size, keyboard navigation, return to library | Unit tests; browser with two-chapter EPUB, TOC, text sizing, keyboard activation, download, and library return (CI passed) |
| #86 | Pause/resume/cancel source-scoped ZIM download | Unit/CI state-machine tests; browser transport simulation with small disposable ZIM pending |
| #89 | LAN and Tailscale Host syntax, login and publication isolation | Unit/CI Host validation and real Nginx auth smoke; network-path test remains deployment-specific |
| #96 | User-accepted mobile checklist | Retain historical owner acceptance; never auto-check or alter its completed boxes |

The browser suite is a **regression layer**: it tests observable controls, navigation,
accessibility basics and safety boundaries, while non-browser tests verify file
integrity and acquisition state machines. No regression run should manufacture a
failed production download, recheck the installed Wikipedia/Ready.gov archives,
or rely on the owner's external password manager.

## Baseline regression suite: completion criteria

The initial browser-regression expansion is **feature-complete as a baseline**.
It is not a promise that every edge case, external password-manager behavior,
real deployment network path, or production-scale archive has been tested.
The full pytest, browser, Kiwix, and deployment configuration checks remain
mandatory on each push. Tests for newly fixed bugs and newly implemented
features should be added with their product changes, rather than launching
another open-ended test-only campaign.

Known exclusions are tracked explicitly: production-only download recovery,
external 1Password integration, real OS print dialogs, full screen-reader
audits, and production-scale Wikipedia/Ready.gov archives. Those must not
be simulated by mutating production. The isolated fixture suite already
covers core source CRUD, upload, grouping, publication and bulk actions,
responsive navigation, PDF/EPUB readers, and native Kiwix integration.

**Exit gate:** the final baseline commit must pass the complete GitHub Actions
suite. If it fails, fix that regression before declaring the baseline verified.
Once green, return to the open P0/P1 product backlog; further test-only work
requires a specific bug, feature, or demonstrated coverage gap.

## Additional verified regression batches (2026-11-21)

- Real synthetic ZIM publication checks verify that a newly published book's article opens in Chromium and a retired article URL is denied. Full CI passed for `e7558bd`.
- Real PDF/EPUB readers exercise first/last page boundaries, direct chapter reload and text-size persistence, search reopening after clearing stale highlights, toolbar recovery following thumbnail toggles, and keyboard focus on the page input. Full CI passed through `bfc7fad` (run 44970372764).
- The admin browser checks storage-status JSON rather than tolerating an uncaught server exception; a Python import-shadowing bug in that endpoint was corrected and covered by the full suite.
- Repeated keyboard open/Escape dismissal of the source guide and visible filter controls are tested at the existing desktop/tablet/mobile/narrow viewports.
- Direct PDF page-number editing was subsequently exercised after a clean reader reload in commit `3c96abb` (CI run 44971692331 passed).
