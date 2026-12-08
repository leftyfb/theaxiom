# The Axiom

**A knowledge library you can use without the internet.**

The Axiom helps households, schools, and community groups collect useful reference material in one place and make it available over a local network. Add the books, guides, datasets, and maps you trust; then browse and search them from a phone, tablet, or computer, even when internet access is down.

The application does not come with a preloaded collection. You choose the content and the hardware that stores it. Once content is installed and published, reading and searching it can happen entirely on your local network.

## Explore the library

The homepage brings your published sources together in collections. These screenshots show the current application with temporary sample content captured on an isolated local instance.

![Desktop view of The Axiom homepage with Preparedness expanded and the Maps collection visible](docs/screenshots/homepage-desktop.png)

![Mobile view of The Axiom homepage with a collection expanded](docs/screenshots/homepage-mobile.png)

## Find and read

Search across published content, then open supported documents in the built-in reader.

![Search results for a water safety guide in the local library](docs/screenshots/search-results.png)

![A PDF field guide open in The Axiom reader](docs/screenshots/pdf-reader.png)

## Use maps offline

Offline map archives and locally stored overlays are available in the map reader without loading map tiles from the internet.

![Offline map reader showing locally stored map layers](docs/screenshots/offline-map.png)

## Manage sources

Administrators can review sources, organize them, and manage what is published from the web interface.

![Administrator source management page with temporary sample sources](docs/screenshots/admin-sources.png)

## What you can keep

The Axiom supports several kinds of offline reference material, including:

- **Books and reference libraries:** ZIM archives served with Kiwix.
- **Documents:** PDF and EPUB files with built-in readers and search where text is available.
- **Structured information:** supported CSV and JSON datasets.
- **Maps:** PMTiles map archives and optional local trail or other map overlays.
- **Learning materials:** supported Kolibri channels.

The application and the content live on your own system. The web interface serves that local copy to devices on your network. Connecting to the internet may be useful when finding or updating material, but it is not needed to read already-published content.

## Getting started

The Axiom is under active development and is not a turnkey appliance. A working installation needs a host with suitable storage and an administrator to configure it.

1. Review the [installation guide](deploy/README.md) and supported [architecture](docs/architecture.md).
2. Set up storage, network access, and administrator security using the [configuration guide](docs/configuration.md).
3. Open the administration page, add or import content, review it, and publish it to the library.

See the [content source guide](docs/adding-sources.md) for choosing and adding material. The screenshots use synthetic demo content; they are not a preloaded collection.

## More documentation

- [Installation](deploy/README.md)
- [Configuration](docs/configuration.md)
- [Architecture](docs/architecture.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Development](docs/development.md)
- [Adding sources](docs/adding-sources.md)
- [PDF and EPUB readers](docs/epub.md) · [Offline map datasets](docs/map-overlay-datasets.md) · [Structured data](docs/structured-data.md)

## License

The Axiom application source code and original project documentation are licensed under the **Apache License, Version 2.0**. This license does not apply to third-party content that you add or serve. Each resource retains its own copyright and license; operators are responsible for permission, attribution, and redistribution terms. See [LICENSE](LICENSE), [NOTICE](NOTICE), and the [licensing guide](docs/licensing.md).
