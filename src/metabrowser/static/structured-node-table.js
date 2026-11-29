// Render an ordered page of typed nodes. The caller owns the resource identity and
// supplies the page reader so an embedded view can use the same rendering path.
import {
  DEFAULT_MAX_DEPTH,
  MAX_PROJECTION_DEPTH,
  normalize,
  plan,
} from "./structured-expansion.js";
import { createCopyButton } from "./copy-button.js";
import { showStructuredNotice, structuredFailure } from "./structured-page-reader.js";

/** @typedef {string | number} Segment */
/** @typedef {"json" | "yaml"} Format */
/** @typedef {"string" | "number" | "boolean" | "null" | "object" | "array"} NodeKind */
/** @typedef {"key" | "string" | "number" | "boolean" | "null" | "punct" | "summary"} TokenKind */
/** @typedef {[number, number, TokenKind]} PreviewToken A half-open range of Unicode code points and its syntax kind. */
/** @typedef {{kind: NodeKind, child_count: number, partial?: boolean, value?: unknown, children?: Child[], preview?: string, preview_tokens?: PreviewToken[], quoted?: boolean}} ProjectionNode */
/** @typedef {{segment: Segment, node: ProjectionNode}} Child */
/** @typedef {{status: string, format?: Format, diagnostic?: string, mtime_hash?: string, document_count?: number, record_table?: boolean, preview?: boolean, can_load_more?: boolean, node?: ProjectionNode, children?: Child[], next_offset?: number | null, page_limit?: number, copy_text?: string}} Page */
/** @typedef {{document: number, path: Segment[], offset: number}} Position */
/** @typedef {(position: Position, signal: AbortSignal, depth: number, limit?: number) => Promise<Page>} ReadPage */
/** @typedef {(label: string, position: Position) => HTMLButtonElement} CreateRowCopy */

