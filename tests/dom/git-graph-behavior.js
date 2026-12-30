// Behavioral checks for the commit-graph swimlane layout and renderer.
//
// The layout is a pure function of commit ids and parent ids, so it is
// tested against hand-written histories rather than a real repository:
// the topologies that matter (octopus merges, a branch that ends
// mid-page, a page boundary) are tedious to construct with git and
// trivial to write here.
//
// Assertions are on lane assignment rather than incidental pixels. The
// one geometry contract pinned below is that every vertex has the same
// outer radius; changing that would reintroduce visual weight that is
// unrelated to the lane topology.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");

// Minimal SVG-capable document. renderCommitGraph only ever creates
// namespaced elements, sets attributes and inline styles, and appends —
// so this is the whole surface it touches.
class FakeSvgElement {
  constructor(tagName) {
    this.tagName = tagName;
    this.attributes = new Map();
    this.children = [];
    this.style = {};
    this.classNames = new Set();
    this.classList = {
      add: (...names) => {
        for (const name of names) {
          this.classNames.add(name);
        }
      },
    };
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  append(...nodes) {
    this.children.push(...nodes);
  }
}

const sandbox = {};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
sandbox.document = {
  createElementNS: (_ns, tagName) => new FakeSvgElement(tagName),
};
vm.createContext(sandbox);

const source = fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/git-graph.js"), "utf-8");
vm.runInContext(source, sandbox, { filename: "git-graph.js" });

const graph = sandbox.MetabrowserGitGraph;
const failures = [];

function assertEqual(label, actual, expected) {
  const a = JSON.stringify(actual);
  const b = JSON.stringify(expected);
  if (a !== b) {
    failures.push(`${label}: expected ${b} got ${a}`);
  }
}

function assertTrue(label, value) {
  if (!value) {
    failures.push(`${label}: expected true`);
  }
}

// Commit ids are full object ids on the wire; here they are short readable
// labels, since the layout only ever compares them for equality.
function commit(id, parents, refs) {
  const result = { id, parent_ids: parents };
  if (refs) {
    result.refs = refs;
  }
  return result;
}

function laneIds(lanes) {
  return lanes.map((lane) => lane.id);
}

function countTags(svg, tagName) {
  return svg.children.filter((child) => child.tagName === tagName).length;
}

// ── Linear history ───────────────────────────────────────────

{
  // c -> b -> a. One lane, carried the whole way down.
  const commits = [commit("c", ["b"]), commit("b", ["a"]), commit("a", [])];
  const { rows, trailingSwimlanes } = graph.computeSwimlanes(commits);

  assertEqual("linear: row count", rows.length, 3);
  assertEqual("linear: first row has no input lanes", laneIds(rows[0].inputSwimlanes), []);
  assertEqual("linear: first row outputs its parent", laneIds(rows[0].outputSwimlanes), ["b"]);
  assertEqual("linear: second row inherits", laneIds(rows[1].inputSwimlanes), ["b"]);
  assertEqual("linear: second row outputs", laneIds(rows[1].outputSwimlanes), ["a"]);
  // The root commit has no parent, so its lane closes rather than
  // continuing into nothing.
  assertEqual("linear: root closes the lane", laneIds(rows[2].outputSwimlanes), []);
  assertEqual("linear: trailing lanes empty", laneIds(trailingSwimlanes), []);

  assertEqual("linear: every commit sits on lane 0", rows.map(graph.commitLaneIndex), [0, 0, 0]);
}

// ── Merge ────────────────────────────────────────────────────

{
  //   m (merge of b and c)
  //   ├─ b
  //   └─ c
  //      a
  const commits = [
    commit("m", ["b", "c"]),
    commit("b", ["a"]),
    commit("c", ["a"]),
    commit("a", []),
  ];
  const { rows } = graph.computeSwimlanes(commits);

  // The merge opens a second lane: first parent keeps the merge's lane,
  // the second parent gets a new one beside it.
  assertEqual("merge: opens a second lane", laneIds(rows[0].outputSwimlanes), ["b", "c"]);
  assertEqual("merge: b row keeps both lanes in", laneIds(rows[1].inputSwimlanes), ["b", "c"]);
  assertEqual("merge: b resolves to a", laneIds(rows[1].outputSwimlanes), ["a", "c"]);
  assertEqual("merge: c row inputs", laneIds(rows[2].inputSwimlanes), ["a", "c"]);
  // Both lanes now lead to `a`. They are *not* collapsed here: the
  // convergence is drawn on the row that owns `a`, one row further down,
  // which is what makes the two strands visibly meet at the commit
  // rather than merging into empty space above it.
  assertEqual("merge: both lanes lead to a", laneIds(rows[2].outputSwimlanes), ["a", "a"]);
  assertEqual("merge: c sits on lane 1", graph.commitLaneIndex(rows[2]), 1);
  assertEqual("merge: a collapses both lanes", laneIds(rows[3].outputSwimlanes), []);
  assertEqual("merge: a sits on lane 0", graph.commitLaneIndex(rows[3]), 0);

  // The two merge lanes must be visually distinguishable, or a merge
  // reads as a single strand.
  const [first, second] = rows[0].outputSwimlanes;
  assertTrue("merge: lanes take different colors", first.color !== second.color);
}

// ── Octopus merge ────────────────────────────────────────────

{
  const commits = [
    commit("o", ["p1", "p2", "p3"]),
    commit("p1", []),
    commit("p2", []),
    commit("p3", []),
  ];
  const { rows } = graph.computeSwimlanes(commits);

  assertEqual("octopus: one lane per parent", laneIds(rows[0].outputSwimlanes), ["p1", "p2", "p3"]);
  const colors = new Set(rows[0].outputSwimlanes.map((lane) => lane.color));
  assertEqual("octopus: three distinct lane colors", colors.size, 3);
}

// ── A branch that ends mid-page ──────────────────────────────

{
  //  tip      (on the main lane)
  //  side     (a branch tip nothing else references)
  //  base
  const commits = [commit("tip", ["base"]), commit("side", ["base"]), commit("base", [])];
  const { rows } = graph.computeSwimlanes(commits);

  assertEqual("mid-page branch: tip outputs base", laneIds(rows[0].outputSwimlanes), ["base"]);
  // `side` is not in the incoming lanes, so it takes a lane past the end
  // rather than displacing the lane already leading to `base`.
  assertEqual("mid-page branch: side takes a new lane", graph.commitLaneIndex(rows[1]), 1);
  assertEqual("mid-page branch: both lanes lead to base", laneIds(rows[1].outputSwimlanes), [
    "base",
    "base",
  ]);
  assertEqual("mid-page branch: base collapses them", laneIds(rows[2].outputSwimlanes), []);
}

// ── A root commit reached while another lane is in flight ────

{
  //  m        merge of two unrelated histories
  //  a1
  //  a0       root of the first history — b1's lane is still in flight
  //  b1
  //  b0       root of the second
  //
  // Upstream emits no output lanes at all for a root commit, which drops
  // every unrelated lane with it. A single-root repository puts its root
  // last, where nothing is in flight, so the bug stays invisible there.
  const commits = [
    commit("m", ["a1", "b1"]),
    commit("a1", ["a0"]),
    commit("a0", []),
    commit("b1", ["b0"]),
    commit("b0", []),
  ];
  const { rows } = graph.computeSwimlanes(commits);

  assertEqual("multi-root: merge opens both lanes", laneIds(rows[0].outputSwimlanes), ["a1", "b1"]);
  assertEqual("multi-root: first root keeps the sibling lane", laneIds(rows[2].outputSwimlanes), [
    "b1",
  ]);
  // The surviving lane is what draws b1 as a continuation rather than as
  // a disconnected tip floating below the graph.
  assertEqual("multi-root: sibling stays connected", laneIds(rows[3].inputSwimlanes), ["b1"]);
  assertEqual("multi-root: sibling keeps its column", graph.commitLaneIndex(rows[3]), 0);
  assertEqual("multi-root: last root collapses", laneIds(rows[4].outputSwimlanes), []);
}

// ── Page boundary continuity ─────────────────────────────────

{
  const all = [commit("m", ["b", "c"]), commit("b", ["a"]), commit("c", ["a"]), commit("a", [])];
  const whole = graph.computeSwimlanes(all).rows;

  // Split at an index where two lanes are in flight — the case that
  // actually breaks if continuity is not threaded through.
  const firstPage = graph.computeSwimlanes(all.slice(0, 2));
  const secondPage = graph.computeSwimlanes(all.slice(2), {
    priorSwimlanes: firstPage.trailingSwimlanes,
    colorIndex: firstPage.colorIndex,
  });

  const paged = [...firstPage.rows, ...secondPage.rows];
  assertEqual("paging: same row count", paged.length, whole.length);
  for (let i = 0; i < whole.length; i += 1) {
    assertEqual(
      `paging: row ${i} input lanes`,
      laneIds(paged[i].inputSwimlanes),
      laneIds(whole[i].inputSwimlanes),
    );
    assertEqual(
      `paging: row ${i} output lanes`,
      laneIds(paged[i].outputSwimlanes),
      laneIds(whole[i].outputSwimlanes),
    );
    // Colors have to match too: restarting the palette cursor at a page
    // boundary would recolor lanes mid-scroll.
    assertEqual(
      `paging: row ${i} lane colors`,
      paged[i].outputSwimlanes.map((lane) => lane.color),
      whole[i].outputSwimlanes.map((lane) => lane.color),
    );
  }
}

// ── Ref colors ───────────────────────────────────────────────

{
  const commits = [
    commit("m", ["b", "c"]),
    commit("b", ["a"]),
    commit("c", ["a"]),
    commit("a", []),
  ];
  const whole = graph.computeSwimlanes(commits);
  const windowed = graph.computeSwimlanes(commits, { rowStart: 1, rowEnd: 3 });
  assertEqual(
    "windowed layout: retains only requested row models",
    windowed.rows.map((row) => row.commit.id),
    ["b", "c"],
  );
  assertEqual(
    "windowed layout: retained rows keep exact input topology",
    windowed.rows.map((row) => laneIds(row.inputSwimlanes)),
    whole.rows.slice(1, 3).map((row) => laneIds(row.inputSwimlanes)),
  );
  assertEqual(
    "windowed layout: omitted rows still advance the page checkpoint",
    laneIds(windowed.trailingSwimlanes),
    laneIds(whole.trailingSwimlanes),
  );
  assertEqual(
    "windowed layout: omitted rows still advance the palette",
    windowed.colorIndex,
    whole.colorIndex,
  );
}

{
  const refColors = graph.buildRefColors("refs/heads/main");
  const commits = [
    commit("c", ["b"], [{ id: "refs/heads/main", name: "main", kind: "branch", is_head: true }]),
    commit("b", ["a"]),
    commit("a", []),
  ];
  const { rows } = graph.computeSwimlanes(commits, { refColors, headRevision: "c" });

  // The branch HEAD is on keeps one color for its whole length instead
  // of drawing a rotating palette color.
  assertEqual(
    "ref colors: head lane uses the head token",
    rows[0].outputSwimlanes[0].color,
    graph.HEAD_LANE_COLOR,
  );
  assertEqual("ref colors: head row is marked", rows[0].kind, "HEAD");
  assertEqual("ref colors: other rows are plain", rows[1].kind, "node");
}

// ── Renderer structure ───────────────────────────────────────

{
  const commits = [
    commit("m", ["b", "c"]),
    commit("b", ["a"]),
    commit("c", ["a"]),
    commit("a", []),
  ];
  const { rows } = graph.computeSwimlanes(commits, { headRevision: "m" });

  const headSvg = graph.renderCommitGraph(rows[0]);
  // Every vertex is the same solid dot: shape carries no state, so no
  // row state can change it. HEAD is distinguished by its lane colour.
  assertEqual("render: HEAD draws one solid dot", countTags(headSvg, "circle"), 1);
  assertEqual("render: row is one row tall", headSvg.style.height, "22px");
  assertTrue("render: svg is class-tagged", headSvg.classNames.has("git-graph-svg"));

  const mergeRows = graph.computeSwimlanes(commits).rows;
  const mergeSvg = graph.renderCommitGraph(mergeRows[0]);
  // A merge is the same dot as any other commit; the arcs converging on
  // it are what make it a merge.
  assertEqual("render: merge draws one solid dot", countTags(mergeSvg, "circle"), 1);
  // The merge fan-out is an arc; a merge drawn with only straight lines
  // would not read as a merge.
  const mergePaths = mergeSvg.children.filter((child) => child.tagName === "path");
  assertTrue(
    "render: merge draws an arc",
    mergePaths.some((p) => (p.getAttribute("d") ?? "").includes("A ")),
  );

  const plainSvg = graph.renderCommitGraph(mergeRows[1]);
  assertEqual("render: plain commit draws one circle", countTags(plainSvg, "circle"), 1);
  const outerRadii = [headSvg, mergeSvg, plainSvg].map((svg) =>
    svg.children.find((child) => child.tagName === "circle")?.getAttribute("r"),
  );
  assertEqual(
    "render: every vertex uses the same outer radius",
    outerRadii,
    outerRadii.map(() => `${graph.CIRCLE_RADIUS}`),
  );

  for (const [label, svg] of [
    ["HEAD", headSvg],
    ["merge", mergeSvg],
    ["plain", plainSvg],
  ]) {
    const dot = svg.children.find((child) => child.tagName === "circle");
    assertTrue(`render: ${label} vertex is filled`, Boolean(dot?.style?.fill));
  }

  const rootSvg = graph.renderCommitGraph(mergeRows[3]);
  // A root commit has no parent, so nothing is drawn below its node.
  const rootPaths = rootSvg.children.filter((child) => child.tagName === "path");
  assertTrue(
    "render: root commit draws no line below the node",
    rootPaths.every((p) => !(p.getAttribute("d") ?? "").includes("M 11 11 V 22")),
  );
}

// ── Gutter width ─────────────────────────────────────────────

{
  const commits = [commit("m", ["b", "c"]), commit("b", ["a"]), commit("c", ["a"])];
  const { rows } = graph.computeSwimlanes(commits);
  // Two lanes in flight plus the trailing margin lane.
  assertEqual("width: two lanes", graph.graphWidth(rows[1]), graph.SWIMLANE_WIDTH * 3);
  const single = graph.computeSwimlanes([commit("x", [])]);
  // A single-lane row still reserves a lane, so an empty gutter does not
  // collapse to zero width and shift the subject column.
  assertEqual(
    "width: minimum one lane",
    graph.graphWidth(single.rows[0]),
    graph.SWIMLANE_WIDTH * 2,
  );
}

// ── Compact merge height model & rendering (mb-aw7x) ─────────

{
  const plainMerge = commit("m1", ["p1", "p2"]);
  const refMerge = {
    ...commit("m2", ["p2", "p3"]),
    refs: [{ kind: "local_branch", name: "main", is_head: true }],
  };
  const ordinary = commit("p1", ["p2"]);
  const root = commit("p3", []);

  assertTrue("merge: detects 2-parent merge", graph.isMergeCommit(plainMerge));
  assertTrue("merge: rejects single-parent commit", !graph.isMergeCommit(ordinary));
  assertTrue("merge: rejects root commit", !graph.isMergeCommit(root));

  assertTrue(
    "compact: plain merge compacts when showMerges is false",
    graph.isCompactMergeCommit(plainMerge, false),
  );
  assertTrue(
    "compact: ref-bearing merge stays full height for ref chips",
    !graph.isCompactMergeCommit(refMerge, false),
  );
  assertTrue(
    "compact: plain merge expands when showMerges is true",
    !graph.isCompactMergeCommit(plainMerge, true),
  );

  // Spring-compressed height schedule: monotonically non-increasing from 8 px down to 7 px.
  const schedule = [1, 2, 3, 4, 5, 10].map((n) => graph.compactMergeRunHeight(n));
  assertEqual("compact: inverse-spring heights", schedule, [8, 7, 7, 7, 7, 7]);
  assertTrue(
    "compact: minimum height clears full CIRCLE_RADIUS dot without clipping",
    graph.COMPACT_MERGE_MIN_HEIGHT >= graph.CIRCLE_RADIUS * 2 + 1,
  );

  // Mixed sequence: ordinary, single merge, ordinary, 3 consecutive merges, ref merge, 4 merges.
  const mixed = [
    commit("a", ["b"]),
    commit("b", ["c", "x1"]),
    commit("c", ["d"]),
    commit("d", ["e", "x2"]),
    commit("e", ["f", "x3"]),
    commit("f", ["g", "x4"]),
    { ...commit("g", ["h", "x5"]), refs: [{ kind: "tag", name: "v1.0", is_head: false }] },
    commit("h", ["i", "x6"]),
    commit("i", ["j", "x7"]),
    commit("j", ["k", "x8"]),
    commit("k", ["l", "x9"]),
    commit("l", []),
  ];
  assertEqual(
    "compact: computeRowHeights compresses single and consecutive runs while keeping ref merges full",
    Array.from(graph.computeRowHeights(mixed, { showMerges: false })),
    [22, 8, 22, 7, 7, 7, 22, 7, 7, 7, 7, 22],
  );
  assertEqual(
    "compact: computeRowHeights with showMerges true returns uniform full height",
    Array.from(graph.computeRowHeights(mixed, { showMerges: true })),
    mixed.map(() => graph.SWIMLANE_HEIGHT),
  );
  // Cross-page boundary: 2 trailing compact merges on page 0 + 2 leading on page 1 -> run of 4 (7 px).
  const splitPage = [commit("m0", ["m1", "y0"]), commit("m1", ["c0", "y1"]), commit("c0", [])];
  assertEqual(
    "compact: cross-page leadingCompactRun gives uniform pitch",
    Array.from(graph.computeRowHeights(splitPage, { showMerges: false, leadingCompactRun: 2 })),
    [7, 7, 22],
  );
  assertEqual(
    "compact: cross-page trailingCompactRun gives uniform pitch",
    Array.from(
      graph.computeRowHeights([commit("c0", ["m0"]), commit("m0", ["m1", "y0"])], {
        showMerges: false,
        trailingCompactRun: 3,
      }),
    ),
    [22, 7],
  );

  // Compact SVG geometry: matches rowHeight, centers dot at rowHeight/2 with uniform CIRCLE_RADIUS, solid fill.
  const compactRows = graph.computeSwimlanes([plainMerge, ordinary, root]).rows;
  const compactSvg = graph.renderCommitGraph(compactRows[0], { rowHeight: 7, compact: true });
  const compactDot = compactSvg.children.find((child) => child.tagName === "circle");
  assertEqual("compact render: svg height matches rowHeight", compactSvg.style.height, "7px");
  assertEqual("compact render: dot cy is midline", compactDot?.getAttribute("cy"), "3.5");
  assertEqual(
    "compact render: dot keeps the same CIRCLE_RADIUS as regular commits",
    compactDot?.getAttribute("r"),
    `${graph.CIRCLE_RADIUS}`,
  );
  assertTrue("compact render: dot stays solid filled", Boolean(compactDot?.style?.fill));
}

// ── Smooth monotonic lane shifts without wiggles (mb-imoz) ───

{
  // Construct multi-branch histories where inner branches converge early, forcing outer
  // passing lanes to shift left by 1 lane (lane 2 -> 1) and by 2 lanes (lane 3 -> 1).
  const oneLaneShift = [
    commit("m1", ["m2", "b1"]),
    commit("m2", ["c1", "b2"]),
    commit("b1", ["c1"]),
    commit("c1", ["base"]),
    commit("b2", ["base"]),
    commit("base", []),
  ];
  const twoLaneShift = [
    commit("m1", ["m2", "b1"]),
    commit("m2", ["m3", "b2"]),
    commit("m3", ["c1", "b3"]),
    commit("b1", ["c1"]),
    commit("b2", ["c1"]),
    commit("c1", ["base"]),
    commit("b3", ["base"]),
    commit("base", []),
  ];
  const shiftingRows = [
    ...graph.computeSwimlanes(oneLaneShift, { headRevision: "m1" }).rows,
    ...graph.computeSwimlanes(twoLaneShift, { headRevision: "m1" }).rows,
  ].filter((row) => row.commit.id === "c1");
  assertEqual(
    "smooth lanes: fixtures exercise both 1-lane and 2-lane shifts",
    shiftingRows.length,
    2,
  );

  for (const height of [
    graph.SWIMLANE_HEIGHT,
    graph.COMPACT_MERGE_SINGLE_HEIGHT,
    graph.COMPACT_MERGE_MIN_HEIGHT,
  ]) {
    for (const row of shiftingRows) {
      const svg = graph.renderCommitGraph(row, {
        rowHeight: height,
        compact: height < graph.SWIMLANE_HEIGHT,
      });
      const paths = svg.children
        .filter((child) => child.tagName === "path")
        .map((child) => child.getAttribute("d") ?? "");
      assertTrue(
        `smooth lanes (${height}px): no hardcoded V 6 arc kink`,
        paths.every((d) => !d.includes("V 6 A ")),
      );
      const cubicPaths = paths.filter((d) => d.includes(" C "));
      assertTrue(
        `smooth lanes (${height}px): shifting lane draws cubic Bezier spline`,
        cubicPaths.length > 0,
      );
      for (const d of cubicPaths) {
        const match = d.match(
          /^M ([\d.]+) 0 C ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)$/,
        );
        assertTrue(`smooth lanes (${height}px): Bezier syntax valid (${d})`, Boolean(match));
        if (match) {
          const [, x1, cx1, cy1, cx2, cy2, x2, y2] = match.map(Number);
          const minX = Math.min(x1, x2);
          const maxX = Math.max(x1, x2);
          // Convex hull property: vertical entry/exit tangents (cx1===x1, cx2===x2) with
          // control points inside [minX, maxX] mathematically preclude any horizontal wiggle.
          assertTrue(
            `smooth lanes (${height}px): monotonic x without wiggle (${d})`,
            x1 !== x2 &&
              cx1 === x1 &&
              cx2 === x2 &&
              cx1 >= minX &&
              cx1 <= maxX &&
              cx2 >= minX &&
              cx2 <= maxX &&
              Math.abs(cy1 - height / 3) <= 0.02 &&
              Math.abs(cy2 - (2 * height) / 3) <= 0.02 &&
              y2 === height,
          );
        }
      }
    }
  }

