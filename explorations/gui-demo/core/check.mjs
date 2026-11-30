// What can be wrong with a scenario, and what it will do, found from its file alone: the
// checks behind `make.mjs --check`, which start no browser and no host.
import { keyForCharacter, keyForName } from "../backends/chrome/driver.mjs";
import { parseReference, stepsFor } from "./scenario.mjs";
import { averageInterval, DEFAULT_PROFILE } from "./typing.mjs";

/** @typedef {import("./scenario.mjs").Loaded} Loaded */

/**
 * Everything about a loaded scenario that can be wrong before anything is filmed, beyond
 * what the schema and `loadScenario` already reject: the argument counts of references,
 * keys and typed characters the driver cannot press, empty text, and a zoom out with no
 * zoom in. Returns the problems, empty when the scenario is sound.
 * @param {Loaded} loaded @param {"chrome" | "macos"} backend the backend whose steps count
 * @returns {string[]}
 */
export function checkScenario(loaded, backend) {
  /** @type {string[]} */
  const problems = [];
  const { file, map } = loaded;
  /**
   * The highest `$N` a target or wait uses, which the reference must supply.
   * @param {unknown} spec
   */
  const needed = (spec) =>
    Math.max(0, ...[...JSON.stringify(spec).matchAll(/\$(\d+)/g)].map((m) => Number(m[1])));
  let zoomed = false;
  stepsFor(loaded.scenario, backend).forEach((step, index) => {
    const where = `${file} step ${index + 1}`;
    /** @type {[string, string, "targets" | "waits"][]} */
    const references = [];
    for (const field of /** @type {const} */ (["click", "hover"])) {
      if (step[field] !== undefined) {
        references.push([field, step[field], "targets"]);
      }
    }
    if (step.scroll !== undefined) {
      references.push(["scroll.over", step.scroll.over, "targets"]);
    }
    if (typeof step.zoom === "object") {
      references.push(["zoom.to", step.zoom.to, "targets"]);
    }
    if (step.wait !== undefined) {
      references.push(["wait", step.wait, "waits"]);
    }
    for (const [field, reference, table] of references) {
      const { name, args } = parseReference(reference);
      const want = needed(map[table][name]);
      if (args.length < want) {
        problems.push(`${where} ${field}: ${name} needs ${want} argument(s), got ${args.length}`);
      }
    }
    if (step.key !== undefined) {
      try {
        keyForName(step.key);
      } catch (error) {
        problems.push(`${where} key: ${/** @type {Error} */ (error).message}`);
      }
    }
    for (const character of step.type ?? "") {
      try {
        keyForCharacter(character);
      } catch (error) {
        problems.push(`${where} type: ${/** @type {Error} */ (error).message}`);
      }
    }
    for (const field of /** @type {const} */ (["caption", "chapter"])) {
      if (step[field] !== undefined && step[field].trim() === "") {
        problems.push(`${where} ${field}: is empty`);
      }
    }
    if (step.zoom === "out" && !zoomed) {
      problems.push(`${where} zoom: out with no earlier zoom in`);
    }
    if (step.zoom !== undefined) {
      zoomed = step.zoom !== "out";
    }
  });
  return problems;
}

/**
 * What a scenario will do, from the file alone: its steps, chapters, captions and zooms,
 * and a lower bound on its length, the lead-in, holds, typing at the profile's mean
 * pace, and tail. Waits and the camera's own pace add to it, so it is a floor.
 * @param {Loaded} loaded @param {"chrome" | "macos"} backend
 * @returns {{steps: number, chapters: string[], captions: number, zooms: number, minSeconds: number}}
 */
export function summarize(loaded, backend) {
  const { scenario } = loaded;
  const steps = stepsFor(scenario, backend);
  const pace = averageInterval({
    ...DEFAULT_PROFILE,
    wpm: scenario.typing.wpm ?? DEFAULT_PROFILE.wpm,
  });
  let seconds = (scenario.lead_in ?? 0) + (scenario.tail ?? 0);
  for (const step of steps) {
    seconds += (step.hold ?? 0) + (step.type?.length ?? 0) * pace;
  }
  return {
    steps: steps.length,
    chapters: steps.flatMap((step) => (step.chapter === undefined ? [] : [step.chapter])),
    captions: steps.filter((step) => step.caption !== undefined).length,
    zooms: steps.filter((step) => typeof step.zoom === "object").length,
    minSeconds: Math.round(seconds * 10) / 10,
  };
}
