// The Rendered view of a changed YAML or JSON file: the shared Values grid
// (`table.data-grid.structured-node-grid`, static/structured-node-table.js), drawn from
// the server's merged tree (`structured-diff-v1`, diff/structured_projection.py), with
// each changed row marked in the gutter Markdown frontmatter uses. A YAML or JSON file
// renders with the same grid vocabulary across the main file view, Markdown frontmatter
// diffs, and structured diffs.
//
// Paths are positional, as structured-tree.js's are: the root's entries are "$", "$~2",
// and so on, and each child appends "/" and its position among its parent's merged
// entries. A removed key and the added key of the same name have two paths, and a path
// is as long as the tree is deep, whatever its keys hold (mb-8274 review B1 and A14).
//
// One difference from the file view (review D7): an item of a modified list reads `-`,
// where the file view gives its index (`0`). The two sides number a changed list's items
// differently, so neither side's index names the item. Inside a whole added, removed, or
// unchanged value there is one side, and its items keep their indexes as the file view
// draws them.

/** @typedef {"context" | "modified" | "added" | "removed"} Change */
/** @typedef {"yaml" | "json"} StructuredFormat */
/** @typedef {{
 *   key?: string, change: Change, value?: unknown, text?: string,
 *   type?: "map" | "list", entries?: Entry[]
 * }} Entry */
/** @typedef {MetabrowserStructuredTreeRow} Row */
/** @typedef {Pick<MetabrowserStructuredExports, "materializeRows" | "calculateOptimalExpansion" | "formatValue" | "generateStructuredPreview" | "expansion">} TreeHelpers */
/** @typedef {{open: Set<string>, shown: Map<string, number>, tree: TreeHelpers, current: boolean, excerpt: boolean}} View
 *   *current*: the new version alone, every removed entry left out (`diffRows`). */

// Rows the first draw mounts. In document order, a modified mapping or list opens while
// its page of rows fits, and a whole added or removed value opens as the file view would
// open it (structured-tree.js `EXPANSION`) while its rows fit; what does not fit stays
// closed, with its change and a preview. These counts are of rows at the first draw. The
// 582 ready answers of this repository's history (explorations/structured-diff/measure.py's
// pairs), opened by initialExpansion as if the budget were unbounded, draw p50 75, p90 432
// and p99 741 rows; all but two fit, and those two, which would draw 1,452 and 1,568 rows,
// open their first 1,000 (2026-11-18, mb-8274 review E4). Round 1 opened every change
// whole, and its largest real answer drew 2,077 rows (review C). Drawing N rows in
// headless Chrome 152 to the next frame (Apple M1 Pro, 10 cores, load average 115 to 117,
// 2026-11-18; medians of 3, `STRUCTURED_SWEEP=1` in tests/dom/diff-structured-chrome.mjs):
// 1,000 rows of numbers, strings or open records took 24 to 30 ms, and of closed records,
// each drawing its preview, 80 ms; 2,000 rows took 52 to 61 ms and 161 ms. Review A5's
// answer of 39,962 rows took 1.6 s to mount and again on every click.
export const ROW_BUDGET = 1_000;
// Children an open container draws at a time. A "more" row stands for the rest and
// draws the next page on a click; in a modified mapping or list it counts the changed
// entries it holds. Measured with ROW_BUDGET: 500 rows took 20 to 21 ms to the next
// frame, and 42 ms as closed records, whether mounted or inserted below a row as a click
// inserts them.
export const PAGE = 500;

