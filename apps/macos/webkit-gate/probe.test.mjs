// Run the exact probe and shell highlighter with the shipped Highlight.js. The
// DOM double supplies attachment and token counts, not browser layout or timing.
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const probe = fs.readFileSync(new URL("./probe.js", import.meta.url), "utf8");
const staticRoot = new URL("../../../src/metabrowser/static/", import.meta.url);
const vendor = fs.readFileSync(new URL("vendor/highlight.min.js", staticRoot), "utf8");
const viewComposition = fs.readFileSync(new URL("view-composition.js", staticRoot), "utf8");
const shellHighlight =
  viewComposition.match(
    /^ {2}function highlightCode\(root = document, perf = null\) \{[\s\S]*?^ {2}\}/m,
  )?.[0] ?? "";
assert.ok(shellHighlight, "the production shell highlighter must be exercised");

class Element {
  className = "";
  textContent = "";
  innerHTML = "";
  /** @type {Record<string, string>} */
  dataset = {};
  /** @type {Element[]} */
  children = [];
  /** @type {Element | null} */
  parentNode = null;

  get classList() {
    return {
      contains: (/** @type {string} */ name) => this.className.split(/\s+/).includes(name),
      add: (/** @type {string} */ name) => {
        if (!this.classList.contains(name)) {
          this.className += ` ${name}`;
        }
      },
      remove: (/** @type {string} */ name) => {
        this.className = this.className
          .split(/\s+/)
          .filter((value) => value !== name)
          .join(" ");
      },
    };
  }

  /** @param {Element} child */
  append(child) {
    child.parentNode = this;
    this.children.push(child);
  }

  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((child) => child !== this);
      this.parentNode = null;
    }
  }

  closest() {
    return null;
  }

  /** @param {string} name */
  getElementsByTagName(name) {
    assert.equal(name, "span");
    return { length: [...this.innerHTML.matchAll(/<span\b/g)].length };
  }
}

/**
 * The competing shell scan runs during the probe's frame wait. A synthetic
 * clock charges only actual grammar work, so an already-highlighted no-op
 * cannot masquerade as a measured call. This is a race test, not a benchmark.
 * @param {"normal" | "prehighlight" | "throw" | "noop"} [fault]
 */
function runProbe(fault = "normal") {
  const body = new Element();
  let clock = 0;
  let frame = 0;
  let inShell = false;
  const counts = { shellWork: 0, measuredWork: 0, shellScans: 0 };
  /** @type {((code: Element) => void) | undefined} */
  let originalHighlight;
  const context = vm.createContext({
    __webkitGateConfig: {
      case: "highlight",
      corpora: [
        { language: "yaml", file: "sample.yaml" },
        { language: "json", file: "sample.json" },
      ],
    },
    navigator: { userAgent: "probe test" },
    devicePixelRatio: 1,
    innerWidth: 800,
    innerHeight: 600,
    performance: {
      now: () => {
        clock += 0.0005;
        return clock;
      },
    },
    document: {
      readyState: "complete",
      visibilityState: "visible",
      body,
      documentElement: { getBoundingClientRect: () => ({}), scrollHeight: 100 },
      createElement: () => new Element(),
      querySelectorAll: (/** @type {string} */ selector) => {
        assert.equal(selector, "pre code:not(.hljs)");
        return body.children
          .flatMap((pre) => pre.children)
          .filter((code) => !code.classList.contains("hljs"));
      },
    },
    fetch: async (/** @type {string} */ url) => ({
      text: async () => (url.endsWith(".yaml") ? "key: true\n" : '{"key": true}\n'),
    }),
    // Keep the stall timer real, but advance the successful zero/100 ms waits
    // immediately. All event-loop turns are still asynchronous.
    setTimeout: (/** @type {() => void} */ callback, /** @type {number} */ ms) =>
      setTimeout(callback, ms === 10_000 ? ms : 0),
    clearTimeout,
    requestAnimationFrame: (/** @type {(stamp: number) => void} */ callback) =>
      setImmediate(() => {
        counts.shellScans += 1;
        inShell = true;
        try {
          vm.runInContext("highlightCode(document, _perf)", context);
          if (fault === "prehighlight") {
            for (const pre of body.children) {
              for (const code of pre.children) {
                originalHighlight?.(code);
              }
            }
          }
        } finally {
          inShell = false;
        }
        frame += 16;
        callback(frame);
      }),
    _perf: { measure: (/** @type {string} */ _name, /** @type {() => void} */ work) => work() },
    console: { log() {}, warn() {} },
  });
  context.window = context;
  context.top = context;
  vm.runInContext(vendor, context, { filename: "highlight.min.js" });
  vm.runInContext(shellHighlight, context, { filename: "view-composition.js:highlightCode" });
  originalHighlight = context.hljs.highlightElement;
  const highlight = /** @type {(code: Element) => void} */ (originalHighlight);
  context.hljs.highlightElement = (/** @type {Element} */ code) => {
    if (!inShell && fault === "throw") {
      throw new Error("synthetic highlighter failure");
    }
    if (!inShell && fault === "noop") {
      return;
    }
    const before = code.dataset.highlighted;
    highlight(code);
    if (before === undefined && code.dataset.highlighted === "yes") {
      counts[inShell ? "shellWork" : "measuredWork"] += 1;
      clock += 10;
    }
  };
  vm.runInContext(probe, context, { filename: "probe.js" });
  return {
    body,
    counts,
    done: /** @type {Promise<{ result: { samples: { elapsed_ms: number, token_spans: number }[] } }>} */ (
      context.__webkitGate.done
    ),
  };
}

test("scheduled shell highlighting cannot preempt a fresh timed sample", async () => {
  const { done, body, counts } = runProbe();
  const { result } = await done;
  assert.equal(counts.shellWork, 0);
  assert.equal(counts.measuredWork, 2);
  assert.ok(counts.shellScans >= 2);
  assert.equal(result.samples.length, 2);
  for (const sample of result.samples) {
    assert.equal(sample.elapsed_ms, 10);
    assert.ok(sample.token_spans > 0);
  }
  assert.equal(body.children.length, 0);
});

test("a changed fixture is refused and removed before timing", async () => {
  const { done, body, counts } = runProbe("prehighlight");
  await assert.rejects(done, /fixture was changed before timing/);
  assert.equal(counts.measuredWork, 0);
  assert.equal(body.children.length, 0);
});

test("a failed or no-op highlighter cannot publish a sample or leak its fixture", async () => {
  for (const [fault, error] of /** @type {const} */ ([
    ["throw", /synthetic highlighter failure/],
    ["noop", /fixture did not produce tokens/],
  ])) {
    const { done, body } = runProbe(fault);
    await assert.rejects(done, error);
    assert.equal(body.children.length, 0);
  }
});
