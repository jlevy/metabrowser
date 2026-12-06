"use strict";
// Frozen design constants. Candidate identity is frozen separately before launch.
module.exports = Object.freeze({
  schema: "cli-0170-statistical-qualification-design/v1",
  experimentId: "cli-0170-statistical-qualification-001",
  seed: "cli-0170-statistical-qualification-001-allocation-v1",
  roles: ["published", "earlier", "held"],
  shards: 8,
  tripletsPerShard: 16,
  aaPairsPerShard: 4,
  minPairsPerShard: 12,
  minPairs: 96,
  minControlsPerShard: 2,
  minControls: 24,
  alpha: 0.05,
  familySize: 4,
  practicalRatio: 1.3,
  planningLogSd: 0.75,
  maxRoleRefusalRate: 0.15,
  maxRoleRefusalDifference: 0.1,
  metrics: ["interaction_p95_ms", "ttfb_ms"],
  references: ["published", "earlier"],
});
