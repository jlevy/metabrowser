// The table view's state and decisions, with no DOM and no SDK: what the address says
// the view shows, the rows request it makes, how a cell is presented, which columns fit,
// which rows the window draws, and where a key moves the focus.
//
// table-view.js draws what these decide. Everything here is a pure function of its
// arguments, so tests/dom/table-view-session.js runs it, with the view, from the command
// line.
//
// The address. The table's state is the query on the table's own address, in the names
// the rows route takes (metabrowser.table_source.parse_table_query), so a link reproduces
// the view and Back restores it: `sort`, `order`, `q`, `f.<field>=<op>:<value>`, `ref`,
// `cols`, and `record`, the open record's key, which only the view reads. `cols` repeats,
// one field each (`cols=a&cols=b`), since a field's name may hold a comma. A parameter
// the view does not own, such as the shell's `plain=1`, is kept as it was.

/** @typedef {"asc" | "desc"} TableOrder */
/** @typedef {"eq" | "ne" | "lt" | "le" | "gt" | "ge" | "null" | "notnull" | "contains"} TableFilterOp */
/** @typedef {Readonly<{field: string, op: TableFilterOp, value: string | null}>} TableFilter */
/**
 * @typedef {Readonly<{
 *   sort: string | null,
 *   order: TableOrder,
 *   q: string,
 *   filters: ReadonlyArray<TableFilter>,
 *   ref: string | null,
 *   via?: string,
 *   cols: ReadonlyArray<string> | null,
 *   record: string | null,
 *   other: ReadonlyArray<readonly [string, string]>,
 * }>} TableState
 */
/**
 * A field descriptor as the schema route sends it (metabrowser.table_source.field_wire).
 *
 * @typedef {Readonly<{
 *   name: string,
 *   title?: string | null,
 *   description?: string,
 *   type: string,
 *   declared_type?: string | null,
 *   key?: boolean,
 *   list?: boolean,
 *   enum?: ReadonlyArray<string> | null,
 *   format?: string | null,
 *   ref?: Readonly<{table: string, fields: ReadonlyArray<string>, to: ReadonlyArray<string>}> | null,
 *   sortable?: boolean,
 *   sort_note?: string | null,
 *   filterable?: boolean,
 *   numeric?: boolean,
 * }>} TableField
 */
/** @typedef {Readonly<{key: string, cells: Readonly<Record<string, unknown>>}>} TableRow */
/**
 * The rows route's envelope, the parts the view reads.
 *
 * @typedef {Readonly<{
 *   rows: ReadonlyArray<TableRow>,
 *   columns: ReadonlyArray<string>,
 *   next_after: string | null,
 *   complete: boolean,
 *   truncated: boolean,
 *   reason?: string | null,
 *   count: number | null,
 *   count_complete: boolean,
 *   estimate?: number | null,
 *   skipped?: number,
 *   examined?: number | null,
 *   searched?: ReadonlyArray<string> | null,
 *   sort_refused?: string | null,
 *   limit?: number | null,
 *   generation?: string,
 *   baseIndex?: number,
 * }>} TablePage
 */
/**
 * A saved page-boundary cursor in a table's row stream: passing `after` to the rows route
 * fetches rows starting at 0-based logical row `index` (`index: 0` always has `after: null`).
 *
 * @typedef {Readonly<{index: number, after: string | null}>} CursorAnchor
 */
/**
 * The bounded retained slice of a windowed table's result stream.
 *
 * @typedef {{
 *   baseIndex: number,
 *   rows: TableRow[],
 *   anchors: CursorAnchor[],
 *   next_after: string | null,
 *   complete: boolean,
 * }} RetainedSlice
 */
/**
 * Resolved physical scroll segment and visible/mounted logical bounds for a windowed table.
 *
 * @typedef {Readonly<{
 *   start: number,
 *   end: number,
 *   drawnStart: number,
 *   drawnEnd: number,
 *   visibleStart: number,
 *   visibleEnd: number,
 *   segmentStart: number,
 *   segmentEnd: number,
 *   beforeSpacerPx: number,
 *   afterSpacerPx: number,
 *   scrollTop: number,
 *   rebased: boolean,
 * }>} ScrollWindowLayout
 */

/** The filter operators, in the order the header menu offers them. */
export const FILTER_OPS = /** @type {const} */ ([
  "eq",
  "ne",
  "contains",
  "lt",
  "le",
  "gt",
  "ge",
  "null",
  "notnull",
]);
/** Operators that take no value. */
const VALUELESS = new Set(["null", "notnull"]);
/** What each operator says in a filter chip and the header menu. */
export const FILTER_OP_LABELS = Object.freeze({
  eq: "is",
  ne: "is not",
  contains: "contains",
  lt: "<",
  le: "≤",
  gt: ">",
  ge: "≥",
  null: "is null",
  notnull: "is not null",
});
/** The view's own parameters, in the order the address writes them. */
const OWNED = new Set(["sort", "order", "q", "ref", "via", "cols", "record"]);

/** The state of a table with nothing chosen: the source's order, every default column. */
export const EMPTY_STATE = Object.freeze(
  /** @type {TableState} */ ({
    sort: null,
    order: "asc",
    q: "",
    filters: [],
    ref: null,
    cols: null,
    record: null,
    other: [],
  }),
);

/** @param {string} value @returns {value is TableFilterOp} */
function isFilterOp(value) {
  return /** @type {ReadonlyArray<string>} */ (FILTER_OPS).includes(value);
}

/**
 * The view's state from its address's query (without the `?`). A filter the view could
 * not have written, such as one with no operator, is kept as written, so the route's
 * refusal names it, rather than dropped without a word. Multiple filters on one field
 * (for example, numeric or date ranges) are kept in order.
 *
 * @param {string} query
 * @returns {TableState}
 */
export function parseState(query) {
  const params = new URLSearchParams(query);
  /** @type {TableFilter[]} */
  const filters = [];
  /** @type {Array<readonly [string, string]>} */
  const other = [];
  /** @type {Record<string, string>} */
  const owned = {};
  /** @type {string[]} */
  const cols = [];
  for (const [name, value] of params) {
    if (name.startsWith("f.") && name.length > 2) {
      const field = name.slice(2);
      const colon = value.indexOf(":");
      const op = colon < 0 ? value : value.slice(0, colon);
      const operand = colon < 0 ? null : value.slice(colon + 1);
      filters.push(
        Object.freeze({
          field,
          op: isFilterOp(op) ? op : /** @type {TableFilterOp} */ (op),
          value: VALUELESS.has(op) ? null : operand,
        }),
      );
    } else if (name === "cols") {
      if (value) {
        cols.push(value);
      }
    } else if (OWNED.has(name)) {
      owned[name] = value;
    } else {
      other.push([name, value]);
    }
  }
  return Object.freeze({
    sort: owned.sort || null,
    order: owned.order === "desc" ? "desc" : "asc",
    q: owned.q ?? "",
    filters: Object.freeze(filters),
    ref: owned.ref || null,
    ...(owned.via !== undefined ? { via: owned.via } : {}),
    cols: cols.length ? Object.freeze(cols) : null,
    record: owned.record || null,
    other: Object.freeze(other),
  });
}

/**
 * The address's query for *state*, in one order, so one state has one address: the
 * view's own parameters, then any it does not own, as they came.
 *
 * @param {TableState} state
 * @returns {string}
 */
export function stateQuery(state) {
  const params = new URLSearchParams();
  if (state.sort) {
    params.set("sort", state.sort);
    if (state.order === "desc") {
      params.set("order", "desc");
    }
  }
  if (state.q) {
    params.set("q", state.q);
  }
  for (const filter of state.filters) {
    params.append(`f.${filter.field}`, filterValue(filter));
  }
  if (state.ref) {
    params.set("ref", state.ref);
  }
  if (state.via !== undefined) {
    params.set("via", state.via);
  }
  for (const name of state.cols ?? []) {
    params.append("cols", name);
  }
  if (state.record) {
    params.set("record", state.record);
  }
  for (const [name, value] of state.other) {
    params.append(name, value);
  }
  return params.toString();
}

/** @param {TableFilter} filter */
function filterValue(filter) {
  return VALUELESS.has(filter.op) ? filter.op : `${filter.op}:${filter.value ?? ""}`;
}

/**
 * The rows route's parameters for *state*: its query, one page of at most *limit* rows,
 * after the cursor *after*. `cols` is a list, which the SDK sends one field a parameter.
 * `path` is the caller's.
 *
 * A cursor holds the sort and order it was made for, and the route refuses it under
 * another, so *after* must come from an answer to this same *state*'s rows: a new
 * question starts again from its first page.
 *
 * @param {TableState} state
 * @param {{after?: string | null, limit: number}} page
 * @returns {Record<string, string | string[]>}
 */
export function rowsParams(state, page) {
  /** @type {Record<string, string | string[]>} */
  const params = {};
  if (state.sort) {
    params.sort = state.sort;
    params.order = state.order;
  }
  if (state.q) {
    params.q = state.q;
  }
  for (const filter of state.filters) {
    const param = `f.${filter.field}`;
    const value = filterValue(filter);
    const existing = params[param];
    if (existing === undefined) {
      params[param] = value;
    } else if (Array.isArray(existing)) {
      existing.push(value);
    } else {
      params[param] = [existing, value];
    }
  }
  if (state.ref) {
    params.ref = state.ref;
  }
  if (state.via !== undefined) {
    params.via = state.via;
  }
  if (state.cols) {
    params.cols = [...state.cols];
  }
  if (page.after) {
    params.after = page.after;
  }
  params.limit = String(page.limit);
  return params;
}

/**
 * Whether two states ask the rows route the same question, so the rows held answer both
 * and only the record, or nothing, differs.
 *
 * @param {TableState} left
 * @param {TableState} right
 */
