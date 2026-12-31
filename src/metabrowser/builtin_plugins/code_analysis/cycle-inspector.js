// Pure Code Cycle Inspector model and dedicated collapsible Code Cycles section renderer.
// Uses Metabrowser's native section disclosure header, mb.filterControls dropdown chooser
// (menuGroupHtml) so 8+ cycles stay compact, true shortest closed loop discovery, and
// actionable edge ranking (loop edges -> reciprocal pairs -> import weight).

const MAX_DEFAULT_EDGES = 40;
const SHORTEST_LOOP_PROBE_CAP = 24;
let cycleSectionSeq = 0;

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
 *   size?: number,
 *   files: ReadonlyArray<string>,
 * }} BackendCycleRecord
 */

/**
 * @typedef {{
 *   id: number,
 *   members: string[],
 *   edges: GraphEdgeRecord[],
 *   representativeLoop: string[],
 *   subsystemLabel: string,
 *   edgesTruncated?: boolean,
 * }} CodeCycleScc
 */

/**
 * Derive a compact human-readable subsystem or pair label for an SCC.
 * @param {ReadonlyArray<string>} members
 */
export function cycleSubsystemLabel(members) {
  if (!members.length) {
    return "";
  }
  if (members.length === 2) {
    const a = members[0].split("/").pop() ?? members[0];
    const b = members[1].split("/").pop() ?? members[1];
    return `${a} / ${b}`;
  }
  const splitDirs = members.map((m) => {
    const parts = m.split("/");
    return parts.length > 1 ? parts.slice(0, -1) : [];
  });
  /** @type {string[]} */
  const prefix = [];
  const first = splitDirs[0];
  for (let i = 0; i < first.length; i += 1) {
    const seg = first[i];
    if (splitDirs.every((d) => d[i] === seg)) {
      prefix.push(seg);
    } else {
      break;
    }
  }
  if (prefix.length > 0) {
    const joined = prefix.join("/");
    return joined.length > 34 ? `.../${prefix.slice(-2).join("/")}` : `${joined}/`;
  }
  const topCounts = new Map();
  for (const m of members) {
    const top = m.includes("/") ? m.split("/")[0] : m;
    topCounts.set(top, (topCounts.get(top) ?? 0) + 1);
  }
  const best = [...topCounts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0];
  return best ? `${best[0]}/` : "";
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
 * Find the globally shortest closed loop inside an SCC (probing top-coupled nodes first).
 * @param {ReadonlyArray<string>} members
 * @param {ReadonlyArray<GraphEdgeRecord>} sccEdges
 * @returns {string[]}
 */
function findShortestSccLoop(members, sccEdges) {
  if (!members.length || !sccEdges.length) {
    return members.length >= 2 ? [members[0], members[1], members[0]] : [...members];
  }
  /** @type {Map<string, number>} */
  const deg = new Map();
  for (const e of sccEdges) {
    deg.set(e.source, (deg.get(e.source) ?? 0) + 1);
    deg.set(e.target, (deg.get(e.target) ?? 0) + 1);
  }
  const candidates = [...members]
    .sort((a, b) => (deg.get(b) ?? 0) - (deg.get(a) ?? 0) || a.localeCompare(b))
    .slice(0, SHORTEST_LOOP_PROBE_CAP);

  /** @type {string[] | null} */
  let best = null;
  for (const start of candidates) {
    const loop = findRepresentativeCycleLoop(members, sccEdges, start);
    if (loop.length >= 3 && (!best || loop.length < best.length)) {
      best = loop;
      if (best.length === 3) {
        // 2-node reciprocal loop (A -> B -> A) is minimal.
        break;
      }
    }
  }
  return best ?? findRepresentativeCycleLoop(members, sccEdges, members[0]);
}

/**
 * Rank directed edges within an SCC by actionability:
 *   1) Shortest representative loop edges
 *   2) Reciprocal pairs (A -> B where B -> A also exists)
 *   3) Higher reference weight, then deterministic path order
 * @param {ReadonlyArray<GraphEdgeRecord>} sccEdges
 * @param {ReadonlyArray<string>} loop
 * @returns {GraphEdgeRecord[]}
 */
function rankSccEdges(sccEdges, loop) {
  /** @type {Set<string>} */
  const loopEdgeKeys = new Set();
  for (let i = 0; i + 1 < loop.length; i += 1) {
    loopEdgeKeys.add(`${loop[i]}\0${loop[i + 1]}`);
  }
  /** @type {Set<string>} */
  const edgeKeys = new Set();
  for (const e of sccEdges) {
    edgeKeys.add(`${e.source}\0${e.target}`);
  }
  return [...sccEdges].sort((a, b) => {
    const aLoop = loopEdgeKeys.has(`${a.source}\0${a.target}`) ? 0 : 1;
    const bLoop = loopEdgeKeys.has(`${b.source}\0${b.target}`) ? 0 : 1;
    if (aLoop !== bLoop) {
      return aLoop - bLoop;
    }
    const aRecip = edgeKeys.has(`${a.target}\0${a.source}`) ? 0 : 1;
    const bRecip = edgeKeys.has(`${b.target}\0${b.source}`) ? 0 : 1;
    if (aRecip !== bRecip) {
      return aRecip - bRecip;
    }
    const wDiff = (Number(b.weight) || 1) - (Number(a.weight) || 1);
    if (wDiff !== 0) {
      return wDiff;
    }
    return a.source.localeCompare(b.source) || a.target.localeCompare(b.target);
  });
}

/**
 * Iterative Tarjan SCC + shortest representative closed loop over code edges,
 * optionally reconciled with full-graph backend `cycles` so truncated graphs never lose cycles.
 * @param {ReadonlyArray<GraphFileRecord>} files
 * @param {ReadonlyArray<GraphEdgeRecord>} edges
 * @param {ReadonlyArray<BackendCycleRecord> | null} [backendCycles]
 * @returns {CodeCycleScc[]}
 */
export function extractCodeCycleSccs(files, edges, backendCycles = null) {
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

  /** @type {Set<string>} */
  const coveredMembers = new Set();
  for (const comp of multiComps) {
    for (const m of comp) {
      coveredMembers.add(m);
    }
  }

  /** @type {Array<{ members: string[], edgesTruncated: boolean }>} */
  const combined = multiComps.map((members) => ({ members, edgesTruncated: false }));
  if (Array.isArray(backendCycles)) {
    for (const bc of backendCycles) {
      /** @type {string[]} */
      const members = Array.isArray(bc?.files)
        ? bc.files
            .filter((/** @type {unknown} */ p) => typeof p === "string" && p.length > 0)
            .sort()
        : [];
      if (members.length < 2) {
        continue;
      }
      if (members.some((/** @type {string} */ m) => coveredMembers.has(m))) {
        continue;
      }
      combined.push({ members, edgesTruncated: true });
    }
  }

  combined.sort(
    (a, b) => b.members.length - a.members.length || a.members[0].localeCompare(b.members[0]),
  );

  return combined.map(({ members, edgesTruncated }, id) => {
    const memberSet = new Set(members);
    const rawSccEdges = edges.filter(
      (e) => e && memberSet.has(e.source) && memberSet.has(e.target) && e.source !== e.target,
    );
    const representativeLoop = findShortestSccLoop(members, rawSccEdges);
    const rankedEdges = rankSccEdges(rawSccEdges, representativeLoop);
    return {
      id,
      members,
      edges: rankedEdges,
      representativeLoop,
      subsystemLabel: cycleSubsystemLabel(members),
      edgesTruncated: edgesTruncated || rawSccEdges.length === 0,
    };
  });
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
 * Format one dropdown option label for an SCC.
 * @param {CodeCycleScc} scc
 * @param {number} idx
 * @param {MetabrowserPublicSdk} mb
 */
function formatCycleOptionLabel(scc, idx, mb) {
  const hops = Math.max(2, scc.representativeLoop.length - 1);
  const scope = scc.subsystemLabel ? ` · ${scc.subsystemLabel}` : "";
  const fileCount = mb.formatInteger(scc.members.length);
  const linkCount = mb.formatInteger(scc.edges.length);
  return `Cycle ${idx + 1}: ${fileCount} files, ${linkCount} links (${hops}-hop)${scope}`;
}

/**
 * Build the calm 1-line summary shown beneath the Code Cycles heading when collapsed.
 * @param {ReadonlyArray<CodeCycleScc>} sccs
 * @param {MetabrowserPublicSdk} mb
 */
function buildCollapsedSummary(sccs, mb) {
  const totalFiles = sccs.reduce((acc, s) => acc + s.members.length, 0);
  const largest = sccs[0]?.members.length ?? 0;
  const tightCount = sccs.filter((s) => s.members.length <= 3).length;
  const parts = [
    `${mb.formatInteger(totalFiles)} ${totalFiles === 1 ? "file" : "files"} across ${mb.formatInteger(sccs.length)} circular dependency ${sccs.length === 1 ? "group" : "groups"}`,
    `Largest: ${mb.formatInteger(largest)} files`,
  ];
  if (tightCount > 0) {
    parts.push(
      `${mb.formatInteger(tightCount)} tight 2-3 file ${tightCount === 1 ? "loop" : "loops"}`,
    );
  }
  return parts.join(" · ");
}

/**
 * Render the dedicated collapsible Code Cycles section with a dropdown cycle selector.
 * @param {Document} doc
 * @param {HTMLElement} host
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   sccs: ReadonlyArray<CodeCycleScc>,
 *   servedPathByRel: ReadonlyMap<string, string>,
 *   open?: boolean,
 *   menuOpen?: boolean,
 *   sccIndex: number,
 *   focusPath: string | null,
 *   showAllEdges: boolean,
 *   onToggleOpen?: (open: boolean) => void,
 *   onMenuToggle?: (open: boolean) => void,
 *   onSelectScc: (index: number) => void,
 *   onFocusFile: (path: string | null) => void,
 *   onShowAllEdges: () => void,
 *   onOpenFile: (servedPath: string) => void,
 *   onClose?: () => void,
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

  const isOpen = opts.open !== false;
  const bodyId = `ca-cycles-body-${++cycleSectionSeq}`;
  const menuId = `ca-cycle-scc-menu-${cycleSectionSeq}`;

  const section = doc.createElement("section");
  section.className = `ca-section ca-cycles-section${isOpen ? "" : " ca-cycles-collapsed"}`;
  section.setAttribute("data-section", "cycles");
  section.setAttribute("aria-label", "Code Cycles");

  const heading = doc.createElement("h2");
  heading.className = "section-heading";
  const trigger = doc.createElement("button");
  trigger.type = "button";
  trigger.className = "section-disclosure-trigger disclosure-toggle ca-cycles-trigger";
  trigger.setAttribute("aria-expanded", String(isOpen));
  trigger.setAttribute("aria-controls", bodyId);
  const cycleCount = mb.formatInteger(model.sccs.length);
  trigger.innerHTML = `<span>Code Cycles</span><span class="heading-tally"> <span class="heading-tally-dot" aria-hidden="true">·</span> <span class="heading-tally-figure">${cycleCount}</span></span>`;
  trigger.addEventListener("click", () => {
    if (typeof opts.onToggleOpen === "function") {
      opts.onToggleOpen(!isOpen);
    } else if (isOpen && typeof opts.onClose === "function") {
      opts.onClose();
    }
  });
  heading.append(trigger);
  section.append(heading);

  if (!isOpen) {
    const summary = doc.createElement("p");
    summary.className = "ca-section-note ca-cycles-summary";
    summary.textContent = buildCollapsedSummary(model.sccs, mb);
    section.append(summary);
    host.append(section);
    return () => {};
  }

  const body = doc.createElement("div");
  body.className = "ca-cycle-inspector ca-cycles-body";
  body.id = bodyId;
  body.setAttribute("role", "region");
  body.setAttribute("aria-label", "Circular dependency inspector");

  // Top controls bar: dropdown cycle chooser + summary stats
  const controlsRow = doc.createElement("div");
  controlsRow.className = "ca-cycle-header";

  /** @type {(() => void) | null} */
  let unbindChooser = null;
  if (model.sccs.length > 1 && mb.filterControls) {
    const chooserSlot = doc.createElement("div");
    chooserSlot.className = "ca-cycle-chooser";
    const firstLabel = formatCycleOptionLabel(model.sccs[0], 0, mb);
    chooserSlot.innerHTML = mb.filterControls.menuGroupHtml({
      key: "ca-cycle-scc",
      label: "Cycle",
      select: "one",
      menuId,
      anyLabel: firstLabel,
      anyValue: "0",
      open: Boolean(opts.menuOpen),
      value: String(model.activeIndex),
      options: model.sccs.slice(1).map((scc, idx) => ({
        value: String(idx + 1),
        label: formatCycleOptionLabel(scc, idx + 1, mb),
      })),
    });
    unbindChooser = mb.filterControls.bind(chooserSlot, {
      onMenuToggle(key, open) {
        if (key === "ca-cycle-scc") {
          opts.onMenuToggle?.(open);
        }
      },
      onMenuPick(key, value) {
        if (key === "ca-cycle-scc") {
          const parsed = !value ? 0 : Number.parseInt(value, 10);
          if (Number.isFinite(parsed)) {
            opts.onSelectScc(parsed);
          }
        }
      },
    });
    controlsRow.append(chooserSlot);
  } else {
    const singleLabel = doc.createElement("span");
    singleLabel.className = "ca-cycle-single-label";
    singleLabel.textContent = formatCycleOptionLabel(model.activeScc, 0, mb);
    controlsRow.append(singleLabel);
  }

  const metaNote = doc.createElement("span");
  metaNote.className = "ca-cycle-meta";
  metaNote.textContent = `${mb.formatInteger(model.activeScc.members.length)} files · ${mb.formatInteger(model.activeScc.edges.length)} directed links`;
  controlsRow.append(metaNote);

  body.append(controlsRow);

  // Shortest closed loop summary (click path to open; click Focus to filter links in place)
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
  body.append(loopRow);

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
    body.append(focusBar);
  }

  if (model.activeScc.edgesTruncated && model.visibleEdges.length === 0) {
    const note = doc.createElement("p");
    note.className = "ca-section-note";
    note.textContent =
      "Directed links for this cycle were outside the bounded graph view; member files are listed below.";
    body.append(note);
    const list = doc.createElement("div");
    list.className = "ca-cycle-member-list";
    for (const rel of model.activeScc.members.slice(0, MAX_DEFAULT_EDGES)) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "ca-inline-file-link";
      btn.textContent = rel;
      btn.addEventListener("click", () => opts.onOpenFile(opts.servedPathByRel.get(rel) ?? rel));
      list.append(btn);
    }
    body.append(list);
  } else {
    // Directed edge table (ordered: shortest loop -> reciprocal pairs -> import weight)
    const wrap = doc.createElement("div");
    wrap.className = "ca-table-wrap";
    const table = doc.createElement("table");
    table.className = "data-grid ca-table ca-cycle-table";
    table.setAttribute("aria-label", "Directed imports inside circular dependency");
    const thead = doc.createElement("thead");
    const hrow = doc.createElement("tr");
    for (const [label, cls] of [
      ["Importer", ""],
      ["Target", ""],
      ["Refs", "data-num"],
      ["Kind", ""],
      ["Filter", ""],
    ]) {
      const th = doc.createElement("th");
      th.scope = "col";
      if (cls) {
        th.className = cls;
      }
      th.textContent = label;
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
      const refsTd = doc.createElement("td");
      refsTd.className = "data-num";
      refsTd.textContent = mb.formatInteger(Math.max(1, Number(edge.weight) || 1));
      tr.append(refsTd);

      const kindTd = doc.createElement("td");
      kindTd.textContent =
        Array.isArray(edge.kinds) && edge.kinds.length ? edge.kinds.join(", ") : "imports";
      tr.append(kindTd);

      const filterTd = doc.createElement("td");
      const isFocused = model.focusPath === edge.source;
      const focusBtn = doc.createElement("button");
      focusBtn.type = "button";
      focusBtn.className = "chip ca-cycle-focus-btn";
      focusBtn.textContent = isFocused ? "Focused" : "Focus";
      focusBtn.setAttribute(
        "data-tip-text",
        isFocused ? "Show all links in this cycle" : `Show only links touching ${edge.source}`,
      );
      focusBtn.addEventListener("click", () => opts.onFocusFile(isFocused ? null : edge.source));
      filterTd.append(focusBtn);
      tr.append(filterTd);

      tbody.append(tr);
    }
    table.append(tbody);
    wrap.append(table);
    body.append(wrap);

    if (model.hiddenEdges > 0) {
      const moreBtn = doc.createElement("button");
      moreBtn.type = "button";
      moreBtn.className = "btn ca-cycle-more-btn";
      moreBtn.textContent = `Show all ${mb.formatInteger(model.totalFilteredEdges)} links (${mb.formatInteger(model.hiddenEdges)} more)`;
      moreBtn.addEventListener("click", () => opts.onShowAllEdges());
      body.append(moreBtn);
    }
  }

  section.append(body);
  host.append(section);
  return () => {
    unbindChooser?.();
  };
}
