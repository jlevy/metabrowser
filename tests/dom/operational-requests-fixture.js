// Supply the shell's actual deadline implementation to pure GitHub controller sessions.
// The VM owns no request state. Its signal getter follows a session's controlled clock.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");
const root = path.resolve(__dirname, "../..");
function requestErrors(signalType = () => globalThis.AbortSignal) {
  const file = path.join(root, "src/metabrowser/static/request-error.js");
  const context = {
    window: {},
    DOMException,
    get AbortSignal() {
      return signalType();
    },
  };
  vm.runInNewContext(fs.readFileSync(file, "utf8"), context, { filename: file });
  return context.window.MetabrowserRequestErrors;
}
const errors = requestErrors();
const { liveUpdateSdk } = require("./changed-files-tree-fixture.js");
/** @type {ReturnType<typeof liveUpdateSdk> | null} */
let cachedLiveSdk = null;
function liveSdk() {
  if (cachedLiveSdk === null) {
    cachedLiveSdk = liveUpdateSdk();
  }
  return cachedLiveSdk;
}
function ensureWindowLiveSdk() {
  if (typeof globalThis.window !== "object" || globalThis.window === null) {
    globalThis.window = {};
  }
  if (!globalThis.window.metabrowser) {
    globalThis.window.metabrowser = {};
  }
  for (const [key, value] of Object.entries(liveSdk())) {
    if (typeof globalThis.window.metabrowser[key] !== "function") {
      globalThis.window.metabrowser[key] = value;
    }
  }
}
const policy = import(
  pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/operational-requests.js"))
    .href
);

// These adapters inject a dependency into the exact production constructors. They do
// not implement request timing, cancellation, settlement, rendering, or retry behavior.
async function withOperationalRequests(module) {
  const requests = (await policy).createOperationalRequests(errors);
  const result = { ...module };
  ensureWindowLiveSdk();
  for (const name of [
    "createRowReadiness",
    "createComparisonKeep",
    "createFileTreeController",
    "createStackFileList",
    "createStackController",
    "createPullsController",
  ]) {
    if (typeof module[name] === "function") {
      result[name] = (deps, ...rest) => module[name]({ ...deps, requests }, ...rest);
    }
  }
  for (const name of ["mountPullsPanel", "mountStackPage", "mountPullPage"]) {
    if (typeof module[name] === "function") {
      result[name] = (container, ctx, mb) => {
        ensureWindowLiveSdk();
        return module[name](container, ctx, { ...liveSdk(), ...mb, errors });
      };
    }
  }
  for (const name of [
    "filesAction",
    "transitionPullComparison",
    "answerAction",
    "bodyAnswered",
    "bodyEarlier",
    "bodyTaken",
    "bodyRetireEarlier",
    "statusNotices",
    "stackUpdating",
  ]) {
    if (typeof module[name] === "function") {
      result[name] = (...args) => {
        ensureWindowLiveSdk();
        return module[name](...args);
      };
    }
  }
  if (module.createPullController) {
    result.createPullController = (deps, ...rest) =>
      module.createPullController({ ...deps, errors }, ...rest);
  }
  if (module.mountFileTree) {
    result.mountFileTree = (host) => module.mountFileTree({ ...host, requests });
  }
  if (module.pullFileList) {
    result.pullFileList = (request, number) => module.pullFileList(request, number, requests);
  }
  if (module.watchStacks) {
    result.watchStacks = (notify, shown, ahead) =>
      module.watchStacks(notify, shown, ahead, requests);
  }
  return result;
}
module.exports = { errors, requestErrors, withOperationalRequests };
