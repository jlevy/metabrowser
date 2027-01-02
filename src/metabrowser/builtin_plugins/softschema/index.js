// SoftSchema collection overview, bounded mounted-table LRU, Pause-safe live updates,
// layered record presentation, and single-file record/schema views.

const mb = window.metabrowser;
if (!mb) {
  throw new Error("metabrowser softschema plugin: SDK is unavailable");
}

/**
 * @typedef {{
 *   id: string,
 *   label: string,
 *   count: number,
 *   state_counts?: Record<string, number>,
 *   schema_path?: string | null,
 * }} CollectionTable
 * @typedef {{
 *   root: string,
 *   state: string,
 *   phase?: "discovering" | "indexing" | "ready" | "failed",
 *   generation: string,
 *   complete: boolean,
 *   paths_checked: number,
 *   records_processed?: number,
 *   files_total?: number,
 *   cache_available?: boolean,
 *   summary: {problems: {code: string}[]} | null,
 *   tables: CollectionTable[],
 * }} CollectionAnswer
 * @typedef {{
 *   name: string,
 *   type: string,
 *   json_type?: string | null,
 *   list: boolean,
 *   required: boolean,
 *   nullable?: boolean | null,
 *   title?: string | null,
 *   description?: string | null,
 *   enum?: string[] | null,
 *   format?: string | null,
 *   pattern?: string | null,
 *   item_type?: string | null,
 *   item_format?: string | null,
 *   item_pattern?: string | null,
 *   item_enum?: string[] | null,
 *   definition?: string | null,
 *   key?: boolean,
 *   ref_table?: string | null,
 * }} DescribeField
 * @typedef {{
 *   id: string,
 *   label: string,
 *   count: number,
 *   schema_path?: string | null,
 *   schema_title?: string | null,
 *   schema_description?: string | null,
 *   key_fields?: string[],
 *   state_counts?: Record<string, number>,
 *   fields?: DescribeField[],
 * }} DescribeTable
 * @typedef {{
 *   path: string,
 *   source_path?: string | null,
 *   state?: string | null,
 *   codes?: string[],
 *   message?: string,
 * }} DescribeProblem
 * @typedef {{
 *   type: "softschema_describe",
 *   scope: "folder",
 *   path: string,
 *   root: string,
 *   generation: string,
 *   state: string,
 *   complete: boolean,
 *   cache_available?: boolean,
 *   ignore_scope?: string,
 *   summary: {
 *     total_records: number,
 *     states: Record<string, number>,
 *     schemas: number,
 *     problem_count: number,
 *   } | null,
 *   tables: DescribeTable[],
 *   problems: DescribeProblem[],
 * }} FolderDescribeAnswer
 * @typedef {{
 *   type: "softschema_describe",
 *   scope: "record",
 *   path: string,
 *   folder_path: string,
 *   contract: string | null,
 *   table_id: string | null,
 *   table_label: string | null,
 *   record_key: string,
 *   state: string,
 *   schema_path: string | null,
 *   errors: Array<Record<string, unknown>>,
 *   repairs: Array<Record<string, unknown>>,
 *   envelope: string | null,
 *   has_body: boolean,
 *   table_query: string | null,
 * }} RecordDescribeAnswer
 * @typedef {{
 *   type: "softschema_describe",
 *   scope: "schema",
 *   path: string,
 *   contract: string | null,
 *   schema_id: string | null,
 *   title: string | null,
 *   description: string | null,
 *   softmeta: Record<string, unknown>,
 *   fields: DescribeField[],
 *   defs: string[],
 *   required_count: number,
 *   field_count: number,
 * }} SchemaDescribeAnswer
 * @typedef {typeof import("../table/index.js")} TableExports
 * @typedef {ReturnType<TableExports["mountTable"]>} TableHandle
 * @typedef {{
 *   mountRendered?: (
 *     container: HTMLElement,
 *     ctx: {path?: string, raw?: unknown},
 *     options?: {includeToc?: "auto" | "on" | "off", pagePath?: string, signal?: AbortSignal, wrapSource?: (text: string) => string},
 *   ) => {dispose?: () => void, suspend?: () => void, resume?: () => void},
 * }} MarkdownExports
 * @typedef {{
 *   renderRecordValue?: (host: HTMLElement, value: unknown) => ({dispose?: () => void, suspend?: () => void, resume?: () => void} | undefined),
 * }} StructuredExports
 * @typedef {{path: string, query?: string, fragment?: string}} NavTarget
 * @typedef {{
 *   tableId: string,
 *   host: HTMLElement,
 *   handle: TableHandle,
 *   generation: string,
 *   stale: boolean,
 * }} TableCacheEntry
 */

const INDEXING = "Indexing the collection";
const INDEX_POLL_MS = 350;
const REFRESH_POLL_MS = 3000;
const PROBLEMS_TABLE = "$problems";
const OVERVIEW_PROBLEMS_MAX = 25;
const DESCRIPTION_SNIPPET_MAX = 140;
const MEMORY_PREVIEW_MAX = 80;
const MEMORY_PAGE_LIMIT = 16;

/**
 * Bounded LRU of mounted table hosts retained while a folder view is active.
 * Measured 2026-12-31 on a 4-table collection (50-row visible window per table): each
 * mounted table holds ~650–900 DOM nodes, so 4 active entries stay under ~3,600 DOM nodes
 * (well within MetabrowserSurfaceStore's 10,000 single-surface DOM-node budget). Inactive
 * entries are disposed on `suspend()` so suspended folder surfaces never retain detached
 * DOM trees invisible to surface-store weight accounting.
 */
export const MOUNTED_TABLE_LRU_MAX = 4;

/** Stable wrapSource identity so KPress's render cache reuses cached record bodies. @param {string} text */
const IDENTITY_WRAP = (text) => text;

/** @type {WeakMap<Document, Promise<void>>} */
const loadedStyles = new WeakMap();

/**
 * Load `softschema.css` once on demand when a SoftSchema view actually mounts.
 * Keeping it out of `styles.css` avoids fetching SoftSchema CSS on non-SoftSchema folders,
 * Markdown files, or YAML/JSON files.
 *
 * @param {Document | null | undefined} doc
 */
function ensureSoftSchemaStyles(doc) {
  if (!doc?.head || typeof doc.createElement !== "function") {
    return;
  }
  if (loadedStyles.has(doc)) {
    return;
  }
  const promise = new Promise((resolve) => {
    const link = doc.createElement("link");
    link.setAttribute("rel", "stylesheet");
    link.setAttribute("href", new URL("./softschema.css", import.meta.url).href);
    link.addEventListener("load", () => resolve(undefined), { once: true });
    link.addEventListener("error", () => resolve(undefined), { once: true });
    doc.head.append(link);
  });
  loadedStyles.set(doc, promise);
}

/**
 * Format factual cold-scan progress for `.index-progress` without progressive loading prose.
 * During `"discovering"`, reports `${paths_checked} paths checked`; during `"indexing"`
 * once records are processing against a known file count, reports
 * `${records_processed} of ${files_total} records`.
 *
 * @param {CollectionAnswer} answer
 * @returns {string}
 */
export function coldProgressText(answer) {
  const cold =
    answer.state === "indexing" && (answer.summary === null || answer.tables.length === 0);
  if (!cold) {
    return "";
  }
  const phase = answer.phase ?? "discovering";
  const processed = answer.records_processed ?? 0;
  const total = answer.files_total ?? 0;
  if (phase === "indexing" && total > 0 && processed > 0) {
    return `${formatInt(processed)} of ${formatInt(total)} records`;
  }
  const checked = answer.paths_checked ?? 0;
  if (checked > 0) {
    const paths = checked === 1 ? "path" : "paths";
    return `${formatInt(checked)} ${paths} checked`;
  }
  return "";
}

/** @param {string} value */
function normalPath(value) {
  return value.replace(/\/$/, "");
}

