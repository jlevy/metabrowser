// Pure, browserless layout, deterministic wing collision relaxation, live upstream
// blast-radius & downstream reachability BFS, painting, and hit-testing for the
// Bow-Tie Core-Periphery Dependency Well plate (emulating vizz `bowtie_loom`).

import { formatCount } from "./code-analysis-model.js";

/** Maximum BFS hop depth for live hover impact tracing (mirrors graph_model.py). */
export const IMPACT_MAX_HOPS = 12;

/**
 * @typedef {{
 *   path: string,
 *   servedPath: string,
 *   name: string,
 *   dir: string,
 *   language: string,
 *   codeLines: number,
 *   inDegree: number,
 *   outDegree: number,
 *   coupling: number,
 *   blastRadius: number,
 *   downstreamReach: number,
 *   sccId: number | null,
 *   region: "entry" | "nucleus" | "cycle" | "bedrock" | "halo",
 *   symbolCount: number,
 *   matched: boolean,
 * }} BowtieFile
 */

/**
 * @typedef {{
 *   source: string,
 *   target: string,
 *   weight: number,
 *   kinds: string[],
 *   inCycle: boolean,
 * }} BowtieEdge
 */

/**
 * @typedef {{
 *   file: BowtieFile,
 *   x: number,
 *   y: number,
 *   r: number,
 *   wing: "west" | "nucleus" | "cycle" | "east" | "halo",
 * }} BowtieNode
 */

/**
 * @typedef {{
 *   w: number,
 *   h: number,
 *   ribbonH: number,
 *   cx: number,
 *   cy: number,
 *   nucR: number,
 *   wingRx: number,
 *   wingRy: number,
 *   innerRx: number,
 *   innerRy: number,
 *   westShells: number,
 *   eastShells: number,
 *   hasCycleRing: boolean,
 *   cycleRingR: number,
 *   haloRMin: number,
 *   haloRMax: number,
 *   haloA0: number,
 *   haloA1: number,
 *   counts: { entry: number, nucleus: number, cycle: number, bedrock: number, halo: number, total: number },
 *   nodes: BowtieNode[],
 *   nodeByPath: Map<string, BowtieNode>,
 *   outAdj: Map<string, BowtieEdge[]>,
 *   inAdj: Map<string, BowtieEdge[]>,
 *   ambientEdges: BowtieEdge[],
 *   graphEdges: BowtieEdge[],
 *   graphAvailable: boolean,
 *   hasInternalEdges: boolean,
 * }} BowtieLayout
 */

/** @param {number} n @param {number} lo @param {number} hi */
function clamp(n, lo, hi) {
  return n < lo ? lo : n > hi ? hi : n;
}

/** @param {string} relPath */
function baseName(relPath) {
  const idx = relPath.lastIndexOf("/");
  return idx >= 0 ? relPath.slice(idx + 1) : relPath;
}

/**
 * @param {string} relPath
 * @param {string} lang
 * @param {{ filterLanguage?: string | null, filterDir?: string | null }} state
 */
function matchesFilter(relPath, lang, state) {
  if (state.filterLanguage && lang !== state.filterLanguage) {
    return false;
  }
  if (state.filterDir !== null && state.filterDir !== undefined) {
    if (state.filterDir === "") {
      if (relPath.includes("/")) {
        return false;
      }
    } else if (relPath !== state.filterDir && !relPath.startsWith(`${state.filterDir}/`)) {
      return false;
    }
  }
  return true;
}

/**
 * Compute deterministic Bow-Tie Core-Periphery layout with zero-overlap collision
 * relaxation in the West (Entry) and East (Bedrock) elliptical wings.
 *
 * @param {Record<string, any> | null} graph
 * @param {import("./code-analysis-model.js").CodeAnalysisState} state
 * @param {{ w: number, h: number }} dims
 * @returns {BowtieLayout}
 */
