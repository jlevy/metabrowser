// Load and validate a scenario and its target map: cli-animate's conventions (zod
// `strictObject`, errors that name the field, `$NAME` expansion; fdu
// packages/cli-animate/src/scenario.ts) with GUI verbs in place of terminal ones. The
// shape is followed; no code is borrowed.
//
// The files are SoftSchema artifacts (scenarios/README.md). A scenario is Markdown whose
// YAML frontmatter holds the script under the `scenario` envelope and whose body is prose
// for its readers; the target map is a pure-YAML artifact. The loader reads the YAML only,
// never the body, and checks the `softschema` block names the contract it understands. The
// zod models below are the source of the committed JSON Schemas (core/scenario-schema.mjs),
// which the `softschema` CLI validates the same files against.
//
// A scenario names targets and waits; the target map, one file per application, turns the
// names into selectors and readiness conditions, so a UI change is fixed in one place and a
// name the map lacks fails here, before anything is filmed.
import fs from "node:fs";
import path from "node:path";
import YAML from "yaml";
import { z } from "zod";

/** The contract a scenario file names in its `softschema` block, and its envelope key. */
export const SCENARIO_CONTRACT = "metabrowser.guidemo:Scenario/v1";
export const SCENARIO_ENVELOPE = "scenario";
/** The contract of the target map, a pure-YAML artifact whose payload is the document. */
export const TARGETS_CONTRACT = "metabrowser.guidemo:Targets/v1";

/** The verbs that send input. A step has at most one. */
const ACTIONS = /** @type {const} */ (["click", "hover", "type", "key", "scroll"]);

const Window = z.strictObject({
  width: z.number().int().positive(),
  height: z.number().int().positive(),
  scale: z.number().positive(),
  theme: z.enum(["light", "dark"]),
});

const Zoom = z.union([
  z.literal("out"),
  z.strictObject({ to: z.string().min(1), scale: z.number().min(1).max(4) }),
]);

const Step = z
  .strictObject({
    label: z.string().optional(),
    chapter: z.string().optional(),
    caption: z.string().optional(),
    click: z.string().optional(),
    hover: z.string().optional(),
    type: z.string().min(1).optional(),
    key: z.string().min(1).optional(),
    scroll: z.strictObject({ over: z.string().min(1), by: z.number() }).optional(),
    wait: z.string().optional(),
    hold: z.number().nonnegative().optional(),
    zoom: Zoom.optional(),
    only: z.string().optional(),
  })
  .refine((step) => ACTIONS.filter((verb) => step[verb] !== undefined).length <= 1, {
    message: `a step has at most one of ${ACTIONS.join(", ")}`,
  });

/** The backends a scenario runs on: headless Chrome, or the app's web view in the native
 * host (backends/macos/host.mjs). One scenario runs on either. */
const BACKENDS = /** @type {const} */ (["chrome", "macos"]);

/**
 * How the video is made, every field optional (`resolveVideo` gives the defaults). This is
 * the one place a scenario names its backend and camera; a flag of make.mjs or take.mjs
 * overrides it for a run.
 */
const Video = z.strictObject({
  backend: z.enum(BACKENDS).optional(),
  camera: z.string().min(1).optional(),
  frame: z.boolean().optional(),
  // Whether the stage draws its text overlays around the window: a margin with the chapter
  // and title above it and the key badges and captions below. Off, the video is the window
  // alone, edge to edge, with only the cursor and its click ripples drawn over it.
  overlays: z.boolean().optional(),
  // The video's base name: a file name without a directory or extension.
  output: z
    .string()
    .regex(/^[A-Za-z0-9][\w.-]*$/, "a file name: letters, digits, dot, dash, underscore")
    .optional(),
  // A still instead of a video: the take's last moment, the window alone on a transparent
  // background, written to this PNG, a path down from the repository's root. No segment
  // starts with a dot, so none is `.` or `..`; make.mjs also checks where it resolves
  // (`stillPath`).
  still: z
    .string()
    .regex(
      /^[\w-]+(\/[\w-][\w.-]*)*\.png$/,
      "a .png path down from the repository's root, no segment starting with a dot",
    )
    .optional(),
});

