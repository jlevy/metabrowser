// Render an ordered page of typed nodes. The caller owns the resource identity and
// supplies the page reader so an embedded view can use the same rendering path.

import { createCopyButton } from "./copy-button.js";
import {
  DEFAULT_MAX_DEPTH,
  MAX_PROJECTION_DEPTH,
  normalize,
  plan,
} from "./structured-expansion.js";
import { showStructuredNotice, structuredFailure } from "./structured-page-reader.js";

/** @typedef {string | number} Segment */
/** @typedef {"json" | "yaml"} Format */
/** @typedef {"string" | "number" | "boolean" | "null" | "object" | "array"} NodeKind */
/** @typedef {"key" | "string" | "number" | "boolean" | "null" | "punct" | "summary"} TokenKind */
/** @typedef {[number, number, TokenKind]} PreviewToken A half-open range of Unicode code points and its syntax kind. */
/** @typedef {{pointer: string, label: string, row_count: number, columns: string[]}} RecordTableSummary */
/** @typedef {{kind: NodeKind, child_count: number, partial?: boolean, value?: unknown, children?: Child[], preview?: string, preview_tokens?: PreviewToken[], quoted?: boolean, record_table_pointer?: string, record_table_columns?: string[]}} ProjectionNode */
/** @typedef {{segment: Segment, node: ProjectionNode}} Child */
/** @typedef {{status: string, format?: Format, diagnostic?: string, mtime_hash?: string, document_count?: number, record_table?: boolean, record_tables?: RecordTableSummary[], preview?: boolean, can_load_more?: boolean, node?: ProjectionNode, children?: Child[], next_offset?: number | null, page_limit?: number, copy_text?: string}} Page */
/** @typedef {{document: number, path: Segment[], offset: number}} Position */
/** @typedef {(position: Position, signal: AbortSignal, depth: number, limit?: number) => Promise<Page>} ReadPage */
/** @typedef {(label: string, position: Position) => HTMLButtonElement} CreateRowCopy */

// The first read and the automatic policy share the bounded projection depth.
const PREVIEW_DEPTH = DEFAULT_MAX_DEPTH;
// Begin with a short list; each continuation adds as many siblings as are visible.
// The server separately bounds each request and the initial inline descendants.
const VALUES_PAGE_SIZE = 16;
// Compact inline preview bounds for envelope-wrapped record arrays in Values.
const SUBTABLE_PREVIEW_ROWS = 5;
const SUBTABLE_PREVIEW_COLS = 5;
// Chrome on this Mac: close + intermediate layout took 3.0/5.7/11.1/22.5 ms
// for 16/32/64/128 wrapped rows (structured-values-motion-chrome.mjs). Keep
// body motion within the last size below a frame; larger groups keep the chevron.
const MAX_VALUES_MOTION_ROWS = 64;
const MORE_LABEL = "More…";
/** @type {Record<TokenKind | NodeKind, string>} */
const TOKEN_CLASS = {
  key: "tok-key",
  string: "tok-string",
  number: "tok-number",
  boolean: "tok-bool",
  null: "tok-null",
  punct: "tok-punct",
  summary: "tok-summary",
  object: "tok-summary",
  array: "tok-summary",
};

/** @param {ProjectionNode} node */
function isContainer(node) {
  return node.kind === "object" || node.kind === "array";
}

/** @param {ProjectionNode} node @param {Format | undefined} format */
function describe(node, format) {
  if (isContainer(node)) {
    const mark = node.child_count || node.partial ? "…" : "";
    return node.preview ?? (node.kind === "object" ? `{${mark}}` : `[${mark}]`);
  }
  return node.kind === "string" && (format !== "yaml" || node.quoted)
    ? JSON.stringify(node.value)
    : String(node.value);
}

/** @param {ProjectionNode} node */
function total(node) {
  const unit = node.kind === "object" ? "key" : "item";
  const prefix = node.partial ? "at least " : "";
  return `${prefix}${node.child_count} ${unit}${node.child_count === 1 ? "" : "s"}`;
}

/**
 * @param {HTMLElement} host
 * @param {ReadPage} readPage
 * @param {{
 *   mountRecords?: (container: HTMLElement, createRowCopy?: CreateRowCopy) => Promise<{dispose: () => void, suspend?: () => void, resume?: () => void}>,
 *   openSource?: (position: Position) => void,
 *   openRecordTable?: (pointer: string) => void, // RFC 6901 JSON Pointer ("" for root array; "/" for root key "")
 *   recordTableHref?: (pointer: string) => string, // RFC 6901 JSON Pointer ("" for root array; "/" for root key "")
 *   onSelect?: (position: Position) => void,
 *   copyRow?: (position: Position, signal: AbortSignal) => Promise<string>,
 *   loadMore?: ReadPage,
 *   partialNotice?: MetabrowserPublicSdk["partialNoticeHtml"],
 *   initialExpansion?: MetabrowserStructuredInitialExpansion,
 * }} [options]
 */
