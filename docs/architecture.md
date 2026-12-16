# Architecture

## Scope

The Axiom is a standalone Python application and content-preparation toolkit for serving a curated offline reference library. This repository contains the application code, HTML/YAML templates, release and verification scripts, schemas, fixtures, and tests.

The repository contains standard Nginx, systemd and public web-root examples under `deploy/`. Keep host inventories and secrets outside the repository. Nginx is the standard frontend; the Python backend owns administrative authentication and dynamic API functionality.

## Runtime boundaries

- `src/theaxiom/`: importable Python application modules and command-line tools.
- `templates/`: application-rendered catalog, document, homepage, manifest, and acquisition-plan templates. Deployment examples are maintained under `deploy/`.
- `scripts/`: operator/developer utilities that operate on explicit paths and local HTTP endpoints.
- `fixtures/`: small deterministic content and captured POC artifacts used for offline tests.
- `schemas/`: JSON schemas for generated evidence, status, and update reports.
- `tests/`: application, integration and browser checks.

## Supported host baseline

The application targets Ubuntu 24.04 LTS and Ubuntu 26.04 LTS on supported Python versions (Python 3.10+). The application itself is user-space Python, with standalone loopback development support. Standard LAN hosting uses Nginx and systemd; operators select host-specific listening addresses, storage paths, and Kiwix installation.

## Data flow

1. Administrators choose a source profile or import a file. The source catalog records metadata, reader configuration and publication state.
2. The application validates acquired files and prepares format-specific indexes where needed. Verification and publication are separate steps.
3. The public homepage and search expose published material. Readers use local services such as Kiwix for ZIM archives and locally installed PDF.js assets for PDFs.
4. Update checks compare installed editions with provider information. Eligible sources can stage replacements while readers use the published copy.

## Configuration and paths

The service reads its environment from the [deployment configuration](../deploy/README.md#operator-setup). See [storage and network settings](configuration.md) for library setup.

For the separate command-line tools, catalog metadata lives in `config/catalog.yaml`. The acquisition daemon reads `$XDG_CONFIG_HOME/theaxiom/acquisition.yaml` (or `THEAXIOM_MANIFEST`); its data, cache, and state default under the corresponding XDG user directories. `THEAXIOM_STAGING_DIR`, `THEAXIOM_SOURCES_DIR`, `THEAXIOM_QUARANTINE_DIR`, and `THEAXIOM_STATUS_PATH` can override those locations. The admin API also supports `THEAXIOM_ACQUISITION_SCRIPT`. `config/acquisition.example.yaml` is an inert template with bulk acquisition disabled and no items. Repository fixtures are used only by tests. Standard route and process supervision examples are in `deploy/`; host-specific service identities, mount definitions and secrets remain operator-controlled.
