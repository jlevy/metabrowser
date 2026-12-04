---
type: is
id: is-01m917v8yyktwtyc5wekrbjc3a
title: Requalify the revised CLI after KPress stylesheet preparation
kind: task
status: closed
priority: 1
version: 7
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47408912017
    at: 2026-12-04T19:31:35.019Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1095
    at: 2026-12-04T20:25:47.402Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T19:17:39.933Z
updated_at: 2026-12-04T20:52:58.521Z
started_at: 2026-12-04T19:17:40.778Z
closed_at: 2026-12-04T20:52:58.520Z
close_reason: "Exp-151 prior installed qualification is recorded and independently reviewed in #1095, merged c5fb9e74. Exact hard and paired gates passed for earlier tree 3091e973. Raw workflow failure and three documented tally metadata fields retained. Latest runtime is held separately in exp-152."
resolution: null
duplicate_of: null
---
After the reviewed runtime change lands, register one installed 0.17.0 comparison against the verified 0.16.0 wheel. Preserve exp-150 admission and performance gates, retain post-profile Navigation/Resource and Server-Timing details plus existing server logs, and keep the exp-150 hold in the record. Gate publication on the exact measured build and all release checks.

## Notes

Exp-151 public-corpus run 47408912017, candidate 3de43c92, completed. Artifact 15882686568 SHA256 2f8ce861a522c60e22162b9f2ca6e803457d10f0191e2faaac9ebd123efa5a04; all 156 member hashes verified. Browser hard gates pass on all 13 admitted observations, six matched pairs, one refused control and one pre-registered retry. Repeated wrong-way list empty. Backend progress maximum 65.5 ms under 200 ms. Five pairs match ordered rows and raw tallies except file_type_registry fingerprint/revision and tally_cache_max_files (500000 to 1000000 per #1080). Archive the intentional fields and independent verdict before publication; full gate 47407123519 remains running.
