// Injected beside the stock probe. Called only after its last timed scroll.
globalThis.__binaryLayoutPostcheck = async (content) => {
  const arm = globalThis.__binaryLayoutArm;
  const started = performance.now();
  const blocks = Array.from(content.querySelectorAll(".binary-bytes-block"));
  const errors = [];
  const textParts = blocks.map((block) => block.textContent ?? "");
  const lineCounts = textParts.map((text) => text.split("\n").length);
  const validSizes = blocks.map((block, i) => {
    const inline = block.getAttribute("style") ?? "";
    const expected = `block-size: calc(${lineCounts[i]} * 1lh); contain: size`;
    return arm === "B"
      ? inline.includes(expected)
      : !inline.includes("block-size:") && !inline.includes("contain: size");
  });
  if (!blocks.length || validSizes.some((valid) => !valid))
    errors.push("inline-treatment-mismatch");
  const selection = getSelection();
  const geometry = [];
  for (const index of [...new Set([0, Math.floor(blocks.length / 2), blocks.length - 1])]) {
    const block = blocks[index];
    if (!block) continue;
    block.scrollIntoView({ block: "center", behavior: "instant" });
    await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
    const computed = getComputedStyle(block);
    const bounds = block.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(block);
    selection?.removeAllRanges();
    selection?.addRange(range);
    const selected = selection?.toString() === textParts[index];
    const textBounds = range.getBoundingClientRect();
    const rowHeight = Number.parseFloat(computed.lineHeight);
    const expectedHeight = lineCounts[index] * rowHeight;
    const sizeError = Math.abs(bounds.height - expectedHeight);
    const visibleTextFits = textBounds.height <= bounds.height + 1;
    const treatmentApplies =
      computed.contentVisibility === "auto" &&
      (arm === "B"
        ? computed.contain.split(/\s+/).includes("size")
        : !computed.contain.split(/\s+/).includes("size"));
    geometry.push({
      index,
      lines: lineCounts[index],
      inline: block.getAttribute("style"),
      height: bounds.height,
      text_height: textBounds.height,
      line_height: rowHeight,
      expected_height: expectedHeight,
      size_error_px: sizeError,
      selected,
      text_fits: visibleTextFits,
      content_visibility: computed.contentVisibility,
      contain: computed.contain,
    });
    if (
      !selected ||
      !visibleTextFits ||
      !treatmentApplies ||
      !Number.isFinite(sizeError) ||
      sizeError > 1
    ) {
      errors.push(`geometry-or-selection-${index}`);
    }
  }
  selection?.removeAllRanges();
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(textParts.join("\n")),
  );
  const textSha = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join(
    "",
  );

  // A distinct, untimed synthetic capability check: real engine find must expose
  // an offscreen CV block, not merely find a substring in JS. No app find-bar claim.
  const needle = "MB_BINARY_LAYOUT_FIND_TARGET_62ce719d";
  const host = document.createElement("div");
  host.style.cssText =
    "position:fixed;inset:40px;overflow:auto;z-index:2147483647;white-space:pre;font:13px/20px monospace";
  for (let i = 0; i < 12; i++) {
    const block = document.createElement("div");
    block.textContent = i === 11 ? needle : Array(128).fill("find capability filler").join("\n");
    const lines = i === 11 ? 1 : 128;
    block.style.cssText = `content-visibility:auto;contain-intrinsic-size:auto ${lines * 20}px${arm === "B" ? `;block-size:calc(${lines} * 1lh);contain:size` : ""}`;
    host.append(block);
  }
  const find = {
    api: "window.find",
    available: typeof window.find === "function",
    found: null,
    selected: null,
    initially_offscreen: null,
    revealed: null,
    error: null,
  };
  document.body.append(host);
  try {
    const target = host.lastElementChild;
    const box = host.getBoundingClientRect();
    find.initially_offscreen = target.getBoundingClientRect().top >= box.bottom;
    if (find.available) {
      selection?.removeAllRanges();
      // Search starts at the fixture's first real text node, independently of
      // any previous selection or the measured binary file's repeated words.
      const start = document.createRange();
      start.setStart(host.firstElementChild.firstChild, 0);
      start.collapse(true);
      selection?.addRange(start);
      find.found = window.find(needle, false, false, true, false, false, false);
      await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
      find.selected = selection?.toString() === needle;
      const targetBox = target.getBoundingClientRect();
      find.revealed = targetBox.top < box.bottom && targetBox.bottom > box.top;
    }
  } catch (error) {
    find.error = String(error);
  } finally {
    selection?.removeAllRanges();
    host.remove();
  }
  return {
    arm,
    post_timing: true,
    elapsed_ms: performance.now() - started,
    css_supported: CSS.supports("block-size", "calc(2 * 1lh)") && CSS.supports("contain", "size"),
    blocks: blocks.length,
    lines: lineCounts.reduce((a, b) => a + b, 0),
    characters: textParts.reduce((n, text) => n + text.length, 0),
    text_sha256: textSha,
    inline_treatment_valid: validSizes.every(Boolean),
    geometry,
    errors,
    find,
  };
};
