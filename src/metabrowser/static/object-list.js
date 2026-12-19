// Shared object list host (`mb.objects.mountList`): variable-height windowing, compact
// unwindowed Overview slices, both vertical keyboard contracts (`enter` and `move`),
// section headings, disclosure children, automatic in-place updates preserving scroll,
// focus, disclosures, and unchanged avatar `<img>` nodes, delayed skeletons, and header
// fallback on missing or throwing views.
//
// On-demand ES module (`object-list` bundle in server.py); zero eager startup bytes.
// Pure state helpers (`createVariableWindow`, `createListModel`, `keyStep`) run
// browserlessly in `tests/dom/object-list-session.js`.

/** @type {Readonly<Record<string, number>>} */
export const DEFAULT_ROW_ESTIMATES = Object.freeze({
  "wide-row": 52,
  "wide-row:compact": 34,
  "nav-row": 44,
  card: 120,
});

// Overscan rows mounted above and below the viewport, generalizing pulls-window.js.
export const DEFAULT_OVERSCAN = 6;
// Default quiet period before row skeletons appear; matches --loading-state-delay (50ms)
// unless the document overrides the CSS custom property.
export const DEFAULT_SKELETON_DELAY_MS = 50;
export const DEFAULT_SKELETON_COUNT = 5;

/**
 * Canonical store key for an object reference.
 *
 * @param {{type: string, id: string}} ref
 * @returns {string}
 */
export function objectRefKey(ref) {
  return `${ref.type}\0${ref.id}`;
}

/**
 * Variable-height viewport windowing over string-keyed items (generalizing
 * `builtin_plugins/github/pulls-window.js`). Measured heights persist across updates for
 * retained keys, and focused/current rows stay mounted even when scrolled out of view.
 *
 * @param {{estimate: number, overscan: number}} options
 */
export function createVariableWindow(options) {
  const estimate =
    Number.isFinite(options.estimate) && options.estimate > 0 ? options.estimate : 48;
  const overscan =
    Number.isFinite(options.overscan) && options.overscan >= 0 ? Math.floor(options.overscan) : 4;

  /** @type {string[]} */
  let keys = [];
  /** @type {Map<string, number>} */
  let indices = new Map();
  /** @type {Map<string, number>} */
  const measured = new Map();
  let offsets = [0];
  let dirty = false;

  function positions() {
    if (dirty) {
      offsets = [0];
      for (const key of keys) {
        offsets.push(offsets[offsets.length - 1] + (measured.get(key) ?? estimate));
      }
      dirty = false;
    }
    return offsets;
  }

  /** First item whose bottom lies strictly past *y*. @param {number} y */
  function at(y) {
    const prefix = positions();
    let low = 0;
    let high = keys.length;
    while (low < high) {
      const mid = (low + high) >>> 1;
      if (prefix[mid + 1] <= y) {
        low = mid + 1;
      } else {
        high = mid;
      }
    }
    return low;
  }

  return Object.freeze({
    /** @param {string[]} nextKeys */
    setKeys(nextKeys) {
      keys = nextKeys.slice();
      indices = new Map(keys.map((key, index) => [key, index]));
      for (const key of measured.keys()) {
        if (!indices.has(key)) {
          measured.delete(key);
        }
      }
      dirty = true;
    },
    /** @param {string} key @param {number} height */
    measure(key, height) {
      if (!indices.has(key) || !Number.isFinite(height) || height <= 0) {
        return false;
      }
      const previous = measured.get(key) ?? estimate;
      if (Math.abs(previous - height) < 0.5) {
        return false;
      }
      measured.set(key, height);
      dirty = true;
      return true;
    },
    /** @param {string} key */
    offset(key) {
      const index = indices.get(key);
      return index === undefined ? null : positions()[index];
    },
    /** @param {string} key */
    indexOf(key) {
      const index = indices.get(key);
      return index === undefined ? -1 : index;
    },
    totalHeight() {
      const prefix = positions();
      return prefix[prefix.length - 1] ?? 0;
    },
    /**
     * Compute mounted row slices and spacer gaps for viewport `[top, bottom]`.
     *
     * @param {number} top
     * @param {number} bottom
     * @param {(string | null | undefined)[]} [protectedKeys]
     * @returns {Array<
     *   | {kind: "row", key: string, index: number}
     *   | {kind: "gap", start: number, end: number, height: number}
     * >}
     */
    range(top, bottom, protectedKeys = []) {
      const prefix = positions();
      const start = Math.max(0, at(top) - overscan);
      const end = Math.min(keys.length, at(bottom) + overscan + 1);
      /** @type {Set<number>} */
      const wanted = new Set();
      for (let index = start; index < end; index += 1) {
        wanted.add(index);
      }
      for (const key of protectedKeys) {
        if (typeof key === "string") {
          const index = indices.get(key);
          if (index !== undefined) {
            wanted.add(index);
          }
        }
      }
      const order = [...wanted].sort((left, right) => left - right);
      /** @type {Array<{kind: "row", key: string, index: number} | {kind: "gap", start: number, end: number, height: number}>} */
      const result = [];
      let previous = 0;
      for (const index of order) {
        if (index > previous) {
          result.push({
            kind: "gap",
            start: previous,
            end: index,
            height: prefix[index] - prefix[previous],
          });
        }
        result.push({ kind: "row", key: keys[index], index });
        previous = index + 1;
      }
      if (previous < keys.length) {
        result.push({
          kind: "gap",
          start: previous,
          end: keys.length,
          height: prefix[keys.length] - prefix[previous],
        });
      }
      return result;
    },
  });
}

