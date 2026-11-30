const fs = require("node:fs");
const path = require("node:path");

const repoRoot = path.resolve(process.argv[2]);
const failures = [];
const { createSdkSandbox, linkCardRegistration } = require("./sdk-sandbox.js");

const sdk = createSdkSandbox();
const linkDocument = { createElement: (tag) => new FakeElement(tag) };
sdk.document = linkDocument;

function check(name, condition, detail = "failed") {
  if (!condition) {
    failures.push(`${name}: ${detail}`);
  }
}

class ElementShim {}
global.Element = ElementShim;

class FakeElement extends ElementShim {
  constructor(tagName, attributes = {}) {
    super();
    this.tagName = tagName.toUpperCase();
    this.parentElement = null;
    this.parentNode = null;
    this.ownerDocument = linkDocument;
    this.children = [];
    this.attributes = new Map(Object.entries(attributes));
    this.id = attributes.id || "";
    this.scrolled = false;
  }

  get childNodes() {
    return this.children;
  }
  get firstChild() {
    return this.children[0] ?? null;
  }
  insertBefore(node, before) {
    node.remove();
    node.parentNode = this;
    const index = before === null ? this.children.length : this.children.indexOf(before);
    this.children.splice(index, 0, node);
    return node;
  }
  append(...nodes) {
    for (const node of nodes) {
      node.parentNode = this;
      this.children.push(node);
    }
  }
  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((n) => n !== this);
    }
    this.parentNode = null;
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  hasAttribute(name) {
    return this.attributes.has(name);
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  setAttribute(name, value) {
    this.attributes.set(name, value);
  }

  scrollIntoView() {
    this.scrolled = true;
  }

  /**
   * The descendants that carry a title, or all images whose names the SDK can read.
   */
  querySelectorAll(selector) {
    const wanted = {
      "[title]": (child) => child.hasAttribute("title"),
      img: (child) => child.tagName === "IMG",
    }[selector];
    if (wanted === undefined) {
      throw new Error(`the stand-in does not read ${selector}`);
    }
    const found = [];
    const walk = (node) => {
      for (const child of node.children) {
        if (wanted(child)) {
          found.push(child);
        }
        walk(child);
      }
    };
    walk(this);
    return found;
  }

  matches(selector) {
    if (selector === "[id]") {
      return Boolean(this.id);
    }
    if (selector === "[data-mb-wiki-target]") {
      return this.hasAttribute("data-mb-wiki-target");
    }
    return (
      this.hasAttribute("data-mb-wiki-target") ||
      (this.tagName === "A" && this.hasAttribute("href")) ||
      (["IMG", "AUDIO", "VIDEO", "SOURCE"].includes(this.tagName) && this.hasAttribute("src")) ||
      (this.tagName === "OBJECT" && this.hasAttribute("data"))
    );
  }
}

class FakeContainer extends FakeElement {
  constructor(elements) {
    super("main");
    this.elements = elements;
    this.listeners = new Map();
    for (const element of elements) {
      element.parentElement = this;
    }
  }

  addEventListener(name, listener) {
    this.listeners.set(name, listener);
  }

  removeEventListener(name, listener) {
    if (this.listeners.get(name) === listener) {
      this.listeners.delete(name);
    }
  }

  querySelector(selector) {
    const match = /^\[id="((?:[^"\\]|\\.)*)"\]$/s.exec(selector);
    if (!match) {
      return null;
    }
    const id = match[1].replace(/\\(.)/g, "$1");
    return this.elements.find((element) => element.id === id) || null;
  }

  querySelectorAll(selector) {
    if (
      selector ===
      "a[href],img[src],audio[src],video[src],source[src],object[data],[data-mb-wiki-target]"
    ) {
      return this.elements.filter(
        (element) =>
          element.hasAttribute("data-mb-wiki-target") ||
          (element.tagName === "A" && element.hasAttribute("href")) ||
          (["IMG", "AUDIO", "VIDEO", "SOURCE"].includes(element.tagName) &&
            element.hasAttribute("src")) ||
          (element.tagName === "OBJECT" && element.hasAttribute("data")),
      );
    }
    if (selector === "a[href]") {
      return this.elements.filter(
        (element) => element.tagName === "A" && element.hasAttribute("href"),
      );
    }
    if (selector === "[id]") {
      return this.elements.filter((element) => element.id);
    }
    const match = /^(\w+)\[(\w+)]$/.exec(selector);
    return match
      ? this.elements.filter(
          (element) => element.tagName === match[1].toUpperCase() && element.hasAttribute(match[2]),
        )
      : [];
  }
}

class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(name, listener) {
    this.listeners.set(name, listener);
  }

  removeEventListener(name, listener) {
    if (this.listeners.get(name) === listener) {
      this.listeners.delete(name);
    }
  }

  dispatch(name, detail) {
    this.listeners.get(name)?.({ detail });
  }
}

function click(target, overrides = {}) {
  const event = {
    altKey: false,
    button: 0,
    ctrlKey: false,
    defaultPrevented: false,
    metaKey: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
    shiftKey: false,
    target,
    ...overrides,
  };
  return event;
}

