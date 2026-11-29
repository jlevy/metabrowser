// Render an ordered page of typed nodes. The caller owns the resource identity and
// supplies the page reader so an embedded view can use the same rendering path.
import { createCopyButton } from "./copy-button.js";
import { showStructuredNotice, structuredFailure } from "./structured-page-reader.js";

/** @typedef {string | number} Segment */
/** @typedef {{kind: string, child_count: number, partial?: boolean, value?: unknown, children?: Child[]}} ProjectionNode */
/** @typedef {{segment: Segment, node: ProjectionNode}} Child */
/** @typedef {{status: string, diagnostic?: string, mtime_hash?: string, document_count?: number, record_table?: boolean, preview?: boolean, can_load_more?: boolean, node?: ProjectionNode, children?: Child[], next_offset?: number | null, copy_text?: string}} Page */
/** @typedef {{document: number, path: Segment[], offset: number}} Position */
/** @typedef {(position: Position, signal: AbortSignal, depth: number, limit?: number) => Promise<Page>} ReadPage */
/** @typedef {(label: string, position: Position) => HTMLButtonElement} CreateRowCopy */

// The depth-three Universe preview fit within the row budget across the sampled records.
const PREVIEW_DEPTH = 3;
// Keep each expanded page to a short list. The server separately bounds the
// combined descendants included with the initial preview.
const VALUES_PAGE_SIZE = 16;
const MORE_LABEL = "More…";
// Match the Tree preview's character budget. Work stops within that budget and uses
// only the projected children already present, preserving numeric spelling and order.
const PREVIEW_CHARS = 80;

/** @param {ProjectionNode} node */
function isContainer(node) {
  return node.kind === "object" || node.kind === "array";
}

/** @param {ProjectionNode} node */
function describe(node) {
  if (isContainer(node)) {
    if (node.partial) {
      return node.kind === "object" ? "{…}" : "[…]";
    }
    return node.kind === "object" ? "{}" : "[]";
  }
  return node.kind === "string" ? JSON.stringify(node.value) : String(node.value);
}

/** @param {ProjectionNode} node */
function total(node) {
  const unit = node.kind === "object" ? "key" : "item";
  const prefix = node.partial ? "at least " : "";
  return `${prefix}${node.child_count} ${unit}${node.child_count === 1 ? "" : "s"}`;
}

/** @param {string} value @param {number} budget */
function quotedPreview(value, budget) {
  const unmatchedHighSurrogate = /[\uD800-\uDBFF]$/u;
  let prefix = value.slice(0, budget).replace(unmatchedHighSurrogate, "");
  const complete = JSON.stringify(prefix);
  if (prefix.length === value.length && complete.length <= budget) {
    return { text: complete, complete: true };
  }
  if (budget < 3) {
    return { text: "…", complete: false };
  }
  while (JSON.stringify(`${prefix}…`).length > budget) {
    prefix = prefix.slice(0, -1).replace(unmatchedHighSurrogate, "");
  }
  return { text: JSON.stringify(`${prefix}…`), complete: false };
}

/** @param {ProjectionNode} node @param {number} budget
 * @returns {{text: string, complete: boolean}}
 */
function valuePreview(node, budget) {
  if (!isContainer(node)) {
    if (node.kind === "string") {
      return quotedPreview(String(node.value), budget);
    }
    const text = String(node.value);
    return text.length <= budget
      ? { text, complete: true }
      : { text: `${text.slice(0, Math.max(0, budget - 1))}…`, complete: false };
  }
  if (budget < 2 || ((node.child_count || node.partial) && budget < 3)) {
    return { text: "…", complete: false };
  }
  const [open, close] = node.kind === "object" ? ["{", "}"] : ["[", "]"];
  const children = node.children ?? [];
  /** @type {string[]} */
  const parts = [];
  let remaining = budget - 2;
  let complete = true;
  for (const child of children) {
    const separator = parts.length ? 2 : 0;
    let key = "";
    if (node.kind === "object") {
      const preview = quotedPreview(String(child.segment), Math.max(0, remaining - separator - 3));
      if (!preview.complete) {
        break;
      }
      key = `${preview.text}: `;
    }
    const omission = node.partial || parts.length + 1 < node.child_count ? 3 : 0;
    const available = remaining - separator - key.length - omission;
    if (available < 1) {
      break;
    }
    const preview = valuePreview(child.node, available);
    parts.push(`${key}${preview.text}`);
    remaining -= separator + key.length + preview.text.length;
    if (!preview.complete) {
      complete = false;
      break;
    }
  }
  if (node.partial || parts.length < node.child_count) {
    // Leave room for the omission mark rather than making a partial page look whole.
    while (parts.length && remaining < 3) {
      remaining += (parts.pop()?.length ?? 0) + (parts.length ? 2 : 0);
    }
    parts.push("…");
    complete = false;
  }
  return { text: `${open}${parts.join(", ")}${close}`, complete };
}

