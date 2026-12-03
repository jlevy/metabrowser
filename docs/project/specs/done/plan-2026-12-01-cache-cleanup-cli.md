# Plan for Repository Cache Cleanup

**Date:** 2026-12-01 (last updated 2026-12-02)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** The cache inventory, cleanup plan, and explicit apply landed in #1018 and
shipped in CLI 0.16.0. The merged PR includes CLI goldens and cache lease, recovery, and
deletion invariants.
Implementation is in progress under `mb-6kg8`.

## Overview

Give `metab` a local cache inventory and an explicit cleanup command.
An operator can see which entries take space, review the effects of deleting exact
entries or clearing the whole cache, and apply the requested action once the cache is
idle.
The command works offline, including on a machine that has too little free space to
clone again.

## Goals

- List cache entries with sizes, recorded age, and enough identity and relationship
  information to choose what to keep.
- Preview exact source or store removals, cleanup by age and size, and whole-cache
  cleanup. Require an explicit apply and protect a cache in use, including a revision
  session that is only reading.
- Pin the CLI behavior with end-to-end golden sessions and give agents an audit and
  cleanup recipe for both current and older releases.
- Keep Open Recent independent of the mirror’s lifetime.
  Selecting a remote entry after cleanup uses its saved origin address and reacquires
  the missing mirror.

## Non-Goals

Automatic eviction, Git repacking, per-PR cleanup, server endpoints for deletion, and
integration with macOS Trash are outside this phase.

## Background

The thin-mirror work kept published stores indefinitely and left store-size accounting
and purge for later.
The read-only `/api/cache/` routes already validate and enumerate sources, stores, and
aliases. A source holds provider records, and its alias names a store by identity.
The store holds a bare Git database, provider manifests, and computed change sizes.
Some stores borrow objects from a checkout.
The cache also holds abandoned staging work and plugin results.
See [Repository Cache](../../architecture/arch-repository-cache.md) and the
[thin-mirror plan](plan-2026-09-23-v012-thin-mirror.md).

The home, alias, store, fetch, and staging locks coordinate writers.
Published stores have lockless readers because publishing and fetching preserve their
Git objects. `open_revision` can return a subject used long after lookup, and Git batch
children can keep reading after the lookup returns.
Removing a published directory changes that assumption.
Holding the home or fetch lock alone gives no evidence that readers have finished.

## Design

### CLI

Use two flat modes to fit `cli/main.py` and to preserve `metab cache` as a way to browse
a local path named `cache`. A `cache list` or `cache info` subcommand would reserve that
path, and separate `remove` and `prune` modes would give the first release two ways to
express cleanup. Use the same filters to audit and select groups of entries.

```shell
metab --cache-list
metab --cache-list --older-than 30d --min-size 100m --format json
metab --cache-clean --source SLUG --store KEY
metab --cache-clean --store KEY --apply
metab --cache-clean --older-than 30d --min-size 100m
metab --cache-clean --all
metab --cache-clean --all --apply
metab --cache-clean --all --apply --admit-legacy
```

Both modes honor `--cache-dir` and `--config-dir` with the existing storage precedence
and overlap checks, and support `--format text` or `--format json`. They reject `ROOT`
and options of unrelated modes.
With an absent home, list and whole cleanup report empty without creating cache or
configuration. Unknown exact selectors fail, including against an absent home.
A successful retry of `--all --apply` on an empty home is a no-op.

- `--source` accepts a complete source slug, and `--store` accepts a complete store key.
  Both are repeatable.
  The specified entries form a union, with duplicates removed.
  Paths, prefixes, URLs, globs, case-folded matches, and inferred targets are rejected.
  Use one selection form per cleanup command, either exact selectors, threshold filters,
  or `--all`.
