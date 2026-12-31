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

    // 1. Default load -> Public active, dropdown has all 7 curated fontsets, 3-line summary,
    //    matching chooser sizes in the gear menu, and zero external requests.
    await browser.send("Page.navigate", { url: `${base}/view/doc.md` });
    await browser.waitFor("document.readyState === 'complete'", WAIT_MS);
    await browser.waitFor("typeof window.applyInterfaceFont === 'function'", WAIT_MS);
    await browser.waitFor("Boolean(document.querySelector('.kpress .kpress-prose'))", WAIT_MS);
    await browser.waitFor(
      "document.querySelectorAll('[data-kpress-math-rendered=\"true\"]').length === 2",
      WAIT_MS,
    );

    const initial = await browser.evaluate(`(() => {
      const root = document.documentElement;
      const settingsBtn = document.getElementById("settings-btn");
      settingsBtn?.click();
      const sel = document.getElementById("app-font-select");
      const diffSel = document.getElementById("default-diff-layout");
      const rowLabel = sel?.closest("label")?.firstChild?.textContent?.trim() ?? "";
      const link = document.getElementById("app-fontset-css");
      const style = getComputedStyle(root);
      const kpressHost = document.querySelector(".kpress");
      const readDetails = () => ({
        sans: document.querySelector('#app-font-details [data-font-role="sans"]')?.textContent?.trim() ?? "",
        serif: document.querySelector('#app-font-details [data-font-role="serif"]')?.textContent?.trim() ?? "",
        mono: document.querySelector('#app-font-details [data-font-role="mono"]')?.textContent?.trim() ?? "",
      });
      const fontRect = sel?.getBoundingClientRect();
      const diffRect = diffSel?.getBoundingClientRect();
      const detailsEl = document.getElementById("app-font-details");
      const versionEl = document.querySelector("#settings-menu .menu-version");
      const tabLabelEl = document.querySelector(".nav-tab-bar .tab-btn, .group-heading");
      return {
        appFont: root.getAttribute("data-app-font"),
        fontSerif: style.getPropertyValue("--font-serif").trim(),
        kpressHostFontSerif: style.getPropertyValue("--kpress-host-font-serif").trim(),
        rowLabel,
        options: Array.from(sel?.options ?? []).map((o) => [o.value, o.textContent]),
        cssHref: link?.getAttribute("href") ?? "",
        weightMedium: style.getPropertyValue("--weight-medium").trim(),
        labelCapsScale: style.getPropertyValue("--label-caps-scale").trim(),
        tabLabelFontSize: tabLabelEl ? Number.parseFloat(getComputedStyle(tabLabelEl).fontSize) : 0,
        kpressLineHeight: kpressHost
          ? getComputedStyle(kpressHost).getPropertyValue("--kpress-line-height-normal").trim()
          : "",
        details: readDetails(),
        detailsFontSize: detailsEl ? getComputedStyle(detailsEl).fontSize : "",
        versionFontSize: versionEl ? getComputedStyle(versionEl).fontSize : "",
        fontSelectWidth: fontRect ? Math.round(fontRect.width) : 0,
        diffSelectWidth: diffRect ? Math.round(diffRect.width) : 0,
        fontSelectHeight: fontRect ? Math.round(fontRect.height) : 0,
        diffSelectHeight: diffRect ? Math.round(diffRect.height) : 0,
      };
    })()`);

    assert.equal(initial.appFont, "public", "default fontset is public");
    assert(
      initial.fontSerif.includes("Gelasio (mb cache)"),
      `expected --font-serif to resolve to Gelasio, got ${initial.fontSerif}`,
    );
    assert.equal(
      initial.fontSerif,
      initial.kpressHostFontSerif,
      "--font-serif must stay aligned with --kpress-host-font-serif",
    );
    assert.equal(initial.rowLabel, "Fontset", "Settings chooser is labeled Fontset");
    assert.deepEqual(
      initial.options.slice(0, 7),
      [
        ["kpress", "KPress"],
        ["public", "Public"],
        ["hanken", "Hanken"],
        ["hyperlegible", "Hyperlegible"],
        ["noto", "Noto"],
        ["plex", "Plex"],
        ["system", "System"],
      ],
      "dropdown exposes KPress, Public, Hanken, Hyperlegible, Noto, Plex, and System in order",
    );
    assert(initial.cssHref.startsWith("/api/fonts/fontsets/public.css?v="), initial.cssHref);
    assert.equal(initial.weightMedium, "550");
    assert.equal(initial.labelCapsScale, "0.91");
    assert(
      Math.abs(initial.tabLabelFontSize - 10.92) < 0.1,
      `Public all-caps label should scale to ~10.92px (12 * 0.91), got ${initial.tabLabelFontSize}`,
    );
    assert.equal(initial.kpressLineHeight, "1.58");
    assert.deepEqual(initial.details, {
      sans: "Public Sans (0–9: Arimo 105.1%)",
      serif: "Gelasio (103.4%)",
      mono: "Google Sans Code (98.8%)",
    });
    assert(initial.fontSelectWidth > 0, "gear menu choosers are visible");
    assert(
      Math.abs(initial.fontSelectWidth - initial.diffSelectWidth) <= 1,
      `Fontset chooser (${initial.fontSelectWidth}px) must match Default diff layout (${initial.diffSelectWidth}px)`,
    );
    assert(
      Math.abs(initial.fontSelectHeight - initial.diffSelectHeight) <= 1,
      `Fontset chooser height (${initial.fontSelectHeight}px) must match Default diff layout (${initial.diffSelectHeight}px)`,
    );
    assert(initial.versionFontSize.length > 0, "settings menu footer version is visible");
    assert.equal(
      initial.detailsFontSize,
      initial.versionFontSize,
      `muted fontset details (${initial.detailsFontSize}) must match menu version footer (${initial.versionFontSize})`,
    );

    // 2. Switch to Noto via Settings dropdown (#app-font-select) -> updates DOM, cookie, CSS, ss01,
    //    and dispatches `metabrowser:fontset-change` after CSS reload!
    await browser.evaluate(`(() => {
      window.__observedFontsetChanges = [];
      window.addEventListener("metabrowser:fontset-change", (ev) => {
        window.__observedFontsetChanges.push(ev.detail);
      });
      const sel = document.getElementById("app-font-select");
      sel.value = "noto";
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    })()`);
    await browser.waitFor(
      `getComputedStyle(document.documentElement).getPropertyValue("--mb-prose-body-weight").trim() === "380" && ` +
        `Boolean(document.querySelector(".kpress-prose > p .katex")) && ` +
        `getComputedStyle(document.querySelector(".kpress-prose > p .katex")).fontFamily.includes("MB Math Text - noto")`,
      WAIT_MS,
    );

    const notoState = await browser.evaluate(`(() => {
      const root = document.documentElement;
      const style = getComputedStyle(root);
      const kpressHost = document.querySelector(".kpress");
      const link = document.getElementById("app-fontset-css");
      const measureWrappedCodeGap = (proseMode) => {
        const prev = root.getAttribute("data-prose-font");
        if (proseMode) root.setAttribute("data-prose-font", proseMode);
        else root.removeAttribute("data-prose-font");
        const prose = document.querySelector(".kpress-prose");
        const p = document.createElement("p");
        p.style.width = "320px";
        p.innerHTML =
          "Wrap <code>prose_line_height</code> beside <code>--kpress-line-height-normal</code> " +
          "and <code>mono_regular</code> plus <code>padding-block</code> across consecutive " +
          "lines with <code>font-size-adjust</code> and <code>ss01</code> tokens.";
        prose.appendChild(p);
        const rects = Array.from(p.querySelectorAll("code"))
          .flatMap((el) => Array.from(el.getClientRects()))
          .filter((r) => r.width > 0 && r.height > 0);
        const rows = [];
        for (const r of rects) {
          let row = rows.find((g) => Math.abs(g.mid - (r.top + r.bottom) / 2) < 6);
          if (!row) {
            row = { top: r.top, bottom: r.bottom, mid: (r.top + r.bottom) / 2 };
            rows.push(row);
          } else {
            row.top = Math.min(row.top, r.top);
            row.bottom = Math.max(row.bottom, r.bottom);
          }
        }
        rows.sort((a, b) => a.top - b.top);
        let minGap = Infinity;
        for (let i = 1; i < rows.length; i++) {
          minGap = Math.min(minGap, rows[i].top - rows[i - 1].bottom);
        }
        p.remove();
        if (prev === null) root.removeAttribute("data-prose-font");
        else root.setAttribute("data-prose-font", prev);
        return { rows: rows.length, minGap };
      };
      const tabLabelEl = document.querySelector(".nav-tab-bar .tab-btn, .group-heading");
      const h3 = document.querySelector(".kpress-prose h3");
      const h3Code = h3?.querySelector("code");
      const h5Code = document.querySelector(".kpress-prose h5 code");
      const strong = document.querySelector(".kpress-prose p strong");
      const strongCode = strong?.querySelector("code");
      const proseKatex = document.querySelector(".kpress-prose > p .katex");
      const tableKatex = document.querySelector(".kpress-table .katex");
      return {
        appFont: root.getAttribute("data-app-font"),
        fontSerif: style.getPropertyValue("--font-serif").trim(),
        kpressHostFontSerif: style.getPropertyValue("--kpress-host-font-serif").trim(),
        observedFontsetChanges: window.__observedFontsetChanges ?? [],
        cssHref: link?.getAttribute("href") ?? "",
        weightMedium: style.getPropertyValue("--weight-medium").trim(),
        proseBodyWeight: style.getPropertyValue("--mb-prose-body-weight").trim(),
        labelCapsScale: style.getPropertyValue("--label-caps-scale").trim(),
        tabLabelFontSize: tabLabelEl ? Number.parseFloat(getComputedStyle(tabLabelEl).fontSize) : 0,
        kpressLineHeight: kpressHost
          ? getComputedStyle(kpressHost).getPropertyValue("--kpress-line-height-normal").trim()
          : "",
        monoFeatures: style.getPropertyValue("--font-mono-features").trim(),
        h3CodeWeight: h3Code ? getComputedStyle(h3Code).fontWeight : "",
        h3CodeTransform: h3Code ? getComputedStyle(h3Code).textTransform : "",
        h5CodeWeight: h5Code ? getComputedStyle(h5Code).fontWeight : "",
        strongWeight: strong ? getComputedStyle(strong).fontWeight : "",
        strongCodeWeight: strongCode ? getComputedStyle(strongCode).fontWeight : "",
        proseKatexFont: proseKatex ? getComputedStyle(proseKatex).fontFamily.split(",")[0].trim() : "",
        tableKatexFont: tableKatex ? getComputedStyle(tableKatex).fontFamily.split(",")[0].trim() : "",
        cookie: document.cookie,
        wrappedSerif: measureWrappedCodeGap("serif"),
        wrappedSans: measureWrappedCodeGap("sans"),
        details: {
          sans: document.querySelector('#app-font-details [data-font-role="sans"]')?.textContent?.trim() ?? "",
          serif: document.querySelector('#app-font-details [data-font-role="serif"]')?.textContent?.trim() ?? "",
          mono: document.querySelector('#app-font-details [data-font-role="mono"]')?.textContent?.trim() ?? "",
        },
      };
    })()`);

    assert.equal(notoState.appFont, "noto");
    assert(
      notoState.fontSerif.includes("Noto Serif (mb cache)"),
      `expected --font-serif to resolve to Noto Serif, got ${notoState.fontSerif}`,
    );
    assert.equal(notoState.fontSerif, notoState.kpressHostFontSerif);
    assert(
      notoState.observedFontsetChanges.some((d) => d?.id === "noto" && typeof d.epoch === "number"),
      `expected metabrowser:fontset-change for noto, got ${JSON.stringify(notoState.observedFontsetChanges)}`,
    );
    assert(notoState.cssHref.startsWith("/api/fonts/fontsets/noto.css?v="), notoState.cssHref);
    assert.equal(notoState.weightMedium, "500");
    assert.equal(notoState.proseBodyWeight, "380");
    assert.equal(notoState.labelCapsScale, "0.92");
    assert(
      Math.abs(notoState.tabLabelFontSize - 11.04) < 0.1,
      `Noto all-caps label should scale to ~11.04px (12 * 0.92), got ${notoState.tabLabelFontSize}`,
    );
    assert.equal(
      notoState.kpressLineHeight,
      "1.6",
      "fontset prose_line_height overrides KPress .kpress default",
    );
    assert(notoState.monoFeatures.includes('"ss01" 1'), notoState.monoFeatures);
    // Inline code tracks heading weight (h3=500) and uses optically balanced mono_bold (580) in h5/strong.
    assert.equal(notoState.h3CodeWeight, "500");
    assert.equal(notoState.h3CodeTransform, "none");
    assert.equal(notoState.h5CodeWeight, "580");
    assert.equal(notoState.strongWeight, "630");
    assert.equal(notoState.strongCodeWeight, "580");
    // KPress Math Text switches to Noto's serif + sans math composites.
    assert.equal(notoState.proseKatexFont, '"MB Math Text - noto"');
    assert.equal(notoState.tableKatexFont, '"MB Math Text Sans - noto"');
    assert(notoState.cookie.includes("metabrowser.interfaceFont=noto"), notoState.cookie);
    assert(notoState.wrappedSerif.rows >= 3, JSON.stringify(notoState.wrappedSerif));
    assert(
      notoState.wrappedSerif.minGap >= 2.0,
      `wrapped inline code gap too tight in serif prose: ${JSON.stringify(notoState.wrappedSerif)}`,
    );
    assert(notoState.wrappedSans.rows >= 3, JSON.stringify(notoState.wrappedSans));
    assert(
      notoState.wrappedSans.minGap >= 2.0,
      `wrapped inline code gap too tight in sans prose: ${JSON.stringify(notoState.wrappedSans)}`,
    );
    assert.deepEqual(notoState.details, {
      sans: "Noto Sans",
      serif: "Noto Serif (w380)",
      mono: "Google Sans Code (ss01)",
    });

    // 3. Edit weights in cached fonts/installed/noto.fontset.yml and reload -> new weight immediately active!
    const beforeYaml = fs.readFileSync(notoYamlPath, "utf8");
    const editedYaml = beforeYaml.replace("sans_medium: 500", "sans_medium: 610");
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
        sansDetail: document.querySelector('#app-font-details [data-font-role="sans"]')?.textContent?.trim() ?? "",
      };
    })()`);
    assert.equal(reloaded.appFont, "noto");
    assert.notEqual(reloaded.cssHref, notoState.cssHref, "ETag query changed after YAML edit");
    assert.equal(reloaded.weightMedium, "610");
    assert.equal(reloaded.sansDetail, "Noto Sans (custom weights)");

    // 4. Switch to System -> zero webfonts, system stack applied, details updated.
    await browser.evaluate(`(() => {
      const sel = document.getElementById("app-font-select");
      sel.value = "system";
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    })()`);
    await browser.waitFor(
      `document.documentElement.getAttribute("data-app-font") === "system" && ` +
        `document.documentElement.getAttribute("data-kpress-math-text") === "katex" && ` +
        `getComputedStyle(document.documentElement).getPropertyValue("--weight-medium").trim() === "500" && ` +
        `Boolean(document.querySelector(".kpress-prose > p .katex")) && ` +
        `getComputedStyle(document.querySelector(".kpress-prose > p .katex")).fontFamily.includes("KaTeX_Main")`,
      WAIT_MS,
    );
    const systemState = await browser.evaluate(`({
      kpressMathText: document.documentElement.getAttribute("data-kpress-math-text"),
      proseKatexFont: getComputedStyle(document.querySelector(".kpress-prose > p .katex")).fontFamily.split(",")[0].trim(),
      sans: document.querySelector('#app-font-details [data-font-role="sans"]')?.textContent?.trim() ?? "",
      serif: document.querySelector('#app-font-details [data-font-role="serif"]')?.textContent?.trim() ?? "",
      mono: document.querySelector('#app-font-details [data-font-role="mono"]')?.textContent?.trim() ?? "",
    })`);
    assert.equal(systemState.kpressMathText, "katex");
    assert.equal(systemState.proseKatexFont, "KaTeX_Main");
    assert.deepEqual(
      { sans: systemState.sans, serif: systemState.serif, mono: systemState.mono },
      {
        sans: "System sans",
        serif: "System serif",
        mono: "System mono",
      },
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