export const Scenario = z.strictObject({
  title: z.string().min(1),
  video: Video.optional(),
  target: z.strictObject({
    open: z.string().min(1),
    window: Window,
  }),
  targets: z.string().min(1),
  pointer: z.strictObject({ seed: z.number().int() }),
  typing: z.strictObject({ seed: z.number().int(), wpm: z.number().positive().optional() }),
  captions: z.strictObject({ min_seconds: z.number().positive() }).optional(),
  hygiene: z
    .strictObject({
      deny: z.array(z.string().min(1)).optional(),
      // An exact string the hygiene check masks before its word rules run, never its path
      // rules; the reason is what a reviewer reads to accept it.
      allow: z
        .array(z.strictObject({ text: z.string().min(1), reason: z.string().min(1) }))
        .optional(),
    })
    .optional(),
  lead_in: z.number().nonnegative().optional(),
  tail: z.number().nonnegative().optional(),
  steps: z.array(Step).min(1),
});

const TargetSpec = z.union([
  z.string().min(1),
  z.strictObject({
    selector: z.string().min(1),
    nth: z.string().optional(),
    // Only the matches whose text, trimmed, is this, whatever its case; `nth` counts them.
    text: z.string().min(1).optional(),
    at: z.tuple([z.number().min(0).max(1), z.number().min(0).max(1)]).optional(),
    // A layer drawn over the target that takes its input and finds what is under the
    // pointer itself, as a treemap's viewport does: a press that lands on it reaches the
    // target.
    under: z.string().min(1).optional(),
  }),
  z.strictObject({
    role: z.string().min(1),
    name: z.string().min(1),
    within: z.string().min(1),
    at: z.tuple([z.number().min(0).max(1), z.number().min(0).max(1)]).optional(),
  }),
]);

// A wait holds when every `present` selector matches, no `absent` selector does, no
// `absent_visible` selector matches anything on screen, and each `text` pair's selector
// matches an element whose text contains the pair's string, whatever its case.
const WaitSpec = z.strictObject({
  present: z.array(z.string().min(1)).optional(),
  absent: z.array(z.string().min(1)).optional(),
  absent_visible: z.array(z.string().min(1)).optional(),
  text: z.array(z.tuple([z.string().min(1), z.string().min(1)])).optional(),
});

export const TargetMap = z.strictObject({
  opened: z.array(z.string().min(1)),
  targets: z.record(z.string(), TargetSpec),
  waits: z.record(z.string(), WaitSpec),
  regions: z.record(z.string(), z.string().min(1)),
  busy: z.array(z.string().min(1)),
  reading: z.array(z.string().min(1)).default([]),
});

/**
 * @typedef {z.infer<typeof Scenario>} ScenarioData
 * @typedef {z.infer<typeof Step>} StepData
 * @typedef {z.infer<typeof Video>} VideoData
 * @typedef {z.infer<typeof TargetMap>} TargetMapData
 * @typedef {{name: string, args: string[]}} Reference a target or wait as a step names it:
 *   `tree.row(docs)` is the name `tree.row` with one argument.
 * @typedef {{file: string, scenario: ScenarioData, map: TargetMapData, mapFile: string}} Loaded
 */

/**
 * Parse the YAML of a SoftSchema artifact: the frontmatter of a Markdown file, or the whole
 * of a `.yaml` file. The Markdown body is never read.
 * @param {string} file
 * @returns {Record<string, any>}
 */
function readArtifact(file) {
  const text = fs.readFileSync(file, "utf8");
  let yamlText = text;
  if (!file.endsWith(".yaml")) {
    const match = /^---\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/.exec(text);
    if (!match) {
      throw new Error(`${file}: no YAML frontmatter; a scenario starts with a --- block`);
    }
    yamlText = match[1];
  }
  /** @type {unknown} */
  let raw;
  try {
    raw = YAML.parse(yamlText);
  } catch (error) {
    throw new Error(`${file}: ${/** @type {Error} */ (error).message}`);
  }
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
    throw new Error(`${file}: the YAML is not a mapping`);
  }
  return /** @type {Record<string, any>} */ (raw);
}

/**
 * The payload of an artifact: its `softschema` block must name `contract`, and with an
 * `envelope` the payload is that key's value, else the document less the block.
 * @param {string} file @param {string} contract @param {string | null} envelope
 * @returns {{payload: unknown, document: Record<string, any>}}
 */
function readPayload(file, contract, envelope) {
  const document = readArtifact(file);
  const meta = document.softschema;
  if (meta?.contract !== contract) {
    throw new Error(
      `${file}: the softschema block must name contract ${contract}, not ${JSON.stringify(meta?.contract ?? null)}`,
    );
  }
  if (envelope !== null) {
    if (meta.envelope !== envelope) {
      throw new Error(`${file}: the softschema block must name envelope ${envelope}`);
    }
    return { payload: document[envelope], document };
  }
  const { softschema: _meta, ...payload } = document;
  return { payload, document };
}

