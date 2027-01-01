// The space around a heading in a pull request's text, laid out by a real engine: KPress's
// render of one Markdown text, rebuilt by the production inert path (static/inert-html.js),
// in the page's card under the shell's, the page's, and KPress's stylesheets, in headless
// Chrome. The same render is set in a document's frame beside it.
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     KPRESS_STATIC=/dir/with/kpress/css/and/fonts SPACING_INPUT=/path/to/input.json \
//     node tests/dom/github-pull-text-chrome.mjs
//
// tests/test_github_pull_text_chrome.py renders the texts, writes SPACING_INPUT ({sheets,
// texts: [{part, html}], document}), copies KPress's stylesheets and faces out of the
// installed package, owns the profile, and runs this in a process group of its own.
//
// The card is pull-page.js's own (`textBlock` and `kpressHost`): a card head, then the text,
// whose host holds `article.kpress.kpress-inert` around `kpressProse`. The document frame is
// the inert document render's (builtin_plugins/markdown/inert-render.js).
//
// A heading belongs to the section it opens, so it must sit nearer what follows it than what
// precedes it, at the top of a text as much as inside one: docs/design-system.md, "The Pull
// Request Page", "Text". Inside a text the space around a heading is KPress's, so each level
// after each kind of block must measure what it measures in a document. Margins and their
// collapsing are layout, which no browserless DOM computes.
//
// The sides of a box that holds prose are one token's too (docs/design-system.md, "Boxed
// Prose"): a pull request's text and a commit's message, in a wide pane and a narrow one,
// must lay out `--boxed-prose-padding-inline` on each side, more than the pane inset an h2
// sat a few pixels inside the border at, with the card head's text on the same x, nothing
// padded twice between the box's edge and the prose, and no overflow.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const STATIC = path.join(root, "src/metabrowser/static");
const GITHUB = path.join(root, "src/metabrowser/builtin_plugins/github");
const KPRESS = path.resolve(/** @type {string} */ (process.env.KPRESS_STATIC));
const INPUT = JSON.parse(
  fs.readFileSync(/** @type {string} */ (process.env.SPACING_INPUT), "utf8"),
);
const LEVELS = ["h1", "h2", "h3"];
const BLOCKS = ["p", "ul", "pre", "blockquote"];
const failures = [];
let checks = 0;
const check = (label, ok, detail = "") => {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
};

const DOC_MAX_CHARS = Number(INPUT.docMaxChars ?? 102);

// The order the page loads them in: KPress's tokens and the shell's sheet with the shell,
// the page's with the plugin, and KPress's document sheets with the first text's render.
const PAGE = `<!doctype html><html style="--doc-max-chars: ${DOC_MAX_CHARS}"><head><meta charset="utf-8"><title>pull text spacing</title>
<link rel="stylesheet" href="/kpress/css/style-tokens.css">
<link rel="stylesheet" href="/static/styles.css">
<link rel="stylesheet" href="/github/styles.css">
${INPUT.sheets.map((sheet) => `<link rel="stylesheet" href="/kpress/${sheet}">`).join("\n")}
<style>${INPUT.fontsetCss ?? ""}</style>
<script src="/static/inert-html.js"></script>
</head><body><div id="preview-frame" class="preview-frame" style="width: 1000px"><div id="preview-pane" class="preview-pane" data-kpress-viewport></div></div></body></html>`;

const TYPES = { ".css": "text/css", ".js": "text/javascript", ".woff2": "font/woff2" };
function serve() {
  const server = http.createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://localhost");
    let file = null;
    if (url.pathname === "/") {
      response.writeHead(200, { "content-type": "text/html" });
      response.end(PAGE);
      return;
    }
    if (url.pathname.startsWith("/static/")) {
      file = path.join(STATIC, url.pathname.slice(8));
    } else if (url.pathname.startsWith("/github/")) {
      file = path.join(GITHUB, url.pathname.slice(8));
    } else if (url.pathname.startsWith("/kpress/")) {
      file = path.join(KPRESS, url.pathname.slice(8));
    }
    const within = [root, KPRESS].some((dir) => file?.startsWith(dir + path.sep));
    if (!file || !within || !fs.existsSync(file)) {
      response.writeHead(404);
      response.end();
      return;
    }
    response.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "text/plain" });
    fs.createReadStream(file).pipe(response);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

