// Pure Code Cycle Inspector model and DOM renderer.
// Adapted from vizz/typescript/src/dossier_app.js (#cycle-inspector-popover) to fit
// Metabrowser's calm section grammar and shared mb.filterControls.

const MAX_DEFAULT_EDGES = 40;

/**
 * @typedef {{
 *   source: string,
 *   target: string,
 *   weight?: number,
 *   kinds?: string[],
 *   in_cycle?: boolean,
 * }} GraphEdgeRecord
 */

/**
 * @typedef {{
 *   path: string,
 *   served_path?: string,
 *   code_lines?: number | null,
 *   physical_lines?: number | null,
 *   in_degree?: number,
 *   out_degree?: number,
 *   scc_id?: number | null,
 * }} GraphFileRecord
 */

/**
 * @typedef {{
 *   id: number,
 *   members: string[],
 *   edges: GraphEdgeRecord[],
 *   representativeLoop: string[],
 * }} CodeCycleScc
 */

/**
 * Iterative Tarjan SCC + BFS shortest representative closed loop over code edges.
 * @param {ReadonlyArray<GraphFileRecord>} files
 * @param {ReadonlyArray<GraphEdgeRecord>} edges
 * @returns {CodeCycleScc[]}
 */
export function extractCodeCycleSccs(files, edges) {
  /** @type {Set<string>} */
  const nodeSet = new Set();
  for (const f of files) {
    if (f?.path) {
      nodeSet.add(f.path);
    }
  }
  for (const e of edges) {
    if (e?.source && e?.target) {
      nodeSet.add(e.source);
      nodeSet.add(e.target);
    }
  }
  const nodes = [...nodeSet].sort();
  /** @type {Map<string, string[]>} */
  const adj = new Map();
  for (const n of nodes) {
    adj.set(n, []);
  }
  for (const e of edges) {
    if (e?.source && e?.target && e.source !== e.target) {
      adj.get(e.source)?.push(e.target);
    }
  }
  for (const list of adj.values()) {
    list.sort();
  }

  let indexCounter = 0;
  /** @type {Map<string, number>} */
  const indices = new Map();
  /** @type {Map<string, number>} */
  const lowlink = new Map();
  /** @type {string[]} */
  const stack = [];
  /** @type {Set<string>} */
  const onStack = new Set();
  /** @type {string[][]} */
  const multiComps = [];

  for (const start of nodes) {
    if (indices.has(start)) {
      continue;
    }
    /** @type {Array<[string, number]>} */
    const callStack = [[start, 0]];
    indices.set(start, indexCounter);
    lowlink.set(start, indexCounter);
    indexCounter += 1;
    stack.push(start);
    onStack.add(start);

    while (callStack.length > 0) {
      const top = callStack[callStack.length - 1];
      const v = top[0];
      const nextIdx = top[1];
      const neighbors = adj.get(v) ?? [];
      if (nextIdx < neighbors.length) {
        top[1] = nextIdx + 1;
        const w = neighbors[nextIdx];
        if (!indices.has(w)) {
          indices.set(w, indexCounter);
          lowlink.set(w, indexCounter);
          indexCounter += 1;
          stack.push(w);
          onStack.add(w);
          callStack.push([w, 0]);
        } else if (onStack.has(w)) {
          const curLow = lowlink.get(v) ?? 0;
          const wIdx = indices.get(w) ?? 0;
          if (wIdx < curLow) {
            lowlink.set(v, wIdx);
          }
        }
      } else {
        callStack.pop();
        if (lowlink.get(v) === indices.get(v)) {
          const comp = [];
          while (stack.length > 0) {
            const w = stack.pop();
            if (!w) {
              break;
            }
            onStack.delete(w);
            comp.push(w);
            if (w === v) {
              break;
            }
          }
          if (comp.length > 1) {
            comp.sort();
            multiComps.push(comp);
          }
        }
        if (callStack.length > 0) {
          const parent = callStack[callStack.length - 1][0];
          const vLow = lowlink.get(v) ?? 0;
          const pLow = lowlink.get(parent) ?? 0;
          if (vLow < pLow) {
            lowlink.set(parent, vLow);
          }
        }
      }
    }
  }

  multiComps.sort((a, b) => b.length - a.length || a[0].localeCompare(b[0]));

  return multiComps.map((members, id) => {
    const memberSet = new Set(members);
    const sccEdges = edges
      .filter(
        (e) => e && memberSet.has(e.source) && memberSet.has(e.target) && e.source !== e.target,
      )
      .sort((a, b) => a.source.localeCompare(b.source) || a.target.localeCompare(b.target));
    const representativeLoop = findRepresentativeCycleLoop(members, sccEdges, members[0]);
    return { id, members, edges: sccEdges, representativeLoop };
  });
}

