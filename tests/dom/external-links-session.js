const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createSdkSandbox } = require("./sdk-sandbox.js");

// The real view helper owns its icon node. This DOM keeps authored nodes separate.
class Element {
  constructor(tag, document) {
    this.tagName = tag.toUpperCase();
    this.ownerDocument = document;
    this.nodeType = 1;
    this.attributes = new Map();
    this.children = [];
    this.parentNode = null;
    this.className = "";
    this.innerHTML = "";
    this.dataset = {};
  }
  get childNodes() {
    return this.children;
  }
  get classList() {
    const names = this.className.split(/\s+/);
    return { contains: (name) => names.includes(name) };
  }
  get firstChild() {
    return this.children[0] ?? null;
  }
  get lastChild() {
    return this.children.at(-1) ?? null;
  }
  insertBefore(node, before) {
    node.remove?.();
    node.parentNode = this;
    const at = this.children.indexOf(before);
    if (at < 0) {
      this.children.push(node);
    } else {
      this.children.splice(at, 0, node);
    }
    return node;
  }
  setAttribute(key, value) {
    this.attributes.set(key, String(value));
  }
  getAttribute(key) {
    return this.attributes.get(key) ?? null;
  }
  removeAttribute(key) {
    this.attributes.delete(key);
  }
  append(...nodes) {
    for (const node of nodes) {
      node.remove?.();
      if (typeof node === "object") {
        node.parentNode = this;
      }
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) {
    for (const node of this.children) {
      if (typeof node === "object") {
        node.parentNode = null;
      }
    }
    this.children = [];
    this.append(...nodes);
  }
  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((node) => node !== this);
    }
    this.parentNode = null;
  }
}
const document = {
  baseURI: "http://localhost/view/",
  createElement: (tag) => new Element(tag, document),
  createTextNode: (text) => ({ nodeType: 3, nodeValue: text }),
};
const sandbox = createSdkSandbox({
  TextDecoder,
  atob,
  btoa,
  URL: class extends URL {
    static parse = undefined;
  },
});
vm.runInContext(
  fs.readFileSync(path.join(__dirname, "../../src/metabrowser/static/git-path.js"), "utf8"),
  sandbox,
);
sandbox.document = document;
let providerCalls = 0;
sandbox.fetch = globalThis.fetch = () => {
  providerCalls += 1;
  throw new Error("Decoration must not fetch");
};
const decorate = sandbox.metabrowser.decorateExternalLink;
assert.equal(typeof decorate, "function", "view-phase external-link helper exists");
const report = [];
for (const [href, expected] of [
  ["https://github.com/octo/demo", "github"],
  ["https://github.com/octo", "github"],
  ["//github.com/octo/demo/pull/7", "pull"],
  ["https://github.com/octo/demo/PULL/7", "github"],
  ["https://www.github.com/octo/demo", "github"],
  ["https://cli.github.com/", "github"],
  ["https://docs.github.com/en", "github"],
  ["https://gist.github.com/octo/abcd", "github"],
  ["https://api.github.com/repos/octo/demo", "github"],
  ["https://github.com/octo/demo/issues/7#comment", "issue"],
  ["https://github.com/octo/demo/pull/7/files?x=1#L2", "pull"],
  ["https://github.com/octo/demo/pull/7/commits", "pull"],
  [`https://github.com/octo/demo/pull/7/commits/${"a".repeat(40)}`, "github"],
  ["https://github.com/octo/demo/issues/0", "github"],
  ["https://github.com/octo/demo/pull/no", "github"],
  ["https://github.com/octo/demo/pull/7evil", "github"],
  ["https://github.com/octo/demo/pull/%37", "github"],
  ["https://example.com/check/7", null],
  ["https://github.com.example.com/octo/demo/pull/7", null],
  ["https://octo.github.io/", null],
  ["https://github.com@evil.example/", null],
  ["https://name@github.com/", null],
  ["https://github.com:444/", null],
  ["javascript:alert(1)", null],
  ["/pull/7", null],
  ["/view/docs/readme.md", null],
]) {
  const link = document.createElement("a");
  link.setAttribute("href", href);
  link.setAttribute("target", "_blank");
  link.setAttribute("rel", "noopener noreferrer");
  link.setAttribute("aria-label", "Authored name");
  const text = document.createTextNode("Authored text");
  const image = document.createElement("img");
  link.append(text, image);
  assert.equal(decorate(link), link);
  const icon = link.children.find((node) => node.getAttribute?.("data-external-kind")) ?? null;
  assert.equal(icon?.getAttribute?.("data-external-kind") ?? null, expected);
  assert.equal(icon?.getAttribute?.("aria-hidden") ?? null, expected === null ? null : "true");
  decorate(link);
  assert.equal(link.children.length, expected === null ? 2 : 3);
  assert.deepEqual(link.children, icon === null ? [text, image] : [icon, text, image]);
  assert.equal(link.getAttribute("href"), href);
  assert.equal(link.getAttribute("aria-label"), "Authored name");
  assert.equal(link.getAttribute("target"), "_blank");
  assert.equal(link.getAttribute("rel"), "noopener noreferrer");
  if (expected !== null) {
    assert.match(icon.innerHTML, /<svg/);
  }
  report.push({ href, icon: expected });
}
const explicit = document.createElement("a");
explicit.setAttribute("href", "https://github.com/octo/demo/pull/7");
explicit.setAttribute("target", "_blank");
explicit.setAttribute("rel", "noopener noreferrer");
const label = document.createTextNode("View on GitHub");
explicit.append(label);
decorate(explicit, { icon: "github", position: "before" });
const brand = explicit.firstChild;
assert.equal(brand.getAttribute("data-external-kind"), "github");
assert.equal(explicit.lastChild, label);
assert.equal(explicit.getAttribute("target"), "_blank");
assert.equal(explicit.getAttribute("rel"), "noopener noreferrer");
decorate(explicit, { icon: "github", position: "before" });
assert.deepEqual(
  explicit.children,
  [brand, label],
  "brand decoration is stable and precedes the label",
);
decorate(explicit);
assert.deepEqual(
  explicit.children,
  [brand, label],
  "default decoration restores destination semantics",
);
assert.equal(brand.getAttribute("data-external-kind"), "pull");
const defaultOrder = explicit.children.map(
  (node) => node.nodeValue ?? node.getAttribute("data-external-kind"),
);
decorate(explicit, { position: "after" });
assert.deepEqual(explicit.children, [label, brand], "explicit trailing placement reuses the mark");
const trailingOrder = explicit.children.map(
  (node) => node.nodeValue ?? node.getAttribute("data-external-kind"),
);