/** @param {MouseEvent} event */
function isPlainClick(event) {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

/** @param {string} text @param {number} max */
function snippet(text, max = DESCRIPTION_SNIPPET_MAX) {
  const compact = text.replace(/\s+/g, " ").trim();
  if (compact.length <= max) {
    return compact;
  }
  return `${compact.slice(0, max - 1).trimEnd()}…`;
}

/** @param {number} n */
function formatInt(n) {
  return typeof mb.formatInteger === "function" ? mb.formatInteger(n) : String(n);
}

/**
 * Build a minimal DOM element cleanly across both browser DOM and browserless test stubs.
 *
 * @param {Document} doc
 * @param {string} tag
 * @param {Record<string, string>} [attrs]
 * @param {...(Node | string)} children
 */
function el(doc, tag, attrs = {}, ...children) {
  const node = doc.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (name === "hidden") {
      node.hidden = true;
    } else if (value !== "") {
      node.setAttribute(name, value);
    }
  }
  if (children.length) {
    node.append(...children);
  }
  return node;
}

/**
 * Create a link whose plain left-click runs *onOpen* while preserving modified clicks,
 * middle-clicks, and native hrefs.
 *
 * @param {Document} doc
 * @param {string} href
 * @param {string} label
 * @param {() => void} onOpen
 * @param {Record<string, string>} [attrs]
 */
function navLink(doc, href, label, onOpen, attrs = {}) {
  const link = el(doc, "a", { ...attrs, href }, label);
  link.addEventListener("click", (event) => {
    if (!isPlainClick(/** @type {MouseEvent} */ (event))) {
      return;
    }
    event.preventDefault();
    onOpen();
  });
  return link;
}

/** @param {{code: string}[]} problems @param {(n: number) => string} count */
function coverageWarning(problems, count) {
  let entryLimit = false;
  let byteLimit = false;
  let oversized = 0;
  let unreadable = 0;
  let unreadableNames = 0;
  for (const { code } of problems) {
    switch (code) {
      case "entry_limit":
        entryLimit = true;
        break;
      case "total_byte_limit":
        byteLimit = true;
        break;
      case "file_too_large":
        oversized++;
        break;
      case "entry_unreadable":
      case "file_unreadable":
      case "directory_unreadable":
      case "object_unavailable":
        unreadable++;
        break;
      case "non_utf8_path":
        unreadableNames++;
        break;
    }
  }
  const reasons = [];
  if (entryLimit) {
    reasons.push("the scan reached its file and folder limit");
  }
  if (byteLimit) {
    reasons.push("the scan reached its total size limit");
  }
  if (oversized) {
    reasons.push(
      `${count(oversized)} ${oversized === 1 ? "file was" : "files were"} too large to read`,
    );
  }
  if (unreadable) {
    reasons.push(`${count(unreadable)} ${unreadable === 1 ? "path" : "paths"} could not be read`);
  }
  if (unreadableNames) {
    reasons.push(
      `${count(unreadableNames)} ${unreadableNames === 1 ? "path name" : "path names"} could not be read`,
    );
  }
  return reasons.length
    ? `Some records may be missing because ${new Intl.ListFormat("en").format(reasons)}.`
    : "Some records may be missing because the scan did not finish.";
}

// ── In-memory structured page reader for record JSON excerpts ──────────────────

/** @param {unknown} value @returns {value is Record<string, unknown>} */
function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/** @param {unknown} value @returns {import("../../static/structured-node-table.js").NodeKind} */
function structuredKind(value) {
  if (value === null || value === undefined) {
    return "null";
  }
  if (Array.isArray(value)) {
    return "array";
  }
  switch (typeof value) {
    case "boolean":
      return "boolean";
    case "number":
      return "number";
    case "string":
      return "string";
    default:
      return "object";
  }
}

/**
 * Build a bounded preview string (`<= MEMORY_PREVIEW_MAX` chars) iteratively without
 * stringifying entire nested subtrees.
 *
 * @param {unknown} value
 * @param {number} [budget]
 * @returns {string}
 */
function compactPreview(value, budget = MEMORY_PREVIEW_MAX) {
  if (budget <= 1) {
    return "…";
  }
  if (value === null || value === undefined) {
    return "null";
  }
  if (typeof value === "boolean" || typeof value === "number") {
    const s = String(value);
    return s.length <= budget ? s : `${s.slice(0, budget - 1)}…`;
  }
  if (typeof value === "string") {
    const trimmed = value.length <= budget ? value : value.slice(0, budget);
    const encoded = JSON.stringify(trimmed);
    return encoded.length <= budget ? encoded : `${encoded.slice(0, budget - 1)}…`;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return "[]";
    }
    let out = "[";
    for (let i = 0; i < value.length; i += 1) {
      const sep = i > 0 ? "," : "";
      const rem = budget - out.length - sep.length - 1;
      if (rem <= 1) {
        return `${out.slice(0, budget - 1)}…`;
      }
      out += sep + compactPreview(value[i], rem);
      if (out.length >= budget - 1 && i < value.length - 1) {
        return `${out.slice(0, budget - 1)}…`;
      }
    }
    return `${out}]`.length <= budget ? `${out}]` : `${out.slice(0, budget - 1)}…`;
  }
  if (isPlainObject(value)) {
    const keys = Object.keys(value);
    if (keys.length === 0) {
      return "{}";
    }
    let out = "{";
    for (let i = 0; i < keys.length; i += 1) {
      const key = keys[i];
      const sep = i > 0 ? "," : "";
      const keyPart = `${sep}${JSON.stringify(key)}:`;
      if (out.length + keyPart.length >= budget - 2) {
        return `${out.slice(0, budget - 1)}…`;
      }
      out += keyPart;
      const rem = budget - out.length - 1;
      out += compactPreview(value[key], rem);
      if (out.length >= budget - 1 && i < keys.length - 1) {
        return `${out.slice(0, budget - 1)}…`;
      }
    }
    return `${out}}`.length <= budget ? `${out}}` : `${out.slice(0, budget - 1)}…`;
  }
  const fallback = String(value);
  return fallback.length <= budget ? fallback : `${fallback.slice(0, budget - 1)}…`;
}

/**
 * Detect homogeneous arrays of mappings so `structured-node-table.js` can present them
 * as compact inline sub-tables inside SoftSchema record excerpts.
 *
 * @param {unknown[]} list
 * @returns {string[] | null}
 */
function homogeneousObjectColumns(list) {
  if (list.length === 0) {
    return null;
  }
  /** @type {string[]} */
  const cols = [];
  /** @type {Set<string>} */
  const seen = new Set();
  for (const item of list.slice(0, 16)) {
    if (!isPlainObject(item)) {
      return null;
    }
    for (const key of Object.keys(item)) {
      if (!seen.has(key)) {
        seen.add(key);
        cols.push(key);
      }
    }
  }
  return cols.length > 0 ? cols.slice(0, 5) : null;
}

/** @param {ReadonlyArray<string | number>} segments */
function jsonPointer(segments) {
  if (segments.length === 0) {
    return "";
  }
  return `/${segments.map((s) => String(s).replace(/~/g, "~0").replace(/\//g, "~1")).join("/")}`;
}

/**
 * @param {unknown} value
 * @param {ReadonlyArray<string | number>} pathSegments
 * @param {number} depth
 * @param {number} limit
 * @returns {import("../../static/structured-node-table.js").ProjectionNode}
 */
function projectMemoryNode(value, pathSegments, depth, limit) {
  const kind = structuredKind(value);
  if (kind === "array") {
    const list = /** @type {unknown[]} */ (value);
    const cols = homogeneousObjectColumns(list);
    /** @type {import("../../static/structured-node-table.js").ProjectionNode} */
    const node = {
      kind: "array",
      child_count: list.length,
      preview: compactPreview(list),
      ...(cols
        ? { record_table_pointer: jsonPointer(pathSegments), record_table_columns: cols }
        : {}),
    };
    if (depth > 0) {
      node.children = list.slice(0, limit).map((item, idx) => ({
        segment: idx,
        node: projectMemoryNode(item, [...pathSegments, idx], depth - 1, limit),
      }));
    }
    return node;
  }
  if (kind === "object") {
    const obj = /** @type {Record<string, unknown>} */ (value);
    const entries = Object.entries(obj);
    /** @type {import("../../static/structured-node-table.js").ProjectionNode} */
    const node = {
      kind: "object",
      child_count: entries.length,
      preview: compactPreview(obj),
    };
    if (depth > 0) {
      node.children = entries.slice(0, limit).map(([key, val]) => ({
        segment: key,
        node: projectMemoryNode(val, [...pathSegments, key], depth - 1, limit),
      }));
    }
    return node;
  }
  return {
    kind,
    child_count: 0,
    value: value === undefined ? null : value,
  };
}