/**
 * @param {HTMLElement} host
 * @param {ReadPage} readPage
 * @param {{
 *   mountRecords?: (container: HTMLElement, createRowCopy?: CreateRowCopy) => Promise<{dispose: () => void}>,
 *   openSource?: (position: Position) => void,
 *   onSelect?: (position: Position) => void,
 *   copyRow?: (position: Position, signal: AbortSignal) => Promise<string>,
 *   loadMore?: ReadPage,
 *   partialNotice?: MetabrowserPublicSdk["partialNoticeHtml"],
 * }} [options]
 */
export function mountNodeTable(host, readPage, options = {}) {
  const doc = host.ownerDocument;
  const { copyRow } = options;
  /** @param {HTMLElement} target @param {string} message @param {Position} address */
  function showFailure(target, message, address) {
    const open = options.openSource;
    showStructuredNotice(target, message, open ? () => open(address) : undefined);
  }
  /** @type {Position} */
  let position = { document: 0, path: [], offset: 0 };
  /** @type {number[]} */
  const earlierPages = [];
  /** @type {AbortController | undefined} */
  let pending;
  /** @type {{dispose: () => void} | undefined} */
  let records;

  /** @param {string} title @param {() => void} action */
  function button(title, action) {
    const item = doc.createElement("button");
    item.className = "btn";
    item.type = "button";
    item.textContent = title;
    item.addEventListener("click", action);
    return item;
  }

  /** @param {HTMLElement} text @returns {HTMLSpanElement} */
  function inlineValue(text) {
    const field = doc.createElement("span");
    field.className = "structured-node-cell";
    field.append(text);
    return field;
  }

  /** @param {string} text */
  function literal(text) {
    const label = doc.createElement("span");
    label.className = "structured-node-text";
    label.textContent = text;
    return label;
  }

  /** @param {HTMLTableCellElement} cell @param {number} depth */
  function indent(cell, depth) {
    if (depth) {
      cell.style.paddingInlineStart = `${depth}em`;
    }
  }

  /** @param {HTMLTableSectionElement} body @param {number} depth @param {Node | null} before */
  function controlCell(body, depth, before) {
    const row = doc.createElement("tr");
    const cell = doc.createElement("td");
    cell.colSpan = 2;
    indent(cell, depth);
    row.append(cell);
    body.insertBefore(row, before);
    return { row, cell };
  }

  /**
   * @param {HTMLTableCellElement} cell
   * @param {(() => void) | undefined} previous
   * @param {(() => void) | undefined} next
   * @param {string} context
   */
  function addPaging(cell, previous, next, context) {
    const controls = doc.createElement("div");
    controls.className = "structured-page-controls";
    if (next) {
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
    }
    if (previous) {
      const back = button("Previous page", previous);
      back.setAttribute("aria-label", `Previous page ${context}`);
      controls.append(back);
    }
    cell.append(controls);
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
   */
  function drawChildren(body, children, parent, before, signal) {
    for (const { segment, node } of children) {
      const address = { document: parent.document, path: [...parent.path, segment], offset: 0 };
      const row = doc.createElement("tr");
      const key = doc.createElement("th");
      key.scope = "row";
      const field = inlineValue(literal(segment === "" ? '""' : String(segment)));
      field.append(
        createCopyButton(
          doc,
          typeof segment === "number" ? "Copy index" : "Copy key",
          async () => String(segment),
          signal,
        ),
      );
      key.append(field);
      indent(key, parent.path.length);
      const value = doc.createElement("td");
      row.append(key, value);
      body.insertBefore(row, before);
      if (!isContainer(node) || !node.child_count) {
        const text = inlineValue(literal(describe(node)));
        addValueCopy(text, node, address, signal);
        value.append(text);
        continue;
      }

      // A comment marks the end of this branch without adding a visible table row.
      const end = doc.createComment("");
      body.insertBefore(end, before);
      const initial = node.children ?? [];
      const firstPageSize = Math.min(node.child_count, VALUES_PAGE_SIZE);
      // The projection shares a budget across siblings and can supply just a
      // prefix here. It is useful as a label, but cannot stand in for a page.
      let visible = initial.length >= firstPageSize ? initial.slice(0, firstPageSize) : [];
      let offset = 0;
      let next = visible.length && visible.length < node.child_count ? visible.length : null;
      let expanded = visible.length > 0;
      /** @type {number[]} */
      const previousOffsets = [];
      let loading = false;
      let failure = "";
      /** @type {HTMLTableRowElement | undefined} */
      let controlsRow;
      const subject = typeof segment === "number" ? `item ${segment}` : segment || '""';
      const opener = button("", () => {
        options.onSelect?.(address);
        expanded = !expanded;
        redraw();
        if (expanded && !visible.length && !failure && !loading) {
          void load(0);
        }
      });
      opener.className = "btn structured-branch-toggle disclosure-toggle";
      const moreLabel = doc.createElement("span");
      moreLabel.textContent = MORE_LABEL;
      const chevron = doc.createElement("span");
      chevron.className = "structured-branch-chevron";
      chevron.setAttribute("aria-hidden", "true");
      chevron.innerHTML = doc.defaultView?.MetabrowserIcons?.toggle ?? "";
      const summary = valuePreview(node, PREVIEW_CHARS);
      const count = total(node);
      const preview = doc.createElement("span");
      preview.className = "structured-branch-preview";
      preview.textContent = summary.text;
      preview.setAttribute("data-tip-text", `${summary.text} (${count})`);
      const countLabel = doc.createElement("span");
      countLabel.className = "structured-branch-count";
      countLabel.textContent = `(${count})`;
      opener.replaceChildren(moreLabel, chevron);
      const text = inlineValue(preview);
      text.classList.add("structured-branch-summary");
      text.append(countLabel, opener);
      addValueCopy(text, node, address, signal);
      value.append(text);
      redraw();

      function redraw() {
        opener.setAttribute("aria-expanded", String(expanded));
        opener.setAttribute(
          "aria-label",
          expanded
            ? `Collapse ${subject} (${count})`
            : `${MORE_LABEL} expand ${subject} (${count})`,
        );
        moreLabel.hidden = expanded;
        opener.classList.toggle("expanded", expanded);
        while (row.nextSibling && row.nextSibling !== end) {
          if (row.nextSibling.contains(doc.activeElement)) {
            opener.focus({ preventScroll: true });
          }
          row.nextSibling.remove();
        }
        if (expanded) {
          drawChildren(body, visible, address, end, signal);
        }
        drawControls();
      }

      function drawControls() {
        controlsRow?.remove();
        controlsRow = undefined;
        const previous = previousOffsets.at(-1);
        if (!expanded || (!loading && !failure && previous === undefined && next === null)) {
          return;
        }
        const { row: pagingRow, cell } = controlCell(body, address.path.length, end);
        controlsRow = pagingRow;
        if (failure) {
          showFailure(cell, failure, address);
          if (!visible.length) {
            cell.append(button("Retry", () => void load(offset, "open")));
          }
        } else if (loading) {
          cell.setAttribute("role", "status");
          const delayed = doc.createElement("div");
          delayed.className = "mb-delayed-loading";
          const spinner = doc.createElement("div");
          spinner.className = "spinner spinner-sm";
          spinner.setAttribute("aria-hidden", "true");
          const label = doc.createElement("span");
          label.className = "sr-only";
          label.textContent = "Loading rows";
          delayed.append(spinner);
          cell.append(delayed, label);
        }
        if (!loading) {
          const target = next;
          addPaging(
            cell,
            previous !== undefined ? () => void load(previous, "back") : undefined,
            target !== null ? () => void load(target, "forward") : undefined,
            `in ${subject}`,
          );
        }
      }

      /** @param {number} target @param {"open" | "back" | "forward"} [direction] */
      async function load(target, direction = "open") {
        if (loading || signal.aborted) {
          return;
        }
        if (direction !== "open" || failure) {
          opener.focus();
        }
        loading = true;
        failure = "";
        drawControls();
        let changedPage = false;
        try {
          const page = await readPage({ ...address, offset: target }, signal, 1, VALUES_PAGE_SIZE);
          if (signal.aborted || end.parentNode !== body) {
            return;
          }
          if (page.status !== "ready" || !page.node) {
            failure = structuredFailure(page, "Values");
            return;
          }
          if (direction === "forward") {
            previousOffsets.push(offset);
          } else if (direction === "back") {
            previousOffsets.pop();
          }
          visible = page.children ?? [];
          offset = target;
          next = page.next_offset ?? null;
          changedPage = true;
        } catch (error) {
          failure = structuredFailure(error, "Values");
        } finally {
          loading = false;
          if (!signal.aborted && end.parentNode === body) {
            if (changedPage) {
              redraw();
            } else {
              drawControls();
            }
          }
        }
      }
    }
  }

  /** @param {Page} [loaded] @param {boolean} [focusTable] */
  async function show(loaded, focusTable = false) {
    pending?.abort();
    records?.dispose();
    records = undefined;
    const request = new AbortController();
    pending = request;
    const address = position;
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
            const expanded = await loadMore(
              address,
              request.signal,
              PREVIEW_DEPTH,
              VALUES_PAGE_SIZE,
            );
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
        notice.firstElementChild?.append(button("Open Source", () => open(address)));
      }
      content.append(notice);
    }

    try {
      const page =
        loaded ?? (await readPage(address, request.signal, PREVIEW_DEPTH, VALUES_PAGE_SIZE));
      if (request.signal.aborted) {
        return;
      }
      if (page.record_table && options.mountRecords) {
        content.className = "table-view-mount";
        /** @type {CreateRowCopy | undefined} */
        const createRowCopy =
          page.status === "ready" && copyRow
            ? (label, selected) =>
                createCopyButton(doc, label, (signal) => copyRow(selected, signal), request.signal)
            : undefined;
        const mounted = await options.mountRecords(content, createRowCopy);
        if (request.signal.aborted) {
          mounted.dispose();
        } else {
          records = mounted;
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
          earlierPages.length = 0;
          position = { document: Number(picker.value), path: [], offset: 0 };
          void show();
        });
        controls.append(picker);
      }
      const node = page.node;
      const container = isContainer(node);
      const table = doc.createElement("table");
      table.className = "data-grid structured-node-grid";
      table.tabIndex = -1;
      const header = doc.createElement("tr");
      const hasChildren = container && node.child_count > 0;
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
      if (hasChildren) {
        drawChildren(body, page.children ?? [], address, null, request.signal);
      } else {
        const row = doc.createElement("tr");
        const value = doc.createElement("td");
        const text = inlineValue(
          literal(
            container ? `Empty ${node.kind === "object" ? "mapping" : "sequence"}` : describe(node),
          ),
        );
        addValueCopy(text, node, address, request.signal);
        value.append(text);
        row.append(value);
        body.append(row);
      }
      const previous = earlierPages.at(-1);
      const next = page.next_offset;
      if (previous !== undefined || next != null) {
        const { cell } = controlCell(body, 0, null);
        const notice = doc.createElement("div");
        /** @param {number} target @param {boolean} forward */
        async function turnPage(target, forward) {
          if (paging || loadingMore || request.signal.aborted) {
            return;
          }
          paging = true;
          table.setAttribute("aria-busy", "true");
          notice.replaceChildren();
          let message;
          const nextPosition = { ...address, offset: target };
          try {
            const result = await readPage(
              nextPosition,
              request.signal,
              PREVIEW_DEPTH,
              VALUES_PAGE_SIZE,
            );
            if (request.signal.aborted) {
              return;
            }
            if (result.status === "ready" && result.node) {
              if (forward) {
                earlierPages.push(address.offset);
              } else {
                earlierPages.pop();
              }
              position = nextPosition;
              // Retain focus if it stayed in the table while the read ran.
              void show(result, table.contains(doc.activeElement));
              return;
            }
            message = structuredFailure(result, "Values");
          } catch (error) {
            message = structuredFailure(error, "Values");
          } finally {
            paging = false;
            table.removeAttribute("aria-busy");
          }
          if (!request.signal.aborted) {
            showFailure(notice, message, address);
          }
        }
        cell.append(notice);
        addPaging(
          cell,
          previous !== undefined ? () => void turnPage(previous, false) : undefined,
          next != null ? () => void turnPage(next, true) : undefined,
          "values",
        );
      }
      table.append(head, body);
      content.append(table);
      if (focusTable) {
        table.focus({ preventScroll: true });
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
    dispose() {
      pending?.abort();
      records?.dispose();
    },
  };
}