/**
 * Find the shortest closed directed cycle passing through `startPath` inside one SCC via BFS.
 * @param {ReadonlyArray<string>} members
 * @param {ReadonlyArray<GraphEdgeRecord>} sccEdges
 * @param {string} startPath
 * @returns {string[]}
 */
export function findRepresentativeCycleLoop(members, sccEdges, startPath) {
  if (!members.length) {
    return [];
  }
  const anchor = members.includes(startPath) ? startPath : members[0];
  /** @type {Map<string, string[]>} */
  const adj = new Map();
  for (const m of members) {
    adj.set(m, []);
  }
  for (const e of sccEdges) {
    adj.get(e.source)?.push(e.target);
  }

  /** @type {Map<string, string>} */
  const parent = new Map();
  /** @type {string[]} */
  const queue = [];
  for (const nxt of adj.get(anchor) ?? []) {
    if (nxt === anchor) {
      return [anchor, anchor];
    }
    if (!parent.has(nxt)) {
      parent.set(nxt, anchor);
      queue.push(nxt);
    }
  }
  let head = 0;
  while (head < queue.length) {
    const cur = queue[head];
    head += 1;
    for (const nxt of adj.get(cur) ?? []) {
      if (nxt === anchor) {
        const path = [anchor, cur];
        let step = parent.get(cur);
        while (step && step !== anchor) {
          path.push(step);
          step = parent.get(step);
        }
        path.push(anchor);
        path.reverse();
        return path;
      }
      if (!parent.has(nxt)) {
        parent.set(nxt, cur);
        queue.push(nxt);
      }
    }
  }
  return members.length >= 2 ? [anchor, members[1], anchor] : [anchor];
}

/**
 * Build a pure Cycle Inspector projection for an active SCC and optional focused file.
 * @param {ReadonlyArray<CodeCycleScc>} sccs
 * @param {{ sccIndex?: number, focusPath?: string | null, showAllEdges?: boolean }} [state]
 */
export function buildCycleInspectorModel(sccs, state = {}) {
  if (!sccs.length) {
    return { empty: true, sccs: [], activeScc: null, loop: [], visibleEdges: [], hiddenEdges: 0 };
  }
  let activeIndex = state.sccIndex ?? 0;
  const focusPath = state.focusPath || null;
  if (focusPath) {
    const found = sccs.findIndex((s) => s.members.includes(focusPath));
    if (found >= 0) {
      activeIndex = found;
    }
  }
  activeIndex = Math.max(0, Math.min(sccs.length - 1, activeIndex));
  const activeScc = sccs[activeIndex];
  const loop =
    focusPath && activeScc.members.includes(focusPath)
      ? findRepresentativeCycleLoop(activeScc.members, activeScc.edges, focusPath)
      : activeScc.representativeLoop;
  const filteredEdges = focusPath
    ? activeScc.edges.filter((e) => e.source === focusPath || e.target === focusPath)
    : activeScc.edges;
  const limit = state.showAllEdges ? filteredEdges.length : MAX_DEFAULT_EDGES;
  const visibleEdges = filteredEdges.slice(0, limit);
  const hiddenEdges = Math.max(0, filteredEdges.length - visibleEdges.length);
  return {
    empty: false,
    sccs,
    activeIndex,
    activeScc,
    focusPath: focusPath && activeScc.members.includes(focusPath) ? focusPath : null,
    loop,
    visibleEdges,
    hiddenEdges,
    totalFilteredEdges: filteredEdges.length,
  };
}

/**
 * Render an interactive Code Cycle Inspector panel into `host`.
 * @param {Document} doc
 * @param {HTMLElement} host
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   sccs: ReadonlyArray<CodeCycleScc>,
 *   servedPathByRel: ReadonlyMap<string, string>,
 *   sccIndex: number,
 *   focusPath: string | null,
 *   showAllEdges: boolean,
 *   onSelectScc: (index: number) => void,
 *   onFocusFile: (path: string | null) => void,
 *   onShowAllEdges: () => void,
 *   onOpenFile: (servedPath: string) => void,
 *   onClose: () => void,
 * }} opts
 */
