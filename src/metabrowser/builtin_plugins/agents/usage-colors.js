// Three-arc OKLCH model palette backed by the shell's file-type distribution colors.
// Claude occupies warm hues (rose/amber/yellow), Gemini & Antigravity occupy botanical
// hues (green/jade/teal), and OpenAI & Codex occupy cool hues (cerulean/indigo/violet).
// Each mounted view reserves distinct tones so range changes never repaint known models.
import { agentLabel } from "./support.js";
import { groupKey } from "./usage-model.js";

/** @typedef {{family: string, strength: number}} UsageTone */
/** @typedef {Pick<import("./usage-model.js").Group, "agent" | "model">} UsageModel */

// Interleaved within each disjoint hue arc so early reservations jump clearly in hue:
// - Claude (warm, 339°–102°): erlang, rust, javascript, scala, sqlite
// - Gemini / Antigravity (botanical, 135°–188°): shell, vue, dart, open-document, org
// - OpenAI / Codex (cool, 223°–315°): go, php, elixir, python, csharp
const warmHues = ["erlang", "rust", "javascript", "scala", "sqlite"];
const botanicalHues = ["shell", "vue", "dart", "open-document", "org"];
const coolHues = ["go", "php", "elixir", "python", "csharp"];

// Shared tint bands suggest rough model class without implying prices.
const tierBands = /** @type {const} */ ({
  compact: [48, 62],
  standard: [70, 84],
  large: [90, 100],
});

/** @param {string} name */
function hashName(name) {
  let hash = 0;
  for (const character of name) {
    hash = (Math.imul(hash, 31) + character.charCodeAt(0)) >>> 0;
  }
  return hash;
}

/** @param {{agent: string, model: string | null}} group */
export function describeModel(group) {
  const name = group.model?.trim().toLowerCase().split(/[/:]/).at(-1);
  if (!name) {
    return null;
  }
  const family = name.match(/^(gpt|codex|o\d+|claude|gemini|gemma|imagen|veo)(?:-|$)/)?.[1];
  /** @type {"claude" | "gemini" | "openai"} */
  let provider;
  if (family === "claude") {
    provider = "claude";
  } else if (family === "gemini" || family === "gemma" || family === "imagen" || family === "veo") {
    provider = "gemini";
  } else if (family) {
    provider = "openai";
  } else if (group.agent === "claude") {
    provider = "claude";
  } else if (group.agent === "gemini" || group.agent === "antigravity") {
    provider = "gemini";
  } else {
    provider = "openai";
  }
  const tokens = name.split(/[-_.]+/);
  const tier = tokens.some((token) => /^(mini|nano|haiku|flash|lite|luna)$/.test(token))
    ? "compact"
    : tokens.some((token) => /^(opus|pro|max|ultra|astra)$/.test(token))
      ? "large"
      : "standard";
  // Release numbers do not create new lineages: gpt-5-sol and gpt-6-sol prefer the same
  // hue while their exact logged identities still reserve distinct tones.
  const lineage = tokens
    .filter((token) => !/^\d+$/.test(token))
    .map((token) => token.replace(/^o\d+$/, "o"))
    .join("-");
  const hues = provider === "claude" ? warmHues : provider === "gemini" ? botanicalHues : coolHues;
  return {
    provider,
    hues,
    band: tierBands[tier],
    hue: hashName(lineage),
    hash: hashName(name),
  };
}

/** @param {NonNullable<ReturnType<typeof describeModel>>} model @param {number} probe */
function candidateTone(model, probe) {
  const round = Math.floor(probe / model.hues.length);
  let fraction = round === 1 ? 0 : round === 2 ? 1 : 0.5;
  if (round > 2) {
    const extra = round - 1;
    const level = Math.floor(Math.log2(extra));
    fraction = (2 * (extra - 2 ** level) + 1) / 2 ** (level + 1);
  }
  if (model.hash % 2) {
    fraction = 1 - fraction;
  }
  const direction = model.hash % 2 ? -1 : 1;
  const index =
    (model.hue + model.hues.length + direction * (probe % model.hues.length)) % model.hues.length;
  return {
    family: model.hues[index],
    strength: model.band[0] + (model.band[1] - model.band[0]) * fraction,
  };
}

/** @param {{agent: string, model: string | null}} group */
export function modelTone(group) {
  const model = describeModel(group);
  return model ? candidateTone(model, 0) : null;
}

/** Model IDs stand alone unless visible providers share that exact name.
 * @param {UsageModel} group @param {ReadonlyArray<UsageModel>} [visible] */
export function usageModelLabel(group, visible = []) {
  if (!group.model) {
    return agentLabel(group.agent);
  }
  const ambiguous = visible.some(
    (other) => other.model === group.model && other.agent !== group.agent,
  );
  return ambiguous ? `${group.model} (${agentLabel(group.agent)})` : group.model;
}

/** Reserve distinct tones for the lifetime of a mounted history view. */
export function createModelTones() {
  /** @type {Map<string, UsageTone>} */
  const assigned = new Map();
  /** @type {Set<string>} */
  const occupied = new Set();
  /** @param {ReadonlyArray<Pick<import("./usage-model.js").Group, "agent" | "model">>} groups */
  function assign(groups) {
    const pending = [...groups].sort((a, b) => {
      const left = groupKey(a);
      const right = groupKey(b);
      return left < right ? -1 : left > right ? 1 : 0;
    });
    for (const group of pending) {
      const key = groupKey(group);
      const model = assigned.has(key) ? null : describeModel(group);
      if (!model) {
        continue;
      }
      for (let probe = 0; ; probe++) {
        const tone = candidateTone(model, probe);
        const slot = JSON.stringify(tone);
        if (!occupied.has(slot)) {
          occupied.add(slot);
          assigned.set(key, tone);
          break;
        }
      }
    }
    return new Map(groups.map((group) => [groupKey(group), assigned.get(groupKey(group)) ?? null]));
  }
  return {
    assign,
    clear() {
      assigned.clear();
      occupied.clear();
    },
  };
}

/** @param {HTMLElement} element @param {UsageTone | null} tone */
export function paintUsageTone(element, tone) {
  const sdk = element.ownerDocument.defaultView?.metabrowser;
  const pair = tone && sdk?.fileTypes?.distributionColor(`family:${tone.family}`);
  element.classList.toggle("mb-distribution-mark", Boolean(pair));
  element.classList.toggle("mb-distribution-other", !pair);
  if (!pair || !tone) {
    element.style.removeProperty("--mb-distribution-color-light");
    element.style.removeProperty("--mb-distribution-color-dark");
    return;
  }
  for (const theme of /** @type {const} */ (["light", "dark"])) {
    const shade = pair[theme];
    element.style.setProperty(
      `--mb-distribution-color-${theme}`,
      tone.strength === 100 ? shade : `color-mix(in oklab, ${shade} ${tone.strength}%, var(--bg))`,
    );
  }
}