// The first read and the automatic policy share the bounded projection depth.
const PREVIEW_DEPTH = DEFAULT_MAX_DEPTH;
// Begin with a short list; each continuation adds as many siblings as are visible.
// The server separately bounds each request and the initial inline descendants.
const VALUES_PAGE_SIZE = 16;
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
 *   mountRecords?: (container: HTMLElement, createRowCopy?: CreateRowCopy) => Promise<{dispose: () => void}>,
 *   openSource?: (position: Position) => void,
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
  // Read enough siblings to recognize an exactly fitting last page; reserve a More
  // row only after the response says there are additional siblings.
  const initialLimit = policy ? Math.min(VALUES_PAGE_SIZE, policy.maxRows - 1) : VALUES_PAGE_SIZE;
  /** @type {ReadonlySet<string> | undefined} */
  let automaticExpansion;
  /** @type {Set<string>} */
  const renderedBranches = new Set();
  /** @param {HTMLElement} target @param {string} message @param {Position} address */
  function showFailure(target, message, address) {
    const open = options.openSource;
    return showStructuredNotice(target, message, open ? () => open(address) : undefined);
  }
  /** @type {Position} */
  let position = { document: 0, path: [], offset: 0 };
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

  /** @param {HTMLTableCellElement} cell @param {number} depth */
  function indent(cell, depth) {
    if (depth) {
      cell.style.paddingInlineStart = `calc(var(--panel-cell-padding-inline) + ${depth} * var(--tree-indent))`;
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
   *   count: number, next: number | null, pageLimit?: number, depth: number,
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
    const { row, cell } = controlCell(body, address.path.length, before);
    const notice = doc.createElement("div");
    cell.append(notice);
    const more = addPaging(cell, () => void load(), options.context);

    function render() {
      if (!options.visible() || next === null) {
        if (row.contains(doc.activeElement)) {
          options.focus.focus({ preventScroll: true });
        }
        row.remove();
        return;
      }
      if (row.parentNode !== body || row.nextSibling !== before) {
        body.insertBefore(row, before);
      }
      more.setAttribute("aria-disabled", String(loading));
      cell.setAttribute("aria-busy", String(loading));
      if (failure) {
        notice.removeAttribute("role");
        showFailure(notice, failure, address);
      } else if (loading) {
        notice.setAttribute("role", "status");
        const delayed = doc.createElement("div");
        delayed.className = "mb-delayed-loading";
        const spinner = doc.createElement("div");
        spinner.className = "spinner spinner-sm";
        spinner.setAttribute("aria-hidden", "true");
        const label = doc.createElement("span");
        label.className = "sr-only";
        label.textContent = "Loading more rows…";
        delayed.append(spinner);
        notice.replaceChildren(delayed, label);
      } else {
        notice.removeAttribute("role");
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
      let remaining = Math.max(VALUES_PAGE_SIZE, count);
      let bound = pageLimit;
      /** @type {Child[]} */
      const staged = [];
      try {
        while (remaining > 0) {
          const limit = Math.min(remaining, bound);
          const page = await readPage({ ...address, offset: cursor }, signal, options.depth, limit);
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
        options.busy?.(false);
        if (!signal.aborted && options.alive()) {
          render();
        }
      }
    }
    return {
      row,
      load,
      render,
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
      key.append(field);
      indent(key, parent.path.length);
      const value = doc.createElement("td");
      row.append(key, value);
      body.insertBefore(row, before);
      if (!isContainer(node) || !node.child_count) {
        const text = inlineValue(literal(describe(node, format), node.kind));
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
      const visible = initial.length >= firstPageSize ? initial.slice(0, firstPageSize) : [];
      const branchPath = JSON.stringify(address.path);
      // Ancestor redraw discarded this branch's loaded rows and cursor. Restore it
      // collapsed rather than claiming its vanished page is still expanded.
      let expanded =
        !renderedBranches.has(branchPath) &&
        (automaticExpansion ? automaticExpansion.has(branchPath) : visible.length > 0);
      renderedBranches.add(branchPath);
      const subject = typeof segment === "number" ? `item ${segment}` : segment || '""';
      const opener = button("", () => {
        options.onSelect?.(address);
        expanded = !expanded;
        redraw();
        if (expanded && pager.empty && !pager.failed && !pager.pending) {
          void pager.load();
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
      opener.setAttribute("data-tip-text", `${summary} (${count})`);
      const countLabel = doc.createElement("span");
      countLabel.className = "structured-branch-count";
      countLabel.textContent = `(${count})`;
      opener.replaceChildren(preview, countLabel, chevron);
      const text = inlineValue(opener);
      addValueCopy(text, node, address, signal);
      value.append(text);
      const pager = continuation(body, address, end, signal, {
        count: visible.length,
        next: visible.length < node.child_count ? visible.length : null,
        pageLimit,
        depth: 1,
        context: `in ${subject}`,
        focus: opener,
        visible: () => expanded,
        alive: () => end.parentNode === body,
        append(children, limit) {
          visible.push(...children);
          pageLimit = limit;
          if (expanded) {
            drawChildren(body, children, address, pager.row, signal, format, limit);
          }
        },
      });
      redraw();

      function redraw() {
        opener.setAttribute("aria-expanded", String(expanded));
        opener.setAttribute(
          "aria-label",
          `${expanded ? "Collapse" : "Expand"} ${subject}: ${summary} (${count})`,
        );
        opener.classList.toggle("expanded", expanded);
        while (row.nextSibling && row.nextSibling !== end) {
          if (row.nextSibling.contains(doc.activeElement)) {
            opener.focus({ preventScroll: true });
          }
          row.nextSibling.remove();
        }
        if (expanded) {
          drawChildren(body, visible, address, end, signal, format, pageLimit);
        }
        pager.render();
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
          position = { document: Number(picker.value), path: [], offset: 0 };
          void show();
        });
        controls.append(picker);
      }
      const node = page.node;
      if (policy) {
        const children = page.children ?? [];
        const room = policy.maxRows - 1;
        if (children.length + Number(page.next_offset != null) > room) {
          const visible = children.slice(0, room - 1);
          page = { ...page, children: visible, next_offset: address.offset + visible.length };
        }
      }
      if (policy) {
        // The root is already a bounded page. Its header and continuation count too.
        // Nested pages must be complete; partial previews remain useful as summaries.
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
            return {
              children: entries(node.children?.slice(0, count) ?? [], path),
              more: count < node.child_count,
            };
          },
          { children: entries(page.children ?? [], address.path), more: page.next_offset != null },
        ).expanded;
      }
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
        drawChildren(
          body,
          page.children ?? [],
          address,
          null,
          request.signal,
          page.format,
          page.page_limit,
        );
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
        addValueCopy(text, node, address, request.signal);
        value.append(text);
        row.append(value);
        body.append(row);
      }
      if (page.next_offset != null) {
        const pager = continuation(body, address, null, request.signal, {
          count: page.children?.length ?? 0,
          next: page.next_offset,
          pageLimit: page.page_limit,
          depth: initialDepth,
          context: "values",
          focus: table,
          visible: () => true,
          alive: () => body.parentNode === table,
          blocked: () => loadingMore,
          busy(loading) {
            paging = loading;
            table.setAttribute("aria-busy", String(loading));
          },
          append(children, limit) {
            drawChildren(body, children, address, pager.row, request.signal, page.format, limit);
          },
        });
        pager.render();
      }
      table.append(head, body);
      content.append(table);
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