/**
 * Normalize a `sectionOf` return value into `{id, label, collapsible}` or `null`.
 *
 * @param {string | {id: string, label: string, collapsible?: boolean} | null | undefined} value
 * @returns {{id: string, label: string, collapsible: boolean} | null}
 */
function normalizeSection(value) {
  if (value === null || value === undefined || value === "") {
    return null;
  }
  if (typeof value === "string") {
    return { id: value, label: value, collapsible: false };
  }
  if (typeof value === "object" && typeof value.id === "string" && value.id.length > 0) {
    return {
      id: value.id,
      label: typeof value.label === "string" ? value.label : value.id,
      collapsible: value.collapsible === true,
    };
  }
  return null;
}

/**
 * Pure list interaction model: sections, disclosure state, roving focus, and keyboard
 * transitions for both `activation: "enter"` (pane lists) and `activation: "move"`
 * (navigation panels). Runs identically in Node and browsers.
 *
 * @param {{
 *   activation?: "enter" | "move",
 *   sectionOf?: ((object: MetabrowserObjectRecord, index: number) => string | {id: string, label: string, collapsible?: boolean} | null | undefined) | null,
 *   canExpand?: ((object: MetabrowserObjectRecord) => boolean) | null,
 *   limit?: number | null,
 * }} [options]
 */
