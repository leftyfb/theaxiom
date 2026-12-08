# Troubleshooting

Start with the status shown in Administration → Sources or Administration → Settings. The guides below cover common problems without exposing administrator credentials or machine-specific addresses.

## The library does not open

- Confirm the host is running and has adequate storage space.
- Check that the web server and application service are active: `sudo systemctl status nginx theaxiom.service`.
- Validate the web server configuration before reloading it: `sudo nginx -t`.
- For a local backend health check, use `curl http://127.0.0.1:8080/health` from the host.

See the [installation guide](../deploy/README.md) for service setup and logs.

## A source is missing or unavailable

- Check that the source is installed and marked as published.
- Review the source’s acquisition or verification status in Administration → Sources.
- Confirm the selected format is supported and the source file is readable from configured storage.
- Review the source’s license and provenance before publishing it.

The [source guide](adding-sources.md) explains the install, verify, and publish steps.

## Search returns no results

Search only finds content that is published and searchable. A scanned or image-only PDF has no searchable text until OCR text is available. Check that the right source is enabled for search, then try a distinctive word that appears in the document. For format-specific details, see [PDF language support](pdf-language.md) and [structured data](structured-data.md).

## A map is blank or an overlay is missing

Confirm that the base map archive is installed and published, then check that the selected overlay is also ready and published. The map reader requires a browser with WebGL support. The application serves map assets and map tiles locally; it cannot show map data that was never installed.

See the [map dataset guide](map-overlay-datasets.md) for supported formats and data preparation.

## Administrator sign-in or storage problems

Use the sign-in page and the current administrator credential. Do not place a password in a command, URL, issue, log, or repository file. For credential initialization, HTTPS, and storage permission requirements, follow the [deployment guide](../deploy/README.md).

## Still stuck?

Check the [architecture guide](architecture.md) to understand service boundaries, then report a reproducible problem with sensitive paths, hostnames, and credentials removed.