export function mountNodeTable(host, readPage, options = {}) {
  const doc = host.ownerDocument;
  const { copyRow } = options;
  const policy = options.initialExpansion ? normalize(options.initialExpansion) : undefined;
  const initialDepth = policy
    ? Math.max(1, Math.min(MAX_PROJECTION_DEPTH, policy.maxDepth))
    : PREVIEW_DEPTH;
  const initialLimit = policy ? Math.min(VALUES_PAGE_SIZE, policy.maxRows) : VALUES_PAGE_SIZE;
  /** @type {ReadonlySet<string> | undefined} */
  let automaticExpansion;
  /** @type {Set<string>} */
  const renderedBranches = new Set();
  /** @type {WeakMap<HTMLTableRowElement, object>} */
  const entryOwners = new WeakMap();
  /** @param {HTMLElement} target @param {string} message @param {Position} address */
  function showFailure(target, message, address) {
    const open = options.openSource;
    return showStructuredNotice(target, message, open ? () => open(address) : undefined);
  }
  /** @type {Position} */
  let position = { document: 0, path: [], offset: 0 };
  /** @type {AbortController | undefined} */
  let pending;
  /** @type {{dispose: () => void, suspend?: () => void, resume?: () => void} | undefined} */
  let records;
  let suspended = false;

  /** @param {string} title @param {() => void} action */
  function button(title, action) {
    const item = doc.createElement("button");
    item.className = "btn";
    item.type = "button";
    item.textContent = title;
    item.addEventListener("click", action);
    return item;
  }

  /**
   * @param {string} pointer
   * @param {string} subject
   * @param {string} [label]
   * @param {string} [extraClass]
   * @returns {HTMLElement | null}
   */
  function createOpenTableControl(pointer, subject, label = "Open as table", extraClass = "") {
    const openTable = options.openRecordTable;
    if (!openTable) {
      return null;
    }
    const href = options.recordTableHref?.(pointer);
    if (href) {
      const link = doc.createElement("a");
      link.className = extraClass
        ? `structured-open-table-link ${extraClass}`
        : "structured-open-table-link";
      link.href = href;
      link.textContent = label;
      link.setAttribute("aria-label", `Open ${subject} as table`);
      link.addEventListener("click", (event) => {
        if (
          event &&
          (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0)
        ) {
          return;
        }
        event?.preventDefault?.();
        openTable(pointer);
      });
      return link;
    }
    const control = button(label, () => openTable(pointer));
    control.className = extraClass
      ? `btn structured-open-table-btn ${extraClass}`
      : "btn structured-open-table-btn";
    control.setAttribute("aria-label", `Open ${subject} as table`);
    return control;
  }

  /**
   * Derive up to `SUBTABLE_PREVIEW_COLS` leading string field names from loaded object items.
   * Returns an empty list if any item is not an object.
   * @param {Child[]} items
   * @returns {string[]}
   */
  function inferSubtableColumns(items) {
    if (!items.length || !items.every((item) => item.node.kind === "object")) {
      return [];
    }
    /** @type {string[]} */
    const cols = [];
    /** @type {Set<string>} */
    const seen = new Set();
    for (const item of items) {
      for (const field of item.node.children ?? []) {
        if (typeof field.segment === "string" && !seen.has(field.segment)) {
          seen.add(field.segment);
          cols.push(field.segment);
          if (cols.length >= SUBTABLE_PREVIEW_COLS) {
            return cols;
          }
        }
      }
    }
    return cols;
  }

  /**
   * Build the compact inline sub-table preview and its footer controls.
   * Shared by both root record-table arrays and nested wrapped record arrays.
   * @param {{
   *   node: ProjectionNode,
   *   items: Child[],
   *   columns: ReadonlyArray<string>,
   *   format: Format | undefined,
   *   pointer?: string,
   *   subject: string,
   *   onShowItems: () => void,
   * }} subtable
   */
  function buildSubtableWrap({ node, items, columns, format, pointer, subject, onShowItems }) {
    const wrap = doc.createElement("div");
    wrap.className = "structured-subtable-wrap";
    const subTable = doc.createElement("table");
    subTable.className = "data-grid structured-subtable";
    const subHead = doc.createElement("thead");
    const headRow = doc.createElement("tr");
    for (const col of columns) {
      const th = doc.createElement("th");
      th.scope = "col";
      th.textContent = col === "" ? '""' : col;
      headRow.append(th);
    }
    subHead.append(headRow);
    const subBody = doc.createElement("tbody");
    const previewRows = items.slice(0, SUBTABLE_PREVIEW_ROWS);
    for (const item of previewRows) {
      const tr = doc.createElement("tr");
      /** @type {Map<Segment, ProjectionNode>} */
      const byKey = new Map();
      for (const field of item.node.children ?? []) {
        byKey.set(field.segment, field.node);
      }
      const loadedCount = item.node.children?.length ?? 0;
      const rowIncomplete = loadedCount < (item.node.child_count ?? 0);
      for (const col of columns) {
        const td = doc.createElement("td");
        const cellNode = byKey.get(col);
        if (cellNode) {
          td.append(literal(describe(cellNode, format), cellNode.kind));
        } else {
          const marker = doc.createElement("span");
          marker.className = "structured-subtable-empty";
          marker.textContent = rowIncomplete ? "…" : "—";
          if (rowIncomplete) {
            marker.setAttribute("aria-label", "Field not loaded");
            marker.setAttribute("data-tip-text", "Field not loaded");
          }
          td.append(marker);
        }
        tr.append(td);
      }
      subBody.append(tr);
    }
    subTable.append(subHead, subBody);
    const footer = doc.createElement("div");
    footer.className = "structured-subtable-footer";
    const summaryLabel = doc.createElement("span");
    summaryLabel.className = "structured-branch-count";
    summaryLabel.textContent =
      node.child_count > previewRows.length
        ? `Showing ${previewRows.length} of ${node.child_count} rows`
        : `${node.child_count} ${node.child_count === 1 ? "row" : "rows"}`;
    footer.append(summaryLabel);
    if (typeof pointer === "string") {
      const footerOpen = createOpenTableControl(pointer, subject);
      if (footerOpen) {
        footer.append(footerOpen);
      }
    }
    const rawToggle = button("Show items", onShowItems);
    rawToggle.className = "btn structured-subtable-toggle";
    footer.append(rawToggle);
    wrap.append(subTable, footer);
    return { wrap, rawToggle };
  }

  /** @param {Child[]} items */
  function hasSubtableFields(items) {
    return items.some(
      (item) => item.node.kind === "object" && (item.node.children?.length ?? 0) > 0,
    );
  }

  /** @param {Child[]} items @param {ReadonlyArray<string>} columns */
  function hasCompleteSubtableFields(items, columns) {
    const preview = items.slice(0, SUBTABLE_PREVIEW_ROWS);
    if (!preview.length) {
      return false;
    }
    return preview.every((item) => {
      if (item.node.kind !== "object") {
        return false;
      }
      const loaded = item.node.children ?? [];
      if (!loaded.length) {
        return false;
      }
      if (loaded.length >= (item.node.child_count ?? 0)) {
        return true;
      }
      const keys = new Set(loaded.map((child) => child.segment));
      return columns.every((col) => keys.has(col));
    });
  }

  /** @param {HTMLElement} text @returns {HTMLSpanElement} */
  function inlineValue(text) {
    const field = doc.createElement("span");
    field.className = "structured-node-cell";
    field.append(text);
    return field;
  }

  /** @param {string} text @param {TokenKind | NodeKind} [kind] */
  function literal(text, kind) {
    const label = doc.createElement("span");
    label.className = "structured-node-text";
    if (kind) {
      label.classList.add(TOKEN_CLASS[kind]);
    }
    label.textContent = text;
    return label;
  }

  /** @param {string} text @param {PreviewToken[]} [tokens] */
  function branchPreview(text, tokens) {
    const preview = doc.createElement("span");
    preview.className = "structured-branch-preview";
    if (!tokens?.length) {
      preview.textContent = text;
      return preview;
    }
    const characters = Array.from(text);
    let offset = 0;
    for (const [start, end, kind] of tokens) {
      const token = doc.createElement("span");
      token.className = TOKEN_CLASS[kind];
      token.textContent = characters.slice(start, end).join("");
      preview.append(characters.slice(offset, start).join(""), token);
      offset = end;
    }
    preview.append(characters.slice(offset).join(""));
    return preview;
  }

  /** @param {HTMLTableRowElement} row */
  function rowTransitions(row) {
    return (
      row
        .getAnimations?.({ subtree: true })
        .filter((animation) =>
          ["grid-template-rows", "border-bottom-width"].includes(
            /** @type {CSSTransition} */ (animation).transitionProperty,
          ),
        ) ?? []
    );
  }

  /** @param {HTMLTableCellElement} cell @param {number} depth */
  function cellContent(cell, depth) {
    const slide = doc.createElement("div");
    slide.className = "structured-row-slide";
    const clip = doc.createElement("div");
    clip.className = "structured-row-clip";
    const content = doc.createElement("div");
    content.className = "structured-row-content";
    if (depth) {
      // A narrow key column can run out of indent before it runs out of nesting.
      // Leave room for the label and the copy control at any depth.
      const indent = `calc(var(--panel-cell-padding-inline) + ${depth} * var(--tree-indent))`;
      const available =
        "calc(100% - var(--panel-cell-padding-inline) - var(--icon-btn-size) - var(--tree-indent))";
      content.style.paddingInlineStart = `clamp(var(--panel-cell-padding-inline), ${indent}, ${available})`;
    }
    clip.append(content);
    slide.append(clip);
    cell.append(slide);
    return content;
  }

  /** @param {HTMLTableSectionElement} body @param {number} depth @param {Node | null} before */
  function controlCell(body, depth, before) {
    const row = doc.createElement("tr");
    const cell = doc.createElement("td");
    cell.colSpan = 2;
    const content = cellContent(cell, depth);
    row.append(cell);
    body.insertBefore(row, before);
    return { row, cell, content };
  }

  /**
   * @param {HTMLElement} cell
   * @param {() => void} next
   * @param {string} context
   */
  function addPaging(cell, next, context) {
    const controls = doc.createElement("div");
    controls.className = "structured-page-controls";
    const continuation = doc.createElement("span");
    continuation.className = "structured-page-continuation";
    const ellipsis = doc.createElement("span");
    ellipsis.className = "structured-branch-count";
    ellipsis.textContent = "…";
    ellipsis.setAttribute("aria-hidden", "true");
    const more = button(MORE_LABEL, next);
    more.setAttribute("aria-label", `${MORE_LABEL} ${context}`);
    continuation.append(ellipsis, more);
    controls.append(continuation);
    cell.append(controls);
    return more;
  }

  /**
   * Stage one logical continuation before publishing any rows or advancing its cursor.
   * Root and branch continuations share request bounds, retry and focus behavior.
   * @param {HTMLTableSectionElement} body
   * @param {Position} address
   * @param {Node | null} before
   * @param {AbortSignal} signal
   * @param {{
   *   count: number, next: number | null, pageLimit?: number, depth: number | (() => number),
   *   context: string, focus: HTMLElement, visible: () => boolean, alive: () => boolean,
   *   append: (children: Child[], pageLimit: number) => void,
   *   blocked?: () => boolean, busy?: (loading: boolean) => void,
   * }} options
   */
  function continuation(body, address, before, signal, options) {
    let count = options.count;
    let next = options.next;
    let pageLimit = options.pageLimit ?? VALUES_PAGE_SIZE;
    let loading = false;
    let failure = "";
    const { row, cell, content } = controlCell(body, address.path.length, before);
    const notice = doc.createElement("div");
    content.append(notice);
    const more = addPaging(content, () => void load(), options.context);
    /** @type {HTMLElement | undefined} */
    let progress;

    function render() {
      if (!options.visible() || next === null) {
        if (row.contains(doc.activeElement)) {
          options.focus.focus({ preventScroll: true });
        }
        row.remove();
        return;
      }
      row.inert = false;
      row.removeAttribute("aria-hidden");
      row.classList.remove("structured-row-closing");
      if (row.parentNode !== body || row.nextSibling !== before) {
        body.insertBefore(row, before);
      }
      more.setAttribute("aria-disabled", String(loading));
      cell.setAttribute("aria-busy", String(loading));
      if (failure) {
        showFailure(notice, failure, address);
      } else if (loading) {
        const sdk = doc.defaultView?.metabrowser ?? window.metabrowser;
        progress ??= sdk.createLoadingProgress("updating", "Loading more rows", doc);
        if (progress.parentNode !== notice) {
          notice.replaceChildren(progress);
        }
      } else {
        notice.replaceChildren();
      }
    }

    async function load() {
      if (loading || next === null || signal.aborted || !options.alive() || options.blocked?.()) {
        return;
      }
      loading = true;
      failure = "";
      options.busy?.(true);
      render();
      let cursor = next;
      /** @type {number | null} */
      let followingCursor = next;
      let remaining = count || VALUES_PAGE_SIZE;
      let bound = pageLimit;
      /** @type {Child[]} */
      const staged = [];
      try {
        while (remaining > 0) {
          const limit = Math.min(remaining, bound);
          const depth = typeof options.depth === "function" ? options.depth() : options.depth;
          const page = await readPage({ ...address, offset: cursor }, signal, depth, limit);
          if (signal.aborted || !options.alive()) {
            return;
          }
          if (page.status !== "ready" || !page.node) {
            failure = structuredFailure(page, "Values");
            return;
          }
          const children = page.children ?? [];
          const following = page.next_offset ?? null;
          // Reject stalled or skipped cursors before another read or a partial append.
          if (
            children.length > limit ||
            (following !== null &&
              (!children.length ||
                !Number.isInteger(following) ||
                following !== cursor + children.length))
          ) {
            throw new Error("The Values continuation did not advance through its rows.");
          }
          staged.push(...children);
          remaining -= children.length;
          if (page.page_limit !== undefined) {
            if (!Number.isInteger(page.page_limit) || page.page_limit < 1) {
              throw new Error("The Values continuation has an invalid page limit.");
            }
            bound = page.page_limit;
          }
          if (following === null) {
            followingCursor = null;
            break;
          }
          cursor = following;
          followingCursor = following;
        }
        next = followingCursor;
        count += staged.length;
        pageLimit = bound;
        options.append(staged, pageLimit);
      } catch (error) {
        failure = structuredFailure(error, "Values");
      } finally {
        loading = false;
        if (!signal.aborted && options.alive()) {
          options.busy?.(false);
          render();
        }
      }
    }
    return {
      row,
      load,
      render,
      get next() {
        return next;
      },
      get empty() {
        return count === 0;
      },
      get pending() {
        return loading;
      },
      get failed() {
        return !!failure;
      },
    };
  }

  /** @param {HTMLElement} field @param {ProjectionNode} node @param {Position} address @param {AbortSignal} signal */
  function addValueCopy(field, node, address, signal) {
    if (!isContainer(node)) {
      field.append(createCopyButton(doc, "Copy value", async () => String(node.value), signal));
      return;
    }
    const segment = address.path.at(-1);
    const subject = segment === undefined ? "value" : String(segment) || '""';
    if (copyRow && !node.partial) {
      field.append(
        createCopyButton(doc, `Copy ${subject}`, (attempt) => copyRow(address, attempt), signal),
      );
    }
  }

  /**
   * @param {HTMLTableSectionElement} body
   * @param {Child[]} children
   * @param {Position} parent
   * @param {Node | null} before
   * @param {AbortSignal} signal
   * @param {Format | undefined} format
   * @param {number | undefined} pageLimit
   */
  function drawChildren(body, children, parent, before, signal, format, pageLimit) {
    for (const { segment, node } of children) {
      const address = { document: parent.document, path: [...parent.path, segment], offset: 0 };
      const row = doc.createElement("tr");
      const key = doc.createElement("th");
      key.scope = "row";
      const field = inlineValue(
        literal(
          segment === "" ? '""' : String(segment),
          typeof segment === "string" ? "key" : undefined,
        ),
      );
      field.append(
        createCopyButton(
          doc,
          typeof segment === "number" ? "Copy index" : "Copy key",
          async () => String(segment),
          signal,
        ),
      );
      cellContent(key, parent.path.length).append(field);
      const value = doc.createElement("td");
      const valueContent = cellContent(value, 0);
      row.append(key, value);
      body.insertBefore(row, before);
      if (!isContainer(node) || !node.child_count) {
        const text = inlineValue(literal(describe(node, format), node.kind));
        addValueCopy(text, node, address, signal);
        valueContent.append(text);
        continue;
      }

      // A comment marks the end of this branch without adding a visible table row.
      const end = doc.createComment("");
      body.insertBefore(end, before);
      const tablePointer = node.record_table_pointer;
      const hasTablePointer = typeof tablePointer === "string";
      const tableColumns = node.record_table_columns?.slice(0, SUBTABLE_PREVIEW_COLS) ?? [];
      const canSubtable = hasTablePointer && tableColumns.length > 0;
      let showRawItems = false;
      const initial = node.children ?? [];
      const firstPageSize = Math.min(node.child_count, VALUES_PAGE_SIZE);
      // The projection shares a budget across siblings and can supply just a
      // prefix here. It is useful as a label, but cannot stand in for a page.
      // For a qualifying wrapped table whose rows arrived without fields (e.g.
      // a 2-level wrapped list at root depth 3), wait for a depth-2 load on
      // expand so the compact sub-table has cell values.
      const usableInitial =
        initial.length >= firstPageSize &&
        (!canSubtable || hasCompleteSubtableFields(initial, tableColumns));
      const visible = usableInitial ? initial.slice(0, firstPageSize) : [];
      const branchPath = JSON.stringify(address.path);
      // Ancestor redraw discarded this branch's loaded rows and cursor. Restore it
      // collapsed rather than claiming its vanished page is still expanded.
      let expanded =
        !renderedBranches.has(branchPath) &&
        (!canSubtable || visible.length > 0) &&
        (automaticExpansion ? automaticExpansion.has(branchPath) : visible.length > 0);
      renderedBranches.add(branchPath);
      const showingSubtable = () => canSubtable && !showRawItems && hasSubtableFields(visible);
      let revealPending = false;
      let descendants = new AbortController();
      /** @type {(() => void) | undefined} */
      let finishExit;
      const subject = typeof segment === "number" ? `item ${segment}` : segment || '""';
      const opener = button("", () => {
        if (signal.aborted) {
          return;
        }
        options.onSelect?.(address);
        expanded = !expanded;
        redraw(true);
        if (expanded && pager.empty && !pager.failed && !pager.pending) {
          void pager.load().finally(() => {
            revealPending = false;
          });
        }
      });
      opener.className = "structured-branch-toggle disclosure-toggle";
      const chevron = doc.createElement("span");
      chevron.className = "structured-branch-chevron";
      chevron.setAttribute("aria-hidden", "true");
      chevron.innerHTML = doc.defaultView?.MetabrowserIcons?.toggle ?? "";
      const summary = describe(node, format);
      const count = total(node);
      const preview = branchPreview(summary, node.preview_tokens);
      const countLabel = doc.createElement("span");
      countLabel.className = "structured-branch-count";
      countLabel.textContent = `(${count})`;
      opener.replaceChildren(preview, countLabel, chevron);
      const text = inlineValue(opener);
      addValueCopy(text, node, address, signal);
      const openTableControl = hasTablePointer
        ? createOpenTableControl(tablePointer, subject)
        : null;
      if (openTableControl) {
        const valueRow = doc.createElement("div");
        valueRow.className = "structured-node-value-actions";
        valueRow.append(text, openTableControl);
        valueContent.append(valueRow);
      } else {
        valueContent.append(text);
      }
      const pager = continuation(body, address, end, signal, {
        count: visible.length,
        next: visible.length < node.child_count ? visible.length : null,
        pageLimit,
        depth: () => (canSubtable && !showRawItems && visible.length === 0 ? 2 : 1),
        context: `in ${subject}`,
        focus: opener,
        visible: () => expanded && !showingSubtable(),
        alive: () => end.parentNode === body,
        append(children, limit) {
          const wasEmpty = visible.length === 0;
          visible.push(...children);
          pageLimit = limit;
          if (expanded) {
            if (wasEmpty && showingSubtable()) {
              redraw(false);
              if (revealPending) {
                revealRows();
              }
              revealPending = false;
              return;
            }
            drawChildren(
              body,
              children,
              address,
              pager.row,
              AbortSignal.any([signal, descendants.signal]),
              format,
              limit,
            );
            if (revealPending) {
              revealRows();
            }
            revealPending = false;
          }
        },
      });

      function drawSubtable() {
        const { row: subRow, content: subContent } = controlCell(body, address.path.length, end);
        subRow.className = "structured-subtable-row";
        subContent.append(
          buildSubtableWrap({
            node,
            items: visible,
            columns: tableColumns,
            format,
            pointer: tablePointer,
            subject,
            onShowItems: () => {
              if (signal.aborted) {
                return;
              }
              showRawItems = true;
              redraw(false);
            },
          }).wrap,
        );
      }

      redraw(false);

      function revealRows() {
        /** @type {HTMLTableRowElement[]} */
        const rows = [];
        for (let at = row.nextSibling; at && at !== end; at = at.nextSibling) {
          if (at.nodeName === "TR") {
            rows.push(/** @type {HTMLTableRowElement} */ (at));
            if (rows.length > MAX_VALUES_MOTION_ROWS) {
              return;
            }
          }
        }
        const gesture = {};
        const lifetime = AbortSignal.any([signal, descendants.signal]);
        for (const revealed of rows) {
          entryOwners.set(revealed, gesture);
          revealed.classList.add("structured-row-enter");
        }
        // Entry belongs to this gesture. A retained tab must not replay it when
        // display changes, and a canceled gesture must not clear a newer one.
        const clearEntry = () => {
          lifetime.removeEventListener("abort", clearEntry);
          for (const revealed of rows) {
            if (entryOwners.get(revealed) === gesture) {
              revealed.classList.remove("structured-row-enter");
              entryOwners.delete(revealed);
            }
          }
        };
        lifetime.addEventListener("abort", clearEntry, { once: true });
        const animations = rows[0] && !lifetime.aborted ? rowTransitions(rows[0]) : [];
        if (animations.length) {
          void Promise.allSettled(animations.map((animation) => animation.finished)).then(
            clearEntry,
          );
        } else {
          clearEntry();
        }
      }

      /** @param {boolean} animate */
      function redraw(animate) {
        opener.setAttribute("aria-expanded", String(expanded));
        opener.setAttribute(
          "aria-label",
          expanded ? `Collapse ${subject}: (${count})` : `Expand ${subject}: ${summary} (${count})`,
        );
        preview.hidden = expanded;
        opener.classList.toggle("expanded", expanded);
        finishExit?.();
        descendants.abort();
        /** @type {ChildNode[]} */
        const outgoing = [];
        for (let at = row.nextSibling; at && at !== end; at = at.nextSibling) {
          if (at.contains(doc.activeElement)) {
            opener.focus({ preventScroll: true });
          }
          outgoing.push(at);
        }
        const removeOutgoing = () => {
          for (const at of outgoing) {
            at.remove();
          }
          finishExit = undefined;
        };
        const rows = outgoing.filter((at) => at.nodeName === "TR");
        if (!expanded) {
          revealPending = false;
        }
        if (!expanded && animate && rows.length && rows.length <= MAX_VALUES_MOTION_ROWS) {
          // Logical closure and descendant ownership end before the cosmetic exit.
          for (const at of rows) {
            const closing = /** @type {HTMLTableRowElement} */ (at);
            closing.inert = true;
            closing.setAttribute("aria-hidden", "true");
            closing.classList.add("structured-row-closing");
          }
          // Every row shares the same transition. Observe its oldest row once, so
          // completion needs neither a timer nor a geometry read for each cell.
          const animations = rowTransitions(/** @type {HTMLTableRowElement} */ (rows[0]));
          if (animations.length) {
            finishExit = removeOutgoing;
            void Promise.allSettled(animations.map((animation) => animation.finished)).then(() => {
              if (finishExit === removeOutgoing) {
                removeOutgoing();
              }
            });
          } else {
            removeOutgoing();
          }
          revealPending = false;
          return;
        }
        removeOutgoing();
        if (expanded) {
          descendants = new AbortController();
          revealPending = animate && pager.empty;
          if (showingSubtable()) {
            drawSubtable();
          } else {
            if (showRawItems && canSubtable && hasSubtableFields(visible)) {
              const { content: modeContent } = controlCell(body, address.path.length, end);
              const compactToggle = button("Compact table", () => {
                if (signal.aborted) {
                  return;
                }
                showRawItems = false;
                redraw(false);
              });
              compactToggle.className = "btn structured-subtable-toggle";
              modeContent.append(compactToggle);
            }
            drawChildren(
              body,
              visible,
              address,
              end,
              AbortSignal.any([signal, descendants.signal]),
              format,
              pageLimit,
            );
          }
        }
        pager.render();
        if (expanded && animate) {
          revealRows();
        }
      }
    }
  }

  /** @param {Page} [loaded] */
  async function show(loaded) {
    pending?.abort();
    records?.dispose();
    records = undefined;
    const request = new AbortController();
    pending = request;
    const address = position;
    renderedBranches.clear();
    const controls = doc.createElement("div");
    const content = doc.createElement("div");
    content.setAttribute("aria-busy", "true");
    host.replaceChildren(controls, content);
    options.onSelect?.(address);

    /** @type {HTMLButtonElement[]} */
    const continueButtons = [];
    let loadingMore = false;
    let paging = false;
    /** @param {"top" | "bottom"} placement @param {Page} page */
    function showPartial(placement, page) {
      const loadMore = page.can_load_more ? options.loadMore : undefined;
      const readout =
        page.preview && page.node
          ? "This preview shows the first complete YAML values."
          : structuredFailure(page, "Values");
      const open = options.openSource;
      const notice = doc.createElement("div");
      const partialNotice = options.partialNotice;
      if (!partialNotice) {
        if (placement === "top") {
          notice.className = "structured-values-notice";
          showStructuredNotice(notice, readout, open ? () => open(address) : undefined);
          content.append(notice);
        }
        return;
      }
      notice.innerHTML = partialNotice({ readout }, placement, {
        action: null,
        label: loadMore ? "Partial file." : "Preview limit reached.",
        showControl: !!loadMore,
      });
      const action = /** @type {HTMLButtonElement | null} */ (
        notice.querySelector("button.metabrowser-load-more")
      );
      if (loadMore && action) {
        continueButtons.push(action);
        action.addEventListener("click", async () => {
          if (loadingMore || paging || request.signal.aborted) {
            return;
          }
          loadingMore = true;
          for (const control of continueButtons) {
            control.disabled = true;
          }
          content.setAttribute("aria-busy", "true");
          let failure;
          let status;
          try {
            const expanded = await loadMore(address, request.signal, initialDepth, initialLimit);
            if (!request.signal.aborted && expanded.status === "ready" && expanded.node) {
              await show(expanded);
              return;
            }
            failure = structuredFailure(expanded, "Values");
            status = expanded.status;
          } catch (error) {
            failure = structuredFailure(error, "Values");
            status = error && typeof error === "object" && "status" in error ? error.status : null;
          }
          if (!request.signal.aborted) {
            // A refused or stale projection cannot be repaired by repeating the same request.
            const retry =
              status == null || (typeof status === "number" && (status === 429 || status >= 500));
            for (const item of content.querySelectorAll(".partial-notice-readout")) {
              item.textContent = failure;
            }
            for (const control of continueButtons) {
              control.disabled = !retry;
              control.hidden = !retry;
            }
            content.removeAttribute("aria-busy");
            loadingMore = false;
          }
        });
      }
      if (placement === "top" && open) {
        notice.firstElementChild?.append(button("View Source", () => open(address)));
      }
      content.append(notice);
    }

    try {
      let page = loaded ?? (await readPage(address, request.signal, initialDepth, initialLimit));
      if (request.signal.aborted) {
        return;
      }
      if (page.record_table && options.mountRecords) {
        content.className = "table-view-mount";
        /** @type {CreateRowCopy | undefined} */
        const createRowCopy =
          page.status === "ready" && (page.document_count ?? 1) === 1 && copyRow
            ? (label, selected) =>
                createCopyButton(doc, label, (signal) => copyRow(selected, signal), request.signal)
            : undefined;
        const mounted = await options.mountRecords(content, createRowCopy);
        if (request.signal.aborted) {
          mounted.dispose();
        } else {
          records = mounted;
          if (suspended) {
            records.suspend?.();
          }
        }
        return;
      }
      if (page.status !== "ready" || !page.node) {
        if (page.can_load_more && options.loadMore && options.partialNotice) {
          showPartial("top", page);
        } else {
          showFailure(content, structuredFailure(page, "Values"), address);
        }
        return;
      }
      if (page.preview) {
        showPartial("top", page);
      }
      if ((page.document_count ?? 0) > 1) {
        const picker = doc.createElement("select");
        picker.setAttribute("aria-label", "Document");
        for (let index = 0; index < (page.document_count ?? 0); index++) {
          const choice = doc.createElement("option");
          choice.value = String(index);
          choice.textContent = `Document ${index + 1}`;
          picker.append(choice);
        }
        picker.value = String(address.document);
        picker.addEventListener("change", () => {
          if (request.signal.aborted) {
            return;
          }
          position = { document: Number(picker.value), path: [], offset: 0 };
          void show();
        });
        controls.append(picker);
      }
      if (page.record_tables?.length && options.openRecordTable) {
        const bar = doc.createElement("div");
        bar.className = "structured-record-tables-bar";
        bar.setAttribute("role", "region");
        bar.setAttribute("aria-label", "Embedded tables");
        const barLabel = doc.createElement("span");
        barLabel.className = "structured-record-tables-label";
        barLabel.textContent = "Tables";
        bar.append(barLabel);
        for (const entry of page.record_tables) {
          const unit = entry.row_count === 1 ? "row" : "rows";
          const chip = createOpenTableControl(
            entry.pointer,
            entry.label,
            `${entry.label} (${entry.row_count} ${unit})`,
            "structured-record-table-chip",
          );
          if (chip) {
            bar.append(chip);
          }
        }
        controls.append(bar);
      }
      const node = page.node;
      if (policy) {
        if (page.children && page.children.length > initialLimit) {
          page = {
            ...page,
            children: page.children.slice(0, initialLimit),
            next_offset: address.offset + initialLimit,
          };
        }
        // The root is already a bounded page. Auto-open only nested pages whose
        // rows are all present in that projection.
        /** @param {Child[]} children @param {import("./structured-node-table.js").Segment[]} path */
        const entries = (children, path) =>
          children.map(({ segment, node }) => ({
            value: { node, path: [...path, segment] },
            path: JSON.stringify([...path, segment]),
          }));
        automaticExpansion = plan(
          { node, path: address.path },
          policy,
          ({ node, path }, _id, bound) => {
            const count = Math.min(node.child_count, VALUES_PAGE_SIZE);
            if (
              !isContainer(node) ||
              node.partial ||
              !count ||
              count > bound ||
              (node.children?.length ?? 0) < count
            ) {
              return null;
            }
            return { children: entries(node.children?.slice(0, count) ?? [], path) };
          },
          { children: entries(page.children ?? [], address.path) },
        ).expanded;
      }
      const container = isContainer(node);
      const hasChildren = container && node.child_count > 0;
      const rootVisible = [...(page.children ?? [])];
      /** @type {number | null} */
      let rootNextOffset = page.next_offset ?? null;
      let rootPageLimit = page.page_limit;
      const rootSegment = address.path.at(-1);
      const rootSubject =
        rootSegment === undefined
          ? "values"
          : typeof rootSegment === "number"
            ? `item ${rootSegment}`
            : rootSegment || '""';
      const rootTableEligible =
        hasChildren && node.kind === "array" && !node.partial && !page.preview;
      const rootTablePointer = rootTableEligible
        ? (node.record_table_pointer ?? (page.record_table ? "" : undefined))
        : undefined;
      const hasRootTablePointer = typeof rootTablePointer === "string";
      const explicitRootColumns = node.record_table_columns?.slice(0, SUBTABLE_PREVIEW_COLS);
      const rootTableColumns = rootTableEligible
        ? explicitRootColumns && explicitRootColumns.length > 0
          ? explicitRootColumns
          : hasRootTablePointer && explicitRootColumns === undefined
            ? inferSubtableColumns(rootVisible)
            : []
        : [];
      const rootPreview = rootVisible.slice(0, SUBTABLE_PREVIEW_ROWS);
      const canRootSubtable =
        rootTableColumns.length > 0 &&
        (hasRootTablePointer || Boolean(node.record_table_columns?.length)) &&
        rootVisible.length > 0 &&
        rootVisible.every((item) => item.node.kind === "object") &&
        hasSubtableFields(rootPreview);

      /**
       * Build the standard Values grid (`table.data-grid.structured-node-grid`).
       * @param {AbortSignal} gridSignal
       * @param {(() => void) | undefined} onCompactTable
       */
      function buildRootGrid(gridSignal, onCompactTable) {
        const table = doc.createElement("table");
        table.className = "data-grid structured-node-grid";
        table.tabIndex = -1;
        const header = doc.createElement("tr");
        const headers = hasChildren
          ? [node.kind === "object" ? "Field" : "Index", "Value"]
          : ["Value"];
        for (const title of headers) {
          const cell = doc.createElement("th");
          cell.scope = "col";
          cell.textContent = title;
          header.append(cell);
        }
        const head = doc.createElement("thead");
        head.append(header);
        const body = doc.createElement("tbody");
        /** @type {HTMLButtonElement | undefined} */
        let compactToggle;
        if (onCompactTable) {
          const { content: modeContent } = controlCell(body, 0, null);
          const modeActions = doc.createElement("div");
          modeActions.className = "structured-subtable-footer";
          compactToggle = button("Compact table", onCompactTable);
          compactToggle.className = "btn structured-subtable-toggle";
          modeActions.append(compactToggle);
          if (hasRootTablePointer) {
            const openControl = createOpenTableControl(rootTablePointer, rootSubject);
            if (openControl) {
              modeActions.append(openControl);
            }
          }
          modeContent.append(modeActions);
        }
        if (hasChildren) {
          drawChildren(body, rootVisible, address, null, gridSignal, page.format, rootPageLimit);
        } else {
          const row = doc.createElement("tr");
          const value = doc.createElement("td");
          const text = inlineValue(
            literal(
              container
                ? `Empty ${node.kind === "object" ? "mapping" : "sequence"}`
                : describe(node, page.format),
              node.kind,
            ),
          );
          addValueCopy(text, node, address, gridSignal);
          cellContent(value, 0).append(text);
          row.append(value);
          body.append(row);
        }
        if (rootNextOffset != null) {
          const pager = continuation(body, address, null, gridSignal, {
            count: rootVisible.length,
            next: rootNextOffset,
            pageLimit: rootPageLimit,
            depth: initialDepth,
            context: "values",
            focus: table,
            visible: () => true,
            alive: () => body.parentNode === table && table.parentNode === content,
            blocked: () => loadingMore,
            busy(loading) {
              if (gridSignal.aborted || table.parentNode !== content) {
                return;
              }
              paging = loading;
              table.setAttribute("aria-busy", String(loading));
            },
            append(children, limit) {
              rootVisible.push(...children);
              rootNextOffset = pager.next;
              rootPageLimit = limit;
              drawChildren(body, children, address, pager.row, gridSignal, page.format, limit);
            },
          });
          pager.render();
        }
        table.append(head, body);
        return { table, compactToggle };
      }

      if (canRootSubtable) {
        let showRawItems = false;
        /** @type {AbortController | undefined} */
        let gridDescendants;
        /** @type {HTMLElement | undefined} */
        let rootElement;
        const rootEnd = doc.createComment("");
        content.append(rootEnd);

        /** @param {boolean} [restoreFocus] */
        function renderRoot(restoreFocus = false) {
          if (request.signal.aborted) {
            return;
          }
          const hadFocus = restoreFocus && Boolean(rootElement?.contains(doc.activeElement));
          gridDescendants?.abort();
          gridDescendants = undefined;
          paging = false;
          rootElement?.remove();
          if (!showRawItems) {
            const { wrap, rawToggle } = buildSubtableWrap({
              node,
              items: rootVisible,
              columns: rootTableColumns,
              format: page.format,
              pointer: rootTablePointer,
              subject: rootSubject,
              onShowItems: () => {
                if (request.signal.aborted) {
                  return;
                }
                showRawItems = true;
                renderRoot(true);
              },
            });
            rootElement = wrap;
            content.insertBefore(wrap, rootEnd);
            if (hadFocus) {
              rawToggle.focus({ preventScroll: true });
            }
            return;
          }
          renderedBranches.clear();
          gridDescendants = new AbortController();
          const gridSignal = AbortSignal.any([request.signal, gridDescendants.signal]);
          const { table, compactToggle } = buildRootGrid(gridSignal, () => {
            if (request.signal.aborted || gridSignal.aborted) {
              return;
            }
            showRawItems = false;
            options.onSelect?.(address);
            renderRoot(true);
          });
          rootElement = table;
          content.insertBefore(table, rootEnd);
          if (hadFocus) {
            compactToggle?.focus({ preventScroll: true });
          }
        }

        renderRoot(false);
      } else {
        content.append(buildRootGrid(request.signal, undefined).table);
      }
      if (page.preview) {
        showPartial("bottom", page);
      }
    } catch (error) {
      if (!request.signal.aborted) {
        showFailure(content, structuredFailure(error, "Values"), address);
      }
    } finally {
      content.removeAttribute("aria-busy");
    }
  }

  return {
    ready: show(),
    suspend() {
      if (suspended) {
        return;
      }
      suspended = true;
      records?.suspend?.();
    },
    resume() {
      if (!suspended) {
        return;
      }
      suspended = false;
      records?.resume?.();
    },
    dispose() {
      pending?.abort();
      records?.dispose();
    },
  };
}
