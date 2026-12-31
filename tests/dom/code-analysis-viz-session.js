// Browserless session: Complexity & Coupling Terrain layout/KDE/hit-test,
// Bow-Tie Dependency Well layout/collision-relaxation/BFS impact trace/hit-test,
// zero-edge and non-graph fallbacks, and 2-stage Canvas2D plate-host suspend/resume.
//
// Runs production `terrain-layout.js`, `bowtie-layout.js`, `plate-host.js`, and
// `viz-stage.js` against recorded route answers in `tests/fixtures/code-analysis-responses.json`.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./pulls-test-dom.js");

const repoRoot = path.resolve(__dirname, "../..");
const pluginDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/code_analysis");
const recording = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/code-analysis-responses.json"), "utf8"),
);

/** Minimal recording CanvasRenderingContext2D stand-in for browserless paint checks. */
function makeMockCtx() {
  let ops = 0;
  const noop = () => {
    ops += 1;
  };
  return {
    get ops() {
      return ops;
    },
    save: noop,
    restore: noop,
    beginPath: noop,
    closePath: noop,
    moveTo: noop,
    lineTo: noop,
    quadraticCurveTo: noop,
    arc: noop,
    rect: noop,
    clip: noop,
    fill: noop,
    stroke: noop,
    fillRect: noop,
    strokeRect: noop,
    clearRect: noop,
    drawImage: noop,
    fillText: noop,
    setLineDash: noop,
    setTransform: noop,
    translate: noop,
    rotate: noop,
  };
}

class FakeCanvasElement extends FakeElement {
  constructor() {
    super("canvas");
    this.width = 0;
    this.height = 0;
    this._ctx = makeMockCtx();
  }
  getContext() {
    return this._ctx;
  }
  removeEventListener(type, listener) {
    if (this.listeners.get(type) === listener) {
      this.listeners.delete(type);
    }
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: 760, height: 380 };
  }
}

globalThis.document = {
  body: new FakeElement("body"),
  documentElement: { getAttribute: () => "light" },
  defaultView: { devicePixelRatio: 2 },
  createElement: (tag) => (tag === "canvas" ? new FakeCanvasElement() : new FakeElement(tag)),
};

