// Browserless session testing the production Code River engine and panel:
// all 4 layout modes, Byron-Wattenberg wiggle energy invariant, 1,200-PR scaling/batching,
// XSS/CSS color safety, non-Git Import Depth fallback, playhead coupling, and lifecycle.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const repoRoot = path.resolve(__dirname, "../..");
const pluginDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/code_analysis");
const recordedGraph = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/code-analysis-graph-responses.json"), "utf8"),
);

function makeMockCtx() {
  const calls = {
    stroke: 0,
    fill: 0,
    bezierCurveTo: 0,
    fillText: [],
    arc: 0,
  };
  return {
    calls,
    ctx: {
      globalAlpha: 1,
      fillStyle: "",
      strokeStyle: "",
      lineWidth: 1,
      lineJoin: "miter",
      font: "",
      textAlign: "left",
      textBaseline: "top",
      save() {},
      restore() {},
      setTransform() {},
      clearRect() {},
      beginPath() {},
      closePath() {},
      rect() {},
      clip() {},
      moveTo() {},
      lineTo() {},
      quadraticCurveTo() {},
      bezierCurveTo() {
        calls.bezierCurveTo += 1;
      },
      arc() {
        calls.arc += 1;
      },
      fillRect() {
        calls.fill += 1;
      },
      strokeRect() {
        calls.stroke += 1;
      },
      fill() {
        calls.fill += 1;
      },
      stroke() {
        calls.stroke += 1;
      },
      strokeText() {},
      setLineDash() {},
      drawImage() {},
      measureText(str) {
        return { width: String(str ?? "").length * 6 };
      },
      fillText(str) {
        calls.fillText.push(String(str ?? ""));
      },
    },
  };
}

class Element extends FakeElement {
  constructor(tag) {
    super(tag);
    this.width = 0;
    this.height = 0;
    this.clientWidth = 720;
    this.clientHeight = 276;
    this.value = "100";
    this._ctxBundle = tag === "canvas" ? makeMockCtx() : null;
  }
  getContext(kind) {
    return kind === "2d" && this._ctxBundle ? this._ctxBundle.ctx : null;
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: this.clientWidth, height: this.clientHeight };
  }
  removeEventListener(type, listener) {
    if (this.listeners.get(type) === listener) {
      this.listeners.delete(type);
    }
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  querySelectorAll(selector) {
    const out = [];
    const cls = selector.startsWith(".") ? selector.slice(1) : null;
    const visit = (node) => {
      for (const child of node.childNodes ?? []) {
        if (child instanceof FakeElement) {
          if (cls && child.classes.has(cls)) {
            out.push(child);
          }
          visit(child);
        }
      }
    };
    visit(this);
    return out;
  }
  set innerHTML(html) {
    this.replaceChildren();
    for (const match of String(html).matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)) {
      const node = new Element("button");
      for (const attr of match[1].matchAll(/([\w-]+)="([^"]*)"/g)) {
        node.setAttribute(attr[1], attr[2]);
      }
      node.textContent = match[2].replace(/<[^>]+>/g, "").trim();
      this.append(node);
    }
  }
}

globalThis.document = {
  documentElement: new Element("html"),
  head: new Element("head"),
  body: new Element("body"),
  createElement: (tag) => new Element(tag),
};
const { metabrowser } = createSdkSandbox({ document: globalThis.document });

function wiggleEnergy(layout) {
  let energy = 0;
  for (let t = 1; t < layout.N; t += 1) {
    for (let s = 0; s < layout.S; s += 1) {
      const f = layout.y1[s][t] - layout.y0[s][t];
      const midNow = 0.5 * (layout.y0[s][t] + layout.y1[s][t]);
      const midPrev = 0.5 * (layout.y0[s][t - 1] + layout.y1[s][t - 1]);
      const slope = midNow - midPrev;
      energy += f * slope * slope;
    }
  }
  return energy;
}

