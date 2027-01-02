// Render the 1200x630 Open Graph social share PNG directly in Chrome using the
// site's own self-hosted Public fontset, design tokens, logo, and Treemap still.
//
// Usage:
//   node explorations/gui-demo/website/capture-og.mjs http://127.0.0.1:PORT/ website/posters/og-image.png
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { launchChrome } from "../../../tests/dom/chrome-session.mjs";

const url = new URL(process.argv[2]);
const output = process.argv[3];
assert.match(url.origin, /^http:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/);
assert.ok(output, "Expected output PNG path");

const WIDTH = 1200;
const HEIGHT = 630;
const chrome =
  process.env.CHROME_PATH ??
  (process.platform === "darwin"
    ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    : "google-chrome");

const browser = await launchChrome(chrome, {
  profiles: process.env.TMPDIR,
  width: WIDTH,
  height: HEIGHT,
  args: ["--force-color-profile=srgb"],
});
const { send, evaluate, waitFor } = browser;

try {
  await send("DOM.enable");
  await send("CSS.enable");
  await send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await send("Emulation.setDeviceMetricsOverride", {
    width: WIDTH,
    height: HEIGHT,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await send("Page.navigate", { url: url.href });
  await waitFor(
    'document.readyState === "complete" && !!document.querySelector(".mb-hero > h1")',
    60000,
  );
  await evaluate("document.fonts.ready.then(() => true)");

  await evaluate(`(async () => {
    const icon = document.querySelector(".mb-hero-logo")?.getAttribute("src") ?? "";
    const tagline = document.querySelector(".mb-hero > h1")?.textContent?.trim() ?? "";
    const still = document.querySelector("#demo-treemap")?.getAttribute("href") ?? "";
    if (!icon || !tagline || !still) {
      throw new Error("Missing hero logo, tagline, or treemap still on live site");
    }
    const style = document.createElement("style");
    style.textContent = \`
      * {
        box-sizing: border-box;
      }
      html, body {
        margin: 0;
        padding: 0;
        width: 1200px;
        height: 630px;
        overflow: hidden;
        background: var(--bg);
        color: var(--text);
        font-family: var(--font-sans);
        -webkit-font-smoothing: antialiased;
      }
      .og-canvas {
        width: 1200px;
        height: 630px;
        padding: 42px 56px 0;
        display: flex;
        flex-direction: column;
        align-items: center;
        text-align: center;
        background: var(--bg);
      }
      .og-brand {
        display: flex;
        flex-direction: column;
        align-items: center;
        margin-bottom: 26px;
      }
      .og-brand img {
        display: block;
        width: 64px;
        height: 64px;
        margin-bottom: 18px;
        filter: drop-shadow(0 2px 4px rgba(0, 0, 0, 0.1));
      }
      .og-brand-name {
        font-family: var(--font-sans);
        font-size: 26px;
        font-weight: var(--weight-bold);
        letter-spacing: 0.14em;
        padding-left: 0.14em;
        text-transform: uppercase;
        color: var(--text);
        line-height: 1;
        margin-bottom: 18px;
      }
      .og-tagline {
        font-family: var(--kpress-host-font-serif);
        font-size: 35px;
        font-weight: var(--mb-prose-body-weight, 400);
        letter-spacing: -0.02em;
        line-height: 1.2;
        color: var(--text);
        white-space: nowrap;
        max-width: 1088px;
        margin: 0;
      }
      .og-frame {
        width: 920px;
        flex: 1 1 auto;
        min-height: 0;
        border: 1px solid #d5dbe2;
        border-bottom: 0;
        border-radius: 12px 12px 0 0;
        box-shadow: 0 10px 32px rgba(15, 23, 42, 0.1), 0 2px 8px rgba(15, 23, 42, 0.05);
        overflow: hidden;
        background: var(--bg);
      }
      .og-frame img {
        display: block;
        width: 100%;
        height: auto;
      }
    \`;
    document.head.append(style);
    document.body.className = "";
    document.body.innerHTML = "";
    const canvas = document.createElement("div");
    canvas.className = "og-canvas";
    const brand = document.createElement("div");
    brand.className = "og-brand";
    const logoImg = document.createElement("img");
    logoImg.src = icon;
    logoImg.width = 64;
    logoImg.height = 64;
    logoImg.alt = "";
    const brandName = document.createElement("span");
    brandName.className = "og-brand-name";
    brandName.textContent = "METABROWSER";
    const taglineEl = document.createElement("p");
    taglineEl.className = "og-tagline";
    taglineEl.textContent = tagline;
    brand.append(logoImg, brandName, taglineEl);
    const frame = document.createElement("div");
    frame.className = "og-frame";
    const stillImg = document.createElement("img");
    stillImg.src = still;
    stillImg.alt = "";
    frame.append(stillImg);
    canvas.append(brand, frame);
    document.body.append(canvas);
    await Promise.all(
      [...document.images].map((img) =>
        img.complete
          ? img.decode().catch(() => {})
          : new Promise((resolve, reject) => {
              img.onload = () => img.decode().then(resolve, resolve);
              img.onerror = reject;
            }),
      ),
    );
    await document.fonts.ready;
    await new Promise(requestAnimationFrame);
  })()`);

  // Assert the real self-hosted Public fonts rendered (never system fallbacks) and tagline stays single-line without clipping.
  const { root } = await send("DOM.getDocument", { depth: 0 });
  for (const [selector, expectedFamily] of [
    [".og-brand-name", "Public Sans"],
    [".og-tagline", "Gelasio"],
  ]) {
    const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector });
    assert.ok(nodeId, `Missing ${selector}`);
    const { fonts } = await send("CSS.getPlatformFontsForNode", { nodeId });
    assert.ok(
      fonts.some((f) => f.isCustomFont && f.familyName.startsWith(expectedFamily)),
      `${selector}: expected ${expectedFamily}, got ${JSON.stringify(fonts)}`,
    );
  }
  const taglineFit = await evaluate(`(() => {
    const el = document.querySelector(".og-tagline");
    const rect = el.getBoundingClientRect();
    return {
      width: Math.round(rect.width),
      height: Math.round(rect.height),
      scrollWidth: el.scrollWidth,
      clientWidth: el.clientWidth,
    };
  })()`);
  assert.ok(
    taglineFit.scrollWidth <= taglineFit.clientWidth && taglineFit.width <= 1088,
    `Tagline overflowed OG frame: ${JSON.stringify(taglineFit)}`,
  );

  const shot = await send("Page.captureScreenshot", { format: "png" });
  const bytes = Buffer.from(shot.data, "base64");
  writeFileSync(output, bytes);
  console.log(`Captured ${output} (${WIDTH}x${HEIGHT}, ${bytes.length} bytes)`);
} finally {
  await browser.close();
}