async function main() {
  const model = await import(pathToFileURL(path.join(pluginDir, "code-analysis-model.js")).href);
  const terrain = await import(pathToFileURL(path.join(pluginDir, "terrain-layout.js")).href);
  const bowtie = await import(pathToFileURL(path.join(pluginDir, "bowtie-layout.js")).href);
  const karyo = await import(pathToFileURL(path.join(pluginDir, "karyotype-layout.js")).href);
  const hostMod = await import(pathToFileURL(path.join(pluginDir, "plate-host.js")).href);
  const vizStage = await import(pathToFileURL(path.join(pluginDir, "viz-stage.js")).href);
  const esc = (s) =>
    String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const dims = { w: 760, h: 380 };
  const state = model.createInitialState();
  const palette = hostMod.readPlatePalette(new FakeElement("div"), globalThis.document, {
    fileTypes: {
      distributionColor: (k) => ({
        key: k,
        light: "oklch(55% 0.14 240)",
        dark: "oklch(72% 0.14 240)",
      }),
    },
  });

  // 1. Complexity & Coupling Terrain layout, gutter containment, KDE grid, hit-test, and filtering.
  const tLayout = terrain.computeTerrainLayout(
    recording.report_exclude,
    recording.graph_exclude,
    state,
    dims,
  );
  assert.equal(tLayout.xMode, "coupling");
  assert.ok(tLayout.points.length >= 5, "terrain plots all recorded files");
  assert.equal(tLayout.kdeGrid.length, 44 * 28);
  assert.ok(tLayout.kdePeak > 0, "KDE peak must be positive");
  for (const pt of tLayout.points) {
    assert.ok(pt.x >= tLayout.padL && pt.x <= tLayout.padL + tLayout.plotW, "point X in plot");
    assert.ok(
      pt.y >= tLayout.padT + tLayout.topGutter &&
        pt.y <= tLayout.padT + tLayout.plotH - tLayout.botGutter,
      "point Y inside gutters so quadrant labels never collide",
    );
  }
  const firstTerrainPt = tLayout.points[0];
  const tHit = terrain.hitTestTerrain(tLayout, firstTerrainPt.x, firstTerrainPt.y);
  assert.equal(tHit?.servedPath, firstTerrainPt.file.servedPath);
  assert.equal(terrain.hitTestTerrain(tLayout, 2, 2), null);
  const tTip = terrain.terrainTooltipHtml(tHit, esc);
  assert.ok(tTip.includes(firstTerrainPt.file.path), "terrain tooltip names hovered file");

  // Language filter dims non-matching files without losing layout.
  const filteredState = model.withLanguageFilter(state, "python");
  const tFiltered = terrain.computeTerrainLayout(
    recording.report_exclude,
    recording.graph_exclude,
    filteredState,
    dims,
  );
  assert.ok(tFiltered.matchedCount < tFiltered.totalCount, "python filter narrows matched points");

  // Non-graph folder fallback switches cleanly to comment share axis.
  const tNoGraph = terrain.computeTerrainLayout(recording.report_exclude, null, state, dims);
  assert.equal(tNoGraph.xMode, "comments");

  // Paint terrain base & overlay cleanly.
  const tCtx = makeMockCtx();
  terrain.paintTerrainBase(tCtx, tLayout, palette);
  terrain.paintTerrainOverlay(tCtx, tLayout, tHit, palette);
  assert.ok(tCtx.ops > 20);

  // 2. Bow-Tie Dependency Well layout, Cycle Ring, collision relaxation, and BFS blast-radius trace.
  const bLayout = bowtie.computeBowtieLayout(recording.graph_exclude, state, { w: 760, h: 400 });
  assert.equal(bLayout.hasInternalEdges, true);
  assert.equal(bLayout.hasCycleRing, true, "recorded graph cycle places nodes on Cycle Ring");
  assert.equal(bLayout.counts.cycle, 2);

  // Verify zero overlap inside each wing.
  for (const wingName of ["west", "east"]) {
    const wingNodes = bLayout.nodes.filter((n) => n.wing === wingName);
    for (let i = 0; i < wingNodes.length; i += 1) {
      for (let j = i + 1; j < wingNodes.length; j += 1) {
        const dist = Math.hypot(wingNodes[i].x - wingNodes[j].x, wingNodes[i].y - wingNodes[j].y);
        assert.ok(
          dist >= wingNodes[i].r + wingNodes[j].r - 0.5,
          `${wingName} wing nodes must not overlap`,
        );
      }
    }
  }

  // Hit-test and BFS impact trace from a bedrock file and an entry file.
  const bedrockNode = bLayout.nodes.find((n) => n.wing === "east") ?? bLayout.nodes[0];
  const bHit = bowtie.hitTestBowtie(bLayout, bedrockNode.x, bedrockNode.y);
  assert.equal(bHit?.servedPath, bedrockNode.file.servedPath);
  const bTip = bowtie.bowtieTooltipHtml(bHit, esc);
  assert.ok(bTip.includes(bedrockNode.file.path), "bowtie tooltip names hovered file");
  const impactFromBedrock = bowtie.traceBowtieImpact(bLayout, bedrockNode.file.path);
  assert.ok(impactFromBedrock.upstreamHops.size > 0, "bedrock node has upstream blast radius");

  const entryNode = bLayout.nodes.find((n) => n.wing === "west");
  const impactFromEntry = entryNode ? bowtie.traceBowtieImpact(bLayout, entryNode.file.path) : null;
  if (impactFromEntry) {
    assert.ok(impactFromEntry.downstreamHops.size > 0, "entry node has downstream reach");
  }

  // Paint bowtie base, overlay, and zero-edge fallback cleanly.
  const bCtx = makeMockCtx();
  bowtie.paintBowtieBase(bCtx, bLayout, palette);
  bowtie.paintBowtieOverlay(bCtx, bLayout, bHit, palette);
  assert.ok(bCtx.ops > 20);

  const emptyBowtie = bowtie.computeBowtieLayout({ files: [], edges: [] }, state, {
    w: 760,
    h: 400,
  });
  assert.equal(emptyBowtie.hasInternalEdges, false);
  const emptyCtx = makeMockCtx();
  const emptyText = [];
  emptyCtx.fillText = (text) => emptyText.push(text);
  bowtie.paintBowtieBase(emptyCtx, emptyBowtie, palette);
  assert.match(emptyText[0], /no graph-supported/i);
  const missingText = [];
  const missingCtx = makeMockCtx();
  missingCtx.fillText = (text) => missingText.push(text);
  bowtie.paintBowtieBase(missingCtx, bowtie.computeBowtieLayout(null, state, dims), palette);
  assert.notEqual(missingText[0], emptyText[0]);
  assert.match(missingText[0], /unavailable/i);

  // 2b. Codebase Karyotype & Symbol Micro-Locus Browser (#Lstart-Lend navigation target).
  const kLayout = karyo.computeKaryotypeLayout(
    recording.report_exclude,
    recording.graph_exclude,
    state,
    { w: 760, h: 440 },
  );
  assert.ok(kLayout.tracks.length >= 1, "karyotype produces subdirectory tracks");
  assert.ok(kLayout.bands.length >= 5, "karyotype places file loci bands");
  assert.ok(kLayout.defaultBlocks.length >= 1, "default micro-locus strip has symbol blocks");

  const firstBand = kLayout.bands[0];
  const kBandHit = karyo.hitTestKaryotype(kLayout, firstBand.cx, firstBand.cy);
  assert.equal(kBandHit?.type, "file");
  assert.equal(kBandHit?.servedPath, firstBand.file.servedPath);
  assert.ok(karyo.karyotypeTooltipHtml(kBandHit, esc).includes(firstBand.file.path));

  const firstBlock = kLayout.defaultBlocks[0];
  const kSymHit = karyo.hitTestKaryotype(
    kLayout,
    firstBlock.x + firstBlock.w * 0.5,
    firstBlock.y + firstBlock.h * 0.5,
  );
  assert.equal(kSymHit?.type, "symbol");
  assert.equal(kSymHit?.line, firstBlock.symbol.startLine);
  assert.equal(kSymHit?.endLine, firstBlock.symbol.endLine);
  assert.ok(karyo.karyotypeTooltipHtml(kSymHit, esc).includes(firstBlock.symbol.name));

  const kCtx = makeMockCtx();
  karyo.paintKaryotypeBase(kCtx, kLayout, palette);
  karyo.paintKaryotypeOverlay(kCtx, kLayout, kSymHit, palette);
  assert.ok(kCtx.ops > 20);

  // Non-graph karyotype fallback still shows file loci without crashing.
  const kNoGraph = karyo.computeKaryotypeLayout(recording.report_exclude, null, state, {
    w: 760,
    h: 440,
  });
  assert.ok(kNoGraph.tracks.length >= 1);
  assert.equal(kNoGraph.defaultBlocks.length, 0);
  const kNoGraphCtx = makeMockCtx();
  karyo.paintKaryotypeBase(kNoGraphCtx, kNoGraph, palette);
  assert.ok(kNoGraphCtx.ops > 5);

  // 3. 2-stage plate host + viz-stage bridge suspend/resume/dispose lifecycle.
  const bridgeHost = new FakeElement("section");
  const vizOpened = [];
  const bridge = vizStage.createCodeAnalysisVizBridge({
    fileTypes: {
      distributionColor: (k) => ({
        key: k,
        light: "oklch(55% 0.14 240)",
        dark: "oklch(72% 0.14 240)",
      }),
    },
    filterControls: { groupHtml: () => "" },
    tooltip: { hide() {}, show() {} },
    escapeHtml: esc,
  });
  const vizHandle = bridge.mount(bridgeHost, {
    onOpenPath: (p, opts) => vizOpened.push({ p, opts }),
    onFilterLanguage() {},
    onSelectVizMode() {},
  });
  const stageViewport = bridgeHost.childNodes.find((n) => n.classes?.has("ca-plate-viewport"));
  stageViewport.getBoundingClientRect = () => ({ left: 0, top: 0, width: 760, height: 360 });
  vizHandle.update({ report: recording.report_exclude, graph: recording.graph_exclude, state });
  const activeSnap = hostMod.inspectCodeAnalysisPlate(stageViewport);
  assert.equal(activeSnap.plateId, "terrain");
  assert.equal(activeSnap.backingWidth, 1520, "DPR=2 backing width");
  assert.equal(activeSnap.offscreenWidth, 1520, "DPR=2 offscreen width");

  // 4. The named keyboard list uses the same line spans and served paths as the canvas.
  const details = bridgeHost.childNodes.find((n) => n.classes?.has("ca-source-browser"));
  const [summary, fileLabel, targetLabel, open] = details.childNodes;
  const file = fileLabel.firstElementChild;
  const target = targetLabel.firstElementChild;
  const key = (key, modifier) => {
    let prevented = false;
    let stopped = false;
    details.listeners.get("keydown")({
      target,
      key,
      ...(modifier ? { [modifier]: true } : {}),
      stopPropagation() {
        stopped = true;
      },
      preventDefault() {
        prevented = true;
      },
    });
    assert.equal(prevented, !modifier);
    assert.equal(stopped, !modifier);
  };
  assert.equal(file.childNodes.length, 0, "no file options until the disclosure opens");
  assert.equal(fileLabel.textContent, "Source file");
  assert.equal(targetLabel.textContent, "Symbols and dependencies");
  assert.ok(target.size > 1);
  details.open = true;
  details.listeners.get("toggle")();
  file.value = "src/core.py";
  file.listeners.get("change")();
  target.focus();
  target.value = target.childNodes.find((n) => n.textContent === "method run, lines 15–40").value;
  for (const modifier of ["altKey", "ctrlKey", "metaKey"]) {
    key("Enter", modifier);
    key("Escape", modifier);
    assert.equal(details.open, true);
    assert.equal(vizOpened.length, 0);
  }
  key("Enter");
  assert.deepEqual(vizOpened.at(-1), { p: "src/core.py", opts: { line: 15, endLine: 40 } });

  vizHandle.suspend();
  globalThis.document.activeElement = globalThis.document.body;
  const suspendedSnap = hostMod.inspectCodeAnalysisPlate(stageViewport);
  assert.equal(suspendedSnap.backingWidth, 0, "suspend releases main canvas backing store");
  assert.equal(suspendedSnap.offscreenWidth, 0, "suspend releases offscreen backing store");

  vizHandle.resume();
  assert.equal(globalThis.document.activeElement, target);
  const resumedSnap = hostMod.inspectCodeAnalysisPlate(stageViewport);
  assert.equal(resumedSnap.backingWidth, 1520, "resume restores DPR backing store");

  vizHandle.update({
    report: recording.report_exclude,
    graph: recording.graph_exclude,
    state: model.withControl(state, { vizMode: "bowtie" }),
  });
  assert.equal(hostMod.inspectCodeAnalysisPlate(stageViewport).plateId, "bowtie");
  assert.equal(file.value, "src/core.py");
  assert.equal(
    target.value,
    target.childNodes.find((n) => n.textContent.startsWith("method run")).value,
  );
  target.value = target.childNodes.find((n) => n.textContent === "Depends on src/util.py").value;
  key("Enter");
  assert.deepEqual(vizOpened.at(-1), { p: "src/util.py", opts: { source: true } });
  target.value = target.childNodes.find((n) => n.textContent === "Used by src/app.py").value;
  open.listeners.get("click")();
  assert.deepEqual(vizOpened.at(-1), { p: "src/app.py", opts: { source: true } });
  key("Escape");
  assert.equal(details.open, false);
  assert.equal(globalThis.document.activeElement, summary);
  details.listeners.get("toggle")();
  assert.equal(target.childNodes.length, 0);

  vizHandle.update({
    report: recording.report_exclude,
    graph: recording.graph_exclude,
    state: model.withControl(state, { vizMode: "karyotype" }),
  });
  assert.equal(hostMod.inspectCodeAnalysisPlate(stageViewport).plateId, "karyotype");

  // A failed graph still leaves report loci on the canvas. Every one is keyboard
  // reachable both with the full file report and with the largest-files fallback.
  for (const report of [
    recording.report_exclude,
    { files: [{ path: "guide.md", served_path: "docs/guide.md" }] },
  ]) {
    vizHandle.update({
      report,
      graph: null,
      state: model.withControl(state, { vizMode: "karyotype" }),
    });
    assert.equal(details.hidden, false);
    details.open = true;
    details.listeners.get("toggle")();
    const bands = hostMod.inspectCodeAnalysisPlate(stageViewport).layout.bands;
    assert.ok(bands.length);
    assert.deepEqual(
      file.childNodes.map((n) => n.value),
      bands.map((b) => b.file.path).sort(),
    );
    target.focus();
    key("Enter");
    assert.deepEqual(vizOpened.at(-1), {
      p: bands.find((b) => b.file.path === file.value).file.servedPath,
      opts: { source: true },
    });
    vizHandle.suspend();
    globalThis.document.activeElement = globalThis.document.body;
    vizHandle.resume();
    assert.equal(globalThis.document.activeElement, target);
  }

  const priorOpens = vizOpened.length;
  vizHandle.update({ report: null, graph: null, state });
  assert.equal(details.hidden, true);
  key("Enter");
  assert.equal(vizOpened.length, priorOpens, "clearing the population retires all jump targets");
  assert.equal(hostMod.inspectCodeAnalysisPlate(stageViewport).layout, null);
  assert.equal(hostMod.inspectCodeAnalysisPlate(stageViewport).backingWidth, 0);
  vizHandle.dispose();
  assert.equal(details.parentNode, null);
  assert.equal(hostMod.inspectCodeAnalysisPlate(stageViewport), null);

  console.log(
    JSON.stringify(
      {
        terrain: {
          x_mode: tLayout.xMode,
          fallback_x_mode: tNoGraph.xMode,
          total_points: tLayout.totalCount,
          python_filtered_points: tFiltered.matchedCount,
          first_hit: tHit.servedPath,
        },
        bowtie: {
          empty: emptyText[0],
          unavailable: missingText[0],
          counts: bLayout.counts,
          has_cycle_ring: bLayout.hasCycleRing,
          bedrock_file: bedrockNode.file.path,
          bedrock_upstream_blast: [...impactFromBedrock.upstreamHops.keys()].sort(),
          entry_file: entryNode?.file.path ?? null,
          entry_downstream_reach: impactFromEntry
            ? [...impactFromEntry.downstreamHops.keys()].sort()
            : [],
        },
        karyotype: {
          tracks: kLayout.tracks.length,
          bands: kLayout.bands.length,
          default_file: kLayout.defaultFile?.path ?? null,
          default_symbols: kLayout.defaultBlocks.length,
          symbol_hit: {
            served_path: kSymHit.servedPath,
            name: kSymHit.symbol.name,
            fragment:
              kSymHit.endLine > kSymHit.line
                ? `L${kSymHit.line}-L${kSymHit.endLine}`
                : `L${kSymHit.line}`,
          },
          non_graph_tracks: kNoGraph.tracks.length,
        },
        keyboard_source: vizOpened,
        plate_host: {
          active_backing: [activeSnap.backingWidth, activeSnap.backingHeight],
          suspended_backing: [suspendedSnap.backingWidth, suspendedSnap.backingHeight],
          resumed_backing: [resumedSnap.backingWidth, resumedSnap.backingHeight],
        },
      },
      null,
      2,
    ),
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
