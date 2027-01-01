// Which face rendered text is drawn in, in a real engine, under both reading fonts and both
// font sets: a document in the reading font, and chrome prose in sans under either
// (docs/design-system.md, "Serif Is for Documents").
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/prose-faces-chrome.mjs http://127.0.0.1:PORT COMMIT
//
// CHROME_PROFILES is where Chrome's profile goes (tests/dom/chrome-session.mjs);
// tests/test_prose_faces_chrome.py owns it and removes it, and serves a repository with a
// doc.md, a README.md the Overview shows, and a COMMIT with a body.
//
// A face is the cascade's answer: custom properties resolved where they are declared and
// inherited, KPress's prose token declared again on its own `.kpress` element, and the
// reading font and font set on <html>. A check of the stylesheets' text passed while a
// pull request's page set the Markdown files in its Changes in sans, because a rule on the
// whole page reached them. So this reads the computed family, and for the vendored faces
// the face Chrome drew the text with.
//
// The documents are the shell's own: a Markdown file's Document view and the Overview's
// README. The chrome prose is a commit's body. A pull request's texts are the same KPress
// article inside `.chrome-prose`, which the page puts on each text
// (tests/dom/github-pull-first-paint-behavior.js checks that on the production page); here
// the document's own article is placed in one. A Markdown file in a pull request's Changes
// is the diff plugin's rendered Markdown, built by its own exports, in the containers the
// pull request page and the diff view put it in, with their stylesheets. A plugin's
// Markdown view without KPress is the `md-body` convention: its text is a document, the
// host's message in such a view is chrome, and its text inside `.chrome-prose` is chrome.
//
// Each Markdown text also holds an h2. KPress sets its h2 italic, which a serif document
// keeps and a sans text does not: upright in chrome prose and under the sans reading font,
// with the size, weight, and margins it has under the serif one.
import { launchChrome } from "./chrome-session.mjs";

const [base, commit] = process.argv.slice(2);
// How long a page has to show what it is probed for. Each page's time from its navigation
// to the end of its read, the figure to weigh this against, is on the session's stderr as
// `<pass>, <path>: N ms`. A probe that never shows fails by name as it is found (`check`),
// so it is named even when its waits, one per pass, carry the run past the test's budget:
// the timeout's message includes this stderr.
const PROBE_WAIT_MS = 4000;
const PROBE_POLL_MS = 25;
// How long Chrome is asked again for the faces of a text it reports none for, as it does
// for text not laid out yet.
const FACE_RETRY_MS = 2000;
const FACE_POLL_MS = 50;
const failures = [];
let checks = 0;
// A failure is written as it is found, so a run cut short still says what failed.
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    const failure = `${label}${detail ? `: ${detail}` : ""}`;
    failures.push(failure);
    console.error(`FAILED ${failure}`);
  }
};

