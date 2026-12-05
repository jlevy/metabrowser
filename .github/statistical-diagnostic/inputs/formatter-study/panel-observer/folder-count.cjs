"use strict";

const assert = require("node:assert/strict");

const receiptKey = "__metabrowserFormatterFolderCount";
const schema = "metabrowser.formatter-folder-count/1";

function installFolderObserver({ nonce, path, url, receiptKey, schema }) {
  const documentUrl = window.location.href;
  if (window.top !== window || documentUrl !== url || Object.hasOwn(window, receiptKey)) return;
  const routePath = path === "" ? "" : `${path}/`;
  const started = performance.now();
  const timeOrigin = performance.timeOrigin;
  let firstCount = null;
  let pane = null;

  Object.defineProperty(window, receiptKey, {
    configurable: false,
    value: () => ({
      schema,
      nonce,
      path,
      document_url: documentUrl,
      current_url: window.location.href,
      time_origin_ms: timeOrigin,
      observer_start_ms: started,
      first_populated_count_ms: firstCount,
    }),
  });

  function inspect() {
    if (firstCount !== null) return;
    if (!pane?.isConnected) {
      pane = document.getElementById("preview-pane");
      if (!pane) return;
      observer.disconnect();
      observer.observe(pane, {
        childList: true,
        characterData: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["data-rendered-path", "data-active-view"],
      });
    }
    if (window.location.href !== documentUrl || pane.getAttribute("data-rendered-path") !== path) return;
    if (window.metabrowser?.navigation?.current?.()?.path !== routePath) return;
    if (path !== "") {
      const selected = document.querySelector(".tree-item.tree-folder.selected[data-path]");
      if (selected?.getAttribute("data-path") !== path) return;
    }
    const overview = pane.querySelector(
      '.folder-overview-host[data-plugin-view="overview"][data-active-view="true"]',
    );
    if (!overview?.isConnected) return;
    const counts = overview.querySelectorAll(
      ".file-type-summary-table tbody tr td.file-type-summary-metric-files .file-type-summary-value.count",
    );
    for (const count of counts) {
      if (!count.isConnected) continue;
      const value = count.textContent.trim().replace(/[\u061c\u200e\u200f\u2066-\u2069]/gu, "");
      if (value.length === 0 || value.length > 64) continue;
      if (!/^\p{Nd}+(?:[,.\u00a0\u066c\u202f '\u2019]\p{Nd}+)*$/u.test(value)) continue;
      firstCount = performance.now();
      observer.disconnect();
      return;
    }
  }

  const observer = new MutationObserver(inspect);
  observer.observe(document, { childList: true, subtree: true });
  inspect();
}

function assertIdentity({ nonce, path, url }) {
  assert.match(nonce, /^[a-f0-9]{32}$/);
  assert.equal(typeof path, "string");
  assert(!path.endsWith("/"));
  assert.equal(typeof url, "string");
  const document = new URL(url);
  assert.equal(document.href, url);
  assert.equal(document.protocol, "http:");
  assert.equal(document.hostname, "127.0.0.1");
  assert(document.port !== "" && document.pathname.startsWith("/view/"));
  assert(document.username === "" && document.password === "" && document.hash === "");
  assert.deepEqual(document.searchParams.getAll("measurement_run_id"), [nonce]);
}

function observerSource({ nonce, path, url }) {
  assertIdentity({ nonce, path, url });
  return `(${installFolderObserver.toString()})(${JSON.stringify({ nonce, path, url, receiptKey, schema })});`;
}

function validateFolderCount(receipt, expected) {
  assertIdentity(expected);
  assert.equal(receipt.schema, schema);
  assert.equal(receipt.nonce, expected.nonce);
  assert.equal(receipt.path, expected.path);
  assert.equal(receipt.document_url, expected.url);
  assert.equal(receipt.current_url, expected.url);
  assert(Number.isFinite(expected.time_origin_ms) && expected.time_origin_ms > 0);
  assert.equal(receipt.time_origin_ms, expected.time_origin_ms);
  for (const time of [receipt.observer_start_ms, expected.export_after_ms]) {
    assert(Number.isFinite(time) && time >= 0);
  }
  assert(receipt.observer_start_ms <= expected.export_after_ms);
  const time = receipt.first_populated_count_ms;
  if (time === null) return { status: "count_not_observed", first_populated_count_ms: null };
  assert(Number.isFinite(time) && time >= receipt.observer_start_ms && time <= expected.export_after_ms);
  return { status: "count_observed", first_populated_count_ms: time };
}

module.exports = { observerSource, receiptKey, validateFolderCount };
