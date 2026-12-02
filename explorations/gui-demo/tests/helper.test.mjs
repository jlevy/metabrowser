// core/helper.js, the page helper, run in a bare VM context with stand-ins for the few
// browser objects it touches as it loads. Only what needs no layout is tested here.
import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, test } from "node:test";
import vm from "node:vm";

const HELPER = fs.readFileSync(new URL("../core/helper.js", import.meta.url), "utf8");

/**
 * Load the helper into a context whose document is `document`, and return its API.
 * @param {Record<string, unknown>} document
 * @returns {any}
 */
function loadHelper(document) {
  /** @type {Record<string, unknown>} */
  const page = {
    __guiDemoConfig: { targets: {}, waits: {}, regions: {}, busy: [], reading: [], stillFrames: 4 },
    addEventListener() {},
    fetch: async () => undefined,
    requestAnimationFrame() {},
    MutationObserver: class {
      observe() {}
    },
    performance,
    document,
  };
  page.window = page;
  vm.createContext(page);
  vm.runInContext(HELPER, page);
  return page.__guiDemo;
}

/** A document whose body reads `text` and whose form fields are `fields`. */
const documentWith = (
  /** @type {string} */ text,
  /** @type {{tagName: string, type?: string, value: string}[]} */ fields,
) => ({
  title: "Title",
  body: { innerText: text },
  documentElement: null,
  /** @param {string} selector */
  querySelectorAll: (selector) => (selector === "input, textarea" ? fields : []),
});

describe("visibleText", () => {
  test("includes what the form fields hold, which innerText leaves out", () => {
    const helper = loadHelper(
      documentWith("Quick Search", [
        { tagName: "INPUT", type: "search", value: "typed query" },
        { tagName: "TEXTAREA", value: "a comment" },
        { tagName: "INPUT", type: "text", value: "" },
      ]),
    );
    const { title, text } = helper.visibleText();
    assert.equal(title, "Title");
    assert.equal(text, "Quick Search\ntyped query\na comment");
  });

  test("leaves out values no field draws as text", () => {
    const helper = loadHelper(
      documentWith("Page", [
        { tagName: "INPUT", type: "hidden", value: "token" },
        { tagName: "INPUT", type: "password", value: "secret" },
        { tagName: "INPUT", type: "checkbox", value: "on" },
      ]),
    );
    assert.equal(helper.visibleText().text, "Page");
  });
});