  // Multi-row diagonal continuity: 4 consecutive rows shifting an outer lane left by 1 lane
  // per row render as smooth vertical-to-diagonal entry, straight interior diagonals (`L`),
  // and smooth diagonal-to-vertical exit — zero wavy S-curve staircase.
  const multiRowDiagonal = [
    commit("m1", ["m2", "b1"]),
    commit("m2", ["m3", "b2"]),
    commit("m3", ["m4", "b3"]),
    commit("m4", ["c1", "b4"]),
    commit("b1", ["c1"]),
    commit("b2", ["c2"]),
    commit("b3", ["c3"]),
    commit("c1", ["c2"]),
    commit("c2", ["c3"]),
    commit("c3", ["c4"]),
    commit("c4", ["base"]),
    commit("b4", ["base"]),
    commit("base", []),
  ];
  const diagRows = graph.computeSwimlanes(multiRowDiagonal, { headRevision: "m1" }).rows;
  const c1Idx = diagRows.findIndex((r) => r.commit.id === "c1");
  const c2Idx = diagRows.findIndex((r) => r.commit.id === "c2");
  const c3Idx = diagRows.findIndex((r) => r.commit.id === "c3");
  const renderWithNeighbors = (idx) =>
    graph.renderCommitGraph(diagRows[idx], {
      rowHeight: graph.SWIMLANE_HEIGHT,
      prevRow: diagRows[idx - 1] ?? null,
      nextRow: diagRows[idx + 1] ?? null,
      prevRowHeight: graph.SWIMLANE_HEIGHT,
      nextRowHeight: graph.SWIMLANE_HEIGHT,
    });
  const c1Paths = renderWithNeighbors(c1Idx)
    .children.filter((c) => c.tagName === "path")
    .map((c) => c.getAttribute("d") ?? "");
  const c2Paths = renderWithNeighbors(c2Idx)
    .children.filter((c) => c.tagName === "path")
    .map((c) => c.getAttribute("d") ?? "");
  const c3Paths = renderWithNeighbors(c3Idx)
    .children.filter((c) => c.tagName === "path")
    .map((c) => c.getAttribute("d") ?? "");
  assertTrue(
    "multi-row diagonal: entry row eases smoothly from vertical onto diagonal",
    c1Paths.some((d) => /^M \d+ 0 C \d+ [\d.]+ [\d.]+ [\d.]+ \d+ 22$/.test(d)),
  );
  assertTrue(
    "multi-row diagonal: interior row renders a straight diagonal line (no wavy S-curve)",
    c2Paths.some((d) => /^M \d+ 0 L \d+ 22$/.test(d)),
  );
  assertTrue(
    "multi-row diagonal: exit row eases smoothly from diagonal back to vertical",
    c3Paths.some((d) => /^M \d+ 0 C [\d.]+ [\d.]+ \d+ [\d.]+ \d+ 22$/.test(d)),
  );
}

if (failures.length > 0) {
  console.error(`FAILURES (${failures.length}):`);
  for (const failure of failures) {
    console.error(`  - ${failure}`);
  }
  process.exit(1);
}

console.log(`OK ${"git graph layout and renderer"}`);