- `--older-than` and `--min-size` apply to source and store rows in either mode.
  When both are present, a row must satisfy both.
  `--older-than` takes a positive whole number of days with a `d` suffix.
  The timestamp must precede the cutoff strictly, with one UTC clock reading per
  invocation. `--min-size` accepts finite, nonnegative sizes in the walk CLI’s byte and
  `k`/`m`/`g` units, with inclusive comparison on allocated bytes.
  An unknown value cannot satisfy its filter.
  A threshold cleanup with no matches is a successful no-op.
- Cleanup is a read-only preview by default.
  It reports any safety refusal found while checking the selection.
  `--apply` is the only way to mutate, and selects afresh under the exclusive lease
  using the same rules as preview.
  A preview cannot promise that a later apply will find the same state.
  Use exact selectors to approve specific entries.
  The command runs without a terminal prompt, force option, or saved selection file.
- `--admit-legacy` requires `--all --apply`. Use it only after shutting down old cache
  users and reviewing the whole-cache preview.
  It admits recognized legacy homes without requiring an origin or triggering
  acquisition. See the admission rules below.
- Use existing CLI exit conventions.
  Success is 0, invalid usage is 2, and an operational refusal or incomplete apply is 1.
  An interrupt uses the existing CLI convention.
  An apply result reports what was removed and anything still pending.
  Text and JSON use the same result and deterministic row ordering.

### Inventory

Extract the shared identity and reference enumeration from `cache/projection.py` and
reuse its bounded record reads and verified listing.
A complete alias scan must be distinguished from a truncated one.
The CLI scans locally without a server, Git, network, a cache open, or a cache write.
Keep the HTTP contracts, their request bounds, and the pinned-subject privacy
restriction.
A local CLI can show the resolved cache root, logical entries, and sanitized
repository identities.

For each source or store show its exact selector, size, timestamp and timestamp basis,
health, and attachment or reference state.
Join an alias to a store by its full recorded store ID and show the resolved store key.
Include unattached and dangling sources and unreferenced stores.
Report separate totals for staging, plugin payloads, and pending cleanup.
Report unrecognized or unreadable entries with an incomplete flag where they affect the
numbers or reference map.
For older layouts, show the recognized areas’ sizes and tell the operator what to do
before cleanup.

- Measure regular files by apparent bytes (`st_size`) and allocated bytes
  (`st_blocks * 512`) without opening their contents or following links.
  Aggregate disjoint trees, including store objects and provider records without
  counting a referenced or borrowed checkout.
  Prefer the owner-only descriptor helpers in `home.py`. Bounds or changes that prevent
  measuring a row yield unknown values and an explanation.
  Allocation omits filesystem overhead and cannot predict unique blocks or actual free
  space on a filesystem with clones, compression, snapshots, or open files.
- A source timestamp is `last_opened_at`, falling back to `created_at` when the open
  timestamp is absent.
  A store uses the latest of creation, successful fetch, and the recorded opens of
  associated sources. Report which field supplied the value.
  Unreadable evidence that could make a row look stale makes its age unknown.
  Staging and plugin totals have unknown age.
  The timestamps are recorded activity, and cache-only reads may leave them unchanged.
- Order rows by allocated size descending, then entry kind and exact key, with unknown
  sizes last. Sort reference lists by slug.
  Filters affect visible rows and the matching subtotal.
  The full inventory total and incomplete diagnostics remain visible.
  JSON contains integer byte counts or null and canonical UTC timestamps or null.
  Text may scale units but repeats the exact selectors for copy and paste.

### Removal Scope

| Selector | Payload and result |
| --- | --- |
| `--source SLUG` | Remove the source directory and its offline PR metadata. The preview shows the associated store, which stays in the cache even if no source refers to it. |
| `--store KEY` | Remove the bare Git store and records kept beside it. Its aliases remain and read as dangling. The next ordinary acquisition of a source that can reach its origin can repopulate the store. The preview names affected source slugs. |
| `--older-than` or `--min-size` | Remove each matching source or store independently. Report unknown values and their excluded entries. Staging, plugin payloads, and pending cleanup remain visible as separate totals. |
| `--all` | Clear all managed source, store, staging, and plugin payloads plus recognized pending cleanup. Retain the root and stable lock identities, valid layout and cache tag, and cache directory skeleton. An unrecognized top-level area makes the command refuse and identify the area for inspection. |

