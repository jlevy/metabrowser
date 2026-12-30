// Commit-graph swimlane layout and per-row SVG rendering.
//
// Ported from VS Code's built-in Source Control Graph:
//   src/vs/workbench/contrib/scm/browser/scmHistory.ts
//   Copyright (c) Microsoft Corporation. Licensed under the MIT License.
//
// Ported from upstream commit 9245212c26af8113b3b96392c04563623cd99811
// (2026-08-07). That commit id is the record of what this file was
// copied from; to pull in upstream changes later, diff against it. The
// procedure is in docs/project/specs/done/plan-2026-08-06-git-graph-view.md
// under "Re-syncing with upstream".
//
// The port is deliberately faithful. Lane geometry, path commands, and
// assignment order match upstream so a future layout fix can be diffed
// against this file rather than reverse-engineered. Five changes were
// made, each noted at its site:
//
//   1. Colors are design tokens (`var(--git-lane-N)`) instead of VS Code
//      theme color identifiers, per the core styling rule.
//   2. Lane state is threaded explicitly through `priorSwimlanes` so a
//      page boundary is a parameter rather than an array VS Code happens
//      to hold in memory. This is what keeps lanes continuous across
//      `/api/git/log` pages.
//   3. Incoming/outgoing-change rows are not built (they are a non-goal
//      for this version), but the `kind` field and the renderer branch
//      that draws them are kept intact, so adding them later is a data
//      change rather than a renderer change.
//   4. Every commit marker uses one smaller outer radius. HEAD and merge
//      commits remain distinct through concentric shapes without taking
//      more visual weight than an ordinary vertex.
//   5. A root commit ends only its own lane instead of clearing every
//      lane in flight. This is an upstream bug that a single-root
//      repository cannot expose; it is worth reporting upstream.
//
// This module is pure: it fetches nothing, owns no DOM beyond the SVG
// element it returns, and holds no state between calls. That is what
// makes it testable under a `vm` shim.

