// Build the corpus, then run the scenario once from an empty cache against GitHub with the
// developer's signed-in `gh`, so that every pull-request record, list, and comparison a
// take reads is in the demo's own cache. Every take then starts from a copy of that cache,
// whether it reaches GitHub (`--github live`) or not (`--github cache`).
//
//   node explorations/gui-demo/setup.mjs [--scenario FILE]
//
// Nothing here touches the developer's cache, configuration, or recent targets: the
// server's directories are under the demo home, outside this checkout (corpus.mjs).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { buildCorpus, clearCache, HERE, keepCache, OUT } from "./corpus.mjs";
import { runBounded } from "./lifecycle.mjs";
import { option, runTake } from "./take.mjs";

// The bound on the setup: a clone of the corpus, the first fetch of the repository's
// pull-request list, and one run of the scenario. It took 50 to 70 s here.
export const SETUP_BOUND_MS = 300000;

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await runBounded(SETUP_BOUND_MS, async () => {
    const argv = process.argv.slice(2);
    const scenario = path.resolve(
      option(argv, "--scenario", path.join(HERE, "scenarios/quick.md")),
    );
    const corpus = buildCorpus();
    console.log(
      `corpus: HEAD at ${corpus.commit.slice(0, 10)}${corpus.created ? " (cloned)" : ""}`,
    );
    clearCache();
    const { ok, receipt } = await runTake({
      scenario,
      out: path.join(OUT, "takes", "setup-online"),
      camera: null,
      github: "live",
      fresh: true,
      log: (line) => console.log(line),
    });
    if (!ok) {
      throw new Error(
        `the online run failed, so no cache was kept:\n  ${receipt.failures.join("\n  ")}`,
      );
    }
    keepCache();
    const kept = {
      kind: "gui-demo.setup",
      at: new Date().toISOString(),
      corpus,
      steps: receipt.steps,
    };
    fs.writeFileSync(path.join(OUT, "setup.json"), `${JSON.stringify(kept, null, 2)}\n`);
    console.log("setup ok: the cache is kept for takes to start from");
  });
}