export function sameRows(left, right) {
  const query = (/** @type {TableState} */ state) => {
    const params = new URLSearchParams();
    for (const [name, value] of Object.entries(rowsParams(state, { limit: 1 }))) {
      for (const item of Array.isArray(value) ? value : [value]) {
        params.append(name, item);
      }
    }
    return params.toString();
  };
  return query(left) === query(right);
}

/**
 * The state after the reader asks to sort by *field* in *order*, or, with no order, the
 * next step of a header's click: the source's order, then ascending, then descending,
 * then the source's order again.
 *
 * @param {TableState} state
 * @param {string} field
 * @param {TableOrder | null} [order]
 * @returns {TableState}
 */
export function withSort(state, field, order) {
  if (order === null) {
    return Object.freeze({ ...state, sort: null, order: "asc" });
  }
  if (order) {
    return Object.freeze({ ...state, sort: field, order });
  }
  if (state.sort !== field) {
    return Object.freeze({ ...state, sort: field, order: "asc" });
  }
  if (state.order === "asc") {
    return Object.freeze({ ...state, sort: field, order: "desc" });
  }
  return Object.freeze({ ...state, sort: null, order: "asc" });
}

/**
 * The state with *filter* in place of any filter on the same field and operator, at the
 * end of the chips, so distinct operators on one field (for example, `ge` and `lt` range
 * bounds) compose cleanly.
 *
 * @param {TableState} state
 * @param {TableFilter} filter
 * @returns {TableState}
 */
export function withFilter(state, filter) {
  const value = VALUELESS.has(filter.op) ? null : (filter.value ?? "");
  const kept = state.filters.filter(
    (item) => !(item.field === filter.field && item.op === filter.op),
  );
  return Object.freeze({
    ...state,
    filters: Object.freeze([...kept, Object.freeze({ ...filter, value })]),
  });
}

/**
 * The state without the filter on *field* (and optionally matching *op* and *value*); with
 * no field, without every filter, the search, and the reference filter (including `via`).
 *
 * @param {TableState} state
 * @param {string} [field]
 * @param {TableFilterOp | string} [op]
 * @param {string | null} [value]
 * @returns {TableState}
 */
export function withoutFilter(state, field, op, value) {
  if (field === undefined) {
    return Object.freeze({
      ...state,
      filters: Object.freeze([]),
      q: "",
      ref: null,
      via: undefined,
    });
  }
  return Object.freeze({
    ...state,
    filters: Object.freeze(
      state.filters.filter((item) => {
        if (item.field !== field) {
          return true;
        }
        if (op === undefined) {
          return false;
        }
        if (item.op !== op) {
          return true;
        }
        if (value === undefined) {
          return false;
        }
        return item.value !== value;
      }),
    ),
  });
}

/**
 * @param {TableState} state
 * @param {string} q
 * @returns {TableState}
 */
export function withSearch(state, q) {
  return Object.freeze({ ...state, q: q.trim() });
}

/**
 * The state with the reader's choice of columns, or the defaults again with null.
 *
 * @param {TableState} state
 * @param {ReadonlyArray<string> | null} cols
 * @returns {TableState}
 */
export function withColumns(state, cols) {
  return Object.freeze({ ...state, cols: cols?.length ? Object.freeze([...cols]) : null });
}

/**
 * @param {TableState} state
 * @param {string | null} key
 * @returns {TableState}
 */
export function withRecord(state, key) {
  return Object.freeze({ ...state, record: key });
}

/**
 * The state with the reference filter, rows that reference one record (`<table>:<key>`;
 * the route splits it at its last colon, since a key token holds none and a table's name
 * may).
 *
 * @param {TableState} state
 * @param {string | null} ref
 * @param {string} [via] The two field lists of a declared relationship, as JSON.
 * @returns {TableState}
 */
export function withRef(state, ref, via) {
  return Object.freeze({ ...state, ref, via: ref ? via : undefined });
}

/**
 * Whether the state narrows the rows, so an empty answer says "no rows match".
 *
 * @param {TableState} state
 */
export function isFiltered(state) {
  return state.filters.length > 0 || state.q !== "" || state.ref !== null;
}

/**
 * The state without what the schema no longer offers: a sort, filter, or chosen column on
 * a field it does not have. Returns the state, and the names it dropped, so the view can
 * say so.
 *
 * @param {TableState} state
 * @param {ReadonlyArray<TableField>} fields
 * @returns {{state: TableState, dropped: string[]}}
 */
export function reconcileState(state, fields) {
  const names = new Set(fields.map((field) => field.name));
  /** @type {Set<string>} */
  const dropped = new Set();
  const sortField = state.sort ? fields.find((field) => field.name === state.sort) : null;
  let next = state;
  if (state.sort && !sortField?.sortable) {
    dropped.add(state.sort);
    next = withSort(next, state.sort, null);
  }
  const filters = state.filters.filter((filter) => {
    const keep = names.has(filter.field);
    if (!keep) {
      dropped.add(filter.field);
    }
    return keep;
  });
  const cols = state.cols?.filter((name) => {
    const keep = names.has(name);
    if (!keep) {
      dropped.add(name);
    }
    return keep;
  });
  if (dropped.size === 0) {
    return { state, dropped: [] };
  }
  next = Object.freeze({
    ...next,
    filters: Object.freeze(filters),
    cols: cols?.length ? Object.freeze(cols) : null,
  });
  return { state: next, dropped: [...dropped] };
}

// ── Cells ──────────────────────────────────────────────────────

/**
 * Nested object-array presentation bounds mirroring metabrowser.table_source:
 * arrays up to SUBTABLE_INLINE_MAX_ROWS render whole inline in Record Detail; larger
 * arrays render a SUBTABLE_PREVIEW_ROWS × SUBTABLE_PREVIEW_COLS scalar-first preview
 * alongside an "Open full table" action.
 */
export const SUBTABLE_INLINE_MAX_ROWS = 10;
export const SUBTABLE_PREVIEW_ROWS = 5;
export const SUBTABLE_PREVIEW_COLS = 6;

/**
 * How one cell is drawn.
 *
 * - `kind`: `absent` (a short row's missing cell), `null`, `empty` (the empty string),
 *   `text`, `number`, `boolean`, `list`, `json`, `blob`, `ref`, `subtable` (a nested
 *   object array), `unpreviewed` (a value too large to preview), or `error` (one the
 *   source refused);
 * - `text`: what the cell shows, already cut by the server where it says so;
 * - `tip`: what the shared tooltip adds, the whole text of a value the clamp may hide, or
 *   what a marker means;
 * - `cut`: the whole value's length in characters, when the page holds a preview;
 * - `size`: the whole value's size in bytes, when the page holds a preview and the source
 *   knows only that (a SQLite text read in part);
 * - `truncated`: true when a preview was cut without walking the full value for an exact length;
 * - `missing`: a reference no row of the referenced table holds, drawn as its value;
 * - `stored`: the stored type of a value whose type differs from its column's;
 * - `invalid`: the text was not valid UTF-8 and was decoded with replacement characters;
 * - `literal`: drawn in the monospaced face, as a key, timestamp, hex, or JSON is;
 * - `filter`: the filter a click on the value adds, for an enum or boolean value;
 * - `href`: a safe external `http:` / `https:` link for `url` / `uri` formatted fields;
 * - `items`: individual scalar labels for `list` cells, rendered as inline chips;
 * - `refItems`: per-element reference metadata for `list` cells carrying `{ref}` items;
 * - `ref`: the record a reference names;
 * - `subtable`: nested object-array summary, optional drill-down target, and preview rows.
 *
 * @typedef {{
 *   text: string,
 *   ref: {table: string, key: string, label: string} | null,
 *   missing: boolean,
 *   tip: string | null,
 * }} ListRefItem
 *
 * @typedef {{
 *   count: number,
 *   columns: ReadonlyArray<string>,
 *   target: {path: string, table: string | null} | null,
 *   previewRows: ReadonlyArray<Readonly<Record<string, unknown>>> | null,
 *   label: string | null,
 * }} SubtableView
 *
 * @typedef {{
 *   kind: "absent" | "null" | "empty" | "text" | "number" | "boolean" | "list" | "json" | "blob" | "ref" | "subtable" | "unpreviewed" | "error",
 *   text: string,
 *   tip: string | null,
 *   cut: number | null,
 *   size: number | null,
 *   truncated: boolean,
 *   missing: boolean,
 *   stored: string | null,
 *   invalid: boolean,
 *   literal: boolean,
 *   filter: TableFilter | null,
 *   href: string | null,
 *   items: ReadonlyArray<string> | null,
 *   refItems: ReadonlyArray<ListRefItem> | null,
 *   ref: {table: string, key: string, label: string} | null,
 *   subtable: SubtableView | null,
 * }} CellView
 */

/** Field types whose values are literals, drawn in the monospaced face. */
const LITERAL_TYPES = new Set(["date", "datetime", "json", "blob"]);