/**
 * Resolve *segments* against *rootValue* safely without traversing prototype properties.
 *
 * @param {unknown} rootValue
 * @param {ReadonlyArray<string | number>} segments
 * @returns {{found: boolean, value: unknown}}
 */
function valueAtPath(rootValue, segments) {
  let current = rootValue;
  for (const segment of segments) {
    if (Array.isArray(current)) {
      const idx = typeof segment === "number" ? segment : Number(segment);
      if (!Number.isInteger(idx) || idx < 0 || idx >= current.length) {
        return { found: false, value: undefined };
      }
      current = current[idx];
    } else if (isPlainObject(current)) {
      const key = String(segment);
      if (!Object.hasOwn(current, key)) {
        return { found: false, value: undefined };
      }
      current = current[key];
    } else {
      return { found: false, value: undefined };
    }
  }
  return { found: true, value: current };
}

/**
 * Create a revision-free in-memory structured page reader over *rootValue* so
 * `mb.mountStructuredExcerpt` can present nested objects and object-lists inside a
 * SoftSchema record with Values, Tree, and Source tabs.
 *
 * @param {unknown} rootValue
 */
export function createMemoryStructuredPages(rootValue) {
  /**
   * @param {import("../../static/structured-node-table.js").Position} position
   * @param {AbortSignal} _signal
   * @param {number} [depth]
   * @param {number} [limit]
   * @returns {Promise<import("../../static/structured-node-table.js").Page>}
   */
  async function table(position, _signal, depth = 2, limit = MEMORY_PAGE_LIMIT) {
    const resolved = valueAtPath(rootValue, position.path);
    if (!resolved.found) {
      return { status: "missing" };
    }
    const pageLimit = Math.max(1, limit);
    const offset = Math.max(0, position.offset ?? 0);
    const target = resolved.value;
    // Project only metadata/preview on `node` (depth 0) and project each visible child once.
    const node = projectMemoryNode(target, position.path, 0, pageLimit);
    /** @type {import("../../static/structured-node-table.js").Child[] | undefined} */
    let children;
    /** @type {number | null} */
    let nextOffset = null;
    if (Array.isArray(target)) {
      const slice = target.slice(offset, offset + pageLimit);
      children = slice.map((item, idx) => ({
        segment: offset + idx,
        node: projectMemoryNode(
          item,
          [...position.path, offset + idx],
          Math.max(0, depth - 1),
          pageLimit,
        ),
      }));
      if (offset === 0) {
        node.children = children;
      }
      nextOffset = offset + slice.length < target.length ? offset + slice.length : null;
    } else if (isPlainObject(target)) {
      const entries = Object.entries(target);
      const slice = entries.slice(offset, offset + pageLimit);
      children = slice.map(([key, val]) => ({
        segment: key,
        node: projectMemoryNode(val, [...position.path, key], Math.max(0, depth - 1), pageLimit),
      }));
      if (offset === 0) {
        node.children = children;
      }
      nextOffset = offset + slice.length < entries.length ? offset + slice.length : null;
    }
    return {
      status: "ready",
      format: "json",
      document_count: 1,
      node,
      children,
      next_offset: nextOffset,
      page_limit: pageLimit,
    };
  }

  /**
   * @param {import("../../static/structured-node-table.js").Position} position
   * @param {AbortSignal} _signal
   */
  async function source(position, _signal) {
    const resolved = valueAtPath(rootValue, position.path);
    if (!resolved.found) {
      return { status: "missing" };
    }
    return {
      status: "ready",
      format: /** @type {const} */ ("json"),
      source_text: `${JSON.stringify(resolved.value, null, 2)}\n`,
      source_start_line: 1,
    };
  }

  /**
   * @param {import("../../static/structured-node-table.js").Position} position
   * @param {AbortSignal} _signal
   */
  async function tree(position, _signal) {
    const resolved = valueAtPath(rootValue, position.path);
    if (!resolved.found) {
      throw Object.assign(new Error("The selected value is unavailable."), { status: "missing" });
    }
    return resolved.value;
  }

  /**
   * @param {import("../../static/structured-node-table.js").Position} position
   * @param {AbortSignal} _signal
   */
  async function copyRow(position, _signal) {
    const resolved = valueAtPath(rootValue, position.path);
    if (!resolved.found) {
      throw new Error("Copy is unavailable for this row.");
    }
    return typeof resolved.value === "string"
      ? resolved.value
      : JSON.stringify(resolved.value, null, 2);
  }

  return { table, loadMore: table, source, tree, copyRow };
}

// ── Shared helpers for SoftSchema UI badges and diagnostics ───────────────────

/**
 * Render validation-state pills for non-zero non-`"valid"` states so 100%-valid tables
 * stay visually clean.
 *
 * @param {Document} doc
 * @param {Record<string, number> | undefined} stateCounts
 * @returns {HTMLElement | null}
 */
function nonValidStatePills(doc, stateCounts) {
  if (!stateCounts) {
    return null;
  }
  const order = ["invalid", "malformed", "unreadable", "repaired", "unbound"];
  const keys = [
    ...order.filter((k) => (stateCounts[k] ?? 0) > 0),
    ...Object.keys(stateCounts).filter(
      (k) => k !== "valid" && !order.includes(k) && stateCounts[k] > 0,
    ),
  ];
  if (keys.length === 0) {
    return null;
  }
  const wrap = el(doc, "span", { class: "softschema-state-pills" });
  for (const state of keys) {
    wrap.append(
      el(
        doc,
        "span",
        { class: "softschema-pill", "data-state": state },
        `${formatInt(stateCounts[state])} ${state}`,
      ),
    );
  }
  return wrap;
}

/** @param {Record<string, unknown>} entry */
function formatDiagnosticEntry(entry) {
  const field =
    typeof entry.field === "string" && entry.field
      ? entry.field
      : typeof entry.property === "string" && entry.property
        ? entry.property
        : typeof entry.pointer === "string" && entry.pointer
          ? entry.pointer
          : typeof entry.path === "string" && entry.path
            ? entry.path
            : Array.isArray(entry.path) && entry.path.length
              ? entry.path.map(String).join(".")
              : Array.isArray(entry.loc) && entry.loc.length
                ? entry.loc.map(String).join(".")
                : null;
  const code =
    typeof entry.code === "string" && entry.code
      ? entry.code
      : typeof entry.kind === "string" && entry.kind
        ? entry.kind
        : null;
  const message =
    typeof entry.message === "string" && entry.message
      ? entry.message
      : typeof entry.reason === "string" && entry.reason
        ? entry.reason
        : code || "Requires review";
  return { field, code, message };
}

/** @param {string} targetPath */
function openFile(targetPath) {
  void mb.navigation.open({ path: targetPath }).catch((error) => {
    console.warn("metabrowser softschema: could not open file", error);
  });
}

// ── Collection Overview ───────────────────────────────────────────────────────

/**
 * Draw the Collection Overview for *view* (enriched by *described* when available):
 * header summary, contract tables with non-zero validation pills, bound schema links,
 * descriptions, and a dedicated Problems section strictly below contract tables.
 *
 * @param {HTMLElement} container
 * @param {{
 *   path: string,
 *   view: CollectionAnswer,
 *   described: FolderDescribeAnswer | null,
 *   tableAddress: (id: string) => NavTarget,
 *   openTable: (target: NavTarget) => void,
 * }} opts
 */
