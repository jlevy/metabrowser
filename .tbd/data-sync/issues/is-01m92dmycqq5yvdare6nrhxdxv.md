---
type: is
id: is-01m92dmycqq5yvdare6nrhxdxv
title: Audit retired Metabrowser worktrees and move temporary build space off the system disk
kind: chore
status: closed
priority: 2
version: 8
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-05T06:18:18.389Z
updated_at: 2026-12-05T07:17:13.404Z
started_at: 2026-12-05T06:18:19.466Z
closed_at: 2026-12-05T07:17:13.403Z
close_reason: Completed verified external relocation and after-snapshot search. Remaining internal space and snapshot blocker documented; retained snapshots and all active data.
resolution: null
duplicate_of: null
---
Separate active work, unique evidence and app state from verified regenerable artifacts. Use the mounted external scratch volume for new temporary build and test work. Record exact recovery and preservation separately and keep destructive cleanup reversible.

## Notes

Verified the mounted external scratch volume and assigned private task temp, uv, and Cargo paths. Used checksum-verified relocation for 296 inactive npm cache files with 87,580,672 allocated bytes. The 83.5 MiB relocation removes those paths from the internal volume; concurrent activity prevented a net volume-wide gain. Worktree audit covered 78 registrations and 12 measured internal roots, found live or unverified source trees, and verified that five large duplicate npm installs share sampled APFS blocks. Preserved every worktree and active release artifact. No files staged to Trash in this pass.

Reopened: User requested a second safe cross-volume move pass to gain headroom for backups.

Second pass after explicit authorization used the external holding directory directly. Nine whole directories moved, with pre/post content manifests, 1,257,607,168 bytes of measured allocation across 33,900 entries, all original paths absent. Net internal capacity remained about 4.1 GiB during ongoing use. A pre-existing purgeable Time Machine Data snapshot limits minimum container size and may retain moved allocations. Bounded actual post-snapshot birth-time/recreation scan found no additional safe meaningful allocation. Backups were idle at inspection. Snapshot state and active work were preserved.