// In the page: wait for every probe's text, then mark the element that holds it directly
// and return its computed family, and the families the font set's tokens compute to.
//
// A probe's text is the one the pane shows. The shell builds a view in a connected, inert,
// transparent stage and moves its nodes into the pane when it commits (stagePreviewNode and
// createFilePreviewStage, app.js). A commit's body, found in its stage while its diff
// loaded, was read there: a rule that set the body in serif in the pane alone passed, and
// the move, which ends the node ID Chrome gave the node, came between DOM.querySelector
// and CSS.getPlatformFontsForNode ("Could not find node with given id", in CI). So a probe
// waits for its text outside any inert subtree, where the shell leaves it.
// A commit body also holds hidden plain text in the pane while its Markdown arrives.
// Wait for the visible text holder, which can replace that placeholder.
const MARK = `async (probes, waitMs, pollMs) => {
  const unstaged = (node) => node.closest("[inert]") === null;
  const holder = (probe) => {
    const scope = [...document.querySelectorAll(probe.selector)].find(unstaged);
    if (!scope) return null;
    return [scope, ...scope.querySelectorAll("*")].find((node) =>
      [...node.childNodes].some(
        (child) => child.nodeType === 3 && child.textContent.includes(probe.text),
      ) && getComputedStyle(node).visibility === "visible",
    ) ?? null;
  };
  // The probe's h2, by its text, when the probe names one.
  const heading = (probe) =>
    [...document.querySelectorAll(probe.selector + " h2")].find(
      (node) => unstaged(node) && node.textContent.includes(probe.heading),
    ) ?? null;
  const shown = (probe) =>
    holder(probe) !== null && (probe.heading === undefined || heading(probe) !== null);
  const deadline = performance.now() + waitMs;
  while (probes.some((probe) => !shown(probe)) && performance.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, pollMs));
  }
  // A text just placed has a style but no layout yet, and Chrome reports the faces of laid
  // out text only: a commit's body read on the frame it was placed in reported none, in CI.
  // So lay it out, then let the faces it asks for load.
  for (const probe of probes) {
    holder(probe)?.getBoundingClientRect();
  }
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  await document.fonts.ready;
  const reference = (token) => {
    const span = document.createElement("span");
    span.style.fontFamily = "var(" + token + ")";
    document.body.append(span);
    const family = getComputedStyle(span).fontFamily;
    span.remove();
    return family;
  };
  const xHeight = (element) => {
    const sample = document.createElement("span");
    sample.style.cssText = "position:absolute;width:0;height:100ex";
    element.append(sample);
    const height = sample.getBoundingClientRect().height / 100;
    sample.remove();
    return height;
  };
  const rootStyle = getComputedStyle(document.documentElement);
  const inlineScale = Number.parseFloat(rootStyle.getPropertyValue("--inline-code-scale"));
  const blockScale = Number.parseFloat(rootStyle.getPropertyValue("--code-block-scale"));
  const chromeBlockScale = Number.parseFloat(
    rootStyle.getPropertyValue("--chrome-code-block-scale"),
  );
  const monoBlockScale = Number.parseFloat(rootStyle.getPropertyValue("--mono-block-scale"));
  if (!(inlineScale > 0 && inlineScale < 1)) {
    throw new Error("inline code's optical scale must be below one");
  }
  if (!(blockScale > 0 && blockScale < inlineScale)) {
    throw new Error("document code block optical scale must sit below inline code scale");
  }
  if (!(chromeBlockScale > 0 && chromeBlockScale < blockScale)) {
    throw new Error("chrome-prose code block optical scale must sit below document code block scale");
  }
  if (!(monoBlockScale > 0 && monoBlockScale < 1)) {
    throw new Error("standalone chrome mono block scale must be below one");
  }
  const chromeBodyRef = document.createElement("span");
  chromeBodyRef.style.cssText =
    "position:absolute;font-family:var(--font-sans);font-size:var(--body-font-size);font-size-adjust:none";
  document.body.append(chromeBodyRef);
  const chromeBodyEx = xHeight(chromeBodyRef);
  chromeBodyRef.remove();
  const fontSansExHeight = Number.parseFloat(rootStyle.getPropertyValue("--font-sans-ex-height"));
  // Vendored KPress sans (Source Sans 3) matches --app-sans-kpress-ex-height on every OS;
  // --app-sans-system-ex-height is calibrated to macOS SF Pro (0.526), while Linux system-ui
  // (DejaVu Sans) has a taller x-height (~0.571). Check exact font-size-adjust invariance
  // on every OS, and also hold live chromeBodyEx parity whenever the active sans matches its
  // declared --font-sans-ex-height token (KPress everywhere + macOS System).
  // Compute 12 * (fontSansExHeight * monoBlockScale * (14 / 12)) directly since CSS custom
  // properties return the un-evaluated calc(...) string to getPropertyValue().
  const expectedChromeBlockEx = fontSansExHeight * monoBlockScale * 14;
  const sansMatchesToken = Math.abs(chromeBodyEx / 14 - fontSansExHeight) <= 0.02;
  const codeStyle = (scope, selector, role = "inline") => {
    const code = scope.querySelector(selector);
    if (!code) return null;
    const style = getComputedStyle(code);
    const {
      fontSize,
      fontFamily,
      fontSizeAdjust,
      borderTopWidth,
      backgroundColor,
      paddingLeft,
      paddingTop,
    } = style;
    const ex = xHeight(code);
    if (role === "prose-block" || role === "chrome-prose-block") {
      // Both <pre> and <pre><code> measure against the enclosing prose parent of <pre>,
      // proving exact --code-block-scale (documents) or --chrome-code-block-scale
      // (.chrome-prose / tooltips) and zero 1ex compounding.
      const pre = code.tagName === "PRE" ? code : code.closest("pre");
      const enclosing = pre?.parentElement ?? code.parentElement;
      const encEx = xHeight(enclosing);
      const target = role === "chrome-prose-block" ? chromeBlockScale : blockScale;
      return {
        fontFamily,
        fontSize: Number.parseFloat(fontSize),
        fontSizeAdjust,
        ex,
        encEx,
        expected: encEx * target,
        ratio: ex / encEx,
        targetRatio: target,
      };
    }
    if (role === "chrome-block") {
      const expected = sansMatchesToken ? chromeBodyEx * monoBlockScale : expectedChromeBlockEx;
      return {
        fontFamily,
        fontSize: Number.parseFloat(fontSize),
        fontSizeAdjust,
        ex,
        encEx: chromeBodyEx,
        expected,
        ratio: ex / chromeBodyEx,
        targetRatio: monoBlockScale,
        nominalPx: 12,
      };
    }
    if (role === "chrome-sans") {
      return {
        fontFamily,
        fontSize: Number.parseFloat(fontSize),
        fontSizeAdjust,
        ex,
        encEx: chromeBodyEx,
        expected: chromeBodyEx,
        ratio: ex / chromeBodyEx,
        targetRatio: 1,
        nominalPx: 14,
      };
    }
    const parent = code.parentElement;
    const encEx = xHeight(parent);
    return {
      fontFamily,
      fontSize: Number.parseFloat(fontSize),
      fontSizeAdjust,
      borderTopWidth,
      backgroundColor,
      paddingLeft,
      paddingTop,
      ex,
      encEx,
      expected: encEx * inlineScale,
      ratio: ex / encEx,
      targetRatio: inlineScale,
    };
  };
  const docScope = [...document.querySelectorAll(".metabrowser-markdown-document")].find(unstaged);
  let barePreFrame = null;
  let tableWrapChecks = null;
  if (docScope) {
    const fenced = docScope.querySelector("pre.kpress-code");
    const bare = docScope.querySelector("pre:not(.kpress-code):not(.code-block)");
    if (fenced && bare) {
      const f = getComputedStyle(fenced);
      const b = getComputedStyle(bare);
      barePreFrame = {
        borderStyle: b.borderTopStyle,
        borderWidth: b.borderTopWidth,
        borderMatches: b.borderTopColor === f.borderTopColor,
        bgMatches: b.backgroundColor === f.backgroundColor,
        paddingMatches: b.paddingLeft === f.paddingLeft && Number.parseFloat(b.paddingLeft) > 0,
      };
    }
    const table = docScope.querySelector("table");
    const th = table?.querySelector("th");
    const td = table?.querySelector("td");
    const docBodySize = Number.parseFloat(rootStyle.getPropertyValue("--document-body-font-size"));
    if (table && th && td) {
      const thStyle = getComputedStyle(th);
      const tdStyle = getComputedStyle(td);
      tableWrapChecks = {
        thWordBreak: thStyle.wordBreak,
        thOverflowWrap: thStyle.overflowWrap,
        thHyphens: thStyle.hyphens,
        thMinWidth: thStyle.minWidth,
        tdWordBreak: tdStyle.wordBreak,
        tdOverflowWrap: tdStyle.overflowWrap,
        tdHyphens: tdStyle.hyphens,
        tdMinWidth: tdStyle.minWidth,
        tdFontSize: Number.parseFloat(tdStyle.fontSize),
        expectedTableFontSize: docBodySize * 0.9,
        tdWbrCount: table.querySelectorAll("td wbr").length,
      };
    }
  }
  const tooltipScope = document.querySelector('[data-face-place="kpress-tooltip"] .kpress-tooltip');
  const chromeMonoScope = document.querySelector('[data-face-place="chrome-mono"]');
  const commitDiffLine = [
    ...document.querySelectorAll("#preview-pane :is(.diff-line, .diff-split-side)"),
  ].find(unstaged);
  const commitBodyPre = [
    ...document.querySelectorAll("#preview-pane .git-commit-body pre.kpress-code"),
  ].find(unstaged);
  const commitSha = [...document.querySelectorAll("#preview-pane .git-commit-sha")].find(unstaged);
  const commitHunkHeader = [...document.querySelectorAll("#preview-pane .diff-hunk-header")].find(
    unstaged,
  );
  const commitChecks =
    commitDiffLine && commitBodyPre && commitSha && commitHunkHeader
      ? {
          diffLine: codeStyle(
            commitDiffLine.parentElement,
            ":is(.diff-line, .diff-split-side)",
            "chrome-block",
          ),
          bodyPreEx: xHeight(commitBodyPre),
          bodyPreEncEx: xHeight(commitBodyPre.parentElement),
          bodyPreEncSize: Number.parseFloat(
            getComputedStyle(commitBodyPre.parentElement).fontSize,
          ),
          diffLineEx: xHeight(commitDiffLine),
          sha: {
            fontFamily: getComputedStyle(commitSha).fontFamily,
            fontSize: Number.parseFloat(getComputedStyle(commitSha).fontSize),
            ex: xHeight(commitSha),
            encEx: xHeight(commitSha.closest(".git-commit-revision-line")),
            expectedEx: sansMatchesToken
              ? xHeight(commitSha.closest(".git-commit-revision-line"))
              : Number.parseFloat(getComputedStyle(commitSha).fontSize) * fontSansExHeight,
          },
          sansMatchesToken,
          fontSansExHeight,
          chromeBodyEx,
          hunkHeader: {
            fontFamily: getComputedStyle(commitHunkHeader).fontFamily,
            fontSize: Number.parseFloat(getComputedStyle(commitHunkHeader).fontSize),
            fontSizeAdjust: getComputedStyle(commitHunkHeader).fontSizeAdjust,
          },
        }
      : null;
  return {
    html: [document.documentElement.dataset.proseFont, document.documentElement.dataset.appFont],
    stacks: {
      "sans kpress": reference("--app-sans-kpress"),
      "sans system": reference("--app-sans-system"),
      "serif system": reference("--app-serif-system"),
      // What the rest of the chrome reads, whatever it resolves to.
      chrome: reference("--font-sans"),
      mono: reference("--font-mono"),
    },
    barePreFrame,
    tableWrapChecks,
    tooltipChecks: tooltipScope
      ? [
          ["p > code", "inline", codeStyle(tooltipScope, "p > code", "inline")],
          ["p > kbd", "inline", codeStyle(tooltipScope, "p > kbd", "inline")],
          ["p > samp", "inline", codeStyle(tooltipScope, "p > samp", "inline")],
          ["pre", "chrome-prose-block", codeStyle(tooltipScope, "pre", "chrome-prose-block")],
          [
            "pre > code",
            "chrome-prose-block",
            codeStyle(tooltipScope, "pre > code", "chrome-prose-block"),
          ],
        ]
      : null,
    chromeMonoChecks: chromeMonoScope
      ? {
          inline: [
            [".notice > code", codeStyle(chromeMonoScope, ".notice > code", "inline")],
            [
              ".event-log-details-open > code",
              codeStyle(chromeMonoScope, ".event-log-details-open > code", "inline"),
            ],
            [".modal-body > code", codeStyle(chromeMonoScope, ".modal-body > code", "inline")],
          ],
          blocks: [
            [".code-block > code", codeStyle(chromeMonoScope, ".code-block > code", "chrome-block")],
            [
              ".source-line-numbers",
              codeStyle(chromeMonoScope, ".source-line-numbers", "chrome-block"),
            ],
            [
              ".metabrowser-diff-host .diff-line",
              codeStyle(chromeMonoScope, ".metabrowser-diff-host .diff-line", "chrome-block"),
            ],
            [".data-literal", codeStyle(chromeMonoScope, ".data-literal", "chrome-block")],
            [".structured-tree", codeStyle(chromeMonoScope, ".structured-tree", "chrome-block")],
            [".github-pull-hunk", codeStyle(chromeMonoScope, ".github-pull-hunk", "chrome-block")],
            [".event-log-name", codeStyle(chromeMonoScope, ".event-log-name", "chrome-block")],
            [
              ".event-log-fact-value",
              codeStyle(chromeMonoScope, ".event-log-fact-value", "chrome-block"),
            ],
            [".event-log-attrs", codeStyle(chromeMonoScope, ".event-log-attrs", "chrome-block")],
            [
              ".event-log-cell-start",
              codeStyle(chromeMonoScope, ".event-log-cell-start", "chrome-block"),
            ],
          ],
          sans: [
            [
              ".github-commit-body-pre",
              codeStyle(chromeMonoScope, ".github-commit-body-pre", "chrome-sans"),
            ],
            [
              '.event-log-name[data-prose="true"]',
              codeStyle(chromeMonoScope, '.event-log-name[data-prose="true"]', "chrome-sans"),
            ],
          ],
          tokMeta: (() => {
            const node = chromeMonoScope.querySelector(".structured-tree .tok-meta");
            if (!node) return null;
            const style = getComputedStyle(node);
            return { fontFamily: style.fontFamily, fontSizeAdjust: style.fontSizeAdjust };
          })(),
        }
      : null,
    commitChecks,
    probes: probes.map((probe) => {
      const node = holder(probe);
      if (node === null) return { name: probe.name, missing: true };
      node.setAttribute("data-face-probe", probe.name);
      const found = {
        name: probe.name,
        family: getComputedStyle(node).fontFamily,
        code: probe.code?.map(([selector, role]) =>
          codeStyle(node.closest(probe.selector), selector, role),
        ),
      };
      if (probe.heading !== undefined) {
        const h2 = heading(probe);
        if (h2 === null) return { ...found, h2: null };
        const style = getComputedStyle(h2);
        found.h2 = {
          style: style.fontStyle,
          // What the h2 keeps under either face: its size, weight and spacing.
          box: [style.fontSize, style.fontWeight, style.marginTop, style.marginBottom].join(" "),
        };
      }
      return found;
    }),
  };
}`;

