// Browserless session testing the production Complexity Contours engine and panel:
// KDE contours, 3 Y-axis modes, measured-SLOC honesty, 3-way spatial classifier,
// 4-tier hit priority, official family color parity, playhead ghosting, and lifecycle.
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
    fillText: [],
    arc: 0,
    quadraticCurveTo: 0,
    lineDashCount: 0,
  };
  return {
    calls,
    ctx: {
      globalAlpha: 1,
      fillStyle: "",
      strokeStyle: "",
      lineWidth: 1,
      lineCap: "butt",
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
      quadraticCurveTo() {
        calls.quadraticCurveTo += 1;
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
      setLineDash(arr) {
        if (Array.isArray(arr) && arr.length > 0) {
          calls.lineDashCount += 1;
        }
      },
      translate() {},
      rotate() {},
      scale() {},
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
    this.clientWidth = 680;
    this.clientHeight = 480;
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

async function main() {
  const engine = await import(
    pathToFileURL(path.join(pluginDir, "complexity-contours-engine.js")).href
  );
  const panelMod = await import(
    pathToFileURL(path.join(pluginDir, "complexity-contours-panel.js")).href
  );
  const vizCanvas = await import(pathToFileURL(path.join(pluginDir, "viz-canvas.js")).href);

  // 1. Verify recorded graph + synthetic multi-role / unmeasured / cycle / constellation fixture
  const syntheticGraph = structuredClone(recordedGraph.graph_exclude);
  // Add an unmeasured file, a test file, a wrapper, and a wide constellation annotation.
  syntheticGraph.files.push(
    {
      path: "src/unmeasured.py",
      served_path: "src/unmeasured.py",
      dir: "src",
      group: "src",
      language: "python",
      family: "python",
      distribution_key: "family:python",
      role: "authored-source",
      is_wrapper: false,
      is_monolith: false,
      code_lines: null,
      physical_lines: 42,
      symbol_count: 3,
      in_degree: 0,
      out_degree: 1,
      tangle_index: 0,
      blast_radius: 0,
      blast_radius_loc: 0,
      downstream_reach: 1,
      layer: 1,
      scc_id: null,
      time_s: 1700000000,
      age_s: 120,
    },
    {
      path: "tests/test_app.py",
      served_path: "tests/test_app.py",
      dir: "tests",
      group: "tests",
      language: "python",
      family: "python",
      distribution_key: "family:python",
      role: "test",
      is_wrapper: false,
      is_monolith: false,
      code_lines: 80,
      physical_lines: 95,
      symbol_count: 4,
      in_degree: 0,
      out_degree: 2,
      tangle_index: 0,
      blast_radius: 0,
      blast_radius_loc: 0,
      downstream_reach: 2,
      layer: 2,
      scc_id: null,
      time_s: 1700000000,
      age_s: 36000,
    },
    {
      path: "src/__init__.py",
      served_path: "src/__init__.py",
      dir: "src",
      group: "src",
      language: "python",
      family: "python",
      distribution_key: "family:python",
      role: "authored-source",
      is_wrapper: true,
      is_monolith: false,
      code_lines: 3,
      physical_lines: 3,
      symbol_count: 1,
      in_degree: 4,
      out_degree: 0,
      tangle_index: 0,
      blast_radius: 4,
      blast_radius_loc: 200,
      downstream_reach: 0,
      layer: 0,
      scc_id: null,
      time_s: 1700000000,
      age_s: 500000,
    },
  );
  const syntheticHistory = {
    git_available: true,
    file_churn: {
      "src/a.py": { commits: 18, born_ts: 1700000000, mod_ts: 1705000000 },
      "src/b.py": { commits: 12, born_ts: 1700000000, mod_ts: 1704000000 },
      "src/unmeasured.py": { commits: 5, born_ts: 1709000000, mod_ts: 1709500000 },
      "tests/test_app.py": { commits: 7, born_ts: 1701000000, mod_ts: 1705000000 },
      "src/__init__.py": { commits: 2, born_ts: 1700000000, mod_ts: 1701000000 },
    },
  };

  const theme = vizCanvas.readHostVizTheme(globalThis.document, metabrowser);
  const massLayout = engine.computeContoursLayout(
    syntheticGraph,
    syntheticHistory,
    { yAxis: "mass", roleScope: "authored", colorAxis: "filetype", showReviewLens: true },
    { w: 680, h: 480 },
  );
  // Measured-SLOC honesty: unmeasured.py MUST be omitted on Mass (LOC) axis
  assert.equal(massLayout.omittedUnmeasuredCount, 1);
  assert.equal(massLayout.ptByPath.has("src/unmeasured.py"), false);
  assert.ok(massLayout.kde.peak > 0, "KDE peak positive");
  assert.equal(massLayout.ptByPath.get("src/__init__.py")?.shape, "diamond");

  // Depth & Churn axes include unmeasured files cleanly
  const depthLayout = engine.computeContoursLayout(
    syntheticGraph,
    syntheticHistory,
    { yAxis: "depth", roleScope: "all", colorAxis: "role", showReviewLens: true },
    { w: 680, h: 480 },
  );
  assert.equal(depthLayout.omittedUnmeasuredCount, 0);
  assert.equal(depthLayout.ptByPath.has("src/unmeasured.py"), true);
  assert.equal(depthLayout.ptByPath.get("tests/test_app.py")?.shape, "square");

  const churnLayout = engine.computeContoursLayout(
    syntheticGraph,
    syntheticHistory,
    {
      yAxis: "churn",
      roleScope: "all",
      colorAxis: "coupling",
      showReviewLens: true,
      playheadCutoffTs: 1708000000,
    },
    { w: 680, h: 480 },
  );
  assert.equal(churnLayout.yAxis, "churn");
  const unmeasuredPt = churnLayout.ptByPath.get("src/unmeasured.py");
  assert.ok(unmeasuredPt && engine.isPostCutoffFile(unmeasuredPt.f, churnLayout.timeCutoffTs));

  // Non-Git fallback: requesting churn when git_available=false falls back to mass
  const nonGitFallback = engine.computeContoursLayout(
    syntheticGraph,
    recordedGraph.history,
    { yAxis: "churn", roleScope: "authored", colorAxis: "filetype", showReviewLens: true },
    { w: 680, h: 480 },
  );
  assert.equal(nonGitFallback.yAxis, "mass");

  // Official family color parity
  const pyPt = massLayout.ptByPath.get("src/a.py");
  assert.ok(pyPt);
  const pyHex = engine.resolveContourFileColor(pyPt.f, "filetype", theme, massLayout.idx);
  assert.equal(pyHex, theme.resolveFamilyHex("python"));

  // Base + overlay painting exercises contours, glyphs, constellations, sightlines, and arcs
  const baseMock = makeMockCtx();
  engine.paintContoursBase(baseMock.ctx, massLayout, theme);
  assert.ok(baseMock.calls.stroke > 5, "base contour and grid strokes painted");
  assert.ok(baseMock.calls.fill > 5, "base KDE and glyph fills painted");

  const overlayFileMock = makeMockCtx();
  engine.paintContoursOverlay(
    overlayFileMock.ctx,
    massLayout,
    { type: "file", file: pyPt.f },
    theme,
  );
  assert.ok(overlayFileMock.calls.quadraticCurveTo > 0, "hover dependency arcs drawn");

  const firstAnn = massLayout.annItems[0];
  assert.ok(firstAnn, "at least one spatial review annotation placed");
  const overlayAnnMock = makeMockCtx();
  engine.paintContoursOverlay(
    overlayAnnMock.ctx,
    massLayout,
    { hoveredAnnotationId: firstAnn.annotation.id, noteY: 120 },
    theme,
  );
  assert.ok(overlayAnnMock.calls.stroke > 0, "sightline and constellation strokes drawn");

  // Direct drawContourGlyph call for all 5 shapes
  const glyphMock = makeMockCtx();
  for (const shape of ["circle", "square", "diamond", "page", "triangle"]) {
    engine.drawContourGlyph(glyphMock.ctx, 7, 7, 4.4, shape, pyHex, theme, {});
  }
  assert.ok(glyphMock.calls.stroke >= 5);

  // 4-tier hit priority: cycle annotation badge beats nearby file glyph
  const badgeHit = engine.hitTestContours(massLayout, firstAnn.badgeX, firstAnn.badgeY);
  assert.equal(badgeHit?.type, "annotation");
  assert.equal(badgeHit?.annotation.id, firstAnn.annotation.id);

  const fileHit = engine.hitTestContours(massLayout, pyPt.x, pyPt.y);
  assert.ok(fileHit, "file glyph hit");

  // 2. Mount full panel controller and verify update, suspend/resume, and dispose
  const openedFiles = [];
  const openedCycles = [];
  const host = new Element("div");
  globalThis.document.body.append(host);
  const panel = panelMod.mountComplexityContoursPanel(host, {
    doc: globalThis.document,
    mb: {
      ...metabrowser,
      tooltip: { show() {}, hide() {} },
    },
    openFile(p) {
      openedFiles.push(p);
    },
    openCycleInspector(p) {
      openedCycles.push(p);
    },
  });

  // Loading invariant: while graphPending && !graph, hide the empty split/canvas (never draw
  // "No source files match...") and show a breathing box that upgrades in place to a tally.
  panel.update({
    path: "",
    graph: null,
    history: null,
    graphPending: true,
    graphProgress: null,
    graphError: null,
    activeLanguage: null,
    playheadCutoffTs: null,
  });
  const splitEl = host.querySelector(".ca-contours-split");
  const loadingSurface = host.querySelector(".ca-contours-loading-surface");
  const stageCanvas = host.querySelectorAll(".ca-viz-canvas")[0];
  assert.equal(splitEl.hidden, true, "contours split hidden while graphPending && !graph");
  assert.equal(
    loadingSurface.hidden,
    true,
    "Tier 1 relies on SDK breathing block without stacking a second placeholder",
  );
  assert.equal(
    stageCanvas._ctxBundle.calls.fillText.some((t) => /No source files match/i.test(t)),
    false,
    "never paints misleading empty-state text while loading",
  );
  const noteEl = host.querySelector(".ca-contours-note");
  const noteWrap = noteEl?.querySelector(".mb-delayed-loading");
  assert.ok(noteWrap, "Tier 1 progress wrapper mounted");
  assert.equal(noteWrap.classes.has("mb-loading-block"), true, "Tier 1 renders a breathing box");

  panel.setProgress({
    count: 50,
    total: 200,
    unit: "file",
    verb: "graphed",
    showUnit: true,
  });
  assert.equal(noteWrap.textContent, "50 of 200 files graphed", "upgrades in place to Tier 2");
  assert.equal(loadingSurface.hidden, false, "breathing stage surface shown beneath Tier 2 tally");
  assert.equal(splitEl.hidden, true, "split stays hidden until graph data arrives");

  panel.update({
    path: "",
    graph: syntheticGraph,
    history: syntheticHistory,
    graphPending: false,
    graphError: null,
    activeLanguage: null,
    playheadCutoffTs: null,
  });
  assert.equal(splitEl.hidden, false, "contours split revealed once graph arrives");
  assert.equal(loadingSurface.hidden, true, "loading surface cleared once graph arrives");
  const noteCards = host.querySelectorAll(".ca-margin-note");
  assert.ok(noteCards.length >= 1, "Spatial Review Notes rendered");
  panel.suspend();
  assert.equal(stageCanvas.width, 0, "suspend releases canvas backing store");
  const suspendedZero = stageCanvas.width === 0;
  panel.resume();
  const resumedNonzero = stageCanvas.width > 0;
  assert.ok(resumedNonzero, "resume repaints canvas");
  panel.dispose();
  const disposedZero = stageCanvas.width === 0;
  assert.ok(disposedZero, "dispose releases canvas backing store");

  const summary = {
    y_axes: {
      mass_plotted: massLayout.pts.length,
      mass_omitted_unmeasured: massLayout.omittedUnmeasuredCount,
      depth_plotted: depthLayout.pts.length,
      churn_plotted: churnLayout.pts.length,
      non_git_churn_fallback: nonGitFallback.yAxis,
    },
    annotations: {
      count: massLayout.annItems.length,
      first_kind: firstAnn.kind,
      first_is_cycle: firstAnn.isCycleAnnotation,
      badge_hit_type: badgeHit?.type,
      note_cards_rendered: noteCards.length,
    },
    color_parity: {
      python_matches_registry: pyHex === theme.resolveFamilyHex("python"),
    },
    lifecycle: {
      suspended_zero: suspendedZero,
      resumed_nonzero: resumedNonzero,
      disposed_zero: disposedZero,
      opened_files: openedFiles.length,
      opened_cycles: openedCycles.length,
    },
  };
  process.stdout.write(`${JSON.stringify(summary, null, 2)}\n`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
