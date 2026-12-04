// The charts use the finished light and dark tones the shell supplies to Files Overview.
// Model identity chooses a related shade without depending on the current chart range.

/** @param {{agent: string, model: string | null}} group */
export function modelTone(group) {
  const model = group.model?.toLowerCase();
  if (!model) {
    return null;
  }
  const family = model.includes("claude")
    ? "rust"
    : /(?:gpt|codex|(?:^|[/:])o[1-9])/.test(model)
      ? "go"
      : group.agent === "claude"
        ? "rust"
        : "go";
  const variant = /(?:mini|nano|haiku)/.test(model) ? 72 : /(?:opus|pro|max)/.test(model) ? 94 : 83;
  let hash = 0;
  for (const character of model) {
    hash = (Math.imul(hash, 31) + character.charCodeAt(0)) >>> 0;
  }
  return { family, strength: variant + (hash % 7) };
}

/** @param {HTMLElement} element @param {{family: string, strength: number} | null} tone */
export function paintUsageTone(element, tone) {
  const colors = element.ownerDocument.defaultView?.METABROWSER_SETTINGS?.DISTRIBUTION_COLORS;
  const pair = tone && colors?.find(({ key }) => key === `family:${tone.family}`);
  if (!pair || !tone) {
    element.classList.add("mb-distribution-other");
    return;
  }
  element.classList.add("mb-distribution-mark");
  for (const theme of /** @type {const} */ (["light", "dark"])) {
    const shade = pair[theme];
    element.style.setProperty(
      `--mb-distribution-color-${theme}`,
      tone.strength === 100 ? shade : `color-mix(in oklab, ${shade} ${tone.strength}%, var(--bg))`,
    );
  }
}
