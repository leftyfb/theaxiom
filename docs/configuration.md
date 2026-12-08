# Configuration guide

This page introduces the settings that shape a local library. Follow the [installation guide](../deploy/README.md) for the full deployment procedure and examples.

## Plan the library

Decide what content you want to keep, how much storage it needs, and which devices should be able to reach the web interface. The Axiom stores content on the host you configure; it does not bundle or automatically provide a complete library.

## Storage

Set a dedicated storage root for the application and ensure it is writable by the service account. The administration interface includes storage settings and reports whether the configured library and staging locations are available. Keep source files and the application’s private state on storage intended for that purpose.

For the required directory layout, mount checks, and safe setup steps, see [standard deployment](../deploy/README.md#operator-setup).

## Network and administration

The standard deployment uses Nginx to serve the public library and forwards administrative requests to the local Python service. The public library is intended for local users; the administration interface requires sign-in.

Use HTTPS when administrators connect over a network they do not fully trust. Do not put passwords, credential files, private keys, or host inventories in the repository. See the deployment guide’s [offline HTTPS](../deploy/README.md#offline-https-local-certificate-authority) section.

## Sources and updates

Add a source profile for each item or collection, then install or import the content, verify it, and publish it. Source profiles record details such as title, format, publisher, provenance, and license. Review each item’s usage and redistribution terms before making it available to others.

Some material can be downloaded or refreshed when connectivity is available. Already-installed and published content remains available locally. Update settings and source-specific formats are described in the [source guide](adding-sources.md) and [update documentation](generic-zim-serving.md).

## Related documentation

- [Installation and service setup](../deploy/README.md)
- [Architecture and data flow](architecture.md)
- [Adding content sources](adding-sources.md)
- [Licensing and provenance](licensing.md)
