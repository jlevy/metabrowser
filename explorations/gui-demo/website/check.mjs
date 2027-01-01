// node explorations/gui-demo/website/check.mjs http://127.0.0.1:PORT/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { launchChrome } from "../../../tests/dom/chrome-session.mjs";

const url = new URL(process.argv[2]);
assert.match(url.origin, /^http:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/);
const app = readFileSync(
  new URL("../../../src/metabrowser/static/styles.css", import.meta.url),
  "utf8",
);
const chrome =
  process.env.CHROME_PATH ??
  (process.platform === "darwin"
    ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    : "google-chrome");
const browser = await launchChrome(chrome, { profiles: process.env.TMPDIR });
const { send, evaluate, waitFor } = browser;
const main = ".mb-site-header nav";
const docs = `${main} a[href*="docs/"]`;

// Put the same label in a real app pane. Only the Public fontset crosses the frame.
async function reference(selector) {
  await evaluate(`(async () => {
    const tab = document.querySelector(${JSON.stringify(selector)});
    tab.scrollIntoView({block: "center", behavior: "instant"});
    const frame = document.createElement("iframe");
    frame.style.cssText = "position:fixed;bottom:0;left:0;border:none;z-index:9999";
    frame.style.width = document.querySelector(".kpress-page-main").clientWidth + "px";
    frame.style.height = tab.parentElement.getBoundingClientRect().height + "px";
    frame.srcdoc = "<!doctype html>";
    const ready = new Promise(resolve => { frame.onload = resolve; });
    document.body.append(frame);
    await ready;
    const page = frame.contentDocument;
    page.documentElement.dataset.theme = document.documentElement.dataset.kpressResolvedTheme;
    const sheet = [...document.styleSheets].find(s => s.href?.includes("/site-"));
    const fonts = [...sheet.cssRules]
      .filter(r => r.type === CSSRule.FONT_FACE_RULE || r.style?.getPropertyValue("--font-sans").includes("Public Sans"))
      .map(r => r.cssText).join("\\n")
      .replaceAll('url("public-', 'url("' + new URL("public-", sheet.href));
    page.head.append(page.createElement("style"));
    page.head.lastChild.textContent = ${JSON.stringify(app)} + fonts;
    page.body.innerHTML = '<div class="preview-pane"><div class="tab-bar"></div></div>';
    const native = page.createElement(tab.localName);
    native.className = tab.className;
    if (tab.href) native.href = tab.href;
    native.textContent = tab.textContent;
    page.querySelector(".tab-bar").append(native);
    window.pair = [tab, native];
    for (const el of pair) {
      el.getBoundingClientRect();
      await el.ownerDocument.fonts.ready;
    }
  })()`);
}

async function compare(selector) {
  await reference(selector);
  const { result } = await send("Runtime.evaluate", { expression: "pair[1]" });
  const { nodeId } = await send("DOM.requestNode", { objectId: result.objectId });
  for (const state of ["rest", "hover", "focus"]) {
    const values = [];
    for (const index of [0, 1]) {
      const node = `pair[${index}]`;
      if (index === 1) {
        const forcedPseudoClasses = {
          rest: [],
          hover: ["hover"],
          focus: ["focus", "focus-visible"],
        }[state];
        await send("CSS.forcePseudoState", { nodeId, forcedPseudoClasses });
      } else if (state === "hover") {
        const point = await evaluate(`(async () => {
          const el = ${node};
          el.scrollIntoView({block: "center", behavior: "instant"});
          await new Promise(requestAnimationFrame);
          const r = el.getBoundingClientRect();
          return {x: r.x + r.width/2, y: r.y + r.height/2};
        })()`);
        await send("Input.dispatchMouseEvent", { type: "mouseMoved", ...point });
        await waitFor(`${node}.matches(":hover")`, 2000);
      } else if (state === "focus") {
        await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 0, y: 0 });
        await send("Input.dispatchKeyEvent", {
          type: "rawKeyDown",
          key: "Tab",
          code: "Tab",
          windowsVirtualKeyCode: 9,
        });
        await evaluate(`${node}.focus({preventScroll:true})`);
        await waitFor(`${node}.matches(":focus-visible")`);
      }
      values.push(
        await evaluate(`(async () => {
        const el = ${node};
        const css = getComputedStyle(el);
        await Promise.all(el.getAnimations().map(a => a.finished));
        const keys = "fontFamily fontWeight fontSize textTransform letterSpacing textDecorationLine color borderBottomWidth borderBottomColor outlineWidth outlineColor outlineOffset transition".split(" ");
        return Object.fromEntries(keys.map(k => [k, css[k]]));
      })()`),
      );
    }
    assert.deepEqual(values[0], values[1], `${selector} ${state}`);
  }
  await evaluate("pair[1].ownerDocument.defaultView.frameElement.remove()");
}

