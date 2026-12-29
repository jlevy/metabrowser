// End-to-end headless Chrome verification of configurable fontsets, menu switching,
// local-only same-origin font delivery, and live YAML weight reload without server restart.
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/caller/removes \
//     node tests/dom/fonts-live-chrome.mjs http://127.0.0.1:PORT /path/to/noto.fontset.yml
import assert from "node:assert/strict";
import fs from "node:fs";
import { launchChrome } from "./chrome-session.mjs";

const [base, notoYamlPath] = process.argv.slice(2);
const WAIT_MS = 8000;

async function main() {
  const bin = process.env.CHROME_BIN;
  const profiles = process.env.CHROME_PROFILES;
  assert(
    bin && profiles && base && notoYamlPath,
    "CHROME_BIN, CHROME_PROFILES, base URL, and YAML path required",
  );

  const origin = new URL(base).origin;
  const externalRequests = [];
  const blobResponses = [];

  const browser = await launchChrome(bin, { profiles });
  try {
    await browser.send("Page.enable");
    await browser.send("Network.enable");
    await browser.send("Runtime.enable");

    browser.on("Network.requestWillBeSent", (event) => {
      const url = String(event.request?.url ?? "");
      if (url.startsWith("http://") || url.startsWith("https://")) {
        if (new URL(url).origin !== origin) {
          externalRequests.push(url);
        }
      }
    });
    browser.on("Network.responseReceived", (event) => {
      const url = String(event.response?.url ?? "");
      if (url.includes("/api/fonts/blobs/")) {
        blobResponses.push({
          url,
          status: event.response.status,
          mimeType: event.response.mimeType,
        });
      }
    });

    // 1. Default load -> KPress active, dropdown has KPress/Hyperlegible/Noto/Public/Hanken/System, zero external requests.
    await browser.send("Page.navigate", { url: `${base}/view/doc.md` });
    await browser.waitFor("document.readyState === 'complete'", WAIT_MS);
    await browser.waitFor("typeof window.applyInterfaceFont === 'function'", WAIT_MS);

    const initial = await browser.evaluate(`(() => {
      const root = document.documentElement;
      const sel = document.getElementById("app-font-select");
      const rowLabel = sel?.closest("label")?.firstChild?.textContent?.trim() ?? "";
      const link = document.getElementById("app-fontset-css");
      const style = getComputedStyle(root);
      return {
        appFont: root.getAttribute("data-app-font"),
        rowLabel,
        options: Array.from(sel?.options ?? []).map((o) => [o.value, o.textContent]),
        cssHref: link?.getAttribute("href") ?? "",
        weightMedium: style.getPropertyValue("--weight-medium").trim(),
      };
    })()`);

    assert.equal(initial.appFont, "kpress", "default fontset remains kpress");
    assert.equal(initial.rowLabel, "Fontset", "Settings chooser is labeled Fontset");
    assert.deepEqual(
      initial.options.slice(0, 6),
      [
        ["kpress", "KPress"],
        ["hyperlegible", "Hyperlegible"],
        ["noto", "Noto"],
        ["public", "Public"],
        ["hanken", "Hanken"],
        ["system", "System"],
      ],
      "dropdown exposes KPress, Hyperlegible, Noto, Public, Hanken, and System in order",
    );
    assert(initial.cssHref.startsWith("/api/fonts/fontsets/kpress.css?v="), initial.cssHref);
    assert.equal(initial.weightMedium, "500");

    // 2. Switch to Noto via Settings dropdown (#app-font-select) -> updates DOM, cookie, CSS, ss01!
    await browser.evaluate(`(() => {
      const sel = document.getElementById("app-font-select");
      sel.value = "noto";
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    })()`);
    await browser.waitFor(
      `getComputedStyle(document.documentElement).getPropertyValue("--weight-medium").trim() === "520"`,
      WAIT_MS,
    );

    const notoState = await browser.evaluate(`(() => {
      const root = document.documentElement;
      const style = getComputedStyle(root);
      const link = document.getElementById("app-fontset-css");
      return {
        appFont: root.getAttribute("data-app-font"),
        cssHref: link?.getAttribute("href") ?? "",
        weightMedium: style.getPropertyValue("--weight-medium").trim(),
        monoFeatures: style.getPropertyValue("--font-mono-features").trim(),
        cookie: document.cookie,
      };
    })()`);

    assert.equal(notoState.appFont, "noto");
    assert(notoState.cssHref.startsWith("/api/fonts/fontsets/noto.css?v="), notoState.cssHref);
    assert.equal(notoState.weightMedium, "520");
    assert(notoState.monoFeatures.includes('"ss01" 1'), notoState.monoFeatures);
    assert(notoState.cookie.includes("metabrowser.interfaceFont=noto"), notoState.cookie);

    // 3. Edit weights in cached fonts/installed/noto.fontset.yml and reload -> new weight immediately active!
    const beforeYaml = fs.readFileSync(notoYamlPath, "utf8");
    const editedYaml = beforeYaml.replace("sans_medium: 520", "sans_medium: 610");
    assert.notEqual(editedYaml, beforeYaml);
    fs.writeFileSync(notoYamlPath, editedYaml, "utf8");

    await browser.send("Page.reload", { ignoreCache: false });
    await browser.waitFor("document.readyState === 'complete'", WAIT_MS);
    await browser.waitFor("typeof window.applyInterfaceFont === 'function'", WAIT_MS);
    await browser.waitFor(
      `getComputedStyle(document.documentElement).getPropertyValue("--weight-medium").trim() === "610"`,
      WAIT_MS,
    );

    const reloaded = await browser.evaluate(`(() => {
      const link = document.getElementById("app-fontset-css");
      return {
        appFont: document.documentElement.getAttribute("data-app-font"),
        cssHref: link?.getAttribute("href") ?? "",
        weightMedium: getComputedStyle(document.documentElement).getPropertyValue("--weight-medium").trim(),
      };
    })()`);
    assert.equal(reloaded.appFont, "noto");
    assert.notEqual(reloaded.cssHref, notoState.cssHref, "ETag query changed after YAML edit");
    assert.equal(reloaded.weightMedium, "610");

    // 4. Switch to System -> zero webfonts, system stack applied.
    await browser.evaluate(`(() => {
      const sel = document.getElementById("app-font-select");
      sel.value = "system";
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    })()`);
    await browser.waitFor(
      `document.documentElement.getAttribute("data-app-font") === "system" && getComputedStyle(document.documentElement).getPropertyValue("--weight-medium").trim() === "500"`,
      WAIT_MS,
    );

    // 5. Strict zero-external-network guarantee across all switches and reloads.
    assert.deepEqual(
      externalRequests,
      [],
      `unexpected external requests: ${externalRequests.join(", ")}`,
    );
    assert(blobResponses.length > 0, "expected at least one local /api/fonts/blobs/ response");
    assert(
      blobResponses.every((r) => r.status === 200 && r.mimeType === "font/woff2"),
      JSON.stringify(blobResponses),
    );
    console.log("fonts live Chrome: all checks passed");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error?.stack || String(error));
  process.exitCode = 1;
});