const DEFAULT_INLINE_PREVIEW_WIDTH = 80;
// YAML 1.2 Core Schema implicit non-string scalars and flow/indicator punctuation
// (`_ValuesPreview.yaml_needs_quotes` in structured_nodes.py).
const YAML_FLOW_PUNCT = /[[\]{},]|:\s|\s#/;
const YAML_START_INDICATOR = /^[?:#&*!|>'"%@`]/;
const YAML_IMPLICIT_SCALAR =
  /^(?:null|Null|NULL|~|true|True|TRUE|false|False|FALSE|[-+]?(?:0|[1-9][0-9]*)|0o[0-7]+|0x[0-9a-fA-F]+|[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$/;

/** @param {unknown} value @returns {value is {version: string, status: string, format: StructuredFormat, root: Entry[], source_only: boolean}} */
export function isStructuredProjection(value) {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const answer = /** @type {Record<string, unknown>} */ (value);
  return (
    answer.version === "structured-diff-v1" &&
    answer.status === "ready" &&
    (answer.format === "yaml" || answer.format === "json") &&
    typeof answer.source_only === "boolean" &&
    Array.isArray(answer.root) &&
    answer.root.every(isEntry)
  );
}

/** @param {unknown} value @returns {value is Entry} */
function isEntry(value) {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const entry = /** @type {Record<string, unknown>} */ (value);
  if (entry.key !== undefined && typeof entry.key !== "string") {
    return false;
  }
  if (entry.text !== undefined && typeof entry.text !== "string") {
    return false;
  }
  if (entry.change === "modified") {
    return (
      (entry.type === "map" || entry.type === "list") &&
      Array.isArray(entry.entries) &&
      entry.entries.every(isEntry)
    );
  }
  return (
    (entry.change === "context" || entry.change === "added" || entry.change === "removed") &&
    "value" in entry
  );
}

/**
 * The new side's value of a modified entry, which its row previews while it is closed.
 * @param {Entry} entry
 * @returns {unknown}
 */
function newValue(entry) {
  if (entry.change !== "modified") {
    return entry.value;
  }
  const shown = (entry.entries ?? []).filter((child) => child.change !== "removed");
  if (entry.type === "list") {
    return shown.map(newValue);
  }
  return Object.fromEntries(shown.map((child) => [child.key ?? "", newValue(child)]));
}

/** @param {unknown} value @returns {value is object} */
function isContainer(value) {
  return value !== null && typeof value === "object";
}

/** @param {object} value */
function childCount(value) {
  return Array.isArray(value) ? value.length : Object.keys(value).length;
}

/** @param {Entry[]} root */
function rootPaths(root) {
  return root.map((_, index) => (index === 0 ? "$" : `$~${index + 1}`));
}

/** @param {unknown} value */
function escHtml(value) {
  if (value === null || value === undefined) {
    return "";
  }
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Control characters other than LF (which renders as a visible line break in changed values).
 * @param {string} value
 */
function hasNonNewlineControl(value) {
  for (let index = 0; index < value.length; index++) {
    const code = value.charCodeAt(index);
    if ((code < 0x20 && code !== 0x0a) || code === 0x7f) {
      return true;
    }
  }
  return false;
}

/** @param {string} value */
function yamlNeedsQuotes(value) {
  return (
    value.length === 0 ||
    YAML_START_INDICATOR.test(value) ||
    value === "..." ||
    value === "---" ||
    value === "-" ||
    value.startsWith("- ") ||
    /^[ \t]|[ \t]$/.test(value) ||
    value.endsWith(":") ||
    hasNonNewlineControl(value) ||
    YAML_FLOW_PUNCT.test(value) ||
    YAML_IMPLICIT_SCALAR.test(value)
  );
}

/**
 * Format a scalar value to match `structured-node-table.js`: plain YAML strings when
 * unambiguous, quoted strings for JSON or ambiguous YAML, and `tree.formatValue` for
 * booleans, numbers, and null.
 * @param {unknown} value
 * @param {StructuredFormat | undefined} format
 * @param {TreeHelpers} tree
 * @returns {{text: string, colorClass: string}}
 */
function formatScalar(value, format, tree) {
  if (typeof value === "string" && format === "yaml" && !yamlNeedsQuotes(value)) {
    return { text: value, colorClass: "tok-string" };
  }
  return tree.formatValue(value);
}

/**
 * Render syntax-colored inline preview spans from `generateStructuredPreview` parts.
 * @param {ReadonlyArray<{kind: string, text: string, colorClass?: string}>} parts
 */
function renderPreviewParts(parts) {
  let html = "";
  for (const part of parts) {
    switch (part.kind) {
      case "bracket":
      case "punct":
        html += `<span class="tok-punct">${escHtml(part.text)}</span>`;
        break;
      case "key":
        html += `<span class="tok-key">${escHtml(part.text)}</span>`;
        break;
      case "value":
        html += `<span class="${escHtml(part.colorClass || "tok-string")}">${escHtml(part.text)}</span>`;
        break;
      case "nested":
        html += `<span class="tok-summary">${escHtml(part.text)}</span>`;
        break;
      case "more":
        html += `<span class="tok-meta">${escHtml(part.text)}</span>`;
        break;
      default:
        html += escHtml(part.text || "");
    }
  }
  return html;
}

/**
 * Exact indentation clamp used by `structured-node-table.js` (`cellContent`).
 * @param {number} depth
 */
function indentAttr(depth) {
  if (depth <= 0) {
    return "";
  }
  const indent = `calc(var(--panel-cell-padding-inline) + ${depth} * var(--tree-indent))`;
  const available =
    "calc(100% - var(--panel-cell-padding-inline) - var(--icon-btn-size) - var(--tree-indent))";
  return ` style="padding-inline-start:clamp(var(--panel-cell-padding-inline), ${indent}, ${available});"`;
}

/**
 * Whether a single root container opens on mount and omits its synthetic wrapper row so
 * top-level fields sit at depth 0, matching the main file Values view.
 * @param {Entry[]} root
 * @param {ReadonlySet<string>} open
 */
function isUnwrappedRoot(root, open) {
  if (root.length !== 1 || root[0].key !== undefined || !open.has("$")) {
    return false;
  }
  const entry = root[0];
  if (entry.change === "modified") {
    return (entry.entries?.length ?? 0) > 0;
  }
  return isContainer(entry.value) && childCount(entry.value) > 0;
}

/**
 * Column headers for `<thead>`, matching `structured-node-table.js:797-806`.
 * @param {Entry[]} root
 * @returns {string[]}
 */
function columnHeaders(root) {
  if (root.length === 1 && root[0].key === undefined) {
    const entry = root[0];
    if (entry.change === "modified") {
      return (entry.entries?.length ?? 0) > 0
        ? [entry.type === "list" ? "Index" : "Field", "Value"]
        : ["Value"];
    }
    if (isContainer(entry.value) && childCount(entry.value) > 0) {
      return [Array.isArray(entry.value) ? "Index" : "Field", "Value"];
    }
    return ["Value"];
  }
  const hasField = root.some(
    (entry) =>
      entry.key !== undefined ||
      entry.change === "modified" ||
      (isContainer(entry.value) && childCount(entry.value) > 0),
  );
  if (!hasField) {
    return ["Value"];
  }
  const allLists = root.every(
    (entry) =>
      entry.key === undefined &&
      (entry.change === "modified"
        ? entry.type === "list"
        : !isContainer(entry.value) || Array.isArray(entry.value)),
  );
  return [allLists ? "Index" : "Field", "Value"];
}

/**
 * Render one Values-grid `<tr>` for *row* using the shared `.structured-node-grid`
 * classes from `static/styles.css`.
 * @param {Row} row
 * @param {{
 *   tree: TreeHelpers,
 *   hasFieldCol: boolean,
 *   depthOffset?: number,
 *   format?: StructuredFormat,
 *   animateDisclosure?: boolean,
 * }} options
 * @returns {string}
 */
export function renderRowHtml(row, options) {
  const depth = Math.max(0, row.level - (options.depthOffset ?? 0));
  let rowClass = "diff-structured-row";
  if (row.change === "added" || row.change === "removed" || row.change === "modified") {
    rowClass += ` diff-structured-${row.change}`;
  }
  if (row.kind === "more") {
    rowClass += " diff-structured-more";
    const changed = row.changed ? `, ${row.changed} changed` : "";
    const summary = `${row.hidden ?? 0} more${changed}`;
    const span = options.hasFieldCol ? ' colspan="2"' : "";
    return (
      `<tr class="${rowClass}" data-path="${escHtml(row.path)}">` +
      `<td${span}><div class="structured-row-content"${indentAttr(depth)}>` +
      '<div class="structured-page-controls"><span class="structured-page-continuation">' +
      '<span class="structured-branch-count" aria-hidden="true">…</span>' +
      `<button type="button" class="btn diff-structured-more-btn" aria-label="${escHtml(`More… (${summary})`)}">More…</button>` +
      `<span class="structured-branch-count">${escHtml(summary)}</span>` +
      "</span></div></div></td></tr>"
    );
  }

  const changeLabel =
    row.change === "added"
      ? '<span class="sr-only">Added: </span>'
      : row.change === "removed"
        ? '<span class="sr-only">Removed: </span>'
        : "";

  let valueHtml = "";
  if ((row.kind === "kv" || row.kind === "item") && typeof row.text === "string") {
    // A number JSON spells past what a double keeps, as the diff's answer gives it.
    valueHtml = `<span class="structured-node-text tok-number">${escHtml(row.text)}</span>`;
  } else if (row.kind === "kv" || row.kind === "item") {
    const fv = formatScalar(row.value, options.format, options.tree);
    valueHtml = `<span class="structured-node-text ${escHtml(fv.colorClass)}">${escHtml(fv.text)}</span>`;
  } else if (row.kind === "removed") {
    valueHtml = '<span class="structured-node-text tok-meta">removed</span>';
  } else if (row.kind === "empty") {
    valueHtml = `<span class="structured-node-text tok-summary">${row.isArray ? "[]" : "{}"}</span>`;
  } else if (row.kind === "open") {
    const expanded = row.expanded === true;
    const unit = row.isArray ? "item" : "key";
    const count = `${row.childCount ?? 0} ${unit}${row.childCount === 1 ? "" : "s"}`;
    const rawSubject =
      row.key !== null && row.key !== undefined
        ? row.isArrayIndex
          ? `item ${row.key}`
          : row.key || '""'
        : row.isArrayIndex
          ? "item"
          : "value";
    const subject =
      rawSubject.length > DEFAULT_INLINE_PREVIEW_WIDTH
        ? `${rawSubject.slice(0, DEFAULT_INLINE_PREVIEW_WIDTH)}…`
        : rawSubject;
    let previewHtml = "";
    let previewText = "";
    if (!expanded) {
      const preview = options.tree.generateStructuredPreview(row.value, {
        maxWidth: DEFAULT_INLINE_PREVIEW_WIDTH,
      });
      previewHtml = renderPreviewParts(preview.parts);
      previewText = preview.parts.map((part) => part.text).join("");
    }
    const toggleState =
      (expanded ? " expanded" : "") +
      (options.animateDisclosure ? " structured-disclosure-changed" : "");
    const label = expanded
      ? `Collapse ${subject}: (${count})`
      : `Expand ${subject}: ${previewText} (${count})`;
    const chevron =
      typeof window !== "undefined"
        ? window.metabrowser?.icons?.toggle || (window.MetabrowserIcons?.toggle ?? "")
        : "";
    valueHtml =
      `<button type="button" class="structured-branch-toggle disclosure-toggle${toggleState}" aria-expanded="${String(expanded)}" aria-label="${escHtml(label)}">` +
      `<span class="structured-branch-preview"${expanded ? " hidden" : ""}>${previewHtml}</span>` +
      `<span class="structured-branch-count">(${escHtml(count)})</span>` +
      `<span class="structured-branch-chevron" aria-hidden="true">${chevron}</span>` +
      "</button>";
  }

  if (!options.hasFieldCol) {
    return (
      `<tr class="${rowClass}" data-path="${escHtml(row.path)}">` +
      `<td><div class="structured-row-content"${indentAttr(depth)}>${changeLabel}` +
      `<span class="structured-node-cell">${valueHtml}</span></div></td></tr>`
    );
  }

  let keyHtml = "";
  if (row.key !== null && row.key !== undefined) {
    if (row.isArrayIndex) {
      keyHtml = `<span class="structured-node-text">${escHtml(row.key)}</span>`;
    } else {
      const displayed = row.key === "" ? '""' : row.key;
      keyHtml = `<span class="structured-node-text tok-key">${escHtml(displayed)}</span>`;
    }
  } else if (row.isArrayIndex) {
    keyHtml = '<span class="structured-node-text tok-punct">-</span>';
  }

  return (
    `<tr class="${rowClass}" data-path="${escHtml(row.path)}">` +
    `<th scope="row"><div class="structured-row-content"${indentAttr(depth)}>${changeLabel}${keyHtml}</div></th>` +
    `<td><div class="structured-row-content"><span class="structured-node-cell">${valueHtml}</span></div></td>` +
    "</tr>"
  );
}

/**
 * The paths a merged tree opens on its first draw, within `ROW_BUDGET` rows: modified
 * mappings and lists, and inside a whole added or removed value what the file view would
 * open. Unchanged values stay closed, as a fold of unchanged blocks does in a Markdown
 * file, and so does a whole value whose root holds more than the file view opens.
 * @param {Entry[]} root
 * @param {TreeHelpers} tree
 * @returns {Set<string>}
 */
export function initialExpansion(root, tree) {
  const { maxLines, maxExpandThreshold } = tree.expansion;
  /** @type {Set<string>} */
  const open = new Set();
  let rows = root.length;
  /** @param {Entry} entry @param {string} path */
  const visit = (entry, path) => {
    if (entry.change === "modified") {
      const children = entry.entries ?? [];
      const drawn = Math.min(children.length, PAGE);
      const cost = drawn + (drawn < children.length ? 1 : 0);
      if (rows + cost > ROW_BUDGET) {
        return;
      }
      open.add(path);
      rows += cost;
      for (let index = 0; index < drawn; index++) {
        visit(children[index], `${path}/${index}`);
      }
      return;
    }
    if (entry.change === "context" || !isContainer(entry.value)) {
      return;
    }
    const remaining = Math.min(maxLines, ROW_BUDGET - rows);
    const count = childCount(entry.value);
    if (count === 0 || count > maxExpandThreshold || count > remaining) {
      return;
    }
    const inner = tree.calculateOptimalExpansion(entry.value, {
      maxLines: remaining,
      maxExpandThreshold,
    });
    const cost = tree.materializeRows(entry.value, inner, { limit: PAGE }).length - 1;
    if (cost > remaining) {
      return;
    }
    rows += cost;
    for (const each of inner) {
      open.add(path + each.slice(1));
    }
  };
  rootPaths(root).forEach((path, index) => {
    visit(root[index], path);
  });
  return open;
}

/**
 * Copy materialized single-side rows, restoring each inner array scalar's positional
 * index as its key so Values-grid index rows display `0`, `1`, ... like the file view.
 * @param {Row[]} materialized
 * @param {string} rootPath
 * @param {Change} change
 * @param {Row[]} rows
 */
function pushSingleSideRows(materialized, rootPath, change, rows) {
  for (const row of materialized) {
    const key =
      row.key === null && row.isArrayIndex && row.path !== rootPath
        ? row.path.slice(row.path.lastIndexOf("/") + 1)
        : row.key;
    rows.push({ ...row, key, change });
  }
}

/**
 * An entry's rows at *path*, with its view's open paths open and its pages drawn. In
 * Current a removed entry has none, and a page counts the entries Current draws.
 * @param {Entry} entry
 * @param {string} path
 * @param {number} level
 * @param {boolean} item
 * @param {View} view
 * @param {Row[]} rows
 */
function entryRows(entry, path, level, item, view, rows) {
  if (!drawsEntry(entry, view)) {
    return;
  }
  const key = entry.key ?? null;
  if (view.excerpt && entry.change === "removed") {
    rows.push({ path, level, key, isArrayIndex: item, kind: "removed", change: "removed" });
    return;
  }
  if (entry.change === "modified") {
    const children = entry.entries ?? [];
    const list = entry.type === "list";
    const expanded = view.open.has(path);
    rows.push({
      path,
      level,
      kind: "open",
      key,
      isArrayIndex: item,
      isArray: list,
      childCount: children.filter((child) => child.change !== "removed").length,
      expanded,
      ...(expanded ? {} : { value: newValue(entry) }),
      change: "modified",
    });
    if (!expanded) {
      return;
    }
    // Positions stay the merged tree's, so a path names the same entry in Diff and Current.
    /** @param {Entry} child */
    const drawsIn = (child) => drawsEntry(child, view);
    const limit = view.shown.get(path) ?? PAGE;
    let index = 0;
    for (let drawn = 0; index < children.length && drawn < limit; index++) {
      if (drawsIn(children[index])) {
        entryRows(children[index], `${path}/${index}`, level + 1, list, view, rows);
        drawn++;
      }
    }
    let hidden = 0;
    let changed = 0;
    for (; index < children.length; index++) {
      if (drawsIn(children[index])) {
        hidden++;
        changed += children[index].change === "context" ? 0 : 1;
      }
    }
    if (hidden > 0) {
      rows.push({
        path: `${path}/+`,
        level: level + 1,
        kind: "more",
        key: null,
        isArrayIndex: false,
        hidden,
        changed,
        ...(changed ? { change: "modified" } : {}),
      });
    }
    return;
  }
  const value = view.tree.materializeRows(entry.value, view.open, {
    path,
    level,
    key,
    isArrayIndex: item,
    limit: PAGE,
    shown: view.shown,
  });
  pushSingleSideRows(value, path, entry.change, rows);
  if (typeof entry.text === "string" && !isContainer(entry.value)) {
    rows[rows.length - 1].text = entry.text;
  }
}

/** @param {Entry} entry @param {View} view */
function drawsEntry(entry, view) {
  return view.excerpt ? entry.change !== "context" : !view.current || entry.change !== "removed";
}

/**
 * Draw the merged tree with each open container's children paged. Excerpt keeps only
 * changes and their ancestors and represents a removed entry with a marker.
 * @param {Entry[]} root
 * @param {Set<string>} open
 * @param {TreeHelpers} tree
 * @param {Map<string, number>} [shown]
 * @param {boolean} [current]
 * @param {boolean} [excerpt]
 * @returns {Row[]}
 */
export function diffRows(root, open, tree, shown = new Map(), current = false, excerpt = false) {
  /** @type {View} */
  const view = { open, shown, tree, current, excerpt };
  /** @type {Row[]} */
  const rows = [];
  rootPaths(root).forEach((path, index) => {
    entryRows(root[index], path, 0, false, view, rows);
  });
  return rows;
}

/**
 * The rows of the container drawn as *anchor*, the anchor's own row first: an entry of
 * the merged tree, or a mapping or list inside a whole value.
 * @param {Entry[]} root
 * @param {Row} anchor
 * @param {View} view
 * @returns {Row[]}
 */
function subtreeRows(root, anchor, view) {
  const [head, ...steps] = anchor.path.split("/");
  let entry = root[head === "$" ? 0 : Number(head.slice(2)) - 1];
  /** @type {unknown} */
  let value;
  let inside = false;
  for (const step of steps) {
    const position = Number(step);
    if (!inside && entry.change === "modified") {
      entry = (entry.entries ?? [])[position];
      continue;
    }
    if (!inside) {
      value = entry.value;
      inside = true;
    }
    const node = /** @type {Record<string, unknown>} */ (value);
    value = Array.isArray(node) ? node[position] : node[Object.keys(node)[position]];
  }
  /** @type {Row[]} */
  const rows = [];
  if (!inside) {
    entryRows(entry, anchor.path, anchor.level, anchor.isArrayIndex, view, rows);
    return rows;
  }
  const materialized = view.tree.materializeRows(value, view.open, {
    path: anchor.path,
    level: anchor.level,
    key: anchor.key,
    isArrayIndex: anchor.isArrayIndex,
    limit: PAGE,
    shown: view.shown,
  });
  pushSingleSideRows(materialized, anchor.path, entry.change, rows);
  return rows;
}

/** @param {Row} a @param {Row} b */
function sameRow(a, b) {
  return (
    a.path === b.path && a.kind === b.kind && a.expanded === b.expanded && a.hidden === b.hidden
  );
}

/**
 * Draw a merged tree into *container*, which the caller has emptied, using the shared
 * Values grid (`table.data-grid.structured-node-grid`). A closed branch opens on a click,
 * as in the file view, and a "more" row draws the next page; either replaces only the
 * `<tr>` rows of the container it changes.
 * @param {HTMLElement} container
 * @param {Entry[]} root
 * @param {TreeHelpers} tree
 * @param {{format?: StructuredFormat, sourceOnly?: boolean, current?: boolean, excerpt?: boolean}} [options]
 *   *format*: `"yaml"` or `"json"`, controlling scalar string quoting. *sourceOnly*: the
 *   answer's `source_only`, said in one line above the grid. *current*: open showing the
 *   new version alone (`setCurrent`).
 * @returns {{dispose: () => void, setCurrent: (next: boolean, excerpt?: boolean) => void}}
 */
export function mountStructuredDiff(container, root, tree, options = {}) {
  /** @type {View} */
  const view = {
    open: initialExpansion(root, tree),
    shown: new Map(),
    tree,
    current: options.current === true,
    excerpt: options.excerpt === true,
  };
  const unwrapRoot = isUnwrappedRoot(root, view.open);
  const depthOffset = unwrapRoot ? 1 : 0;
  const headers = columnHeaders(root);
  const hasFieldCol = headers.length > 1;
  /** @param {Row[]} allRows */
  const visible = (allRows) => {
    if (
      unwrapRoot &&
      allRows[0]?.path === "$" &&
      allRows[0]?.kind === "open" &&
      allRows[0]?.expanded
    ) {
      if (allRows.length > 1) {
        return allRows.slice(1);
      }
      return [{ ...allRows[0], kind: "empty" }];
    }
    return allRows;
  };
  /** @param {Row[]} list @param {string | null} [toggledPath] */
  const html = (list, toggledPath = null) =>
    list
      .map((row) =>
        renderRowHtml(row, {
          tree,
          hasFieldCol,
          depthOffset,
          format: options.format,
          animateDisclosure: row.path === toggledPath,
        }),
      )
      .join("");

  const table = document.createElement("table");
  table.className = "data-grid structured-node-grid diff-structured-grid";
  table.tabIndex = -1;
  const thead = document.createElement("thead");
  const headerRow = document.createElement("tr");
  for (const title of headers) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = title;
    headerRow.append(cell);
  }
  thead.append(headerRow);
  const tbody = document.createElement("tbody");
  let rows = visible(diffRows(root, view.open, tree, view.shown, view.current, view.excerpt));
  tbody.innerHTML = html(rows);
  table.append(thead, tbody);

  /**
   * Redraw the container drawn at rows[at] (or the unwrapped root when *at* is -1),
   * replacing only the `<tr>` rows that differ.
   * @param {number} at
   * @param {string | null} toggledPath Only the branch whose expansion changed animates.
   */
  const redraw = (at, toggledPath) => {
    const unwrapped = at < 0;
    const base = unwrapped ? 0 : at;
    let end = unwrapped ? rows.length : at + 1;
    if (!unwrapped) {
      const anchor = rows[at];
      while (end < rows.length && rows[end].level > anchor.level) {
        end++;
      }
    }
    const fresh = unwrapped
      ? visible(diffRows(root, view.open, tree, view.shown, view.current, view.excerpt))
      : subtreeRows(root, rows[at], view);
    let same = 0;
    while (base + same < end && same < fresh.length && sameRow(rows[base + same], fresh[same])) {
      same++;
    }
    const start = base + same;
    /** @type {Element | null} */
    let node = tbody.children[start] ?? null;
    /** @type {Element[]} */
    const stale = [];
    for (let index = start; index < end && node; index++) {
      stale.push(node);
      node = node.nextElementSibling;
    }
    const restoreFocus = stale.some((each) => each.contains(document.activeElement));
    const added = html(fresh.slice(same), toggledPath);
    if (node) {
      node.insertAdjacentHTML("beforebegin", added);
    } else {
      tbody.insertAdjacentHTML("beforeend", added);
    }
    for (const each of stale) {
      each.remove();
    }
    rows = rows.slice(0, start).concat(fresh.slice(same), rows.slice(end));
    if (toggledPath !== null && !unwrapped) {
      const toggle = tbody.children[at]?.querySelector?.(".structured-branch-toggle");
      // Resolve the inserted glyph's starting style once, then retire its marker so
      // hiding and showing a retained tab cannot replay that interaction.
      toggle?.querySelector?.(".toggle-chevron")?.getAnimations?.();
      toggle?.classList.remove("structured-disclosure-changed");
    }
    if (restoreFocus) {
      const lastInserted = start + fresh.length - same - 1;
      const focusTarget =
        toggledPath !== null && !unwrapped
          ? tbody.children[at]?.querySelector?.(".structured-branch-toggle")
          : (tbody.children[lastInserted]?.querySelector?.(".diff-structured-more-btn") ??
            (unwrapped ? table : tbody.children[at]?.querySelector?.(".structured-branch-toggle")));
      /** @type {HTMLElement | null} */ (focusTarget ?? null)?.focus?.({ preventScroll: true });
    }
  };

  /** @param {Event} event */
  const onClick = (event) => {
    const origin = /** @type {{closest?: (selector: string) => Element | null}} */ (event.target);
    const trigger =
      origin?.closest?.(".structured-branch-toggle") ??
      origin?.closest?.(".diff-structured-more-btn");
    const element = trigger?.closest?.("tr");
    const path = element?.getAttribute("data-path");
    if (!element || !path || !tbody.contains(element)) {
      return;
    }
    let at = rows.findIndex((row) => row.path === path);
    const row = rows[at];
    if (row?.kind === "more") {
      const parent = path.slice(0, -2);
      if (unwrapRoot && parent === "$") {
        view.shown.set(parent, (view.shown.get(parent) ?? PAGE) + PAGE);
        redraw(-1, null);
        return;
      }
      while (at >= 0 && rows[at].path !== parent) {
        at--;
      }
      if (at < 0) {
        return;
      }
      view.shown.set(parent, (view.shown.get(parent) ?? PAGE) + PAGE);
    } else if (row?.kind === "open") {
      if (view.open.has(path)) {
        view.open.delete(path);
      } else {
        view.open.add(path);
      }
    } else {
      return;
    }
    redraw(at, row.kind === "open" ? path : null);
  };
  tbody.addEventListener("click", onClick);
  if (options.sourceOnly) {
    const note = document.createElement("p");
    note.className = "diff-structured-note";
    // An added or a deleted file is flagged only for a value a later one under the same
    // key hides, which its grid draws nowhere. Beside changes the grid draws, a value
    // whose type alone changed (a date that became a string, the key 1 that became "1")
    // is drawn unchanged.
    const whole = root.length === 1 && (root[0].change === "added" || root[0].change === "removed");
    note.textContent = whole
      ? "Source shows a value the tree does not draw: a later one under the same key hides it."
      : root.some((entry) => entry.change !== "context")
        ? "Source shows a change the tree draws as unchanged."
        : "The tree shows no change. Source shows what changed in the text.";
    container.replaceChildren(note, table);
  } else {
    container.replaceChildren(table);
  }
  return {
    dispose() {
      tbody.removeEventListener("click", onClick);
    },
    /**
     * Draw the new version alone, or the merged tree (*next* false), with what the reader
     * opened and paged still open: paths are the merged tree's in both.
     * @param {boolean} next
     */
    setCurrent(next, excerpt = false) {
      if (next === view.current && excerpt === view.excerpt) {
        return;
      }
      view.current = next;
      view.excerpt = excerpt;
      rows = visible(diffRows(root, view.open, tree, view.shown, view.current, view.excerpt));
      tbody.innerHTML = html(rows);
    },
  };
}
