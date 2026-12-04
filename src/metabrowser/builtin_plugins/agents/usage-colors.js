// The charts use the finished light and dark tones the shell supplies to Files Overview.
// Each view reserves model tones so range changes do not repaint familiar models.
import { groupKey } from "./usage-model.js";

/** @typedef {{family: string, strength: number}} UsageTone */

const coolHues = ["go", "python", "php"];
const warmHues = ["rust", "html", "java"];
// Names suggest rough size and cost, not prices. Separate bands preserve that
// ordering even when many models need additional shades inside the same tier.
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
function describeModel(group) {
  const name = group.model?.trim().toLowerCase().split(/[/:]/).at(-1);
  if (!name) {
    return null;
  }
  const family = name.match(/^(gpt|codex|o\d+|claude)(?:-|$)/)?.[1];
  const provider =
    family === "claude"
      ? "claude"
      : family
        ? "openai"
        : group.agent === "claude"
          ? "claude"
          : "openai";
  const tokens = name.split(/[-_.]+/);
  const tier = tokens.some((token) => /^(mini|nano|haiku|luna)$/.test(token))
    ? "compact"
    : tokens.some((token) => /^(opus|pro|max|astra)$/.test(token))
      ? "large"
      : "standard";
  // Release numbers do not create new lineages: gpt-5-sol and gpt-6-sol
  // prefer the same hue, while their exact logged identities reserve distinct tones.
  const lineage = tokens
    .filter((token) => !/^\d+$/.test(token))
    .map((token) => token.replace(/^o\d+$/, "o"))
    .join("-");
  return {
    hues: provider === "claude" ? warmHues : coolHues,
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
    // Use every hue before bisecting the remaining gaps inside this tier.
    const extra = round - 1;
    const level = Math.floor(Math.log2(extra));
    fraction = (2 * (extra - 2 ** level) + 1) / 2 ** (level + 1);
  }
  if (model.hash % 2) {
    fraction = 1 - fraction;
  }
  return {
    family: model.hues[(model.hue + probe * ((model.hash % 2) + 1)) % model.hues.length],
    strength: model.band[0] + (model.band[1] - model.band[0]) * fraction,
  };
}

/** @param {{agent: string, model: string | null}} group */
export function modelTone(group) {
  const model = describeModel(group);
  return model ? candidateTone(model, 0) : null;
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
  const colors = element.ownerDocument.defaultView?.METABROWSER_SETTINGS?.DISTRIBUTION_COLORS;
  const pair = tone && colors?.find(({ key }) => key === `family:${tone.family}`);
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