(() => {
  // Types live in static/types.d.ts as MetabrowserGitGraphLane,
  // MetabrowserGitCommit, MetabrowserGitGraphRow, and
  // MetabrowserGitSwimlaneResult — the same declarations the panel and
  // the Window surface use, so a shape can only be defined once. They
  // mirror the TypedDicts in metabrowser/git/wire.py.

  // Geometry derived from scmHistory.ts, densified: lanes sit at a 6px
  // pitch (upstream 11, 9 until 2026-11-25, when histories with many
  // concurrent branches took too much width). At 6px a dot reaches 4px from
  // its lane (CIRCLE_RADIUS plus half CIRCLE_STROKE_WIDTH) and a neighbouring
  // lane's 1px line starts 5.5px away, so they never touch. The curve radius
  // is half the pitch, the most a turn into the next lane can take without
  // its horizontal run reversing. The vertical midline is decoupled from the
  // pitch, so tightening lanes cannot move dots off the row's center.
  // SWIMLANE_HEIGHT is also the row height: the SVG is exactly one row
  // tall, which is what lets the graph ride along in an ordinary
  // scrolling list instead of needing a canvas sized to the whole
  // history.
  const SWIMLANE_HEIGHT = 22;
  const SWIMLANE_WIDTH = 6;
  const SWIMLANE_MIDLINE = SWIMLANE_HEIGHT / 2;
  const SWIMLANE_CURVE_RADIUS = SWIMLANE_WIDTH / 2;
  // Compact merge row geometry when "Show merges" is off (mb-aw7x):
  // A lone compact merge takes 10 px (45% of 22 px, leaving 16 px center-to-center to each
  // adjacent commit dot); consecutive compact merges tighten via an inverse-spring floor down
  // to 6 px (2 * SWIMLANE_CURVE_RADIUS), the exact minimum height where S-curves and fan-out
  // arcs stay tangent without kinks or reversed runs. Integer heights prevent subpixel seams
  // between stacked row SVGs.
  const COMPACT_MERGE_SINGLE_HEIGHT = 10;
  const COMPACT_MERGE_MIN_HEIGHT = SWIMLANE_CURVE_RADIUS * 2;
  // Marker geometry deliberately diverges from upstream: topology is
  // expressed by the lanes, and every vertex is the same solid dot.
  const CIRCLE_RADIUS = 3;
  // Compact merge junctions keep the same solid filled dot at 2 px radius (4 px diameter) so
  // consecutive 6 px merge rows retain 2 px vertical clearance instead of touching.
  const COMPACT_MERGE_CIRCLE_RADIUS = 2;
  const CIRCLE_STROKE_WIDTH = 2;

  const SVG_NAMESPACE = "http://www.w3.org/2000/svg";

  // Branch lane palette. These are VS Code's five graph foreground
  // colors, chosen upstream to stay distinguishable under the common
  // forms of color vision deficiency. Referenced as tokens rather than
  // literals; the values live in styles.css.
  const LANE_COLORS = Object.freeze([
    "var(--git-lane-1)",
    "var(--git-lane-2)",
    "var(--git-lane-3)",
    "var(--git-lane-4)",
    "var(--git-lane-5)",
  ]);

  // The lane color for the branch HEAD is on. Upstream calls this
  // `historyItemRefColor`; it is also the fallback when a lane's color
  // cannot be determined. It is the branch blue, the remote chip's
  // color, and not the local chip's blue-green: a lane has to stay apart
  // from the five above, and that hue sits beside lane 4's teal.
  // history.py's `_HEAD_LANE_COLOR` is the same value.
  const HEAD_LANE_COLOR = "var(--git-ref-remote)";

  /**
   * Positive modulo. `-1 % 5` is `-1` in JavaScript, which would index
   * off the front of the palette.
   *
   * @param {number} index
   * @param {number} modulo
   * @returns {number}
   */
  function rot(index, modulo) {
    return ((index % modulo) + modulo) % modulo;
  }

  /**
   * The color a commit's own lane should take, if any ref on it names one.
   *
   * Upstream's `getLabelColorIdentifier`. A commit carrying the current
   * branch keeps that branch's color instead of drawing a new palette
   * color, so the branch you are on stays one continuous color for its
   * whole length.
   *
   * @param {MetabrowserGitCommit} commit
   * @param {Map<string, string>} refColors Full refname to CSS color.
   * @returns {string | undefined}
   */
  function labelColor(commit, refColors) {
    for (const ref of commit.refs ?? []) {
      const color = refColors.get(ref.id);
      if (color !== undefined) {
        return color;
      }
    }
    return undefined;
  }

  /**
   * Build the color map the layout consults, from the refs the panel knows.
   *
   * Kept separate from `computeSwimlanes` so a caller can supply its own
   * mapping — the incoming/outgoing work will need to add the remote and
   * base refs here.
   *
   * @param {string | null} headRefId Full refname HEAD is on, if any.
   * @returns {Map<string, string>}
   */
  function buildRefColors(headRefId) {
    const colors = new Map();
    if (headRefId) {
      colors.set(headRefId, HEAD_LANE_COLOR);
    }
    return colors;
  }

  /**
   * Assign swimlanes to a run of commits.
   *
   * Port of `toISCMHistoryItemViewModelArray`. The invariant: a row's
   * input lanes are the previous row's output lanes. Walking a row
   * replaces the lane carrying that commit with its first parent, and
   * appends one new lane per additional parent — which is exactly why a
   * merge fans out downward and a branch point converges.
   *
   * Commits must arrive in `--topo-order`, the order `/api/git/log`
   * returns, or lanes will interleave and the graph becomes unreadable.
   *
   * @param {MetabrowserGitCommit[]} commits
   * @param {object} [options]
   * @param {MetabrowserGitGraphLane[]} [options.priorSwimlanes] Trailing lanes from the
   *   previous page. Omit for the first page.
   * @param {number} [options.colorIndex] Palette cursor from the previous
   *   page. Omit for the first page.
   * @param {string | null} [options.headRevision] Commit id HEAD resolves
   *   to; that row is drawn with the HEAD marker.
   * @param {Map<string, string>} [options.refColors]
   * @param {number} [options.rowStart] First row model to retain after walking topology.
   * @param {number} [options.rowEnd] Exclusive row-model bound. Omit both for every row.
   * @param {boolean} [options.stopAtRowEnd] Stop once `rowEnd` is reached (omits full trailing lanes).
   * @returns {MetabrowserGitSwimlaneResult}
   */
  function computeSwimlanes(commits, options = {}) {
    const refColors = options.refColors ?? new Map();
    const headRevision = options.headRevision ?? null;

    /** @type {MetabrowserGitGraphRow[]} */
    const rows = [];
    const rowStart = Math.max(0, Math.min(commits.length, options.rowStart ?? 0));
    const rowEnd = Math.max(rowStart, Math.min(commits.length, options.rowEnd ?? commits.length));
    const stopIndex = options.stopAtRowEnd === true ? rowEnd : commits.length;
    let colorIndex = typeof options.colorIndex === "number" ? options.colorIndex : -1;
    let previousOutput = cloneLanes(options.priorSwimlanes ?? []);

    for (let commitIndex = 0; commitIndex < stopIndex; commitIndex += 1) {
      const commit = commits[commitIndex];
      if (!commit) {
        continue;
      }
      const inputSwimlanes = cloneLanes(previousOutput);
      /** @type {MetabrowserGitGraphLane[]} */
      const outputSwimlanes = [];
      let firstParentAdded = false;

      // Carry every input lane forward, substituting this commit's
      // first parent for the lane that was leading to this commit. Only
      // the first such lane is substituted: if two lanes both lead here
      // (a branch point) the extras are dropped, which is the visual
      // convergence.
      // Divergence 5: upstream wraps this whole loop in
      // `parentIds.length > 0`, so a root commit emits no output lanes at
      // all and every unrelated lane still in flight disappears with it.
      // In a single-root repository the root is last and nothing is in
      // flight, which is why upstream does not notice. Under `--all` with
      // grafted or subtree histories a root arrives mid-log, and the
      // branches beside it would redraw as disconnected tips. The guard
      // moves inward: a root commit ends its own lane and carries every
      // other lane forward.
      for (const lane of inputSwimlanes) {
        if (lane.id === commit.id) {
          if (commit.parent_ids.length > 0 && !firstParentAdded) {
            outputSwimlanes.push({
              id: commit.parent_ids[0],
              color: labelColor(commit, refColors) ?? lane.color,
            });
            firstParentAdded = true;
          }
          continue;
        }
        outputSwimlanes.push({ id: lane.id, color: lane.color });
      }

      // Parents with no lane yet get one appended: the commit's own lane
      // when it was not already in flight (index 0), then one per extra
      // merge parent.
      for (let i = firstParentAdded ? 1 : 0; i < commit.parent_ids.length; i += 1) {
        let color;
        if (i === 0) {
          color = labelColor(commit, refColors);
        } else {
          // Scoped to the commits in hand, matching upstream, which
          // searches only the history items it has loaded. A merge
          // parent that falls on a later page therefore takes a palette
          // color rather than its ref's color — the same behavior as the
          // editor, and self-correcting once that page loads.
          const parent = commits.find((candidate) => candidate.id === commit.parent_ids[i]);
          color = parent ? labelColor(parent, refColors) : undefined;
        }
        if (!color) {
          colorIndex = rot(colorIndex + 1, LANE_COLORS.length);
          color = LANE_COLORS[colorIndex];
        }
        outputSwimlanes.push({ id: commit.parent_ids[i], color });
      }

      if (commitIndex >= rowStart && commitIndex < rowEnd) {
        rows.push({
          commit,
          inputSwimlanes,
          outputSwimlanes,
          kind: headRevision !== null && commit.id === headRevision ? "HEAD" : "node",
        });
      }
      previousOutput = outputSwimlanes;
    }

    return { rows, trailingSwimlanes: cloneLanes(previousOutput), colorIndex };
  }

  /**
   * @param {MetabrowserGitGraphLane[]} lanes
   * @returns {MetabrowserGitGraphLane[]}
   */
  function cloneLanes(lanes) {
    return lanes.map((lane) => ({ id: lane.id, color: lane.color }));
  }

  /**
   * The lane index a row's commit node sits on.
   *
   * Upstream's `getHistoryItemIndex`. A commit already in flight keeps
   * its lane; a commit nothing points at yet (the tip of a branch) is
   * placed just past the last lane.
   *
   * @param {MetabrowserGitGraphRow} row
   * @returns {number}
   */
  function commitLaneIndex(row) {
    const inputIndex = row.inputSwimlanes.findIndex((lane) => lane.id === row.commit.id);
    return inputIndex !== -1 ? inputIndex : row.inputSwimlanes.length;
  }

  /**
   * @param {string} color
   * @param {number} [strokeWidth]
   * @returns {SVGPathElement}
   */
  function createPath(color, strokeWidth = 1) {
    const path = document.createElementNS(SVG_NAMESPACE, "path");
    path.setAttribute("fill", "none");
    path.setAttribute("stroke-width", `${strokeWidth}px`);
    path.setAttribute("stroke-linecap", "round");
    path.style.stroke = color;
    return path;
  }

  /**
   * Whether *commit* is a Git merge commit (two or more parents).
   *
   * @param {MetabrowserGitCommit | null | undefined} commit
   * @returns {boolean}
   */
  function isMergeCommit(commit) {
    return Array.isArray(commit?.parent_ids) && commit.parent_ids.length > 1;
  }

  /**
   * Whether *commit* compacts to a message-less graph connector when "Show merges" is off.
   * Ref-bearing merges (e.g. `HEAD`/`main` or release tags) stay at `SWIMLANE_HEIGHT` so
   * their 16 px ref chips stay legible without clipping while still hiding merge subjects.
   *
   * @param {MetabrowserGitCommit | null | undefined} commit
   * @param {boolean} [showMerges]
   * @returns {boolean}
   */
  function isCompactMergeCommit(commit, showMerges = false) {
    return (
      !showMerges &&
      isMergeCommit(commit) &&
      !(Array.isArray(commit?.refs) && commit.refs.length > 0)
    );
  }

  /**
   * Spring-compressed per-row height (px) for a contiguous run of *runLength* compact merge
   * rows: 10 px for 1, 8 px each for 2, 7 px each for 3, and 6 px each for 4+.
   *
   * @param {number} runLength
   * @returns {number}
   */
  function compactMergeRunHeight(runLength) {
    const count = Math.max(1, Math.floor(runLength));
    return (
      COMPACT_MERGE_MIN_HEIGHT +
      Math.floor((COMPACT_MERGE_SINGLE_HEIGHT - COMPACT_MERGE_MIN_HEIGHT) / 2 ** (count - 1))
    );
  }

  /**
   * Compute exact integer row heights (px) for a sequence of commits.
   *
   * `leadingCompactRun` and `trailingCompactRun` carry adjacent compact-merge run lengths
   * across page boundaries so a multi-merge run split by `LOG_LIMIT` takes one uniform pitch.
   *
   * @param {MetabrowserGitCommit[]} commits
   * @param {{showMerges?: boolean, leadingCompactRun?: number, trailingCompactRun?: number}} [options]
   * @returns {Uint8Array}
   */
  function computeRowHeights(commits, options = {}) {
    const showMerges = options.showMerges === true;
    const heights = new Uint8Array(commits.length);
    if (showMerges) {
      heights.fill(SWIMLANE_HEIGHT);
      return heights;
    }
    const leading = Math.max(0, Math.floor(options.leadingCompactRun ?? 0));
    const trailing = Math.max(0, Math.floor(options.trailingCompactRun ?? 0));
    let index = 0;
    while (index < commits.length) {
      if (!isCompactMergeCommit(commits[index], false)) {
        heights[index] = SWIMLANE_HEIGHT;
        index += 1;
        continue;
      }
      const runStart = index;
      while (index < commits.length && isCompactMergeCommit(commits[index], false)) {
        index += 1;
      }
      let totalRun = index - runStart;
      if (runStart === 0) {
        totalRun += leading;
      }
      if (index === commits.length) {
        totalRun += trailing;
      }
      const h = compactMergeRunHeight(totalRun);
      for (let i = runStart; i < index; i += 1) {
        heights[i] = h;
      }
    }
    return heights;
  }

  /**
   * A vertex: a filled dot in its lane's colour.
   *
   * The colour is required. It used to be optional, for a hollow inner
   * circle that took its fill from CSS — which is how a node's shape
   * came to depend on the row's state; an unfilled circle now cannot be
   * drawn by accident.
   *
   * @param {number} index Lane index.
   * @param {number} radius
   * @param {number} strokeWidth
   * @param {string} color
   * @param {number} [midline]
   * @returns {SVGCircleElement}
   */
  function drawCircle(index, radius, strokeWidth, color, midline = SWIMLANE_MIDLINE) {
    const circle = document.createElementNS(SVG_NAMESPACE, "circle");
    circle.setAttribute("cx", `${SWIMLANE_WIDTH * (index + 1)}`);
    circle.setAttribute("cy", `${midline}`);
    circle.setAttribute("r", `${radius}`);
    circle.style.strokeWidth = `${strokeWidth}px`;
    circle.style.fill = color;
    return circle;
  }

  /**
   * @param {number} x
   * @param {number} y1
   * @param {number} y2
   * @param {string} color
   * @param {number} [strokeWidth]
   * @returns {SVGPathElement}
   */
  function drawVerticalLine(x, y1, y2, color, strokeWidth = 1) {
    const path = createPath(color, strokeWidth);
    path.setAttribute("d", `M ${x} ${y1} V ${y2}`);
    return path;
  }

  /**
   * Last index of a lane leading to `id`.
   *
   * Upstream searches backwards on purpose: when a merge brings in a
   * parent that already had a lane, the *newly appended* lane is the one
   * the merge curve should attach to.
   *
   * @param {MetabrowserGitGraphLane[]} lanes
   * @param {string} id
   * @returns {number}
   */
  function findLastLaneIndex(lanes, id) {
    for (let i = lanes.length - 1; i >= 0; i -= 1) {
      if (lanes[i].id === id) {
        return i;
      }
    }
    return -1;
  }

  /**
   * Render one row's gutter as a standalone SVG element.
   *
   * Port of `renderSCMHistoryItemGraph`. The element is exactly one row
   * tall and as wide as the row's lanes require, so rows can be created
   * and discarded as the list scrolls. Optional `{rowHeight, compact}`
   * scales vertical geometry cleanly for compact merge connector rows.
   *
   * @param {MetabrowserGitGraphRow} row
   * @param {{rowHeight?: number, compact?: boolean}} [options]
   * @returns {SVGSVGElement}
   */
  function renderCommitGraph(row, options = {}) {
    const svg = document.createElementNS(SVG_NAMESPACE, "svg");
    svg.classList.add("git-graph-svg");

    const rowHeight =
      typeof options.rowHeight === "number" && options.rowHeight > 0
        ? options.rowHeight
        : SWIMLANE_HEIGHT;
    const midline = rowHeight / 2;
    const compact = options.compact === true || rowHeight < SWIMLANE_HEIGHT;

    const commit = row.commit;
    const inputSwimlanes = row.inputSwimlanes;
    const outputSwimlanes = row.outputSwimlanes;

    const inputIndex = inputSwimlanes.findIndex((lane) => lane.id === commit.id);
    const circleIndex = inputIndex !== -1 ? inputIndex : inputSwimlanes.length;

    // The node takes its color from the lane leaving it where possible,
    // so a commit and the history below it share one color.
    let circleColor;
    if (circleIndex < outputSwimlanes.length) {
      circleColor = outputSwimlanes[circleIndex].color;
    } else if (circleIndex < inputSwimlanes.length) {
      circleColor = inputSwimlanes[circleIndex].color;
    } else {
      circleColor = HEAD_LANE_COLOR;
    }

    let outputSwimlaneIndex = 0;
    for (let index = 0; index < inputSwimlanes.length; index += 1) {
      const color = inputSwimlanes[index].color;

      if (inputSwimlanes[index].id === commit.id) {
        // A second lane arriving at this commit: draw it curving in to
        // the node's lane. This is the branch-point convergence.
        if (index !== circleIndex) {
          const path = createPath(color);
          const x1 = SWIMLANE_WIDTH * (index + 1);
          const turnX = SWIMLANE_WIDTH * index;
          const targetX = SWIMLANE_WIDTH * (circleIndex + 1);
          const d =
            turnX > targetX
              ? [
                  `M ${x1} 0`,
                  `A ${SWIMLANE_WIDTH} ${midline} 0 0 1 ${turnX} ${midline}`,
                  `H ${targetX}`,
                ]
              : [`M ${x1} 0`, `A ${SWIMLANE_WIDTH} ${midline} 0 0 1 ${turnX} ${midline}`];
          path.setAttribute("d", d.join(" "));
          svg.append(path);
        } else {
          outputSwimlaneIndex += 1;
        }
        continue;
      }

      // A lane passing through this row. Straight down if it keeps its
      // index; otherwise a monotonic cubic Bezier S-curve into its new
      // index. Control points sit at `(x1, midline)` and `(x2, midline)`,
      // so the curve stays strictly inside `[min(x1, x2), max(x1, x2)]`
      // with vertical tangents at both row boundaries (zero outward bulge
      // or right-then-left wiggle, and clean at every row height down to
      // `COMPACT_MERGE_MIN_HEIGHT`).
      if (
        outputSwimlaneIndex < outputSwimlanes.length &&
        inputSwimlanes[index].id === outputSwimlanes[outputSwimlaneIndex].id
      ) {
        if (index === outputSwimlaneIndex) {
          svg.append(drawVerticalLine(SWIMLANE_WIDTH * (index + 1), 0, rowHeight, color));
        } else {
          const path = createPath(color);
          const x1 = SWIMLANE_WIDTH * (index + 1);
          const x2 = SWIMLANE_WIDTH * (outputSwimlaneIndex + 1);
          path.setAttribute(
            "d",
            `M ${x1} 0 C ${x1} ${midline} ${x2} ${midline} ${x2} ${rowHeight}`,
          );
          svg.append(path);
        }
        outputSwimlaneIndex += 1;
      }
    }

    // Merge parents beyond the first: a single continuous path from the
    // node out to each newly opened lane, curving smoothly to vertical
    // at `y = rowHeight`. This is the visible fan-out of a merge.
    for (let i = 1; i < commit.parent_ids.length; i += 1) {
      const parentOutputIndex = findLastLaneIndex(outputSwimlanes, commit.parent_ids[i]);
      if (parentOutputIndex === -1) {
        continue;
      }
      const path = createPath(outputSwimlanes[parentOutputIndex].color);
      const circleX = SWIMLANE_WIDTH * (circleIndex + 1);
      const parentX = SWIMLANE_WIDTH * (parentOutputIndex + 1);
      const turnX = SWIMLANE_WIDTH * parentOutputIndex;
      const d =
        turnX > circleX
          ? [
              `M ${circleX} ${midline}`,
              `H ${turnX}`,
              `A ${SWIMLANE_WIDTH} ${rowHeight - midline} 0 0 1 ${parentX} ${rowHeight}`,
            ]
          : turnX === circleX
            ? [
                `M ${circleX} ${midline}`,
                `A ${SWIMLANE_WIDTH} ${rowHeight - midline} 0 0 1 ${parentX} ${rowHeight}`,
              ]
            : [
                `M ${circleX} ${midline}`,
                `C ${circleX} ${rowHeight} ${parentX} ${midline} ${parentX} ${rowHeight}`,
              ];
      path.setAttribute("d", d.join(" "));
      svg.append(path);
    }

    // Stub above the node, drawn only when something above leads here.
    if (inputIndex !== -1) {
      svg.append(
        drawVerticalLine(
          SWIMLANE_WIDTH * (circleIndex + 1),
          0,
          midline,
          inputSwimlanes[inputIndex].color,
        ),
      );
    }

    // Stub below the node, drawn only when the commit has a parent — so
    // a root commit's lane visibly ends.
    if (commit.parent_ids.length > 0) {
      svg.append(
        drawVerticalLine(SWIMLANE_WIDTH * (circleIndex + 1), midline, rowHeight, circleColor),
      );
    }

    appendCommitNode(svg, row, circleIndex, circleColor, midline, compact);

    svg.style.height = `${rowHeight}px`;
    svg.style.width = `${
      SWIMLANE_WIDTH * (Math.max(inputSwimlanes.length, outputSwimlanes.length, 1) + 1)
    }px`;
    return svg;
  }

  /**
   * Draw the node itself: one filled dot, the same shape for every
   * commit.
   *
   * Shape used to encode state — a ring for HEAD, a ring around a dot
   * for a merge — but at this size the variants read as noise rather
   * than meaning, and a reader scanning lanes cannot tell a deliberate
   * ring from a rendering artifact. State that matters is carried where
   * it is legible: HEAD by its lane colour, a merge by the arcs
   * converging on it.
   *
   * @param {SVGSVGElement} svg
   * @param {MetabrowserGitGraphRow} _row
   * @param {number} circleIndex
   * @param {string} circleColor
   * @param {number} [midline]
   * @param {boolean} [compact]
   */
  function appendCommitNode(
    svg,
    _row,
    circleIndex,
    circleColor,
    midline = SWIMLANE_MIDLINE,
    compact = false,
  ) {
    const radius = compact ? COMPACT_MERGE_CIRCLE_RADIUS : CIRCLE_RADIUS;
    svg.append(drawCircle(circleIndex, radius, CIRCLE_STROKE_WIDTH, circleColor, midline));
  }

  /**
   * Width in pixels a row's gutter will occupy.
   *
   * The panel reserves one width for every row so the subjects line up
   * in a single column instead of stepping in and out as lanes open and
   * close. Callers take the max over the rows they have.
   *
   * @param {MetabrowserGitGraphRow} row
   * @returns {number}
   */
  function graphWidth(row) {
    const lanes = Math.max(row.inputSwimlanes.length, row.outputSwimlanes.length, 1);
    return SWIMLANE_WIDTH * (lanes + 1);
  }

  window.MetabrowserGitGraph = Object.freeze({
    CIRCLE_RADIUS,
    CIRCLE_STROKE_WIDTH,
    COMPACT_MERGE_CIRCLE_RADIUS,
    COMPACT_MERGE_MIN_HEIGHT,
    COMPACT_MERGE_SINGLE_HEIGHT,
    HEAD_LANE_COLOR,
    LANE_COLORS,
    SWIMLANE_CURVE_RADIUS,
    SWIMLANE_HEIGHT,
    SWIMLANE_WIDTH,
    buildRefColors,
    commitLaneIndex,
    compactMergeRunHeight,
    computeRowHeights,
    computeSwimlanes,
    graphWidth,
    isCompactMergeCommit,
    isMergeCommit,
    renderCommitGraph,
  });
})();