export function renderCycleInspector(doc, host, mb, opts) {
  host.textContent = "";
  const model = buildCycleInspectorModel(opts.sccs, {
    sccIndex: opts.sccIndex,
    focusPath: opts.focusPath,
    showAllEdges: opts.showAllEdges,
  });
  if (model.empty || !model.activeScc) {
    host.hidden = true;
    return () => {};
  }
  host.hidden = false;

  const panel = doc.createElement("div");
  panel.className = "ca-cycle-inspector";
  panel.setAttribute("role", "region");
  panel.setAttribute("aria-label", "Circular dependency inspector");

  const header = doc.createElement("div");
  header.className = "ca-cycle-header";

  const title = doc.createElement("h3");
  title.className = "section-heading ca-subheading";
  title.textContent = `Code Cycle Inspector (${model.sccs.length} ${model.sccs.length === 1 ? "cycle" : "cycles"})`;

  const closeBtn = doc.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "chip chip-clear";
  closeBtn.textContent = "Close";
  closeBtn.addEventListener("click", () => opts.onClose());
  header.append(title, closeBtn);
  panel.append(header);

  /** @type {(() => void) | null} */
  let unbindTabs = null;
  if (model.sccs.length > 1 && mb.filterControls) {
    const tabSlot = doc.createElement("div");
    tabSlot.className = "ca-cycle-tabs";
    tabSlot.innerHTML = mb.filterControls.groupHtml({
      key: "ca-cycle-scc",
      select: "one",
      layout: "joined",
      label: "Select dependency cycle",
      options: model.sccs.map((scc, idx) => ({
        value: String(idx),
        label: `Cycle ${idx + 1} (${scc.members.length})`,
      })),
      value: String(model.activeIndex),
    });
    unbindTabs = mb.filterControls.bind(tabSlot, {
      onChange(key, value) {
        if (key === "ca-cycle-scc") {
          const parsed = Number.parseInt(value, 10);
          if (Number.isFinite(parsed)) {
            opts.onSelectScc(parsed);
          }
        }
      },
    });
    panel.append(tabSlot);
  }

  // Shortest closed loop summary
  const loopRow = doc.createElement("div");
  loopRow.className = "ca-cycle-loop";
  const loopLabel = doc.createElement("span");
  loopLabel.className = "ca-cycle-loop-label";
  loopLabel.textContent = "Shortest loop:";
  loopRow.append(loopLabel);

  model.loop.forEach((rel, idx) => {
    if (idx > 0) {
      const sep = doc.createElement("span");
      sep.className = "ca-cycle-sep";
      sep.textContent = "->";
      loopRow.append(sep);
    }
    const served = opts.servedPathByRel.get(rel) ?? rel;
    const link = doc.createElement("button");
    link.type = "button";
    link.className = "ca-inline-file-link";
    link.textContent = rel.split("/").pop() ?? rel;
    link.setAttribute("data-tip-text", rel);
    link.addEventListener("click", () => opts.onOpenFile(served));
    loopRow.append(link);
  });
  panel.append(loopRow);

  // Focus file filter pill bar
  if (model.focusPath) {
    const focusBar = doc.createElement("div");
    focusBar.className = "ca-cycle-focus-bar";
    const note = doc.createElement("span");
    note.textContent = `Showing links touching ${model.focusPath}`;
    const clearBtn = doc.createElement("button");
    clearBtn.type = "button";
    clearBtn.className = "chip chip-clear";
    clearBtn.textContent = "All cycle links";
    clearBtn.addEventListener("click", () => opts.onFocusFile(null));
    focusBar.append(note, clearBtn);
    panel.append(focusBar);
  }

  // Directed edge table
  const wrap = doc.createElement("div");
  wrap.className = "ca-table-wrap";
  const table = doc.createElement("table");
  table.className = "data-grid ca-table ca-cycle-table";
  table.setAttribute("aria-label", "Directed imports inside circular dependency");
  const thead = doc.createElement("thead");
  const hrow = doc.createElement("tr");
  for (const h of ["Importer", "Target", "Kind"]) {
    const th = doc.createElement("th");
    th.scope = "col";
    th.textContent = h;
    hrow.append(th);
  }
  thead.append(hrow);
  table.append(thead);

  const tbody = doc.createElement("tbody");
  for (const edge of model.visibleEdges) {
    const tr = doc.createElement("tr");
    for (const rel of [edge.source, edge.target]) {
      const td = doc.createElement("td");
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "ca-inline-file-link";
      btn.textContent = rel;
      btn.addEventListener("click", () => opts.onOpenFile(opts.servedPathByRel.get(rel) ?? rel));
      td.append(btn);
      tr.append(td);
    }
    const kindTd = doc.createElement("td");
    kindTd.textContent =
      Array.isArray(edge.kinds) && edge.kinds.length ? edge.kinds.join(", ") : "imports";
    tr.append(kindTd);
    tbody.append(tr);
  }
  table.append(tbody);
  wrap.append(table);
  panel.append(wrap);

  if (model.hiddenEdges > 0) {
    const moreBtn = doc.createElement("button");
    moreBtn.type = "button";
    moreBtn.className = "btn ca-cycle-more-btn";
    moreBtn.textContent = `Show all ${model.totalFilteredEdges} links (${model.hiddenEdges} more)`;
    moreBtn.addEventListener("click", () => opts.onShowAllEdges());
    panel.append(moreBtn);
  }

  host.append(panel);
  return () => {
    unbindTabs?.();
  };
}