// In the page: set each text in a card and the document in its frame, then read, for every
// heading, the space between its box and the box before it and after it.
const MEASURE = `async (texts, document_html, parityHtml = null, parityFontsets = [], docMaxChars = 102) => {
  const inert = window.MetabrowserInertHtml;
  const base = "https://github.com/octo/demo/pull/7";
  const el = (tag, className, children = []) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...children);
    return node;
  };
  const prose = (html) => inert.kpressProse(inert.sanitizeHtml(html, base), document);
  const cards = texts.map(({ part, html }) => {
    const text = el("div", "github-pull-text chrome-prose", [
      el("div", "metabrowser-kpress-host", [el("article", "kpress kpress-inert", [prose(html)])]),
    ]);
    text.setAttribute("data-part", part);
    return el("section", "page-card github-pull-card", [el("div", "github-pull-card-head", ["author opened"]), text]);
  });
  // A commit's message, as git-panel.js's placeCommitBody sets it: a card of its own, with no head.
  const commit = el("div", "git-commit-body page-card chrome-prose", [
    el("div", "metabrowser-kpress-host", [el("article", "kpress kpress-inert", [prose(texts[0].html)])]),
  ]);
  const article = el("article", "kpress kpress-doc kpress-inert", [el("div", "kpress-doc-layout", [prose(document_html)])]);
  article.setAttribute("data-kpress-card", "on");
  article.querySelector(".kpress-prose").classList.add("kpress-long-text");
  const frame = document.getElementById("preview-frame");
  const pane = document.getElementById("preview-pane");
  pane.replaceChildren(
    el("div", "github-pull", [el("div", "github-pull-body", cards)]),
    commit,
    el("div", "metabrowser-kpress-host", [article]),
  );
  await document.fonts.ready;
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const round = (value) => Math.round(value * 100) / 100;
  const read = (scope) => {
    const rows = [];
    for (const heading of scope.querySelectorAll(".kpress-prose > :is(h1, h2, h3, h4)")) {
      const before = heading.previousElementSibling;
      // A heading that opens a text: the box before it is the card head.
      const above = before ?? heading.closest(".github-pull-text")?.previousElementSibling;
      const after = heading.nextElementSibling;
      const box = heading.getBoundingClientRect();
      rows.push({
        part: heading.closest("[data-part]")?.getAttribute("data-part") ?? "document",
        level: heading.tagName.toLowerCase(),
        after: before ? before.tagName.toLowerCase() : "opening",
        above: above ? round(box.top - above.getBoundingClientRect().bottom) : null,
        below: after ? round(after.getBoundingClientRect().top - box.bottom) : null,
        next: after ? (after.classList.contains("kpress-table-wrap") ? "table" : after.tagName.toLowerCase()) : null,
      });
    }
    return rows;
  };
  const readTables = (scope) => {
    const rows = [];
    for (const wrap of scope.querySelectorAll(".kpress-prose .kpress-table-wrap")) {
      const cs = getComputedStyle(wrap);
      rows.push({
        nested: wrap.parentElement !== wrap.closest(".kpress-prose"),
        prevTag: wrap.previousElementSibling?.tagName.toLowerCase() ?? null,
        marginTop: round(parseFloat(cs.marginTop)),
        marginBottom: round(parseFloat(cs.marginBottom)),
      });
    }
    return rows;
  };
  const length = (value) => parseFloat(value);
  const rootStyle = getComputedStyle(document.documentElement);
  // Each box's sides at the pane's width: what its padding lays out, where its first heading
  // and its prose stand against it, and whether anything spills.
  const sides = async (width) => {
    frame.style.width = width + "px";
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const measureBox = (name, box, head) => {
      const style = getComputedStyle(box);
      const edge = box.getBoundingClientRect();
      const border = length(style.borderLeftWidth);
      const prose = box.querySelector(".kpress-prose");
      const proseBox = prose.getBoundingClientRect();
      const heading = box.querySelector(".kpress-prose > :is(h1, h2, h3)");
      const padLeft = length(style.paddingLeft);
      const padRight = length(style.paddingRight);
      const headStyle = head ? getComputedStyle(head) : null;
      return {
        name,
        width,
        padLeft,
        padRight,
        // The distance from the box's own content edge to its prose: nothing between them.
        proseGapLeft: round(proseBox.left - (edge.left + border + padLeft)),
        proseGapRight: round(edge.right - border - padRight - proseBox.right),
        headingFromBorder: heading
          ? round(heading.getBoundingClientRect().left - (edge.left + border))
          : null,
        headPadLeft: headStyle ? length(headStyle.paddingLeft) : null,
        spill: box.scrollWidth - box.clientWidth,
      };
    };
    const first = cards.find((card) => card.querySelector('[data-part="body"]'));
    const boxes = [
      measureBox("pull request text", first.querySelector(".github-pull-text"), first.querySelector(".github-pull-card-head")),
      measureBox("commit message", commit, null),
    ];
    return { boxes, paneSpill: pane.scrollWidth - pane.clientWidth };
  };
  const tableCard = cards.find((card) => card.querySelector('[data-part="issue_comment/3"]'));
  // Snapshot heading and table geometry at the 1000px baseline before resizing for narrow-pane checks.
  const textRows = cards
    .filter((card) => card !== tableCard)
    .flatMap((card) => read(card));
  const tableHeadingRows = tableCard ? read(tableCard) : [];
  const tableRows = tableCard ? readTables(tableCard) : [];
  const documentRows = read(article);
  const wide = await sides(900);
  const narrow = await sides(320);
  const token = length(rootStyle.getPropertyValue("--boxed-prose-padding-inline"));
  const paneInset = length(rootStyle.getPropertyValue("--pane-header-padding-x"));

  // Measure parity across all built-in fontsets and reading modes at docMaxChars,
  // compact .chrome-prose blockquote/list insets (wide and phone bands), and
  // responsive 70rem/72rem companion-rail zero-overflow checks inside .preview-frame.
  const parity = [];
  let sansModeParity = null;
  let phoneListIndentPx = null;
  let companionRail = null;
  if (parityHtml && parityFontsets.length > 0) {
    const prHeader = el("div", "github-pull-header page-header page-reading-column", [
      el("h1", "page-heading", ["Parity PR"]),
    ]);
    const prTabCol = el("div", "page-reading-column", [
      el("div", "tab-bar", [el("button", "tab-btn active", ["Conversation"])]),
    ]);
    const prText = el("div", "github-pull-text chrome-prose", [
      el("div", "metabrowser-kpress-host", [el("article", "kpress kpress-inert", [prose(parityHtml)])]),
    ]);
    const prCard = el("section", "page-card github-pull-card", [
      el("div", "github-pull-card-head", ["author opened"]),
      prText,
    ]);
    const prBody = el("div", "github-pull-body github-detail-main page-reading-column", [prCard]);
    const railSlot = el("div", "github-rail-slot page-reading-column", [
      el("div", "github-metadata-rail", [
        el("div", "github-rail-sections", [el("div", "github-rail-section", ["Reviewers"])]),
      ]),
    ]);
    const prLayout = el("div", "github-detail-layout", [prBody, railSlot]);
    const prHost = el("div", "content-body github-pull-host github-pull", [
      prHeader,
      prTabCol,
      prLayout,
    ]);
    const commitBody = el("div", "git-commit-body page-card chrome-prose", [
      el("div", "metabrowser-kpress-host", [el("article", "kpress kpress-inert", [prose(parityHtml)])]),
    ]);
    const commitCol = el("section", "git-commit-summary page-reading-column", [commitBody]);
    const docArticle = el("article", "kpress kpress-doc kpress-inert", [
      el("div", "kpress-doc-layout", [prose(parityHtml)]),
    ]);
    docArticle.setAttribute("data-kpress-card", "on");
    docArticle.querySelector(".kpress-prose").classList.add("kpress-long-text");
    const docHost = el("div", "content-body metabrowser-kpress-host", [docArticle]);

    pane.replaceChildren(prHost, commitCol, docHost);
    frame.style.width = "1280px";
    document.documentElement.style.setProperty("--doc-max-chars", String(docMaxChars));
    const sampleParity = async (fontsetId, proseFont = null) => {
      document.documentElement.setAttribute("data-app-font", fontsetId);
      if (proseFont) {
        document.documentElement.setAttribute("data-prose-font", proseFont);
      } else {
        document.documentElement.removeAttribute("data-prose-font");
      }
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const prP = prText.querySelector(".kpress-prose > p");
      const commitP = commitBody.querySelector(".kpress-prose > p");
      const docP = docArticle.querySelector(".kpress-prose > p");
      const prBq = prText.querySelector(".kpress-prose blockquote");
      const docBq = docArticle.querySelector(".kpress-prose blockquote");
      const prUl = prText.querySelector(".kpress-prose ul");
      const prOl = prText.querySelector(".kpress-prose ol");
      const docUl = docArticle.querySelector(".kpress-prose ul");
      const rootCs = getComputedStyle(document.documentElement);
      const bodyPx = length(rootCs.getPropertyValue("--document-body-font-size"));
      const docAdv = length(rootCs.getPropertyValue("--doc-char-advance"));
      const sansAdv = length(rootCs.getPropertyValue("--sans-char-advance"));
      return {
        fontsetId,
        proseFont: proseFont ?? "serif",
        docAdv,
        sansAdv,
        expectedDocPx: round(bodyPx * docMaxChars * docAdv),
        expectedReadingPx: round(bodyPx * docMaxChars * Math.max(docAdv, sansAdv)),
        prParagraphWidth: round(prP.getBoundingClientRect().width),
        commitParagraphWidth: round(commitP.getBoundingClientRect().width),
        docParagraphWidth: round(docP.getBoundingClientRect().width),
        prBlockquoteWidth: round(prBq.getBoundingClientRect().width),
        docBlockquoteWidth: round(docBq.getBoundingClientRect().width),
        prBlockquoteMarginStart: round(length(getComputedStyle(prBq).marginInlineStart)),
        prBlockquoteMarginEnd: round(length(getComputedStyle(prBq).marginInlineEnd)),
        docBlockquoteMarginEnd: round(length(getComputedStyle(docBq).marginInlineEnd)),
        prUlMarginLeft: round(length(getComputedStyle(prUl).marginLeft)),
        prOlMarginLeft: round(length(getComputedStyle(prOl).marginLeft)),
        docUlMarginLeft: round(length(getComputedStyle(docUl).marginLeft)),
      };
    };
    for (const fontsetId of parityFontsets) {
      parity.push(await sampleParity(fontsetId));
    }
    sansModeParity = await sampleParity("public", "sans");
    document.documentElement.removeAttribute("data-prose-font");

    // Phone band (<= 47.99rem): .chrome-prose lists keep KPress's 1rem (16px) phone indent.
    frame.style.width = "400px";
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    phoneListIndentPx = round(length(getComputedStyle(prText.querySelector(".kpress-prose ul")).marginLeft));

    // Responsive companion-rail checks inside .preview-frame (so --content-padding-x ramp fires):
    // 72rem under public at default and wide 140 chars, plus 70rem under noto (tightest headroom).
    pane.replaceChildren(prHost);
    const scrollbarPx = pane.offsetWidth - pane.clientWidth;
    const sampleRail = async (fontsetId, widthCss, chars) => {
      document.documentElement.setAttribute("data-app-font", fontsetId);
      frame.style.width = "calc(" + widthCss + " + " + scrollbarPx + "px)";
      document.documentElement.style.setProperty("--doc-max-chars", String(chars));
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const headerRect = prHeader.getBoundingClientRect();
      const headerPadRight = length(getComputedStyle(prHeader).paddingRight);
      const tabRect = prTabCol.getBoundingClientRect();
      const cardRect = prCard.getBoundingClientRect();
      const railRect = railSlot.getBoundingClientRect();
      return {
        label: fontsetId + "@" + widthCss + "/" + chars,
        chars,
        paneOverflowPx: pane.scrollWidth - pane.clientWidth,
        headerContentRight: round(headerRect.right - headerPadRight),
        tabBarRight: round(tabRect.right),
        cardRight: round(cardRect.right),
        railLeft: round(railRect.left),
      };
    };
    companionRail = {
      public72Default: await sampleRail("public", "72rem", docMaxChars),
      public72Wide: await sampleRail("public", "72rem", 140),
      noto70Default: await sampleRail("noto", "70rem", docMaxChars),
    };
    document.documentElement.removeAttribute("data-app-font");
    document.documentElement.style.setProperty("--doc-max-chars", String(docMaxChars));
  }

  return {
    text: textRows,
    tableHeadings: tableHeadingRows,
    tables: tableRows,
    document: documentRows,
    token,
    paneInset,
    wide,
    narrow,
    parity,
    sansModeParity,
    phoneListIndentPx,
    companionRail,
  };
}`;

