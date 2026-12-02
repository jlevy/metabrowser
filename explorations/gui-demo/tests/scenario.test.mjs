// core/scenario.mjs: a valid scenario loads, and the mistakes an author can make are
// refused with a message that names the field, before anything is filmed.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, test } from "node:test";
import {
  cameraBackend,
  loadScenario,
  parseReference,
  resolveVideo,
  stepsFor,
  stillPath,
} from "../core/scenario.mjs";

const root = fs.mkdtempSync(path.join(os.tmpdir(), "gui-demo-scenario-"));
after(() => fs.rmSync(root, { recursive: true, force: true }));

const MAP = `
softschema:
  contract: metabrowser.guidemo:Targets/v1
opened: [ready]
targets:
  tree.row: "[data-row]"
  palette.dialog: "#palette"
waits:
  ready: { present: ["#app"] }
  tree.open: { present: ["[data-open]"] }
regions: { tree: "#tree" }
busy: [".spinner"]
`;

/**
 * A scenario file: the script under the `scenario` envelope of the frontmatter, then prose.
 * @param {string} steps the YAML of the steps, indented by two @param {string} [header]
 *   extra envelope fields, written at the top level of the script
 */
function scenarioText(steps, header = "") {
  const script = `
title: "A demo"
target:
  open: $CORPUS/docs
  window: { width: 800, height: 600, scale: 2, theme: light }
targets: targets.yaml
pointer: { seed: 1 }
typing: { seed: 2 }
${header}
steps:
${steps}
`;
  const indented = script
    .split("\n")
    .map((line) => (line === "" ? line : `  ${line}`))
    .join("\n");
  return `---
softschema:
  contract: metabrowser.guidemo:Scenario/v1
  envelope: scenario
scenario:${indented}
---

Prose the loader never reads: title: [unclosed
`;
}

let counter = 0;
/**
 * Write a scenario and a map into a fresh directory and load it.
 * @param {string} text @param {string} [map]
 */
function load(text, map = MAP, variables = { CORPUS: "/corpus" }) {
  const dir = fs.mkdtempSync(path.join(root, `case${counter++}-`));
  fs.writeFileSync(path.join(dir, "targets.yaml"), map);
  const file = path.join(dir, "scenario.md");
  fs.writeFileSync(file, text);
  return loadScenario(file, variables);
}