export function computeBowtieLayout(graph, state, dims) {
  const w = Math.max(260, Math.round(dims.w || 760));
  const h = Math.max(240, Math.round(dims.h || 400));
  const ribbonH = 26;
  const availH = Math.max(140, h - ribbonH - 12);
  const cx = w * 0.5;
  const cy = ribbonH + availH * 0.45;
  const nucR = clamp(Math.min(w * 0.13, availH * 0.255), 38, 128);
  const wingRx = Math.max(nucR + 36, Math.min(w * 0.44, Math.max(nucR + 120, w * 0.42)));
  const wingRy = Math.max(nucR + 24, Math.min(availH * 0.44, wingRx * 0.72));
  const innerRx = Math.min(wingRx - 20, nucR + 18);
  const innerRy = Math.min(wingRy - 16, nucR + 14);

  const rawFiles = Array.isArray(graph?.files) ? graph.files : [];
  const rawEdges = Array.isArray(graph?.edges) ? graph.edges : [];

  /** @type {BowtieFile[]} */
  const files = [];
  /** @type {Set<string>} */
  const pathSet = new Set();
  for (const rf of rawFiles) {
    if (!rf || typeof rf !== "object" || typeof rf.path !== "string" || !rf.path) {
      continue;
    }
    const inDeg = Number(rf.in_degree) || 0;
    const outDeg = Number(rf.out_degree) || 0;
    const sccId = typeof rf.scc_id === "number" ? rf.scc_id : null;
    /** @type {"entry" | "nucleus" | "cycle" | "bedrock" | "halo"} */
    const region =
      sccId !== null
        ? "cycle"
        : inDeg > 0 && outDeg > 0
          ? "nucleus"
          : outDeg > 0 && inDeg === 0
            ? "entry"
            : inDeg > 0 && outDeg === 0
              ? "bedrock"
              : "halo";
    const lang = String(rf.language ?? "unknown");
    pathSet.add(rf.path);
    files.push({
      path: rf.path,
      servedPath: String(rf.served_path ?? rf.path),
      name: baseName(rf.path),
      dir: String(rf.dir ?? ""),
      language: lang,
      codeLines: Number(rf.code_lines ?? rf.physical_lines ?? 0) || 0,
      inDegree: inDeg,
      outDegree: outDeg,
      coupling: Number(rf.coupling ?? inDeg + outDeg) || 0,
      blastRadius: Number(rf.blast_radius) || 0,
      downstreamReach: Number(rf.downstream_reach) || 0,
      sccId,
      region,
      symbolCount: Number(rf.symbol_count) || 0,
      matched: matchesFilter(rf.path, lang, state),
    });
  }

  /** @type {BowtieEdge[]} */
  const graphEdges = [];
  /** @type {Map<string, BowtieEdge[]>} */
  const outAdj = new Map();
  /** @type {Map<string, BowtieEdge[]>} */
  const inAdj = new Map();
  for (const re of rawEdges) {
    if (
      !re ||
      typeof re.source !== "string" ||
      typeof re.target !== "string" ||
      re.source === re.target ||
      !pathSet.has(re.source) ||
      !pathSet.has(re.target)
    ) {
      continue;
    }
    const edge = {
      source: re.source,
      target: re.target,
      weight: Number(re.weight) || 1,
      kinds: Array.isArray(re.kinds) ? re.kinds.map(String) : ["imports"],
      inCycle: Boolean(re.in_cycle),
    };
    graphEdges.push(edge);
    let oa = outAdj.get(edge.source);
    if (!oa) {
      oa = [];
      outAdj.set(edge.source, oa);
    }
    oa.push(edge);
    let ia = inAdj.get(edge.target);
    if (!ia) {
      ia = [];
      inAdj.set(edge.target, ia);
    }
    ia.push(edge);
  }

  /** @type {BowtieFile[]} */
  const west = [];
  /** @type {BowtieFile[]} */
  const spine = [];
  /** @type {BowtieFile[]} */
  const cycleNodes = [];
  /** @type {BowtieFile[]} */
  const east = [];
  /** @type {BowtieFile[]} */
  const halo = [];

  for (const f of files) {
    if (f.region === "entry") {
      west.push(f);
    } else if (f.region === "cycle") {
      cycleNodes.push(f);
    } else if (f.region === "nucleus") {
      spine.push(f);
    } else if (f.region === "bedrock") {
      east.push(f);
    } else {
      halo.push(f);
    }
  }

  const dScale = files.length > 400 ? 0.72 : files.length > 160 ? 0.86 : 1;
  /** @type {BowtieNode[]} */
  const nodes = [];
  /** @type {Map<string, BowtieNode>} */
  const nodeByPath = new Map();

  /**
   * @param {BowtieFile} file
   * @param {number} x
   * @param {number} y
   * @param {number} r
   * @param {"west" | "nucleus" | "cycle" | "east" | "halo"} wing
   */
  const pushNode = (file, x, y, r, wing) => {
    const node = {
      file,
      x: clamp(x, 12, w - 12),
      y: clamp(y, ribbonH + 10, h - 12),
      r: Math.max(2.2, r * dScale),
      wing,
    };
    nodes.push(node);
    nodeByPath.set(file.path, node);
    return node;
  };

  // Central Core Nucleus + dashed Cycle Ring.
  const hasCycleRing = cycleNodes.length > 0;
  const cycleRingR = hasCycleRing ? nucR * 0.78 : 0;
  const spineMaxR = hasCycleRing ? Math.max(12, cycleRingR - 14) : nucR - 10;
  const golden = Math.PI * (3 - Math.sqrt(5));

  spine.sort(
    (a, b) => b.coupling - a.coupling || b.codeLines - a.codeLines || a.path.localeCompare(b.path),
  );
  for (let i = 0; i < spine.length; i += 1) {
    const f = spine[i];
    const rad = Math.sqrt((i + 0.5) / Math.max(1, spine.length)) * Math.max(12, spineMaxR);
    const ang = i * golden;
    pushNode(
      f,
      cx + Math.cos(ang) * rad,
      cy + Math.sin(ang) * rad,
      clamp(3.2 + Math.log2(f.coupling + 1) * 1.1, 3.2, 9.0),
      "nucleus",
    );
  }

  if (hasCycleRing) {
    cycleNodes.sort((a, b) => (a.sccId ?? 0) - (b.sccId ?? 0) || a.path.localeCompare(b.path));
    // Leave 12 o'clock open for the CYCLE RING caption.
    const startAng = (-62 * Math.PI) / 180;
    const arcSpan = (304 * Math.PI) / 180;
    const fullCircle = cycleNodes.length <= 6;
    for (let i = 0; i < cycleNodes.length; i += 1) {
      const f = cycleNodes[i];
      const ang = fullCircle
        ? startAng + (i / cycleNodes.length) * Math.PI * 2
        : startAng + (i / Math.max(1, cycleNodes.length - 1)) * arcSpan;
      const nr = clamp(3.6 + Math.log2(f.coupling + 1) * 0.85, 3.6, 7.6);
      pushNode(f, cx + Math.cos(ang) * cycleRingR, cy + Math.sin(ang) * cycleRingR, nr, "cycle");
    }
  }

  /**
   * Place West (Entry) or East (Bedrock) wing nodes across proportional elliptical shells
   * with deterministic collision relaxation.
   *
   * @param {BowtieFile[]} list
   * @param {number} deg0
   * @param {number} deg1
   * @param {"west" | "east"} wing
   * @param {boolean} byBlast
   */
  const placeWing = (list, deg0, deg1, wing, byBlast) => {
    const nSh = list.length > (byBlast ? 24 : 36) ? 3 : 2;
    const a0 = (deg0 * Math.PI) / 180;
    const a1 = (deg1 * Math.PI) / 180;
    const padRad = (3 * Math.PI) / 180;
    const pa0 = a0 + padRad;
    const pa1 = a1 - padRad;

    const sorted = [...list].sort((a, b) =>
      byBlast
        ? Math.max(b.blastRadius, b.inDegree) - Math.max(a.blastRadius, a.inDegree) ||
          b.codeLines - a.codeLines ||
          a.path.localeCompare(b.path)
        : b.outDegree - a.outDegree || b.codeLines - a.codeLines || a.path.localeCompare(b.path),
    );

    const shWeights = [];
    for (let sh = 0; sh < nSh; sh += 1) {
      const tm = (sh + 0.5) / nSh;
      shWeights.push(innerRx + tm * (wingRx - innerRx) + (innerRy + tm * (wingRy - innerRy)));
    }
    const shWSum = shWeights.reduce((acc, v) => acc + v, 0) || 1;
    /** @type {BowtieFile[][]} */
    const buckets = Array.from({ length: nSh }, () => []);
    const order = byBlast
      ? Array.from({ length: nSh }, (_, k) => nSh - 1 - k)
      : Array.from({ length: nSh }, (_, k) => k);
    let cursor = 0;
    for (let oi = 0; oi < order.length; oi += 1) {
      const sh = order[oi];
      const cap =
        oi === order.length - 1
          ? sorted.length - cursor
          : Math.round((shWeights[sh] / shWSum) * sorted.length);
      buckets[sh] = sorted.slice(cursor, cursor + Math.max(0, cap));
      cursor += Math.max(0, cap);
    }

    /** @type {BowtieNode[]} */
    const wingNodes = [];
    for (let sh = 0; sh < nSh; sh += 1) {
      const arr = buckets[sh];
      if (!arr.length) {
        continue;
      }
      const t0 = sh / nSh;
      const t1 = (sh + 1) / nSh;
      const subRows =
        arr.length > (byBlast ? 32 : 60) ? 3 : arr.length > (byBlast ? 12 : 22) ? 2 : 1;
      const rx0 = innerRx + t0 * (wingRx - innerRx);
      const rx1 = innerRx + t1 * (wingRx - innerRx);
      const ry0 = innerRy + t0 * (wingRy - innerRy);
      const ry1 = innerRy + t1 * (wingRy - innerRy);
      for (let i = 0; i < arr.length; i += 1) {
        const f = arr[i];
        const ang =
          pa0 +
          ((Math.floor(i / subRows) + 0.5) / Math.max(1, Math.ceil(arr.length / subRows))) *
            (pa1 - pa0);
        const rf = ((i % subRows) + 0.5) / subRows;
        const rx = rx0 + rf * Math.max(6, rx1 - rx0 - 6);
        const ry = ry0 + rf * Math.max(6, ry1 - ry0 - 5);
        const nr = byBlast
          ? clamp(2.8 + Math.sqrt(Math.max(f.blastRadius, f.inDegree)) * 1.4, 2.8, 10.6)
          : clamp(2.6 + Math.log10(f.codeLines + 10) * 0.95, 2.6, 7.2);
        wingNodes.push(pushNode(f, cx + Math.cos(ang) * rx, cy + Math.sin(ang) * ry, nr, wing));
      }
    }

    // Deterministic collision relaxation inside the elliptical wedge.
    if (wingNodes.length > 1 && wingNodes.length <= 180) {
      const iters = byBlast ? 36 : 16;
      for (let it = 0; it < iters; it += 1) {
        let moved = false;
        for (let i = 0; i < wingNodes.length; i += 1) {
          for (let j = i + 1; j < wingNodes.length; j += 1) {
            const a = wingNodes[i];
            const b = wingNodes[j];
            let dx = b.x - a.x;
            let dy = b.y - a.y;
            let dist = Math.hypot(dx, dy);
            const minD = a.r + b.r + (byBlast ? 3.2 : 2.2);
            if (dist < minD) {
              moved = true;
              if (dist < 0.001) {
                const sa = ((i * 7 + j * 13) % 360) * (Math.PI / 180);
                dx = Math.cos(sa);
                dy = Math.sin(sa);
                dist = 1;
              }
              const pushD = (minD - dist) * 0.52;
              const ux = dx / dist;
              const uy = dy / dist;
              a.x -= ux * pushD;
              a.y -= uy * pushD;
              b.x += ux * pushD;
              b.y += uy * pushD;
            }
          }
        }
        for (const n of wingNodes) {
          const maxRx = Math.max(innerRx + 4, wingRx - n.r - 3);
          const maxRy = Math.max(innerRy + 4, wingRy - n.r - 3);
          const minRx = Math.min(maxRx, innerRx + n.r + 3);
          const minRy = Math.min(maxRy, innerRy + n.r + 3);
          const ux = (n.x - cx) / Math.max(1, maxRx);
          const uy = (n.y - cy) / Math.max(1, maxRy);
          let ang = Math.atan2(uy, ux);
          if (wing === "west" && ang < 0) {
            ang += Math.PI * 2;
          }
          const clampedAng = clamp(ang, pa0, pa1);
          const normOut = Math.hypot(ux, uy);
          const normIn = Math.hypot(
            (n.x - cx) / Math.max(1, minRx),
            (n.y - cy) / Math.max(1, minRy),
          );
          if (clampedAng !== ang || normOut > 1 || normIn < 1) {
            const cosA = Math.cos(clampedAng);
            const sinA = Math.sin(clampedAng);
            const radIn = Math.hypot(cosA * minRx, sinA * minRy);
            const rOut = Math.hypot(cosA * maxRx, sinA * maxRy);
            const curR = clamp(
              Math.hypot(n.x - cx, n.y - cy),
              Math.min(radIn, rOut),
              Math.max(radIn, rOut),
            );
            const t = rOut > radIn ? clamp((curR - radIn) / (rOut - radIn), 0, 1) : 0.5;
            n.x = cx + cosA * (minRx + t * (maxRx - minRx));
            n.y = cy + sinA * (minRy + t * (maxRy - minRy));
          }
          n.x = clamp(n.x, 12, w - 12);
          n.y = clamp(n.y, ribbonH + 14, h - 14);
        }
        if (!moved) {
          break;
        }
      }
    }
    return nSh;
  };

  const westShells = placeWing(west, 125, 235, "west", false);
  const eastShells = placeWing(east, -55, 55, "east", true);

  // Southern Detached Halo arc.
  halo.sort((a, b) => b.codeLines - a.codeLines || a.path.localeCompare(b.path));
  const haloRMin = nucR + 18;
  const haloRMax = Math.max(haloRMin + 18, Math.min(h - cy - 22, wingRy + 12));
  const haloRings = halo.length > 100 ? 4 : halo.length > 42 ? 3 : halo.length > 16 ? 2 : 1;
  const haloA0 = ((halo.length > 60 ? 57 : 62) * Math.PI) / 180;
  const haloA1 = ((halo.length > 60 ? 123 : 118) * Math.PI) / 180;
  for (let i = 0; i < halo.length; i += 1) {
    const f = halo[i];
    const ang =
      haloA0 +
      ((Math.floor(i / haloRings) + 0.5) / Math.max(1, Math.ceil(halo.length / haloRings))) *
        (haloA1 - haloA0);
    const rad = haloRMin + (((i % haloRings) + 0.5) / haloRings) * (haloRMax - haloRMin);
    const nr = halo.length > 150 ? 2.2 : clamp(2.8 + Math.log10(f.codeLines + 10) * 0.45, 2.8, 5.2);
    pushNode(f, cx + Math.cos(ang) * rad, cy + Math.sin(ang) * rad, nr, "halo");
  }

  // Cap ambient edges: prioritize cycle edges first (<= 160), plus up to 220 normal edges.
  const cycEdges = graphEdges.filter((e) => e.inCycle).slice(0, 160);
  const normEdges = graphEdges.filter((e) => !e.inCycle).slice(0, 220);

  return {
    w,
    h,
    ribbonH,
    cx,
    cy,
    nucR,
    wingRx,
    wingRy,
    innerRx,
    innerRy,
    westShells,
    eastShells,
    hasCycleRing,
    cycleRingR,
    haloRMin,
    haloRMax,
    haloA0,
    haloA1,
    counts: {
      entry: west.length,
      nucleus: spine.length,
      cycle: cycleNodes.length,
      bedrock: east.length,
      halo: halo.length,
      total: files.length,
    },
    nodes,
    nodeByPath,
    outAdj,
    inAdj,
    ambientEdges: normEdges.concat(cycEdges),
    graphEdges,
    graphAvailable: graph !== null,
    hasInternalEdges: graphEdges.length > 0,
  };
}

