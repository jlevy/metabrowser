---
type: is
id: is-01m8bfwzfe1q07kf87x8h1xnx9
title: "macOS spike: the three plugins in a worker under a confinement profile"
kind: task
status: closed
priority: 1
version: 13
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/944
    at: 2026-11-28T22:46:47.459Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8bfx1aaxf7qyzn1n2h1ap4v
parent_id: is-01m78ftefp9ks9100ebsm7sm29
hold: null
hold_until: null
review: null
created_at: 2026-11-26T08:35:06.862Z
updated_at: 2027-01-02T04:29:27.491Z
started_at: 2026-11-26T09:20:28.198Z
closed_at: 2027-01-02T04:29:27.490Z
close_reason: "Superseded: archiving plan-2026-11-12-plugin-sources.md and retiring PR stack #944-#949 in favor of a new end-to-end plan for separate trusted HTTP plugin backends."
resolution: null
duplicate_of: null
---
Phase 0 spike, macOS (plan: Key Decision 11, How It Fits the macOS App). Decides Key Decision 11 for macOS before Phase 4. Run the three downstream plugins in the plan's worker under a sandbox-exec profile rendered from a Confinement: read the plugin environment, its base interpreter, the clone, and the served folder; write a scratch folder; no network; process-fork and exec of tools inside the grants. Learn which further grants a real Python environment needs (mach-lookup names, sysctl, /private/var/db, temporary folders, native extension loading), whether the result can still be stated in one consent sentence, and what the prefix costs per worker start. Also check the inferred claims: that a confined child cannot use the app's privacy grants outside its roots, that the app's hardened runtime does not stop sandbox-exec children, that a metab started inside another sandbox finds no backend, and that the app's group stop plus the lifeline leave no worker. Deliver a results file beside the spike and an update to the plan's enforcement matrix, whose macOS column is today the PDF child's profile and is not run for a worker.

## Notes

2026-11-26, third revision of the plan: folded in a second review of the isolation layer, threats, and protocol. Also check on macOS: that network-outbound grants the network alone under a deny-default profile; that the profile's refusal precedes the privacy check (a profile without ~/Documents, open a file there, expect EPERM and no TCC entry); that a same-number dup2 at exec keeps a descriptor open, or use pass_fds throughout; and which Mach lookups a Python environment needs (getpwuid, DNS).

2026-11-26, Apple Silicon macOS 26.5.2: the default sandbox loaded all three downstream entry points. The workflow model and nonempty pool and agent charts matched byte for byte. Checked file grants, TCP and UDP sends, DNS, Unix sockets, libinfo, restricted process creation, and descriptor passing. Same-number posix_spawn dup2 closed a close-on-exec descriptor, while pass_fds carried both protocol pipes. Nested sandbox-exec was refused. The signed hardened-runtime launcher and the separate watchdog check passed. Evidence is in explorations/plugin-worker-spike/results/2026-11-26-macos.json on PR #380. Keep this open for installed-app TCC attribution and ordering, and the folder-stop path after worker integration.

The follow-up on PR #380 exercised nine distinct read-only routes across all three providers. The workflow model, both chart responses, and six more hook bodies matched under default confinement. The raw HTML response retained its CSP and nosniff headers across the worker protocol. The plan now requires a host-owned policy for active documents and a browser test. A controlled .pth denial proved confinement was active before interpreter startup hooks. Keep the distribution-signed app's TCC and folder-stop acceptance open. The related test-fixture fixes are in PR #890, and the external APFS native event-delivery issue remains mb-vk94.

2026-11-28, macOS 26.5.2 on arm64: an offline synthetic environment with explicitly selected processes=none and network=none returned the same status and body as its control for four stand-in routes, with the host callbacks exercised. The worker could read its subject and write its scratch. Outside fixture reads and writes, a loopback connection, and a second system program were refused. The two existing PDF sandbox controls passed independently. The policy still grants execution of its bootstrap interpreter and does not demonstrate that a running worker cannot replace itself. The earlier real provider hook run used the permissive profile. Gate a live Python source on the exact installed profile, including denial of spawn and self-replacement after bootstrap, refusal before startup when unsupported, bounded callbacks and lifecycle tests. Track signed-app privacy and ownership separately.