// In the page: text placed where the app puts it, each under an element whose
// `data-face-place` the probes find it by; every other class is the production markup's.
const PLACE = `(async () => {
  const mb = window.metabrowser;
  await mb.ensureKindAssets("pull-request");
  await mb.ensureKindAssets("diff");
  await mb.ensureKindAssets("event-log");
  await mb.loadStructuredTree();
  await mb.ensureAsset("inert-html");
  const inert = window.MetabrowserInertHtml;
  const { blockRow, changeRuns, sanitizeBlock } = await import(
    "/plugin-static/diff/diff-markdown.js"
  );
  const place = (name, chain, content) => {
    const outer = document.createElement("div");
    outer.setAttribute("data-face-place", name);
    let inner = outer;
    for (const [tag, className] of chain) {
      const next = document.createElement(tag);
      next.className = className;
      inner.append(next);
      inner = next;
    }
    inner.append(content);
    document.body.append(outer);
  };
  // A pull request's text: kpressHost's host and article in textBlock's element.
  const article = document.querySelector(".metabrowser-markdown-document > article.kpress").cloneNode(true);
  for (const node of article.querySelectorAll("p")) {
    if (node.textContent.includes("A paragraph of document prose")) {
      node.textContent = "A message about the content.";
    }
  }
  for (const node of article.querySelectorAll("h2")) {
    if (node.textContent.includes("A document section")) {
      node.textContent = "A message section";
    }
  }
  place("chrome-prose", [["div", "github-pull-text chrome-prose"], ["div", "metabrowser-kpress-host"]], article);
  // A Markdown file in Changes: diff-markdown.js's article and block rows, in their change
  // and run, in its section of the diff view, in the pull request page.
  const rendered = document.createElement("article");
  rendered.className = "kpress kpress-inert diff-markdown";
  const blocks = document.createDocumentFragment();
  const template = document.createElement("template");
  const build = (html) => sanitizeBlock(html, inert, template, document, () => false);
  blocks.append(
    ...changeRuns(
      [
        { kind: "added", html: "<h1>Comparison (<code>current</code>)</h1>" },
        { kind: "added", html: "<h2>A section among the changes <code>check</code></h2>" },
        { kind: "added", html: "<p>A Markdown file among a pull request's changes. <code>result</code></p>" },
        { kind: "added", html: '<pre class="kpress-code"><code>diff --check</code></pre>' },
      ].map((block) => blockRow(block, build)),
    ),
  );
  rendered.append(blocks);
  place(
    "changes",
    [
      ["div", "content-body pull-request-host github-pull"],
      ["div", "github-pull-body"],
      ["div", "github-pull-diff metabrowser-diff-host"],
      ["div", "diff-root"],
      ["section", "diff-file"],
    ],
    rendered,
  );
  // A plugin's view with the manifest's md-body container.
  const view = (html) => {
    const node = document.createElement("div");
    node.className = "content-body md-body";
    node.innerHTML = html;
    return node;
  };
  place("md-body", [], view(
    "<h1>Report (<code>summary</code>)</h1>" +
    "<h2>A plugin's section <code>details</code></h2>" +
    "<p>A plugin's Markdown view.</p><pre><code>example --help</code></pre>",
  ));
  // What view-composition.js writes into a view whose render threw.
  place(
    "md-body-message",
    [],
    view('<div class="preview-empty" role="alert">Could not display this view. Reload the page to try again.</div>'),
  );
  place(
    "md-body-chrome-prose",
    [["div", "chrome-prose"]],
    view("<h2>A message's section</h2><p>A message in a plugin's Markdown.</p>"),
  );
  // Body-portaled KPress tooltip with inline code, kbd, samp, and a <pre><code> block.
  const tooltip = document.createElement("div");
  tooltip.className = "kpress-tooltip kpress-tooltip-visible";
  tooltip.style.cssText = "position:static;opacity:1;visibility:visible";
  tooltip.innerHTML =
    '<div class="kpress-tooltip-content">' +
    "<p>Tooltip prose with <code>tip_code</code>, <kbd>K</kbd>, and <samp>ok</samp>.</p>" +
    "<pre><code>tip_block()</code></pre>" +
    "</div>";
  place("kpress-tooltip", [], tooltip);
  // App chrome inline code, standalone 12 px chrome monospace blocks, PR commit prose,
  // Event Log rows/facts/tables, and sans elements nested inside monospace containers.
  const chromeMono = document.createElement("div");
  chromeMono.innerHTML =
    '<div class="notice">Run <code>metab config set inventory_max_files 1000</code> and restart.</div>' +
    '<div class="event-log-details-open">Browse log: <code>metab logs serve</code></div>' +
    '<div class="modal-body">Pass <code>--port 8000</code> to bind.</div>' +
    '<pre class="code-block metabrowser-source-lines">' +
    '<span class="source-line-numbers">1</span><code>source_line()</code></pre>' +
    '<div class="metabrowser-diff-host"><div class="diff-line"><span class="diff-line-text">+ unified_line()</span></div></div>' +
    '<table><tr><td class="data-literal">null</td></tr></table>' +
    '<div class="structured-tree"><span class="tok-key">items</span><span class="tok-meta">(3 more)</span></div>' +
    '<pre class="github-pull-hunk"><span class="github-pull-hunk-line">+ added_line</span></pre>' +
    '<pre class="github-commit-body-pre">PR commit body prose stays sans.</pre>' +
    '<div class="event-log-row-head"><span class="event-log-name">GET /api/tree</span>' +
    '<span class="event-log-name" data-prose="true">Loaded folder tree</span></div>' +
    '<dl class="event-log-facts"><dt>Command</dt><dd class="event-log-fact-value">git status</dd></dl>' +
    '<pre class="event-log-attrs">{"ok":true}</pre>' +
    '<table class="event-log-table"><tbody><tr><td class="event-log-cell event-log-cell-start">git.log</td></tr></tbody></table>';
  place("chrome-mono", [], chromeMono);
})()`;

