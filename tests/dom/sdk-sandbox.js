// The plugin SDK with its view helpers, in a fresh context and with no page.
//
//   const { createSdkSandbox } = require("./sdk-sandbox.js");
//   const sandbox = createSdkSandbox();
//   sandbox.MetabrowserSourceLineAnchors.parse("L10");
//
// For a test that calls one function of plugin-sdk-views.js -- the line-anchor
// grammar, a helper -- and compares its answer with another implementation's. The
// file holds the SDK's view helpers beside the line anchors and needs the SDK to be
// there when it runs, so it cannot be loaded into an empty context by itself. The
// document is the smallest one the SDK's startup touches; nothing renders here.
// `createSdkSandbox(overrides)` replaces or adds globals before the SDK loads, such as
// a working event target for a session that dispatches the shell's events.
//
// The SDK formats a time in the reader's locale and time zone (`nextAttemptTime` in
// plugin-sdk-views.js says when a held attempt is next made). Here the reader reads en-US
// in UTC, so what a session prints is the same on every machine, whatever its `TZ` and
// `LANG`; the goldens' own `TZ: "UTC"` covers what the session formats itself.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const staticDir = path.resolve(__dirname, "../../src/metabrowser/static");

/** A reader's date and time formatter, en-US in UTC unless the caller names its own. */
class ReaderDateTimeFormat extends Intl.DateTimeFormat {
  constructor(locale, options = {}) {
    super(locale ?? "en-US", { ...options, timeZone: options.timeZone ?? "UTC" });
  }
}
const readerIntl = Object.freeze(
  Object.assign(Object.create(Intl), { DateTimeFormat: ReaderDateTimeFormat }),
);

function createSdkSandbox(overrides = {}) {
  const sandbox = {
    AbortController,
    AbortSignal,
    DOMException,
    Intl: readerIntl,
    Map,
    Promise,
    Set,
    TextEncoder,
    URL,
    URLSearchParams,
    addEventListener() {},
    clearInterval,
    clearTimeout,
    console,
    dispatchEvent: () => true,
    document: {
      addEventListener() {},
      // The page's address, at `location`'s origin, which a link's is read against.
      baseURI: "http://localhost/view/",
      body: { append() {} },
      cookie: "",
      createElement: () => ({ addEventListener() {}, getAttribute: () => null, setAttribute() {} }),
      documentElement: { getAttribute: () => null },
      head: { append() {} },
    },
    fetch: () => Promise.reject(new Error("no request is part of this sandbox")),
    location: { origin: "http://localhost" },
    METABROWSER_SETTINGS: {
      SYNTAX_HIGHLIGHT_MAX_BYTES: 512 * 1024,
      SYNTAX_LANGUAGE_BY_BASENAME: {},
      SYNTAX_LANGUAGE_BY_EXTENSION: {},
    },
    removeEventListener() {},
    setInterval,
    setTimeout,
    ...overrides,
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  for (const filename of [
    "request-error.js",
    "formatters.js",
    "inventory-scope.js",
    "resource-context.js",
    "view-state.js",
    "navigation.js",
    "plugin-sdk.js",
    // `metabrowser.menus`, the closing every menu has, which the views' menus use, and the
    // shell tool it forwards to.
    "filter-controls.js",
    "menus.js",
    "plugin-sdk-views.js",
  ]) {
    const filepath = path.join(staticDir, filename);
    vm.runInContext(fs.readFileSync(filepath, "utf8"), sandbox, { filename: filepath });
  }
  return sandbox;
}

/**
 * The SDK's registration of a link for its card, as a page has it before the card's bundle
 * loads (`previewLink`, `forgetPreview`, and `disposePreviews` in plugin-sdk-views.js): for
 * a session whose stand-in SDK draws a view that registers its links, and whose pointer
 * rests on none of them, so the bundle is never asked for. It answers as the page does,
 * whether the card is about each target, and each root it is given listens for the pointer;
 * the titles a view hands a link's card (`takeAuthorTitles`) come back as its card ends.
 */
function linkCardRegistration(overrides = {}) {
  const { previewLink, forgetPreview, disposePreviews, takeAuthorTitles, giveAuthorTitlesBack } =
    createSdkSandbox(overrides).metabrowser;
  return { previewLink, forgetPreview, disposePreviews, takeAuthorTitles, giveAuthorTitlesBack };
}

module.exports = { createSdkSandbox, linkCardRegistration };
