// Unified URL wrapping in dropdown menus and narrow popovers, measured in live headless
// Chrome against the production stylesheets (`static/styles.css`, `github/styles.css`)
// and production SDK builders (`formatters.js`, `plugin-sdk.js`, `menus.js`,
// `plugin-sdk-views.js`).
//
//   CHROME_BIN=/path/to/chrome CHROME_PROFILES=/dir/the/caller/removes \
//     node tests/dom/menu-url-wrapping-chrome.mjs
//
// Verifies every menu/popover URL surface (mb-4lsj):
//   1. Pull Request / Issue / Stack View on GitHub dropdown (`.github-pull-title-row >
//      .view-header-end .counterpart-menu`, anchored inside a `white-space: nowrap` slot)
//   2. Commit View on GitHub dropdown (`.git-commit-title-row > .view-header-end
//      .counterpart-menu`, also inside a `white-space: nowrap` slot)
//   3. File / Folder View on GitHub dropdown (`.view-header-title-group >
//      .view-header-end .counterpart-menu`)
//   4. Branch / Tag action menu (`.git-ref-menu`, both `.git-ref-menu-name` and its
//      GitHub destination `.menu-link-url`)
//   5. Root details panel (`#root-details-panel`, both `#root-repository-url` and
//      `.root-details-location`)
//
// Plus an ultra-long unbroken 64-character token fallback case ensuring zero horizontal
// scroll even with zero slashes.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const root = path.resolve(import.meta.dirname, "../..");
const STATIC = path.join(root, "src/metabrowser/static");
const GITHUB = path.join(root, "src/metabrowser/builtin_plugins/github");

const SDK = [
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "resource-context.js",
  "view-state.js",
  "navigation.js",
  "plugin-sdk.js",
  "menus.js",
  "plugin-sdk-views.js",
];

const CASES = {
  prUrl: "https://github.com/jlevy/metabrowser/pull/104/files?w=1&tab=docs#diff-0123456789abcdef",
  commitUrl: "https://github.com/jlevy/metabrowser/commit/0123456789abcdef0123456789abcdef01234567",
  fileUrl:
    "https://github.com/jlevy/metabrowser/blob/0123456789abcdef0123456789abcdef01234567/docs/design-system.md",
  unbrokenUrl: "https://0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef.example",
  unbrokenBranch: "feature0123456789abcdef0123456789abcdef0123456789abcdef",
  refName: "work/dropdown-url-wrapping/very-long-branch-segment-name",
  refUrl:
    "https://github.com/jlevy/metabrowser/tree/refs/heads/work/dropdown-url-wrapping/very-long-branch-segment-name",
  repoUrl: "https://github.com/jlevy/metabrowser-organization-repository-example/settings/branches",
  localPath: "/Users/developer/workspace/github/metabrowser/docs/project/design-system.md",
};

const PAGE = `<!doctype html><html><head><meta charset="utf-8"><title>Menu URL wrapping</title>
<link rel="stylesheet" href="/static/styles.css">
<link rel="stylesheet" href="/github/styles.css">
<style>
  body { margin: 0; padding: 16px; background: var(--bg); color: var(--text); }
  .stage { width: 560px; max-width: 100%; position: relative; margin-bottom: 180px; }
  .sidebar-stage { width: 260px; position: relative; height: 260px; margin-bottom: 40px; }
</style>
<script>
  window.METABROWSER_SETTINGS = {
    SYNTAX_HIGHLIGHT_MAX_BYTES: 524288,
    SYNTAX_LANGUAGE_BY_BASENAME: {},
    SYNTAX_LANGUAGE_BY_EXTENSION: {},
  };
  window.MetabrowserIcons = {
    copy: '<svg viewBox="0 0 16 16" width="14" height="14"></svg>',
    toggle: '<svg viewBox="0 0 16 16" width="14" height="14"></svg>',
  };
</script>
${SDK.map((name) => `<script src="/static/${name}"></script>`).join("\n")}
</head><body>
  <div id="preview-pane" class="preview-pane" style="overflow-x: hidden; padding: 16px;">
    <div class="stage" id="pr-stage">
      <div class="github-pull-title-row">
        <h1 class="github-pull-title page-heading">Pull request #104</h1>
        <span class="view-header-end" id="pr-slot" data-counterpart></span>
      </div>
    </div>
    <div class="stage" id="commit-stage">
      <div class="git-commit-title-row">
        <h1 class="git-commit-subject page-heading">Fix dropdown URL wrapping</h1>
        <span class="view-header-end" id="commit-slot" data-counterpart></span>
      </div>
    </div>
    <div class="stage" id="file-stage">
      <div class="view-header-title-group">
        <h1 class="view-header-title page-heading">design-system.md</h1>
        <span class="view-header-end" id="file-slot" data-counterpart></span>
      </div>
    </div>
    <div class="stage" id="unbroken-stage">
      <div class="github-pull-title-row">
        <h1 class="github-pull-title page-heading">Unbroken token fallback</h1>
        <span class="view-header-end" id="unbroken-slot" data-counterpart></span>
      </div>
    </div>
    <div class="stage" id="ref-stage"></div>
    <div class="sidebar-stage">
      <div id="root-details-panel" class="menu root-details-panel" style="position: absolute; top: 0;">
        <div class="root-details-info">
          <strong>Git repository</strong>
          <div class="root-details-local">
            Local path
            <div class="root-details-location" id="root-loc"></div>
          </div>
        </div>
        <div class="root-details-links">
          <div class="menu-link-url" id="root-url"></div>
        </div>
      </div>
    </div>
  </div>
</body></html>`;

