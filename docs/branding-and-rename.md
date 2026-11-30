# Display branding and deployment identity

Issue [#14](https://github.com/leftyfb/theaxiom/issues/14). The current name is
provisional. This change does not select a replacement or rename a service,
package, account, host, URL or data directory.

## Boundaries and inventory

The runtime HTML pages import the display name from
`templates/branding.html.j2`. Change that template to change the visible name
in the public library, search, administration, login, and document, EPUB,
PDF, map, structured-data and Morse readers. The static fallback
`deploy/www/index.html`, logos/favicon artwork, historic documentation and
legal attribution remain explicit review items for a future rebrand. The
legacy Kiwix POC homepage has its own descriptive title; do not rewrite
third-party titles or publisher metadata.

Treat these identifiers as compatibility contracts, not display strings:

| Area | Current identifiers and reference locations |
| --- | --- |
| Repository / package | `leftyfb/theaxiom`, project distribution `the-axiom` in `pyproject.toml` and `uv.lock`, Python module `src/theaxiom` and imports |
| CLI and jobs | `python -m theaxiom.admin_api`, `theaxiom.admin_security`, scheduler, catalog, runtime and POC module/script entrypoints |
| Environment | `THEAXIOM_*` in `deploy/server.env.example`, application modules and deployment files; `AXIOM_*` for browser tests and Kolibri native runtime |
| Units and account | `theaxiom.service`, `theaxiom-update-check.service` and timer, `kiwix.service`, `kolibri.service`; existing `theaxiom` account and UID/GID |
| Installation and configuration | `/opt/theaxiom/app`, its virtual environment, `/etc/theaxiom/server.env`, `/var/lib/theaxiom` and XDG defaults in application modules |
| Storage and readers | Configured storage mount/root, library and staging directories, Kiwix manifest and `/run/theaxiom-kiwix`, native Kolibri home under private state and optional `/opt/kolibri` installation |
| Nginx and TLS | `deploy/nginx/theaxiom.conf`, backend snippets under `deploy/nginx` and `templates`, existing local TLS include and CA URL; loopback backend ports and reader proxy routes |
| Authentication | `theaxiom_session` cookie, `X-Axiom-CSRF` header, Basic realm, existing credential file; matching backend and Nginx cookie forwarding |
| URLs and client state | Preserve public library, admin, API, source IDs, reader links and browser storage keys; audit Kolibri alternate origins and local CA download URL |
| CI/deployment | `.github/workflows`, self-hosted `axiom-ci` runner labels, coordination repository, deployment scripts and exact-SHA health/rollback checks; audit external deployment configuration separately |
| Documentation and tests | README, deploy README, architecture and dependency inventories, acceptance register, fixtures, browser and Nginx tests, LICENSE/NOTICE and historic evidence |

Before any actual rename, refresh this inventory from the target revision:
```sh
git grep -inE 'the[ _-]?axiom|axiom[_-]|AXIOM_' -- ':!templates/map-assets'
git ls-files | grep -i axiom
```
Inspect external coordination/deployment tooling and host configuration
separately; this application repository is not the authoritative inventory
of live hosts. Do not capture secrets or print credential contents.

## Controlled upgrade and rollback plan

1. Obtain the owner's choice and explicit approval for scope. Prefer changing
   display branding and assets only; keeping stable technical identifiers
   avoids any data migration. Decide separately whether to rename package,
   units, paths or URLs. Record the exact old/new mapping.
2. Inventory actual installation paths, enabled units and timers, runtime
   jobs, mount identity, UID/GID, TLS configuration, and current deployed
   revision. Take consistent protected backups of private state/configuration
   and deployment definitions. Record non-secret source IDs, publication
   state, installed archive identities and update/acquisition history.
3. Test an ordinary fresh install and an upgrade from a representative
   existing installation. If technical identifiers must change, implement
   explicit compatibility aliases or a versioned, idempotent migration;
   reuse existing credential hashes and data instead of initializing new
   state. Preserve the existing content mount and ownership; avoid copying
   archives or changing the NFS export.
4. For a migration that moves state, drain or pause jobs safely; stop the
   old scheduler/timer and backend before activating replacements. Verify
   no orphan acquisition process, duplicate timer, reader or listener.
   Preserve Kolibri database and content, Kiwix manifest, source catalog,
   storage settings, acquisition ledger, staged candidates, update history
   and publication records. Keep the existing TLS CA and private keys.
5. Preserve old links and API contracts with compatibility routing where
   needed. Validate Nginx before reload, including authentication forwarding,
   public/reader access and HTTPS. Verify existing credentials, source counts,
   archive checksums, publication, search, update checks and job recovery.
   An application restart can invalidate in-memory sessions; do not reset
   stored credentials to compensate.
6. Roll back on any mismatch: stop new workers and timers, restore the prior
   deployment configuration and exact revision, reverse any state migration
   without discarding writes, then enable only the old services. Recheck
   mounts, credentials, source history, routes and listener uniqueness.
   Document recovery for a partially applied migration and test it twice.

## Verification gates

The display-only refactor has fixture tests for unchanged defaults, escaped
alternate branding, and stable deployment contracts. Existing application,
browser and Nginx tests remain the normal CI gates. For an actual technical
rename add representative migration fixtures (credential record, source
catalog, storage configuration, installed and staged archives, job ledger,
update history and publication), interrupted migration and repeat execution
tests, and rollback comparisons. Run a fresh installation and migration/
rollback on an isolated test deployment before requesting production
authorization. These latter checks are not evidence of a completed rename;
no rename or production state migration is attempted by this refactor.