export function renderCollectionOverview(container, opts) {
  const { path, view, described, tableAddress, openTable } = opts;
  const doc = container.ownerDocument;
  const overview = el(doc, "div", { class: "softschema-overview table-catalog" });

  // Merge `describe` contract tables with `view.tables` gracefully while indexing.
  const contractTables =
    described && described.tables.length > 0
      ? described.tables
      : view.tables
          .filter((item) => item.id !== PROBLEMS_TABLE)
          .map((item) => ({
            id: item.id,
            label: item.label,
            count: item.count,
            schema_path: item.schema_path ?? null,
            schema_title: null,
            schema_description: null,
            key_fields: [],
            state_counts: item.state_counts ?? {},
          }));
  const problemsTableEntry = view.tables.find((item) => item.id === PROBLEMS_TABLE) ?? null;
  const problemsList = described?.problems ?? [];
  const totalRecords =
    described?.summary?.total_records ?? contractTables.reduce((acc, item) => acc + item.count, 0);
  const problemCount =
    described?.summary?.problem_count ??
    (problemsTableEntry ? problemsTableEntry.count : problemsList.length);
  const complete = described ? described.complete : view.complete;
  const rootPath = described ? described.root : view.root;
  const cacheAvailable = described?.cache_available ?? view.cache_available;
  const ignoreScope = described?.ignore_scope;

  // 1. Overview Header
  const header = el(doc, "div", { class: "softschema-overview-header" });
  const rootLabel = rootPath ? rootPath : "Collection root";
  if (rootPath && normalPath(rootPath) !== normalPath(path)) {
    const rootTarget = { path: rootPath, query: "", fragment: "table" };
    header.append(
      el(
        doc,
        "h2",
        { class: "softschema-overview-title" },
        navLink(doc, mb.navigation.href(rootTarget), rootLabel, () => openTable(rootTarget)),
      ),
    );
  } else {
    header.append(el(doc, "h2", { class: "softschema-overview-title" }, rootLabel));
  }

  const statParts = [
    `${complete ? "" : "≥"}${formatInt(totalRecords)} ${totalRecords === 1 && complete ? "record" : "records"}`,
    `${formatInt(contractTables.length)} ${contractTables.length === 1 ? "contract" : "contracts"}`,
  ];
  if (problemCount > 0) {
    statParts.push(`${formatInt(problemCount)} ${problemCount === 1 ? "problem" : "problems"}`);
  }
  header.append(
    el(
      doc,
      "span",
      {
        class:
          view.state === "indexing"
            ? "softschema-overview-stats mb-refreshing"
            : "softschema-overview-stats",
      },
      statParts.join(" · "),
    ),
  );

  const metaPills = el(doc, "span", { class: "softschema-meta-pills" });
  if (ignoreScope === "scoped-default") {
    metaPills.append(
      el(doc, "span", { class: "softschema-pill", "data-state": "info" }, "Scoped ignore"),
    );
  }
  if (cacheAvailable === false) {
    metaPills.append(el(doc, "span", { class: "softschema-pill" }, "In-memory index"));
  }
  if (metaPills.childNodes.length > 0) {
    header.append(metaPills);
  }
  overview.append(header);

  // 2. Contract Tables Section
  if (contractTables.length > 0) {
    const section = el(doc, "section", { class: "softschema-section" });
    section.append(el(doc, "h3", { class: "data-label table-catalog-heading" }, "Tables"));
    const table = el(doc, "table", {
      class: "data-grid table-catalog-list",
      "aria-label": "Tables",
    });
    const tbody = el(doc, "tbody");
    for (const item of contractTables) {
      const target = tableAddress(item.id);
      const tr = el(doc, "tr");
      const nameCell = el(doc, "th", { scope: "row", class: "table-catalog-name" });
      const mainRow = el(doc, "div", { class: "softschema-table-main" });
      mainRow.append(
        navLink(doc, mb.navigation.href(target), item.label, () => openTable(target), {
          class: "softschema-table-link",
        }),
      );
      const pills = nonValidStatePills(doc, item.state_counts);
      if (pills) {
        mainRow.append(pills);
      }
      nameCell.append(mainRow);

      const hasSchema = typeof item.schema_path === "string" && item.schema_path.length > 0;
      const hasDesc =
        typeof item.schema_description === "string" && item.schema_description.trim().length > 0;
      if (hasSchema || hasDesc) {
        const metaLine = el(doc, "div", { class: "softschema-table-meta" });
        if (hasSchema) {
          const schemaPath = /** @type {string} */ (item.schema_path);
          metaLine.append(
            navLink(
              doc,
              mb.navigation.href({ path: schemaPath }),
              schemaPath,
              () => openFile(schemaPath),
              { class: "softschema-schema-link" },
            ),
          );
        }
        if (hasDesc) {
          metaLine.append(
            el(
              doc,
              "span",
              { class: "softschema-table-desc" },
              snippet(/** @type {string} */ (item.schema_description)),
            ),
          );
        }
        nameCell.append(metaLine);
      }

      const countText = `${complete ? "" : "≥"}${formatInt(item.count)} ${item.count === 1 && complete ? "record" : "records"}`;
      const estimateCell = el(doc, "td", { class: "data-num table-catalog-estimate" }, countText);
      tr.append(nameCell, estimateCell);
      tbody.append(tr);
    }
    table.append(tbody);
    section.append(table);
    overview.append(section);
  }

  // 3. Dedicated Problems Section — strictly below contract tables.
  if (problemsList.length > 0 || problemsTableEntry) {
    const section = el(doc, "section", {
      class: "softschema-section softschema-problems-section",
    });
    const head = el(doc, "div", { class: "softschema-section-head" });
    head.append(
      el(
        doc,
        "h3",
        { class: "data-label table-catalog-heading" },
        problemCount > 0 ? `Problems (${formatInt(problemCount)})` : "Problems",
      ),
    );
    if (problemsTableEntry) {
      const target = tableAddress(PROBLEMS_TABLE);
      head.append(
        navLink(doc, mb.navigation.href(target), "Open Problems table", () => openTable(target), {
          class: "softschema-open-table",
        }),
      );
    }
    section.append(head);

    if (problemsList.length > 0) {
      const table = el(doc, "table", {
        class: "data-grid softschema-problems-list",
        "aria-label": "Problems",
      });
      const tbody = el(doc, "tbody");
      for (const issue of problemsList.slice(0, OVERVIEW_PROBLEMS_MAX)) {
        const tr = el(doc, "tr");
        const pathCell = el(doc, "th", { scope: "row", class: "table-catalog-name" });
        if (issue.source_path) {
          const srcPath = issue.source_path;
          pathCell.append(
            navLink(
              doc,
              mb.navigation.href({ path: srcPath }),
              issue.path,
              () => openFile(srcPath),
              {
                class: "softschema-problem-path",
              },
            ),
          );
        } else {
          pathCell.append(issue.path);
        }
        const detailCell = el(doc, "td");
        if (issue.state) {
          detailCell.append(
            el(doc, "span", { class: "softschema-pill", "data-state": issue.state }, issue.state),
            " ",
          );
        }
        detailCell.append(issue.message || (issue.codes ?? []).join("; ") || "Problem");
        tr.append(pathCell, detailCell);
        tbody.append(tr);
      }
      table.append(tbody);
      section.append(table);
    }
    overview.append(section);
  }

  container.replaceChildren(overview);
}

// ── Folder Table View (`("folder", "table")`) ─────────────────────────────────

/**
 * Folder Table view renderer with single-table auto-open, clean `#table` catalog URLs,
 * honest unknown `?table=` error reporting, bounded mounted-table LRU, Pause-safe
 * external live refresh, rich Collection Overview, and layered Record presentation.
 *
 * @param {HTMLElement} container
 * @param {{path?: string}} ctx
 */