/**
 * @param {string} file @param {z.ZodType} schema @param {unknown} payload
 * @param {string} [where] what the payload is, for the message
 * @returns {any}
 */
function validate(file, schema, payload, where = "") {
  const parsed = schema.safeParse(payload);
  if (!parsed.success) {
    const issues = parsed.error.issues.map(
      (issue) => `  ${issue.path.join(".") || "(top level)"}: ${issue.message}`,
    );
    throw new Error(`${file} is not valid${where}:\n${issues.join("\n")}`);
  }
  return parsed.data;
}

/**
 * Split `name(arg, arg)` into its name and arguments. An argument is taken as written,
 * with the spaces around it trimmed; none may hold a comma or a parenthesis.
 * @param {string} reference
 * @returns {Reference}
 */
export function parseReference(reference) {
  const match = /^([\w.-]+)(?:\((.*)\))?$/.exec(reference.trim());
  if (!match) {
    throw new Error(`"${reference}" is not a name or name(argument)`);
  }
  const args = match[2] === undefined ? [] : match[2].split(",").map((arg) => arg.trim());
  return { name: match[1], args };
}

/**
 * Replace `$NAME` with its value from `variables`; an unset name is an error, never an
 * empty string.
 * @param {string} text @param {Record<string, string>} variables @param {string} where
 */
function expand(text, variables, where) {
  return text.replace(/\$([A-Z][A-Z0-9_]*)/g, (_whole, name) => {
    if (variables[name] === undefined) {
      throw new Error(`${where}: $${name} is not set`);
    }
    return variables[name];
  });
}

/**
 * Load a scenario and the target map it names, and check that every target and wait a
 * step names is in the map.
 * @param {string} file @param {Record<string, string>} variables
 * @returns {Loaded}
 */
export function loadScenario(file, variables) {
  const read = readPayload(file, SCENARIO_CONTRACT, SCENARIO_ENVELOPE);
  /** @type {ScenarioData} */
  const scenario = validate(file, Scenario, read.payload, ` under ${SCENARIO_ENVELOPE}:`);
  if (read.document.title !== undefined && read.document.title !== scenario.title) {
    throw new Error(`${file}: the frontmatter title and ${SCENARIO_ENVELOPE}.title differ`);
  }
  scenario.target.open = expand(scenario.target.open, variables, `${file} target.open`);
  const mapFile = path.resolve(path.dirname(file), scenario.targets);
  /** @type {TargetMapData} */
  const map = validate(mapFile, TargetMap, readPayload(mapFile, TARGETS_CONTRACT, null).payload);
  scenario.steps.forEach((step, index) => {
    const where = `${file} steps.${index}`;
    /** @type {[string, string | undefined][]} */
    const named = [
      ["click", step.click],
      ["hover", step.hover],
      ["scroll.over", step.scroll?.over],
      ["zoom.to", typeof step.zoom === "object" ? step.zoom.to : undefined],
    ];
    for (const [field, reference] of named) {
      if (reference !== undefined && map.targets[parseReference(reference).name] === undefined) {
        throw new Error(`${where}.${field}: no target "${reference}" in ${mapFile}`);
      }
    }
    if (step.wait !== undefined && map.waits[parseReference(step.wait).name] === undefined) {
      throw new Error(`${where}.wait: no wait "${step.wait}" in ${mapFile}`);
    }
  });
  for (const reference of map.opened) {
    if (map.waits[parseReference(reference).name] === undefined) {
      throw new Error(`${mapFile} opened: no wait "${reference}"`);
    }
  }
  return { file, scenario, map, mapFile };
}

/**
 * The steps a backend runs: those with no `only`, and those whose `only` names it.
 * @param {ScenarioData} scenario @param {string} backend
 * @returns {StepData[]}
 */
export function stepsFor(scenario, backend) {
  return scenario.steps.filter((step) => step.only === undefined || step.only === backend);
}

/** The camera a scenario gets when it names none, by backend. `window-frame` is chosen by
 * `video.frame: true` instead. */
const DEFAULT_CAMERA = { chrome: "jpeg", macos: "window" };

/**
 * Which backend films with the camera of this name, or null for `none`, which films
 * neither. The names are the forms `cameraNamed` (take.mjs) accepts; it builds the
 * camera, and this decides only where the name belongs.
 * @param {string} name
 * @returns {"chrome" | "macos" | null}
 */