const server = await serve();
const { port } = /** @type {import("node:net").AddressInfo} */ (server.address());
/** @type {Awaited<ReturnType<typeof launchChrome>> | null} */
let chrome = null;
try {
  chrome = await launchChrome(/** @type {string} */ (process.env.CHROME_BIN), {
    profiles: /** @type {string} */ (process.env.CHROME_PROFILES),
    width: 1000,
    height: 800,
  });
  await chrome.send("Page.enable");
  await chrome.send("Page.navigate", { url: `http://127.0.0.1:${port}/` });
  await chrome.waitFor("document.readyState === 'complete' && !!window.MetabrowserInertHtml");
  const measured = await chrome.evaluate(
    `(${MEASURE})(${JSON.stringify(INPUT.texts)}, ${JSON.stringify(INPUT.document)}, ${JSON.stringify(INPUT.parityHtml ?? null)}, ${JSON.stringify(INPUT.parityFontsets ?? [])}, ${JSON.stringify(DOC_MAX_CHARS)})`,
  );
  process.stderr.write(`${JSON.stringify(measured)}\n`);
  const key = (row) => `${row.level} after ${row.after}`;
  const inText = new Map(measured.text.map((row) => [key(row), row]));
  const inDocument = new Map(measured.document.map((row) => [key(row), row]));
  // Every case the texts were written to hold, so a changed text cannot drop one unseen.
  for (const level of LEVELS) {
    for (const after of ["opening", ...BLOCKS]) {
      check(`${level} after ${after} is in a text`, inText.has(`${level} after ${after}`));
    }
  }
  for (const row of measured.text) {
    const label = `in a text, ${key(row)}`;
    check(`${label} has space above it`, row.above !== null && row.above > 0, `${row.above}`);
    check(`${label} has space below it`, row.below !== null && row.below > 0, `${row.below}`);
    // Nearer its own section than the one before it: at the top of a text, the card head.
    check(
      `${label} is no nearer what precedes it than what follows it`,
      row.above !== null && row.below !== null && row.above + 0.01 >= row.below,
      `${row.above} px above, ${row.below} px below`,
    );
    // Inside a text the space is KPress's, the same as a document's.
    if (row.after !== "opening") {
      const same = inDocument.get(key(row));
      check(
        `${label} is spaced as in a document`,
        same !== undefined &&
          Math.abs(same.above - row.above) < 0.01 &&
          Math.abs(same.below - row.below) < 0.01,
        `${row.above}/${row.below} px against ${same?.above}/${same?.below} px`,
      );
    }
  }
  // An opening heading keeps the space below it that it keeps inside a text.
  for (const level of LEVELS) {
    const opening = inText.get(`${level} after opening`);
    const inside = inText.get(`${level} after p`);
    check(
      `${level} opening a text keeps its space below`,
      opening !== undefined &&
        inside !== undefined &&
        Math.abs(opening.below - inside.below) < 0.01,
      `${opening?.below} px against ${inside?.below} px`,
    );
  }
  // The sides: one token, more than the pane inset, laid out on each side of each box.
  check(
    "the boxed-prose token is a length, more than the pane inset an h2 sat near the border at",
    Number.isFinite(measured.token) && measured.token > measured.paneInset,
    `${measured.token} px against the pane inset's ${measured.paneInset} px`,
  );
  for (const [where, at] of [
    ["900 px", measured.wide],
    ["320 px", measured.narrow],
  ]) {
    for (const box of at.boxes) {
      const label = `${box.name} at ${where}`;
      check(
        `${label} pads each side by the token`,
        box.padLeft === measured.token && box.padRight === measured.token,
        `${box.padLeft} and ${box.padRight} px against ${measured.token} px`,
      );
      check(
        `${label} puts its heading the token in from its border, not a pixel more`,
        box.headingFromBorder !== null && Math.abs(box.headingFromBorder - measured.token) < 0.01,
        `${box.headingFromBorder} px`,
      );
      check(
        `${label} pads nothing twice between its padding and its prose`,
        Math.abs(box.proseGapLeft) < 0.01 && Math.abs(box.proseGapRight) < 0.01,
        `${box.proseGapLeft} px left, ${box.proseGapRight} px right`,
      );
      check(`${label} does not overflow`, box.spill <= 0, `${box.spill} px`);
      if (box.headPadLeft !== null) {
        check(
          `${label}: the card head's text starts where the text's does`,
          box.headPadLeft === box.padLeft,
          `${box.headPadLeft} px against ${box.padLeft} px`,
        );
      }
    }
    check(`the pane does not overflow at ${where}`, at.paneSpill <= 0, `${at.paneSpill} px`);
  }
  // Heading+table proximity and compact block vertical rhythm (mb-tysg): tables never keep
  // KPress's 2rem (32px) margins inside comments, headings sit nearer their following table
  // than what precedes them (h2, h3, h4), and nested blockquote tables trim outer margins.
  check(
    "table comment holds headings followed by tables",
    measured.tableHeadings.length >= 3 &&
      measured.tableHeadings.every((row) => row.next === "table"),
    JSON.stringify(measured.tableHeadings),
  );
  for (const row of measured.tableHeadings) {
    check(
      `table heading ${row.level} sits nearer its table than what precedes it`,
      row.above !== null &&
        row.below !== null &&
        row.above + 0.01 >= row.below &&
        row.below <= 16.5,
      `${row.above} px above, ${row.below} px below`,
    );
  }
  const betweenParas = measured.tables.find((t) => !t.nested && t.prevTag === "p");
  check(
    "table between paragraphs uses compact 1rem (16px) vertical margins instead of 2rem (32px)",
    betweenParas !== undefined &&
      betweenParas.marginTop <= 16.5 &&
      betweenParas.marginBottom <= 16.5,
    JSON.stringify(betweenParas),
  );
  const nestedTable = measured.tables.find((t) => t.nested);
  check(
    "table nested inside a blockquote trims its outer margins",
    nestedTable !== undefined && nestedTable.marginTop === 0 && nestedTable.marginBottom === 0,
    JSON.stringify(nestedTable),
  );
  // Measure parity across all built-in fontsets and sans reading mode at DOC_MAX_CHARS,
  // compact .chrome-prose blockquote/list insets (wide and phone bands), and
  // responsive companion-rail zero-overflow checks inside .preview-frame.
  const expectedFontsetCount = (INPUT.parityFontsets ?? []).length;
  check(
    `measure parity ran across all ${expectedFontsetCount} built-in fontsets`,
    Array.isArray(measured.parity) && measured.parity.length === expectedFontsetCount,
    JSON.stringify(measured.parity),
  );
  for (const row of [
    ...(measured.parity ?? []),
    ...(measured.sansModeParity ? [measured.sansModeParity] : []),
  ]) {
    const label = `measure parity (${row.fontsetId}/${row.proseFont})`;
    check(
      `${label}: PR paragraph width >= standalone Markdown paragraph width`,
      row.prParagraphWidth + 0.5 >= row.docParagraphWidth,
      `PR ${row.prParagraphWidth} px vs doc ${row.docParagraphWidth} px`,
    );
    check(
      `${label}: commit paragraph width >= standalone Markdown paragraph width`,
      row.commitParagraphWidth + 0.5 >= row.docParagraphWidth,
      `commit ${row.commitParagraphWidth} px vs doc ${row.docParagraphWidth} px`,
    );
    check(
      `${label}: PR paragraph matches --reading-column-measure with zero frame-padding loss`,
      Math.abs(row.prParagraphWidth - row.expectedReadingPx) <= 1.0,
      `PR ${row.prParagraphWidth} px vs expected ${row.expectedReadingPx} px`,
    );
    check(
      `${label}: commit paragraph matches --reading-column-measure with zero frame-padding loss`,
      Math.abs(row.commitParagraphWidth - row.expectedReadingPx) <= 1.0,
      `commit ${row.commitParagraphWidth} px vs expected ${row.expectedReadingPx} px`,
    );
    check(
      `${label}: standalone document paragraph tracks --doc-measure (within KPress's 2px card border)`,
      Math.abs(row.docParagraphWidth - row.expectedDocPx) <= 2.5,
      `doc ${row.docParagraphWidth} px vs expected ${row.expectedDocPx} px`,
    );
    if (row.sansAdv > row.docAdv + 0.001) {
      check(
        `${label}: wide-sans fontset expands PR paragraph above serif document measure`,
        row.prParagraphWidth > row.docParagraphWidth + 1.0,
        `PR ${row.prParagraphWidth} px vs doc ${row.docParagraphWidth} px`,
      );
    }
    check(
      `${label}: .chrome-prose blockquote is wider than a standalone document blockquote and uses compact 0.75rem/1rem margins`,
      row.prBlockquoteWidth > row.docBlockquoteWidth &&
        Math.abs(row.prBlockquoteMarginStart - 12) <= 0.5 &&
        Math.abs(row.prBlockquoteMarginEnd - 16) <= 0.5 &&
        Math.abs(row.docBlockquoteMarginEnd - 64) <= 0.5,
      `PR bq ${row.prBlockquoteWidth} px (${row.prBlockquoteMarginStart}/${row.prBlockquoteMarginEnd}), doc bq ${row.docBlockquoteWidth} px (end ${row.docBlockquoteMarginEnd})`,
    );
    check(
      `${label}: .chrome-prose lists use compact 1.4rem left indent while documents keep 1.8rem`,
      Math.abs(row.prUlMarginLeft - 22.4) <= 0.5 &&
        Math.abs(row.prOlMarginLeft - 22.4) <= 0.5 &&
        Math.abs(row.docUlMarginLeft - 28.8) <= 0.5,
      `PR ul/ol ${row.prUlMarginLeft}/${row.prOlMarginLeft} px, doc ul ${row.docUlMarginLeft} px`,
    );
  }
  check(
    "phone band (<= 47.99rem) preserves KPress's 1rem (16px) list indent inside .chrome-prose",
    measured.phoneListIndentPx !== null && Math.abs(measured.phoneListIndentPx - 16) <= 0.5,
    `${measured.phoneListIndentPx} px`,
  );
  for (const sample of [
    measured.companionRail?.public72Default,
    measured.companionRail?.public72Wide,
    measured.companionRail?.noto70Default,
  ]) {
    check(
      `companion rail ${sample?.label} has zero horizontal overflow`,
      sample !== undefined && sample.paneOverflowPx <= 0,
      JSON.stringify(sample),
    );
    check(
      `companion rail ${sample?.label} aligns header, tab bar, and card without overhanging rail`,
      sample !== undefined &&
        Math.abs(sample.headerContentRight - sample.cardRight) <= 1.5 &&
        Math.abs(sample.tabBarRight - sample.cardRight) <= 1.5 &&
        sample.cardRight < sample.railLeft,
      JSON.stringify(sample),
    );
  }
} finally {
  await chrome?.close();
  server.close();
}
if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}
process.stdout.write(`pull text spacing in Chrome: ${checks} checks passed\n`);