async function loadModule() {
  const linksSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/links.js"),
    "utf8",
  );
  const linksUrl = `data:text/javascript;base64,${Buffer.from(linksSource).toString("base64")}`;
  const projectAdaptersSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/project-adapters.js"),
    "utf8",
  );
  const projectAdaptersUrl = `data:text/javascript;base64,${Buffer.from(projectAdaptersSource).toString("base64")}`;
  // The page loads the repository links (static/repository-links.js, with the GitPath codec
  // they spell a pin's paths with) before it enhances a document, as rendered.js does
  // through metabrowser.loadRepositoryLinks, and hands them to the enhancer.
  global.window ??= global;
  for (const name of ["git-path.js", "repository-links.js"]) {
    const file = path.join(repoRoot, "src/metabrowser/static", name);
    require("node:vm").runInThisContext(fs.readFileSync(file, "utf8"), { filename: file });
  }
  const wikiResolverSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/wiki-resolver.js"),
    "utf8",
  );
  const wikiResolverUrl = `data:text/javascript;base64,${Buffer.from(wikiResolverSource).toString("base64")}`;
  const coordinatorSource = fs
    .readFileSync(
      path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/reconciliation-coordinator.js"),
      "utf8",
    )
    .replace('"./links.js"', JSON.stringify(linksUrl))
    .replace('"./project-adapters.js"', JSON.stringify(projectAdaptersUrl))
    .replace('"./wiki-resolver.js"', JSON.stringify(wikiResolverUrl));
  const coordinatorUrl = `data:text/javascript;base64,${Buffer.from(coordinatorSource).toString("base64")}`;
  const wikiParserSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/wiki-parser.js"),
    "utf8",
  );
  const wikiParserUrl = `data:text/javascript;base64,${Buffer.from(wikiParserSource).toString("base64")}`;
  const workerStub =
    `import {prepareTransclusionMarkdownSource} from ${JSON.stringify(wikiParserUrl)};` +
    "export function acquireMarkdownWorkerClient(){return {dispose(){}," +
    "run(_op,payload){return Promise.resolve(prepareTransclusionMarkdownSource(payload.source,payload.fragment))}}}";
  const workerUrl = `data:text/javascript;base64,${Buffer.from(workerStub).toString("base64")}`;
  const traversalSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/dom-traversal.js"),
    "utf8",
  );
  const traversalUrl = `data:text/javascript;base64,${Buffer.from(traversalSource).toString("base64")}`;
  const transclusionSource = fs
    .readFileSync(
      path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/transclusion.js"),
      "utf8",
    )
    .replace(
      '"./place-rendered.js"',
      JSON.stringify(
        require("node:url").pathToFileURL(
          path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/place-rendered.js"),
        ).href,
      ),
    )
    .replace('"./markdown-worker-client.js"', JSON.stringify(workerUrl))
    .replace('"./wiki-parser.js"', JSON.stringify(wikiParserUrl))
    .replace(
      '"./toc-toggle.js"',
      JSON.stringify(
        require("node:url").pathToFileURL(
          path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/toc-toggle.js"),
        ).href,
      ),
    );
  const transclusionUrl = `data:text/javascript;base64,${Buffer.from(transclusionSource).toString("base64")}`;
  const wikiEnhancerSource = fs
    .readFileSync(
      path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/wiki-enhancer.js"),
      "utf8",
    )
    .replace('"./transclusion.js"', JSON.stringify(transclusionUrl))
    .replace('"./dom-traversal.js"', JSON.stringify(traversalUrl))
    .replace('"./markdown-worker-client.js"', JSON.stringify(workerUrl))
    .replace('"./reconciliation-coordinator.js"', JSON.stringify(coordinatorUrl));
  const wikiEnhancerUrl = `data:text/javascript;base64,${Buffer.from(wikiEnhancerSource).toString("base64")}`;
  const enhancerSource = fs
    .readFileSync(
      path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/link-enhancer.js"),
      "utf8",
    )
    .replace('"./links.js"', JSON.stringify(linksUrl))
    .replace('"./dom-traversal.js"', JSON.stringify(traversalUrl))
    .replace('"./markdown-worker-client.js"', JSON.stringify(workerUrl))
    .replace(
      '"./place-rendered.js"',
      JSON.stringify(
        require("node:url").pathToFileURL(
          path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/place-rendered.js"),
        ).href,
      ),
    )
    .replace('"./reconciliation-coordinator.js"', JSON.stringify(coordinatorUrl))
    .replace('"./transclusion.js"', JSON.stringify(transclusionUrl))
    .replace('"./wiki-enhancer.js"', JSON.stringify(wikiEnhancerUrl));
  return import(`data:text/javascript;base64,${Buffer.from(enhancerSource).toString("base64")}`);
}