const link = document.createElement("a");
link.setAttribute("href", "https://github.com/octo/demo/pull/7");
const authored = document.createElement("span");
authored.setAttribute("data-external-kind", "forged");
link.append(authored);
decorate(link);
const owned = link.firstChild;
const known = document.createElement("span");
known.setAttribute("data-state", "merged");
decorate(link, { icon: known });
assert.equal(link.firstChild, owned);
assert.equal(owned.children[0], known);
link.setAttribute("href", "/pull/7");
decorate(link);
assert.deepEqual(link.children, [authored]);
link.setAttribute("href", "https://github.com/octo/demo/issues/8");
decorate(link);
assert.equal(link.firstChild.getAttribute("data-external-kind"), "issue");
// A link whose whole content is images -- a badge, or the fallback for an image the page
// does not load -- takes no mark, which github.com draws none on and which wrapped under
// the badges; one with any text of its own, or a mark already on it that its content
// now excludes, behaves as before.
const imageOnly = [];
const fallbackSpan = () => {
  const chip = document.createElement("span");
  chip.className = "mb-image-fallback";
  chip.append(document.createTextNode("alt text"));
  return chip;
};
for (const [name, nodes, expected] of [
  ["an image", () => [document.createElement("img")], null],
  [
    "an image between spaces",
    () => [
      document.createTextNode(" "),
      document.createElement("img"),
      document.createTextNode("\n"),
    ],
    null,
  ],
  ["two images", () => [document.createElement("img"), document.createElement("img")], null],
  ["the fallback", () => [fallbackSpan()], null],
  ["an image and the fallback", () => [document.createElement("img"), fallbackSpan()], null],
  [
    "an image and a word",
    () => [document.createElement("img"), document.createTextNode("CI")],
    "github",
  ],
  ["a word", () => [document.createTextNode("CI")], "github"],
  ["a span that is not the fallback", () => [document.createElement("span")], "github"],
  [
    "an image inside a span",
    () => {
      const wrapper = document.createElement("span");
      wrapper.append(document.createElement("img"));
      return [wrapper];
    },
    "github",
  ],
  ["nothing", () => [], "github"],
]) {
  const link = document.createElement("a");
  link.setAttribute("href", "https://github.com/octo/demo/actions/workflows/ci.yml");
  const content = nodes();
  link.append(...content);
  decorate(link);
  decorate(link);
  const mark = link.children.find((node) => node.getAttribute?.("data-external-kind") != null);
  assert.equal(mark?.getAttribute("data-external-kind") ?? null, expected, name);
  assert.deepEqual(
    link.children.filter((node) => node !== mark),
    content,
    `${name}: its content is its own`,
  );
  imageOnly.push({ content: name, icon: expected });
}
// A link that held text and was marked, and now holds only an image, loses the mark.
const reused = document.createElement("a");
reused.setAttribute("href", "https://github.com/octo/demo");
const word = document.createTextNode("octo/demo");
reused.append(word);
decorate(reused);
assert.equal(reused.children.length, 2);
const badge = document.createElement("img");
reused.replaceChildren(badge);
reused.append(document.createElement("span"));
reused.replaceChildren(badge);
decorate(reused);
assert.deepEqual(reused.children, [badge]);