/** @param {string} text @returns {string | null} */
function safeExternalHref(text) {
  const trimmed = text.trim();
  if (!/^https?:\/\//i.test(trimmed) || /\s/.test(trimmed)) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}

/** @param {TableField | undefined} field */
function isUrlField(field) {
  return field?.format === "url" || field?.format === "uri";
}

/** @param {TableField | undefined} field */
function isFilterableField(field) {
  return Boolean(field?.filterable);
}

/**
 * Whether a field's values are literals, drawn in the monospaced face: a key, or a date,
 * time, JSON, or bytes.
 *
 * @param {TableField | undefined} field
 */
export function literalField(field) {
  return Boolean(field && (field.key || LITERAL_TYPES.has(field.type)));
}

/** @param {unknown} value @returns {value is Record<string, unknown>} */
function isEnvelope(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * How *cell* is drawn in a column of *field*. A cell missing from a row's `cells` is
 * `undefined`, which a source distinguishes from null.
 *
 * @param {unknown} cell
 * @param {TableField | undefined} field
 * @returns {CellView}
 */
export function presentCell(cell, field) {
  /** @type {CellView} */
  const view = {
    kind: "text",
    text: "",
    tip: null,
    cut: null,
    size: null,
    truncated: false,
    missing: false,
    stored: null,
    invalid: false,
    literal: literalField(field),
    filter: null,
    href: null,
    items: null,
    refItems: null,
    ref: null,
    subtable: null,
  };
  if (isEnvelope(cell) && "stored" in cell && "value" in cell) {
    const inner = presentCell(cell.value, field);
    const stored = String(cell.stored);
    return {
      ...inner,
      stored,
      filter: null,
      tip: joinTips(inner.tip, `Stored as ${stored}, not ${field?.type ?? "this column's type"}`),
    };
  }
  if (cell === undefined) {
    return { ...view, kind: "absent", tip: ABSENT_TEXT };
  }
  if (cell === null) {
    return { ...view, kind: "null", text: "null", literal: true };
  }
  if (cell === "") {
    return { ...view, kind: "empty" };
  }
  if (typeof cell === "string") {
    const filter =
      isFilterableField(field) && field?.enum?.includes(cell) ? eqFilter(field, cell) : null;
    const href = isUrlField(field) ? safeExternalHref(cell) : null;
    return { ...view, text: cell, tip: cell, filter, href };
  }
  if (typeof cell === "number") {
    return { ...view, kind: "number", text: String(cell) };
  }
  if (typeof cell === "boolean") {
    const text = String(cell);
    return {
      ...view,
      kind: "boolean",
      text,
      filter: isFilterableField(field) && field ? eqFilter(field, text) : null,
    };
  }
  if (Array.isArray(cell)) {
    const presented = cell.map((item) => presentCell(item, undefined));
    const items = presented.map((item) => item.text);
    const hasRefs = presented.some((item) => item.ref !== null || item.missing);
    const refItems = hasRefs
      ? presented.map((item) => ({
          text: item.text,
          ref: item.ref,
          missing: item.missing,
          tip: item.tip,
        }))
      : null;
    const text = items.join(", ");
    return { ...view, kind: "list", text, tip: text || null, items, refItems };
  }
  if (!isEnvelope(cell)) {
    return { ...view, text: String(cell) };
  }
  if (typeof cell.int === "string") {
    return { ...view, kind: "number", text: cell.int };
  }
  if (typeof cell.real === "string") {
    const text = { inf: "Infinity", "-inf": "−Infinity", nan: "NaN" }[cell.real] ?? cell.real;
    return { ...view, kind: "number", text };
  }
  if (typeof cell.text === "string") {
    const length = typeof cell.length === "number" ? cell.length : null;
    const size = typeof cell.bytes === "number" ? cell.bytes : null;
    const truncated = cell.truncated === true && length === null && size === null;
    const invalid = cell.invalid_utf8 === true;
    const notes = [
      length !== null ? `${formatCount(length)} characters; the record shows more` : null,
      size !== null ? `${formatCount(size)} bytes; the record shows more` : null,
      truncated ? "Truncated; the record shows more" : null,
      invalid ? "Not valid UTF-8: unreadable bytes are shown as �" : null,
    ];
    return {
      ...view,
      kind: cell.text === "" && length === null && size === null && !truncated ? "empty" : "text",
      text: cell.text,
      cut: length,
      size,
      truncated,
      invalid,
      href:
        length === null && size === null && !truncated && isUrlField(field)
          ? safeExternalHref(cell.text)
          : null,
      tip: joinTips(cell.text, ...notes),
    };
  }
  if (typeof cell.blob === "string" || typeof cell.hex === "string") {
    const length = typeof cell.length === "number" ? cell.length : null;
    const hex = typeof cell.hex === "string" ? cell.hex : "";
    return {
      ...view,
      kind: "blob",
      literal: true,
      text: hex,
      cut: length,
      tip: length !== null ? `${formatCount(length)} bytes` : null,
    };
  }
  if ("json" in cell) {
    if (
      field?.list &&
      Array.isArray(cell.json) &&
      cell.json.every((item) => item === null || typeof item !== "object")
    ) {
      const items = cell.json.map((item) => presentCell(item, undefined).text);
      const text = items.join(", ");
      return { ...view, kind: "list", literal: false, text, tip: text || null, items };
    }
    const preview = typeof cell.preview === "string" ? cell.preview : JSON.stringify(cell.json);
    return { ...view, kind: "json", literal: true, text: preview ?? "", tip: preview ?? null };
  }
  if (isEnvelope(cell.subtable) && typeof cell.subtable.count === "number") {
    const raw = cell.subtable;
    const count = Math.max(0, Math.floor(cell.subtable.count));
    const columns = Array.isArray(raw.columns)
      ? raw.columns.filter((col) => typeof col === "string" && col.length > 0)
      : [];
    const rawTarget = isEnvelope(raw.target) ? raw.target : null;
    const target =
      count > 0 && rawTarget && typeof rawTarget.path === "string" && rawTarget.path.length > 0
        ? {
            path: rawTarget.path,
            table:
              typeof rawTarget.table === "string" && rawTarget.table.length > 0
                ? rawTarget.table
                : null,
          }
        : null;
    const previewRows = Array.isArray(raw.preview_rows)
      ? raw.preview_rows.filter((item) => isEnvelope(item))
      : null;
    const label = typeof raw.label === "string" && raw.label.length > 0 ? raw.label : null;
    const noun = count === 1 ? "row" : "rows";
    const text = count === 0 ? "0" : `${formatCount(count)} ${noun}`;
    const colSummary =
      columns.length > SUBTABLE_PREVIEW_COLS
        ? `${columns.slice(0, SUBTABLE_PREVIEW_COLS).join(", ")}, …`
        : columns.join(", ");
    const tip =
      count === 0
        ? null
        : target
          ? `Open ${formatCount(count)} ${noun} as table${colSummary ? ` · ${colSummary}` : ""}`
          : `View ${formatCount(count)} ${noun} in record${colSummary ? ` · ${colSummary}` : ""}`;
    return {
      ...view,
      kind: "subtable",
      literal: false,
      text,
      tip,
      subtable: { count, columns, target, previewRows, label },
    };
  }
  if (isEnvelope(cell.ref)) {
    const ref = cell.ref;
    const label = ref.label === null || ref.label === undefined ? String(ref.key) : ref.label;
    if (ref.missing === true) {
      // A value no row of the referenced table holds: shown as itself, marked, with no
      // record to open.
      const text = presentCell(label, undefined).text;
      return {
        ...view,
        text,
        missing: true,
        tip: joinTips(
          text,
          `No row of ${String(ref.table ?? "the referenced table")} has this value`,
        ),
      };
    }
    return {
      ...view,
      kind: "ref",
      text: presentCell(label, undefined).text,
      ref: { table: String(ref.table ?? ""), key: String(ref.key ?? ""), label: String(label) },
    };
  }
  if (typeof cell.error === "string") {
    return { ...view, kind: "error", text: "unreadable", tip: cell.error };
  }
  if (cell.preview === false && typeof cell.length === "number") {
    return {
      ...view,
      kind: "unpreviewed",
      text: `${formatCount(cell.length)} bytes`,
      tip: "Too large to preview in the table",
    };
  }
  const text = JSON.stringify(cell);
  return { ...view, kind: "json", literal: true, text, tip: text };
}

/**
 * What an absent cell says: the row has no value at all for the field, as a delimited
 * row shorter than its header has none, or a record that lacks the key.
 */
export const ABSENT_TEXT = "No value: this row does not have this field";

/**
 * The JSON value a cell carries whole, which a record draws as a tree: a `{json}` cell's,
 * also inside a `{value, stored}` one, or null when the cell carries none, as a nested
 * value past the record's bound, which arrives as its JSON text cut.
 *
 * @param {unknown} cell
 * @returns {{value: unknown} | null}
 */
export function jsonValue(cell) {
  if (!isEnvelope(cell)) {
    return null;
  }
  if ("stored" in cell && "value" in cell) {
    return jsonValue(cell.value);
  }
  return "json" in cell ? { value: cell.json } : null;
}

/** @param {TableField} field @param {string} value @returns {TableFilter} */
function eqFilter(field, value) {
  return Object.freeze({ field: field.name, op: "eq", value });
}

/** @param {...(string | null)} parts */
function joinTips(...parts) {
  const kept = parts.filter((part) => part !== null && part !== "");
  return kept.length ? kept.join("\n") : null;
}

/**
 * A count with a comma between each three digits, in every locale. The host's
 * `formatInteger` follows the reader's locale, but the model does not reach the SDK, and
 * one fixed form keeps what the browserless session prints the same on every machine.
 *
 * @param {number} value
 */
export function formatCount(value) {
  return Math.round(value)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** @param {Readonly<Record<string, unknown>>} record @param {string} name @returns {unknown} */
function ownProp(record, name) {
  return Object.hasOwn(record, name) ? record[name] : undefined;
}

/**
 * The text a row's cells copy as: tab-separated values, one row a line, after a header
 * line of the columns. A tab or line break inside a value is a space, so each row stays
 * one line of the right number of fields.
 *
 * @param {ReadonlyArray<string>} columns
 * @param {ReadonlyArray<TableRow>} rows
 * @param {ReadonlyArray<TableField>} fields
 */
export function rowsTsv(columns, rows, fields) {
  const byName = new Map(fields.map((field) => [field.name, field]));
  const clean = (/** @type {string} */ text) => text.replace(/[\t\r\n]+/g, " ");
  const lines = [columns.map(clean).join("\t")];
  for (const row of rows) {
    lines.push(
      columns
        .map((name) => {
          const view = presentCell(ownProp(row.cells, name), byName.get(name));
          return view.kind === "absent" ? "" : clean(view.text);
        })
        .join("\t"),
    );
  }
  return `${lines.join("\n")}\n`;
}

/**
 * The text rows copy as when exported as RFC 4180 comma-separated values.
 *
 * @param {ReadonlyArray<string>} columns
 * @param {ReadonlyArray<TableRow>} rows
 * @param {ReadonlyArray<TableField>} fields
 */
export function rowsCsv(columns, rows, fields) {
  const byName = new Map(fields.map((field) => [field.name, field]));
  /** @param {string} value */
  const quote = (value) => (/[",\r\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value);
  const lines = [columns.map(quote).join(",")];
  for (const row of rows) {
    lines.push(
      columns
        .map((name) => {
          const view = presentCell(ownProp(row.cells, name), byName.get(name));
          return view.kind === "absent" ? "" : quote(view.text);
        })
        .join(","),
    );
  }
  return `${lines.join("\n")}\n`;
}

/**
 * Plain JS value of a cell for JSON copy/export.
 *
 * @param {unknown} cell
 * @param {TableField | undefined} field
 * @returns {unknown}
 */
export function cellExportValue(cell, field) {
  const view = presentCell(cell, field);
  if (view.kind === "absent") {
    return undefined;
  }
  if (view.kind === "null") {
    return null;
  }
  const jv = jsonValue(cell);
  if (jv !== null) {
    return jv.value;
  }
  if (view.kind === "subtable" && view.subtable) {
    if (view.subtable.count === 0) {
      return [];
    }
    if (view.subtable.previewRows && view.subtable.previewRows.length === view.subtable.count) {
      return view.subtable.previewRows;
    }
    return {
      count: view.subtable.count,
      columns: [...view.subtable.columns],
      ...(view.subtable.previewRows ? { preview_rows: view.subtable.previewRows } : {}),
    };
  }
  if (view.kind === "list" && view.items) {
    return [...view.items];
  }
  if (typeof cell === "number" || typeof cell === "boolean") {
    return cell;
  }
  return view.text;
}

/**
 * The text rows copy as when exported as formatted JSON.
 *
 * @param {ReadonlyArray<string>} columns
 * @param {ReadonlyArray<TableRow>} rows
 * @param {ReadonlyArray<TableField>} fields
 */
export function rowsJson(columns, rows, fields) {
  const byName = new Map(fields.map((field) => [field.name, field]));
  const items = rows.map((row) => {
    /** @type {Record<string, unknown>} */
    const item = Object.create(null);
    for (const name of columns) {
      const val = cellExportValue(ownProp(row.cells, name), byName.get(name));
      if (val !== undefined) {
        item[name] = val;
      }
    }
    return item;
  });
  return `${JSON.stringify(items, null, 2)}\n`;
}

// ── What the status line says ─────────────────────────────────

/**
 * How many rows the answer covers, as the status line says it: an exact count, a lower
 * bound ("at least"), or an estimate ("about").
 *
 * @param {TablePage} page
 * @param {boolean} filtered
 */
export function countText(page, filtered) {
  const noun = (/** @type {number} */ n) => (n === 1 ? "row" : "rows");
  const reached = (page.baseIndex ?? 0) + page.rows.length;
  if (page.reason === "budget" && page.rows.length === 0) {
    return typeof page.examined === "number"
      ? `0 matches in first ${formatCount(page.examined)} rows`
      : "0 matches so far";
  }
  if (page.count !== null && page.count !== undefined) {
    const shown = page.count_complete ? page.count : Math.max(page.count, reached);
    const count = formatCount(shown);
    if (!page.count_complete) {
      return `At least ${count} ${noun(shown)}${filtered ? " match" : ""}`;
    }
    if (filtered) {
      return `${count} ${noun(page.count)} ${page.count === 1 ? "matches" : "match"}`;
    }
    return `${count} ${noun(page.count)}`;
  }
  if (typeof page.estimate === "number") {
    return `About ${formatCount(page.estimate)} ${noun(page.estimate)}`;
  }
  return `${formatCount(reached)}+ rows`;
}

/**
 * The field a sort could not be done by in the time a request may take, when *page* is
 * that refusal (`sort_budget`): it has no rows, and is not an empty table.
 *
 * @param {TablePage} page
 * @returns {string | null}
 */
export function sortRefused(page) {
  return page.reason === "sort_budget" ? (page.sort_refused ?? "") : null;
}

/**
 * What the reader is told about an answer that is not the whole story: a source that
 * read only part of its content, a scan that ran out of time, a cursor from before the
 * content changed, and values a search or filter could not read. Each is a sentence. A
 * refused sort is the view's own notice, with the way back (`sortRefused`).
 *
 * The rows route says a source was cut (`truncated`) without saying where, so the words
 * say only what the answer itself shows: an exact count says every row was read, so what
 * was cut is values within them; a lower bound says the rows go on past what was read.
 * Neither names a file, since a table's source need not be one.
 *
 * @param {TablePage} page
 * @returns {string[]}
 */
export function pageNotes(page) {
  /** @type {string[]} */
  const notes = [];
  if (page.truncated || page.reason === "source_truncated") {
    if (page.count_complete) {
      notes.push("Some values in this table are too large to show.");
    } else {
      // Where the read stopped, and why, are the page's (`reason`, `examined`), for an
      // agent (docs/design-system-messages.md).
      notes.push(
        "Only part of this table is shown, and counts, sorts, and filters cover that part.",
      );
    }
  }
  if (page.reason === "budget") {
    if (page.rows.length > 0) {
      const examined = typeof page.examined === "number" ? formatCount(page.examined) : "some";
      notes.push(`These are the matches among the first ${examined} rows.`);
    }
  } else if (page.reason === "cursor_expired") {
    notes.push("This table changed while it was being read; reload the page to continue.");
  }
  if (page.skipped) {
    notes.push(
      `${formatCount(page.skipped)} ${page.skipped === 1 ? "value was" : "values were"} too large to search.`,
    );
  }
  return notes;
}

/**
 * What an empty answer to a filtered question says: no rows match, or, when the scan ran
 * out of time before it found any, none among the rows it reached, which is all it knows.
 *
 * @param {TablePage} page
 */
export function noMatchText(page) {
  if (page.reason === "budget") {
    return typeof page.examined === "number"
      ? `No matches among the first ${formatCount(page.examined)} rows.`
      : "No matches among the rows read.";
  }
  return "No rows match.";
}

/**
 * The answer a question's pages make together, as the view holds it: the rows of every
 * page, the first page's count and columns, and the last page's word on whether the
 * question is complete, why not, how far a scan reached, and where to read on. A page
 * whose generation differs from the first's continues a table that changed under the
 * cursor, so its rows are not taken and the answer ends there, as `cursor_expired`.
 *
 * @param {TablePage & {rows: TableRow[]}} held The answer so far, its rows a list this appends to.
 * @param {TablePage} next The page read from its `next_after`.
 * @returns {TablePage & {rows: TableRow[]}}
 */
export function joinPage(held, next) {
  if (held.generation && next.generation && next.generation !== held.generation) {
    return {
      ...held,
      next_after: null,
      complete: false,
      reason: "cursor_expired",
    };
  }
  held.rows.push(...next.rows);
  const base = held.baseIndex ?? 0;
  const logicalEnd = base + held.rows.length;
  const truncated = held.truncated || next.truncated;
  const finished = next.next_after === null && next.complete && !truncated;
  const skipped = (held.skipped ?? 0) + (next.skipped ?? 0);
  return {
    ...held,
    next_after: next.next_after,
    complete: next.complete,
    reason: next.reason ?? null,
    examined: next.examined ?? held.examined,
    truncated,
    count: finished ? logicalEnd : held.count,
    count_complete: finished ? true : held.count_complete,
    skipped,
  };
}

/**
 * A filter chip's words: the field, the operator, and the value.
 *
 * @param {TableFilter} filter
 * @param {TableField | undefined} field
 */
export function filterLabel(filter, field) {
  const name = field?.title || filter.field;
  const op = FILTER_OP_LABELS[filter.op] ?? filter.op;
  return VALUELESS.has(filter.op) ? `${name} ${op}` : `${name} ${op} ${filter.value ?? ""}`;
}

// ── Columns ────────────────────────────────────────────────────

/** Narrowest column, in characters: a short header and a sort arrow. */
export const COLUMN_MIN_CH = 4;
/**
 * Widest column, in characters. A longer value wraps onto a second line and then clamps,
 * with its whole text in the tooltip. Forty characters is the width paraverse's browser
 * clamps a long-text column near in its default pane (12em of 14 px sans holds about 25
 * characters a line, so two lines hold about 50), and a sentence or a path's last part fits.
 */
export const COLUMN_MAX_CH = 40;
/** Room a header needs past its label, in characters: the sort arrow and the menu button. */
const HEADER_EXTRA_CH = 3;

/**
 * Each column's width in characters, from what it holds: the longest of its header and
 * the values *rows* hold, between COLUMN_MIN_CH and COLUMN_MAX_CH. A column in *known*
 * keeps the width it has there: a width comes from the first rows the view reads of that
 * column and holds for the table's life, so the columns do not move as more rows arrive
 * or a filter narrows them. `lines` is 2 when a value is cut or longer than its column.
 *
 * @param {ReadonlyArray<string>} columns
 * @param {ReadonlyArray<TableRow>} rows
 * @param {ReadonlyArray<TableField>} fields
 * @param {Readonly<Record<string, number>>} [known]
 * @param {{expandMargin?: number}} [options]
 * @returns {{widths: Record<string, number>, lines: 1 | 2}}
 */
export function columnWidths(columns, rows, fields, known = Object.create(null), options = {}) {
  const byName = new Map(fields.map((field) => [field.name, field]));
  /** @type {Record<string, number>} */
  const widths = Object.create(null);
  /** @type {1 | 2} */
  let lines = 1;
  const expandMargin = options.expandMargin;
  for (const name of columns) {
    const field = byName.get(name);
    const header = (field?.title || name).length + HEADER_EXTRA_CH;
    let longest = 0;
    for (const row of rows) {
      const view = presentCell(ownProp(row.cells, name), field);
      let extra =
        view.kind === "ref" || (view.kind === "subtable" && (view.subtable?.count ?? 0) > 0)
          ? 2
          : 0;
      if ((view.cut !== null || view.size !== null || view.truncated) && view.kind === "text") {
        extra += 1;
      }
      if (view.missing) {
        extra += 9;
      }
      if (view.stored) {
        extra += view.stored.length + 2;
      }
      if (view.kind === "list" && view.items && view.items.length > 0) {
        extra += view.items.length * 2;
        if (view.refItems) {
          for (const item of view.refItems) {
            if (item.missing) {
              extra += 9;
            }
          }
        }
      }
      const longestLine = Math.max(...view.text.split("\n").map((line) => line.length)) + extra;
      longest = Math.max(longest, longestLine);
      if (view.text.includes("\n") || view.cut !== null || view.size !== null || view.truncated) {
        lines = 2;
      }
    }
    const natural = Math.max(COLUMN_MIN_CH, Math.min(COLUMN_MAX_CH, Math.max(header, longest)));
    const prev = Object.hasOwn(known, name) ? known[name] : undefined;
    const width =
      prev !== undefined && !(expandMargin !== undefined && natural > prev + expandMargin)
        ? prev
        : natural;
    if (longest > width) {
      lines = 2;
    }
    widths[name] = width;
  }
  return { widths, lines };
}

/**
 * Which columns the table draws in *available* pixels: with the source's default columns,
 * those from the right hide until the rest fit, keeping the first; with the reader's
 * choice, none hide, and the first column pins when they do not fit.
 *
 * @param {{
 *   columns: ReadonlyArray<string>,
 *   widths: Readonly<Record<string, number>>,
 *   chPx: number,
 *   fixedPx: number,
 *   padPx: number,
 *   available: number,
 *   chosen: boolean,
 * }} input `chPx`: one character's width; `fixedPx`: what the row's own column takes;
 *   `padPx`: a cell's horizontal padding.
 * @returns {{visible: string[], hidden: string[], pinned: boolean}}
 */
export function fitColumns(input) {
  const px = (/** @type {string} */ name) =>
    ((Object.hasOwn(input.widths, name) ? input.widths[name] : undefined) ?? COLUMN_MIN_CH) *
      input.chPx +
    input.padPx;
  const visible = [...input.columns];
  const total = () => visible.reduce((sum, name) => sum + px(name), input.fixedPx);
  if (input.chosen || !(input.available > 0)) {
    return { visible, hidden: [], pinned: input.chosen && total() > input.available + 1 };
  }
  /** @type {string[]} */
  const hidden = [];
  while (visible.length > 1 && total() > input.available + 1) {
    const last = visible.pop();
    if (last !== undefined) {
      hidden.unshift(last);
    }
  }
  return { visible, hidden, pinned: false };
}

// ── The window ─────────────────────────────────────────────────

// Most decoded rows a windowed table retains in memory at once.
// Measured in V8 (Node 24, --expose-gc, 2026-12-31) on 12-column TableRow objects of the
// wire shape (short text, numbers, dates, booleans): 4,000 rows used 1.50 MB (~394 B/row),
// 16,000 rows 4.53 MB (~297 B/row), and 64,000 rows 17.99 MB (~295 B/row), consistent with
// the headless Chrome 152 held-row measurement in table-view.js (139,676 rows of 12 columns
// = 38.8 MB, ~291 B/row; 500,000 rows of 2 columns = 83.5 MB). Retaining 4,000 rows keeps
// decoded row heap near ~1.5 MB while providing four full NEXT_PAGE_ROWS (1,000-row) pages
// of instant upward scroll buffer before an anchor reload triggers.
export const MAX_RETAINED_ROWS = 4000;

// Maximum saved page-boundary cursor anchors kept per mounted table query.
// Measured in V8 (Node 24, --expose-gc, 2026-12-31): 512 anchors ({ index, after }) used
// 128.9 KB (~258 B/anchor). At 1,000 rows per page, 512 anchors record every page boundary
// up to 512,000 rows before stride-2 compaction thins older anchors outside the retained
// window while keeping { index: 0, after: null } and all retained-window boundaries intact.
export const MAX_CURSOR_ANCHORS = 512;

// Maximum physical scroll-segment height in CSS pixels before the virtual window rebases
// its scroll origin, matching GIT_HISTORY_SEGMENT_REBASE_PX (8,000,000 px): half of
// Chrome's measured 16,777,214 CSS px element-height clamp on 2x displays
// (docs/arch-large-content-rendering.md), holding 250,000 32 px rows per physical segment.
export const SEGMENT_REBASE_PX = 8_000_000;

/** @param {number} value @param {number} minimum @param {number} maximum */
function clampNumber(value, minimum, maximum) {
  return Math.max(minimum, Math.min(maximum, value));
}

/**
 * Keep the anchor list bounded to *maxAnchors* while preserving `{ index: 0, after: null }`,
 * the furthest boundary, and every anchor inside `[protectStart, protectEnd]`.
 *
 * @param {CursorAnchor[]} sorted
 * @param {number} maxAnchors
 * @param {number} [protectStart]
 * @param {number} [protectEnd]
 * @returns {CursorAnchor[]}
 */
function compactAnchors(sorted, maxAnchors, protectStart, protectEnd) {
  const cap = Math.max(2, Math.floor(maxAnchors));
  if (sorted.length <= cap) {
    return sorted;
  }
  const hasProtect = protectStart !== undefined && protectEnd !== undefined;
  /** @type {Set<number>} */
  const pinnedIndices = new Set();
  if (hasProtect) {
    // Cap pinned anchors inside `[protectStart, protectEnd]` so short byte-capped pages
    // (5–20 rows/page) cannot consume the whole anchor budget inside the retained window
    // and starve historical anchors while still pinning boundaries and back-trim anchors.
    const span = Math.max(1, protectEnd - protectStart);
    const minSpacing = Math.max(1, Math.floor(span / 16));
    let lastPinned = -Infinity;
    let lastInProtect = -1;
    for (let pos = 1; pos < sorted.length - 1; pos++) {
      const idx = sorted[pos].index;
      if (idx < protectStart || idx > protectEnd) {
        continue;
      }
      lastInProtect = idx;
      if (idx - lastPinned >= minSpacing) {
        pinnedIndices.add(idx);
        lastPinned = idx;
      }
    }
    if (lastInProtect >= 0) {
      pinnedIndices.add(lastInProtect);
    }
  }
  /** @param {CursorAnchor} item @param {number} pos @param {number} len */
  const isPinned = (item, pos, len) =>
    pos === 0 || pos === len - 1 || pinnedIndices.has(item.index);
  let current = sorted;
  const totalSpan = Math.max(1, sorted[sorted.length - 1].index - sorted[0].index);
  let minUnpinnedGap = totalSpan / Math.max(1, cap - 1);
  while (current.length > cap) {
    let unpinnedTotal = 0;
    for (let pos = 0; pos < current.length; pos++) {
      if (!isPinned(current[pos], pos, current.length)) {
        unpinnedTotal += 1;
      }
    }
    if (unpinnedTotal === 0) {
      const keep = [current[0]];
      const interiorSlots = cap - 2;
      for (let slot = 1; slot <= interiorSlots; slot++) {
        const pick = Math.floor((slot * (current.length - 1)) / (interiorSlots + 1));
        if (current[pick].index > keep[keep.length - 1].index) {
          keep.push(current[pick]);
        }
      }
      keep.push(current[current.length - 1]);
      return keep;
    }
    if (unpinnedTotal === 1) {
      // Drop the lone unpinned anchor rather than falling through and dropping pinned ones.
      current = current.filter((item, pos) => isPinned(item, pos, current.length));
      break;
    }
    // Thin the densest unpinned anchors first (spacing below the uniform target gap) so
    // narrow byte-capped pages do not starve older historical anchors via repeated halving.
    /** @type {CursorAnchor[]} */
    const next = [current[0]];
    let droppedAny = false;
    for (let pos = 1; pos < current.length - 1; pos++) {
      const item = current[pos];
      if (isPinned(item, pos, current.length)) {
        next.push(item);
      } else if (item.index - next[next.length - 1].index < minUnpinnedGap) {
        droppedAny = true;
      } else {
        next.push(item);
      }
    }
    next.push(current[current.length - 1]);
    if (droppedAny) {
      current = next;
      minUnpinnedGap *= 1.5;
      continue;
    }
    // Every unpinned anchor already exceeds `minUnpinnedGap`: thin alternating unpinned slots.
    /** @type {CursorAnchor[]} */
    const halved = [];
    let unpinnedSeen = 0;
    for (let pos = 0; pos < current.length; pos++) {
      const item = current[pos];
      if (isPinned(item, pos, current.length)) {
        halved.push(item);
      } else {
        if (unpinnedSeen % 2 === 0) {
          halved.push(item);
        }
        unpinnedSeen += 1;
      }
    }
    current = halved;
  }
  return current;
}

/**
 * Record a page-boundary cursor anchor (`{ index, after }`) in sorted ascending `index`
 * order, always preserving `{ index: 0, after: null }` and bounding length to `maxAnchors`.
 *
 * @param {ReadonlyArray<CursorAnchor>} anchors
 * @param {number} index
 * @param {string | null} after
 * @param {{maxAnchors?: number, protectStart?: number, protectEnd?: number}} [options]
 * @returns {CursorAnchor[]}
 */
export function recordAnchor(anchors, index, after, options = {}) {
  const maxAnchors = options.maxAnchors ?? MAX_CURSOR_ANCHORS;
  /** @type {CursorAnchor[]} */
  const list = anchors.length ? [...anchors] : [Object.freeze({ index: 0, after: null })];
  if (list[0].index !== 0 || list[0].after !== null) {
    const rest = list.filter((item) => item.index > 0);
    list.splice(0, list.length, Object.freeze({ index: 0, after: null }), ...rest);
  }
  if (!Number.isSafeInteger(index) || index < 0) {
    return list;
  }
  if (index === 0) {
    return list;
  }
  if (typeof after !== "string" || after === "") {
    return list;
  }
  const entry = Object.freeze({ index, after });
  let lo = 0;
  let hi = list.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (list[mid].index < index) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }
  if (lo < list.length && list[lo].index === index) {
    list[lo] = entry;
  } else {
    list.splice(lo, 0, entry);
  }
  return compactAnchors(list, maxAnchors, options.protectStart, options.protectEnd);
}

/**
 * Find the saved cursor anchor with the largest `index <= targetIndex`.
 *
 * @param {ReadonlyArray<CursorAnchor>} anchors
 * @param {number} targetIndex
 * @returns {CursorAnchor}
 */
export function nearestAnchor(anchors, targetIndex) {
  const fallback = Object.freeze({ index: 0, after: null });
  if (!anchors.length) {
    return fallback;
  }
  const target = Math.max(0, Number.isFinite(targetIndex) ? Math.floor(targetIndex) : 0);
  let lo = 0;
  let hi = anchors.length - 1;
  let best = anchors[0];
  while (lo <= hi) {
    const mid = (lo + hi) >>> 1;
    if (anchors[mid].index <= target) {
      best = anchors[mid];
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return best.index <= target ? best : fallback;
}

/**
 * Trim a retained row slice to at most `maxRows` rows, evicting from the front (advancing
 * `baseIndex`) or from the back (resetting `next_after` to an exact saved cursor anchor
 * boundary and marking `complete: false`) without evicting protected visible rows whenever
 * they fit within `maxRows`.
 *
 * @param {RetainedSlice} slice
 * @param {{
 *   maxRows?: number,
 *   prefer?: "front" | "back",
 *   protectStart?: number,
 *   protectEnd?: number,
 * }} [options]
 * @returns {RetainedSlice & {evictedFront: number, evictedBack: number}}
 */
export function trimRetainedWindow(slice, options = {}) {
  const maxRows = Math.max(1, Math.floor(options.maxRows ?? MAX_RETAINED_ROWS));
  const prefer = options.prefer ?? "front";
  if (slice.rows.length <= maxRows) {
    return {
      ...slice,
      evictedFront: 0,
      evictedBack: 0,
    };
  }
  const start = slice.baseIndex;
  const end = start + slice.rows.length;
  const pStart =
    options.protectStart !== undefined
      ? clampNumber(Math.floor(options.protectStart), start, end)
      : undefined;
  const pEnd =
    options.protectEnd !== undefined
      ? clampNumber(Math.floor(options.protectEnd), start, end)
      : undefined;

  /** @param {boolean} enforceProtect */
  const tryFront = (enforceProtect) => {
    const minNewBase = end - maxRows;
    let newBase = minNewBase;
    for (const anchor of slice.anchors) {
      if (anchor.index >= minNewBase && anchor.index < end) {
        if (!enforceProtect || pStart === undefined || anchor.index <= pStart) {
          newBase = anchor.index;
        }
        break;
      }
    }
    if (enforceProtect && pStart !== undefined && newBase > pStart) {
      return null;
    }
    const evicted = newBase - start;
    if (evicted <= 0) {
      return null;
    }
    return {
      baseIndex: newBase,
      rows: slice.rows.slice(evicted),
      anchors: slice.anchors,
      next_after: slice.next_after,
      complete: slice.complete,
      evictedFront: evicted,
      evictedBack: 0,
    };
  };

  /** @param {boolean} enforceProtect */
  const tryBack = (enforceProtect) => {
    const maxNewEnd = start + maxRows;
    /** @type {CursorAnchor | null} */
    let cut = null;
    for (let i = slice.anchors.length - 1; i >= 0; i--) {
      const anchor = slice.anchors[i];
      if (anchor.index <= maxNewEnd && anchor.index > start && anchor.after !== null) {
        cut = anchor;
        break;
      }
    }
    if (!cut) {
      return null;
    }
    if (enforceProtect && pEnd !== undefined && cut.index < pEnd) {
      return null;
    }
    const keepCount = cut.index - start;
    const evictedBack = end - cut.index;
    return {
      baseIndex: start,
      rows: slice.rows.slice(0, keepCount),
      anchors: slice.anchors,
      next_after: cut.after,
      complete: false,
      evictedFront: 0,
      evictedBack,
    };
  };

  if (prefer === "back") {
    return (
      tryBack(true) ??
      tryFront(true) ??
      tryBack(false) ??
      /** @type {NonNullable<ReturnType<typeof tryFront>>} */ (tryFront(false))
    );
  }
  return (
    tryFront(true) ??
    tryBack(true) ??
    /** @type {NonNullable<ReturnType<typeof tryFront>>} */ (tryFront(false))
  );
}

/**
 * Splice or replace a newly fetched segment into the retained window, keeping `rows.length`
 * within `maxRows`, updating `anchors`, and preserving exact `baseIndex` and `next_after`.
 *
 * @param {RetainedSlice} held
 * @param {{
 *   baseIndex: number,
 *   rows: ReadonlyArray<TableRow>,
 *   next_after: string | null,
 *   complete: boolean,
 * }} fetched
 * @param {{
 *   maxRows?: number,
 *   maxAnchors?: number,
 *   protectStart?: number,
 *   protectEnd?: number,
 * }} [options]
 * @returns {RetainedSlice & {evictedFront: number, evictedBack: number}}
 */
export function mergeEarlierWindow(held, fetched, options = {}) {
  const maxRows = options.maxRows ?? MAX_RETAINED_ROWS;
  const maxAnchors = options.maxAnchors ?? MAX_CURSOR_ANCHORS;
  const fetchedStart = Math.max(0, Math.floor(fetched.baseIndex));
  const fetchedEnd = fetchedStart + fetched.rows.length;
  const oldStart = held.baseIndex;
  const oldEnd = oldStart + held.rows.length;

  let anchors = held.anchors.length
    ? [...held.anchors]
    : [Object.freeze({ index: 0, after: null })];
  if (fetched.rows.length > 0 && fetched.next_after) {
    anchors = recordAnchor(anchors, fetchedEnd, fetched.next_after, {
      maxAnchors,
      protectStart: Math.min(fetchedStart, oldStart),
      protectEnd: Math.max(fetchedEnd, oldEnd),
    });
  }

  /** @type {number} */
  let combinedBase;
  /** @type {TableRow[]} */
  let combinedRows;
  /** @type {string | null} */
  let combinedNextAfter;
  /** @type {boolean} */
  let combinedComplete;
  /** @type {"front" | "back"} */
  let prefer = "back";

  if (fetchedStart <= oldStart && fetchedEnd >= oldStart) {
    const overlap = fetchedEnd - oldStart;
    combinedBase = fetchedStart;
    if (overlap >= held.rows.length) {
      combinedRows = [...fetched.rows];
      combinedNextAfter = fetched.next_after;
      combinedComplete = fetched.complete;
    } else {
      combinedRows = [...fetched.rows, ...held.rows.slice(overlap)];
      combinedNextAfter = held.next_after;
      combinedComplete = held.complete;
    }
    prefer = "back";
  } else if (fetchedStart > oldStart && fetchedStart <= oldEnd) {
    const prefix = fetchedStart - oldStart;
    combinedBase = oldStart;
    if (fetchedEnd < oldEnd) {
      combinedRows = [
        ...held.rows.slice(0, prefix),
        ...fetched.rows,
        ...held.rows.slice(fetchedEnd - oldStart),
      ];
      combinedNextAfter = held.next_after;
      combinedComplete = held.complete;
    } else {
      combinedRows = [...held.rows.slice(0, prefix), ...fetched.rows];
      combinedNextAfter = fetched.next_after;
      combinedComplete = fetched.complete;
    }
    prefer = "front";
  } else {
    combinedBase = fetchedStart;
    combinedRows = [...fetched.rows];
    combinedNextAfter = fetched.next_after;
    combinedComplete = fetched.complete;
    prefer = fetchedStart < oldStart ? "back" : "front";
  }

  const trimmed = trimRetainedWindow(
    {
      baseIndex: combinedBase,
      rows: combinedRows,
      anchors,
      next_after: combinedNextAfter,
      complete: combinedComplete,
    },
    {
      maxRows,
      prefer,
      protectStart: options.protectStart,
      protectEnd: options.protectEnd,
    },
  );
  const compact = compactAnchors(
    trimmed.anchors,
    maxAnchors,
    trimmed.baseIndex,
    trimmed.baseIndex + trimmed.rows.length,
  );
  return { ...trimmed, anchors: compact };
}

/**
 * The rows the window draws: those in the viewport and *overscan* more on each side, as
 * `[start, end)` indexes into the *total* rows held.
 *
 * @param {{scrollTop: number, viewport: number, rowHeight: number, overscan: number, total: number}} input
 * @returns {{start: number, end: number}}
 */
export function windowRange(input) {
  const rowHeight = input.rowHeight > 0 ? input.rowHeight : 1;
  const first = Math.floor(Math.max(0, input.scrollTop) / rowHeight);
  const shown = Math.ceil(Math.max(0, input.viewport) / rowHeight) + 1;
  const start = Math.max(0, Math.min(input.total, first - input.overscan));
  const end = Math.max(start, Math.min(input.total, first + shown + input.overscan));
  return { start, end };
}

/**
 * Resolve the physical scroll segment, spacer heights, and logical mounted range
 * `[drawnStart, drawnEnd)` for a windowed table whose retained slice sits at
 * `[baseIndex, baseIndex + retainedCount)` inside `total` logical rows. Rebases the
 * physical scroll origin when `total * rowHeight` exceeds `rebasePx` so `tbody` height
 * never approaches the browser element-height clamp.
 *
 * @param {{
 *   scrollTop: number,
 *   viewport: number,
 *   rowHeight: number,
 *   overscan: number,
 *   total: number,
 *   baseIndex?: number,
 *   retainedCount?: number,
 *   segmentStart?: number,
 *   rebasePx?: number,
 * }} input
 * @returns {ScrollWindowLayout}
 */
export function resolveScrollWindow(input) {
  const rowHeight = input.rowHeight > 0 ? input.rowHeight : 1;
  const total = Math.max(0, Math.floor(input.total));
  const baseIndex = Math.max(0, Math.floor(input.baseIndex ?? 0));
  const retainedCount = Math.max(0, Math.floor(input.retainedCount ?? total));
  const retainedEnd = Math.min(total, baseIndex + retainedCount);
  const rebasePx = Math.max(rowHeight, input.rebasePx ?? SEGMENT_REBASE_PX);
  const segmentCapacity = Math.max(1, Math.floor(rebasePx / rowHeight));
  const segmentRows = Math.min(total, segmentCapacity);
  const rawPrevStart = Math.max(0, Math.floor(input.segmentStart ?? 0));
  const maxSegmentStart = Math.max(0, total - segmentRows);
  const prevSegmentStart = clampNumber(rawPrevStart, 0, maxSegmentStart);
  const viewport = Math.max(0, Number.isFinite(input.viewport) ? input.viewport : 0);
  const rawScrollTop = Math.max(0, Number.isFinite(input.scrollTop) ? input.scrollTop : 0);
  const logicalScrollPx = rawPrevStart * rowHeight + rawScrollTop;

  let segmentStart = prevSegmentStart;
  let scrollTop = rawScrollTop;
  let rebased = prevSegmentStart !== rawPrevStart;

  if (total <= segmentCapacity) {
    segmentStart = 0;
    rebased = rawPrevStart !== 0;
    if (rebased) {
      const maxScrollTop = Math.max(0, segmentRows * rowHeight - viewport);
      scrollTop = clampNumber(logicalScrollPx, 0, maxScrollTop);
    }
  } else {
    const segmentHeight = segmentRows * rowHeight;
    const baseTop = rebased ? logicalScrollPx - prevSegmentStart * rowHeight : rawScrollTop;
    const boundedTop = clampNumber(baseTop, 0, Math.max(0, segmentHeight - viewport));
    const step = Math.floor(boundedTop / rowHeight);
    const logicalTop = clampNumber(
      prevSegmentStart + step,
      prevSegmentStart,
      prevSegmentStart + segmentRows - 1,
    );
    const pixelOffset = boundedTop - (logicalTop - prevSegmentStart) * rowHeight;
    const lowerTrigger = segmentHeight * 0.25;
    const upperTrigger = segmentHeight * 0.75;
    const nearEarlier = prevSegmentStart > 0 && boundedTop < lowerTrigger;
    const nearLater =
      prevSegmentStart + segmentRows < total && boundedTop + viewport > upperTrigger;
    if (nearEarlier || nearLater) {
      const visibleRows = Math.max(1, Math.ceil(viewport / rowHeight));
      const targetStart = clampNumber(
        logicalTop - Math.floor((segmentRows - visibleRows) / 2),
        0,
        total - segmentRows,
      );
      if (targetStart !== prevSegmentStart) {
        segmentStart = targetStart;
        scrollTop = (logicalTop - segmentStart) * rowHeight + pixelOffset;
        rebased = segmentStart !== rawPrevStart;
      } else {
        scrollTop = boundedTop;
      }
    } else {
      scrollTop = boundedTop;
    }
  }

  const segmentEnd = segmentStart + segmentRows;
  const local = windowRange({
    scrollTop,
    viewport,
    rowHeight,
    overscan: input.overscan,
    total: segmentRows,
  });
  const start = segmentStart + local.start;
  const end = segmentStart + local.end;
  const firstVisible = Math.floor(Math.max(0, scrollTop) / rowHeight);
  const visibleShown = Math.ceil(viewport / rowHeight) + 1;
  const visibleStart = clampNumber(segmentStart + firstVisible, segmentStart, segmentEnd);
  const visibleEnd = clampNumber(
    segmentStart + firstVisible + visibleShown,
    visibleStart,
    segmentEnd,
  );
  const availStart = clampNumber(baseIndex, segmentStart, segmentEnd);
  const availEnd = clampNumber(retainedEnd, availStart, segmentEnd);
  const drawnStart = clampNumber(start, availStart, availEnd);
  const drawnEnd = clampNumber(end, drawnStart, availEnd);

  return Object.freeze({
    start,
    end,
    drawnStart,
    drawnEnd,
    visibleStart,
    visibleEnd,
    segmentStart,
    segmentEnd,
    beforeSpacerPx: (drawnStart - segmentStart) * rowHeight,
    afterSpacerPx: (segmentEnd - drawnEnd) * rowHeight,
    scrollTop,
    rebased,
  });
}

/**
 * Rebase the physical scroll segment so logical row *row* sits inside `[segmentStart, segmentEnd)`.
 *
 * @param {{
 *   row: number,
 *   total: number,
 *   viewport: number,
 *   rowHeight: number,
 *   segmentStart: number,
 *   rebasePx?: number,
 * }} input
 * @returns {{segmentStart: number, segmentEnd: number, rowTopPx: number, rebased: boolean}}
 */
export function rebaseSegmentToRow(input) {
  const rowHeight = input.rowHeight > 0 ? input.rowHeight : 1;
  const total = Math.max(0, Math.floor(input.total));
  const rebasePx = Math.max(rowHeight, input.rebasePx ?? SEGMENT_REBASE_PX);
  const segmentCapacity = Math.max(1, Math.floor(rebasePx / rowHeight));
  const segmentRows = Math.min(total, segmentCapacity);
  const rawPrevStart = Math.max(0, Math.floor(input.segmentStart));
  const prevStart = clampNumber(rawPrevStart, 0, Math.max(0, total - segmentRows));
  if (total === 0) {
    return { segmentStart: 0, segmentEnd: 0, rowTopPx: 0, rebased: rawPrevStart !== 0 };
  }
  const target = clampNumber(Math.floor(input.row), 0, total - 1);
  if (total <= segmentCapacity) {
    return {
      segmentStart: 0,
      segmentEnd: total,
      rowTopPx: target * rowHeight,
      rebased: rawPrevStart !== 0,
    };
  }
  let segmentStart = prevStart;
  if (target < segmentStart || target >= segmentStart + segmentRows) {
    const visibleRows = Math.max(1, Math.ceil(Math.max(0, input.viewport) / rowHeight));
    segmentStart = clampNumber(
      target - Math.floor((segmentRows - visibleRows) / 2),
      0,
      total - segmentRows,
    );
  }
  return {
    segmentStart,
    segmentEnd: segmentStart + segmentRows,
    rowTopPx: (target - segmentStart) * rowHeight,
    rebased: segmentStart !== rawPrevStart,
  };
}

/**
 * Whether the window has come near enough the last row held to read the next page: within
 * *ahead* rows of it.
 *
 * @param {{end: number}} range
 * @param {number} held
 * @param {number} ahead
 */
export function wantsMore(range, held, ahead) {
  return range.end + ahead >= held;
}

/**
 * Whether the window has scrolled back near or past the leading edge of a retained window
 * (`baseIndex > 0`) and needs to reload an earlier segment from a saved cursor anchor.
 *
 * @param {{start: number}} range
 * @param {number} baseIndex
 * @param {number} ahead
 */
export function wantsEarlier(range, baseIndex, ahead) {
  return baseIndex > 0 && range.start <= baseIndex + ahead;
}

/**
 * Decide the next demand-driven segment fetch for a windowed table: none, forward append
 * from `nextAfter`, upward prepend from a saved cursor anchor, or direct anchor jump.
 *
 * @param {{
 *   start: number,
 *   end: number,
 *   baseIndex: number,
 *   retainedCount: number,
 *   nextAfter: string | null,
 *   anchors: ReadonlyArray<CursorAnchor>,
 *   ahead: number,
 *   pageRows: number,
 *   maxRows?: number,
 *   scanPaused?: boolean,
 * }} input
 * @returns {{
 *   kind: "none" | "forward" | "earlier" | "jump",
 *   anchor: CursorAnchor | null,
 *   targetEnd: number,
 *   joinToBase: boolean,
 * }}
 */
export function planSegmentLoad(input) {
  const maxRows = Math.max(1, Math.floor(input.maxRows ?? MAX_RETAINED_ROWS));
  const retainedEnd = input.baseIndex + input.retainedCount;
  const needEarlier = wantsEarlier(input, input.baseIndex, input.ahead);
  const needForward =
    !input.scanPaused && Boolean(input.nextAfter) && wantsMore(input, retainedEnd, input.ahead);

  // Disjoint forward jump into previously visited territory beyond the retained tail.
  if (!input.scanPaused && input.start > retainedEnd + input.pageRows) {
    const forwardAnchor = nearestAnchor(
      input.anchors,
      Math.max(retainedEnd, input.start - input.ahead),
    );
    if (forwardAnchor.index > retainedEnd) {
      return {
        kind: "jump",
        anchor: forwardAnchor,
        targetEnd: Math.max(forwardAnchor.index + input.pageRows, input.end + input.ahead),
        joinToBase: false,
      };
    }
  }

  if (!needEarlier && !needForward) {
    return { kind: "none", anchor: null, targetEnd: retainedEnd, joinToBase: false };
  }

  /** @type {"earlier" | "forward"} */
  let chosen;
  if (needEarlier && needForward) {
    if (input.start < input.baseIndex) {
      chosen = "earlier";
    } else if (input.end > retainedEnd) {
      chosen = "forward";
    } else {
      chosen = input.start - input.baseIndex <= retainedEnd - input.end ? "earlier" : "forward";
    }
  } else {
    chosen = needEarlier ? "earlier" : "forward";
  }

  if (chosen === "forward") {
    return {
      kind: "forward",
      anchor: Object.freeze({ index: retainedEnd, after: input.nextAfter }),
      targetEnd: retainedEnd + input.pageRows,
      joinToBase: false,
    };
  }

  // Far upward jump: replace around the target instead of walking many pages back to baseIndex.
  if (
    input.start < input.baseIndex &&
    input.baseIndex - input.start > Math.max(input.pageRows, maxRows - input.pageRows)
  ) {
    const anchor = nearestAnchor(input.anchors, Math.max(0, input.start - input.ahead));
    return {
      kind: "jump",
      anchor,
      targetEnd: Math.max(anchor.index + input.pageRows, input.end + input.ahead),
      joinToBase: false,
    };
  }

  const desired = Math.max(
    0,
    Math.min(input.start - input.ahead, input.baseIndex - input.pageRows),
  );
  let anchor = nearestAnchor(input.anchors, desired);
  if (anchor.index >= input.baseIndex) {
    anchor = nearestAnchor(input.anchors, input.baseIndex - 1);
  }
  const joinToBase = input.baseIndex - anchor.index <= maxRows;
  return {
    kind: "earlier",
    anchor,
    targetEnd: joinToBase
      ? input.baseIndex
      : Math.max(anchor.index + input.pageRows, input.end + input.ahead),
    joinToBase,
  };
}

// ── The keyboard ───────────────────────────────────────────────

/**
 * Where the focus is: a row (`col` -1, the row itself) or one of its cells, or, at `row`
 * -1, the header, where `col` is one of the header's controls (each column's sort button,
 * if it sorts, then its menu button), in order.
 *
 * @typedef {{row: number, col: number}} GridFocus
 */

/**
 * What a key does in the grid, from *focus*: move the focus, open the row's record,
 * follow the focused cell's link, extend the row selection, or nothing.
 *
 * Up and Down, and `k` and `j`, move a row; Left and Right move between the row and its
 * cells; Home and End go to the first and last row held; Page Up and Page Down move a
 * page of *pageRows*. Enter on the row opens its record, and on a cell follows its link,
 * if it has one, or else opens the record. Shift with Up, Down, Home, or End extends the
 * selection, so Home and then Shift-End selects every row held. A key held with Command,
 * Control, or Option is the browser's (tests/test_modified_keys.py).
 *
 * The header is part of the grid's one Tab stop, so its controls do not add a Tab stop a
 * column: Up, or `k`, from the first row moves to the header, onto the focused column's
 * first control; Left and Right move across the header's controls; Down, or `j`, returns
 * to the first row, on the column of the control left. Enter and Space on a header control
 * are the button's own, so they are nothing here. *heads* is how many controls the header
 * has, and *headStarts* each column's first control.
 *
 * @param {GridFocus} focus
 * @param {{key: string, shiftKey?: boolean, ctrlKey?: boolean, metaKey?: boolean, altKey?: boolean}} event
 * @param {{rows: number, cols: number, pageRows: number, heads?: number, headStarts?: ReadonlyArray<number>, hasPosition?: boolean}} bounds
 * @returns {{action: "move" | "extend" | "open" | "follow" | "toggle" | "clear" | "none", focus: GridFocus}}
 */
export function keyStep(focus, event, bounds) {
  const none = { action: /** @type {const} */ ("none"), focus };
  if (event.altKey || event.ctrlKey || event.metaKey || bounds.rows === 0) {
    return none;
  }
  const heads = bounds.heads ?? 0;
  const starts = bounds.headStarts ?? [];
  const posOffset = bounds.hasPosition ? 1 : 0;
  if (focus.row < 0) {
    if (event.shiftKey) {
      return none;
    }
    switch (event.key) {
      case "ArrowLeft":
        return {
          action: /** @type {const} */ ("move"),
          focus: { row: -1, col: Math.max(0, focus.col - 1) },
        };
      case "ArrowRight":
        return {
          action: /** @type {const} */ ("move"),
          focus: { row: -1, col: Math.min(heads - 1, focus.col + 1) },
        };
      case "ArrowDown":
      case "j":
      case "J": {
        let column = -1;
        for (let index = 0; index < starts.length; index++) {
          if (starts[index] <= focus.col) {
            column = index;
          }
        }
        const targetCol = column < 0 ? -1 : Math.min(column + posOffset, bounds.cols - 1);
        return {
          action: /** @type {const} */ ("move"),
          focus: { row: 0, col: targetCol },
        };
      }
      default:
        return none;
    }
  }
  const lastRow = bounds.rows - 1;
  const clampRow = (/** @type {number} */ row) => Math.max(0, Math.min(lastRow, row));
  const move = (/** @type {number} */ row, col = focus.col) => ({
    action: /** @type {const} */ ("move"),
    focus: { row: clampRow(row), col },
  });
  /** From the first row, the header, if it has a control. */
  const toHead = () =>
    heads > 0 && focus.row === 0
      ? {
          action: /** @type {const} */ ("move"),
          focus: { row: -1, col: starts[Math.max(0, focus.col - posOffset)] ?? 0 },
        }
      : null;
  /** Move to *row*, or with Shift, extend the selection to it. @param {number} row */
  const moveOrExtend = (row) =>
    event.shiftKey
      ? { action: /** @type {const} */ ("extend"), focus: { row: clampRow(row), col: focus.col } }
      : move(row);
  switch (event.key) {
    case "ArrowDown":
      return moveOrExtend(focus.row + 1);
    case "ArrowUp":
      return (!event.shiftKey && toHead()) || moveOrExtend(focus.row - 1);
    case "j":
    case "J":
      return move(focus.row + 1);
    case "k":
    case "K":
      return toHead() ?? move(focus.row - 1);
    case "ArrowRight":
      return move(focus.row, Math.min(bounds.cols - 1, focus.col + 1));
    case "ArrowLeft":
      return move(focus.row, Math.max(-1, focus.col - 1));
    case "Home":
      return moveOrExtend(0);
    case "End":
      return moveOrExtend(lastRow);
    case "PageDown":
      return move(focus.row + Math.max(1, bounds.pageRows));
    case "PageUp":
      return move(focus.row - Math.max(1, bounds.pageRows));
    case "Enter":
      return { action: focus.col < 0 ? "open" : "follow", focus };
    case " ":
      return { action: "toggle", focus };
    case "Escape":
      return { action: "clear", focus };
    default:
      return none;
  }
}

/**
 * A positional key's row number (`@12` is 12), or null for a key the source minted.
 *
 * @param {string} key
 */
export function rowPosition(key) {
  const match = /^@(\d+)$/.exec(key);
  return match ? Number(match[1]) : null;
}

// ── Live ──────────────────────────────────────────────────────
//
// When its file changes, the view reads the rows it holds again with the same question
// and merges the answer here: what changed, what arrived, what left, and which surviving
// row anchors the viewport so rows arriving above it adjust `scrollTop` automatically
// ("Automatic Live Updates" in docs/design-system.md).

/**
 * A row's cells as one comparable string.
 *
 * @param {TableRow} row
 */
function cellsOf(row) {
  return JSON.stringify(row.cells);
}

/**
 * Merge a live re-read into the rows held.
 *
 * *before* is the rows held over the range read again, *after* the rows the read
 * answered over it, and *anchor* the index in *before* of the first row on screen, or
 * null when the reader is at the top. A row is the same row when its key is: a source's
 * key, or a keyless row's position in the file.
 *
 * Every new and changed row is drawn automatically and flashes; `anchorKey` names the
 * anchor row (or the first surviving row after it) so the view keeps the reader's place
 * stationary via `anchoredScrollTop` when rows insert or leave above it.
 *
 * @param {{
 *   before: ReadonlyArray<TableRow>,
 *   after: ReadonlyArray<TableRow>,
 *   anchor: number | null,
 * }} input
 * @returns {{
 *   rows: TableRow[],
 *   changed: string[],
 *   arrived: string[],
 *   removed: number,
 *   anchorKey: string | null,
 * }}
 */
export function liveMerge(input) {
  const { before, after, anchor } = input;
  /** @type {Map<string, TableRow>} */
  const held = new Map(before.map((row) => [row.key, row]));
  const read = new Set(after.map((row) => row.key));
  // The anchor row, or the first row after it still present, keeps the viewport steady.
  /** @type {string | null} */
  let anchorKey = null;
  if (anchor !== null && Number.isInteger(anchor) && anchor >= 0) {
    for (let index = anchor; index < before.length; index++) {
      if (read.has(before[index].key)) {
        anchorKey = before[index].key;
        break;
      }
    }
  }
  /** @type {TableRow[]} */
  const rows = [];
  const changed = [];
  const arrived = [];
  for (const row of after) {
    const old = held.get(row.key);
    if (old === undefined) {
      arrived.push(row.key);
    } else if (cellsOf(old) !== cellsOf(row)) {
      changed.push(row.key);
    }
    rows.push(row);
  }
  const removed = before.filter((row) => !read.has(row.key)).length;
  return { rows, changed, arrived, removed, anchorKey };
}

/**
 * The Live/Paused pill's words: Live, or Paused with the changes it is holding back.
 *
 * @param {boolean} paused
 * @param {number} held
 */
export function livePillText(paused, held) {
  if (!paused) {
    return "Live";
  }
  return held ? `Paused · ${formatCount(held)} ${held === 1 ? "change" : "changes"}` : "Paused";
}

/**
 * What a failed live refresh says, keeping the rows or record on screen: a source that
 * reports its writer busy, a file that is gone, a table or record no longer present, or
 * any other refusal.
 *
 * @param {string | null} code the refusal's `code`, when the route sent one
 * @param {"table" | "record"} [subject]
 */
export function liveFailure(code, subject = "table") {
  const held = subject === "record" ? "values" : "rows";
  const noun = subject === "record" ? "record" : "table";
  if (code === "busy" || code === "source_busy") {
    return `The file is busy, so these are the ${held} last read; the ${noun} refreshes once it can.`;
  }
  if (code === "not_found") {
    return `This file is no longer there, so these are the ${held} last read.`;
  }
  if (code === "table_not_found") {
    return `This table is no longer in its file, so these are the ${held} last read.`;
  }
  if (code === "record_not_found") {
    return "This record is no longer in this table, so these are the values last read.";
  }
  return `The ${noun} could not be refreshed, so these are the ${held} last read.`;
}
