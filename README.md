# The Axiom

**Build a local library that stays available when the internet goes down.**

The Axiom is a self-hosted web application for collecting, searching and reading offline reference material. Install it on one computer, choose what to keep and share the library over your local network. Readers open it in a browser on a phone, tablet or computer.

<p align="center">
  <a href="docs/screenshots/library-desktop.webp"><img src="docs/screenshots/library-desktop.webp" width="560" alt="Full desktop homepage with Emergency Preparedness expanded, other collections and the getting started guide"></a>
</p>

A teacher can prepare a set of readings before a class visits a field station. A household can keep equipment manuals and preparedness guides within reach during an outage. A community center can make a reference collection available to visitors who have limited internet access.

[Install The Axiom](deploy/README.md) · [Add content](docs/adding-sources.md) · [Configure your library](docs/configuration.md) · [Screenshot gallery](docs/screenshots/README.md)

## Explore the library

Expand a collection on the homepage, filter by category or tag, or search across published sources. One guide can appear in several collections without taking up space twice. Search coverage varies by format and the text available in each source.

| What you can add | What readers can do |
| --- | --- |
| ZIM archives, such as an edition of Wikipedia | Search and follow links between articles served locally by Kiwix. |
| PDFs and DRM-free EPUB books | Find words in a searchable PDF, or navigate chapters and adjust the type size in an EPUB. |
| PMTiles maps and optional overlays | Explore an OpenStreetMap base map with USGS trails for selected states. |
| Supported CSV and JSON datasets | Look up a product in Open Food Facts or find a repeater in the HearHam directory. |
| Supported Kolibri channels | Browse learning materials on a locally configured Kolibri service. |

These are examples of compatible sources. **The software includes source profiles and interface artwork. You supply the library content** by importing files or downloading selected editions from providers.

### Explore offline maps

![OpenStreetMap near Bow, New Hampshire, with walking paths, cycling paths and USGS trails enabled](docs/screenshots/osm-usgs-trails.webp)

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) · Trail overlay from the U.S. Geological Survey

### On a phone

| Browse collections | Read a PDF | View directions |
| --- | --- | --- |
| ![Mobile homepage with collections and source counts](docs/screenshots/library-phone.webp) | ![The CDC Wash Your Hands poster in the mobile PDF reader](docs/screenshots/pdf-phone.webp) | ![A route across Ohio in the OSM United States archive](docs/screenshots/directions-phone.webp) |

[See the desktop readers, searchable datasets and administration screens](docs/screenshots/README.md)

## Keep a local copy up to date

While connected, an administrator can download a source, review verification results and publish it to readers. Checks vary by source and can include file size, checksum and format validation. For staged updates, readers keep using the published edition while its replacement is prepared.

![An administrator checks publisher metadata and reviews a HearHam update before choosing whether to publish after download](docs/screenshots/available-updates.webp)

Each eligible source has its own update policy. Choose notifications to review new editions yourself, enable automatic or scheduled updates, or disable checks. The [configuration guide](docs/configuration.md#sources-and-updates) explains what to set up first.

Once published, local material remains accessible without an internet connection as long as the host, storage and local network are available. External links and new downloads may still need internet access. A phone connected to the library reads from the server and does not automatically keep a copy when it leaves the network.

## Get started

1. **Prepare a host.** The [installation guide](deploy/README.md#operator-setup) covers Ubuntu, Python, Nginx and systemd. Allow space for both the current library and incoming updates. Install the [reader dependencies](docs/dependencies.md) for your chosen formats.
2. **Set up access.** Initialize the administrator password on the host, configure HTTPS and sign in at `/admin`. In **Settings**, configure storage and check that it is available.
3. **Publish a first item.** In **Add content**, try a short PDF you wrote. Review its details, verify the installation and publish it from **Sources**. Open the library homepage on a second device and try a search with the internet disconnected and local Wi-Fi still on.

For larger collections, see [adding sources](docs/adding-sources.md), [EPUB books](docs/epub.md), [offline maps](docs/map-overlay-datasets.md) and [structured data](docs/structured-data.md). For help, see [troubleshooting](docs/troubleshooting.md).

## Publishers and attribution

Publishers and creators retain their rights in their work. A source listing or logo identifies a resource and does not imply endorsement. Operators should check the terms for direct downloading, offline storage, access by other readers, redistribution and mirroring separately. Logo use may have its own conditions.

Administrators can record content and artwork permissions separately in **License / permissions** on a source card. Readers can find **Notices** in the library footer. See [bundled artwork](docs/source-icon-artwork.md) and [NOTICE](NOTICE) for attribution and provenance.

## Contributing

Start with the [architecture overview](docs/architecture.md) and [development guide](docs/development.md). When reporting a problem, include the source format, steps to reproduce and what you expected. Remove private addresses, paths and credentials from examples.

## License

The original application code and project documentation are licensed under the [Apache License, Version 2.0](LICENSE). This license does not apply to third-party software, artwork or library content. Each retains its own terms. See [licensing and provenance](docs/licensing.md).