export function cameraBackend(name) {
  if (name === "none") {
    return null;
  }
  if (/^(window|window-frame)(-png|-q\d+)?$/.test(name) || /^snapshot(-png|-q\d+)?$/.test(name)) {
    return "macos";
  }
  if (/^(jpeg(-q\d+)?|png|stepped|stepped-main-thread)$/.test(name)) {
    return "chrome";
  }
  throw new Error(
    `unknown camera "${name}"; choose none, jpeg, jpeg-qN, png, stepped, or stepped-main-thread for chrome, or window, window-frame (each with -qN or -png), snapshot, snapshot-qN, or snapshot-png for macos`,
  );
}

/**
 * @typedef {{backend: "chrome" | "macos", camera: string, frame: boolean, overlays: boolean,
 *   output: string, still: string | null}} Video
 *   The video a scenario makes, every default filled in. `frame` is whether the camera
 *   draws the macOS window frame, false off macOS; `overlays` whether the stage draws its
 *   margin and text overlays, true unless the scenario or a flag turns them off; `still` is
 *   the PNG a still scenario writes, from the repository's root, or null for a video.
 */

/**
 * The video a scenario describes: its `video:` block, then `overrides` (the flags of a run)
 * on top, then the defaults. An override of the backend drops the block's camera and
 * frame, which were for the other backend; an override of the camera drops the block's
 * frame, and an override of the frame drops the block's camera, so a flag never collides
 * with the field it replaces. Impossible combinations are errors that say how to fix them.
 * @param {string} file the scenario's path, for its stem and for error messages
 * @param {VideoData | undefined} block
 * @param {Partial<VideoData>} [overrides]
 * @returns {Video}
 */
export function resolveVideo(file, block = {}, overrides = {}) {
  const name = path.basename(file);
  const backend = overrides.backend ?? block.backend ?? "chrome";
  const sameBackend = overrides.backend === undefined || overrides.backend === block.backend;
  let camera = overrides.camera ?? (overrides.frame === undefined ? block.camera : undefined);
  let frame = overrides.frame ?? (overrides.camera === undefined ? block.frame : undefined);
  if (!sameBackend) {
    camera = overrides.camera;
    frame = overrides.frame;
  }
  // A block's output names its own backend's video, so another backend gets its own name.
  const output =
    overrides.output ??
    (sameBackend ? block.output : undefined) ??
    `${path.parse(file).name}-${backend}`;
  if (!/^[A-Za-z0-9][\w.-]*$/.test(output)) {
    throw new Error(`${name}: output "${output}" is not a file name`);
  }
  const still = block.still ?? null;
  const overlays = overrides.overlays ?? block.overlays ?? true;
  if (camera !== undefined) {
    const owner = cameraBackend(camera);
    if (owner !== null && owner !== backend) {
      throw new Error(
        `${name}: camera ${camera} films the ${owner} backend, not ${backend}; ` +
          `choose a ${backend} camera (${DEFAULT_CAMERA[backend]}) or the ${owner} backend`,
      );
    }
  }
  if (backend === "chrome") {
    if (frame !== undefined) {
      throw new Error(
        `${name}: frame is the macOS window frame and has no meaning on the chrome backend; ` +
          "drop it or use the macos backend",
      );
    }
    return {
      backend,
      camera: camera ?? DEFAULT_CAMERA.chrome,
      frame: false,
      overlays,
      output,
      still,
    };
  }
  if (camera === undefined) {
    camera = frame === true ? "window-frame" : DEFAULT_CAMERA.macos;
  } else if (frame === true && !camera.startsWith("window")) {
    // Only a frame needs a window camera: no frame agrees with a camera that draws none, as
    // make.mjs's `--no-frame` beside the snapshot camera does.
    throw new Error(
      `${name}: frame needs a window camera, and ${camera} is not one; ` +
        "use window or window-frame, or drop frame",
    );
  } else if (
    frame !== undefined &&
    camera.startsWith("window") &&
    camera.startsWith("window-frame") !== frame
  ) {
    throw new Error(`${name}: frame ${frame} contradicts camera ${camera}; drop one of them`);
  }
  return { backend, camera, frame: camera.startsWith("window-frame"), overlays, output, still };
}

/**
 * Where a still scenario's PNG is written: `still`, a path from `root`, the repository's
 * root. The schema refuses a `.` or `..` segment; this refuses whatever else would resolve
 * outside the root, so a scenario cannot write a file anywhere else.
 * @param {string} root @param {string} still
 * @returns {string}
 */
export function stillPath(root, still) {
  const file = path.resolve(root, still);
  const inside = path.relative(root, file);
  if (
    inside === "" ||
    inside === ".." ||
    inside.startsWith(`..${path.sep}`) ||
    path.isAbsolute(inside)
  ) {
    throw new Error(`still ${still} is outside the repository`);
  }
  return file;
}