/**
 * Bounded BFS computing upstream blast radius (reverse edges) and downstream reachability
 * (forward edges) from *startPath*.
 *
 * @param {BowtieLayout} L
 * @param {string} startPath
 * @param {number} [maxHops]
 */
export function traceBowtieImpact(L, startPath, maxHops = IMPACT_MAX_HOPS) {
  /** @type {Map<string, number>} */
  const upstreamHops = new Map();
  /** @type {BowtieEdge[]} */
  const upstreamEdges = [];
  /** @type {Array<[string, number]>} */
  const upQueue = [[startPath, 0]];
  const upSeen = new Set([startPath]);

  for (let qi = 0; qi < upQueue.length; qi += 1) {
    const [cur, depth] = upQueue[qi];
    if (depth >= maxHops) {
      continue;
    }
    for (const edge of L.inAdj.get(cur) ?? []) {
      upstreamEdges.push(edge);
      if (!upSeen.has(edge.source)) {
        upSeen.add(edge.source);
        upstreamHops.set(edge.source, depth + 1);
        upQueue.push([edge.source, depth + 1]);
      }
    }
  }

  /** @type {Map<string, number>} */
  const downstreamHops = new Map();
  /** @type {BowtieEdge[]} */
  const downstreamEdges = [];
  /** @type {Array<[string, number]>} */
  const downQueue = [[startPath, 0]];
  const downSeen = new Set([startPath]);

  for (let qi = 0; qi < downQueue.length; qi += 1) {
    const [cur, depth] = downQueue[qi];
    if (depth >= maxHops) {
      continue;
    }
    for (const edge of L.outAdj.get(cur) ?? []) {
      downstreamEdges.push(edge);
      if (!downSeen.has(edge.target)) {
        downSeen.add(edge.target);
        downstreamHops.set(edge.target, depth + 1);
        downQueue.push([edge.target, depth + 1]);
      }
    }
  }

  return {
    startPath,
    upstreamHops,
    upstreamEdges,
    downstreamHops,
    downstreamEdges,
  };
}

