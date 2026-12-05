---
type: is
id: is-01m91v1expg8g395y8b8x9nx2r
title: Preserve browser benchmark captures when profile cleanup races Chrome
kind: bug
status: closed
priority: 2
version: 11
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47455875992/artifacts/15903934401
    at: 2026-12-05T00:53:06.286Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1101
    at: 2026-12-05T04:37:26.052Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47479159512
    at: 2026-12-05T04:37:26.053Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47480592531
    at: 2026-12-05T05:02:52.361Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1101#pullrequestreview-6200624522
    at: 2026-12-05T05:02:52.362Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47479602882
    at: 2026-12-05T05:13:58.841Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47484951351
    at: 2026-12-05T05:41:28.147Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91csrmfcsgv86p7ajscgbnj
child_order_hints:
  - is-01m928h9qf9fheqnv23rvgy328
hold: null
hold_until: null
review: null
created_at: 2026-12-05T00:53:05.588Z
updated_at: 2026-12-05T05:41:28.910Z
started_at: 2026-12-05T04:15:22.492Z
closed_at: 2026-12-05T05:41:28.909Z
close_reason: "Merged #1101 at 64f7afb8. The capture window is byte-identical, the bounded Chrome cleanup and error preservation are tested, and the exact revision passed both authenticated live Chrome shards. CLI qualification still uses a fresh separate campaign."
resolution: null
duplicate_of: null
---
Hosted cadence run 47455875992 wrote the browser profile, trace, and server response for arm 5 before temporary Chrome profile removal failed with ENOTEMPTY. The measurement launcher aborted and did not produce the ordinary receipt for that arm. Preserve already-written measurement evidence and report cleanup separately, with bounded teardown, without accepting a capture that failed measurement validation. Keep the frozen cadence run and release qualification unchanged.

## Notes

Fixed study https://github.com/jlevy/metabrowser/actions/runs/47470705044 authenticated and retained 21 after-write ENOTEMPTY capture refusals, including h04-u05-s1 and h04-u18-s2 same-build controls. These recordings stay refused. Stock capture-browser.js sends SIGTERM and may await exit after it happened because exitCode remains null on signal termination. It then immediately removes the profile without a bounded ENOTEMPTY retry while Chrome descendants can still write. Own the same child and mkdtemp path, preserve capture and teardown failures, and keep post-capture handling outside measurement. An Astra worker is preparing the focused correction in codex/benchmark-chrome-profile-teardown.

Exact follow-up #1101 at 55908c35d830e11ab4fe28f3663f5775ead07f08 passed the independent review of A1. A real child test shows that an unconfirmed Chrome exit no longer keeps the capture CLI alive. Run 47480592531 recorded every one of 14 scheduled captures on two fresh hosts, with no hard misses, remaining profile directory or process, or owned group residue. Authenticated artifact ZIPs 15915694970 (917f930a02c017680212d3c70254f96decdb7091d490c3110b601e9c5be4cb18) and 15915374939 (d7d21dcce5e407dfbcf169c26870b8e59bd400065dbc131dcb460cfb09a3e8c4) and their 538 listed members. This live proof is not statistical qualification. The new study uses 448 fixed captures with the exact final candidate wheel, dated new schedule and unchanged measurement. It excludes every observation from the prior study.