This scope never visits an overlay lender, the original repository or served directory,
or the configuration directory.
Refuse a selection that contains a recorded local origin or lender.
Keep records pointing to such repositories while they are inside any removable cache
payload.
A store removal can lose offline revisions, their diffs, and fetched PR objects,
including a revision the origin no longer provides.
Access to the origin and the continued existence of a branch give no guarantee that
historical commits or old PR refs can be reacquired.
Source removal loses cached metadata even if its Git store remains.
The preview states these consequences before the operator applies.
For exact and threshold removals, every selected identity must validate and the affected
aliases must be known.
Threshold apply refuses an inventory truncated by a bound or scan error, so it cannot
silently apply a partial selection.
A known entry with an absent timestamp stays excluded from an age selection.
`--all` can clear malformed records inside recognized areas when their containment and
ownership are verifiable because it removes all sources and stores together.

### Excluding Cache Users

Add one cache-wide use lease using a stable owner-only inode under `locks/`. Cache
consumers acquire it shared before the first payload access.
Cleanup acquires it exclusively without blocking before validating its apply plan and
holds it until physical removal finishes or is interrupted.
It refuses a busy cache with an actionable message to close Metabrowser sessions and
retry.
Shared acquisitions refuse or give their existing unavailable result while cleanup
runs. Keep this lease outside the existing short writer lock order.
Neither cleanup nor normal repair may unlink, replace, or recreate its inode while it
can be in use. It must be independently opened for lock attempts, verifiable on the
deployed filesystem, and readable on an owner-only read-only cache.
A missing or unverifiable lease on an initialized cache blocks apply.

Acquire one shared lease per cache root lazily on first use in each CLI or server
process. Keep it until exit, including while a served mirror or attached checkout is
idle. Embedded runtimes own it for the lifetime of their runtime scope, including the
shutdown of workers and readers.
Cover acquisition, migration, refresh, staging sweeps, provider work, API operations,
store reads, and plugin cache directory access through the SDK. Only cache-dependent
children inherit the lease description, so a Git child that survives its parent keeps
the cache busy until it exits.
Release an inherited lease by closing the descriptor.
An explicit unlock on a shared open-file description would also unlock it for the
surviving child. Ordinary folder startup leaves the cache alone until a cache-backed
operation needs it. Tests must exercise the access boundaries, including a live idle
subject and surviving Git child, before apply is enabled.

Record the first lease-aware repository cache layout using the existing layout version
gate. Existing layouts remain auditable with the supported readers.
Normal cache startup installs the lease before publishing the new layout through
migration. For exact or threshold removal of an older home, first close old app, server,
and CLI processes and reopen a known cached source with the upgraded build.
Migrating a cache hit requires a writable cache but no clone.
Older builds and external code that access cache paths directly can bypass the lease.
Some older SDK helpers can reopen plugin payloads without checking the layout at all.
Use the upgraded root exclusively with participating builds.
Point older app and CLI builds at a different root before launching them again.
The command can report only activity that participates in the lease.

For a recognized legacy home with no source to reopen, `--admit-legacy` provides a local
whole-cache cleanup path after the same shutdown.
Validate the root before creating the lease, then take it exclusively and revalidate the
plan. Recognize released layouts and the Metabrowser-specific cache tag for staging-only
homes. An untagged legacy plugin-only root needs recognizable SDK payload evidence, such
as a private `plugins/softschema` directory with a real hash-named collection database,
and a root with only known cache areas.
Treat arbitrary or ambiguous unmarked directories as audit-only.
Each payload in an unmarked root needs positive cache evidence, even when a neighboring
payload is known. Keep the legacy layout readable until all its published payloads have
been detached. Then record lease-aware admission for the empty cache.
The admission path performs no Git commands, reserve check, configuration creation, or
automatic staging sweep.
A preview merely describes that the home needs admission.