describe("loadScenario", () => {
  test("loads a valid scenario and expands $VARIABLES", () => {
    const loaded = load(
      scenarioText(`
  - chapter: Files
    caption: hello
    hold: 1
  - click: tree.row(docs)
    wait: tree.open(docs)
  - zoom: { to: palette.dialog, scale: 1.5 }
`),
    );
    assert.equal(loaded.scenario.target.open, "/corpus/docs");
    assert.equal(loaded.scenario.steps.length, 3);
    assert.equal(loaded.map.targets["palette.dialog"], "#palette");
  });

  test("refuses an unset $VARIABLE rather than leaving it empty", () => {
    assert.throws(() => load(scenarioText("  - hold: 1"), MAP, {}), /\$CORPUS is not set/);
  });

  test("refuses an unknown verb, naming the field", () => {
    assert.throws(() => load(scenarioText("  - jump: tree.row")), /steps\.0.*jump/s);
  });

  test("refuses a step with two input verbs", () => {
    assert.throws(
      () => load(scenarioText("  - click: tree.row\n    hover: tree.row")),
      /at most one of/,
    );
  });

  test("refuses an unknown backend", () => {
    assert.throws(
      () => load(scenarioText("  - hold: 1", "video: { backend: firefox }")),
      /video\.backend/,
    );
  });

  test("refuses a missing required field", () => {
    const text = scenarioText("  - hold: 1").replace('  title: "A demo"\n', "");
    assert.throws(() => load(text), /title/);
  });

  test("refuses an empty step list", () => {
    assert.throws(() => load(scenarioText("  []")), /steps/);
  });

  test("refuses an unknown target, naming the step, field, and name", () => {
    assert.throws(
      () => load(scenarioText("  - hold: 1\n  - click: nowhere.row(x)")),
      /steps\.1\.click: no target "nowhere\.row\(x\)"/,
    );
  });

  test("refuses an unknown target in a scroll or a zoom", () => {
    assert.throws(
      () => load(scenarioText("  - scroll: { over: nowhere, by: 100 }")),
      /steps\.0\.scroll\.over/,
    );
    assert.throws(
      () => load(scenarioText("  - zoom: { to: nowhere, scale: 2 }")),
      /steps\.0\.zoom\.to/,
    );
  });

  test("refuses an unknown wait", () => {
    assert.throws(
      () => load(scenarioText("  - click: tree.row(a)\n    wait: gone")),
      /steps\.0\.wait: no wait "gone"/,
    );
  });

  test("refuses a target map whose opened wait is not defined", () => {
    const map = MAP.replace("opened: [ready]", "opened: [missing]");
    assert.throws(() => load(scenarioText("  - hold: 1"), map), /opened: no wait "missing"/);
  });

  test("refuses a zoom scale outside the supported range", () => {
    assert.throws(
      () => load(scenarioText("  - zoom: { to: palette.dialog, scale: 40 }")),
      /steps\.0\.zoom/,
    );
  });

  test("refuses text that is not YAML, naming the file", () => {
    assert.throws(() => load("---\ntitle: [unclosed\n---\n"), /scenario\.md/);
  });

  test("refuses a file with no frontmatter", () => {
    assert.throws(() => load("# Just prose\n"), /no YAML frontmatter/);
  });

  test("refuses a softschema block that names another contract or envelope", () => {
    const text = scenarioText("  - hold: 1");
    assert.throws(
      () => load(text.replace("Scenario/v1", "Other/v1")),
      /must name contract metabrowser\.guidemo:Scenario\/v1/,
    );
    assert.throws(() => load(text.replace("envelope: scenario", "envelope: other")), /envelope/);
  });

  test("refuses a target map that names no contract", () => {
    assert.throws(
      () => load(scenarioText("  - hold: 1"), MAP.replace(/softschema:\n.*\n/, "")),
      /Targets\/v1/,
    );
  });

  test("never reads the body, and refuses a title that differs from the frontmatter's", () => {
    const text = scenarioText("  - hold: 1");
    assert.equal(load(text).scenario.title, "A demo");
    assert.throws(
      () => load(text.replace("---\nsoftschema", "---\ntitle: Other\nsoftschema")),
      /title/,
    );
  });
});

describe("parseReference", () => {
  test("splits a name from its arguments", () => {
    assert.deepEqual(parseReference("tree.row(docs/a.md, b)"), {
      name: "tree.row",
      args: ["docs/a.md", "b"],
    });
    assert.deepEqual(parseReference("palette.open"), { name: "palette.open", args: [] });
  });

  test("refuses text that is neither", () => {
    assert.throws(() => parseReference("tree row"), /not a name/);
  });
});

describe("stepsFor", () => {
  test("keeps steps with no `only` and those naming the backend", () => {
    const { scenario } = load(
      scenarioText(`
  - hold: 1
  - hold: 2
    only: macos
  - hold: 3
    only: chrome
`),
    );
    assert.deepEqual(
      stepsFor(scenario, "chrome").map((step) => step.hold),
      [1, 3],
    );
    assert.deepEqual(
      stepsFor(scenario, "macos").map((step) => step.hold),
      [1, 2],
    );
  });
});

describe("video block", () => {
  test("loads with every field optional, and refuses unknown or malformed ones", () => {
    const ok = load(scenarioText("  - hold: 1", "video: { backend: macos, frame: true }"));
    assert.equal(ok.scenario.video?.backend, "macos");
    assert.throws(() => load(scenarioText("  - hold: 1", "video: { fps: 30 }")), /video/);
    assert.throws(
      () => load(scenarioText("  - hold: 1", "video: { output: ../escape }")),
      /video\.output/,
    );
  });

  test("a still is a .png path down from the repository's root, with no . or .. segment", () => {
    const ok = load(scenarioText("  - hold: 1", "video: { still: attic/gui-demo/home.png }"));
    assert.equal(ok.scenario.video?.still, "attic/gui-demo/home.png");
    for (const still of [
      "images/../../x.png",
      "images/./x.png",
      "../x.png",
      "/tmp/x.png",
      "x.jpg",
    ]) {
      assert.throws(
        () => load(scenarioText("  - hold: 1", `video: { still: "${still}" }`)),
        /video\.still/,
        still,
      );
    }
  });
});