const root = document.createElement("div");
root.addEventListener = () => {};
root.removeEventListener = () => {};
const local = document.createElement("a");
local.setAttribute("href", "/view/guide.md");
const documentLabel = document.createTextNode("Read the guide");
local.append(documentLabel);
const fileGlyph = '<svg data-file-type="markdown"></svg>';
const fileColor = "--mb-file-color-light:#034;--mb-file-color-dark:#abc";
const filePaths = [];
sandbox.MetabrowserFileTypes = {
  iconFor(file) {
    filePaths.push(file);
    return { svg: fileGlyph, cls: "file-identity-color", style: fileColor };
  },
};
const target = { kind: "view", target: { path: "guide.md" }, localization: "revision" };
sandbox.metabrowser.previewLink(root, local, target);
const fileIcon = local.firstChild;
assert.equal(fileIcon.innerHTML, fileGlyph);
assert.equal(fileIcon.getAttribute("style"), fileColor);
assert.equal(fileIcon.getAttribute("aria-hidden"), "true");
assert.equal(fileIcon.getAttribute("data-external-kind"), null);
decorate(local);
assert.deepEqual(local.children, [fileIcon, documentLabel]);
local.setAttribute("href", "/view/docs/");
sandbox.metabrowser.previewLink(root, local, { ...target, target: { path: "docs/" } });
assert.deepEqual(local.children, [documentLabel]);
assert.deepEqual(filePaths, ["guide.md"]);

// Rendered-diff links always carry GitPath wire identities, even when the helper's
// page context defaults to filesystem. Their fragment is not part of the filename.
const headPath = "docs/guide#section%.md";
const headHref = `/view/${sandbox.MetabrowserGitPath.wire(headPath)}#L4`;
const headLink = document.createElement("a");
headLink.setAttribute("href", headHref);
const headLabel = document.createTextNode("The head's guide");
headLink.append(headLabel);
const headTarget = { kind: "view-head", href: headHref };
sandbox.metabrowser.previewLink(root, headLink, headTarget);
const headIcon = headLink.firstChild;
assert.equal(filePaths.at(-1), headPath);
assert.equal(headIcon.innerHTML, fileIcon.innerHTML);
assert.equal(headIcon.getAttribute("style"), fileIcon.getAttribute("style"));
sandbox.metabrowser.giveAuthorTitlesBack(headLink);
assert.deepEqual(headLink.children, [headIcon, headLabel], "a live destination keeps its icon");

headLink.setAttribute("href", "/view/not-a-git-path");
sandbox.metabrowser.previewLink(root, headLink, {
  kind: "view-head",
  href: "/view/not-a-git-path",
});
assert.deepEqual(headLink.children, [headLabel], "an invalid head identity has no file icon");

headLink.setAttribute("href", headHref);
sandbox.metabrowser.previewLink(root, headLink, headTarget);
headLink.removeAttribute("href");
sandbox.metabrowser.forgetPreview(headLink);
assert.deepEqual(headLink.children, [headLabel], "a forgotten dead link loses its owned icon");

headLink.setAttribute("href", headHref);
sandbox.metabrowser.previewLink(root, headLink, headTarget);
headLink.removeAttribute("href");
sandbox.metabrowser.disposePreviews(root);
assert.deepEqual(headLink.children, [headLabel], "closing head links restores the authored label");
const headAfterDisposal = headLink.children.map((node) => node.nodeValue);

