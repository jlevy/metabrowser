"use strict";
// Frozen design constants; changing any requires a new prospective protocol.
module.exports = Object.freeze({
  schema: "cli-0170-statistical-design/v1",
  seed: "cli-0170-three-build-2026-12-05-v1",
  sources: {
    published: "86902f246ac4d6b2ca93155d17d38fd1f3d42bb6",
    earlier: "3de43c92c72bdee07e7ae52a1a3a46b286cb5790",
    held: "9a462dbf8d2407302185bd78c51c0beaaee5361c",
  },
  wheels: {
    published: "4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795",
    earlier: "8d976c21f3c9d7bd26b3343c5380c4fd643e3103d6a5482f283a03f244226ba6",
    held: "a2e1b3950fb723445c38e95b30d4f0a5cd80c80be9780d7d2a0fc0ba3cb380ec",
  },
  shards: 8,
  tripletsPerShard: 16,
  aaPairsPerShard: 4,
  minPairsPerShard: 12,
  minPairs: 96,
  alpha: 0.05,
  familySize: 4,
  practicalRatio: 1.3,
  planningLogSd: 0.75,
  maxRoleRefusalRate: 0.15,
  maxRoleRefusalDifference: 0.10,
  metrics: ["interaction_p95_ms", "ttfb_ms"],
  references: ["published", "earlier"],
});