const DOCUMENT = "document";
const CHROME = "chrome";
const PAGES = [
  {
    path: "/view/doc.md",
    place: true,
    probes: [
      {
        name: "the Document view",
        kind: DOCUMENT,
        selector: ".metabrowser-markdown-document",
        text: "A paragraph of document prose",
        heading: "A document section",
        code: [
          ["h1 > code", "inline-unboxed"],
          ["h2 a code", "inline-unboxed"],
          ["p em code", "inline-boxed"],
          ["p > kbd", "inline"],
          ["p > samp", "inline"],
          ["th code", "inline-unboxed"],
          ["td code", "inline-unboxed"],
          ["pre.kpress-code", "prose-block"],
          ["pre.kpress-code > code", "prose-block"],
          ["pre:not(.kpress-code):not(.code-block)", "prose-block"],
          ["pre:not(.kpress-code):not(.code-block) > code", "prose-block"],
        ],
      },
      {
        name: "chrome prose's KPress Markdown",
        kind: CHROME,
        selector: '[data-face-place="chrome-prose"]',
        text: "A message about the content.",
        heading: "A message section",
        code: [
          ["h1 > code", "inline-unboxed"],
          ["pre.kpress-code > code", "chrome-prose-block"],
          ["pre:not(.kpress-code):not(.code-block) > code", "chrome-prose-block"],
        ],
      },
      {
        name: "a Markdown file in a pull request's Changes",
        kind: DOCUMENT,
        selector: '[data-face-place="changes"]',
        text: "A Markdown file among",
        heading: "A section among the changes",
        code: [
          ["h1 > code", "inline-unboxed"],
          ["h2 > code", "inline-unboxed"],
          ["p > code", "inline-boxed"],
          ["pre.kpress-code > code", "prose-block"],
        ],
      },
      {
        name: "a plugin's md-body Markdown",
        kind: DOCUMENT,
        selector: '[data-face-place="md-body"]',
        text: "A plugin's Markdown view.",
        heading: "A plugin's section",
        code: [
          ["h1 > code", "inline-unboxed"],
          ["h2 > code", "inline-unboxed"],
          ["pre", "prose-block"],
          ["pre > code", "prose-block"],
        ],
        // The md-body fallback's own h2, which no rule sets italic.
        fallback: true,
      },
      {
        name: "the host's message in a plugin's md-body view",
        kind: CHROME,
        selector: '[data-face-place="md-body-message"]',
        text: "Could not display this view.",
        // The host's own chrome, not chrome prose: it reads the chrome's face.
        face: "chrome",
      },
      {
        name: "md-body Markdown inside chrome prose",
        kind: CHROME,
        selector: '[data-face-place="md-body-chrome-prose"]',
        text: "A message in a plugin's Markdown.",
        heading: "A message's section",
        fallback: true,
      },
    ],
  },
  {
    path: "/view/",
    probes: [
      {
        name: "the Overview's README",
        kind: DOCUMENT,
        selector: ".folder-overview-panel .metabrowser-markdown-document",
        text: "A paragraph of README prose",
        heading: "A README section",
        code: [
          ["h1 > code", "inline-unboxed"],
          ["p > code", "inline-boxed"],
          ["pre.kpress-code > code", "prose-block"],
          ["pre:not(.kpress-code):not(.code-block) > code", "prose-block"],
        ],
      },
    ],
  },
  {
    path: () => `/commit/${commit}`,
    probes: [
      {
        name: "a commit's body",
        kind: CHROME,
        selector: ".git-commit-body",
        text: "A commit body paragraph",
        code: [
          ["p > code", "inline"],
          ["pre.kpress-code", "chrome-prose-block"],
          ["pre.kpress-code > code", "chrome-prose-block"],
        ],
      },
    ],
  },
];