export function renderFolderTable(container, ctx) {
  const path = ctx.path ?? "";
  const doc = container.ownerDocument;
  ensureSoftSchemaStyles(doc);
  const abort = new AbortController();

  /** @type {Map<string, TableCacheEntry>} */
  const tableCache = new Map();
  /** @type {TableCacheEntry | null} */
  let activeEntry = null;
  let generation = "";
  let warningGeneration = "";
  let warning = "";
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  /** @type {CollectionAnswer | null} */
  let current = null;
  /** @type {{generation: string, data: FolderDescribeAnswer} | null} */
  let describeCache = null;
  /** @type {Promise<TableExports> | null} */
  let tableAssets = null;
  /** @type {Promise<StructuredExports> | null} */
  let structuredAssets = null;
  /** @type {Promise<MarkdownExports> | null} */
  let markdownAssets = null;
  /** @type {string | null} */
  let catalogGeneration = null;
  /** @type {string | null} */
  let missingTableShown = null;
  let revision = 0;
  let suspended = false;
  let pollGeneration = 0;

  const initial = mb.createLoadingProgress("missing", INDEXING);
  const progress = el(doc, "span", {
    class: "index-progress mb-delayed-loading",
    role: "status",
    hidden: "",
  });
  const statusRow = el(doc, "div", { class: "softschema-status-row", hidden: "" });
  const status = el(doc, "p", { class: "table-status", role: "status", hidden: "" });
  const retryButton = el(doc, "button", { type: "button", class: "btn", hidden: "" }, "Retry");
  retryButton.addEventListener("click", () => {
    clearTimeout(timer);
    timer = undefined;
    pollGeneration += 1;
    retryButton.hidden = true;
    setStatus("");
    void refresh();
  });
  statusRow.append(status, retryButton);
  const content = el(doc, "div", { class: "table-view-mount" });
  container.replaceChildren(initial, progress, statusRow, content);

  /** @param {NavTarget} target */
  /** @param {NavTarget} target @param {{state?: Record<string, unknown> | null}} [options] */
  function open(target, options) {
    /** @type {NavTarget} */
    const dest = target.fragment
      ? { path: target.path, query: target.query ?? "", fragment: target.fragment }
      : { path: target.path, query: target.query ?? "" };
    void mb.navigation
      .open(dest, {
        viewId: "table",
        ...(options?.state !== undefined ? { state: options.state } : {}),
      })
      .then(show)
      .catch(showFailure);
  }

  /** @param {string} id @returns {NavTarget} */
  function tableAddress(id) {
    return { path, query: new URLSearchParams({ table: id }).toString() };
  }

  /** @param {CollectionAnswer} view @returns {boolean} */
  function isSingleContractFolder(view) {
    const nonProblems = view.tables.filter((item) => item.id !== PROBLEMS_TABLE);
    const hasProblems = view.tables.some((item) => item.id === PROBLEMS_TABLE);
    return nonProblems.length === 1 && !hasProblems;
  }

  /** @returns {NavTarget} */
  function catalogAddress() {
    // Dynamic getter keeps clean `#table` URLs on multi-table folders while always
    // switching to `?catalog=1#table` if the folder later transitions to a single table
    // (e.g. `$problems` cleared), preventing any `← Tables` bounce loop.
    return {
      path,
      fragment: "table",
      get query() {
        return current && isSingleContractFolder(current) ? "catalog=1" : "";
      },
    };
  }

  function loadTable() {
    tableAssets ??= /** @type {Promise<TableExports>} */ (mb.plugins.load("table"));
    const pending = tableAssets;
    return pending.catch((err) => {
      if (tableAssets === pending) {
        tableAssets = null;
      }
      throw err;
    });
  }

  function loadStructured() {
    structuredAssets ??= /** @type {Promise<StructuredExports>} */ (mb.plugins.load("structured"));
    const pending = structuredAssets;
    return pending.catch((err) => {
      if (structuredAssets === pending) {
        structuredAssets = null;
      }
      throw err;
    });
  }

  function loadMarkdown() {
    markdownAssets ??= /** @type {Promise<MarkdownExports>} */ (mb.plugins.load("markdown"));
    const pending = markdownAssets;
    return pending.catch((err) => {
      if (markdownAssets === pending) {
        markdownAssets = null;
      }
      throw err;
    });
  }

  /**
   * Render nested JSON / object-list record fields via the shared `mountStructuredExcerpt`
   * (Values / Tree / Source tabs over an in-memory page reader), falling back cleanly to
   * `structured.renderRecordValue` in minimal hosts.
   *
   * @param {HTMLElement} host
   * @param {unknown} value
   * @param {{field?: {name?: string, title?: string | null}, record?: {source_path?: string}}} [meta]
   * @returns {{dispose(): void, suspend?: () => void, resume?: () => void}}
   */
  function renderRecordJson(host, value, meta) {
    let disposed = false;
    /** @type {{dispose?: () => void, suspend?: () => void, resume?: () => void} | null} */
    let inner = null;
    if (
      typeof mb.mountStructuredExcerpt === "function" &&
      value !== null &&
      typeof value === "object"
    ) {
      const label = meta?.field?.title || meta?.field?.name || "Value";
      const sourcePath = meta?.record?.source_path || path;
      void mb
        .mountStructuredExcerpt(host, {
          label,
          ext: ".json",
          path: sourcePath,
          initialExpansion: "embedded",
          pages: async () => createMemoryStructuredPages(value),
        })
        .then(
          (handle) => {
            if (disposed) {
              handle?.dispose?.();
            } else {
              inner = handle;
            }
          },
          () => {
            if (disposed) {
              return;
            }
            void loadStructured()
              .then((structured) => {
                if (!disposed && typeof structured.renderRecordValue === "function") {
                  inner = structured.renderRecordValue(host, value) ?? null;
                }
              })
              .catch(() => {});
          },
        );
      return {
        suspend() {
          inner?.suspend?.();
        },
        resume() {
          inner?.resume?.();
        },
        dispose() {
          disposed = true;
          inner?.dispose?.();
          inner = null;
        },
      };
    }
    void loadStructured()
      .then((structured) => {
        if (!disposed && typeof structured.renderRecordValue === "function") {
          inner = structured.renderRecordValue(host, value) ?? null;
        }
      })
      .catch(() => {});
    return {
      suspend() {
        inner?.suspend?.();
      },
      resume() {
        inner?.resume?.();
      },
      dispose() {
        disposed = true;
        inner?.dispose?.();
        inner = null;
      },
    };
  }

  /**
   * Render a SoftSchema record's Markdown body lazily via the `markdown` plugin (KPress,
   * inert-HTML safe, relative links), with clean abort/disposal and plain-text fallback.
   *
   * @param {HTMLElement} host
   * @param {string} markdown
   * @param {{record?: {source_path?: string}}} [meta]
   * @returns {{dispose(): void, suspend?: () => void, resume?: () => void}}
   */
  function renderRecordMarkdown(host, markdown, meta) {
    const targetDoc = host.ownerDocument;
    const sourcePath = meta?.record?.source_path;
    const drawPlain = () => {
      const plain = el(targetDoc, "div", { class: "table-record-markdown-plain" }, markdown);
      host.replaceChildren(plain);
    };
    drawPlain();
    if (!sourcePath) {
      return { dispose() {} };
    }
    const controller = new AbortController();
    let disposed = false;
    /** @type {{dispose?: () => void, suspend?: () => void, resume?: () => void} | null} */
    let inner = null;
    void loadMarkdown().then(
      (markdownPlugin) => {
        if (disposed || controller.signal.aborted) {
          return;
        }
        if (typeof markdownPlugin?.mountRendered !== "function") {
          return;
        }
        const mount = el(targetDoc, "div", { class: "softschema-record-markdown" });
        host.replaceChildren(mount);
        inner =
          markdownPlugin.mountRendered(
            mount,
            { path: sourcePath, raw: { content: markdown } },
            {
              includeToc: "off",
              pagePath: path,
              signal: controller.signal,
              wrapSource: IDENTITY_WRAP,
            },
          ) ?? null;
      },
      () => {
        if (!disposed) {
          drawPlain();
        }
      },
    );
    return {
      suspend() {
        inner?.suspend?.();
      },
      resume() {
        inner?.resume?.();
      },
      dispose() {
        disposed = true;
        controller.abort();
        inner?.dispose?.();
        inner = null;
      },
    };
  }

  function suspendActiveTable() {
    if (!activeEntry) {
      return;
    }
    activeEntry.handle.suspend?.();
    activeEntry.host.remove();
    activeEntry = null;
  }

  /** @param {CollectionAnswer} view */
  function pruneRemovedTables(view) {
    const valid = new Set(view.tables.map((item) => item.id));
    for (const [id, entry] of [...tableCache.entries()]) {
      if (!valid.has(id)) {
        tableCache.delete(id);
        if (activeEntry === entry) {
          activeEntry = null;
        }
        entry.host.remove();
        entry.handle.dispose();
      }
    }
  }

  /** @param {string} currentGeneration */
  function markSuspendedStale(currentGeneration) {
    for (const entry of tableCache.values()) {
      if (entry !== activeEntry && entry.generation !== currentGeneration) {
        entry.stale = true;
      }
    }
  }

  /**
   * Fetch folder-scoped `/describe` once per generation; returns null on failure so the
   * overview degrades cleanly to `view.tables`.
   *
   * @param {CollectionAnswer} view
   * @returns {Promise<FolderDescribeAnswer | null>}
   */
  async function loadFolderDescribe(view) {
    if (describeCache && describeCache.generation === view.generation) {
      return describeCache.data;
    }
    try {
      const answer = /** @type {FolderDescribeAnswer | null} */ (
        /** @type {unknown} */ (
          await mb.fetchPluginData("softschema", "describe", { path }, { signal: abort.signal })
        )
      );
      if (answer && answer.type === "softschema_describe" && answer.scope === "folder") {
        describeCache = { generation: answer.generation, data: answer };
        return answer;
      }
    } catch {
      // Graceful fallback to `view.tables`.
    }
    return null;
  }

  /** @param {string} requested */
  function renderUnknownTableNotice(requested) {
    const target = catalogAddress();
    const row = el(doc, "div", { class: "notice-row softschema-missing-table" });
    const notice = el(
      doc,
      "div",
      { class: "notice", "data-severity": "error", role: "alert" },
      `Table “${requested}” was not found in this folder.`,
    );
    const action = navLink(doc, mb.navigation.href(target), "View tables", () => open(target), {
      class: "btn",
    });
    row.append(notice, action);
    content.replaceChildren(row);
  }

  async function show() {
    const view = current;
    const address = mb.navigation.current();
    if (
      !view ||
      !address ||
      normalPath(address.path) !== normalPath(path) ||
      abort.signal.aborted ||
      suspended
    ) {
      return;
    }
    const params = new URLSearchParams(address.query ?? "");
    const rawTable = params.get("table");
    const requestedTable = rawTable && rawTable.length > 0 ? rawTable : null;
    const wantsCatalog = params.get("catalog") === "1";

    /** @type {CollectionTable | undefined} */
    let selected;
    if (requestedTable !== null) {
      selected = view.tables.find((item) => item.id === requestedTable);
    } else if (!wantsCatalog && isSingleContractFolder(view)) {
      selected = view.tables[0];
    }

    const seq = ++revision;

    // 1. Explicit unknown `?table=<name>` once indexing has settled.
    if (requestedTable !== null && !selected) {
      if (view.state === "indexing") {
        if (missingTableShown !== null) {
          missingTableShown = null;
          content.replaceChildren();
        }
        return;
      }
      if (!activeEntry && missingTableShown === `${requestedTable}\0${view.generation}`) {
        return;
      }
      suspendActiveTable();
      catalogGeneration = null;
      missingTableShown = `${requestedTable}\0${view.generation}`;
      renderUnknownTableNotice(requestedTable);
      return;
    }

    // 2. Active table already matches selection.
    if (activeEntry && selected && activeEntry.tableId === selected.id) {
      return;
    }

    // 3. Collection Overview (catalog).
    const catalogRenderKey = `${view.generation}\0${view.state}\0${view.complete}`;
    if (!selected) {
      if (!activeEntry && catalogGeneration === catalogRenderKey && missingTableShown === null) {
        return;
      }
      suspendActiveTable();
      missingTableShown = null;
      if (view.tables.length) {
        const described = await loadFolderDescribe(view);
        if (seq !== revision || abort.signal.aborted || suspended) {
          return;
        }
        renderCollectionOverview(content, {
          path,
          view,
          described,
          tableAddress,
          openTable: open,
        });
      } else {
        content.replaceChildren();
      }
      catalogGeneration = catalogRenderKey;
      return;
    }

    // 4. LRU Cache Hit: reattach suspended host and resume with zero round-trips if fresh.
    missingTableShown = null;
    const cached = tableCache.get(selected.id);
    if (cached) {
      tableCache.delete(selected.id);
      tableCache.set(selected.id, cached);
      suspendActiveTable();
      catalogGeneration = null;
      content.replaceChildren(cached.host);
      activeEntry = cached;
      cached.handle.resume?.();
      if (cached.stale || cached.generation !== view.generation) {
        void Promise.resolve(
          cached.handle.refresh({ generation: view.generation, live: true }),
        ).then((committed) => {
          if (committed !== false) {
            cached.stale = false;
            cached.generation = view.generation;
          } else {
            cached.stale = true;
          }
        });
      }
      return;
    }

    // 5. Cache Miss: load table plugin and mount a new host into the bounded LRU.
    const { mountTable } = await loadTable();
    if (seq !== revision || abort.signal.aborted || suspended) {
      return;
    }
    suspendActiveTable();
    catalogGeneration = null;

    // Evict least-recently-used entry when at capacity before inserting the new table.
    while (tableCache.size >= MOUNTED_TABLE_LRU_MAX) {
      const oldestKey = tableCache.keys().next().value;
      if (oldestKey === undefined) {
        break;
      }
      const oldest = tableCache.get(oldestKey);
      tableCache.delete(oldestKey);
      oldest?.host.remove();
      oldest?.handle.dispose();
    }

    const host = el(doc, "div", { class: "table-view-mount" });
    content.replaceChildren(host);
    const handle = mountTable(host, {
      path,
      table: selected.id,
      tableLabel: selected.label,
      collectionRoot: view.root,
      catalogAddress: catalogAddress(),
      openCollectionAddress: open,
      live: "external",
      renderJson: renderRecordJson,
      renderMarkdown: renderRecordMarkdown,
    });
    /** @type {TableCacheEntry} */
    const entry = {
      tableId: selected.id,
      host,
      handle,
      generation: view.generation,
      stale: false,
    };
    tableCache.set(selected.id, entry);
    activeEntry = entry;
  }

  /** @param {string} message @param {"warning" | "error"} [severity] @param {boolean} [showRetry] */
  function setStatus(message, severity, showRetry = false) {
    if (status.textContent !== message) {
      status.textContent = message;
    }
    status.classList.toggle("notice", severity !== undefined);
    status.setAttribute("role", severity === "error" ? "alert" : "status");
    if (severity) {
      status.dataset.severity = severity;
    } else {
      delete status.dataset.severity;
    }
    status.hidden = !message;
    retryButton.hidden = !showRetry;
    statusRow.hidden = !message && !showRetry;
  }

  function showFailure() {
    if (!abort.signal.aborted) {
      initial.hidden = true;
      progress.hidden = true;
      setStatus("The collection could not be read.", "error", true);
    }
  }

  async function refresh() {
    const gen = pollGeneration;
    try {
      const answer = /** @type {CollectionAnswer} */ (
        /** @type {unknown} */ (
          await mb.fetchPluginData("softschema", "collection", { path }, { signal: abort.signal })
        )
      );
      if (abort.signal.aborted || suspended || gen !== pollGeneration) {
        return;
      }
      current = answer;
      const cold =
        answer.state === "indexing" && (answer.summary === null || answer.tables.length === 0);
      initial.hidden = !cold;
      const count = coldProgressText(answer);
      progress.hidden = count === "";
      if (progress.textContent !== count) {
        progress.textContent = count;
      }
      if (answer.state === "failed") {
        setStatus("The collection index could not be refreshed.", "error", true);
      } else if (answer.state === "indexing") {
        setStatus("");
      } else if (!answer.complete) {
        if (!warning || warningGeneration !== answer.generation) {
          warning = coverageWarning(answer.summary?.problems ?? [], formatInt);
          warningGeneration = answer.generation;
        }
        setStatus(warning, "warning");
      } else {
        setStatus(answer.tables.length ? "" : "No SoftSchema records in this folder.");
      }

      if (generation && generation !== answer.generation) {
        describeCache = null;
        pruneRemovedTables(answer);
        markSuspendedStale(answer.generation);
      }

      const previousEntry = activeEntry;
      await show();
      if (abort.signal.aborted || suspended || gen !== pollGeneration) {
        return;
      }
      const needsTableRefresh =
        activeEntry !== null &&
        activeEntry === previousEntry &&
        ((generation && generation !== answer.generation) || activeEntry.stale);
      if (needsTableRefresh && activeEntry !== null) {
        const entryToRefresh = activeEntry;
        const committed = await entryToRefresh.handle.refresh({
          generation: answer.generation,
          live: true,
        });
        if (committed !== false) {
          entryToRefresh.generation = answer.generation;
          entryToRefresh.stale = false;
        } else {
          entryToRefresh.stale = true;
        }
      }
      if (abort.signal.aborted || suspended || gen !== pollGeneration) {
        return;
      }
      generation = answer.generation;
      clearTimeout(timer);
      timer = undefined;
      if (doc.visibilityState !== "hidden") {
        timer = setTimeout(
          () => void refresh(),
          answer.state === "indexing" ? INDEX_POLL_MS : REFRESH_POLL_MS,
        );
      }
    } catch {
      if (!suspended && !abort.signal.aborted && gen === pollGeneration) {
        showFailure();
      }
    }
  }

  /** @param {CollectionAnswer | null} view @returns {string | null} */
  function urlSelectedTableId(view) {
    const address = mb.navigation.current();
    if (!view || !address || normalPath(address.path) !== normalPath(path)) {
      return null;
    }
    const params = new URLSearchParams(address.query ?? "");
    const rawTable = params.get("table");
    if (rawTable && rawTable.length > 0) {
      return rawTable;
    }
    if (params.get("catalog") === "1") {
      return null;
    }
    return isSingleContractFolder(view) ? (view.tables[0]?.id ?? null) : null;
  }

  const onNavigation = () => {
    if (!suspended && !abort.signal.aborted) {
      void show().catch(showFailure);
    }
  };
  const onVisibilityChange = () => {
    if (suspended || abort.signal.aborted) {
      return;
    }
    if (doc.visibilityState === "hidden") {
      clearTimeout(timer);
      timer = undefined;
      pollGeneration += 1;
      return;
    }
    clearTimeout(timer);
    timer = undefined;
    pollGeneration += 1;
    void refresh();
  };
  window.addEventListener("popstate", onNavigation);
  window.addEventListener("metabrowser:navigation-fragment", onNavigation);
  doc.addEventListener?.("visibilitychange", onVisibilityChange);
  void refresh();

  return {
    suspend() {
      if (suspended || abort.signal.aborted) {
        return;
      }
      suspended = true;
      pollGeneration += 1;
      revision += 1;
      clearTimeout(timer);
      timer = undefined;
      window.removeEventListener("popstate", onNavigation);
      window.removeEventListener("metabrowser:navigation-fragment", onNavigation);
      doc.removeEventListener?.("visibilitychange", onVisibilityChange);
      activeEntry?.handle.suspend?.();
      // Dispose inactive detached table hosts on folder suspend so suspended retained
      // folder surfaces hold at most the active table visible to MetabrowserSurfaceStore.
      for (const [id, entry] of [...tableCache.entries()]) {
        if (entry !== activeEntry) {
          tableCache.delete(id);
          entry.host.remove();
          entry.handle.dispose();
        }
      }
    },
    resume() {
      if (!suspended || abort.signal.aborted) {
        return;
      }
      suspended = false;
      pollGeneration += 1;
      window.addEventListener("popstate", onNavigation);
      window.addEventListener("metabrowser:navigation-fragment", onNavigation);
      doc.addEventListener?.("visibilitychange", onVisibilityChange);
      const wantedTable = urlSelectedTableId(current);
      if (activeEntry && wantedTable === activeEntry.tableId) {
        activeEntry.handle.resume?.();
      } else if (current) {
        void show().catch(showFailure);
      }
      if (doc.visibilityState !== "hidden") {
        void refresh();
      }
    },
    dispose() {
      suspended = false;
      pollGeneration += 1;
      abort.abort();
      revision += 1;
      clearTimeout(timer);
      timer = undefined;
      window.removeEventListener("popstate", onNavigation);
      window.removeEventListener("metabrowser:navigation-fragment", onNavigation);
      doc.removeEventListener?.("visibilitychange", onVisibilityChange);
      for (const entry of tableCache.values()) {
        entry.handle.dispose();
      }
      tableCache.clear();
      activeEntry = null;
    },
  };
}