describe("resolveVideo", () => {
  test("a scenario that says nothing films on chrome, named for its file and backend", () => {
    const video = resolveVideo("/x/quick.yaml");
    assert.equal(video.backend, "chrome");
    assert.equal(video.frame, false);
    assert.equal(video.output, "quick-chrome");
    assert.equal(cameraBackend(video.camera), "chrome");
  });

  test("overlays are drawn unless the block or a flag turns them off", () => {
    assert.equal(resolveVideo("/x/a.yaml").overlays, true);
    assert.equal(resolveVideo("/x/a.yaml", { overlays: false }).overlays, false);
    assert.equal(resolveVideo("/x/a.yaml", { overlays: false }, { overlays: true }).overlays, true);
  });

  test("the default camera belongs to the backend", () => {
    assert.equal(cameraBackend(resolveVideo("/x/a.yaml", { backend: "macos" }).camera), "macos");
  });

  test("a macos window frame is the window-frame camera, and the two agree", () => {
    const video = resolveVideo("/x/a.yaml", { backend: "macos", frame: true });
    assert.equal(video.frame, true);
    assert.match(video.camera, /^window-frame/);
  });

  test("a flag overrides the block, and a backend override drops the other backend's camera", () => {
    const block = /** @type {const} */ ({ backend: "macos", camera: "snapshot" });
    const video = resolveVideo("/x/a.yaml", block, { backend: "chrome" });
    assert.equal(video.backend, "chrome");
    assert.equal(cameraBackend(video.camera), "chrome");
  });

  test("refuses a camera that belongs to the other backend, saying how to fix it", () => {
    assert.throws(
      () => resolveVideo("/x/a.yaml", { backend: "chrome", camera: "snapshot" }),
      /films the macos backend, not chrome/,
    );
  });

  test("refuses a window frame on chrome, and a contradiction on macos", () => {
    assert.throws(() => resolveVideo("/x/a.yaml", { frame: true }), /no meaning on the chrome/);
    assert.throws(
      () => resolveVideo("/x/a.yaml", { backend: "macos", camera: "window", frame: true }),
      /contradicts/,
    );
  });

  test("takes no frame with a camera that draws none, as make.mjs passes it to take.mjs", () => {
    // make.mjs resolves the video, then hands take.mjs its camera and `--no-frame`.
    const video = resolveVideo(
      "/x/a.yaml",
      { backend: "chrome" },
      {
        backend: "macos",
        camera: "snapshot",
        frame: false,
      },
    );
    assert.equal(video.camera, "snapshot");
    assert.equal(video.frame, false);
    assert.throws(
      () => resolveVideo("/x/a.yaml", { backend: "macos", camera: "snapshot", frame: true }),
      /frame needs a window camera/,
    );
  });

  test("refuses an output that is not a file name", () => {
    assert.throws(() => resolveVideo("/x/a.yaml", {}, { output: "a/b" }), /not a file name/);
  });
});

describe("cameraBackend", () => {
  test("none belongs to no backend, and an unknown camera is refused with the choices", () => {
    assert.equal(cameraBackend("none"), null);
    assert.throws(() => cameraBackend("webcam"), /unknown camera "webcam"/);
  });
});

describe("stillPath", () => {
  test("is the still's path under the root", () => {
    assert.equal(stillPath("/repo", "images/a.png"), path.join("/repo", "images", "a.png"));
    assert.equal(stillPath("/repo", "images/..a.png"), path.join("/repo", "images", "..a.png"));
  });

  test("refuses a still that resolves outside the root", () => {
    for (const still of ["images/../../x.png", "../x.png", "/elsewhere/x.png", "."]) {
      assert.throws(() => stillPath("/repo", still), /outside the repository/, still);
    }
  });
});

describe("hygiene block", () => {
  test("allows an exact string only with a reason, and needs no deny list", () => {
    const ok = load(
      scenarioText(
        "  - hold: 1",
        'hygiene: { allow: [{ text: "{ name: Ada }", reason: "the corpus\'s public authorship" }] }',
      ),
    );
    assert.deepEqual(ok.scenario.hygiene?.allow, [
      { text: "{ name: Ada }", reason: "the corpus's public authorship" },
    ]);
    for (const hygiene of [
      'hygiene: { allow: [{ text: "Ada" }] }',
      'hygiene: { allow: [{ text: "Ada", reason: "" }] }',
      'hygiene: { allow: [{ text: "", reason: "why" }] }',
      'hygiene: { allow: ["Ada"] }',
    ]) {
      assert.throws(() => load(scenarioText("  - hold: 1", hygiene)), /hygiene\.allow/, hygiene);
    }
  });
});
