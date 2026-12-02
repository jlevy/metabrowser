// The committed JSON Schemas of the scenario and the target map, generated from the zod
// models in core/scenario.mjs, which stay the one source of what a file may hold. The
// `softschema` CLI validates the same files against these schemas (the pytest
// tests/test_gui_demo_softschema.py), so the Node loader and the CLI cannot disagree
// without a test failing.
//
//   node explorations/gui-demo/core/scenario-schema.mjs --write   regenerate both files
//   node explorations/gui-demo/core/scenario-schema.mjs --check   fail if either is stale
//
// Run `--write` after any change to `Scenario` or `TargetMap`; the node test
// tests/schema.test.mjs runs `--check`'s comparison on every `make test`.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import YAML from "yaml";
import { z } from "zod";
import { SCENARIO_CONTRACT, Scenario, TARGETS_CONTRACT, TargetMap } from "./scenario.mjs";

const SCENARIOS = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "scenarios");

/**
 * The committed schemas: file name, the model, the contract it names, and its title.
 * @type {{file: string, model: z.ZodType, contract: string, title: string}[]}
 */
export const SCHEMAS = [
  { file: "scenario.schema.yaml", model: Scenario, contract: SCENARIO_CONTRACT, title: "Scenario" },
  { file: "targets.schema.yaml", model: TargetMap, contract: TARGETS_CONTRACT, title: "Targets" },
];

/**
 * The text of one schema file.
 * @param {{model: z.ZodType, contract: string, title: string}} schema
 * @returns {string}
 */
export function schemaText({ model, contract, title }) {
  const { $schema, ...body } = /** @type {Record<string, any>} */ (
    z.toJSONSchema(model, { target: "draft-2020-12", io: "input" })
  );
  const header = [
    "# Generated from the zod model in core/scenario.mjs by core/scenario-schema.mjs.",
    "# Do not edit: change the model, then run that script with --write.",
  ].join("\n");
  const document = { $schema, $id: contract, title, ...body };
  return `${header}\n${YAML.stringify(document, { lineWidth: 0 })}`;
}

/** @param {string[]} argv */
function main(argv) {
  const write = argv.includes("--write");
  if (!write && !argv.includes("--check")) {
    console.error("usage: scenario-schema.mjs --write | --check");
    return 2;
  }
  let stale = 0;
  for (const schema of SCHEMAS) {
    const file = path.join(SCENARIOS, schema.file);
    const text = schemaText(schema);
    if (write) {
      fs.writeFileSync(file, text);
      console.log(`wrote ${path.relative(process.cwd(), file)}`);
    } else if (!fs.existsSync(file) || fs.readFileSync(file, "utf8") !== text) {
      console.error(`${path.relative(process.cwd(), file)} is stale: run with --write`);
      stale += 1;
    }
  }
  return stale === 0 ? 0 : 1;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  process.exitCode = main(process.argv.slice(2));
}