async function assertFont(selector, family) {
  const { root } = await send("DOM.getDocument", { depth: 0 });
  const { nodeId } = await send("DOM.querySelector", { nodeId: root.nodeId, selector });
  assert.ok(nodeId, `Missing ${selector}`);
  const { fonts } = await send("CSS.getPlatformFontsForNode", { nodeId });
  assert.ok(
    fonts.some((f) => f.isCustomFont && f.familyName.startsWith(family)),
    `${selector}: expected ${family}, got ${JSON.stringify(fonts)}`,
  );
}

async function inspect(theme, bars, fontChecks) {
  await waitFor(
    `document.readyState === "complete" && document.documentElement.dataset.kpressResolvedTheme === "${theme}" && !!document.querySelector("${main} .active")`,
    60000,
  );
  await evaluate("document.fonts.ready.then(() => true)");
  for (const [selector, family] of fontChecks) {
    await assertFont(selector, family);
  }
  for (const bar of bars) {
    await compare(`${bar} .tab-btn.active`);
    await compare(`${bar} .tab-btn:not(.active)`);
  }
  const width = 375;
  await send("Emulation.setDeviceMetricsOverride", {
    width,
    height: 812,
    deviceScaleFactor: 1,
    mobile: true,
  });
  const pageWidth = await evaluate("document.documentElement.scrollWidth");
  assert.ok(pageWidth <= width, `Phone overflow ${pageWidth}px at ${width}px`);
  await send("Emulation.clearDeviceMetricsOverride");
}

async function assertLinkCardHoverNoUnderline(theme) {
  const point = await evaluate(`(async () => {
    const card = document.querySelector(".mb-link-card");
    if (!card) throw new Error("Missing .mb-link-card");
    card.scrollIntoView({block: "center", behavior: "instant"});
    await new Promise(requestAnimationFrame);
    const r = card.getBoundingClientRect();
    return {x: r.x + r.width / 2, y: r.y + r.height / 2};
  })()`);
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", ...point });
  await waitFor('document.querySelector(".mb-link-card").matches(":hover")', 2000);
  const styles = await evaluate(`(() => {
    const card = document.querySelector(".mb-link-card");
    const title = card.querySelector(".mb-card-title");
    const body = card.querySelector(".mb-card-body");
    return {
      card: getComputedStyle(card).textDecorationLine,
      title: getComputedStyle(title).textDecorationLine,
      body: getComputedStyle(body).textDecorationLine,
    };
  })()`);
  assert.deepEqual(
    styles,
    { card: "none", title: "none", body: "none" },
    `${theme} hovered .mb-link-card must never underline`,
  );
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 0, y: 0 });
}