### Applying and Recovering

Validate storage separation, layout and root identity, then resolve selectors against
verified records. Protect the effective configuration and state roots, including event
logs under `METABROWSER_STATE_DIR`. Compare resolved path ancestry and filesystem
identity to catch aliases on case-insensitive filesystems and through bind mounts.
Guard against a custom cache directory pointing at a worktree, a broad parent directory,
or an unrelated tagged cache.
Use a recognized Metabrowser layout and tag for a repository home, with an equally
explicit ownership marker for plugin-only homes.
Admit only fixed cache areas and descriptor-relative names.
Verify each candidate’s ownership and recheck its identity before moving it.
Use the repository cache’s private-mode and ACL rules for its records and directory
anchors. Opaque plugin payloads may include SQLite databases created with mode `0644`
beneath a verified owner-only plugin directory.
Inside that anchor, verify ownership, type, and mount on every node without following
links or enforcing repository record modes.
Refuse symlinks, linked files, unexpected types, mounted descendants (including
same-device bind mounts), and unsupported filesystem primitives.
A preflight refusal leaves every selection in place.
Cleanup does not tighten modes or trust an `alternates` path as a child to delete.

First move selected entries with descriptor-relative atomic no-replace renames into a
private cleanup area on the same mount, then remove the detached trees.
Keep the existing placement and sweep of acquisition staging separate.
Removing sources before stores keeps interruptions in states already handled by
acquisition. Verification and removal stay beneath the pinned directories and never
follow paths discovered in Git or plugin records.
Reuse the platform, lock, and traversal helpers where their behavior meets these rules.
The command allocates only small filesystem metadata and performs no copy.
If the rename cannot be made safely, report the failure without deleting a published
tree in place.

Each detached subtree has a reserved, validated name that identifies its original
managed area or selector.
A process death can leave some entries removed and a detached subtree partly deleted.
The next invocation reports its residual size and location.
Retrying an apply for that selector, or applying whole-cache cleanup, drains its
recognized detached payload.
An exact retry drains the old payload and reports any new publication at that selector
as a separate entry still in the cache.
Report partial failure and the remaining selection explicitly.
Flush the move’s affected directories before starting recursive deletion, and retain the
root and lease during whole cleanup.

### API Changes

The new surface is local CLI output.
Keep the cache route schemas and reachability unchanged.
There is no server-side mutation path.

## Implementation Plan

### Phase 1. Ship Audit and Explicit Cleanup Together

- [x] Add the shared inventory and local CLI modes.
  Register mode applicability in `cli/main.py`, reuse the existing storage-root and
  record helpers, and cover command help and precedence.
- [x] Add the shared and exclusive lease and layout admission.
  Wire store subjects, readers, writers, and plugin cache consumers to the lifetime of
  their cache access.
- [x] Implement verified plans and restartable removal.
  Preserve the lock identities during whole cleanup and check both mutual exclusion and
  no-follow traversal.
- [x] Add CLI golden sessions and focused process and filesystem invariants.
  Document the commands and upgrade in the command-line guide and cache architecture,
  and add the changelog fragment.
- [x] Add the recipes below to the shipped Metabrowser skill and the operator’s macOS
  disk-reclamation skill in their respective sources.
  Run `make verify` for handoff.

## Testing Strategy

Use the existing cache fixture writers and CLI golden harness with isolated cache and
configuration roots.
Freeze record times and fixture identity.
Normalize machine paths and filesystem allocation in transcript assertions, and
independently compare allocation with fixture `stat` data.
Run the CLI without a network or provider account.
Give at least one fixture a real local bare origin for the remove-then-reacquire case.