// ── Single-File Record View (`("markdown" | "structured", "record")`) ─────────

/**
 * Single-file SoftSchema Record view for standalone Markdown, YAML, and JSON records.
 *
 * @param {HTMLElement} container
 * @param {{path?: string}} ctx
 */
export function renderRecordFileView(container, ctx) {
  const path = ctx.path ?? "";
  const doc = container.ownerDocument;
  ensureSoftSchemaStyles(doc);
  const abort = new AbortController();

  async function load() {
    container.replaceChildren(mb.createLoadingProgress("missing", "Loading record metadata"));
    try {
      const data = /** @type {RecordDescribeAnswer} */ (
        /** @type {unknown} */ (
          await mb.fetchPluginData("softschema", "describe", { path }, { signal: abort.signal })
        )
      );
      if (abort.signal.aborted) {
        return;
      }
      if (data?.scope !== "record") {
        throw new Error("Unexpected record metadata payload");
      }

      const root = el(doc, "div", { class: "softschema-record-view" });
      const header = el(doc, "div", { class: "softschema-detail-header" });
      header.append(
        el(
          doc,
          "h2",
          { class: "softschema-detail-title" },
          data.table_label || data.contract || "SoftSchema Record",
        ),
      );
      if (data.state) {
        header.append(
          el(doc, "span", { class: "softschema-pill", "data-state": data.state }, data.state),
        );
      }
      if (data.table_query) {
        /** @type {NavTarget} */
        const tableTarget = { path: data.folder_path ?? "", query: data.table_query };
        header.append(
          navLink(
            doc,
            mb.navigation.href(tableTarget),
            "Open in table",
            () => {
              void mb.navigation.open(tableTarget, { viewId: "table" }).catch((error) => {
                console.warn("metabrowser softschema: could not open table view", error);
              });
            },
            { class: "btn softschema-open-table" },
          ),
        );
      }
      root.append(header);

      const meta = el(doc, "dl", { class: "softschema-meta-grid" });
      /** @param {string} label @param {Node | string} value */
      const addMeta = (label, value) => {
        meta.append(el(doc, "dt", {}, label), el(doc, "dd", {}, value));
      };
      if (data.contract) {
        addMeta("Contract", el(doc, "code", { class: "data-literal" }, data.contract));
      }
      addMeta("Validation", data.state || "unknown");
      if (data.envelope) {
        addMeta("Envelope", el(doc, "code", { class: "data-literal" }, data.envelope));
      }
      if (data.schema_path) {
        const schemaPath = data.schema_path;
        addMeta(
          "Schema",
          navLink(
            doc,
            mb.navigation.href({ path: schemaPath }),
            schemaPath,
            () => openFile(schemaPath),
            { class: "softschema-schema-link" },
          ),
        );
      } else {
        addMeta("Schema", el(doc, "span", { class: "softschema-muted" }, "Unbound"));
      }
      if (data.has_body) {
        addMeta("Body", "Markdown document body");
      }
      root.append(meta);

      if (Array.isArray(data.errors) && data.errors.length > 0) {
        const section = el(doc, "section", { class: "softschema-section" });
        section.append(
          el(
            doc,
            "h3",
            { class: "data-label table-catalog-heading" },
            `Errors (${formatInt(data.errors.length)})`,
          ),
        );
        const list = el(doc, "ul", { class: "softschema-diagnostic-list" });
        for (const entry of data.errors) {
          const item = formatDiagnosticEntry(entry);
          const li = el(doc, "li", {
            class: "notice softschema-diagnostic-item",
            "data-severity": "error",
            role: "alert",
          });
          if (item.field) {
            li.append(el(doc, "code", { class: "data-literal" }, item.field));
          }
          li.append(el(doc, "span", {}, item.message));
          list.append(li);
        }
        section.append(list);
        root.append(section);
      }

      if (Array.isArray(data.repairs) && data.repairs.length > 0) {
        const details = el(doc, "details", {
          class: "disclosure-native softschema-repairs",
          open: "",
        });
        details.append(
          el(
            doc,
            "summary",
            { class: "section-disclosure-trigger disclosure-toggle" },
            `Repairs (${formatInt(data.repairs.length)})`,
          ),
        );
        const list = el(doc, "ul", { class: "softschema-diagnostic-list" });
        for (const entry of data.repairs) {
          const item = formatDiagnosticEntry(entry);
          const li = el(doc, "li", {
            class: "notice softschema-diagnostic-item",
            "data-severity": "warning",
          });
          if (item.field) {
            li.append(el(doc, "code", { class: "data-literal" }, item.field));
          }
          li.append(el(doc, "span", {}, item.message));
          list.append(li);
        }
        details.append(list);
        root.append(details);
      }

      container.replaceChildren(root);
    } catch {
      if (abort.signal.aborted) {
        return;
      }
      const row = el(doc, "div", { class: "notice-row" });
      const notice = el(
        doc,
        "div",
        { class: "notice", "data-severity": "error", role: "alert" },
        "Record metadata could not be read.",
      );
      const retry = el(doc, "button", { type: "button", class: "btn" }, "Retry");
      retry.addEventListener("click", () => void load());
      row.append(notice, retry);
      container.replaceChildren(row);
    }
  }

  void load();
  return {
    dispose() {
      abort.abort();
    },
  };
}

