# Branding and deployment identity

The display name is defined by PRODUCT_NAME in src/theaxiom/admin_api.py and supplied to the runtime Jinja environment. The default remains The Axiom. This is a code-level branding setting, not a runtime operator rename feature.

Do not change the following identifiers when changing display text:

- Python package theaxiom, distribution the-axiom, repository and CLI/module invocation.
- THEAXIOM_* environment variables and XDG theaxiom configuration/state directories.
- Existing systemd units, service user/group, installation paths, Nginx configuration and backend ports.
- HTTP routes, authentication realm, CSRF metadata, session cookies and browser storage keys.
- Source IDs, installed archive paths, acquisition records, publication state and credentials.

A future deployment-identity migration requires a separately approved name and an inventory of actual installed units, paths, permissions, proxy configuration and state. First test a clean install and an upgrade on disposable fixtures. Back up configuration and state, quiesce acquisitions, prevent duplicate workers, preserve ownership and mounts, and verify authentication, offline readers, search and publication after migration. Retain the previous configuration and service definitions for rollback; do not move or redownload content merely to rename the application. Do not execute this migration on Vancouver without explicit authorization.

Static assets, upstream reader branding, documentation and repository identity are outside the initial runtime template change and must be audited before an actual rename.