/**
 * Append a polyline approximation of an elliptical arc to *ctx*'s active path.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {number} cx
 * @param {number} cy
 * @param {number} rx
 * @param {number} ry
 * @param {number} a0
 * @param {number} a1
 * @param {boolean} moveFirst
 */
function traceEllipseArc(ctx, cx, cy, rx, ry, a0, a1, moveFirst) {
  const steps = 28;
  for (let i = 0; i <= steps; i += 1) {
    const ang = a0 + ((a1 - a0) * i) / steps;
    const x = cx + Math.cos(ang) * rx;
    const y = cy + Math.sin(ang) * ry;
    if (i === 0 && moveFirst) {
      ctx.moveTo(x, y);
    } else {
      ctx.lineTo(x, y);
    }
  }
}

/**
 * Draw a quadratic Bezier arc between two points with an optional arrowhead.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {number} x1
 * @param {number} y1
 * @param {number} x2
 * @param {number} y2
 * @param {number} bend
 * @param {boolean} withArrow
 */
function strokeCurvedArc(ctx, x1, y1, x2, y2, bend, withArrow) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const off = clamp(len * bend, -48, 48);
  const mx = (x1 + x2) * 0.5 - (dy / len) * off;
  const my = (y1 + y2) * 0.5 + (dx / len) * off;
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.quadraticCurveTo(mx, my, x2, y2);
  ctx.stroke();

  if (withArrow && len > 12) {
    const ang = Math.atan2(y2 - my, x2 - mx);
    const sz = 5.5;
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - Math.cos(ang - 0.42) * sz, y2 - Math.sin(ang - 0.42) * sz);
    ctx.lineTo(x2 - Math.cos(ang + 0.42) * sz, y2 - Math.sin(ang + 0.42) * sz);
    ctx.closePath();
    ctx.fill();
  }
}

