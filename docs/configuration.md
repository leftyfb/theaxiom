# Configuration guide

This page introduces the settings that shape a local library. Follow the [installation guide](../deploy/README.md) for the full deployment procedure and examples.

## Plan the library

Decide what content you want to keep, how much storage it needs, and which devices should be able to reach the web interface. The Axiom stores content on the host you configure; it does not bundle or automatically provide a complete library.

## Storage

Set a dedicated storage root for the application and ensure it is writable by the service account. The administration interface includes storage settings and reports whether the configured library and staging locations are available. Keep source files and the application’s private state on storage intended for that purpose.

For service account permissions and private state setup, see [standard deployment](../deploy/README.md#operator-setup).

## Network and administration

The standard deployment uses Nginx to serve the public library and forwards administrative requests to the local Python service. The public library is intended for local users; the administration interface requires sign-in.

Use HTTPS when administrators connect over a network they do not fully trust. Do not put passwords, credential files, private keys, or host inventories in the repository. See the deployment guide’s [offline HTTPS](../deploy/README.md#offline-https-local-certificate-authority) section.

## Sources and updates

Add a source profile for each item or collection, then install or import the content, verify it, and publish it. Source profiles record details such as title, format, publisher, provenance, and license. Review each item’s usage and redistribution terms before making it available to others.

On **Updates**, check for new editions and review any problems before downloading. A manual check contacts providers. Published content stays available locally between checks.

For eligible sources, choose **Disabled**, **Notify only**, **Automatic** or **Scheduled**. Use **Notify only** if you want to review each replacement yourself. Before enabling unattended updates, check storage capacity, publication preferences and the server time zone. Configure [periodic checks](../deploy/README.md#optional-publisher-update-check-timer-not-enabled-automatically) and review the next run. See the [source guide](adding-sources.md) and [Kiwix archive guide](generic-zim-serving.md) for format-specific steps.

## Related documentation

- [Installation and service setup](../deploy/README.md)
- [Architecture and data flow](architecture.md)
- [Adding content sources](adding-sources.md)
- [Licensing and provenance](licensing.md)