// ── Single-File Schema View (`("structured", "schema")`) ──────────────────────

/**
 * Single-file SoftSchema Schema view showing schema metadata, `$defs` chips, and a
 * resolved top-level fields table.
 *
 * @param {HTMLElement} container
 * @param {{path?: string}} ctx
 */
export function renderSchemaFileView(container, ctx) {
  const path = ctx.path ?? "";
  const doc = container.ownerDocument;
  ensureSoftSchemaStyles(doc);
  const abort = new AbortController();

  async function load() {
    container.replaceChildren(mb.createLoadingProgress("missing", "Loading schema summary"));
    try {
      const data = /** @type {SchemaDescribeAnswer} */ (
        /** @type {unknown} */ (
          await mb.fetchPluginData("softschema", "describe", { path }, { signal: abort.signal })
        )
      );
      if (abort.signal.aborted) {
        return;
      }
      if (data?.scope !== "schema") {
        throw new Error("Unexpected schema metadata payload");
      }

      const root = el(doc, "div", { class: "softschema-schema-view" });
      const header = el(doc, "div", { class: "softschema-detail-header" });
      header.append(
        el(
          doc,
          "h2",
          { class: "softschema-detail-title" },
          data.title || data.contract || path || "Schema",
        ),
      );
      const fieldCount = data.field_count ?? data.fields.length;
      const requiredCount = data.required_count ?? 0;
      const stats = [
        `${formatInt(fieldCount)} ${fieldCount === 1 ? "field" : "fields"}`,
        `${formatInt(requiredCount)} required`,
      ];
      if (Array.isArray(data.defs) && data.defs.length > 0) {
        stats.push(
          `${formatInt(data.defs.length)} ${data.defs.length === 1 ? "definition" : "definitions"}`,
        );
      }
      header.append(el(doc, "span", { class: "softschema-detail-stats" }, stats.join(" · ")));
      root.append(header);

      if (data.description) {
        root.append(el(doc, "p", { class: "softschema-detail-desc" }, data.description));
      }

      if (data.contract || data.schema_id) {
        const meta = el(doc, "dl", { class: "softschema-meta-grid" });
        if (data.contract) {
          meta.append(
            el(doc, "dt", {}, "Contract"),
            el(doc, "dd", {}, el(doc, "code", { class: "data-literal" }, data.contract)),
          );
        }
        if (data.schema_id) {
          meta.append(
            el(doc, "dt", {}, "Schema ID"),
            el(doc, "dd", {}, el(doc, "code", { class: "data-literal" }, data.schema_id)),
          );
        }
        root.append(meta);
      }

      if (Array.isArray(data.defs) && data.defs.length > 0) {
        const defsSection = el(doc, "section", { class: "softschema-section" });
        defsSection.append(el(doc, "h3", { class: "data-label table-catalog-heading" }, "$defs"));
        const chips = el(doc, "div", { class: "softschema-defs-list" });
        for (const defName of data.defs) {
          chips.append(el(doc, "span", { class: "softschema-pill" }, defName));
        }
        defsSection.append(chips);
        root.append(defsSection);
      }

      const fieldsSection = el(doc, "section", { class: "softschema-section" });
      fieldsSection.append(el(doc, "h3", { class: "data-label table-catalog-heading" }, "Fields"));
      if (data.fields.length === 0) {
        fieldsSection.append(
          el(doc, "p", { class: "table-empty" }, "This schema defines no top-level properties."),
        );
      } else {
        const table = el(doc, "table", {
          class: "data-grid softschema-fields-table",
          "aria-label": "Schema fields",
        });
        const thead = el(doc, "thead");
        const headRow = el(doc, "tr");
        for (const col of ["Field", "Type", "Required", "Constraints", "Description"]) {
          headRow.append(el(doc, "th", { scope: "col" }, col));
        }
        thead.append(headRow);
        const tbody = el(doc, "tbody");
        for (const field of data.fields) {
          const tr = el(doc, "tr");

          const nameCell = el(doc, "th", { scope: "row" }, field.name);
          if (field.title && field.title !== field.name) {
            nameCell.append(el(doc, "span", { class: "softschema-field-title" }, field.title));
          }
          if (field.definition) {
            nameCell.append(" ", el(doc, "span", { class: "softschema-pill" }, field.definition));
          }

          const typeLabel = `${field.type || "unknown"}${field.list ? "[]" : ""}${field.nullable ? "?" : ""}`;
          const typeCell = el(doc, "td", { class: "data-literal" }, typeLabel);

          const reqCell = el(doc, "td");
          if (field.required) {
            reqCell.append(
              el(doc, "span", { class: "softschema-pill", "data-state": "info" }, "Required"),
            );
          } else {
            reqCell.append(el(doc, "span", { class: "softschema-muted" }, "—"));
          }

          const constraintsCell = el(doc, "td");
          const constraints = el(doc, "span", { class: "softschema-constraint-list" });
          const enumVals = field.list ? (field.item_enum ?? field.enum) : field.enum;
          const fmtVal = field.list ? (field.item_format ?? field.format) : field.format;
          const patternVal = field.list ? (field.item_pattern ?? field.pattern) : field.pattern;
          if (Array.isArray(enumVals) && enumVals.length > 0) {
            constraints.append(
              el(doc, "span", { class: "softschema-pill" }, `enum: ${enumVals.join(", ")}`),
            );
          }
          if (fmtVal) {
            constraints.append(el(doc, "span", { class: "softschema-pill" }, `format: ${fmtVal}`));
          }
          if (patternVal) {
            constraints.append(el(doc, "code", { class: "data-literal" }, patternVal));
          }
          if (constraints.childNodes.length > 0) {
            constraintsCell.append(constraints);
          } else {
            constraintsCell.append(el(doc, "span", { class: "softschema-muted" }, "—"));
          }

          const descCell = el(doc, "td");
          if (field.description) {
            descCell.append(field.description);
          } else {
            descCell.append(el(doc, "span", { class: "softschema-muted" }, "—"));
          }

          tr.append(nameCell, typeCell, reqCell, constraintsCell, descCell);
          tbody.append(tr);
        }
        table.append(thead, tbody);
        fieldsSection.append(table);
      }
      root.append(fieldsSection);
      container.replaceChildren(root);
    } catch {
      if (abort.signal.aborted) {
        return;
      }
      const row = el(doc, "div", { class: "notice-row" });
      const notice = el(
        doc,
        "div",
        { class: "notice", "data-severity": "error", role: "alert" },
        "Schema metadata could not be read.",
      );
      const retry = el(doc, "button", { type: "button", class: "btn" }, "Retry");
      retry.addEventListener("click", () => void load());
      row.append(notice, retry);
      container.replaceChildren(row);
    }
  }

  void load();
  return {
    dispose() {
      abort.abort();
    },
  };
}

mb.registerView("folder", "table", { render: renderFolderTable });
mb.registerView("markdown", "record", { render: renderRecordFileView });
mb.registerView("structured", "record", { render: renderRecordFileView });
mb.registerView("structured", "schema", { render: renderSchemaFileView });
