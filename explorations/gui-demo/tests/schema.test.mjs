// The committed JSON Schemas match the zod models (core/scenario-schema.mjs), and the
// scenarios and target map in the repository load.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, test } from "node:test";
import { fileURLToPath } from "node:url";
import { checkScenario } from "../core/check.mjs";
import { loadScenario } from "../core/scenario.mjs";
import { SCHEMAS, schemaText } from "../core/scenario-schema.mjs";

const SCENARIOS = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "scenarios");

describe("committed schemas", () => {
  for (const schema of SCHEMAS) {
    test(`${schema.file} is what the model generates`, () => {
      const committed = fs.readFileSync(path.join(SCENARIOS, schema.file), "utf8");
      assert.equal(
        committed,
        schemaText(schema),
        `${schema.file} is stale: run node explorations/gui-demo/core/scenario-schema.mjs --write`,
      );
    });
  }
});

describe("scenarios in the repository", () => {
  const files = fs
    .readdirSync(SCENARIOS)
    .filter((name) => name.endsWith(".md") && name !== "README.md");
  test("there are some", () => {
    assert.ok(files.length >= 2);
  });
  for (const name of files) {
    test(`${name} loads and checks clean`, () => {
      const loaded = loadScenario(path.join(SCENARIOS, name), { DEMO_CORPUS: "/corpus" });
      const backend = loaded.scenario.video?.backend ?? "chrome";
      assert.deepEqual(checkScenario(loaded, backend), []);
    });
  }
});