/**
 * Paint static Bow-Tie base layer onto the cached offscreen canvas.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {BowtieLayout} L
 * @param {import("./terrain-layout.js").PlatePalette} pal
 */
export function paintBowtieBase(ctx, L, pal) {
  ctx.fillStyle = pal.bg;
  ctx.fillRect(0, 0, L.w, L.h);

  if (!L.nodes.length || !L.hasInternalEdges) {
    ctx.fillStyle = pal.surface;
    ctx.fillRect(12, 12, L.w - 24, L.h - 24);
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 1;
    ctx.strokeRect(12.5, 12.5, L.w - 25, L.h - 25);
    ctx.fillStyle = pal.text;
    ctx.font = `600 12px ${pal.fontSans}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    if (!L.graphAvailable) {
      ctx.fillText("Dependency graph unavailable.", L.w * 0.5, L.h * 0.5);
      return;
    }
    ctx.fillText(
      L.nodes.length
        ? `${L.nodes.length} source files analyzed — no internal dependency edges found.`
        : "No graph-supported source files found in this selection.",
      L.w * 0.5,
      L.h * 0.5 - 12,
    );
    ctx.fillStyle = pal.textMuted;
    ctx.font = `400 11px ${pal.fontSans}`;
    ctx.fillText(
      "Code structure graphs cover Python, JavaScript/JSX, TypeScript/TSX, Rust, and Lean 4.",
      L.w * 0.5,
      L.h * 0.5 + 12,
    );
    return;
  }

  // Top proportion ribbon.
  const c = L.counts;
  const total = Math.max(1, c.total);
  const padX = 12;
  const barW = Math.max(60, L.w - padX * 2);
  const ribbonSegments = [
    { cnt: c.entry, col: pal.downstream },
    { cnt: c.nucleus + c.cycle, col: pal.cycle },
    { cnt: c.bedrock, col: pal.upstream },
    { cnt: c.halo, col: pal.textMuted },
  ];
  let sx = padX;
  for (const seg of ribbonSegments) {
    if (!seg.cnt) {
      continue;
    }
    const sw = Math.max(3, (seg.cnt / total) * barW);
    ctx.save();
    ctx.globalAlpha = 0.84;
    ctx.fillStyle = seg.col;
    ctx.fillRect(sx, 6, Math.max(1.5, sw - 1.5), 6);
    ctx.restore();
    sx += sw;
  }
  ctx.fillStyle = pal.textMuted;
  ctx.font = `500 10px ${pal.fontSans}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  const cycleText = c.cycle > 0 ? ` (${c.cycle} in cycles)` : "";
  ctx.fillText(
    `Entry ${c.entry} · Core Nucleus ${c.nucleus + c.cycle}${cycleText} · Bedrock ${c.bedrock} · Halo ${c.halo}`,
    padX,
    15,
  );

  // West (Entry) & East (Bedrock) elliptical wing shells.
  /** @param {number} nSh @param {number} d0 @param {number} d1 @param {string} col */
  const drawWing = (nSh, d0, d1, col) => {
    const a0 = (d0 * Math.PI) / 180;
    const a1 = (d1 * Math.PI) / 180;
    for (let sh = nSh - 1; sh >= 0; sh -= 1) {
      const t0 = sh / nSh;
      const t1 = (sh + 1) / nSh;
      const rxIn = L.innerRx + t0 * (L.wingRx - L.innerRx);
      const ryIn = L.innerRy + t0 * (L.wingRy - L.innerRy);
      const rxOut = Math.max(rxIn + 4, L.innerRx + t1 * (L.wingRx - L.innerRx) - 3);
      const ryOut = Math.max(ryIn + 3, L.innerRy + t1 * (L.wingRy - L.innerRy) - 2.5);
      ctx.save();
      ctx.beginPath();
      traceEllipseArc(ctx, L.cx, L.cy, rxOut, ryOut, a0, a1, true);
      traceEllipseArc(ctx, L.cx, L.cy, rxIn, ryIn, a1, a0, false);
      ctx.closePath();
      ctx.globalAlpha = pal.isDark ? 0.08 : 0.055;
      ctx.fillStyle = col;
      ctx.fill();
      ctx.globalAlpha = 0.28;
      ctx.strokeStyle = col;
      ctx.lineWidth = 0.85;
      ctx.stroke();
      ctx.restore();
    }
  };
  drawWing(L.westShells, 125, 235, pal.downstream);
  drawWing(L.eastShells, -55, 55, pal.upstream);

  // Central Core Nucleus well.
  ctx.save();
  ctx.beginPath();
  ctx.arc(L.cx, L.cy, L.nucR, 0, Math.PI * 2);
  ctx.globalAlpha = pal.isDark ? 0.14 : 0.08;
  ctx.fillStyle = pal.cycle;
  ctx.fill();
  ctx.globalAlpha = 0.55;
  ctx.strokeStyle = pal.cycle;
  ctx.lineWidth = 1.25;
  ctx.stroke();
  ctx.restore();

  // Dashed Cycle Ring inside nucleus when Tarjan SCCs exist.
  if (L.hasCycleRing) {
    ctx.save();
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.arc(L.cx, L.cy, L.cycleRingR, 0, Math.PI * 2);
    ctx.globalAlpha = 0.65;
    ctx.strokeStyle = pal.cycle;
    ctx.lineWidth = 1.1;
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.globalAlpha = 0.9;
    ctx.fillStyle = pal.cycle;
    ctx.font = `600 9px ${pal.fontSans}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillText("CYCLE RING", L.cx, L.cy - L.cycleRingR - 3);
    ctx.restore();
  }

  // Southern dashed Detached Halo arc.
  if (L.counts.halo > 0) {
    ctx.save();
    ctx.setLineDash([3, 4]);
    ctx.beginPath();
    ctx.arc(L.cx, L.cy, (L.haloRMin + L.haloRMax) * 0.5, L.haloA0, L.haloA1);
    ctx.globalAlpha = 0.35;
    ctx.strokeStyle = pal.textMuted;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.restore();
  }

  // Region captions.
  ctx.fillStyle = pal.textMuted;
  ctx.font = `600 10px ${pal.fontSans}`;
  ctx.textBaseline = "top";
  ctx.textAlign = "left";
  ctx.fillText("ENTRY CONSUMERS", 14, L.ribbonH + 10);
  ctx.textAlign = "right";
  ctx.fillText("BEDROCK FOUNDATIONS", L.w - 14, L.ribbonH + 10);
  ctx.textAlign = "center";
  ctx.fillText("CORE NUCLEUS", L.cx, L.cy - L.nucR - 14);
  if (L.counts.halo > 0) {
    ctx.textBaseline = "bottom";
    ctx.fillText("DETACHED HALO", L.cx, L.h - 4);
  }

  // Ambient edges (subtle background web).
  for (const e of L.ambientEdges) {
    const src = L.nodeByPath.get(e.source);
    const dst = L.nodeByPath.get(e.target);
    if (!src || !dst) {
      continue;
    }
    ctx.save();
    ctx.strokeStyle = e.inCycle ? pal.cycle : pal.border;
    ctx.globalAlpha = e.inCycle ? 0.38 : 0.22;
    ctx.lineWidth = e.inCycle ? 1.15 : 0.7;
    strokeCurvedArc(ctx, src.x, src.y, dst.x, dst.y, e.inCycle ? 0.16 : 0.1, false);
    ctx.restore();
  }

  // Nodes (unmatched dim first, matched crisp on top).
  for (const pass of [false, true]) {
    for (const n of L.nodes) {
      if (n.file.matched !== pass) {
        continue;
      }
      ctx.save();
      ctx.globalAlpha = pass ? 0.92 : 0.16;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
      ctx.fillStyle = pal.fileColor(n.file.language);
      ctx.fill();
      ctx.lineWidth = n.file.sccId !== null ? 1.8 : 0.9;
      ctx.strokeStyle = n.file.sccId !== null ? pal.cycle : pal.bg;
      ctx.stroke();
      ctx.restore();
    }
  }
}

/**
 * Paint live hover overlay tracing upstream blast-radius & downstream reachability.
 *
 * @param {CanvasRenderingContext2D} ctx
 * @param {BowtieLayout} L
 * @param {{ type: string, node?: BowtieNode } | null} hover
 * @param {import("./terrain-layout.js").PlatePalette} pal
 */
export function paintBowtieOverlay(ctx, L, hover, pal) {
  if (hover?.type !== "file" || !hover.node) {
    return;
  }
  const focus = hover.node;
  const trace = traceBowtieImpact(L, focus.file.path);

  // Subtle wash so active blast-radius & reach arcs pop cleanly.
  ctx.save();
  ctx.globalAlpha = pal.isDark ? 0.45 : 0.55;
  ctx.fillStyle = pal.bg;
  ctx.fillRect(0, L.ribbonH, L.w, L.h - L.ribbonH);
  ctx.restore();

  // Upstream blast-radius arcs (who depends on focus).
  for (const edge of trace.upstreamEdges.slice(0, 120)) {
    const src = L.nodeByPath.get(edge.source);
    const dst = L.nodeByPath.get(edge.target);
    if (!src || !dst) {
      continue;
    }
    ctx.save();
    ctx.strokeStyle = pal.upstream;
    ctx.fillStyle = pal.upstream;
    ctx.globalAlpha = 0.82;
    ctx.lineWidth = 1.4;
    strokeCurvedArc(ctx, src.x, src.y, dst.x, dst.y, 0.16, true);
    ctx.restore();
  }

  // Downstream reachability arcs (what focus depends on).
  for (const edge of trace.downstreamEdges.slice(0, 120)) {
    const src = L.nodeByPath.get(edge.source);
    const dst = L.nodeByPath.get(edge.target);
    if (!src || !dst) {
      continue;
    }
    ctx.save();
    ctx.strokeStyle = pal.downstream;
    ctx.fillStyle = pal.downstream;
    ctx.globalAlpha = 0.82;
    ctx.lineWidth = 1.4;
    strokeCurvedArc(ctx, src.x, src.y, dst.x, dst.y, -0.16, true);
    ctx.restore();
  }

  // Re-paint impacted nodes crisply.
  for (const [p, hop] of trace.upstreamHops) {
    const n = L.nodeByPath.get(p);
    if (!n) {
      continue;
    }
    ctx.save();
    ctx.beginPath();
    ctx.arc(n.x, n.y, n.r + (hop === 1 ? 1.5 : 0.5), 0, Math.PI * 2);
    ctx.fillStyle = pal.fileColor(n.file.language);
    ctx.fill();
    ctx.strokeStyle = pal.upstream;
    ctx.lineWidth = hop === 1 ? 2 : 1.2;
    ctx.stroke();
    ctx.restore();
  }
  for (const [p, hop] of trace.downstreamHops) {
    const n = L.nodeByPath.get(p);
    if (!n) {
      continue;
    }
    ctx.save();
    ctx.beginPath();
    ctx.arc(n.x, n.y, n.r + (hop === 1 ? 1.5 : 0.5), 0, Math.PI * 2);
    ctx.fillStyle = pal.fileColor(n.file.language);
    ctx.fill();
    ctx.strokeStyle = pal.downstream;
    ctx.lineWidth = hop === 1 ? 2 : 1.2;
    ctx.stroke();
    ctx.restore();
  }

  // Focus node ring.
  ctx.save();
  ctx.beginPath();
  ctx.arc(focus.x, focus.y, focus.r + 4, 0, Math.PI * 2);
  ctx.strokeStyle = pal.link;
  ctx.lineWidth = 2.2;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(focus.x, focus.y, focus.r + 1, 0, Math.PI * 2);
  ctx.fillStyle = pal.fileColor(focus.file.language);
  ctx.fill();

  // Impact readout caption in bottom-right corner.
  const caption = `${focus.file.name} · ${trace.upstreamHops.size} upstream blast · ${trace.downstreamHops.size} downstream reach`;
  ctx.font = `600 10px ${pal.fontSans}`;
  ctx.textAlign = "right";
  ctx.textBaseline = "bottom";
  ctx.fillStyle = pal.text;
  ctx.fillText(caption, L.w - 14, L.h - 6);
  ctx.restore();
}

/**
 * Hit-test Bow-Tie nodes at CSS coordinates `(x, y)`.
 *
 * @param {BowtieLayout} L
 * @param {number} x
 * @param {number} y
 */
export function hitTestBowtie(L, x, y) {
  if (!L || !Number.isFinite(x) || !Number.isFinite(y)) {
    return null;
  }
  /** @type {BowtieNode | null} */
  let best = null;
  let bestScore = Infinity;
  for (const n of L.nodes) {
    const dist = Math.hypot(x - n.x, y - n.y);
    const maxR = Math.max(n.r + 5, 9);
    if (dist <= maxR) {
      const score = dist + (n.file.matched ? 0 : 100);
      if (score < bestScore) {
        bestScore = score;
        best = n;
      }
    }
  }
  if (!best) {
    return null;
  }
  return {
    type: /** @type {const} */ ("file"),
    id: best.file.path,
    file: best.file,
    node: best,
    servedPath: best.file.servedPath,
    rect: { x: best.x - best.r, y: best.y - best.r, w: best.r * 2, h: best.r * 2 },
  };
}

/**
 * Build calm escaped tooltip HTML for a hovered Bow-Tie node.
 *
 * @param {{ file: BowtieFile }} hit
 * @param {(s: string) => string} esc
 */
export function bowtieTooltipHtml(hit, esc) {
  const f = hit.file;
  const cycleTag = f.sccId !== null ? ` · cycle #${f.sccId + 1}` : "";
  return (
    `<div><strong>${esc(f.path)}</strong></div>` +
    `<div>${esc(f.region)} · ${esc(f.language)} · ${esc(formatCount(f.codeLines))} SLOC${esc(cycleTag)}</div>` +
    `<div>${f.inDegree} in · ${f.outDegree} out · blast radius ${f.blastRadius} · reach ${f.downstreamReach}</div>`
  );
}