export function createListModel(options = {}) {
  const activation = options.activation === "move" ? "move" : "enter";
  const sectionOf = typeof options.sectionOf === "function" ? options.sectionOf : null;
  const canExpand = typeof options.canExpand === "function" ? options.canExpand : null;
  const limit =
    typeof options.limit === "number" && Number.isFinite(options.limit) && options.limit >= 0
      ? Math.floor(options.limit)
      : null;

  /** @type {MetabrowserObjectRecord[]} */
  let objects = [];
  /** @type {string[]} */
  let rowKeys = [];
  /** @type {Map<string, number>} */
  let keyToIndex = new Map();
  /** @type {string | null} */
  let focusedKey = null;
  /** @type {string | null} */
  let currentKey = null;
  /** @type {Set<string>} */
  const expanded = new Set();
  /** @type {Set<string>} */
  const closedSections = new Set();

  /**
   * Build contiguous section groups and visible entries.
   *
   * @returns {Array<
   *   | {kind: "section", key: string, sectionId: string, label: string, collapsible: boolean, collapsed: boolean, count: number}
   *   | {kind: "row", key: string, object: MetabrowserObjectRecord, index: number, sectionId: string | null}
   * >}
   */
  function entries() {
    /** @type {Array<{kind: "section", key: string, sectionId: string, label: string, collapsible: boolean, collapsed: boolean, count: number} | {kind: "row", key: string, object: MetabrowserObjectRecord, index: number, sectionId: string | null}>} */
    const out = [];
    /** @type {string | null} */
    let activeSectionId = null;
    /** @type {{kind: "section", key: string, sectionId: string, label: string, collapsible: boolean, collapsed: boolean, count: number} | null} */
    let activeHeader = null;

    for (let index = 0; index < objects.length; index += 1) {
      const object = objects[index];
      const section = sectionOf ? normalizeSection(sectionOf(object, index)) : null;
      const sectionId = section ? section.id : null;
      if (section && sectionId !== activeSectionId) {
        activeSectionId = sectionId;
        activeHeader = {
          kind: "section",
          key: `section\0${section.id}\0${index}`,
          sectionId: section.id,
          label: section.label,
          collapsible: section.collapsible,
          collapsed: section.collapsible && closedSections.has(section.id),
          count: 0,
        };
        out.push(activeHeader);
      } else if (!section) {
        activeSectionId = null;
        activeHeader = null;
      }
      if (activeHeader) {
        activeHeader.count += 1;
        if (activeHeader.collapsed) {
          continue;
        }
      }
      out.push({
        kind: "row",
        key: objectRefKey(object),
        object,
        index,
        sectionId,
      });
    }
    return out;
  }

  /** @returns {Array<{kind: "row", key: string, object: MetabrowserObjectRecord, index: number, sectionId: string | null}>} */
  function visibleRows() {
    return /** @type {Array<{kind: "row", key: string, object: MetabrowserObjectRecord, index: number, sectionId: string | null}>} */ (
      entries().filter((entry) => entry.kind === "row")
    );
  }

  function reconcileFocus() {
    const visible = visibleRows();
    if (visible.length === 0) {
      focusedKey = null;
      return;
    }
    if (focusedKey !== null && visible.some((row) => row.key === focusedKey)) {
      return;
    }
    if (currentKey !== null && visible.some((row) => row.key === currentKey)) {
      focusedKey = currentKey;
      return;
    }
    focusedKey = visible[0].key;
  }

  /** @param {readonly MetabrowserObjectRecord[]} nextObjects */
  function setObjects(nextObjects) {
    const sliced = limit !== null ? nextObjects.slice(0, limit) : nextObjects.slice();
    objects = sliced;
    rowKeys = objects.map((item) => objectRefKey(item));
    keyToIndex = new Map(rowKeys.map((key, index) => [key, index]));
    for (const key of expanded) {
      if (!keyToIndex.has(key)) {
        expanded.delete(key);
      }
    }
    reconcileFocus();
  }

  /** @param {string | null} key */
  function setCurrent(key) {
    currentKey = key;
    if (focusedKey === null && key !== null && keyToIndex.has(key)) {
      focusedKey = key;
    }
  }

  /** @param {string | null} key */
  function setFocus(key) {
    if (key !== null && keyToIndex.has(key)) {
      focusedKey = key;
      return true;
    }
    return false;
  }

  /** @param {string} key @param {boolean} [open] */
  function setExpanded(key, open) {
    if (!keyToIndex.has(key)) {
      return false;
    }
    const next = open === undefined ? !expanded.has(key) : Boolean(open);
    if (next) {
      expanded.add(key);
    } else {
      expanded.delete(key);
    }
    return next;
  }

  /** @param {string} sectionId @param {boolean} [collapsed] */
  function setSectionCollapsed(sectionId, collapsed) {
    const next = collapsed === undefined ? !closedSections.has(sectionId) : Boolean(collapsed);
    if (next) {
      closedSections.add(sectionId);
    } else {
      closedSections.delete(sectionId);
    }
    reconcileFocus();
    return next;
  }

  /**
   * Move roving focus by delta (`-1`, `+1`, or jump to `"first"` / `"last"`).
   *
   * @param {number | "first" | "last"} target
   * @returns {{
   *   moved: boolean,
   *   key: string | null,
   *   object: MetabrowserObjectRecord | null,
   *   activate: boolean,
   * }}
   */
  function moveFocus(target) {
    const visible = visibleRows();
    if (visible.length === 0) {
      return { moved: false, key: null, object: null, activate: false };
    }
    const currentIndex =
      focusedKey === null ? -1 : visible.findIndex((row) => row.key === focusedKey);
    let nextIndex = 0;
    if (target === "first") {
      nextIndex = 0;
    } else if (target === "last") {
      nextIndex = visible.length - 1;
    } else if (currentIndex === -1) {
      nextIndex = target >= 0 ? 0 : visible.length - 1;
    } else {
      nextIndex = Math.max(0, Math.min(visible.length - 1, currentIndex + target));
    }
    const chosen = visible[nextIndex];
    const moved = chosen.key !== focusedKey;
    focusedKey = chosen.key;
    if (activation === "move") {
      currentKey = chosen.key;
    }
    return {
      moved,
      key: chosen.key,
      object: chosen.object,
      activate: activation === "move" && moved,
    };
  }

  /**
   * Pure keyboard reducer for one vertical list.
   *
   * @param {string} key
   * @returns {{
   *   handled: boolean,
   *   action: "none" | "focus" | "activate" | "expand" | "collapse",
   *   key: string | null,
   *   object: MetabrowserObjectRecord | null,
   * }}
   */
  function keyStep(key) {
    const visible = visibleRows();
    if (visible.length === 0) {
      return { handled: false, action: "none", key: null, object: null };
    }
    if (key === "ArrowDown" || key === "j") {
      const result = moveFocus(1);
      return {
        handled: true,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    if (key === "ArrowUp" || key === "k") {
      const result = moveFocus(-1);
      return {
        handled: true,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    if (key === "Home") {
      const result = moveFocus("first");
      return {
        handled: true,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    if (key === "End") {
      const result = moveFocus("last");
      return {
        handled: true,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    const active = visible.find((row) => row.key === focusedKey) ?? visible[0];
    if (key === "Enter") {
      currentKey = active.key;
      return { handled: true, action: "activate", key: active.key, object: active.object };
    }
    if (key === "ArrowRight" && canExpand && canExpand(active.object)) {
      if (!expanded.has(active.key)) {
        expanded.add(active.key);
        return { handled: true, action: "expand", key: active.key, object: active.object };
      }
      return { handled: true, action: "none", key: active.key, object: active.object };
    }
    if (key === "ArrowLeft" && canExpand && canExpand(active.object)) {
      if (expanded.has(active.key)) {
        expanded.delete(active.key);
        return { handled: true, action: "collapse", key: active.key, object: active.object };
      }
      return { handled: true, action: "none", key: active.key, object: active.object };
    }
    return { handled: false, action: "none", key: null, object: null };
  }

  return Object.freeze({
    activation,
    entries,
    visibleRows,
    setObjects,
    setCurrent,
    setFocus,
    setExpanded,
    setSectionCollapsed,
    moveFocus,
    keyStep,
    isExpanded: (/** @type {string} */ key) => expanded.has(key),
    state() {
      return Object.freeze({
        focused: focusedKey,
        current: currentKey,
        expanded: [...expanded].sort(),
        closedSections: [...closedSections].sort(),
        count: objects.length,
      });
    },
  });
}

/**
 * Pure default header fallback description used when a type has no registered view for the
 * requested shape, or when a registered `describe`/`paint` throws.
 *
 * @param {MetabrowserObjectRecord} object
 * @returns {{type: string, title: string, actorName: string, updatedAt: string | null}}
 */
export function describeHeaderFallback(object) {
  const actor = object.actor;
  const actorName =
    actor && typeof actor === "object" ? String(actor.name || actor.login || "") : "";
  return {
    type: object.type,
    title: object.title || object.id,
    actorName,
    updatedAt: object.updated_at ?? null,
  };
}

/**
 * Paint the header fallback inside host-owned slots, patching nodes in place on `update`.
 *
 * @param {MetabrowserObjectRowFrame} frame
 * @param {{type: string, title: string, actorName: string, updatedAt: string | null}} initial
 */
export function paintHeaderFallback(frame, initial) {
  const doc = frame.element.ownerDocument;
  const titleEl = doc.createElement("span");
  titleEl.className = "mb-object-fallback-title";
  const typeEl = doc.createElement("span");
  typeEl.className = "mb-object-fallback-type";
  const actorEl = doc.createElement("span");
  actorEl.className = "mb-object-fallback-actor";
  const ageEl = doc.createElement("span");
  ageEl.className = "mb-object-fallback-age";

  frame.slots.lead.replaceChildren(typeEl);
  frame.slots.title.replaceChildren(titleEl);
  frame.slots.meta.replaceChildren(actorEl);
  frame.slots.trail.replaceChildren(ageEl);

  /** @param {{type: string, title: string, actorName: string, updatedAt: string | null}} desc */
  function apply(desc) {
    typeEl.textContent = desc.type;
    titleEl.textContent = desc.title;
    actorEl.textContent = desc.actorName;
    ageEl.textContent = desc.updatedAt ?? "";
  }

  apply(initial);
  return {
    update: apply,
    dispose() {},
  };
}

/**
 * Read `--loading-state-delay` in milliseconds when available on the document, falling back
 * to `DEFAULT_SKELETON_DELAY_MS`.
 *
 * @param {HTMLElement} element
 * @returns {number}
 */
function readSkeletonDelayMs(element) {
  const view = element.ownerDocument?.defaultView;
  if (!view || typeof view.getComputedStyle !== "function") {
    return DEFAULT_SKELETON_DELAY_MS;
  }
  const raw = view.getComputedStyle(element).getPropertyValue("--loading-state-delay").trim();
  if (!raw) {
    return DEFAULT_SKELETON_DELAY_MS;
  }
  if (raw.endsWith("ms")) {
    const parsed = Number.parseFloat(raw.slice(0, -2));
    return Number.isFinite(parsed) && parsed >= 0 ? parsed : DEFAULT_SKELETON_DELAY_MS;
  }
  if (raw.endsWith("s")) {
    const parsed = Number.parseFloat(raw.slice(0, -1));
    return Number.isFinite(parsed) && parsed >= 0 ? parsed * 1000 : DEFAULT_SKELETON_DELAY_MS;
  }
  return DEFAULT_SKELETON_DELAY_MS;
}

/**
 * Mount a shared object list into *container*.
 *
 * Host owns: `<a href>` frame, ARIA roles, roving `tabindex`, keyboard contracts,
 * variable-height windowing (or unwindowed compact Overview slice), section headings,
 * disclosure toggles, delayed skeletons, automatic in-place updates preserving focus,
 * disclosures, scroll anchor (`preserveScrollAnchor` / `anchoredScrollTop`), and unchanged
 * avatar `<img>` nodes, and header fallback on missing or throwing views.
 *
 * @param {HTMLElement} container
 * @param {MetabrowserObjectListOptions} options
 * @returns {MetabrowserObjectListHandle}
 */
export function mountList(container, options) {
  const doc = container.ownerDocument;
  const shape = options.shape ?? "wide-row";
  const density = options.density === "compact" ? "compact" : "default";
  const windowed = options.windowed !== false && density !== "compact";
  const activation = options.activation === "move" ? "move" : "enter";
  const limit =
    typeof options.limit === "number" && Number.isFinite(options.limit) && options.limit >= 0
      ? Math.floor(options.limit)
      : null;
  const estimateKey = density === "compact" ? `${shape}:compact` : shape;
  const rowEstimate =
    typeof options.rowEstimate === "number" && options.rowEstimate > 0
      ? options.rowEstimate
      : (DEFAULT_ROW_ESTIMATES[estimateKey] ?? DEFAULT_ROW_ESTIMATES["wide-row"]);
  const overscan =
    typeof options.overscan === "number" && options.overscan >= 0
      ? options.overscan
      : DEFAULT_OVERSCAN;
  const scrollRoot = options.scrollRoot ?? (windowed ? container : null);
  const store = options.store ?? window.metabrowser?.objects;
  const canExpand = typeof options.canExpand === "function" ? options.canExpand : null;
  const renderChildren =
    typeof options.renderChildren === "function" ? options.renderChildren : null;
  const onActivate = typeof options.onActivate === "function" ? options.onActivate : null;
  const onFocusChange = typeof options.onFocusChange === "function" ? options.onFocusChange : null;

  const model = createListModel({
    activation,
    sectionOf: options.sectionOf ?? null,
    canExpand,
    limit,
  });
  const virtualWindow = windowed ? createVariableWindow({ estimate: rowEstimate, overscan }) : null;

  const root = doc.createElement("div");
  root.className = [
    "mb-object-list",
    `mb-object-list--${shape}`,
    density === "compact" ? "mb-object-list--compact" : "",
    windowed ? "mb-object-list--windowed" : "mb-object-list--unwindowed",
  ]
    .filter(Boolean)
    .join(" ");
  root.setAttribute("role", canExpand ? "tree" : "list");
  if (options.ariaLabel) {
    root.setAttribute("aria-label", options.ariaLabel);
  }
  container.replaceChildren(root);

  const collection = options.collection;
  /** @type {Set<string>} */
  const reportedErrors = new Set();

  /**
   * @typedef {{
   *   key: string,
   *   type: string,
   *   item: HTMLElement,
   *   link: HTMLAnchorElement,
   *   slots: Readonly<{lead: HTMLElement, title: HTMLElement, meta: HTMLElement, trail: HTMLElement}>,
   *   toggle: HTMLButtonElement | null,
   *   childrenHost: HTMLElement | null,
   *   childrenDispose: (() => void) | null,
   *   childrenMounted: boolean,
   *   viewHandle: {update(desc: unknown): void, dispose(): void},
   *   fallback: boolean,
   *   unsubscribeObject: (() => void) | null,
   * }} MountedRowRecord
   */

  /**
   * Mounted row records keyed by objectRefKey so live updates patch in place instead of
   * tearing down DOM nodes, preserving focus, disclosures, and avatar `<img>` identity.
   *
   * @type {Map<string, MountedRowRecord>}
   */
  const mountedRows = new Map();
  /** @type {Map<string, HTMLElement>} */
  const mountedSections = new Map();

  let disposed = false;
  let skeletonShown = false;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let skeletonTimer = null;
  let currentRefKey = options.current ? objectRefKey(options.current) : null;
  if (currentRefKey !== null) {
    model.setCurrent(currentRefKey);
  }

  /** @param {string} type @param {unknown} error */
  function reportViewFailure(type, error) {
    const pairKey = `${type}\0${shape}`;
    if (!reportedErrors.has(pairKey)) {
      reportedErrors.add(pairKey);
      console.error(`metabrowser object view failed for ${type} (${shape}); using fallback`, error);
    }
  }

  /** @param {MetabrowserObjectRecord} object @param {number} position */
  function buildViewContext(object, position) {
    return Object.freeze({
      shape,
      density,
      position,
      current: objectRefKey(object) === currentRefKey,
      expanded: model.isExpanded(objectRefKey(object)),
      state: options.state ?? null,
    });
  }

  /**
   * Create one mounted row frame for *object*.
   *
   * @param {MetabrowserObjectRecord} object
   * @param {number} position
   * @returns {MountedRowRecord}
   */
  function createRowRecord(object, position) {
    const key = objectRefKey(object);
    const item = doc.createElement("div");
    item.className = [
      "mb-object-item",
      `mb-object-item--${shape}`,
      density === "compact" ? "mb-object-item--compact" : "",
    ]
      .filter(Boolean)
      .join(" ");
    item.dataset.objectKey = key;
    item.dataset.objectType = object.type;
    item.dataset.objectId = object.id;
    item.setAttribute("role", canExpand ? "treeitem" : "listitem");

    const rowLine = doc.createElement("div");
    rowLine.className = "mb-object-row-line";

    /** @type {HTMLButtonElement | null} */
    let toggle = null;
    if (canExpand) {
      toggle = doc.createElement("button");
      toggle.type = "button";
      toggle.className = "mb-object-disclosure disclosure-toggle";
      toggle.setAttribute("tabindex", "-1");
      toggle.setAttribute("aria-label", `Toggle details for ${object.title || object.id}`);
      toggle.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        if (canExpand(object)) {
          model.setExpanded(key);
          syncMounted();
        }
      });
      rowLine.appendChild(toggle);
    }

    const link = doc.createElement("a");
    link.className = [
      "mb-object-row",
      `mb-object-row--${shape}`,
      density === "compact" ? "mb-object-row--compact" : "",
    ]
      .filter(Boolean)
      .join(" ");
    link.href = object.href || "#";
    link.setAttribute("tabindex", "-1");
    link.dataset.objectKey = key;

    const lead = doc.createElement("span");
    lead.className = "mb-object-slot mb-object-slot-lead";
    const title = doc.createElement("span");
    title.className = "mb-object-slot mb-object-slot-title";
    const meta = doc.createElement("span");
    meta.className = "mb-object-slot mb-object-slot-meta";
    const trail = doc.createElement("span");
    trail.className = "mb-object-slot mb-object-slot-trail";
    link.append(lead, title, meta, trail);
    rowLine.appendChild(link);
    item.appendChild(rowLine);

    /** @type {HTMLElement | null} */
    let childrenHost = null;
    if (canExpand) {
      childrenHost = doc.createElement("div");
      childrenHost.className = "mb-object-children";
      childrenHost.setAttribute("role", "group");
      childrenHost.hidden = true;
      item.appendChild(childrenHost);
    }

    /** @type {MetabrowserObjectRowFrame} */
    const frame = Object.freeze({
      element: link,
      item,
      shape,
      density,
      slots: Object.freeze({ lead, title, meta, trail }),
    });

    link.addEventListener("click", (event) => {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      model.setFocus(key);
      currentRefKey = key;
      model.setCurrent(key);
      syncRowMarks();
      if (onActivate) {
        event.preventDefault();
        const latest = store?.get(object) ?? object;
        void onActivate(latest, { replace: false, event });
      }
    });

    link.addEventListener("focus", () => {
      if (model.setFocus(key)) {
        syncRowMarks();
        onFocusChange?.(store?.get(object) ?? object);
      }
    });

    const view = store?.getView(object.type, shape) ?? null;
    let fallback = false;
    /** @type {{update(desc: unknown): void, dispose(): void}} */
    let viewHandle;
    if (view) {
      try {
        const desc = view.describe(object, buildViewContext(object, position));
        const painted = view.paint(frame, desc);
        viewHandle = {
          update: typeof painted?.update === "function" ? painted.update : () => {},
          dispose: typeof painted?.dispose === "function" ? painted.dispose : () => {},
        };
      } catch (error) {
        reportViewFailure(object.type, error);
        fallback = true;
        viewHandle = paintHeaderFallback(frame, describeHeaderFallback(object));
      }
    } else {
      fallback = true;
      viewHandle = paintHeaderFallback(frame, describeHeaderFallback(object));
    }

    const unsubscribeObject = store
      ? store.subscribe(object, (updated) => {
          if (disposed || !updated) {
            return;
          }
          const rec = mountedRows.get(key);
          if (rec) {
            patchRowRecord(rec, updated, position);
          }
        })
      : null;

    const record = {
      key,
      type: object.type,
      item,
      link,
      slots: frame.slots,
      toggle,
      childrenHost,
      childrenDispose: /** @type {(() => void) | null} */ (null),
      childrenMounted: false,
      viewHandle,
      fallback,
      unsubscribeObject,
    };
    return record;
  }

  /**
   * Patch an already-mounted row in place so focus, open disclosures, and unchanged avatar
   * `<img>` nodes stay intact.
   *
   * @param {MountedRowRecord} record
   * @param {MetabrowserObjectRecord} object
   * @param {number} position
   */
  function patchRowRecord(record, object, position) {
    if (object.href && record.link.getAttribute("href") !== object.href) {
      record.link.setAttribute("href", object.href);
    }
    const view = !record.fallback ? (store?.getView(object.type, shape) ?? null) : null;
    if (view) {
      try {
        const desc = view.describe(object, buildViewContext(object, position));
        record.viewHandle.update(desc);
      } catch (error) {
        reportViewFailure(object.type, error);
        record.viewHandle.dispose();
        record.fallback = true;
        const frame = Object.freeze({
          element: record.link,
          item: record.item,
          shape,
          density,
          slots: record.slots,
        });
        record.viewHandle = paintHeaderFallback(frame, describeHeaderFallback(object));
      }
    } else {
      record.viewHandle.update(describeHeaderFallback(object));
    }

    if (canExpand && record.toggle && record.childrenHost) {
      const expandable = canExpand(object);
      const isOpen = expandable && model.isExpanded(record.key);
      record.toggle.hidden = !expandable;
      record.toggle.setAttribute("aria-expanded", String(isOpen));
      record.item.setAttribute("aria-expanded", String(isOpen));
      record.childrenHost.hidden = !isOpen;
      if (isOpen && !record.childrenMounted && renderChildren) {
        record.childrenMounted = true;
        const maybeDispose = renderChildren(record.childrenHost, object);
        record.childrenDispose = typeof maybeDispose === "function" ? maybeDispose : null;
      } else if (!isOpen && record.childrenMounted) {
        record.childrenDispose?.();
        record.childrenDispose = null;
        record.childrenHost.replaceChildren();
        record.childrenMounted = false;
      }
    }
  }

  /** @param {MountedRowRecord} record */
  function disposeRowRecord(record) {
    record.unsubscribeObject?.();
    record.childrenDispose?.();
    try {
      record.viewHandle.dispose();
    } catch {
      // Never let one disposed row block tearing down siblings.
    }
    record.item.remove();
  }

  function syncRowMarks() {
    const state = model.state();
    for (const [key, record] of mountedRows.entries()) {
      const isFocused = key === state.focused;
      const isCurrent = key === state.current;
      record.link.setAttribute("tabindex", isFocused ? "0" : "-1");
      if (isCurrent) {
        record.link.setAttribute("aria-current", "page");
        record.link.classList.add("current");
        record.item.classList.add("current");
      } else {
        record.link.removeAttribute("aria-current");
        record.link.classList.remove("current");
        record.item.classList.remove("current");
      }
    }
  }

  /**
   * @param {string} key
   * @param {string} sectionId
   * @param {string} label
   * @param {boolean} collapsible
   * @param {boolean} collapsed
   */
  function getOrCreateSection(key, sectionId, label, collapsible, collapsed) {
    let heading = mountedSections.get(key);
    if (!heading) {
      heading = doc.createElement("div");
      heading.className = "mb-object-section-heading";
      heading.setAttribute("role", "presentation");
      heading.dataset.sectionId = sectionId;
      if (collapsible) {
        const button = doc.createElement("button");
        button.type = "button";
        button.className = "mb-object-section-toggle disclosure-toggle";
        button.addEventListener("click", () => {
          model.setSectionCollapsed(sectionId);
          syncMounted();
        });
        heading.appendChild(button);
      }
      mountedSections.set(key, heading);
    }
    if (collapsible) {
      const button = heading.firstElementChild;
      if (button) {
        button.textContent = label;
        button.setAttribute("aria-expanded", String(!collapsed));
      }
    } else {
      heading.textContent = label;
    }
    return heading;
  }

  function renderSkeletons() {
    const frag = doc.createDocumentFragment();
    const count = limit !== null ? Math.min(limit, DEFAULT_SKELETON_COUNT) : DEFAULT_SKELETON_COUNT;
    for (let index = 0; index < count; index += 1) {
      const skel = doc.createElement("div");
      skel.className = `mb-object-row-skeleton mb-object-row-skeleton--${shape}`;
      skel.setAttribute("aria-hidden", "true");
      frag.appendChild(skel);
    }
    root.replaceChildren(frag);
  }

  function clearSkeletonTimer() {
    if (skeletonTimer !== null) {
      clearTimeout(skeletonTimer);
      skeletonTimer = null;
    }
  }

  /**
   * Read the topmost currently visible mounted row inside *scrollRoot* so live arrivals
   * preserve the reader's scroll position automatically (`preserveScrollAnchor`).
   */
  function readScrollAnchor() {
    if (!scrollRoot || scrollRoot.scrollTop <= 0) {
      return null;
    }
    if (typeof scrollRoot.getBoundingClientRect !== "function") {
      return null;
    }
    const rootTop = scrollRoot.getBoundingClientRect().top;
    for (const record of mountedRows.values()) {
      if (!record.item.isConnected || typeof record.item.getBoundingClientRect !== "function") {
        continue;
      }
      const rect = record.item.getBoundingClientRect();
      if (rect.bottom > rootTop) {
        const anchorKey = record.key;
        return {
          element: record.item,
          resolve: () => mountedRows.get(anchorKey)?.item ?? null,
        };
      }
    }
    return null;
  }

  function readViewportBounds() {
    if (!scrollRoot) {
      return { top: 0, bottom: 800 };
    }
    const top = Math.max(0, scrollRoot.scrollTop || 0);
    const height = scrollRoot.clientHeight > 0 ? scrollRoot.clientHeight : 600;
    return { top, bottom: top + height };
  }

  /**
   * Reconcile mounted DOM rows against the current collection snapshot, preserving focus,
   * open disclosures, avatar `<img>` nodes, and scroll position automatically.
   */
  function syncMounted() {
    if (disposed) {
      return;
    }
    const rawRows = collection.rows();
    const resolved = rawRows.map((row) => store?.get(row) ?? row);
    const freshness = collection.freshness();

    // Capture virtual anchor before changing keys when scrolled down in a windowed list.
    let virtualAnchorKey = /** @type {string | null} */ (null);
    let virtualAnchorOffset = 0;
    if (virtualWindow && scrollRoot && scrollRoot.scrollTop > 0) {
      const prevEntries = model.entries();
      for (const entry of prevEntries) {
        if (entry.kind === "row") {
          const off = virtualWindow.offset(entry.key);
          if (off !== null && off >= scrollRoot.scrollTop) {
            virtualAnchorKey = entry.key;
            virtualAnchorOffset = scrollRoot.scrollTop - off;
            break;
          }
        }
      }
    }

    const mutate = () => {
      model.setObjects(resolved);
      const listEntries = model.entries();

      if (resolved.length === 0) {
        for (const record of mountedRows.values()) {
          disposeRowRecord(record);
        }
        mountedRows.clear();
        mountedSections.clear();
        if (freshness === "pending") {
          if (skeletonShown) {
            renderSkeletons();
          } else if (skeletonTimer === null) {
            const delay = readSkeletonDelayMs(root);
            skeletonTimer = setTimeout(() => {
              skeletonTimer = null;
              if (
                !disposed &&
                collection.rows().length === 0 &&
                collection.freshness() === "pending"
              ) {
                skeletonShown = true;
                renderSkeletons();
              }
            }, delay);
          }
          return;
        }
        clearSkeletonTimer();
        skeletonShown = false;
        if (typeof options.renderEmpty === "function") {
          root.replaceChildren();
          options.renderEmpty(root, freshness);
        } else {
          const empty = doc.createElement("div");
          empty.className = "mb-object-empty";
          empty.textContent = options.emptyText ?? "";
          root.replaceChildren(empty);
        }
        return;
      }

      clearSkeletonTimer();
      skeletonShown = false;

      /** @type {Set<string>} */
      const wantedRows = new Set();
      /** @type {Set<string>} */
      const wantedSections = new Set();
      /** @type {Node[]} */
      const orderedNodes = [];

      if (virtualWindow) {
        const entryKeys = listEntries.map((entry) => entry.key);
        const entryByKey = new Map(listEntries.map((entry) => [entry.key, entry]));
        virtualWindow.setKeys(entryKeys);
        const state = model.state();
        const bounds = readViewportBounds();
        const slices = virtualWindow.range(bounds.top, bounds.bottom, [
          state.focused,
          state.current,
        ]);
        for (const slice of slices) {
          if (slice.kind === "gap") {
            const spacer = doc.createElement("div");
            spacer.className = "mb-object-spacer";
            spacer.setAttribute("role", "presentation");
            spacer.setAttribute("aria-hidden", "true");
            spacer.style.height = `${Math.max(0, Math.round(slice.height))}px`;
            orderedNodes.push(spacer);
            continue;
          }
          const entry = entryByKey.get(slice.key);
          if (!entry) {
            continue;
          }
          if (entry.kind === "section") {
            wantedSections.add(entry.key);
            orderedNodes.push(
              getOrCreateSection(
                entry.key,
                entry.sectionId,
                entry.label,
                entry.collapsible,
                entry.collapsed,
              ),
            );
            continue;
          }
          wantedRows.add(entry.key);
          let record = mountedRows.get(entry.key);
          if (!record) {
            record = createRowRecord(entry.object, entry.index);
            mountedRows.set(entry.key, record);
          } else {
            patchRowRecord(record, entry.object, entry.index);
          }
          orderedNodes.push(record.item);
        }
      } else {
        for (const entry of listEntries) {
          if (entry.kind === "section") {
            wantedSections.add(entry.key);
            orderedNodes.push(
              getOrCreateSection(
                entry.key,
                entry.sectionId,
                entry.label,
                entry.collapsible,
                entry.collapsed,
              ),
            );
            continue;
          }
          wantedRows.add(entry.key);
          let record = mountedRows.get(entry.key);
          if (!record) {
            record = createRowRecord(entry.object, entry.index);
            mountedRows.set(entry.key, record);
          } else {
            patchRowRecord(record, entry.object, entry.index);
          }
          orderedNodes.push(record.item);
        }
      }

      // Dispose unmounted rows and stale section headings before patching child order.
      for (const [key, record] of mountedRows.entries()) {
        if (!wantedRows.has(key)) {
          disposeRowRecord(record);
          mountedRows.delete(key);
        }
      }
      for (const [key, heading] of mountedSections.entries()) {
        if (!wantedSections.has(key)) {
          heading.remove();
          mountedSections.delete(key);
        }
      }

      // Reconcile DOM children in place in O(n) so surviving row nodes never detach (keeping
      // focus and unchanged avatar `<img>` elements intact!).
      const orderedSet = new Set(orderedNodes);
      let cursor = root.firstChild;
      for (const desired of orderedNodes) {
        while (cursor !== null && cursor !== desired && !orderedSet.has(cursor)) {
          const next = cursor.nextSibling;
          root.removeChild(cursor);
          cursor = next;
        }
        if (cursor === desired) {
          cursor = cursor.nextSibling;
        } else {
          root.insertBefore(desired, cursor);
        }
      }
      while (cursor !== null) {
        const next = cursor.nextSibling;
        root.removeChild(cursor);
        cursor = next;
      }

      syncRowMarks();

      // Measure mounted rows in windowed mode and adjust virtual scroll anchor cleanly.
      if (virtualWindow) {
        for (const [key, record] of mountedRows.entries()) {
          const height = record.item.getBoundingClientRect?.().height ?? 0;
          if (height > 0) {
            virtualWindow.measure(key, height);
          }
        }
        if (virtualAnchorKey !== null && scrollRoot) {
          const nextOff = virtualWindow.offset(virtualAnchorKey);
          if (nextOff !== null) {
            const anchored =
              nextOff > 0 &&
              typeof window !== "undefined" &&
              typeof window.metabrowser?.anchoredScrollTop === "function"
                ? window.metabrowser.anchoredScrollTop({
                    anchorIndex: 1,
                    rowHeight: nextOff,
                    offset: virtualAnchorOffset,
                    fallbackTop: scrollRoot.scrollTop,
                  })
                : Math.max(0, nextOff + virtualAnchorOffset);
            if (Math.abs(anchored - scrollRoot.scrollTop) > 0.5) {
              scrollRoot.scrollTop = anchored;
            }
          }
        }
      }
    };

    if (
      !windowed &&
      scrollRoot &&
      typeof window !== "undefined" &&
      typeof window.metabrowser?.preserveScrollAnchor === "function"
    ) {
      window.metabrowser.preserveScrollAnchor(scrollRoot, readScrollAnchor, mutate);
    } else {
      mutate();
    }
  }

  /** @param {KeyboardEvent} event */
  function onKeyDown(event) {
    if (event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    const result = model.keyStep(event.key);
    if (!result.handled) {
      return;
    }
    event.preventDefault();
    if (result.action === "expand" || result.action === "collapse") {
      syncMounted();
      const target = result.key ? mountedRows.get(result.key) : null;
      target?.link.focus();
      return;
    }
    if (result.key !== null) {
      if (!mountedRows.has(result.key)) {
        syncMounted();
      } else {
        syncRowMarks();
      }
      const target = mountedRows.get(result.key);
      target?.link.focus();
      if (result.object) {
        onFocusChange?.(store?.get(result.object) ?? result.object);
      }
      if (result.action === "activate" && result.object && onActivate) {
        void onActivate(store?.get(result.object) ?? result.object, {
          replace: activation === "move",
          event,
        });
      }
    }
  }

  function onScroll() {
    if (windowed && !disposed) {
      syncMounted();
    }
  }

  root.addEventListener("keydown", onKeyDown);
  scrollRoot?.addEventListener("scroll", onScroll, { passive: true });
  const unsubscribeCollection = collection.subscribe(() => {
    syncMounted();
  });

  syncMounted();

  return Object.freeze({
    element: root,
    /** Focus the active roving row if any row is present. */
    focusRow() {
      const state = model.state();
      if (!state.focused) {
        return false;
      }
      if (!mountedRows.has(state.focused)) {
        syncMounted();
      }
      const record = mountedRows.get(state.focused);
      if (!record) {
        return false;
      }
      record.link.focus();
      return true;
    },
    /** @param {{type: string, id: string} | null} ref */
    setCurrent(ref) {
      currentRefKey = ref ? objectRefKey(ref) : null;
      model.setCurrent(currentRefKey);
      syncRowMarks();
    },
    /** Trigger a manual refresh sync (e.g., after container resize). */
    sync: syncMounted,
    state: () => model.state(),
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      clearSkeletonTimer();
      unsubscribeCollection();
      root.removeEventListener("keydown", onKeyDown);
      scrollRoot?.removeEventListener("scroll", onScroll);
      for (const record of mountedRows.values()) {
        disposeRowRecord(record);
      }
      mountedRows.clear();
      mountedSections.clear();
      root.remove();
    },
  });
}