function serve() {
  const server = http.createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://127.0.0.1");
    if (url.pathname === "/") {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      res.end(PAGE);
      return;
    }
    if (url.pathname.startsWith("/static/")) {
      const target = path.join(STATIC, url.pathname.slice("/static/".length));
      if (target.startsWith(STATIC) && fs.existsSync(target)) {
        res.writeHead(200, {
          "content-type": target.endsWith(".css") ? "text/css" : "text/javascript",
        });
        res.end(fs.readFileSync(target));
        return;
      }
    }
    if (url.pathname === "/github/styles.css") {
      res.writeHead(200, { "content-type": "text/css" });
      res.end(fs.readFileSync(path.join(GITHUB, "styles.css")));
      return;
    }
    res.writeHead(404);
    res.end("not found");
  });
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port }));
  });
}

const failures = [];
let checks = 0;
function check(label, ok, detail = "") {
  checks += 1;
  if (!ok) {
    failures.push(`${label}${detail ? `: ${detail}` : ""}`);
  }
}

async function main() {
  const { server, port } = await serve();
  const browser = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
    width: 1024,
    height: 1600,
  });
  try {
    await browser.send("Page.enable");
    for (const theme of ["light", "dark"]) {
      await browser.send("Emulation.setEmulatedMedia", {
        features: [{ name: "prefers-color-scheme", value: theme }],
      });
      await browser.send("Page.navigate", { url: `http://127.0.0.1:${port}/` });
      await browser.waitFor(
        "Boolean(window.metabrowser && window.metabrowser.counterpartButton)",
        5000,
      );

      const report = await browser.evaluate(`(() => {
        const cases = ${JSON.stringify(CASES)};
        const mb = window.metabrowser;
        const fmt = window.MetabrowserFormatters;

        const mountCounterpart = (slotId, url) => {
          const slot = document.getElementById(slotId);
          const btn = mb.counterpartButton({ provider: "github", label: "View on GitHub", url });
          slot.replaceChildren(btn);
          const menu = btn.querySelector(".counterpart-menu");
          menu.hidden = false;
          return { menu, urlEl: menu.querySelector(".menu-link-url") };
        };

        const pr = mountCounterpart("pr-slot", cases.prUrl);
        const commit = mountCounterpart("commit-slot", cases.commitUrl);
        const file = mountCounterpart("file-slot", cases.fileUrl);
        const unbroken = mountCounterpart("unbroken-slot", cases.unbrokenUrl);

        // Mount real .git-ref-menu via mb.refChip(name, { menu: "inline", ... }) + click.
        const refStage = document.getElementById("ref-stage");
        const chip = mb.refChip(cases.refName, {
          menu: "inline",
          repository: "jlevy/metabrowser",
          ref: "refs/heads/" + cases.refName,
        });
        refStage.replaceChildren(chip);
        chip.click();
        const refMenu = document.querySelector(".git-ref-menu");
        const refUrlEl = refMenu?.querySelector(".menu-link-url:not(.git-ref-menu-header)") ?? null;
        const refNameEl = refMenu?.querySelector(".git-ref-menu-name") ?? null;

        // Populate #root-details-panel via the shared primitive (matching server.py + app.js).
        const rootMenu = document.getElementById("root-details-panel");
        const rootUrlEl = document.getElementById("root-url");
        const rootLocEl = document.getElementById("root-loc");
        fmt.setBreakableUrlContent(rootUrlEl, cases.repoUrl);
        fmt.setBreakableUrlContent(rootLocEl, cases.localPath);
        const unbrokenBranchEl = document.createElement("div");
        unbrokenBranchEl.className = "git-ref-menu-name";
        fmt.setBreakableUrlContent(unbrokenBranchEl, cases.unbrokenBranch);
        rootMenu.append(unbrokenBranchEl);

        const visualLines = (el) => {
          const range = document.createRange();
          const lines = [];
          let curTop = null;
          let curText = "";
          for (const node of el.childNodes) {
            if (node.nodeType !== Node.TEXT_NODE) continue;
            const text = node.data;
            for (let i = 0; i < text.length; i += 1) {
              range.setStart(node, i);
              range.setEnd(node, i + 1);
              const rect = range.getBoundingClientRect();
              if (rect.width === 0 && rect.height === 0) continue;
              if (curTop === null || Math.abs(rect.top - curTop) > 2) {
                if (curText) lines.push(curText);
                curTop = rect.top;
                curText = text[i];
              } else {
                curText += text[i];
              }
            }
          }
          if (curText) lines.push(curText);
          return lines;
        };

        const measure = (menu, el, expected) => {
          const cs = getComputedStyle(el);
          const menuRect = menu.getBoundingClientRect();
          const elRect = el.getBoundingClientRect();
          const lines = visualLines(el);
          return {
            menuWidth: Math.round(menuRect.width * 100) / 100,
            menuScrollW: menu.scrollWidth,
            menuClientW: menu.clientWidth,
            elWidth: Math.round(elRect.width * 100) / 100,
            elScrollW: el.scrollWidth,
            elClientW: el.clientWidth,
            whiteSpace: cs.whiteSpace,
            overflowX: cs.overflowX,
            textContent: el.textContent,
            innerText: el.innerText,
            expected,
            wbrCount: el.querySelectorAll("wbr").length,
            lines,
          };
        };

        return {
          pr: measure(pr.menu, pr.urlEl, cases.prUrl),
          commit: measure(commit.menu, commit.urlEl, cases.commitUrl),
          file: measure(file.menu, file.urlEl, cases.fileUrl),
          unbroken: measure(unbroken.menu, unbroken.urlEl, cases.unbrokenUrl),
          unbrokenBranch: measure(rootMenu, unbrokenBranchEl, cases.unbrokenBranch),
          refUrl: refMenu && refUrlEl ? measure(refMenu, refUrlEl, cases.refUrl) : null,
          refName: refMenu && refNameEl ? measure(refMenu, refNameEl, cases.refName) : null,
          rootUrl: measure(rootMenu, rootUrlEl, cases.repoUrl),
          rootLoc: measure(rootMenu, rootLocEl, cases.localPath),
        };
      })()`);

      const assertSurface = (
        key,
        data,
        { maxMenuWidth, expectCleanBreakpoint, expectWbr = true },
      ) => {
        const where = `${theme} ${key}`;
        check(`${where}: element present`, data !== null);
        if (!data) {
          return;
        }
        check(
          `${where}: white-space is normal (never inherits nowrap)`,
          data.whiteSpace === "normal",
          JSON.stringify(data),
        );
        check(
          `${where}: zero horizontal scroll on URL element (scrollWidth <= clientWidth)`,
          data.elScrollW <= data.elClientW,
          JSON.stringify(data),
        );
        check(
          `${where}: zero horizontal scroll on menu container (scrollWidth <= clientWidth)`,
          data.menuScrollW <= data.menuClientW,
          JSON.stringify(data),
        );
        check(
          `${where}: menu stays within narrow width bound (<= ${maxMenuWidth}px)`,
          data.menuWidth <= maxMenuWidth,
          JSON.stringify(data),
        );
        check(
          `${where}: URL wraps onto multiple lines`,
          data.lines.length >= 2,
          JSON.stringify(data),
        );
        check(
          `${where}: textContent matches exact original URL with zero injected chars`,
          data.textContent === data.expected && data.innerText === data.expected,
          JSON.stringify(data),
        );
        check(
          `${where}: <wbr> count matches expectation`,
          expectWbr ? data.wbrCount > 0 : data.wbrCount === 0,
          JSON.stringify(data),
        );
        if (expectCleanBreakpoint) {
          // Verify the first line break falls on a natural delimiter (ends with '/', '-',
          // or the next line begins with '?', '&', '#') instead of chopping a word mid-token.
          const first = data.lines[0] ?? "";
          const second = data.lines[1] ?? "";
          const clean =
            first.endsWith("/") ||
            first.endsWith("-") ||
            second.startsWith("?") ||
            second.startsWith("&") ||
            second.startsWith("#");
          check(
            `${where}: wraps cleanly at a natural URL delimiter instead of mid-word`,
            clean,
            JSON.stringify({ lines: data.lines }),
          );
        }
      };

      assertSurface("pr", report.pr, { maxMenuWidth: 280, expectCleanBreakpoint: true });
      assertSurface("commit", report.commit, { maxMenuWidth: 280, expectCleanBreakpoint: true });
      assertSurface("file", report.file, { maxMenuWidth: 280, expectCleanBreakpoint: true });
      assertSurface("unbroken", report.unbroken, {
        maxMenuWidth: 280,
        expectCleanBreakpoint: false,
        expectWbr: true,
      });
      assertSurface("unbrokenBranch", report.unbrokenBranch, {
        maxMenuWidth: 260,
        expectCleanBreakpoint: false,
        expectWbr: false,
      });
      assertSurface("refUrl", report.refUrl, { maxMenuWidth: 360, expectCleanBreakpoint: true });
      assertSurface("refName", report.refName, { maxMenuWidth: 360, expectCleanBreakpoint: true });
      assertSurface("rootUrl", report.rootUrl, { maxMenuWidth: 260, expectCleanBreakpoint: true });
      assertSurface("rootLoc", report.rootLoc, { maxMenuWidth: 260, expectCleanBreakpoint: true });
    }
  } finally {
    await browser.close();
    server.close();
  }

  process.stderr.write(`menu-url-wrapping-chrome: ${checks} checks\n`);
  if (failures.length > 0) {
    process.stderr.write(`${failures.join("\n")}\n`);
    process.exitCode = 1;
  }
}

await main();
