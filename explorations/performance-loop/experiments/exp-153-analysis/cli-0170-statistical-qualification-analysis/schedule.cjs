"use strict";
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const config = require("./config.cjs");
function randomStream(seed) {
  let counter = 0;
  return (limit) => {
    assert(Number.isInteger(limit) && limit > 0);
    // Rejection avoids modulo bias in the deterministic SHA-256 stream.
    const ceiling = Math.floor(0x100000000 / limit) * limit;
    for (;;) {
      const value = crypto
        .createHash("sha256")
        .update(`${seed}:${counter++}`)
        .digest()
        .readUInt32BE();
      if (value < ceiling) {
        return value % limit;
      }
    }
  };
}
function shuffled(values, random) {
  const result = [...values];
  for (let i = result.length - 1; i > 0; i--) {
    const j = random(i + 1);
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}
function makeSchedule() {
  const permutations = [
    ["published", "earlier", "held"],
    ["published", "held", "earlier"],
    ["earlier", "published", "held"],
    ["earlier", "held", "published"],
    ["held", "published", "earlier"],
    ["held", "earlier", "published"],
  ];
  // Exclusions are deranged within each pair: every role occupies every slot
  // five or six times per shard; each permutation occurs 21 or 22 times overall.
  const excluded = [
    [0, 3],
    [1, 2],
    [3, 4],
    [2, 5],
    [4, 0],
    [5, 1],
    [0, 3],
    [1, 2],
  ];
  const shards = excluded.map((omit, index) => {
    const id = `h${String(index + 1).padStart(2, "0")}`;
    const random = randomStream(`${config.seed}:${id}`);
    const orders = permutations.flatMap((roles, j) =>
      Array.from({ length: omit.includes(j) ? 2 : 3 }, () => roles),
    );
    const units = shuffled(
      [
        ...orders.map((roles) => ({ kind: "triplet", roles })),
        ...Array.from({ length: config.aaPairsPerShard }, (_, j) => ({
          kind: "aa",
          roles: ["held", "held"],
          aa_labels: j % 2 ? ["y", "x"] : ["x", "y"],
        })),
      ],
      random,
    ).map((unit, j) => ({
      id: `${id}-u${String(j + 1).padStart(2, "0")}`,
      ...unit,
    }));
    return { id, units };
  });
  return {
    schema: config.schema,
    seed: config.seed,
    experiment_id: config.experimentId,
    roles: config.roles,
    counts: { shards: 8, triplets: 128, aa_pairs: 32, captures: 448 },
    shards,
  };
}
const bytes = () => `${JSON.stringify(makeSchedule(), null, 2)}\n`;
const digest = () => crypto.createHash("sha256").update(bytes()).digest("hex");
if (require.main === module) {
  const target = path.join(__dirname, "schedule.json.txt");
  if (process.argv.includes("--check")) {
    assert.equal(fs.readFileSync(target, "utf8"), bytes());
  } else if (process.argv.includes("--print")) {
    process.stdout.write(bytes());
  } else {
    throw new Error(
      "Use --check or --print; schedule publication belongs to the prospective freeze",
    );
  }
  if (!process.argv.includes("--print")) {
    process.stdout.write(`${digest()}  schedule.json.txt\n`);
  }
}
module.exports = { makeSchedule, bytes, digest, randomStream };
