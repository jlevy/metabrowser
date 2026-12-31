// Production CSS and renderers, in Chrome: ordinary navigation and prose together,
// enlarged labels, PR titles/rows, and an icon-only control. The fixture owns no icon
// geometry; its styles only put the samples in a readable column.
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { launchChrome } from "./chrome-session.mjs";

const repo = path.resolve(fileURLToPath(new URL("../../", import.meta.url)));
const kpress = process.argv[2];
assert(
  kpress && fs.existsSync(path.join(kpress, "css/document.css")),
  "KPress production assets supplied",
);
const app = fs.readFileSync(path.join(repo, "src/metabrowser/static/app.js"), "utf8");
const start = app.indexOf(
  "// The file tree's icon and colour, resolved through the rollup registry.",
);
const end = app.indexOf("// The application shell owns the catalog and search composition.");
assert(start >= 0 && end > start, "the production file identity block exists");
const registry = JSON.parse(
  fs.readFileSync(
    path.join(repo, "src/metabrowser/data/file-rollup-format/recommended-file-types.json"),
    "utf8",
  ),
);
const html = `<!doctype html><html data-theme="light"><head>
<link rel="stylesheet" href="/kpress/css/style-tokens.css">
<link rel="stylesheet" href="/kpress/css/document.css">
<link rel="stylesheet" href="/kpress/css/components.css">
<link rel="stylesheet" href="/src/metabrowser/static/styles.css">
<link rel="stylesheet" href="/src/metabrowser/builtin_plugins/github/styles.css">
<style>@font-face { font-family: "Metabrowser Sidebar Sans"; src:url("/kpress/fonts/source-sans-3-latin-wght-normal.woff2"); font-weight:200 900; font-display:optional; } body { display:block; overflow:auto; padding:24px; } main { max-width:760px; } #samples { display:grid; grid-template-columns:240px 1fr; gap:16px; } #samples .tree-pane { width:auto; } .fixture-title { margin-block:20px; } </style>
</head><body><main><h2>File identities and text</h2><div id="samples"></div><div id="pulls"></div></main>
<script src="/src/metabrowser/static/icons.js"></script>
<script>window.METABROWSER_SETTINGS={FILE_TYPE_REGISTRY:${JSON.stringify(registry)}, DISTRIBUTION_COLORS:${JSON.stringify(registry.families.map((f) => ({ key: `family:${f.id}`, light: `oklch(59% 0.15 ${f.hue})`, dark: `oklch(72% 0.13 ${f.hue})` })))} };</script>
<script src="/src/metabrowser/static/file-type-taxonomy.js"></script>
<script>var ICON_SVG=window.MetabrowserIcons; ${app.slice(start, end)}
window.metabrowser={registerView(){}, escapeHtml:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'), fileTypeIcon(name){const i=window.MetabrowserFileTypes.iconFor(name);return {svg:i.svg,className:i.cls,style:i.style};}};
</script>
<script src="/src/metabrowser/static/plugin-sdk-views.js"></script>
<script src="/src/metabrowser/static/view-header.js"></script>
<script type="module" src="/tests/dom/text-icons-page.js"></script></body></html>`;
const server = http.createServer((req, res) => {
  if (req.url === "/") {
    res.setHeader("Content-Type", "text/html");
    res.end(html);
    return;
  }
  const base = req.url.startsWith("/kpress/") ? kpress : repo;
  const file = path.join(
    base,
    decodeURIComponent(req.url.split("?")[0].replace(/^\/kpress\//, "")),
  );
  if (!file.startsWith(`${base}${path.sep}`)) {
    res.writeHead(403).end();
    return;
  }
  try {
    res.setHeader("Content-Type", file.endsWith(".css") ? "text/css" : "text/javascript");
    res.end(fs.readFileSync(file));
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
let chrome;
try {
  chrome = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
    width: 1100,
    height: 1100,
  });
  chrome.on("Runtime.exceptionThrown", (event) => console.error(JSON.stringify(event)));
  await chrome.send("Runtime.enable");
  await chrome.send("Page.navigate", { url: `http://127.0.0.1:${server.address().port}/` });
  const deadline = Date.now() + 10000;
  while (!(await chrome.evaluate("window.__textIconsReady===true"))) {
    assert(Date.now() < deadline, "fixture renderers loaded");
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  const read = "window.__textIconProbe()";
  await chrome.evaluate("document.fonts.ready.then(()=>true)");
  const measured = await chrome.evaluate(read);
  if (process.env.TEXT_ICON_EVIDENCE) {
    fs.mkdirSync(process.env.TEXT_ICON_EVIDENCE, { recursive: true });
    const shot = await chrome.send("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(
      path.join(process.env.TEXT_ICON_EVIDENCE, `${process.env.TEXT_ICON_STAGE ?? "after"}.png`),
      Buffer.from(shot.data, "base64"),
    );
    fs.writeFileSync(
      path.join(process.env.TEXT_ICON_EVIDENCE, `${process.env.TEXT_ICON_STAGE ?? "after"}.json`),
      JSON.stringify(measured, null, 2),
    );
  }
  console.log(JSON.stringify(measured));
  if (process.argv.includes("--measure")) {
    process.exitCode = 0;
  } else {
    const close = (a, b, tol = 0.1) => assert(Math.abs(a - b) <= tol, `${a} differs from ${b}`);
    let passCount = 0;
    for (const theme of ["light", "dark"]) {
      for (const appFont of ["kpress", "system"]) {
        for (const proseFont of ["serif", "sans"]) {
          await chrome.evaluate(`(() => {
            document.documentElement.dataset.theme = ${JSON.stringify(theme)};
            document.documentElement.dataset.appFont = ${JSON.stringify(appFont)};
            document.documentElement.dataset.proseFont = ${JSON.stringify(proseFont)};
            return document.fonts.ready.then(() => true);
          })()`);
          const m = await chrome.evaluate(read);
          const ctx = `${theme}/${appFont}/${proseFont}`;
          assert.equal(m.offset, "", `${ctx}: --text-icon-offset-y must be retired`);
          assert.equal(m.navLift, "", `${ctx}: --nav-icon-lift must be retired`);
          for (const mark of m.marks) {
            assert.equal(mark.translate, "none", `${ctx}: SVG mark carries non-none translate`);
          }
          assert(
            Math.abs(m.standaloneInkErr) <= 0.25,
            `${ctx}: standalone icon-btn ink err ${m.standaloneInkErr}px exceeds 0.25px`,
          );
          assert(
            Math.abs(m.folderChevron.deltaToCap) <= 0.5,
            `${ctx}: folder chevron vs capMid ${m.folderChevron.deltaToCap}px exceeds 0.5px`,
          );
          for (const pair of m.pairs) {
            close(pair.nav.height, pair.inline.height);
            close(pair.slot.width, m.pairs[0].slot.width);
            assert.equal(pair.navInk, pair.inlineInk);
            assert(
              Math.abs(pair.inlineInkDeltaToExCenter) <= 0.5,
              `${ctx} ${pair.name} (${pair.size}): inline ink vs exMid ${pair.inlineInkDeltaToExCenter}px`,
            );
            if (pair.size === "default") {
              assert(
                Math.abs(pair.navInkDeltaToCapCenter) <= 0.5,
                `${ctx} ${pair.name}: nav ink vs capMid ${pair.navInkDeltaToCapCenter}px`,
              );
              assert(
                Math.abs(pair.navInkDeltaToRowMid - m.folderChevron.deltaToRowMid) <= 0.35,
                `${ctx} ${pair.name}: nav icon vs folder chevron step ${Math.abs(pair.navInkDeltaToRowMid - m.folderChevron.deltaToRowMid).toFixed(2)}px`,
              );
              if (pair.name === "README.md") {
                assert(
                  pair.inlineInkBottomFromBaseline > 0,
                  `${ctx}: tall document ink crosses baseline`,
                );
              }
            }
            assert(pair.iconGap > 0, `${ctx}: inline has a thin-space padding gap`);
            assert.equal(
              pair.afterContent,
              "none",
              `${ctx}: inline uses padding, not generated glyph`,
            );
            assert(
              Math.abs(pair.inlineSlot.width - pair.inline.width - pair.iconGap) < 0.1,
              `${ctx}: inline has only its natural glyph and thin-space padding gap`,
            );
          }
          for (const row of m.outsideRows) {
            assert(
              Math.abs(row.delta) <= 0.5,
              `${ctx} ${row.name}: svgInkMid vs capMid ${row.delta}px exceeds 0.5px`,
            );
          }
          close(m.wide.width, 2 * m.wide.height);
          assert(
            m.wideSlot.width > m.wide.width,
            `${ctx}: the inline gap follows the intrinsic width`,
          );
          assert(
            Math.abs(m.githubInkHeight - m.issueInkHeight) <= 1.5,
            `${ctx}: github ink height ${m.githubInkHeight}px differs from issue ${m.issueInkHeight}px`,
          );
          passCount += 1;
        }
      }
    }
    console.log(
      `text icons in Chrome: ${measured.pairs.length} file pairs and ${measured.marks.length} glyphs checked across ${passCount} passes`,
    );
  }
} finally {
  await chrome?.close();
  await new Promise((resolve) => server.close(resolve));
}