(async () => {
  const module = await loadModule();
  // The link cards, which the enhancer registers each link for through the SDK
  // (`metabrowser.previewLink`, static/plugin-sdk-views.js): the SDK's own registration, as
  // a page has it before a rest loads the card, which answers whether the card is about a
  // link, and so tells the enhancer to take its title, recorded here as it is asked.
  const registration = linkCardRegistration();
  const cards = { calls: [], registered: new Map() };
  const cardSdk = {
    previewLink(root, anchor, target, options = {}) {
      const card = registration.previewLink(root, anchor, target, options);
      cards.calls.push([card ? "register" : "forget", anchor]);
      if (card) {
        cards.registered.set(anchor, { root, target, authorTitle: options.authorTitle ?? null });
      } else {
        cards.registered.delete(anchor);
      }
      return card;
    },
    forgetPreview(anchor) {
      registration.forgetPreview(anchor);
      cards.calls.push(["forget", anchor]);
      cards.registered.delete(anchor);
    },
    takeAuthorTitles: registration.takeAuthorTitles,
    disposePreviews(root) {
      registration.disposePreviews(root);
      cards.calls.push(["dispose", root]);
      for (const [anchor, entry] of cards.registered) {
        if (entry.root === root) {
          cards.registered.delete(anchor);
        }
      }
    },
  };
  const sameDocument = new FakeElement("a", { href: "#Install" });
  const internal = new FakeElement("a", { href: "guide.md#Install" });
  const published = new FakeElement("a", { href: "/published/", title: "Published guide" });
  // An author's title on a link the document opens here, and on an outside link: each moves
  // into the link's card.
  const titled = new FakeElement("a", { href: "setup.md", title: "How to set it up" });
  const githubTitled = new FakeElement("a", {
    href: "https://github.com/example/docs/blob/main/docs/guide.md",
    title: "The guide on main",
    target: "_blank",
    rel: "noopener noreferrer",
  });
  const externalTitled = new FakeElement("a", {
    href: "https://example.com/elsewhere",
    title: "Somewhere else",
  });
  const external = new FakeElement("a", { href: "https://example.com/docs" });
  const revision = "a".repeat(40);
  const github = new FakeElement("a", {
    href: `https://github.com/example/docs/blob/${revision}/docs/guide.md#Install`,
  });
  const externalIssue = new FakeElement("a", { href: "//github.com/another/repo/issues/23" });
  const issueLabel = new FakeElement("strong");
  externalIssue.append(issueLabel);
  // An inert render gives every outside link a new tab; an in-app one loses it.
  const githubPull = new FakeElement("a", {
    href: "https://github.com/example/docs/pull/12/files",
    target: "_blank",
    rel: "noopener noreferrer",
  });
  const githubBranch = new FakeElement("a", {
    href: "https://github.com/example/docs/tree/main",
    target: "_blank",
    rel: "noopener noreferrer",
  });
  const githubOtherBranch = new FakeElement("a", {
    href: "https://github.com/example/docs/blob/release/docs/guide.md",
    target: "_blank",
    rel: "noopener noreferrer",
  });
  // A commit's page and the list, which the shell opens in place as it opens a pull request.
  const githubCommit = new FakeElement("a", {
    href: `https://github.com/example/docs/commit/${"b".repeat(40)}`,
    target: "_blank",
    rel: "noopener noreferrer",
  });
  const githubPulls = new FakeElement("a", {
    href: "https://github.com/example/docs/pulls",
    target: "_blank",
    rel: "noopener noreferrer",
  });
  const unsafe = new FakeElement("a", { href: "javascript:alert(1)" });
  const download = new FakeElement("a", { download: "", href: "files/archive.zip" });
  const newTab = new FakeElement("a", { href: "other.md", target: "_blank" });
  // `[![d](img/d.png "The image title")](setup.md)`: the image's title is the link's only
  // title, and a second tooltip inside the card's link; it moves into the card.
  const imageLink = new FakeElement("a", { href: "setup.md" });
  const titledImage = new FakeElement("img", { src: "img/d.png", title: "The image title" });
  imageLink.append(titledImage);
  // A link with its own title around an image with another: the link's is the card's.
  const bothTitled = new FakeElement("a", { href: "setup.md", title: "The link's title" });
  const innerTitled = new FakeElement("img", { src: "img/e.png", title: "An inner title" });
  bothTitled.append(innerTitled);
  const image = new FakeElement("img", { src: "../images/map 1.svg#layer" });
  const remoteImage = new FakeElement("img", { src: "https://example.com/map.svg" });
  const unsafeImage = new FakeElement("img", { src: "data:image/png;base64,AA" });
  const heading = new FakeElement("h2", { id: "Install" });
  // An inert render's heading anchor, which a GitHub address's `#usage` reaches.
  const anchored = new FakeElement("h2", { id: "user-content-usage" });
  const container = new FakeContainer([
    sameDocument,
    internal,
    published,
    titled,
    githubTitled,
    externalTitled,
    external,
    externalIssue,
    github,
    githubPull,
    githubBranch,
    githubOtherBranch,
    githubCommit,
    githubPulls,
    unsafe,
    download,
    newTab,
    imageLink,
    bothTitled,
    image,
    remoteImage,
    unsafeImage,
    heading,
    anchored,
  ]);
  const eventTarget = new FakeEventTarget();
  const frames = new Map();
  let frameSequence = 0;
  let catalogSnapshotCalls = 0;
  const opened = [];
  // What the shell was asked to open in place (`navigation.openRoute`), and whether it can:
  // false before its tabs have loaded.
  const routed = [];
  let routeOpens = true;
  let current = { path: "docs/readme.md", fragment: "Install" };
  const mb = {
    decorateExternalLink: sdk.metabrowser.decorateExternalLink,
    ...cardSdk,
    repository: {
      branch: "main",
      host: "github.com",
      name: "docs",
      owner: "example",
      revision,
      served_prefix: "",
    },
    fileCatalog: {
      snapshot: () => {
        catalogSnapshotCalls += 1;
        return {
          complete: true,
          files: [
            { basename: "published.md", path: "docs/published.md" },
            { basename: "mkdocs.yml", path: "mkdocs.yml" },
          ],
        };
      },
      subscribe: () => () => {},
    },
    navigation: {
      current: () => current,
      href: (target) => `/view/${target.path}${target.fragment ? `#${target.fragment}` : ""}`,
      open: async (target) => opened.push(target),
      openRoute: (href) => routed.push(href) > 0 && routeOpens,
    },
  };
  const handle = module.enhanceRenderedLinks(container, "docs/readme.md", mb, {
    repositoryLinks: global.MetabrowserRepositoryLinks,
    cancel: (id) => frames.delete(id),
    eventTarget,
    schedule: (callback) => {
      frameSequence += 1;
      frames.set(frameSequence, callback);
      return frameSequence;
    },
  });

  check("same-document fragment preserved", sameDocument.getAttribute("href") === "#Install");
  check("canonical internal href", internal.getAttribute("href") === "/view/docs/guide.md#Install");
  check(
    "configured published route catalog work is deferred",
    frames.size >= 1 && catalogSnapshotCalls === 0 && !published.hasAttribute("href"),
  );
  const earlyPublishedClick = click(published);
  container.listeners.get("click")(earlyPublishedClick);
  check(
    "published route stays inert before its catalog pass",
    !earlyPublishedClick.defaultPrevented && opened.length === 0,
  );
  check("external href preserved", external.getAttribute("href") === "https://example.com/docs");
  check(
    "verified GitHub href localized",
    github.getAttribute("href") === "/view/docs/guide.md#Install",
  );
  check(
    "GitHub localization disclosed",
    github.getAttribute("data-metabrowser-github-localization") === "revision",
  );
  check(
    "the external issue's neutral mark leads its authored label",
    externalIssue.firstChild?.getAttribute("data-external-kind") === "issue" &&
      externalIssue.children[1] === issueLabel,
  );
  check("localized GitHub link has no external mark", github.children.length === 0);
  check(
    "a pull request's Changes open in the app, in this tab",
    githubPull.getAttribute("href") === "/pull/12/files" &&
      githubPull.getAttribute("data-metabrowser-github-localization") === "pull" &&
      !githubPull.hasAttribute("target") &&
      !githubPull.hasAttribute("rel") &&
      githubPull.children.length === 0,
    JSON.stringify([...githubPull.attributes]),
  );
  check(
    "the served branch's root opens the served root, in this tab",
    githubBranch.getAttribute("href") === "/view/" &&
      githubBranch.getAttribute("data-metabrowser-github-localization") === "working-tree" &&
      !githubBranch.hasAttribute("target"),
    JSON.stringify([...githubBranch.attributes]),
  );
  check(
    "another branch stays an outside link",
    githubOtherBranch.getAttribute("href") ===
      "https://github.com/example/docs/blob/release/docs/guide.md" &&
      githubOtherBranch.getAttribute("target") === "_blank" &&
      !githubOtherBranch.hasAttribute("data-metabrowser-github-localization"),
    JSON.stringify([...githubOtherBranch.attributes]),
  );
  check("unrelated destination has no GitHub mark", external.children.length === 0);
  check("unsafe href removed", !unsafe.hasAttribute("href"));
  check("unsafe link keyboard reachable", unsafe.getAttribute("tabindex") === "0");
  check("unsafe link explained", unsafe.getAttribute("aria-disabled") === "true");
  check(
    "local image raw URL",
    image.getAttribute("src") === "/raw?path=images%2Fmap%201.svg#layer",
  );
  check(
    "remote image preserved",
    remoteImage.getAttribute("src") === "https://example.com/map.svg",
  );
  check("unsafe image source removed", !unsafeImage.hasAttribute("src"));

  for (const callback of [...frames.values()]) {
    callback(0);
  }
  frames.clear();
  check("initial fragment after enhancement", heading.scrolled);
  current = { path: "docs/readme.md", fragment: "usage" };
  eventTarget.dispatch("metabrowser:navigation-fragment", { target: current });
  for (const callback of [...frames.values()]) {
    callback(0);
  }
  frames.clear();
  check("a GitHub fragment reaches its user-content- anchor", anchored.scrolled);
  current = { path: "docs/readme.md", fragment: "Install" };
  check(
    "configured published route href",
    published.getAttribute("href") === "/view/docs/published.md",
  );
  /** @param {FakeElement} anchor */
  const cardOf = (anchor) => {
    const entry = cards.registered.get(anchor);
    if (entry === undefined) {
      return null;
    }
    const { kind } = entry.target;
    let opens = entry.target.href;
    if (kind === "view") {
      opens = `${entry.target.localization} ${entry.target.target.path}${entry.target.target.fragment ? `#${entry.target.target.fragment}` : ""}`;
    } else if (kind === "external") {
      opens = entry.target.url;
    }
    return `${entry.root === container ? "" : "not the rendered root: "}${kind} ${opens}`;
  };
  check(
    "a resolved published route's authored title moves into its card",
    !published.hasAttribute("title") &&
      !published.hasAttribute("data-metabrowser-authored-title") &&
      cards.registered.get(published)?.authorTitle === "Published guide",
    JSON.stringify([published.getAttribute("title"), cardOf(published)]),
  );
  check(
    "configured adapter disclosed",
    published.getAttribute("data-metabrowser-link-adapter") === "mkdocs" &&
      catalogSnapshotCalls === 1,
  );

  // Each link the document opens in Metabrowser has its card, registered with the rendered
  // root, for what it opens: a file by its path opens here, as a link to the served commit
  // does, and a github.com link what the resolver answered, the served branch's working
  // tree among them. An outside link has the card of the site it goes to, by its address. A
  // link to a place in the document, a disabled link, and a download have none, and no link
  // has a tooltip of the app's own.
  const expectedCards = new Map([
    [internal, "view revision docs/guide.md#Install"],
    [published, "view revision docs/published.md"],
    [titled, "view revision docs/setup.md"],
    [githubTitled, "view working-tree docs/guide.md"],
    [github, "view revision docs/guide.md#Install"],
    [githubPull, "route /pull/12/files"],
    [githubBranch, "view working-tree "],
    [githubCommit, `route /commit/${"b".repeat(40)}`],
    [githubPulls, "route /pulls"],
    [newTab, "view revision docs/other.md"],
    [imageLink, "view revision docs/setup.md"],
    [bothTitled, "view revision docs/setup.md"],
    [externalTitled, "external https://example.com/elsewhere"],
    [external, "external https://example.com/docs"],
    [externalIssue, "external //github.com/another/repo/issues/23"],
    [githubOtherBranch, "external https://github.com/example/docs/blob/release/docs/guide.md"],
  ]);
  const drawnCards = container.elements
    .filter((element) => element.tagName === "A")
    .map((anchor) => [anchor.getAttribute("href") ?? "(none)", cardOf(anchor)]);
  check(
    "each link the document opens here has the card of what it opens, with the rendered root",
    container.elements.every((element) => cardOf(element) === (expectedCards.get(element) ?? null)),
    JSON.stringify(drawnCards),
  );
  check(
    "no link of the document has a tooltip of the app's own",
    container.elements.every((element) => !element.hasAttribute("data-tip-text")),
    JSON.stringify(container.elements.map((element) => element.getAttribute("data-tip-text"))),
  );
  check(
    "an authored title on a link the document opens here moves into its card",
    [titled, githubTitled].every((anchor) => !anchor.hasAttribute("title")) &&
      cards.registered.get(titled)?.authorTitle === "How to set it up" &&
      cards.registered.get(githubTitled)?.authorTitle === "The guide on main" &&
      cards.registered.get(internal)?.authorTitle === null,
    JSON.stringify([...cards.registered.values()].map((entry) => entry.authorTitle)),
  );
  check(
    "an image's title inside a link moves into the link's card, so one tooltip shows",
    !titledImage.hasAttribute("title") &&
      cards.registered.get(imageLink)?.authorTitle === "The image title" &&
      !bothTitled.hasAttribute("title") &&
      !innerTitled.hasAttribute("title") &&
      cards.registered.get(bothTitled)?.authorTitle === "The link's title",
    JSON.stringify([
      titledImage.getAttribute("title"),
      innerTitled.getAttribute("title"),
      cards.registered.get(imageLink)?.authorTitle,
      cards.registered.get(bothTitled)?.authorTitle,
    ]),
  );
  // Keep an image's name on the image and the link's own description on the link.
  const titledElements = [titled, imageLink, titledImage, bothTitled, innerTitled, externalTitled];
  check(
    "accessible link and image names survive title handover",
    titled.getAttribute("aria-label") === "How to set it up" &&
      !imageLink.hasAttribute("aria-label") &&
      titledImage.getAttribute("aria-label") === "The image title" &&
      !bothTitled.hasAttribute("aria-label") &&
      bothTitled.getAttribute("aria-description") === "The link's title" &&
      innerTitled.getAttribute("aria-label") === "An inner title" &&
      externalTitled.getAttribute("aria-label") === "Somewhere else",
    JSON.stringify(titledElements.map((element) => [...element.attributes])),
  );
  check(
    "an outside link's title moves into its card, and a disabled one keeps its explanation",
    !externalTitled.hasAttribute("title") &&
      cards.registered.get(externalTitled)?.authorTitle === "Somewhere else" &&
      unsafe.getAttribute("title")?.startsWith("Metabrowser ") === true,
    JSON.stringify([externalTitled.getAttribute("title"), unsafe.getAttribute("title")]),
  );
  check(
    "a published route has no card while it waits for its catalog pass, and has one after",
    JSON.stringify(
      cards.calls.filter(([, anchor]) => anchor === published).map(([verb]) => verb),
    ) === JSON.stringify(["forget", "register"]),
    JSON.stringify(cards.calls.filter(([, anchor]) => anchor === published).map(([verb]) => verb)),
  );

  const internalClick = click(internal);
  container.listeners.get("click")(internalClick);
  await new Promise((resolve) => setImmediate(resolve));
  check("plain click intercepted", internalClick.defaultPrevented);
  check("plain click opened once", opened.length === 1);
  check("resolved click target", opened[0].path === "docs/guide.md");

  const branchClick = click(githubBranch);
  container.listeners.get("click")(branchClick);
  await new Promise((resolve) => setImmediate(resolve));
  check(
    "a plain click on the served branch's root opens it here",
    branchClick.defaultPrevented && opened.length === 2 && opened[1].path === "",
    JSON.stringify(opened),
  );
  opened.pop();
  check(
    "a commit's page and the list are in-app links",
    githubCommit.getAttribute("href") === `/commit/${"b".repeat(40)}` &&
      githubCommit.getAttribute("data-metabrowser-github-localization") === "commit" &&
      !githubCommit.hasAttribute("target") &&
      githubPulls.getAttribute("href") === "/pulls" &&
      githubPulls.getAttribute("data-metabrowser-github-localization") === "pulls" &&
      !githubPulls.hasAttribute("target"),
    JSON.stringify([[...githubCommit.attributes], [...githubPulls.attributes]]),
  );
  for (const [name, anchor] of [
    ["a pull request's page", githubPull],
    ["a commit's page", githubCommit],
    ["the list", githubPulls],
  ]) {
    const routeClick = click(anchor);
    container.listeners.get("click")(routeClick);
    check(
      `a plain click on ${name} has the shell open it in place`,
      routeClick.defaultPrevented &&
        routed.length === 1 &&
        routed[0] === anchor.getAttribute("href") &&
        opened.length === 1,
      JSON.stringify(routed),
    );
    routed.length = 0;
    for (const [how, overrides] of [
      ["a modified", { metaKey: true }],
      ["a middle", { button: 1 }],
    ]) {
      const nativeClick = click(anchor, overrides);
      container.listeners.get("click")(nativeClick);
      check(
        `${how} click on ${name} is the browser's`,
        !nativeClick.defaultPrevented && routed.length === 0,
        JSON.stringify(routed),
      );
    }
  }
  routeOpens = false;
  const notReadyClick = click(githubCommit);
  container.listeners.get("click")(notReadyClick);
  check(
    "a route the shell cannot open yet is followed as a link",
    !notReadyClick.defaultPrevented && routed.length === 1 && opened.length === 1,
    JSON.stringify(routed),
  );
  routed.length = 0;
  routeOpens = true;

  const sameDocumentClick = click(sameDocument);
  container.listeners.get("click")(sameDocumentClick);
  await new Promise((resolve) => setImmediate(resolve));
  check("same-document click intercepted", sameDocumentClick.defaultPrevented);
  check("same-document click opened once", opened.length === 2);
  check(
    "same-document click target",
    opened[1].path === "docs/readme.md" && opened[1].fragment === "Install",
    JSON.stringify(opened[1]),
  );

  for (const [name, anchor, overrides] of [
    ["modifier", internal, { metaKey: true }],
    ["middle", internal, { button: 1 }],
    ["download", download, {}],
    ["new browsing context", newTab, {}],
  ]) {
    const nativeClick = click(anchor, overrides);
    container.listeners.get("click")(nativeClick);
    check(`${name} click preserved`, !nativeClick.defaultPrevented);
  }
  check("native variants did not open", opened.length === 2);

  const embeddedFragment = new FakeElement("a", { href: "#Details" });
  const embeddedNewTab = new FakeElement("a", { href: "#Details", target: "_blank" });
  const embeddedContainer = new FakeContainer([embeddedFragment, embeddedNewTab]);
  const embeddedEventTarget = new FakeEventTarget();
  const embeddedHandle = module.enhanceRenderedLinks(embeddedContainer, "docs/embedded.md", mb, {
    cancel: () => {},
    eventTarget: embeddedEventTarget,
    schedule: () => 0,
  });
  check(
    "embedded fragment has canonical native href",
    embeddedFragment.getAttribute("href") === "/view/docs/embedded.md#Details",
    embeddedFragment.getAttribute("href"),
  );
  check(
    "embedded target-blank fragment has canonical native href",
    embeddedNewTab.getAttribute("href") === "/view/docs/embedded.md#Details",
    embeddedNewTab.getAttribute("href"),
  );

  const embeddedClick = click(embeddedFragment);
  embeddedContainer.listeners.get("click")(embeddedClick);
  await new Promise((resolve) => setImmediate(resolve));
  check("embedded plain click intercepted", embeddedClick.defaultPrevented);
  check(
    "embedded plain click target",
    opened[2]?.path === "docs/embedded.md" && opened[2]?.fragment === "Details",
    JSON.stringify(opened[2]),
  );

  const embeddedModifierClick = click(embeddedFragment, { metaKey: true });
  embeddedContainer.listeners.get("click")(embeddedModifierClick);
  check("embedded modifier click preserved", !embeddedModifierClick.defaultPrevented);
  const embeddedNewTabClick = click(embeddedNewTab);
  embeddedContainer.listeners.get("click")(embeddedNewTabClick);
  check("embedded new-tab click preserved", !embeddedNewTabClick.defaultPrevented);
  check("embedded native variants did not delegate", opened.length === 3);

  embeddedHandle.dispose();
  check("embedded dispose removes click listener", !embeddedContainer.listeners.has("click"));
  check(
    "embedded dispose removes fragment listener",
    !embeddedEventTarget.listeners.has("metabrowser:navigation-fragment"),
  );

  const firstAdmittedImage = new FakeElement("img", { src: "first.png" });
  const starvedAnchor = new FakeElement("a", { href: "later.md" });
  let admissionClaims = 0;
  const admissionContainer = new FakeContainer([firstAdmittedImage, starvedAnchor]);
  const admissionHandle = module.enhanceRenderedLinks(admissionContainer, "docs/readme.md", mb, {
    enhancementBudget: {
      claim() {
        admissionClaims += 1;
        return admissionClaims <= 1;
      },
      exhausted() {
        return admissionClaims >= 1;
      },
    },
    cancel() {},
    eventTarget: new FakeEventTarget(),
    schedule: () => 0,
  });
  check(
    "root-wide admission follows DOM order across resource and anchor kinds",
    firstAdmittedImage.getAttribute("src") === "/raw?path=docs%2Ffirst.png" &&
      starvedAnchor.getAttribute("href") === "later.md" &&
      admissionClaims === 2,
  );
  admissionHandle.dispose();

  const aggregateTargets = Array.from({ length: 4097 }, (_, index) =>
    index % 2 === 0
      ? new FakeElement("img", { src: `asset-${index}.png` })
      : new FakeElement("a", { href: `target-${index}.md` }),
  );
  const aggregateContainer = new FakeContainer(aggregateTargets);
  const aggregateHandle = module.enhanceRenderedLinks(aggregateContainer, "docs/readme.md", mb, {
    cancel() {},
    eventTarget: new FakeEventTarget(),
    schedule: () => 0,
  });
  const aggregateEnhanced = aggregateTargets.filter((element) => {
    const target = element.getAttribute(element.tagName === "IMG" ? "src" : "href");
    return target?.startsWith(element.tagName === "IMG" ? "/raw?path=" : "/view/");
  });
  check(
    "production root admission caps one DOM-order prefix across target kinds",
    aggregateEnhanced.length === 4096 &&
      aggregateTargets[4096].getAttribute("src") === "asset-4096.png",
    String(aggregateEnhanced.length),
  );
  aggregateHandle.dispose();

  const dualTargets = Array.from(
    { length: 4096 },
    (_, index) =>
      new FakeElement("a", {
        "data-mb-wiki-action": "navigate",
        "data-mb-wiki-target": `Missing-${index}`,
        href: `wrong-${index}.md`,
      }),
  );
  const dualFrames = new Map();
  let dualFrameSequence = 0;
  const dualSourcePath = `${"provider-segment/".repeat(1200)}readme.md`;
  const dualHandle = module.enhanceRenderedLinks(
    new FakeContainer(dualTargets),
    dualSourcePath,
    mb,
    {
      cancel: (handle) => dualFrames.delete(handle),
      eventTarget: new FakeEventTarget(),
      schedule: (callback) => {
        dualFrameSequence += 1;
        dualFrames.set(dualFrameSequence, callback);
        return dualFrameSequence;
      },
    },
  );
  while (dualFrames.size) {
    const [frame, callback] = dualFrames.entries().next().value;
    dualFrames.delete(frame);
    callback(0);
  }
  check(
    "wiki metadata is authoritative across the root reconciliation ceiling",
    dualTargets.every(
      (target, index) =>
        target.getAttribute("href") === `wrong-${index}.md` &&
        target.getAttribute("data-metabrowser-link-status") === "missing",
    ),
  );
  dualHandle.dispose();

  const publishedAnchors = Array.from(
    { length: 65 },
    (_, index) => new FakeElement("a", { href: `/guide-${String(index).padStart(3, "0")}/` }),
  );
  const publishedContainer = new FakeContainer(publishedAnchors);
  const publishedFrames = new Map();
  let publishedFrameSequence = 0;
  let publishedSnapshot = {
    complete: false,
    files: [{ basename: "mkdocs.yml", path: "mkdocs.yml" }],
  };
  let publishedListener = null;
  const publishedHandle = module.enhanceRenderedLinks(
    publishedContainer,
    "docs/readme.md",
    {
      ...mb,
      fileCatalog: {
        snapshot: () => publishedSnapshot,
        subscribe: (listener) => {
          publishedListener = listener;
          return () => {
            publishedListener = null;
          };
        },
      },
      navigation: { ...mb.navigation, current: () => ({ path: "docs/readme.md" }) },
    },
    {
      cancel: (id) => publishedFrames.delete(id),
      eventTarget: new FakeEventTarget(),
      schedule: (callback) => {
        publishedFrameSequence += 1;
        publishedFrames.set(publishedFrameSequence, callback);
        return publishedFrameSequence;
      },
    },
  );
  check(
    "published routes subscribe while catalog is incomplete",
    typeof publishedListener === "function" &&
      publishedAnchors.every(
        (anchor) =>
          !anchor.hasAttribute("href") &&
          anchor.getAttribute("data-metabrowser-link-status") === "pending",
      ),
  );
  const earlyIncompletePublishedClick = click(publishedAnchors[0]);
  publishedContainer.listeners.get("click")(earlyIncompletePublishedClick);
  check(
    "incomplete published route stays inert before its catalog pass",
    !earlyIncompletePublishedClick.defaultPrevented && opened.length === 3,
  );
  const initialPublishedFrame = [...publishedFrames.entries()][0];
  publishedFrames.delete(initialPublishedFrame[0]);
  initialPublishedFrame[1](0);
  check(
    "initial incomplete route pass is item bounded",
    publishedAnchors.filter(
      (anchor) => anchor.getAttribute("data-metabrowser-link-reason") === "catalog-incomplete",
    ).length === 32 && publishedFrames.size === 1,
  );
  publishedSnapshot = {
    complete: true,
    files: [
      ...Array.from({ length: 65 }, (_, index) => ({
        basename: `guide-${String(index).padStart(3, "0")}.md`,
        path: `docs/guide-${String(index).padStart(3, "0")}.md`,
      })),
      { basename: "mkdocs.yml", path: "mkdocs.yml" },
    ],
  };
  publishedListener();
  check("catalog publication defers published-route DOM work", publishedFrames.size === 1);
  check("published route unchanged before continuation", !publishedAnchors[0].hasAttribute("href"));
  const runNextPublishedFrame = () => {
    const next = [...publishedFrames.entries()][0];
    publishedFrames.delete(next[0]);
    next[1](0);
  };
  runNextPublishedFrame();
  check(
    "published-route first continuation is item bounded",
    publishedAnchors.filter((anchor) => anchor.hasAttribute("data-metabrowser-link-adapter"))
      .length === 32 && publishedFrames.size === 1,
  );
  runNextPublishedFrame();
  check(
    "published-route second continuation remains item bounded",
    publishedAnchors.filter((anchor) => anchor.hasAttribute("data-metabrowser-link-adapter"))
      .length === 64 && publishedFrames.size === 1,
  );
  runNextPublishedFrame();
  check(
    "published-route reconciliation settles complete snapshot",
    publishedAnchors.every((anchor) => anchor.hasAttribute("data-metabrowser-link-adapter")) &&
      publishedFrames.size === 0 &&
      publishedListener === null,
  );
  publishedHandle.dispose();

  // A rooted extensionless link on a tree whose walk stopped at the file cap
  // must not say "resolving" forever: the terminal state disables it with an
  // explanation and releases the catalog subscription.
  const cappedAnchor = new FakeElement("a", { href: "/guide/", title: "Authored guide" });
  const cappedFrames = new Map();
  let cappedFrameSequence = 0;
  let cappedListener = null;
  let cappedComplete = false;
  const cappedHandle = module.enhanceRenderedLinks(
    new FakeContainer([cappedAnchor]),
    "docs/readme.md",
    {
      ...mb,
      fileCatalog: {
        snapshot: () => ({
          complete: cappedComplete,
          files: [
            { basename: "guide.md", path: "docs/guide.md" },
            { basename: "mkdocs.yml", path: "mkdocs.yml" },
          ],
          truncated: !cappedComplete,
        }),
        subscribe: (listener) => {
          cappedListener = listener;
          return () => {
            cappedListener = null;
          };
        },
      },
      navigation: { ...mb.navigation, current: () => ({ path: "docs/readme.md" }) },
    },
    {
      cancel: (id) => cappedFrames.delete(id),
      eventTarget: new FakeEventTarget(),
      schedule: (callback) => {
        cappedFrameSequence += 1;
        cappedFrames.set(cappedFrameSequence, callback);
        return cappedFrameSequence;
      },
    },
  );
  while (cappedFrames.size) {
    const [frame, callback] = cappedFrames.entries().next().value;
    cappedFrames.delete(frame);
    callback(0);
  }
  check(
    "a published route on a truncated catalog is disabled with an explanation",
    !cappedAnchor.hasAttribute("href") &&
      cappedAnchor.getAttribute("data-metabrowser-link-status") === "unsupported" &&
      cappedAnchor.getAttribute("aria-disabled") === "true" &&
      cappedAnchor.getAttribute("data-metabrowser-link-reason") === "catalog-truncated" &&
      cappedAnchor.getAttribute("title") === "Metabrowser cannot resolve this destination.",
    String(cappedAnchor.getAttribute("title")),
  );
  check(
    "a truncated catalog keeps the published-route subscription",
    typeof cappedListener === "function",
  );
  cappedComplete = true;
  cappedListener();
  while (cappedFrames.size) {
    const [frame, callback] = cappedFrames.entries().next().value;
    cappedFrames.delete(frame);
    callback(0);
  }
  check(
    "a later complete catalog resolves the published route the cap disabled",
    cappedAnchor.getAttribute("data-metabrowser-link-status") === null &&
      cappedAnchor.getAttribute("aria-disabled") === null &&
      cappedAnchor.getAttribute("data-metabrowser-link-adapter") === "mkdocs" &&
      cappedListener === null,
    `${cappedAnchor.getAttribute("href")} ${cappedAnchor.getAttribute("title")}`,
  );
  cappedHandle.dispose();

  const longDirectory = "provider-segment/".repeat(1200);
  const longSourcePath = `${longDirectory}readme.md`;
  const longSourceAnchor = new FakeElement("a", { href: "next.md" });
  const longSourceWiki = new FakeElement("span", {
    "data-mb-wiki-action": "navigate",
    "data-mb-wiki-target": "./Missing",
  });
  const longSourceContainer = new FakeContainer([longSourceAnchor, longSourceWiki]);
  const longSourceFrames = new Map();
  let longSourceFrameSequence = 0;
  const longSourceHandle = module.enhanceRenderedLinks(
    longSourceContainer,
    longSourcePath,
    {
      ...mb,
      navigation: {
        ...mb.navigation,
        current: () => ({ path: longSourcePath }),
        href: (target) => `/view/${target.path}`,
      },
    },
    {
      cancel: (handle) => longSourceFrames.delete(handle),
      eventTarget: new FakeEventTarget(),
      schedule: (callback) => {
        longSourceFrameSequence += 1;
        longSourceFrames.set(longSourceFrameSequence, callback);
        return longSourceFrameSequence;
      },
    },
  );
  check(
    "provider-long standard source preparation is deferred",
    longSourceAnchor.getAttribute("href") === "next.md" && longSourceFrames.size === 1,
  );
  let longSourceSlices = 0;
  while (longSourceFrames.size) {
    const [frame, callback] = longSourceFrames.entries().next().value;
    longSourceFrames.delete(frame);
    callback(0);
    longSourceSlices += 1;
  }
  check(
    "provider-admitted long source identity resolves in the composed standard and wiki enhancer",
    longSourceAnchor.getAttribute("href") === `/view/${longDirectory}next.md` &&
      longSourceWiki.getAttribute("data-metabrowser-link-status") === "missing" &&
      longSourceSlices > 1,
  );
  longSourceHandle.dispose();

  heading.scrolled = false;
  current = { path: "docs/readme.md", fragment: "Install" };
  eventTarget.dispatch("metabrowser:navigation-fragment", { target: current });
  handle.dispose();
  check("dispose removes click listener", !container.listeners.has("click"));
  check(
    "dispose removes fragment listener",
    !eventTarget.listeners.has("metabrowser:navigation-fragment"),
  );
  check("dispose cancels pending scroll", frames.size === 0);
  check(
    "dispose gives each link back the titles its card took, and takes off what it added",
    titled.getAttribute("title") === "How to set it up" &&
      titledImage.getAttribute("title") === "The image title" &&
      bothTitled.getAttribute("title") === "The link's title" &&
      innerTitled.getAttribute("title") === "An inner title" &&
      titledElements.every(
        (element) =>
          !element.hasAttribute("aria-label") && !element.hasAttribute("aria-description"),
      ),
    JSON.stringify(titledElements.map((element) => [...element.attributes])),
  );
  check(
    "dispose puts away the rendered root's cards",
    cards.calls.some(([verb, root]) => verb === "dispose" && root === container) &&
      [...cards.registered.values()].every((entry) => entry.root !== container),
    JSON.stringify(cards.calls.filter(([verb]) => verb === "dispose").length),
  );

  // On a page with no GitHub identity, which loads no resolver, a link the document opens
  // here and one to another site have their cards all the same, each with its author's
  // title; a mail link names no site, has none, and keeps its title.
  const plainTitled = new FakeElement("a", { href: "setup.md", title: "How to set it up" });
  const plainOutside = new FakeElement("a", {
    href: "https://example.com/elsewhere",
    title: "Somewhere else",
  });
  const plainMail = new FakeElement("a", { href: "mailto:team@example.com", title: "The team" });
  const plainContainer = new FakeContainer([plainTitled, plainOutside, plainMail]);
  const plainHandle = module.enhanceRenderedLinks(
    plainContainer,
    "docs/readme.md",
    { ...mb, repository: null },
    {
      repositoryLinks: null,
      cancel: () => {},
      eventTarget: new FakeEventTarget(),
      schedule: () => 0,
    },
  );
  const plainCard = (anchor) => cards.registered.get(anchor);
  check(
    "with no GitHub identity, a document's own and outside links have cards with their titles",
    plainTitled.getAttribute("href") === "/view/docs/setup.md" &&
      plainCard(plainTitled)?.root === plainContainer &&
      plainCard(plainTitled)?.target.target.path === "docs/setup.md" &&
      plainCard(plainTitled)?.authorTitle === "How to set it up" &&
      !plainTitled.hasAttribute("title") &&
      plainCard(plainOutside)?.target.url === "https://example.com/elsewhere" &&
      plainCard(plainOutside)?.authorTitle === "Somewhere else" &&
      !plainOutside.hasAttribute("title") &&
      plainCard(plainMail) === undefined &&
      plainMail.getAttribute("title") === "The team",
    JSON.stringify(
      [plainTitled, plainOutside, plainMail].map((anchor) => {
        const entry = plainCard(anchor);
        return entry && { target: entry.target, authorTitle: entry.authorTitle };
      }),
    ),
  );
  plainHandle.dispose();

  // Where the SDK gives a link no card, as on a page whose card did not load, an author's
  // title stays on the link it was written on.
  const uncardedTitled = new FakeElement("a", { href: "setup.md", title: "How to set it up" });
  const uncardedContainer = new FakeContainer([uncardedTitled]);
  const uncardedHandle = module.enhanceRenderedLinks(
    uncardedContainer,
    "docs/readme.md",
    { ...mb, previewLink: () => false },
    {
      repositoryLinks: global.MetabrowserRepositoryLinks,
      cancel: () => {},
      eventTarget: new FakeEventTarget(),
      schedule: () => 0,
    },
  );
  check(
    "a link the SDK gives no card keeps its author's title",
    uncardedTitled.getAttribute("href") === "/view/docs/setup.md" &&
      uncardedTitled.getAttribute("title") === "How to set it up",
    JSON.stringify([...uncardedTitled.attributes]),
  );
  uncardedHandle.dispose();

  // On a pinned GitHub mirror the served tree is addressed by GitPath wire, so a
  // localized github.com link is too, and a tree link keeps its trailing slash.
  const githubPinBlob = new FakeElement("a", {
    href: `https://github.com/example/docs/blob/main/docs/guide.md#L3-L4`,
  });
  const githubPinTree = new FakeElement("a", {
    href: "https://github.com/example/docs/tree/main/docs",
  });
  const githubPinContainer = new FakeContainer([githubPinBlob, githubPinTree]);
  const githubPinHandle = module.enhanceRenderedLinks(
    githubPinContainer,
    "g1-UkVBRE1FLm1k",
    { ...mb, sourceKind: () => "git_revision" },
    {
      repositoryLinks: global.MetabrowserRepositoryLinks,
      cancel: () => {},
      eventTarget: new FakeEventTarget(),
      schedule: () => 0,
    },
  );
  check(
    "pinned GitHub blob link localized to a GitPath wire",
    githubPinBlob.getAttribute("href") === "/view/g1-ZG9jcw/g1-Z3VpZGUubWQ#L3-L4",
  );
  check(
    "pinned GitHub tree link keeps its trailing slash",
    githubPinTree.getAttribute("href") === "/view/g1-ZG9jcw/",
  );
  githubPinHandle.dispose();

  // A large rendered document: most elements are neither links nor ids, and
  // the container exposes a real-DOM TreeWalker. Every in-document navigation
  // must still scroll, however many came before it.
  const deepHeading = new FakeElement("h2", { id: "Deep" });
  const largeElements = Array.from({ length: 18_000 }, () => new FakeElement("p"));
  largeElements.push(new FakeElement("a", { href: "#Deep" }), deepHeading);
  const largeContainer = new FakeContainer(largeElements);
  largeContainer.ownerDocument = {
    createTreeWalker() {
      let index = 0;
      return { nextNode: () => largeElements[index++] || null };
    },
  };
  const largeFrames = [];
  const largeEventTarget = new FakeEventTarget();
  let largeCurrent = { path: "docs/large.md", fragment: "" };
  const largeHandle = module.enhanceRenderedLinks(
    largeContainer,
    "docs/large.md",
    { ...mb, navigation: { ...mb.navigation, current: () => largeCurrent } },
    {
      cancel: () => {},
      eventTarget: largeEventTarget,
      schedule: (callback) => largeFrames.push(callback),
    },
  );
  let largeScrolls = 0;
  for (let navigation = 0; navigation < 12; navigation += 1) {
    deepHeading.scrolled = false;
    largeCurrent = { path: "docs/large.md", fragment: "Deep" };
    largeEventTarget.dispatch("metabrowser:navigation-fragment", { target: largeCurrent });
    while (largeFrames.length > 0) {
      largeFrames.shift()(0);
    }
    largeScrolls += deepHeading.scrolled ? 1 : 0;
  }
  check(
    "every in-document navigation in a large document scrolls",
    largeScrolls === 12,
    String(largeScrolls),
  );
  largeHandle.dispose();

  // A pinned Git revision addresses files by GitPath wire, so a relative link
  // in a rendered document resolves into that spelling rather than into a
  // filesystem identity. The enhancer learns which subject it is rendering
  // from the SDK, and this is the only place that answer is observable end to
  // end: drop it and every link below silently resolves to a path the pin has
  // no object for.
  const pinnedLink = new FakeElement("a", { href: "guide.md#Install" });
  const pinnedParentLink = new FakeElement("a", { href: "../top.md" });
  const pinnedImage = new FakeElement("img", { src: "images/map 1.svg" });
  const pinnedExternal = new FakeElement("a", { href: "https://example.com/docs" });
  const pinnedContainer = new FakeContainer([
    pinnedLink,
    pinnedParentLink,
    pinnedImage,
    pinnedExternal,
  ]);
  const pinnedMb = { ...mb, sourceKind: () => "git_revision" };
  const pinnedHandle = module.enhanceRenderedLinks(
    pinnedContainer,
    "g1-ZG9jcw/g1-cmVhZG1lLm1k",
    pinnedMb,
    { cancel: () => {}, eventTarget: new FakeEventTarget(), schedule: () => 0 },
  );
  check(
    "pinned sibling link resolves to a GitPath wire",
    pinnedLink.getAttribute("href") === "/view/g1-ZG9jcw/g1-Z3VpZGUubWQ#Install",
    pinnedLink.getAttribute("href"),
  );
  check(
    "pinned parent link resolves to a GitPath wire",
    pinnedParentLink.getAttribute("href") === "/view/g1-dG9wLm1k",
    pinnedParentLink.getAttribute("href"),
  );
  check(
    "pinned image source resolves to a GitPath wire",
    pinnedImage.getAttribute("src") === "/raw?path=g1-ZG9jcw%2Fg1-aW1hZ2Vz%2Fg1-bWFwIDEuc3Zn",
    pinnedImage.getAttribute("src"),
  );
  check(
    "pinned external href is untouched",
    pinnedExternal.getAttribute("href") === "https://example.com/docs",
    pinnedExternal.getAttribute("href"),
  );
  pinnedHandle.dispose();

  if (failures.length) {
    console.error(`markdown link enhancer FAILURES:\n- ${failures.join("\n- ")}`);
    process.exit(1);
  }
  if (process.argv.includes("--report")) {
    console.log(
      JSON.stringify(
        {
          crossDocumentHref: internal.getAttribute("href"),
          embeddedDelegatedTarget: opened[2],
          embeddedFragmentHref: embeddedFragment.getAttribute("href"),
          embeddedModifierClickPrevented: embeddedModifierClick.defaultPrevented,
          embeddedNewTabClickPrevented: embeddedNewTabClick.defaultPrevented,
          embeddedTargetBlankHref: embeddedNewTab.getAttribute("href"),
          sameDocumentDelegatedTarget: opened[1],
          sameDocumentHref: sameDocument.getAttribute("href"),
        },
        null,
        2,
      ),
    );
  } else {
    console.log("markdown link enhancer OK");
  }
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