try {
  await send("DOM.enable");
  await send("CSS.enable");
  for (const theme of ["light", "dark"]) {
    await send("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-color-scheme", value: theme }],
    });
    await send("Page.navigate", { url: url.href });
    await waitFor("!!document.querySelector('button[data-copy-command]:not([hidden])')", 60000);
    await inspect(
      theme,
      [main, ".tabs"],
      [
        [".mb-hero-wordmark", "Public Sans"],
        [".mb-hero > h1", "Gelasio"],
        [".mb-hero > h1 + p", "Public Sans"],
        [".mb-card-body", "Public Sans"],
        [".mb-site-header .tab-btn.active", "Public Sans"],
      ],
    );
    const homeMetrics = await evaluate(`(async () => {
      let loadCls = 0;
      const loadObserver = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) {
            loadCls += entry.value;
          }
        }
      });
      loadObserver.observe({ type: "layout-shift", buffered: true });
      await new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      );
      for (const entry of loadObserver.takeRecords()) {
        if (!entry.hadRecentInput) {
          loadCls += entry.value;
        }
      }
      loadObserver.disconnect();

      let interactionCls = 0;
      const interactionObserver = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) {
            interactionCls += entry.value;
          }
        }
      });
      interactionObserver.observe({ type: "layout-shift" });

      const siteHeaders = document.querySelectorAll("header.mb-site-header").length;
      const kpressSiteHeaders = document.querySelectorAll(".kpress-site-header").length;
      const tabsEl = document.querySelector(".mb-showcase .tabs");
      const tabsRect = tabsEl.getBoundingClientRect();
      const captionEl = document.querySelector(".mb-showcase-caption");
      const captionRect = captionEl.getBoundingClientRect();
      const frame = document.querySelector(".mb-showcase-frame").getBoundingClientRect();
      const footEl = document.querySelector(".mb-showcase-foot");
      const foot = footEl.getBoundingClientRect();
      const actionsRect = footEl.querySelector(".actions").getBoundingClientRect();
      const tourEl = document.getElementById("tour");
      const tourRect = tourEl.getBoundingClientRect();
      const frameTopBeforeTabs = frame.top;
      let maxFrameTopShift = 0;
      const showcaseTabs = [...tabsEl.querySelectorAll("a")];
      for (const tab of showcaseTabs) {
        tab.click();
        const nextTop = document.querySelector(".mb-showcase-frame").getBoundingClientRect().top;
        maxFrameTopShift = Math.max(maxFrameTopShift, Math.abs(nextTop - frameTopBeforeTabs));
      }
      showcaseTabs[0].click();
      const wordmark = document.querySelector(".mb-site-header .wordmark").getBoundingClientRect();
      const nav = document.querySelector(".mb-site-header nav").getBoundingClientRect();
      const settings = document.getElementById("settings-btn").getBoundingClientRect();
      const macCard = document.querySelector(".mb-start-mac");
      const cliCard = document.querySelector(".mb-start-cli");
      const macHeightBefore = macCard.getBoundingClientRect().height;
      const cliHeightBefore = cliCard.getBoundingClientRect().height;
      const downloadLink = document.getElementById("download");
      const walkthroughDialog = document.getElementById("walkthrough-dialog");
      const hasMacDialog = Boolean(document.getElementById("mac-install-dialog"));
      // Prevent external GitHub DMG download navigation during local browser checks while
      // confirming clicking #download causes zero card height change or layout shift.
      const preventNav = (e) => e.preventDefault();
      downloadLink.addEventListener("click", preventNav);
      downloadLink.click();
      downloadLink.removeEventListener("click", preventNav);
      const macHeightAfter = macCard.getBoundingClientRect().height;

      await new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      );
      for (const entry of interactionObserver.takeRecords()) {
        if (!entry.hadRecentInput) {
          interactionCls += entry.value;
        }
      }
      interactionObserver.disconnect();

      // Measure computed display on #play when visible and on #walkthrough-dialog Close button.
      const playBtn = document.getElementById("play");
      const wasPlayHidden = playBtn.hidden;
      playBtn.hidden = false;
      const playDisplay = getComputedStyle(playBtn).display;
      playBtn.hidden = wasPlayHidden;
      const walkthroughCloseDisplay = getComputedStyle(
        walkthroughDialog.querySelector(".mb-dialog-close"),
      ).display;

      const nestedAnchors = document.querySelectorAll("a a").length;
      const featureCards = document.querySelectorAll("#features .mb-feature-card");
      const introParagraphs = document.querySelectorAll("#overview .mb-intro-body > p").length;
      const svgChecks = {
        download: Boolean(document.querySelector("#download svg")),
        play: Boolean(document.querySelector("#play .mb-play-icon svg")),
        pause: Boolean(document.querySelector("#play .mb-pause-icon svg")),
        screenshot: Boolean(document.querySelector("#screenshot svg")),
        tour: Boolean(document.querySelector("#tour svg")),
        walkthroughClose: Boolean(
          document.querySelector("#walkthrough-dialog .mb-dialog-close svg"),
        ),
      };
      const dirArrows = {
        right: document.querySelectorAll('.mb-dir-arrow[data-dir="right"]').length,
        down: document.querySelectorAll('.mb-dir-arrow[data-dir="down"]').length,
        external: document.querySelectorAll('.mb-dir-arrow[data-dir="external"]').length,
        navGitHub: Boolean(
          document.querySelector(
            '.mb-site-header nav a[href*="github.com"] .mb-dir-arrow[data-dir="external"]',
          ),
        ),
        excludedClean:
          document.querySelectorAll(
            ".wordmark .mb-dir-arrow, .tabs .mb-dir-arrow, #download .mb-dir-arrow, #still .mb-dir-arrow, #screenshot .mb-dir-arrow, #tour .mb-dir-arrow, #settings-menu .mb-dir-arrow",
          ).length === 0,
        manualCardsInTitle:
          document.querySelectorAll("#manuals .mb-link-card .mb-card-title .mb-dir-arrow").length ===
            document.querySelectorAll("#manuals .mb-link-card").length &&
          document.querySelectorAll("#manuals .mb-link-card .mb-card-body .mb-dir-arrow").length ===
            0,
      };
      const orphanedArrowsDesktop = [...document.querySelectorAll(".mb-dir-arrow")].filter(
        (arrow) => {
          const tail = arrow.closest(".mb-link-tail");
          if (!tail) return true;
          const ar = arrow.getBoundingClientRect();
          const tr = tail.getBoundingClientRect();
          if (ar.width === 0 || ar.height === 0) return true;
          return ar.left <= tr.left || tr.height > ar.height * 2.4;
        },
      ).length;

      return {
        siteHeaders,
        kpressSiteHeaders,
        captionAboveFrameGap: frame.top - captionRect.bottom,
        captionBelowTabsGap: captionRect.top - tabsRect.bottom,
        captionCenterOffset: Math.abs(
          (captionRect.left + captionRect.right) / 2 - (frame.left + frame.right) / 2,
        ),
        actionsCenterOffset: Math.abs(
          (actionsRect.left + actionsRect.right) / 2 - (frame.left + frame.right) / 2,
        ),
        maxFrameTopShift,
        captionGap: foot.top - frame.bottom,
        tourInFoot: footEl.contains(tourEl),
        tourBelowFoot: tourRect.top >= foot.bottom - 1,
        wordmarkX: wordmark.x,
        navRight: nav.right,
        settingsRight: settings.right,
        viewportWidth: window.innerWidth,
        macHeightBefore,
        cliHeightBefore,
        macHeightAfter,
        hasMacDialog,
        playDisplay,
        walkthroughCloseDisplay,
        nestedAnchors,
        featureCardCount: featureCards.length,
        featureCardAllDivs: [...featureCards].every((el) => el.tagName === "DIV"),
        introParagraphs,
        svgChecks,
        dirArrows,
        orphanedArrowsDesktop,
        loadCls,
        interactionCls,
      };
    })()`);
    assert.equal(homeMetrics.siteHeaders, 1, `${theme} homepage must have one site header`);
    assert.equal(
      homeMetrics.kpressSiteHeaders,
      0,
      `${theme} homepage must not nest .kpress-site-header`,
    );
    assert.ok(
      homeMetrics.settingsRight <= homeMetrics.viewportWidth,
      `${theme} settings button clipped past viewport (${homeMetrics.settingsRight} > ${homeMetrics.viewportWidth})`,
    );
    assert.ok(
      homeMetrics.captionBelowTabsGap >= 10,
      `${theme} showcase caption must sit cleanly below tabs (gap=${homeMetrics.captionBelowTabsGap}px)`,
    );
    assert.ok(
      homeMetrics.captionAboveFrameGap >= 10,
      `${theme} showcase caption must sit cleanly above frame (gap=${homeMetrics.captionAboveFrameGap}px)`,
    );
    assert.ok(
      homeMetrics.captionCenterOffset <= 2,
      `${theme} showcase caption must be centered above frame (offset=${homeMetrics.captionCenterOffset}px)`,
    );
    assert.ok(
      homeMetrics.actionsCenterOffset <= 2,
      `${theme} showcase actions must be centered below frame (offset=${homeMetrics.actionsCenterOffset}px)`,
    );
    assert.equal(
      homeMetrics.maxFrameTopShift,
      0,
      `${theme} switching showcase tabs must not shift frame vertically (shift=${homeMetrics.maxFrameTopShift}px)`,
    );
    assert.ok(
      homeMetrics.captionGap >= 10,
      `${theme} showcase actions must be separated from frame (gap=${homeMetrics.captionGap}px)`,
    );
    assert.equal(
      homeMetrics.tourInFoot,
      false,
      `${theme} #tour must render outside .mb-showcase-foot`,
    );
    assert.equal(
      homeMetrics.tourBelowFoot,
      true,
      `${theme} #tour must sit below .mb-showcase-foot`,
    );
    assert.equal(
      homeMetrics.macHeightBefore,
      homeMetrics.macHeightAfter,
      `${theme} .mb-start-mac height must not change on Download click (${homeMetrics.macHeightBefore} -> ${homeMetrics.macHeightAfter})`,
    );
    assert.ok(
      Math.abs(homeMetrics.macHeightBefore - homeMetrics.cliHeightBefore) < 0.5,
      `${theme} .mb-start-mac and .mb-start-cli must stay equal height (${homeMetrics.macHeightBefore} vs ${homeMetrics.cliHeightBefore})`,
    );
    assert.equal(
      homeMetrics.hasMacDialog,
      false,
      `${theme} homepage must not render a mac-install-dialog popover`,
    );
    assert.ok(
      ["flex", "inline-flex"].includes(homeMetrics.playDisplay),
      `${theme} #play must render as flex/inline-flex (got ${homeMetrics.playDisplay})`,
    );
    assert.ok(
      ["flex", "inline-flex"].includes(homeMetrics.walkthroughCloseDisplay),
      `${theme} #walkthrough-dialog Close button must render as flex/inline-flex (got ${homeMetrics.walkthroughCloseDisplay})`,
    );
    assert.equal(homeMetrics.nestedAnchors, 0, `${theme} homepage must have zero nested <a> tags`);
    assert.equal(
      homeMetrics.featureCardCount,
      6,
      `${theme} homepage must render 6 single-source What It's Built For cards`,
    );
    assert.equal(
      homeMetrics.featureCardAllDivs,
      true,
      `${theme} What It's Built For cards must be <div> tiles, never <a>`,
    );
    assert.equal(
      homeMetrics.introParagraphs,
      2,
      `${theme} homepage must render 2 single-source README intro paragraphs`,
    );
    assert.deepEqual(
      homeMetrics.svgChecks,
      {
        download: true,
        play: true,
        pause: true,
        screenshot: true,
        tour: true,
        walkthroughClose: true,
      },
      `${theme} every showcase and modal control must render its Lucide SVG icon`,
    );
    assert.ok(
      homeMetrics.dirArrows.right > 0 &&
        homeMetrics.dirArrows.down > 0 &&
        homeMetrics.dirArrows.external > 0 &&
        homeMetrics.dirArrows.navGitHub &&
        homeMetrics.dirArrows.excludedClean &&
        homeMetrics.dirArrows.manualCardsInTitle,
      `${theme} directional link arrows mismatch: ${JSON.stringify(homeMetrics.dirArrows)}`,
    );
    assert.equal(
      homeMetrics.orphanedArrowsDesktop,
      0,
      `${theme} homepage must have zero orphaned directional arrows on desktop`,
    );
    await send("Emulation.setDeviceMetricsOverride", {
      width: 375,
      height: 812,
      deviceScaleFactor: 1,
      mobile: true,
    });
    const orphanedArrowsPhone = await evaluate(`(() => {
      return [...document.querySelectorAll(".mb-dir-arrow")].filter((arrow) => {
        const tail = arrow.closest(".mb-link-tail");
        if (!tail) return true;
        const ar = arrow.getBoundingClientRect();
        const tr = tail.getBoundingClientRect();
        if (ar.width === 0 || ar.height === 0) return true;
        return ar.left <= tr.left || tr.height > ar.height * 2.4;
      }).length;
    })()`);
    await send("Emulation.clearDeviceMetricsOverride");
    assert.equal(
      orphanedArrowsPhone,
      0,
      `${theme} homepage must have zero orphaned directional arrows at 375px phone width`,
    );
    assert.ok(
      homeMetrics.loadCls < 0.001,
      `${theme} homepage load CLS must stay near zero (got ${homeMetrics.loadCls})`,
    );
    assert.equal(
      homeMetrics.interactionCls,
      0,
      `${theme} homepage interaction CLS must be 0 (got ${homeMetrics.interactionCls})`,
    );
    await assertLinkCardHoverNoUnderline(theme);
    await evaluate(`document.querySelector('${docs}').click()`);
    await waitFor(
      `document.querySelector('${main} a.tab-btn.active[aria-current="page"]')?.textContent?.trim() === "Docs" && !!document.querySelector('.mb-doc-sidebar .mb-doc-nav-item.active')`,
    );
    await evaluate(`document.querySelector('.mb-doc-sidebar a[href="installation.html"]').click()`);
    await waitFor(
      `!!document.querySelector('.mb-doc-sidebar a[href="installation.html"].active') && !!document.querySelector('.kpress-toc-title') && !!document.querySelector('.kpress-doc-actions-badge')`,
    );
    await evaluate("document.fonts.ready.then(() => true)");
    await evaluate("Promise.all(document.getAnimations().map(a => a.finished))");
    const docActions = await evaluate(`(() => {
      const badges = [...document.querySelectorAll(".kpress-doc-actions-badge")].map((el) =>
        el.textContent.trim(),
      );
      const mdLink = document.querySelector(".kpress-doc-actions-btn")?.getAttribute("href");
      return { badges, mdLink };
    })()`);
    assert.deepEqual(
      docActions,
      { badges: ["MD"], mdLink: "installation.md" },
      `${theme} /docs/ must show only the [MD] badge linking to the Markdown twin`,
    );
    const docsMetrics = await evaluate(`(() => {
      const siteHeaders = document.querySelectorAll("header.mb-site-header").length;
      const kpressSiteHeaders = document.querySelectorAll(".kpress-site-header").length;
      const wordmark = document.querySelector(".mb-site-header .wordmark").getBoundingClientRect();
      const nav = document.querySelector(".mb-site-header nav").getBoundingClientRect();
      const sidebar = document.querySelector(".mb-doc-sidebar");
      const paneShadow = getComputedStyle(document.querySelector(".mb-doc-pane")).boxShadow;
      const sidebarBg = getComputedStyle(sidebar).backgroundColor;
      const pageBg = getComputedStyle(document.body).backgroundColor;
      const leftTitle = getComputedStyle(document.querySelector(".mb-doc-nav-title"));
      const rightTitle = getComputedStyle(document.querySelector(".kpress-toc-title"));
      const leftItem = getComputedStyle(document.querySelector(".mb-doc-nav-item:not(.active)"));
      const rightItem = getComputedStyle(
        document.querySelector(".kpress-toc-level-1 > a:not(.active)"),
      );
      return {
        siteHeaders,
        kpressSiteHeaders,
        wordmarkX: wordmark.x,
        navRight: nav.right,
        paneShadow,
        sidebarBg,
        pageBg,
        leftTitle: {
          fontFamily: leftTitle.fontFamily,
          fontSize: leftTitle.fontSize,
          fontWeight: leftTitle.fontWeight,
          color: leftTitle.color,
        },
        rightTitle: {
          fontFamily: rightTitle.fontFamily,
          fontSize: rightTitle.fontSize,
          fontWeight: rightTitle.fontWeight,
          color: rightTitle.color,
        },
        leftItem: {
          fontFamily: leftItem.fontFamily,
          fontSize: leftItem.fontSize,
          fontWeight: leftItem.fontWeight,
          color: leftItem.color,
        },
        rightItem: {
          fontFamily: rightItem.fontFamily,
          fontSize: rightItem.fontSize,
          fontWeight: rightItem.fontWeight,
          color: rightItem.color,
        },
      };
    })()`);
    assert.equal(docsMetrics.siteHeaders, 1, `${theme} docs must have one site header`);
    assert.equal(
      docsMetrics.kpressSiteHeaders,
      0,
      `${theme} docs must not nest .kpress-site-header`,
    );
    assert.equal(
      docsMetrics.paneShadow,
      "none",
      `${theme} docs pane must not cast a drop shadow onto the left nav`,
    );
    assert.equal(
      docsMetrics.sidebarBg,
      docsMetrics.pageBg,
      `${theme} left docs nav must share the plain page background`,
    );
    assert.deepEqual(
      docsMetrics.leftTitle,
      docsMetrics.rightTitle,
      `${theme} left nav headings must match right TOC headings`,
    );
    assert.deepEqual(
      docsMetrics.leftItem,
      docsMetrics.rightItem,
      `${theme} left nav links must match right TOC links`,
    );
    assert.ok(
      Math.abs(docsMetrics.wordmarkX - homeMetrics.wordmarkX) < 0.5 &&
        Math.abs(docsMetrics.navRight - homeMetrics.navRight) < 0.5,
      `${theme} top nav shifted between home and docs: ${JSON.stringify({ homeMetrics, docsMetrics })}`,
    );
    await inspect(
      theme,
      [main],
      [
        [".kpress-prose p", "Public Sans"],
        [".mb-doc-sidebar .mb-doc-nav-item.active", "Public Sans"],
      ],
    );
    // Open Metabrowser's Settings menu, switch to Serif, and confirm Gelasio takes over prose.
    await evaluate("document.getElementById('settings-btn').click()");
    await waitFor("!document.getElementById('settings-menu').hidden");
    await evaluate("document.querySelector('#settings-menu [data-font-choice=\"serif\"]').click()");
    await waitFor("document.documentElement.dataset.kpressProseFont === 'serif'");
    await evaluate("document.fonts.ready.then(() => true)");
    await assertFont(".kpress-prose p", "Gelasio");
    // Reset back to Sans and close menu so subsequent theme runs start cleanly.
    await evaluate("document.querySelector('#settings-menu [data-font-choice=\"sans\"]').click()");
    await waitFor("document.documentElement.dataset.kpressProseFont === 'sans'");
    await evaluate("document.getElementById('settings-btn').click()");

    // Verify medium-width docs layout (768px..959px, sidebar hidden, card shadow active):
    // document card must keep clean symmetric padding on both sides, never flush left.
    await send("Page.navigate", { url: new URL("docs/working-with-agents.html", url).href });
    await waitFor("document.readyState === 'complete'");
    for (const width of [840, 920]) {
      await send("Emulation.setDeviceMetricsOverride", {
        width,
        height: 900,
        deviceScaleFactor: 1,
        mobile: false,
      });
      await evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))");
      const med = await evaluate(`(() => {
        const pane = document.querySelector(".mb-doc-pane");
        const card = document.querySelector(".kpress-long-text");
        const bar = document.querySelector(".mb-site-bar");
        const barCs = getComputedStyle(bar);
        const paneRect = pane.getBoundingClientRect();
        const cardRect = card.getBoundingClientRect();
        const cardShadow = getComputedStyle(card).boxShadow;
        return {
          width: window.innerWidth,
          cardLeftGap: Math.round((cardRect.left - paneRect.left) * 100) / 100,
          cardRightGap: Math.round((pane.clientWidth - (cardRect.right - paneRect.left)) * 100) / 100,
          headerPadLeft: parseFloat(barCs.paddingLeft),
          paneOverflow: pane.scrollWidth - pane.clientWidth,
          cardShadow,
        };
      })()`);
      assert.ok(
        med.cardLeftGap >= med.headerPadLeft - 0.5,
        `${theme} medium-width (${width}px) docs card must keep left padding >= header gutter: ${JSON.stringify(med)}`,
      );
      assert.ok(
        med.cardRightGap >= med.headerPadLeft - 0.5,
        `${theme} medium-width (${width}px) docs card must keep right padding >= header gutter: ${JSON.stringify(med)}`,
      );
      assert.ok(
        Math.abs(med.cardLeftGap - med.cardRightGap) <= 2,
        `${theme} medium-width (${width}px) docs card must stay centered with symmetric side gutters: ${JSON.stringify(med)}`,
      );
      assert.ok(
        med.paneOverflow <= 0,
        `${theme} medium-width (${width}px) docs pane must not overflow horizontally: ${JSON.stringify(med)}`,
      );
    }
    await send("Emulation.setDeviceMetricsOverride", {
      width: 1440,
      height: 900,
      deviceScaleFactor: 1,
      mobile: false,
    });
    console.log(`${theme} passed`);
  }
} finally {
  await browser.close();
}