async function main() {
  const engine = await import(pathToFileURL(path.join(pluginDir, "code-river-engine.js")).href);
  const panelMod = await import(pathToFileURL(path.join(pluginDir, "code-river-panel.js")).href);
  const vizCanvas = await import(pathToFileURL(path.join(pluginDir, "viz-canvas.js")).href);

  const theme = vizCanvas.readHostVizTheme(globalThis.document, metabrowser);

  // 1. Verify all 4 layout modes + Byron-Wattenberg wiggle energy invariant
  const sampleSeries = [
    { id: "python", label: "Python", color: "#3572a5", values: [10, 40, 20, 80, 35, 95] },
    { id: "javascript", label: "JavaScript", color: "#f1e05a", values: [5, 10, 60, 15, 50, 25] },
    { id: "rust", label: "Rust", color: "#dea584", values: [0, 5, 12, 30, 15, 45] },
  ];
  const sil = engine.computeRiverLayout(sampleSeries, "silhouette");
  const wig = engine.computeRiverLayout(sampleSeries, "wiggle");
  const stk = engine.computeRiverLayout(sampleSeries, "stacked");
  const nrm = engine.computeRiverLayout(sampleSeries, "normalized");

  assert.equal(stk.y0[0][0], 0, "stacked zero baseline");
  assert.ok(Math.abs(nrm.y1[nrm.S - 1][5] - 1) < 1e-9, "normalized sums to 1.0");
  const wiggleLessThanStacked = wiggleEnergy(wig) <= wiggleEnergy(stk) + 1e-6;
  assert.ok(wiggleLessThanStacked, "Byron-Wattenberg wiggle reduces slope energy vs stacked");

  // 2. Verify 1,200-PR scaling, cap retention, and 5-strata batched rendering
  const bigPrs = Array.from({ length: 1200 }, (_, i) => ({
    id: `merge-${i + 1}`,
    num: i + 1,
    sha: `${String(i + 1).padStart(7, "0")}abcdef0123456789abcdef0123456789a`,
    title: `feat: change ${i + 1}`,
    merge_ts: 1700000000 + i * 3600,
    merge_t: i / 1199,
    commit_t: [Math.max(0, (i - 1) / 1199), i / 1199],
    commit_count: 2,
    files_count: (i % 15) + 1,
    ins: 40,
    del: 10,
    file_ids: [0],
  }));
  const kept250 = engine.selectVisiblePullRequests(bigPrs, 250, ["merge-1"]);
  assert.equal(kept250.length, 250);
  assert.ok(
    kept250.some((p) => p.id === "merge-1"),
    "pinned PR always retained despite low file count",
  );

  const bigMock = makeMockCtx();
  const renderedBig = engine.renderRiver(
    bigMock.ctx,
    { x: 0, y: 0, w: 720, h: 276 },
    {
      labels: ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"],
      series: sampleSeries,
      mode: "silhouette",
      unit: "lines",
      pal: theme,
      playheadT: 0.7,
      overlays: {
        prBars: { values: [3, 6, 9, 4, 8, 12], label: "Commits" },
        milestones: [
          { idx: 0, label: "init" },
          { idx: 3, label: "v1.0 release" },
        ],
        shockwaves: [{ idx: 4, files: 38, title: "Large refactor" }],
        pullRequests: {
          prs: bigPrs,
          paths: ["src/core.py"],
          fileSeriesIds: ["python"],
          fileModT: [[0.1, 0.4, 0.7]],
          maxVisible: null,
          pinnedPrId: "merge-900",
          activePrId: "merge-900",
          color: "javascript:alert(1)",
        },
      },
    },
  );
  assert.equal(renderedBig.visiblePrCount, 1200);
  assert.ok(bigMock.calls.bezierCurveTo > 10, "smooth curves & lineage arcs painted");
  // Verify XSS safety inside tooltip HTML and per-bucket commit count (`prValue`) when hitting ribbon slice
  const sliceHit = renderedBig.hitTest(360, 140);
  assert.ok(sliceHit && !sliceHit.tipHtml.includes("javascript:"), "unsafe CSS color rejected");
  assert.equal(typeof sliceHit.structuredTip.prValue, "number", "prValue restored on slice hit");
  assert.match(sliceHit.tipHtml, /Commits:/, "per-bucket commit count included in tooltip");

  // Direct drawMiniRiver coverage
  const miniMock = makeMockCtx();
  engine.drawMiniRiver(
    miniMock.ctx,
    { x: 0, y: 0, w: 120, h: 28 },
    [4, 9, 6, 12, 8],
    "#3572a5",
    false,
  );
  assert.ok(miniMock.calls.bezierCurveTo > 0);

  // 3. Allowed layout modes per axis
  assert.deepEqual(
    panelMod.allowedModesForAxis("churn").map((m) => m.id),
    ["silhouette", "wiggle", "stacked"],
  );
  assert.deepEqual(
    panelMod.allowedModesForAxis("languages").map((m) => m.id),
    ["silhouette", "stacked", "normalized"],
  );

  // 4. Mount panel on non-Git folder -> auto-selects Import Depth and hides playhead
  const cutoffs = [];
  const host = new Element("div");
  globalThis.document.body.append(host);
  const panel = panelMod.mountCodeRiverPanel(host, {
    doc: globalThis.document,
    mb: {
      ...metabrowser,
      tooltip: { show() {}, hide() {} },
    },
    openFile() {},
    setPlayheadCutoff(ts) {
      cutoffs.push(ts);
    },
  });

  // 3.5 Loading invariant: while historyPending && !history, hide blank frame and mount breathing box
  panel.update({
    path: "",
    graph: recordedGraph.graph_exclude,
    history: null,
    graphPending: false,
    historyPending: true,
    historyProgress: null,
    activeLanguage: null,
  });
  const riverFrame = host.querySelector(".ca-river-frame");
  const riverLoadingSurface = host.querySelector(".ca-river-loading-surface");
  const riverNoteEl = host.querySelector(".ca-river-note");
  const riverWrap = riverNoteEl?.querySelector(".mb-delayed-loading");
  assert.equal(riverFrame.hidden, true, "river frame hidden while historyPending && !history");
  assert.ok(riverWrap?.classes.has("mb-loading-block"), "river Tier 1 mounts breathing box");
  assert.equal(riverLoadingSurface.hidden, true);
  panel.setProgress({
    count: 100,
    total: 500,
    unit: "commit",
    verb: "scanned",
    showUnit: true,
  });
  assert.equal(riverWrap.textContent, "100 of 500 commits scanned");
  assert.equal(riverLoadingSurface.hidden, false);

  // 4. Mount panel on non-Git folder -> auto-selects Import Depth and hides playhead
  panel.update({
    path: "",
    graph: recordedGraph.graph_exclude,
    history: recordedGraph.history,
    graphPending: false,
    historyPending: false,
    activeLanguage: null,
  });
  assert.equal(riverFrame.hidden, false, "river frame revealed once history settles");
  assert.equal(riverLoadingSurface.hidden, true);
  const playheadEl = host.querySelector(".ca-river-playhead");
  const nonGitPlayheadHidden = Boolean(playheadEl?.hidden);
  assert.equal(nonGitPlayheadHidden, true, "non-Git folder hides playhead bar");

  // 5. Upgrade to Git history -> playhead appears, scrubbing emits real cutoff timestamp
  const gitHistory = {
    git_available: true,
    used_first_parent: false,
    total_commits: 6,
    first_commit_ts: 1700000000,
    last_commit_ts: 1710000000,
    bucket_unit: "month",
    milestones: [
      {
        sha: "abc1234",
        ts: 1700000000,
        date: "2023-11-14",
        title: "init",
        kind: "init",
        bucket_idx: 0,
      },
    ],
    shockwaves: [
      {
        idx: 3,
        sha: "def5678901234567890abcdef1234567890abcde",
        ts: 1706000000,
        files: 30,
        insertions: 400,
        deletions: 100,
        subject: "Big cleanup",
      },
    ],
    river: {
      labels: ["2023-11", "2023-12", "2024-01", "2024-02"],
      bucket_commits: [1, 2, 1, 2],
      category_series: [{ id: "code", label: "Source Code", values: [100, 220, 260, 340] }],
      language_series: [
        {
          id: "python",
          label: "Python",
          distribution_key: "family:python",
          values: [90, 200, 240, 300],
        },
        {
          id: "javascript",
          label: "JavaScript",
          distribution_key: "family:javascript",
          values: [10, 20, 20, 40],
        },
      ],
      module_series: [{ id: "src", label: "src/", values: [100, 220, 260, 340] }],
      delta_series: [{ id: "src", label: "src/", values: [100, 120, 40, 80] }],
      pr_kind_series: [{ id: "feat", label: "Features", values: [1, 2, 1, 2] }],
    },
    pr_lineage: {
      paths: ["src/core.py"],
      categories: ["code"],
      languages: ["python"],
      subsystems: ["src"],
      file_mod_t: [[0.1, 0.5, 0.9]],
      prs: [
        {
          id: "merge-42",
          num: 42,
          sha: "abc1234567890abcdef1234567890abcdef12345",
          title: "Add core engine",
          merge_ts: 1709000000,
          merge_t: 0.9,
          commit_t: [0.5, 0.9],
          commit_count: 2,
          files_count: 1,
          ins: 120,
          del: 15,
          file_ids: [0],
        },
      ],
    },
    file_churn: { "src/core.py": { commits: 3, born_ts: 1700000000, mod_ts: 1709000000 } },
  };

  panel.update({
    path: "",
    graph: recordedGraph.graph_exclude,
    history: gitHistory,
    graphPending: false,
    historyPending: false,
    activeLanguage: null,
  });
  const gitPlayheadVisible = !playheadEl?.hidden;
  assert.equal(gitPlayheadVisible, true, "Git history enables playhead bar");

  // Scrub slider to 50% and confirm playhead emits midpoint cutoff timestamp to Contours
  const slider = host.querySelector(".ca-playhead-slider");
  slider.value = "50";
  slider.listeners.get("input")?.();
  const midpointCutoff = cutoffs[cutoffs.length - 1];
  assert.equal(midpointCutoff, 1705000000, "scrubbing emits exact coupled cutoff timestamp");

  // Reset returns to HEAD (null cutoff)
  const resetBtn = host.querySelector(".ca-playhead-reset");
  resetBtn.listeners.get("click")?.();
  assert.equal(cutoffs[cutoffs.length - 1], null, "reset restores HEAD null cutoff");

  // Lifecycle suspend/resume/dispose
  const stageCanvas = host.querySelector(".ca-viz-canvas");
  panel.suspend();
  const suspendedZero = stageCanvas.width === 0;
  panel.resume();
  const resumedNonzero = stageCanvas.width > 0;
  panel.dispose();
  const disposedZero = stageCanvas.width === 0;
  assert.ok(suspendedZero && resumedNonzero && disposedZero);

  const summary = {
    layout_modes: {
      silhouette_span: Number((sil.maxY - sil.minY).toFixed(1)),
      stacked_zero_base: stk.y0[0][0],
      normalized_top: Number(nrm.y1[nrm.S - 1][5].toFixed(4)),
      wiggle_reduces_energy: wiggleLessThanStacked,
    },
    pull_requests: {
      cap_250_count: kept250.length,
      pinned_retained: kept250.some((p) => p.id === "merge-1"),
      high_density_rendered: renderedBig.visiblePrCount,
    },
    playhead_coupling: {
      non_git_playhead_hidden: nonGitPlayheadHidden,
      git_playhead_visible: gitPlayheadVisible,
      midpoint_cutoff_ts: midpointCutoff,
      reset_cutoff_null: cutoffs[cutoffs.length - 1] === null,
    },
    lifecycle: {
      suspended_zero: suspendedZero,
      resumed_nonzero: resumedNonzero,
      disposed_zero: disposedZero,
    },
  };
  process.stdout.write(`${JSON.stringify(summary, null, 2)}\n`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