async function main() {
  const bin = process.env.CHROME_BIN;
  const profiles = process.env.CHROME_PROFILES;
  if (!bin || !profiles || !base || !commit) {
    throw new Error("CHROME_BIN, CHROME_PROFILES, a server address, and a commit are required");
  }
  const browser = await launchChrome(bin, { profiles });
  try {
    for (const domain of ["Page", "DOM", "CSS", "Network"]) {
      await browser.send(`${domain}.enable`);
    }
    // The faces Chrome drew the probe's text with: its own text nodes' platform fonts,
    // asked again while Chrome reports none.
    const drawn = async (name) => {
      const deadline = Date.now() + FACE_RETRY_MS;
      for (;;) {
        const { root } = await browser.send("DOM.getDocument", { depth: -1 });
        const { nodeId } = await browser.send("DOM.querySelector", {
          nodeId: root.nodeId,
          selector: `[data-face-probe="${name}"]`,
        });
        if (!nodeId) {
          return "(the text left the page)";
        }
        const { fonts } = await browser.send("CSS.getPlatformFontsForNode", { nodeId });
        if (fonts.length > 0 || Date.now() > deadline) {
          return fonts.map((font) => font.familyName).join(" + ") || "(no face reported)";
        }
        await new Promise((resolve) => setTimeout(resolve, FACE_POLL_MS));
      }
    };
    // Each h2's size, weight and margins under the serif reading font, by font set.
    const serifBoxes = new Map();
    for (const prose of ["serif", "sans"]) {
      for (const set of ["kpress", "system"]) {
        await browser.send("Network.clearBrowserCookies");
        const host = new URL(base).hostname;
        for (const [name, value] of [
          ["metabrowser.proseFont", prose],
          ["metabrowser.interfaceFont", set],
        ]) {
          await browser.send("Network.setCookie", { name, value, domain: host, path: "/" });
        }
        for (const page of PAGES) {
          const path = typeof page.path === "function" ? page.path() : page.path;
          const started = Date.now();
          await browser.send("Page.navigate", { url: `${base}${path}` });
          await browser.waitFor("document.readyState === 'complete'", PROBE_WAIT_MS);
          if (page.place) {
            await browser.waitFor(
              "!!document.querySelector('.metabrowser-markdown-document > article.kpress .kpress-prose')",
              PROBE_WAIT_MS,
            );
            await browser.evaluate(PLACE);
          } else if (path.startsWith("/commit/")) {
            await browser.waitFor(
              "!!document.querySelector('#preview-pane :is(.diff-line, .diff-split-side)') && !!document.querySelector('#preview-pane .git-commit-body pre.kpress-code')",
              PROBE_WAIT_MS * 2,
            );
          }
          const read = await browser.evaluate(
            `(${MARK})(${JSON.stringify(page.probes)}, ${PROBE_WAIT_MS}, ${PROBE_POLL_MS})`,
          );
          const where = `${prose} reading font, ${set} fonts`;
          const withinOptical = (entry) =>
            entry != null && Math.abs(entry.ex - entry.expected) <= 0.015 * entry.expected;
          console.error(`${where}, ${path}: ${Date.now() - started} ms`);
          check(`${where}: <html> says so`, read.html.join(" ") === `${prose} ${set}`, read.html);
          if (page.place) {
            const docProbe = read.probes[0];
            const ratioOf = (list, sel) => {
              const found = list?.find(([s]) => s === sel);
              return found ? found[found.length - 1]?.ratio?.toFixed(3) : "?";
            };
            const docCodes = page.probes[0].code ?? [];
            const docRatio = (sel) =>
              docProbe?.code?.[docCodes.findIndex(([s]) => s === sel)]?.ratio?.toFixed(3) ?? "?";
            console.error(
              `  ratios [${where}]: doc-inline=${docRatio("p em code")}x kbd=${docRatio("p > kbd")}x ` +
                `fenced=${docRatio("pre.kpress-code > code")}x barePre=${docRatio("pre:not(.kpress-code):not(.code-block)")}x ` +
                `tipCode=${ratioOf(read.tooltipChecks, "p > code")}x tipPre=${ratioOf(read.tooltipChecks, "pre > code")}x ` +
                `noticeCode=${ratioOf(read.chromeMonoChecks?.inline, ".notice > code")}x ` +
                `source=${ratioOf(read.chromeMonoChecks?.blocks, ".code-block > code")}x ` +
                `evFact=${ratioOf(read.chromeMonoChecks?.blocks, ".event-log-fact-value")}x ` +
                `evCell=${ratioOf(read.chromeMonoChecks?.blocks, ".event-log-cell-start")}x ` +
                `prCommitBody=${ratioOf(read.chromeMonoChecks?.sans, ".github-commit-body-pre")}x`,
            );
            // Chrome prose is under the upright rule in both passes, so the serif-to-sans
            // guard below cannot see a change confined to it. Its KPress h2 is the
            // Document view's article placed in it, so the two boxes from one read match.
            const h2Of = (name) => read.probes[page.probes.findIndex((p) => p.name === name)]?.h2;
            const chromeH2 = h2Of("chrome prose's KPress Markdown");
            const documentH2 = h2Of("the Document view");
            check(
              `${where}: chrome prose's KPress h2 has the Document view h2's size, weight and spacing`,
              chromeH2 != null && documentH2 != null && chromeH2.box === documentH2.box,
              `${chromeH2?.box}, not ${documentH2?.box}`,
            );
            const frame = read.barePreFrame;
            check(
              `${where}: bare 4-space indented <pre> carries .kpress-code surface framing`,
              frame != null &&
                frame.borderStyle === "solid" &&
                frame.borderWidth === "1px" &&
                frame.borderMatches &&
                frame.bgMatches &&
                frame.paddingMatches,
              JSON.stringify(frame),
            );
            const tw = read.tableWrapChecks;
            check(
              `${where}: rendered Markdown table enforces 0.90x size and whole-word wrapping without header hyphenation or 6rem floor`,
              tw != null &&
                tw.thWordBreak === "normal" &&
                tw.thOverflowWrap === "break-word" &&
                tw.thHyphens === "none" &&
                tw.thMinWidth === "0px" &&
                tw.tdWordBreak === "normal" &&
                tw.tdOverflowWrap === "break-word" &&
                tw.tdHyphens === "none" &&
                tw.tdMinWidth === "0px" &&
                Math.abs(tw.tdFontSize - tw.expectedTableFontSize) <= 0.1 &&
                tw.tdWbrCount > 0,
              JSON.stringify(tw),
            );
            for (const [selector, role, entry] of read.tooltipChecks ?? []) {
              check(
                `${where}: KPress tooltip ${selector} matches ${role} optical x-height (±1.5%) and mono face`,
                withinOptical(entry) && entry.fontFamily === read.stacks.mono,
                entry
                  ? `${entry.ratio.toFixed(4)}x (target ${entry.targetRatio}x, ex=${entry.ex.toFixed(3)} vs ${entry.expected.toFixed(3)}); ${entry.fontFamily}`
                  : "missing tooltip probe",
              );
            }
            for (const [selector, entry] of read.chromeMonoChecks?.inline ?? []) {
              check(
                `${where}: chrome ${selector} matches inline optical x-height (±1.5%), mono face, and stays unboxed`,
                withinOptical(entry) &&
                  entry.fontFamily === read.stacks.mono &&
                  entry.borderTopWidth === "0px",
                entry
                  ? `${entry.ratio.toFixed(4)}x (ex=${entry.ex.toFixed(3)} vs ${entry.expected.toFixed(3)}), border=${entry.borderTopWidth}`
                  : "missing chrome inline probe",
              );
            }
            for (const [selector, entry] of read.chromeMonoChecks?.blocks ?? []) {
              check(
                `${where}: chrome block ${selector} is 12px nominal, mono face, and 0.92x optical x-height (±1.5%)`,
                withinOptical(entry) &&
                  entry.fontSize === 12 &&
                  entry.fontFamily === read.stacks.mono,
                entry
                  ? `${entry.fontSize}px, ${entry.ratio.toFixed(4)}x (ex=${entry.ex.toFixed(3)} vs ${entry.expected.toFixed(3)}); ${entry.fontFamily}`
                  : "missing chrome block probe",
              );
            }
            for (const [selector, entry] of read.chromeMonoChecks?.sans ?? []) {
              check(
                `${where}: ${selector} renders in unadjusted 14px chrome sans (1.00x ±1.5%)`,
                withinOptical(entry) &&
                  entry.fontSize === 14 &&
                  entry.fontFamily === read.stacks.chrome &&
                  entry.fontSizeAdjust === "none",
                entry
                  ? `${entry.fontSize}px, adj=${entry.fontSizeAdjust}, ${entry.ratio.toFixed(4)}x; ${entry.fontFamily}`
                  : "missing chrome sans probe",
              );
            }
            const tokMeta = read.chromeMonoChecks?.tokMeta;
            check(
              `${where}: .structured-tree .tok-meta resets to unadjusted chrome sans`,
              tokMeta != null &&
                tokMeta.fontFamily === read.stacks.chrome &&
                tokMeta.fontSizeAdjust === "none",
              JSON.stringify(tokMeta),
            );
          }
          if (path.startsWith("/commit/")) {
            const cc = read.commitChecks;
            if (cc) {
              console.error(
                `  commit [${where}]: bodyPre=${cc.bodyPreEx.toFixed(3)}px diffLine=${cc.diffLineEx.toFixed(3)}px ` +
                  `(${cc.diffLine?.ratio?.toFixed(3)}x) sha=${(cc.sha.ex / cc.sha.encEx).toFixed(3)}x`,
              );
            }
            check(
              `${where}: commit page .diff-line is 12px nominal, mono face, and 0.92x optical x-height (±1.5%)`,
              cc != null &&
                withinOptical(cc.diffLine) &&
                cc.diffLine.fontSize === 12 &&
                cc.diffLine.fontFamily === read.stacks.mono,
              JSON.stringify(cc?.diffLine),
            );
            const continuityOk =
              cc != null &&
              (set === "kpress" || cc.sansMatchesToken
                ? Math.abs(cc.bodyPreEx - cc.diffLineEx) <= 0.05
                : Math.abs(
                    cc.bodyPreEx * (cc.fontSansExHeight / (cc.bodyPreEncEx / cc.bodyPreEncSize)) -
                      cc.diffLineEx,
                  ) <= 0.05);
            check(
              `${where}: commit body code block and diff lines below it match within 0.05 px`,
              continuityOk,
              cc
                ? `bodyPre=${cc.bodyPreEx.toFixed(3)}px vs diff=${cc.diffLineEx.toFixed(3)}px (sansMatchesToken=${cc.sansMatchesToken})`
                : "missing",
            );
            check(
              `${where}: commit page .git-commit-sha matches revision line x-height (1.00x ±1.5%)`,
              cc != null &&
                cc.sha.fontFamily === read.stacks.mono &&
                Math.abs(cc.sha.ex - cc.sha.expectedEx) <= 0.015 * cc.sha.expectedEx,
              JSON.stringify(cc?.sha),
            );
            check(
              `${where}: commit page .diff-hunk-header stays unadjusted 12px sans`,
              cc != null &&
                cc.hunkHeader.fontSize === 12 &&
                cc.hunkHeader.fontFamily === read.stacks.chrome &&
                cc.hunkHeader.fontSizeAdjust === "none",
              JSON.stringify(cc?.hunkHeader),
            );
          }
          for (const [index, probe] of page.probes.entries()) {
            const found = read.probes[index];
            const label = `${where}: ${probe.name}`;
            if (found.missing) {
              check(`${label} is shown`, false);
              continue;
            }
            for (const [codeIdx, [selector, role]] of (probe.code ?? []).entries()) {
              const code = found.code[codeIdx];
              check(
                `${label}: ${selector} matches ${role} optical x-height (±1.5%) and uses the mono face`,
                withinOptical(code) && code.fontFamily === read.stacks.mono,
                code
                  ? `${code.ratio.toFixed(4)}x (target ${code.targetRatio.toFixed(4)}x, ex=${code.ex.toFixed(3)} vs ${code.expected.toFixed(3)}); ${code.fontFamily}`
                  : "no code shown",
              );
              if (role === "inline-unboxed") {
                check(
                  `${label}: ${selector} drops box border, background, and padding`,
                  code != null &&
                    code.borderTopWidth === "0px" &&
                    code.backgroundColor === "rgba(0, 0, 0, 0)" &&
                    code.paddingLeft === "0px" &&
                    code.paddingTop === "0px",
                  JSON.stringify(code),
                );
              } else if (role === "inline-boxed") {
                check(
                  `${label}: ${selector} keeps borderless tinted pill framing in body prose`,
                  code != null &&
                    code.borderTopWidth === "0px" &&
                    code.backgroundColor !== "rgba(0, 0, 0, 0)",
                  JSON.stringify(code),
                );
              }
            }
            const serif = probe.kind === DOCUMENT && prose === "serif";
            if (probe.heading !== undefined) {
              // KPress's h2 italic stays in the serif and goes in the sans. The md-body
              // fallback sets none.
              const italic = serif && !probe.fallback;
              const h2 = found.h2;
              check(
                `${label}: its h2 is ${italic ? "italic" : "upright"}`,
                h2 !== null && h2.style === (italic ? "italic" : "normal"),
                h2 === null ? "no h2 shown" : h2.style,
              );
              // Measured in the serif pass, which runs first, and held in the sans one.
              const key = `${set} ${probe.name}`;
              if (prose === "serif") {
                serifBoxes.set(key, h2?.box);
              } else {
                check(
                  `${label}: its h2 keeps its size, weight and spacing`,
                  h2 !== null && h2.box === serifBoxes.get(key),
                  `${h2?.box}, not ${serifBoxes.get(key)}`,
                );
              }
            }
            const faces = set === "kpress" ? await drawn(probe.name) : null;
            if (serif && set === "kpress") {
              // KPress's vendored reading face, which it names itself.
              check(
                `${label} is drawn in the vendored serif`,
                /PT Serif/.test(faces) && !/Source Sans/.test(faces),
                `${faces} (${found.family})`,
              );
              continue;
            }
            const want = read.stacks[probe.face ?? (serif ? "serif system" : `sans ${set}`)];
            check(
              `${label} is set in the ${serif ? "serif" : "sans"} of the ${set} fonts`,
              found.family === want,
              `${found.family}, not ${want}`,
            );
            if (faces !== null) {
              check(
                `${label} is drawn in the vendored sans`,
                /Source Sans 3/.test(faces) && !/PT Serif/.test(faces),
                faces,
              );
            }
          }
        }
      }
    }
  } finally {
    await browser.close();
  }
}

main()
  .catch((error) => {
    failures.push(`prose faces session threw: ${error?.stack || error}`);
    console.error(`FAILED ${failures.at(-1)}`);
  })
  .then(() => {
    if (failures.length > 0) {
      console.error(`${failures.length} of ${checks} checks failed`);
      process.exitCode = 1;
    } else {
      console.log(`prose faces in Chrome: ${checks} checks passed`);
    }
  });
