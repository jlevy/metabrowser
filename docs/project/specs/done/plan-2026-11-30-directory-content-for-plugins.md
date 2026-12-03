# Directory Content for Plugins

**Date:** 2026-11-30

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Directory content for working trees and Git revisions shipped in #937. The
SoftSchema folder table uses the shared content API, with cross-source selection and
containment covered by the merged tests.
Implementation is in progress.

## Outcome

A plugin can discover, read, and link multiple files from a folder in a working tree or
at a Git revision through the same plugin API. SoftSchema collection tables are the
first consumer. The Table renderer and route contract already work on files in both
sources. Extend
[the source contract](../../architecture/arch-source-sessions-and-pins.md#the-plugin-content-boundary)
and the folder view registry to match.

## Current Behavior

At `32575b573`, a pinned CSV returned its rows through the shared Table route, while a
pinned SoftSchema folder exposed only Overview and Treemap, and its collection route
returned `409 unsupported_for_subject`. Pinned PDFs already use the regular view and
byte-reading pipeline.
Folder view offers receive a host `Path`, and the pinned folder envelope filters to a
fixed set of view IDs.
The folder Table adapter and the collection route also require a filesystem directory.

[Metabrowser #937](https://github.com/jlevy/metabrowser/pull/937) proved that reading
bounded Git objects yields the 577-row Universe People table with working revision
links. Its `pinned_offer`, `pinned_adapter`, and Table-specific Git view selection cross
the wrong boundary. This plan replaces those interfaces and supersedes the integration
design in
[SoftSchema collection tables, Phase 5](../active/plan-2026-11-26-softschema-collection-tables.md#phase-5-tables-over-cached-git-revisions).
[SoftSchema #81](https://github.com/jlevy/softschema/pull/81) provides the generic
scanner consumer contract.

## Decisions

### Source-Bound Directory Reads

Add a Python directory reference alongside `ContentRef`. Open an opaque client identity
against the captured source session.
A reference carries its canonical identity, source-local path components, and the lease
that made it valid. It can:

- Enumerate a direct-child prefix under a required entry bound.
  Each returned item includes its exact name as bytes and canonical identity.
  Regular files carry a `ContentRef` and directories carry directory references.
  Links and other unsupported entries count toward the limit.
  The result says whether enumeration is complete.
- Resolve a POSIX relative path from that directory, including a valid `..` to a
  sibling, within the captured root.
  Lexical normalization is followed by backend containment and regular-entry checks.
  Reject absolute paths, NUL, and paths that climb above the source.
  Never turn displayed names into identities.
  The source owns the canonical identity to use for links.
- Read file bytes with `read_content_window`. Preserve the existing fingerprint and
  stored-size contract.
  Missing known blobs stay distinguishable from absent paths.
  The Git provider uses the captured store and existing tree and blob readers.
  A cold lookup scans the bounded raw parent tree for the target name and requests
  metadata only for the match.
  An already-cached tree can answer by name.
  The raw-object byte limit still applies even when the decoded prefix or name match is
  small.
- Derive an ancestor from the source-local components shared by two resolved entries,
  and open it through the same reference.
  Retain canonical file identities from listings for row links.
  Lexical identity projection through the provider is also available when a consumer
  needs to encode a collection-relative name without a read.

The filesystem provider runs enumeration and resolution off the event loop.
It opens each directory component relative to the preceding descriptor without following
links, and verifies the final file is regular at open.
Root replacement and changed file fingerprints are detected at read time.
File descriptors belong to individual operations and are closed on success and failure.

Choose explicit directory handles over a virtual filesystem or requiring plugins to
parse Git wire paths.
Keep the first interface to shallow listings and relative resolution.
Collection traversal and byte budgets belong to the consumer.
A listing prefix is a discovery result, with no reusable ordering or pagination token.
Work continues within existing source read limits.
An interrupted scan preserves SoftSchema’s incomplete-discovery semantics.

Bind directory operations and file references returned from them to the captured lease.
Recheck after success or provider failure, before caching a result and at route
publication.
A replaced source yields the typed `source_changed` response even if the old
provider also failed.
Preserve actual caller cancellation.
An immutable pin uses one revision throughout; a live filesystem can change during a
request and retains its existing refresh and fingerprint rules.
Directory traversal never follows a symlink, Git link, or other special entry.
Existing standalone file rendering and filesystem-only hooks retain their contracts.

### Shared Folder View Registry

Make the same manifest-driven folder view selection run for filesystem and Git
envelopes. Introduce a directory-aware offer on `[[view]]`, resolved by the plugin
loader. Existing Path offers retain their filesystem capability and stay available to
installed plugins. A view declares one offer.
A failed offer omits that view without dropping its neighbors.
Source replacement propagates through the request.
Keep the existing default and keyboard rules.
Declare view placement in registry data and let the envelope supply its own Overview and
Treemap availability facts.
That filtering applies only to those built-in views.
Any permitted folder plugin can register an offer.
The Git envelope names no plugin or Table adapter.

The shared table routes can select a folder adapter that takes the same directory
reference and wait flag.
The existing file Table source contract remains in use.
SoftSchema registers one directory-aware entry for folder tables.
The collection route, view offer, and shared table routes use the same discovery and
source dispatch. A leased filesystem directory can still use the existing live index and
ignore policy. An immutable directory uses bounded scanning, generation keys and shared
projection. The source or capability is data available to the plugin, with no
Git-specific visualization field in core or in the manifest.

## Implementation

1. **Directory API and folder view dispatch.** Add the directory operations for both
   providers, extend the plugin API, and factor one generic folder view selection out of
   the two file envelopes.
   Preserve old filesystem-only callers.
   Prove the new registry with an independent test plugin whose view ID is unrelated to
   Table, and exercise pinned PDF and CSV routes.
2. **SoftSchema consumer and final gate.** Adapt #937 to the directory API, remove the
   Table-specific Git wiring, and preserve live filesystem indexing.
   Use the published SoftSchema reader with an exact lock and first-party artifact
   review. Keep discovery bounded on navigation and run the collection index only on
   opening Table. Preserve cache sharing, cancellation and scoped backlinks.
   Re-run the CLI transcript, installed package gate, and real cached-revision
   acceptance.

## Acceptance

- The same directory-aware plugin registration can offer a view in a working tree and a
  cached revision without a checkout.
  Existing host-only offers and single-file plugins keep their behavior.
- Tests cover exact names including non-UTF-8 Git names, bounded listing, partial
  discovery, missing blobs, sibling schemas and root containment, and source switching
  during listing, file reads, provider failure, and publication.
  Exercise an intermediate filesystem directory replaced between listing and reading.
- Through the normal CLI and shared table routes, the Universe People collection returns
  577 rows at the pinned revision.
  A record opens a source link in that revision and resolves a cross-folder reference
  and backlink. Repeat at a second pin without reading stale data.
  Verify the working-tree path against the same collection.
- Check cold folder offer separately from cold indexing and warm table requests.
  Cite measured behavior without promising a new latency target.
  Review the diff, run `make verify`, and watch CI at the final reviewed commit.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