headLink.setAttribute("href", headHref);
sandbox.metabrowser.previewLink(root, headLink, headTarget);
headLink.setAttribute("href", "https://github.com/octo/demo/blob/main/guide.md");
sandbox.metabrowser.giveAuthorTitlesBack(headLink);
decorate(headLink);
assert.equal(headLink.firstChild.getAttribute("data-external-kind"), "github");
assert.equal(headLink.lastChild, headLabel);

const outsideLabel = sandbox.MetabrowserOutsideLinks.label(
  "https://example.com/docs/read%20me?q=1#part",
);
assert.equal(outsideLabel, "example.com/docs/read me?q=1#part");
assert.equal(sandbox.MetabrowserOutsideLinks.label("http://localhost/view/guide.md"), null);

const summary = {
  destinations: report,
  imageOnlyLinks: imageOnly,
  preserved: ["href", "target", "rel", "accessible name", "authored nodes"],
  updates: [
    "idempotent node",
    "trusted supplied state",
    "internal href removes owned icon",
    "authored forged marker retained without trust",
    "new destination reclassified",
  ],
  explicitBrandAction: { position: "before", destination: "github", label: "View on GitHub" },
  defaultOrder,
  trailingOrder,
  resolvedFile: {
    path: filePaths[0],
    usesSharedIcon: fileIcon.innerHTML === fileGlyph,
    usesSharedColor: fileIcon.getAttribute("style") === fileColor,
  },
  resolvedHeadFile: {
    path: headPath,
    usesSharedIcon: headIcon.innerHTML === fileIcon.innerHTML,
    usesSharedColor: headIcon.getAttribute("style") === fileIcon.getAttribute("style"),
    afterDisposal: headAfterDisposal,
    externalReplacement: headLink.firstChild.getAttribute("data-external-kind"),
  },
  outsideLabel,
  providerCalls: 0,
};

(async () => {
  const { pathToFileURL } = require("node:url");
  const root = path.resolve(__dirname, "../..");
  vm.runInContext(
    fs.readFileSync(path.join(root, "src/metabrowser/static/inert-html.js"), "utf8"),
    sandbox,
  );
  globalThis.document = document;
  globalThis.DOMParser = class {
    parseFromString() {
      return { body: { firstElementChild: null } };
    }
  };
  const page = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/pull-page.js"))
  );
  const pull = { htmlUrl: "https://github.com/octo/demo/pull/7", state: "merged" };
  const links = [];
  for (const href of [
    `${pull.htmlUrl}#issuecomment-1`,
    "https://github.com/octo/demo/pull/7/files",
    "https://github.com/other/demo/pull/7",
    "https://github.com/octo/demo/pull/8",
    "https://github.com/octo/demo/issues/7",
    "https://ci.example/check/7",
  ]) {
    const authored = document.createElement("a");
    authored.setAttribute("href", href);
    authored.setAttribute("data-state", "merged");
    authored.setAttribute("data-external-kind", "forged");
    const forgedSvg = document.createElement("svg");
    authored.append(document.createTextNode("Authored"), forgedSvg);
    const [clean] = sandbox.MetabrowserInertHtml.sanitizeNodes([authored], document, pull.htmlUrl);
    assert.equal(clean.getAttribute("data-state"), null);
    assert.equal(clean.getAttribute("data-external-kind"), null);
    assert.ok(!clean.children.some((node) => node.tagName === "SVG"));
    page.decoratePullLink(clean, pull, sandbox.metabrowser);
    const mark = clean.firstChild?.nodeType === 1 ? clean.firstChild : null;
    const state = mark?.children[0]?.dataset?.state ?? null;
    const exact = page.samePullDestination(href, pull.htmlUrl);
    assert.equal(state, exact ? "merged" : null);
    assert.equal((mark ? clean.children[1] : clean.firstChild).nodeValue, "Authored");
    assert.equal(clean.getAttribute("target"), "_blank");
    assert.equal(clean.getAttribute("rel"), "noopener noreferrer");
    links.push({ href, icon: mark?.getAttribute("data-external-kind") ?? null, state });
  }
  for (const state of ["open", "draft", "closed", "merged"]) {
    const link = document.createElement("a");
    link.setAttribute("href", pull.htmlUrl);
    page.decoratePullLink(link, { ...pull, state }, sandbox.metabrowser);
    assert.equal(link.children[0].children[0].dataset.state, state);
  }
  summary.sanitizedConversation = links;
  summary.knownStates = ["open", "draft", "closed", "merged"];
  assert.equal(providerCalls, 0);
  summary.providerCalls = providerCalls;
  console.log(JSON.stringify(summary, null, 2));
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