| Golden session | Observable behavior |
| --- | --- |
| Audit | Missing root has no side effects. A populated cache shows attached, shared, orphaned, dangling, damaged, and plugin data with sizes and ages. Combined filters use AND, include the size boundary, exclude the age boundary, and leave full totals visible. Text and JSON use the same order and selectors. |
| Exact preview and apply | Preview changes no files or modes. Repeat selectors deduplicate. Remove a source while keeping its shared store, then remove that store and show its remaining alias dangling. Refuse unsafe or unknown selectors before touching any target. Ordinary local-origin acquisition restores a removed mirror. |
| Threshold preview and apply | Preview each threshold alone and both together. Include an old large entry, an old small entry, a recent large entry, and an unknown age. Update one entry between preview and apply and show that apply uses the current measurements. Pin a no-match success and refusal to mix threshold, exact, or all selectors. |
| Whole cleanup | Clear recognized payloads, including staged work and a real SQLite plugin database with ordinary file permissions beneath a private SDK directory. Leave configuration, application state, a lender checkout, and the lock inode intact. Repeated apply is empty. Reject future format, wrong root, config or state overlap, and unsafe contents. |
| Reopen from Recent | Record a local bare origin as a remote recent target. Remove its mirror and then clear the whole cache in separate cases. Read the recorded address from `--recent --json` and reopen it through normal acquisition. The repository is usable after each clean clone and its recent entry stays valid. |
| Legacy admission | Audit plugin-only and staging-only legacy homes with no origin on a volume reported below the clone reserve. Show default apply refusal and explicit whole-cache admission. Assert zero Git or acquisition calls, unchanged configuration, and a reusable empty home. Reject unknown unmarked contents. |
| Activity and interruption | Refuse apply while a reader or writer holds the cache, and permit it after exit. Kill an apply after a rename, show residual detached data, and retry without touching an unrelated or republished entry. |

Use focused tests for symlink substitution, hardlinks, mount boundaries, path and inode
revalidation, read-only inspection, concurrent plugin access, and parent death with a
surviving child. Assert which names and bytes remain, alongside exit codes and
transcripts. Extend the existing cache route tests to guard its bounded read and privacy
behavior after extracting shared inventory.

## Rollout Plan

In `skills/metabrowser/SKILL.md`, have the agent resolve and report the actual cache
root and inspect its installed command’s `--help`. Start with list, review the cleanup
preview and the offline loss, then apply only when the user authorizes permanent
deletion. Explain that a threshold apply selects again and use exact selectors when
approval names individual entries.
Use `--admit-legacy` for a recognized older home only with explicit whole-cache approval
and after stopping older cache users.
For older builds, use the existing read-only cache routes, if present, and use `fdu`
without a scan cache or a same-filesystem disk-usage report for sizes.
Treat an active cache as an audit and report result.
Never use directory modification time as a proxy for last use or a generic recursive
delete as a fallback.
Document the old-process shutdown required for a shared cache.

In the macOS disk-reclamation skill, recognize a Metabrowser cache as a managed cache
and send the agent to the Metabrowser recipe for audit.
Its Trash-only workflow can stage a verified, unused whole cache via the existing
manual, same-volume procedure after stopping all users of the cache.
Use the CLI for exact entry decisions and its permanent apply only when explicitly
requested. Moving live store subdirectories to Trash bypasses the lease and alias
handling, so the recipe does not offer that path.
Avoid staging a copy on another volume, and leave Trash for the user to review.
Record the source, destination, and volume.
A same-volume move leaves allocated space in Trash.
After deletion or emptying, compare free space on that volume with `df` before reporting
bytes recovered.

## References

- [Storage locations](../../../reference-cli.md#storage-locations)
- [Repository cache locks](../../architecture/arch-repository-cache.md#locks)
- [Mirror acquisition and refresh](../../architecture/arch-mirror-acquisition-and-refresh.md)
- [Metabrowser agent skill](../../../../skills/metabrowser/SKILL.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
