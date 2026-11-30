# Native Kolibri lifecycle redesign (#159, #162)

## Evidence and acceptance

Production additions to a 34.36 GB selection took over an hour to publish.
The installed and staged packages accounted for 71.42 GB of hashes before
the native channel was removed and copied back. The owner confirmed native
progress (#164), but rejected the overall performance. The owner approved
native lifecycle semantics without guaranteed offline version rollback. Keep
legacy packages until migration is validated and package cleanup is authorized.

The isolated pinned 0.19.5 probe uses synthetic media and a loopback publisher.
It verifies that a scoped network import over an existing selection requests
only newly required files, retains the existing file identities, and that
scoped removal preserves the remaining selection. Native annotation can hide
and restore a selection without moving media.

## Design constraints

- Keep the existing live content directory under the configured Axiom library
  mount. Preserve the native learner database, device configuration, selections
  and source identities. Do not reinstall or replace the Kolibri runtime.
- Acquisition and publication are separate concepts. Never use a complete
  private media package as the normal acquisition/update unit.
- Review publisher metadata, exact channel version, selected scope and licenses;
  apply native scoped network imports and metadata upgrades. Native resource
  downloads verify publisher checksums. Track actual missing resource bytes
  and measured progress; do not count annotation work as network bytes.
- Adopt existing live content without reimporting it. Legacy package references
  must survive migration until validation and explicit cleanup.
- Handle interrupted native mutations with a durable desired-state journal and
  fail-closed recovery. Recovery must not delete or reinstall all channels.
- Preserve both publication origins and global search isolation. The old
  registry only acknowledges an exact set of installed native channels, so
  allowing installed-but-unpublished channels requires a new visibility-aware
  invariant and native API/browser tests, not a relaxed registry comparison.
- Upstream scoped deletion invokes global unused-file collection. If unpublished
  channels are represented by invisible nodes, the collector can regard their
  still-installed media as unused. Keep such resources protected across every
  native mutation; test multi-channel shared media and hidden selections before
  adopting this mechanism. The native channel metadata endpoint also returns
  unavailable channels, so native visibility alone is not proof of publication
  isolation.

## Release gates

1. Prove real incremental import, removal, and visibility against pinned native
   code (local fixture probe and existing CI).
2. Implement and test trusted installed/visible scope tracking, native update
   and recovery, and migration with the previous registry/ledger retained.
3. Test fresh install, same-version subject additions/removals, version changes,
   uninterrupted learner records, shared files, hidden channels, and cancellation
   with actual native runtime and both browser origins. Verify that no old media
   is copied or rehashed for an unchanged selection.
4. Validate the combined exact revision and use one guarded Vancouver deployment
   only after active operations have stopped. Do not clean up legacy packages
   during deployment.
