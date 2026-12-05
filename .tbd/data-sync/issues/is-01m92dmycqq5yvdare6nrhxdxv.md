---
type: is
id: is-01m92dmycqq5yvdare6nrhxdxv
title: Audit retired Metabrowser worktrees and move temporary build space off the system disk
kind: chore
status: closed
priority: 2
version: 4
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-05T06:18:18.389Z
updated_at: 2026-12-05T06:39:42.329Z
started_at: 2026-12-05T06:18:19.466Z
closed_at: 2026-12-05T06:39:42.329Z
close_reason: Verified and adopted the external scratch mount, checksum-verified relocation of the eligible cold cache, and completed bounded worktree review. Remaining trees have live owners, unique or unverified work, or duplicate APFS allocation. No direct deletions or Trash staging.
resolution: null
duplicate_of: null
---
Separate active work, unique evidence and app state from verified regenerable artifacts. Use the mounted external scratch volume for new temporary build and test work. Record exact recovery and preservation separately and keep destructive cleanup reversible.

## Notes

Verified the mounted external scratch volume and assigned private task temp, uv, and Cargo paths. Used checksum-verified relocation for 296 inactive npm cache files with 87,580,672 allocated bytes. The 83.5 MiB relocation removes those paths from the internal volume; concurrent activity prevented a net volume-wide gain. Worktree audit covered 78 registrations and 12 measured internal roots, found live or unverified source trees, and verified that five large duplicate npm installs share sampled APFS blocks. Preserved every worktree and active release artifact. No files staged to Trash in this pass.
