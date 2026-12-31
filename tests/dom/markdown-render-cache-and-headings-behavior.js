const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const repoRoot = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const markdownDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown");
const failures = [];

function check(name, condition, detail = "failed") {
  if (!condition) {
    failures.push(`${name}: ${detail}`);
  }
}

class TextNode {
  constructor(value, ownerDocument) {
    this.nodeType = 3;
    this.nodeValue = String(value);
    this.ownerDocument = ownerDocument;
    this.parentElement = null;
  }
  get textContent() {
    return this.nodeValue;
  }
}

class SimpleElement {
  constructor(tag, ownerDocument) {
    this.nodeType = 1;
    this.tagName = tag.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.attributes = new Map();
    this.childNodes = [];
    this.parentElement = null;
    this.classList = {
      add: (...names) => {
        const cur = this.classes();
        for (const name of names) {
          if (!cur.includes(name)) {
            cur.push(name);
          }
        }
        this.setAttribute("class", cur.join(" "));
      },
      contains: (name) => this.classes().includes(name),
    };
  }
  classes() {
    return (this.getAttribute("class") || "").split(/\s+/).filter(Boolean);
  }
  get children() {
    return this.childNodes.filter((n) => n.nodeType === 1);
  }
  get textContent() {
    return this.childNodes.map((n) => n.textContent).join("");
  }
  set textContent(value) {
    this.replaceChildren(this.ownerDocument.createTextNode(value));
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
  append(...nodes) {
    for (const node of nodes) {
      if (node.fragment) {
        this.append(...node.childNodes);
        continue;
      }
      node.parentElement = this;
      this.childNodes.push(node);
    }
  }
  prepend(...nodes) {
    const flat = nodes.flatMap((n) => (n.fragment ? [...n.childNodes] : [n]));
    for (const node of flat) {
      node.parentElement = this;
    }
    this.childNodes.unshift(...flat);
  }
  replaceChildren(...nodes) {
    for (const child of this.childNodes) {
      child.parentElement = null;
    }
    this.childNodes = [];
    this.append(...nodes);
  }
  descendants() {
    return this.children.flatMap((c) => [c, ...c.descendants()]);
  }
  matches(selector) {
    return selector.split(",").some((part) => {
      const s = part.trim();
      const tokens = s.match(/^[a-z0-9]+|\.[\w-]+|\[[^\]]+\]/gi) || [];
      if (tokens.join("") !== s) {
        return false;
      }
      return tokens.every((tok) => {
        if (tok.startsWith(".")) {
          return this.classes().includes(tok.slice(1));
        }
        if (tok.startsWith("[")) {
          const [, name, val] = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(tok) || [];
          const actual = this.getAttribute(name);
          return val === undefined ? actual !== null : actual === val;
        }
        return this.tagName.toLowerCase() === tok.toLowerCase();
      });
    });
  }
  closest(selector) {
    for (let el = this; el; el = el.parentElement) {
      if (el.matches(selector)) {
        return el;
      }
    }
    return null;
  }
  querySelectorAll(selector) {
    return this.descendants().filter((el) => el.matches(selector));
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

function makeDoc(parsedTemplates) {
  const doc = {
    createElement(tag) {
      const el = new SimpleElement(tag, doc);
      if (tag === "template") {
        Object.defineProperty(el, "innerHTML", {
          set(value) {
            const frag = new SimpleElement("fragment", doc);
            frag.fragment = true;
            const builder = parsedTemplates.get(value);
            if (builder) {
              frag.append(...builder(doc));
            }
            el.content = frag;
          },
        });
      }
      return el;
    },
    createTextNode: (v) => new TextNode(v, doc),
  };
  return doc;
}

function el(doc, tag, attrs, ...children) {
  const node = doc.createElement(tag);
  for (const [k, v] of attrs) {
    node.setAttribute(k, v);
  }
  for (const child of children) {
    node.append(typeof child === "string" ? doc.createTextNode(child) : child);
  }
  return node;
}

async function flush() {
  for (let i = 0; i < 8; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

(async () => {
  const wikiParser = await import(pathToFileURL(path.join(markdownDir, "wiki-parser.js")).href);
  const placeRenderedMod = await import(
    pathToFileURL(path.join(markdownDir, "place-rendered.js")).href
  );

  // 1. Primary preparation skips heading anchor injection so ordinary Markdown is unchanged.
  const ordinaryDoc = [
    "---",
    "title: Guide",
    "---",
    "",
    "# Title",
    "",
    "Setext Heading",
    "--------------",
    "",
    "## Section | Pipe",
    "",
    "```markdown",
    "[[Fenced]] and ^fenced-block",
    "```",
    "",
    "Footnote[^1] and `[[inline]]` and [link [[hidden]]](a.md).",
    "",
    "[^1]: Footnote text.",
    "",
  ].join("\n");
  const ordinaryPrep = wikiParser.preparePrimaryMarkdownSource(ordinaryDoc);
  check(
    "ordinary Markdown with headings, code-fenced wiki, and footnotes has changed=false",
    ordinaryPrep.changed === false &&
      ordinaryPrep.source === null &&
      ordinaryPrep.complete === true &&
      ordinaryPrep.targetCount === 0 &&
      ordinaryPrep.blockCount === 0,
    JSON.stringify(ordinaryPrep),
  );

  const wikiDoc = "# Title\n\n## Section\n\nSee [[Note]] and paragraph. ^blk-1\n";
  const wikiPrep = wikiParser.preparePrimaryMarkdownSource(wikiDoc);
  check(
    "wiki Markdown transforms links/blocks without injecting heading anchors",
    wikiPrep.changed === true &&
      wikiPrep.targetCount === 1 &&
      wikiPrep.blockCount === 1 &&
      typeof wikiPrep.source === "string" &&
      wikiPrep.source.includes('data-mb-wiki-target="Note"') &&
      wikiPrep.source.includes('id="obsidian-block-blk-1"') &&
      !wikiPrep.source.includes("metabrowser-wiki-heading"),
    JSON.stringify(wikiPrep),
  );

  // 2. Post-render heading anchor attachment semantics.
  const templates = new Map();
  const doc = makeDoc(templates);
  const root = el(
    doc,
    "article",
    [["class", "kpress"]],
    el(
      doc,
      "div",
      [["class", "kpress-prose"]],
      el(doc, "h1", [["id", "title"]], "Title"),
      el(
        doc,
        "h2",
        [["id", "sec"]],
        "Section ",
        el(doc, "code", [], "Code"),
        " ",
        el(doc, "img", [
          ["src", "x.png"],
          ["alt", "Badge"],
        ]),
        " & Pipe | ",
        el(
          doc,
          "span",
          [
            ["class", "metabrowser-wiki-link"],
            ["data-mb-wiki-target", "Note"],
          ],
          "Label",
        ),
      ),
      el(doc, "h4", [["id", "deep"]], "Deep"),
      el(doc, "h2", [["id", "dup"]], "Setup"),
      el(doc, "h1", [["id", "usage"]], "Usage"),
      el(doc, "h2", [["id", "dup2"]], "Setup"),
      el(doc, "h2", [["id", "dup3"]], "Setup"),
      el(
        doc,
        "aside",
        [["class", "metabrowser-wiki-transclusion"]],
        el(doc, "h1", [["id", "nested"]], "Nested"),
      ),
    ),
  );
  placeRenderedMod.attachObsidianHeadingAnchors(root);
  const headingAnchors = (h) =>
    h.querySelectorAll("span.metabrowser-wiki-heading[id]").map((span) => span.getAttribute("id"));
  const prose = root.querySelector(".kpress-prose");
  const hs = prose.children.filter((c) => /^H[1-6]$/.test(c.tagName));
  check(
    "h1 gets single anchor",
    JSON.stringify(headingAnchors(hs[0])) === JSON.stringify(["obsidian-heading-Title"]),
    JSON.stringify(headingAnchors(hs[0])),
  );
  const secText = "Section Code Badge & Pipe | Label";
  check(
    "h2 with code, img alt, pipe, and wiki label gets hierarchical + short anchors",
    JSON.stringify(headingAnchors(hs[1])) ===
      JSON.stringify([`obsidian-heading-Title#${secText}`, `obsidian-heading-${secText}`]),
    JSON.stringify(headingAnchors(hs[1])),
  );
  check(
    "skipped h4 inherits Title + Section hierarchy",
    JSON.stringify(headingAnchors(hs[2])) ===
      JSON.stringify([
        `obsidian-heading-Title#${secText}#Deep`,
        `obsidian-heading-${secText}#Deep`,
        "obsidian-heading-Deep",
      ]),
    JSON.stringify(headingAnchors(hs[2])),
  );
  check(
    "first Setup gets Title#Setup and Setup",
    JSON.stringify(headingAnchors(hs[3])) ===
      JSON.stringify(["obsidian-heading-Title#Setup", "obsidian-heading-Setup"]),
    JSON.stringify(headingAnchors(hs[3])),
  );
  check(
    "second Setup under Usage gets only Usage#Setup (deduplicates Setup)",
    JSON.stringify(headingAnchors(hs[5])) === JSON.stringify(["obsidian-heading-Usage#Setup"]),
    JSON.stringify(headingAnchors(hs[5])),
  );
  check(
    "third Setup under Usage gets no duplicate anchors",
    JSON.stringify(headingAnchors(hs[6])) === JSON.stringify([]),
    JSON.stringify(headingAnchors(hs[6])),
  );
  check(
    "headings inside nested transclusion are not double-anchored by parent",
    headingAnchors(prose.querySelector(".metabrowser-wiki-transclusion")).length === 0,
  );
  // Idempotency: re-running never duplicates spans (1+2+3+2+1+1+0 = 10).
  const countBefore = prose.querySelectorAll("span.metabrowser-wiki-heading").length;
  placeRenderedMod.attachObsidianHeadingAnchors(root);
  check(
    "re-running attachObsidianHeadingAnchors is idempotent",
    countBefore === 10 && prose.querySelectorAll("span.metabrowser-wiki-heading").length === 10,
    String(prose.querySelectorAll("span.metabrowser-wiki-heading").length),
  );

  // 3. Render payload LRU cache, coalescing, invalidation, and asset loading on hit.
  globalThis.document = doc;
  globalThis.window = { addEventListener() {}, removeEventListener() {} };
  const renderedSource = fs.readFileSync(path.join(markdownDir, "rendered.js"), "utf8");
  const enhancerStub = "export function enhanceRenderedLinks(){return {dispose(){}}}";
  const enhancerUrl = `data:text/javascript;base64,${Buffer.from(enhancerStub).toString("base64")}`;
  const transclusionStub =
    'export function transclusionKey(p){return Object.freeze({fragment:"",path:p})}';
  const transclusionUrl = `data:text/javascript;base64,${Buffer.from(transclusionStub).toString("base64")}`;
  const importable = renderedSource
    .replace('"./link-enhancer.js"', JSON.stringify(enhancerUrl))
    .replace('"./transclusion.js"', JSON.stringify(transclusionUrl))
    .replace(
      '"./markdown-worker-client.js"',
      JSON.stringify(pathToFileURL(path.join(markdownDir, "markdown-worker-client.js")).href),
    )
    .replace(
      '"./place-rendered.js"',
      JSON.stringify(pathToFileURL(path.join(markdownDir, "place-rendered.js")).href),
    )
    .replace(
      '"./print-indicator.js"',
      JSON.stringify(pathToFileURL(path.join(markdownDir, "print-indicator.js")).href),
    )
    .replace(
      '"./toc-toggle.js"',
      JSON.stringify(pathToFileURL(path.join(markdownDir, "toc-toggle.js")).href),
    )
    .replace(
      '"./render-refusal.js"',
      JSON.stringify(pathToFileURL(path.join(markdownDir, "render-refusal.js")).href),
    );
  const renderedMod = await import(
    `data:text/javascript;base64,${Buffer.from(importable).toString("base64")}`
  );

  templates.set("<article>v1</article>", (d) => [el(d, "article", [], "v1")]);
  templates.set("<article>v2</article>", (d) => [el(d, "article", [], "v2")]);
  templates.set("<article>big</article>", (d) => [el(d, "article", [], "big")]);

  const fetchCalls = [];
  const assetCalls = [];
  const pendingFetches = [];
  let sourceKindValue = "filesystem";
  const mb = {
    escapeHtml: String,
    errors: { isAbortError: (error) => error?.name === "AbortError" },
    sourceKind: () => sourceKindValue,
    repository: { commit: "abc123" },
    loadKpressAssets: async (assets) => {
      assetCalls.push(assets);
    },
    fetchKpressRender(ctx, view, options) {
      fetchCalls.push({ ctx, view, options });
      return new Promise((resolve, reject) => {
        const entry = { ctx, options, resolve, reject };
        pendingFetches.push(entry);
        options.signal?.addEventListener("abort", () => {
          reject(new DOMException("aborted", "AbortError"));
        });
      });
    },
    kpressInitToc: () => () => {},
  };

  // Coalesce hover prefetch + immediate click into ONE request.
  const ctx1 = {
    path: "docs/guide.md",
    raw: { content: "# Guide\n", mtime_hash: "h1", size: 8 },
  };
  const prefetchController = new AbortController();
  const prefetchPromise = renderedMod.prefetchMarkdownRender(ctx1, mb, {
    signal: prefetchController.signal,
  });
  await flush();
  check("prefetch starts one render request", fetchCalls.length === 1, String(fetchCalls.length));

  const c1 = doc.createElement("div");
  const mount1 = renderedMod.mountRenderedMarkdown(c1, ctx1, mb);
  await flush();
  check(
    "immediate click coalesces onto in-flight hover prefetch (still 1 request)",
    fetchCalls.length === 1,
    String(fetchCalls.length),
  );

  // Aborting hover prefetch while real mount is still waiting must NOT abort shared request!
  prefetchController.abort();
  await prefetchPromise;
  check(
    "aborting prefetch while mount awaits keeps shared request alive",
    pendingFetches[0].options.signal.aborted === false,
  );
  pendingFetches[0].resolve({
    html: "<article>v1</article>",
    assets: { styles: ["kpress.css"] },
    diagnostics: [],
  });
  await mount1.ready;
  check("coalesced mount painted v1", c1.textContent.includes("v1"), c1.textContent);
  mount1.dispose();

  // Second mount of same version hits cache (0 new fetches) and still calls loadKpressAssets.
  const c2 = doc.createElement("div");
  const mount2 = renderedMod.mountRenderedMarkdown(c2, ctx1, mb);
  await mount2.ready;
  check(
    "cache hit makes zero new fetchKpressRender calls",
    fetchCalls.length === 1,
    String(fetchCalls.length),
  );
  check(
    "cache hit still verifies KPress assets via loadKpressAssets",
    assetCalls.length === 1 && assetCalls[0].styles[0] === "kpress.css",
    JSON.stringify(assetCalls),
  );
  check("cache hit painted v1", c2.textContent.includes("v1"), c2.textContent);
  mount2.dispose();

  // Changing mtime_hash misses cache (no stale render after file edit!).
  const ctx1Edited = {
    path: "docs/guide.md",
    raw: { content: "# Guide v2\n", mtime_hash: "h2", size: 11 },
  };
  const c3 = doc.createElement("div");
  const mount3 = renderedMod.mountRenderedMarkdown(c3, ctx1Edited, mb);
  await flush();
  check(
    "changed mtime_hash misses render cache",
    fetchCalls.length === 2,
    String(fetchCalls.length),
  );
  pendingFetches[1].resolve({ html: "<article>v2</article>", diagnostics: [] });
  await mount3.ready;
  check("edited file painted v2", c3.textContent.includes("v2"), c3.textContent);
  mount3.dispose();

  // Changing includeToc or sourceKind misses cache.
  const c4 = doc.createElement("div");
  const mount4 = renderedMod.mountRenderedMarkdown(c4, ctx1Edited, mb, { includeToc: "off" });
  await flush();
  check("different includeToc misses cache", fetchCalls.length === 3, String(fetchCalls.length));
  pendingFetches[2].resolve({ html: "<article>v2</article>", diagnostics: [] });
  await mount4.ready;
  mount4.dispose();

  // Different sourceKind/trust mode misses cache (use prefetchRender so inert DOM isn't needed).
  sourceKindValue = "git_revision";
  const pRev = renderedMod.prefetchMarkdownRender(ctx1Edited, mb);
  await flush();
  check("different sourceKind misses cache", fetchCalls.length === 4, String(fetchCalls.length));
  pendingFetches[3].resolve({ html: "<article>v2</article>", inert: true, diagnostics: [] });
  await pRev;
  sourceKindValue = "filesystem";

  // C3: repository.revision, METABROWSER_TREE_SOURCE, METABROWSER_SOURCE_PIN, and trust mode isolate keys.
  let activeContentCap = true;
  const mbTrust = {
    escapeHtml: String,
    errors: { isAbortError: (error) => error?.name === "AbortError" },
    sourceKind: () => "filesystem",
    capabilities: () => ({ activeContent: activeContentCap, mutations: true }),
    repository: { revision: "1".repeat(40) },
    loadKpressAssets: async () => {},
    fetchKpressRender: async () => {
      trustFetches += 1;
      return { html: "<article>v1</article>", inert: !activeContentCap, diagnostics: [] };
    },
    kpressInitToc: () => () => {},
  };
  let trustFetches = 0;
  const trustCtx = { path: "docs/trust.md", raw: { content: "# T", mtime_hash: "th1", size: 3 } };
  await renderedMod.prefetchMarkdownRender(trustCtx, mbTrust);
  check("initial trust render fetched once", trustFetches === 1);
  await renderedMod.prefetchMarkdownRender(trustCtx, mbTrust);
  check("same trust & revision hits cache", trustFetches === 1);
  mbTrust.repository = { revision: "2".repeat(40) };
  await renderedMod.prefetchMarkdownRender(trustCtx, mbTrust);
  check("repository.revision change misses cache", trustFetches === 2);
  globalThis.METABROWSER_TREE_SOURCE = { href: "/tree/b", oid: "b".repeat(40) };
  await renderedMod.prefetchMarkdownRender(trustCtx, mbTrust);
  check("METABROWSER_TREE_SOURCE change misses cache", trustFetches === 3);
  delete globalThis.METABROWSER_TREE_SOURCE;
  activeContentCap = false;
  await renderedMod.prefetchMarkdownRender(trustCtx, mbTrust);
  check("activeContent=false trust transition misses cache", trustFetches === 4);

  // A3: embedded image edit invalidates cached markdown whose raw_versions references it,
  // and clearMarkdownRenderCache removes matching inFlight entries.
  const imgFetches = [];
  const imgPending = [];
  const mbImg = {
    escapeHtml: String,
    errors: { isAbortError: (error) => error?.name === "AbortError" },
    sourceKind: () => "filesystem",
    loadKpressAssets: async () => {},
    fetchKpressRender: (ctx) => {
      imgFetches.push(ctx.path);
      return new Promise((resolve) => {
        imgPending.push(resolve);
      });
    },
    kpressInitToc: () => () => {},
  };
  const imgCtx = {
    path: "docs/img.md",
    raw: { content: "![p](pic.png)", mtime_hash: "im1", size: 12 },
  };
  const otherCtx = {
    path: "notes/other.md",
    raw: { content: "# Other", mtime_hash: "ot1", size: 7 },
  };
  const pImg1 = renderedMod.prefetchMarkdownRender(imgCtx, mbImg);
  const pOther = renderedMod.prefetchMarkdownRender(otherCtx, mbImg);
  await flush();
  imgPending[0]({
    html: "<article>v1</article>",
    raw_versions: { "docs/pic.png": "v1" },
    diagnostics: [],
  });
  imgPending[1]({ html: "<article>v1</article>", raw_versions: {}, diagnostics: [] });
  await Promise.all([pImg1, pOther]);
  check("both img and other cached", imgFetches.length === 2);
  // FS change on embedded image evicts docs/img.md but keeps notes/other.md cached.
  renderedMod.clearMarkdownRenderCache(mbImg, ["docs/pic.png"]);
  const pOtherHit = renderedMod.prefetchMarkdownRender(otherCtx, mbImg);
  await pOtherHit;
  check("unrelated doc stays cached after embedded image change", imgFetches.length === 2);
  const pImg2 = renderedMod.prefetchMarkdownRender(imgCtx, mbImg);
  await flush();
  check("doc referencing changed raw_versions path misses cache", imgFetches.length === 3);
  // Clearing while in-flight must delete from inFlight so next caller starts a fresh request!
  renderedMod.clearMarkdownRenderCache(mbImg, "docs/img.md");
  const pImg3 = renderedMod.prefetchMarkdownRender(imgCtx, mbImg);
  await flush();
  check(
    "post-clear mount does not coalesce onto stale pre-clear inFlight",
    imgFetches.length === 4,
  );
  imgPending[2]({ html: "<article>stale</article>", raw_versions: {}, diagnostics: [] });
  imgPending[3]({ html: "<article>fresh</article>", raw_versions: {}, diagnostics: [] });
  await Promise.all([pImg2, pImg3]);

  // Clearing cache for one path invalidates only that path.
  renderedMod.clearMarkdownRenderCache(mb, "docs/guide.md");
  const c6 = doc.createElement("div");
  const mount6 = renderedMod.mountRenderedMarkdown(c6, ctx1Edited, mb);
  await flush();
  check("clearMarkdownRenderCache(path) evicts path", fetchCalls.length === 5);
  pendingFetches[4].resolve({ html: "<article>v2</article>", diagnostics: [] });
  await mount6.ready;
  mount6.dispose();

  // Prefetch concurrency cap (MAX_CONCURRENT_PREFETCHES = 2).
  const fetchCountBeforeCap = fetchCalls.length;
  const p1 = renderedMod.prefetchMarkdownRender(
    { path: "cap-1.md", raw: { content: "1", oid: "o1" } },
    mb,
  );
  const p2 = renderedMod.prefetchMarkdownRender(
    { path: "cap-2.md", raw: { content: "2", oid: "o2" } },
    mb,
  );
  const p3 = renderedMod.prefetchMarkdownRender(
    { path: "cap-3.md", raw: { content: "3", oid: "o3" } },
    mb,
  );
  await flush();
  check(
    "concurrent prefetches capped at 2",
    fetchCalls.length - fetchCountBeforeCap === 2,
    String(fetchCalls.length - fetchCountBeforeCap),
  );
  pendingFetches.at(-2).resolve({ html: "<article>v1</article>", diagnostics: [] });
  pendingFetches.at(-1).resolve({ html: "<article>v1</article>", diagnostics: [] });
  await Promise.all([p1, p2, p3]);

  // LRU entry count eviction (MAX_RENDER_CACHE_ENTRIES = 32).
  renderedMod.clearMarkdownRenderCache(mb);
  const mbSync = {
    escapeHtml: String,
    errors: { isAbortError: (error) => error?.name === "AbortError" },
    sourceKind: () => "filesystem",
    loadKpressAssets: async () => {},
    fetchKpressRender: async (ctx) => {
      syncFetches.push(ctx.path);
      return { html: "<article>v1</article>", diagnostics: [] };
    },
    kpressInitToc: () => () => {},
  };
  const syncFetches = [];
  for (let i = 0; i < 32; i += 1) {
    await renderedMod.prefetchMarkdownRender(
      { path: `f-${i}.md`, raw: { content: `# ${i}`, oid: `oid-${i}` } },
      mbSync,
    );
  }
  // Touch f-0 so f-1 becomes LRU.
  await renderedMod.prefetchMarkdownRender(
    { path: "f-0.md", raw: { content: "# 0", oid: "oid-0" } },
    mbSync,
  );
  check("touching f-0 hits cache", syncFetches.length === 32, String(syncFetches.length));
  // Adding 33rd entry evicts f-1, keeps f-0.
  await renderedMod.prefetchMarkdownRender(
    { path: "f-32.md", raw: { content: "# 32", oid: "oid-32" } },
    mbSync,
  );
  await renderedMod.prefetchMarkdownRender(
    { path: "f-0.md", raw: { content: "# 0", oid: "oid-0" } },
    mbSync,
  );
  check("recently used f-0 survives 33rd insert", syncFetches.length === 33);
  await renderedMod.prefetchMarkdownRender(
    { path: "f-1.md", raw: { content: "# 1", oid: "oid-1" } },
    mbSync,
  );
  check("least recently used f-1 was evicted at entry cap", syncFetches.length === 34);

  // Byte size cap (8 MiB): two 5 MiB payloads cannot both stay cached.
  renderedMod.clearMarkdownRenderCache(mbSync);
  syncFetches.length = 0;
  const fiveMibHtml = "x".repeat(5 * 1024 * 1024);
  const mbBytes = {
    ...mbSync,
    fetchKpressRender: async (ctx) => {
      syncFetches.push(ctx.path);
      return { html: fiveMibHtml, diagnostics: [] };
    },
  };
  await renderedMod.prefetchMarkdownRender(
    { path: "big-1.md", raw: { content: "a", oid: "b1" } },
    mbBytes,
  );
  await renderedMod.prefetchMarkdownRender(
    { path: "big-2.md", raw: { content: "b", oid: "b2" } },
    mbBytes,
  );
  await renderedMod.prefetchMarkdownRender(
    { path: "big-2.md", raw: { content: "b", oid: "b2" } },
    mbBytes,
  );
  check("second 5 MiB entry stays cached", syncFetches.length === 2, String(syncFetches.length));
  await renderedMod.prefetchMarkdownRender(
    { path: "big-1.md", raw: { content: "a", oid: "b1" } },
    mbBytes,
  );
  check("first 5 MiB entry was evicted under 8 MiB byte cap", syncFetches.length === 3);

  if (failures.length) {
    console.error(`markdown render cache & headings FAILURES:\n- ${failures.join("\n- ")}`);
    process.exit(1);
  }
  console.log("markdown render cache & headings OK");
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
