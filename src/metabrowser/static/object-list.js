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

/** @param {string} value */
function hasControlChar(value) {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) {
      return true;
    }
  }
  return false;
}

/**
 * Validate an object `href` before placing it on `<a href>`. Delegates to
 * `window.MetabrowserObjectStore.isSafeObjectHref` when loaded alongside the SDK.
 *
 * @param {unknown} href
 * @returns {boolean}
 */
export function isSafeRowHref(href) {
  if (
    typeof window !== "undefined" &&
    typeof window.MetabrowserObjectStore?.isSafeObjectHref === "function"
  ) {
    return window.MetabrowserObjectStore.isSafeObjectHref(href);
  }
  if (typeof href !== "string" || href.length === 0 || href !== href.trim()) {
    return false;
  }
  if (hasControlChar(href)) {
    return false;
  }
  if (href.startsWith("#")) {
    return true;
  }
  if (href.startsWith("/")) {
    return !href.startsWith("//") && !href.startsWith("/\\");
  }
  if (/^https?:\/\//i.test(href)) {
    try {
      const parsed = new URL(href);
      return parsed.protocol === "http:" || parsed.protocol === "https:";
    } catch {
      return false;
    }
  }
  return false;
}

/** @param {unknown} href @returns {string} */
function safeRowHref(href) {
  return isSafeRowHref(href) ? /** @type {string} */ (href) : "#";
}

/**
 * Canonical store key for an object reference (including any recursive `parent` chain).
 * Delegates to `window.MetabrowserObjectStore.canonicalObjectKey` when available so both
 * modules share one key representation, with an identical standalone fallback for ES imports.
 *
 * @param {MetabrowserObjectRef} ref
 * @param {Set<unknown>} [seen]
 * @returns {string}
 */
export function objectRefKey(ref, seen) {
  if (
    !seen &&
    typeof window !== "undefined" &&
    typeof window.MetabrowserObjectStore?.canonicalObjectKey === "function"
  ) {
    return window.MetabrowserObjectStore.canonicalObjectKey(ref);
  }
  if (ref.parent === undefined || ref.parent === null) {
    return `${ref.type}\0${ref.id}`;
  }
  const visited = seen ?? new Set();
  if (visited.has(ref)) {
    throw new TypeError("object reference parent chain must be acyclic");
  }
  visited.add(ref);
  const parentKey = objectRefKey(ref.parent, visited);
  return `\x01${parentKey.length}:${parentKey}\0${ref.type}\0${ref.id}`;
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
    heightOf(key) {
      return indices.has(key) ? (measured.get(key) ?? estimate) : estimate;
    },
    /** @param {string} key */
    indexOf(key) {
      const index = indices.get(key);
      return index === undefined ? -1 : index;
    },
    /** First item index whose bottom lies strictly past *y*. @param {number} y */
    indexAt: at,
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
 * Normalize a `dividerBefore` return value into `{id, label}` or `null`.
 *
 * @param {{id: string, label: string} | null | undefined} value
 * @returns {{id: string, label: string} | null}
 */
function normalizeDivider(value) {
  if (
    value &&
    typeof value === "object" &&
    typeof value.id === "string" &&
    value.id.length > 0 &&
    typeof value.label === "string" &&
    value.label.length > 0
  ) {
    return { id: value.id, label: value.label };
  }
  return null;
}

/**
 * Pure list interaction model: sections, inline dividers, disclosure state, roving focus,
 * and keyboard transitions for both `activation: "enter"` (pane lists) and
 * `activation: "move"` (navigation panels). Runs identically in Node and browsers.
 *
 * @param {{
 *   activation?: "enter" | "move",
 *   sectionOf?: ((object: MetabrowserObjectRecord, index: number) => string | {id: string, label: string, collapsible?: boolean} | null | undefined) | null,
 *   dividerBefore?: ((object: MetabrowserObjectRecord, index: number) => {id: string, label: string} | null | undefined) | null,
 *   canExpand?: ((object: MetabrowserObjectRecord) => boolean) | null,
 *   limit?: number | null,
 * }} [options]
 */
export function createListModel(options = {}) {
  const activation = options.activation === "move" ? "move" : "enter";
  const sectionOf = typeof options.sectionOf === "function" ? options.sectionOf : null;
  const dividerBefore = typeof options.dividerBefore === "function" ? options.dividerBefore : null;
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
   * @typedef {
   *   | {kind: "section", key: string, sectionId: string, label: string, collapsible: boolean, collapsed: boolean, count: number}
   *   | {kind: "divider", key: string, dividerId: string, label: string}
   *   | {kind: "row", key: string, object: MetabrowserObjectRecord, index: number, sectionId: string | null}
   * } ListEntry
   */
  /** @typedef {{kind: "row", key: string, object: MetabrowserObjectRecord, index: number, sectionId: string | null}} ListRowEntry */

  /** @type {ListEntry[]} */
  let cachedEntries = [];
  /** @type {ListRowEntry[]} */
  let cachedVisibleRows = [];
  /** @type {Set<string>} */
  let visibleRowKeySet = new Set();

  /** Build contiguous section groups, inline dividers, and visible entries. */
  function rebuildEntries() {
    /** @type {ListEntry[]} */
    const out = [];
    /** @type {ListRowEntry[]} */
    const rowsOut = [];
    /** @type {Set<string>} */
    const visibleKeys = new Set();
    /** @type {Map<string, number>} */
    const sectionOccurrences = new Map();
    /** @type {Map<string, number>} */
    const dividerOccurrences = new Map();
    /** @type {string | null} */
    let activeSectionId = null;
    /** @type {{kind: "section", key: string, sectionId: string, label: string, collapsible: boolean, collapsed: boolean, count: number} | null} */
    let activeHeader = null;

    for (let index = 0; index < objects.length; index += 1) {
      const object = objects[index];
      const section = sectionOf ? normalizeSection(sectionOf(object, index)) : null;
      const sectionId = section ? section.id : null;
      const divider = dividerBefore ? normalizeDivider(dividerBefore(object, index)) : null;
      const startsNewSection = Boolean(section && sectionId !== activeSectionId);

      if (divider && startsNewSection) {
        const divOcc = dividerOccurrences.get(divider.id) ?? 0;
        dividerOccurrences.set(divider.id, divOcc + 1);
        out.push({
          kind: "divider",
          key: `divider\0${divider.id}\0${divOcc}`,
          dividerId: divider.id,
          label: divider.label,
        });
      }

      if (startsNewSection && section) {
        activeSectionId = sectionId;
        const occurrence = sectionOccurrences.get(section.id) ?? 0;
        sectionOccurrences.set(section.id, occurrence + 1);
        activeHeader = {
          kind: "section",
          key: `section\0${section.id}\0${occurrence}`,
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
      if (divider && !startsNewSection) {
        const divOcc = dividerOccurrences.get(divider.id) ?? 0;
        dividerOccurrences.set(divider.id, divOcc + 1);
        out.push({
          kind: "divider",
          key: `divider\0${divider.id}\0${divOcc}`,
          dividerId: divider.id,
          label: divider.label,
        });
      }
      const key = objectRefKey(object);
      /** @type {ListRowEntry} */
      const rowEntry = {
        kind: "row",
        key,
        object,
        index,
        sectionId,
      };
      out.push(rowEntry);
      rowsOut.push(rowEntry);
      visibleKeys.add(key);
    }
    cachedEntries = out;
    cachedVisibleRows = rowsOut;
    visibleRowKeySet = visibleKeys;
  }

  /** @returns {ListEntry[]} */
  function entries() {
    return cachedEntries.slice();
  }

  /** @returns {ListRowEntry[]} */
  function visibleRows() {
    return cachedVisibleRows.slice();
  }

  function reconcileFocus() {
    if (cachedVisibleRows.length === 0) {
      focusedKey = null;
      return;
    }
    if (focusedKey !== null && visibleRowKeySet.has(focusedKey)) {
      return;
    }
    if (currentKey !== null && visibleRowKeySet.has(currentKey)) {
      focusedKey = currentKey;
      return;
    }
    focusedKey = cachedVisibleRows[0].key;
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
    rebuildEntries();
    reconcileFocus();
  }

  /** @param {string | null} key */
  function setCurrent(key) {
    currentKey = key;
    if (focusedKey === null && key !== null && visibleRowKeySet.has(key)) {
      focusedKey = key;
    }
  }

  /** @param {string | null} key */
  function setFocus(key) {
    if (key !== null && visibleRowKeySet.has(key)) {
      if (focusedKey === key) {
        return false;
      }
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
    rebuildEntries();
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
    const visible = cachedVisibleRows;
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
   *   moved: boolean,
   *   action: "none" | "focus" | "activate" | "expand" | "collapse",
   *   key: string | null,
   *   object: MetabrowserObjectRecord | null,
   * }}
   */
  function keyStep(key) {
    const visible = cachedVisibleRows;
    if (visible.length === 0) {
      return { handled: false, moved: false, action: "none", key: null, object: null };
    }
    if (key === "ArrowDown" || key === "j" || key === "J") {
      const result = moveFocus(1);
      return {
        handled: true,
        moved: result.moved,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    if (key === "ArrowUp" || key === "k" || key === "K") {
      const result = moveFocus(-1);
      return {
        handled: true,
        moved: result.moved,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    if (key === "Home") {
      const result = moveFocus("first");
      return {
        handled: true,
        moved: result.moved,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    if (key === "End") {
      const result = moveFocus("last");
      return {
        handled: true,
        moved: result.moved,
        action: result.activate ? "activate" : "focus",
        key: result.key,
        object: result.object,
      };
    }
    const active = visible.find((row) => row.key === focusedKey) ?? visible[0];
    if (key === "Enter") {
      currentKey = active.key;
      return {
        handled: true,
        moved: false,
        action: "activate",
        key: active.key,
        object: active.object,
      };
    }
    if (key === "ArrowRight" && canExpand && canExpand(active.object)) {
      if (!expanded.has(active.key)) {
        expanded.add(active.key);
        return {
          handled: true,
          moved: false,
          action: "expand",
          key: active.key,
          object: active.object,
        };
      }
      return {
        handled: true,
        moved: false,
        action: "none",
        key: active.key,
        object: active.object,
      };
    }
    if (key === "ArrowLeft" && canExpand && canExpand(active.object)) {
      if (expanded.has(active.key)) {
        expanded.delete(active.key);
        return {
          handled: true,
          moved: false,
          action: "collapse",
          key: active.key,
          object: active.object,
        };
      }
      return {
        handled: true,
        moved: false,
        action: "none",
        key: active.key,
        object: active.object,
      };
    }
    return { handled: false, moved: false, action: "none", key: null, object: null };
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
  /** @type {"default" | "compact"} */
  let density = options.density === "compact" ? "compact" : "default";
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
  const store =
    options.store ?? (typeof window !== "undefined" ? window.metabrowser?.objects : undefined);
  const canExpand = typeof options.canExpand === "function" ? options.canExpand : null;
  const disclosureLabel =
    typeof options.disclosureLabel === "function" ? options.disclosureLabel : null;
  const renderChildren =
    typeof options.renderChildren === "function" ? options.renderChildren : null;
  const onActivate = typeof options.onActivate === "function" ? options.onActivate : null;
  const onFocusChange = typeof options.onFocusChange === "function" ? options.onFocusChange : null;

  const model = createListModel({
    activation,
    sectionOf: options.sectionOf ?? null,
    dividerBefore: options.dividerBefore ?? null,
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
   *   object: MetabrowserObjectRecord,
   *   position: number,
   *   item: HTMLElement,
   *   link: HTMLAnchorElement,
   *   slots: Readonly<{lead: HTMLElement, title: HTMLElement, meta: HTMLElement, trail: HTMLElement}>,
   *   toggle: HTMLButtonElement | null,
   *   disclosureRow: HTMLElement | null,
   *   disclosureLabelEl: HTMLElement | null,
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
  /** @type {Map<string, HTMLElement>} */
  const mountedDividers = new Map();
  /** @type {WeakMap<Element, string>} */
  const rowKeyByElement = new WeakMap();
  /** Reusable spacer elements for virtualized gaps so scroll ticks allocate zero DOM nodes. */
  /** @type {HTMLElement[]} */
  const spacerPool = [];
  /** @type {ReturnType<typeof model.entries>} */
  let cachedEntries = [];
  /** @type {Map<string, ReturnType<typeof model.entries>[number]>} */
  let cachedEntryByKey = new Map();
  let isEmptyState = false;

  let disposed = false;
  let suspended = false;
  let dirtyWhileSuspended = false;
  let skeletonShown = false;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let skeletonTimer = null;
  let currentRefKey = options.current ? objectRefKey(options.current) : null;
  if (currentRefKey !== null) {
    model.setCurrent(currentRefKey);
  }

  // Observe mounted virtualized row items so dynamically expanding/collapsing inline
  // disclosures (including lazy `/api/updates/item` fills and nested sub-groups) immediately
  // re-measure into `virtualWindow` and reconcile spacers without scroll jumps.
  const win = doc.defaultView ?? (typeof window !== "undefined" ? window : null);
  const ResizeObserverCtor =
    windowed && win && typeof win.ResizeObserver === "function" ? win.ResizeObserver : null;
  /** @type {ResizeObserver | null} */
  const rowResizeObserver = ResizeObserverCtor
    ? new ResizeObserverCtor((entries) => {
        if (disposed || suspended || !virtualWindow || isEmptyState) {
          return;
        }
        /** @type {string[]} */
        const resizedKeys = [];
        for (const entry of entries) {
          const key = rowKeyByElement.get(entry.target);
          if (key) {
            resizedKeys.push(key);
          }
        }
        if (resizedKeys.length > 0) {
          remeasureRows(resizedKeys);
        }
      })
    : null;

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
   * Synchronize a row's disclosure button visibility, ARIA attributes, and child subtree
   * against the record's latest `object` and `model.isExpanded(record.key)`. Called on both
   * initial/virtual re-mount (`createRowRecord`) and in-place updates (`patchRowRecord`).
   *
   * @param {MountedRowRecord} record
   */
  function syncRowDisclosure(record) {
    if (!canExpand || !record.toggle || !record.childrenHost) {
      return;
    }
    const obj = record.object;
    const expandable = Boolean(canExpand(obj));
    const isOpen = expandable && model.isExpanded(record.key);
    record.toggle.hidden = !expandable;
    if (record.disclosureRow) {
      record.disclosureRow.hidden = !expandable;
    }
    const labelText =
      expandable && disclosureLabel ? (disclosureLabel(obj, isOpen) ?? "").trim() : "";
    if (record.disclosureLabelEl) {
      record.disclosureLabelEl.textContent = labelText;
      record.toggle.setAttribute(
        "aria-label",
        labelText
          ? `${labelText} for ${obj.title || obj.id}`
          : `Toggle details for ${obj.title || obj.id}`,
      );
    } else {
      record.toggle.setAttribute("aria-label", `Toggle details for ${obj.title || obj.id}`);
    }
    record.toggle.setAttribute("aria-expanded", String(isOpen));
    if (expandable) {
      record.item.setAttribute("aria-expanded", String(isOpen));
    } else {
      record.item.removeAttribute("aria-expanded");
    }
    record.childrenHost.hidden = !isOpen;
    if (isOpen && !record.childrenMounted && renderChildren) {
      record.childrenMounted = true;
      const maybeDispose = renderChildren(record.childrenHost, obj, {
        remeasure: () => remeasureRows([record.key]),
      });
      record.childrenDispose = typeof maybeDispose === "function" ? maybeDispose : null;
    } else if (!isOpen && record.childrenMounted) {
      record.childrenDispose?.();
      record.childrenDispose = null;
      record.childrenHost.replaceChildren();
      record.childrenMounted = false;
    }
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
    rowKeyByElement.set(item, key);

    const rowLine = doc.createElement("div");
    rowLine.className = "mb-object-row-line";

    /** @type {HTMLButtonElement | null} */
    let toggle = null;
    /** @type {HTMLElement | null} */
    let disclosureRow = null;
    /** @type {HTMLElement | null} */
    let disclosureLabelEl = null;
    if (canExpand) {
      toggle = doc.createElement("button");
      toggle.type = "button";
      toggle.className = "mb-object-disclosure disclosure-toggle";
      const chevronMarkup =
        typeof window !== "undefined"
          ? (window.MetabrowserIcons?.toggle ?? window.metabrowser?.icons?.toggle ?? "")
          : "";
      if (chevronMarkup) {
        const chevronEl = doc.createElement("span");
        chevronEl.className = "mb-object-disclosure-chevron";
        chevronEl.setAttribute("aria-hidden", "true");
        chevronEl.innerHTML = chevronMarkup;
        toggle.appendChild(chevronEl);
      }
      if (disclosureLabel) {
        toggle.classList.add("mb-object-disclosure--labeled");
        toggle.setAttribute("tabindex", "0");
        disclosureLabelEl = doc.createElement("span");
        disclosureLabelEl.className = "mb-object-disclosure-label";
        toggle.appendChild(disclosureLabelEl);
        disclosureRow = doc.createElement("div");
        disclosureRow.className = "mb-object-disclosure-row";
        disclosureRow.hidden = true;
        disclosureRow.appendChild(toggle);
      } else {
        toggle.setAttribute("tabindex", "-1");
        rowLine.appendChild(toggle);
      }
    }

    const link = doc.createElement("a");
    link.className = [
      "mb-object-row",
      `mb-object-row--${shape}`,
      density === "compact" ? "mb-object-row--compact" : "",
    ]
      .filter(Boolean)
      .join(" ");
    link.href = safeRowHref(object.href);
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
    if (disclosureRow) {
      item.appendChild(disclosureRow);
    }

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

    /** @type {MountedRowRecord} */
    const record = {
      key,
      type: object.type,
      object,
      position,
      item,
      link,
      slots: frame.slots,
      toggle,
      disclosureRow,
      disclosureLabelEl,
      childrenHost,
      childrenDispose: null,
      childrenMounted: false,
      viewHandle,
      fallback,
      unsubscribeObject: null,
    };

    if (toggle && canExpand) {
      toggle.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        if (canExpand(record.object)) {
          model.setExpanded(key);
          patchRowRecord(record, record.object, record.position);
          remeasureRows([key]);
        }
      });
    }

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
      const focusChanged = model.setFocus(key);
      const prevCurrent = currentRefKey;
      currentRefKey = key;
      model.setCurrent(key);
      if (prevCurrent !== currentRefKey) {
        if (prevCurrent !== null) {
          const prevRec = mountedRows.get(prevCurrent);
          if (prevRec) {
            patchRowRecord(prevRec, prevRec.object, prevRec.position);
          }
        }
        patchRowRecord(record, record.object, record.position);
      }
      syncRowMarks();
      const latest = store?.get(record.object) ?? record.object;
      if (focusChanged) {
        onFocusChange?.(latest);
      }
      if (onActivate) {
        event.preventDefault();
        void onActivate(latest, { replace: false, event });
      }
    });

    link.addEventListener("focus", () => {
      if (model.setFocus(key)) {
        syncRowMarks();
        onFocusChange?.(store?.get(record.object) ?? record.object);
      }
    });

    record.unsubscribeObject = store
      ? store.subscribe(object, (updated) => {
          if (disposed || !updated) {
            return;
          }
          if (suspended) {
            dirtyWhileSuspended = true;
            return;
          }
          const rec = mountedRows.get(key);
          if (rec) {
            patchRowRecord(rec, updated, rec.position);
          }
        })
      : null;

    syncRowDisclosure(record);
    if (!suspended) {
      rowResizeObserver?.observe(item);
    }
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
    record.object = object;
    record.position = position;
    const safeHref = safeRowHref(object.href);
    if (record.link.getAttribute("href") !== safeHref) {
      record.link.setAttribute("href", safeHref);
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

    syncRowDisclosure(record);
  }

  /** @param {MountedRowRecord} record */
  function disposeRowRecord(record) {
    rowResizeObserver?.unobserve(record.item);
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
   * @returns {{heading: HTMLElement, created: boolean}}
   */
  function getOrCreateSection(key, sectionId, label, collapsible, collapsed) {
    let heading = mountedSections.get(key);
    let created = false;
    if (!heading) {
      created = true;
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
          syncData();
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
    return { heading, created };
  }

  /**
   * @param {string} key
   * @param {string} dividerId
   * @param {string} label
   * @returns {{divider: HTMLElement, created: boolean}}
   */
  function getOrCreateDivider(key, dividerId, label) {
    let divider = mountedDividers.get(key);
    let created = false;
    if (!divider) {
      created = true;
      divider = doc.createElement("div");
      divider.className = "mb-object-divider";
      divider.setAttribute("role", "separator");
      divider.dataset.dividerId = dividerId;
      const text = doc.createElement("span");
      text.className = "mb-object-divider-label";
      divider.appendChild(text);
      mountedDividers.set(key, divider);
    }
    const textNode = divider.firstElementChild;
    if (textNode && textNode.textContent !== label) {
      textNode.textContent = label;
    } else if (!textNode) {
      divider.textContent = label;
    }
    return { divider, created };
  }

  /** @param {number} index @param {number} height */
  function acquireSpacer(index, height) {
    let spacer = spacerPool[index];
    if (!spacer) {
      spacer = doc.createElement("div");
      spacer.className = "mb-object-spacer";
      spacer.setAttribute("role", "presentation");
      spacer.setAttribute("aria-hidden", "true");
      spacerPool[index] = spacer;
    }
    const nextHeight = `${Math.max(0, Math.round(height))}px`;
    if (spacer.style.height !== nextHeight) {
      spacer.style.height = nextHeight;
    }
    return spacer;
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

  /**
   * Static vertical offset (px) of `root` inside `scrollRoot` (toolbar/header height above the
   * list inside `#preview-pane`), independent of `scrollRoot.scrollTop`. Returns `0` in minimal
   * DOM mocks where `offsetTop` is unavailable.
   *
   * @returns {number}
   */
  function readListOffsetInScroller() {
    if (!scrollRoot || scrollRoot === root) {
      return 0;
    }
    if (typeof root.offsetTop === "number" && Number.isFinite(root.offsetTop)) {
      let total = 0;
      let node = /** @type {HTMLElement | null} */ (root);
      let hops = 0;
      while (node && node !== scrollRoot && hops < 16) {
        total += node.offsetTop || 0;
        const next = /** @type {HTMLElement | null} */ (node.offsetParent);
        if (!next || next === node) {
          break;
        }
        if (next !== scrollRoot && !scrollRoot.contains(next)) {
          if (next === scrollRoot.offsetParent && typeof scrollRoot.offsetTop === "number") {
            return Math.max(0, total - scrollRoot.offsetTop);
          }
          return 0;
        }
        node = next;
        hops += 1;
      }
      if (node === scrollRoot) {
        return Math.max(0, total);
      }
    }
    return 0;
  }

  /** @param {number} [scrollTopOverride] */
  function readViewportBounds(scrollTopOverride) {
    if (!scrollRoot) {
      return { top: 0, bottom: 800 };
    }
    const listOffset = readListOffsetInScroller();
    const scrollTop = Math.max(0, scrollTopOverride ?? (scrollRoot.scrollTop || 0));
    const height = scrollRoot.clientHeight > 0 ? scrollRoot.clientHeight : 600;
    return {
      top: Math.max(0, scrollTop - listOffset),
      bottom: Math.max(0, scrollTop + height - listOffset),
    };
  }

  /**
   * Reconcile DOM children in place in O(visible) so surviving row nodes never detach
   * (keeping focus and unchanged avatar `<img>` elements intact!).
   *
   * @param {Node[]} orderedNodes
   */
  function reconcileDomChildren(orderedNodes) {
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
  }

  /**
   * Measure mounted rows, section headings, and inline dividers into `virtualWindow`. When
   * explicit key lists are passed (e.g. on scroll ticks), only newly mounted nodes are
   * measured to avoid forced layout reads across unchanged rows.
   *
   * @param {Iterable<string>} [rowKeysToMeasure]
   * @param {Iterable<string>} [sectionKeysToMeasure]
   * @param {Iterable<string>} [dividerKeysToMeasure]
   * @returns {boolean} True when at least one height changed.
   */
  function measureMountedInWindow(rowKeysToMeasure, sectionKeysToMeasure, dividerKeysToMeasure) {
    if (!virtualWindow) {
      return false;
    }
    let changed = false;
    const rowKeys = rowKeysToMeasure ?? mountedRows.keys();
    for (const key of rowKeys) {
      const record = mountedRows.get(key);
      if (!record) {
        continue;
      }
      const height = record.item.getBoundingClientRect?.().height ?? 0;
      if (height > 0 && virtualWindow.measure(key, height)) {
        changed = true;
      }
    }
    const sectionKeys = sectionKeysToMeasure ?? mountedSections.keys();
    for (const key of sectionKeys) {
      const heading = mountedSections.get(key);
      if (!heading) {
        continue;
      }
      const height = heading.getBoundingClientRect?.().height ?? 0;
      if (height > 0 && virtualWindow.measure(key, height)) {
        changed = true;
      }
    }
    const dividerKeys = dividerKeysToMeasure ?? mountedDividers.keys();
    for (const key of dividerKeys) {
      const divider = mountedDividers.get(key);
      if (!divider) {
        continue;
      }
      const height = divider.getBoundingClientRect?.().height ?? 0;
      if (height > 0 && virtualWindow.measure(key, height)) {
        changed = true;
      }
    }
    return changed;
  }

  /**
   * Re-measure one or more mounted rows (e.g. after toggling an inline disclosure or after
   * async child details populate) and immediately reconcile virtual spacers while keeping
   * scroll anchor and keyboard focus stable.
   *
   * @param {Iterable<string>} [keys]
   */
  function remeasureRows(keys) {
    if (disposed || suspended || !virtualWindow || isEmptyState) {
      return;
    }
    const listOffset = readListOffsetInScroller();
    const visibleTop =
      scrollRoot && scrollRoot.scrollTop > 0 ? Math.max(0, scrollRoot.scrollTop - listOffset) : 0;
    let scrollDeltaAboveViewport = 0;
    let changed = false;
    const targetKeys = keys ?? mountedRows.keys();
    /** @type {Array<{key: string, nextHeight: number, prevOffset: number | null, prevHeight: number}>} */
    const measurements = [];
    for (const key of targetKeys) {
      const record = mountedRows.get(key);
      if (!record?.item.isConnected) {
        continue;
      }
      const nextHeight = record.item.getBoundingClientRect?.().height ?? 0;
      if (!(nextHeight > 0)) {
        continue;
      }
      measurements.push({
        key,
        nextHeight,
        prevOffset: virtualWindow.offset(key),
        prevHeight: virtualWindow.heightOf(key),
      });
    }
    for (const { key, nextHeight, prevOffset, prevHeight } of measurements) {
      if (virtualWindow.measure(key, nextHeight)) {
        changed = true;
        if (
          scrollRoot &&
          scrollRoot.scrollTop > 0 &&
          prevOffset !== null &&
          prevOffset + prevHeight <= visibleTop
        ) {
          scrollDeltaAboveViewport += nextHeight - prevHeight;
        }
      }
    }
    if (!changed) {
      return;
    }
    const adjustedScrollTop =
      scrollRoot && scrollDeltaAboveViewport !== 0
        ? Math.max(0, scrollRoot.scrollTop + scrollDeltaAboveViewport)
        : undefined;
    renderWindow({ patchExisting: false, scrollTop: adjustedScrollTop });
  }

  /**
   * Mount and reconcile the visible viewport window in O(log N + visible) using cached
   * entries and prefix sums. On scroll ticks (`patchExisting: false`), unchanged mounted rows
   * are never re-described or re-painted. When `scrollTop` is supplied, spacers and rows are
   * reconciled first so DOM `scrollHeight` grows before `scrollRoot.scrollTop` is assigned.
   *
   * @param {{patchExisting: boolean, scrollTop?: number}} opts
   */
  function renderWindow(opts) {
    if (!virtualWindow || isEmptyState) {
      return;
    }
    /** @type {Set<string>} */
    const wantedRows = new Set();
    /** @type {Set<string>} */
    const wantedSections = new Set();
    /** @type {Set<string>} */
    const wantedDividers = new Set();
    /** @type {string[]} */
    const newlyMountedRows = [];
    /** @type {string[]} */
    const newlyMountedSections = [];
    /** @type {string[]} */
    const newlyMountedDividers = [];
    /** @type {Node[]} */
    const orderedNodes = [];

    const state = model.state();
    const bounds = readViewportBounds(opts.scrollTop);
    const slices = virtualWindow.range(bounds.top, bounds.bottom, [state.focused, state.current]);
    let spacerIndex = 0;

    for (const slice of slices) {
      if (slice.kind === "gap") {
        orderedNodes.push(acquireSpacer(spacerIndex, slice.height));
        spacerIndex += 1;
        continue;
      }
      const entry = cachedEntryByKey.get(slice.key);
      if (!entry) {
        continue;
      }
      if (entry.kind === "section") {
        wantedSections.add(entry.key);
        const { heading, created } = getOrCreateSection(
          entry.key,
          entry.sectionId,
          entry.label,
          entry.collapsible,
          entry.collapsed,
        );
        if (created) {
          newlyMountedSections.push(entry.key);
        }
        orderedNodes.push(heading);
        continue;
      }
      if (entry.kind === "divider") {
        wantedDividers.add(entry.key);
        const { divider, created } = getOrCreateDivider(entry.key, entry.dividerId, entry.label);
        if (created) {
          newlyMountedDividers.push(entry.key);
        }
        orderedNodes.push(divider);
        continue;
      }
      wantedRows.add(entry.key);
      let record = mountedRows.get(entry.key);
      if (!record) {
        record = createRowRecord(entry.object, entry.index);
        mountedRows.set(entry.key, record);
        newlyMountedRows.push(entry.key);
      } else if (opts.patchExisting) {
        patchRowRecord(record, entry.object, entry.index);
      }
      orderedNodes.push(record.item);
    }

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
    for (const [key, divider] of mountedDividers.entries()) {
      if (!wantedDividers.has(key)) {
        divider.remove();
        mountedDividers.delete(key);
      }
    }

    reconcileDomChildren(orderedNodes);
    if (
      opts.scrollTop !== undefined &&
      scrollRoot &&
      Math.abs(opts.scrollTop - scrollRoot.scrollTop) > 0.5
    ) {
      scrollRoot.scrollTop = opts.scrollTop;
    }
    syncRowMarks();

    if (opts.patchExisting) {
      measureMountedInWindow();
    } else if (
      newlyMountedRows.length > 0 ||
      newlyMountedSections.length > 0 ||
      newlyMountedDividers.length > 0
    ) {
      measureMountedInWindow(newlyMountedRows, newlyMountedSections, newlyMountedDividers);
    }
  }

  /** Fast O(log N + visible) scroll handler for virtualized lists. */
  function syncWindow() {
    if (disposed || suspended || !virtualWindow || isEmptyState) {
      return;
    }
    renderWindow({ patchExisting: false });
  }

  /**
   * Reconcile mounted DOM rows against the current collection snapshot, preserving focus,
   * open disclosures, avatar `<img>` nodes, and scroll position automatically.
   */
  function syncData() {
    if (disposed) {
      return;
    }
    if (suspended) {
      dirtyWhileSuspended = true;
      return;
    }
    const rawRows = collection.rows();
    const resolved = rawRows.map((row) => store?.get(row) ?? row);
    const freshness = collection.freshness();

    // Capture virtual anchor in O(log N) before changing keys when scrolled down.
    let virtualAnchorKey = /** @type {string | null} */ (null);
    let virtualAnchorOffset = 0;
    const preListOffset = readListOffsetInScroller();
    if (virtualWindow && scrollRoot && scrollRoot.scrollTop > 0 && cachedEntries.length > 0) {
      const listScrollTop = Math.max(0, scrollRoot.scrollTop - preListOffset);
      const startIndex = virtualWindow.indexAt(listScrollTop);
      for (let i = startIndex; i < cachedEntries.length; i += 1) {
        const entry = cachedEntries[i];
        if (entry.kind === "row") {
          const off = virtualWindow.offset(entry.key);
          if (off !== null) {
            virtualAnchorKey = entry.key;
            virtualAnchorOffset = listScrollTop - off;
            break;
          }
        }
      }
    }

    const mutate = () => {
      model.setObjects(resolved);
      cachedEntries = model.entries();
      cachedEntryByKey = new Map(cachedEntries.map((entry) => [entry.key, entry]));

      if (resolved.length === 0) {
        isEmptyState = true;
        for (const record of mountedRows.values()) {
          disposeRowRecord(record);
        }
        mountedRows.clear();
        for (const heading of mountedSections.values()) {
          heading.remove();
        }
        mountedSections.clear();
        for (const divider of mountedDividers.values()) {
          divider.remove();
        }
        mountedDividers.clear();
        if (virtualWindow) {
          virtualWindow.setKeys([]);
        }
        if (freshness === "pending") {
          if (skeletonShown) {
            renderSkeletons();
          } else {
            root.replaceChildren();
            if (skeletonTimer === null) {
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

      isEmptyState = false;
      clearSkeletonTimer();
      skeletonShown = false;

      if (virtualWindow) {
        const entryKeys = cachedEntries.map((entry) => entry.key);
        virtualWindow.setKeys(entryKeys);

        // Compute the post-prepend anchored `scrollTop` and pass it into `renderWindow()` so
        // DOM spacers/rows grow `scrollHeight` BEFORE `scrollRoot.scrollTop` is assigned,
        // preventing CSSOM clamping on live prepends near the bottom of the list.
        /** @type {number | undefined} */
        let anchoredScrollTop;
        if (virtualAnchorKey !== null && scrollRoot) {
          const nextOff = virtualWindow.offset(virtualAnchorKey);
          if (nextOff !== null) {
            const postListOffset = readListOffsetInScroller();
            const targetInList =
              nextOff > 0 &&
              typeof window !== "undefined" &&
              typeof window.metabrowser?.anchoredScrollTop === "function"
                ? window.metabrowser.anchoredScrollTop({
                    anchorIndex: 1,
                    rowHeight: nextOff,
                    offset: virtualAnchorOffset,
                    fallbackTop: Math.max(0, scrollRoot.scrollTop - postListOffset),
                  })
                : Math.max(0, nextOff + virtualAnchorOffset);
            anchoredScrollTop = Math.max(0, postListOffset + targetInList);
          }
        }

        renderWindow({ patchExisting: true, scrollTop: anchoredScrollTop });
        return;
      }

      /** @type {Set<string>} */
      const wantedRows = new Set();
      /** @type {Set<string>} */
      const wantedSections = new Set();
      /** @type {Set<string>} */
      const wantedDividers = new Set();
      /** @type {Node[]} */
      const orderedNodes = [];

      for (const entry of cachedEntries) {
        if (entry.kind === "section") {
          wantedSections.add(entry.key);
          const { heading } = getOrCreateSection(
            entry.key,
            entry.sectionId,
            entry.label,
            entry.collapsible,
            entry.collapsed,
          );
          orderedNodes.push(heading);
          continue;
        }
        if (entry.kind === "divider") {
          wantedDividers.add(entry.key);
          const { divider } = getOrCreateDivider(entry.key, entry.dividerId, entry.label);
          orderedNodes.push(divider);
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

      // Dispose unmounted rows, stale section headings, and stale dividers before patching order.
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
      for (const [key, divider] of mountedDividers.entries()) {
        if (!wantedDividers.has(key)) {
          divider.remove();
          mountedDividers.delete(key);
        }
      }

      reconcileDomChildren(orderedNodes);
      syncRowMarks();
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

  /**
   * Decide whether a `keydown` event's target belongs to this list's own row surface (`root`
   * itself or one of this list's direct `.mb-object-row` links) rather than a section toggle,
   * disclosure button, editable control, or descendant inside `.mb-object-children`.
   *
   * @param {EventTarget | null | undefined} target
   * @returns {boolean}
   */
  function isListKeyTarget(target) {
    if (!target || target === root) {
      return true;
    }
    let node = /** @type {HTMLElement | null} */ (/** @type {unknown} */ (target));
    let insideOwnRow = false;
    while (node && node !== root) {
      const tag = typeof node.tagName === "string" ? node.tagName.toUpperCase() : "";
      if (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        tag === "BUTTON" ||
        node.isContentEditable === true
      ) {
        return false;
      }
      if (node.classList?.contains("mb-object-children")) {
        return false;
      }
      if (node.classList?.contains("mb-object-section-heading")) {
        return false;
      }
      if (node.classList?.contains("mb-object-row")) {
        const rowLine = node.parentNode;
        const item = rowLine?.parentNode;
        if (item?.parentNode === root) {
          insideOwnRow = true;
        } else {
          return false;
        }
      } else if (tag === "A") {
        return false;
      }
      node = /** @type {HTMLElement | null} */ (node.parentNode);
    }
    return node === root && insideOwnRow;
  }

  /** @param {KeyboardEvent} event */
  function onKeyDown(event) {
    if (event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    if (event.defaultPrevented || !isListKeyTarget(event.target)) {
      return;
    }
    if (event.key === "Enter" && !onActivate) {
      // Allow native `<a href>` navigation when no custom `onActivate` handler is provided.
      return;
    }
    const result = model.keyStep(event.key);
    if (!result.handled) {
      return;
    }
    event.preventDefault();
    if (result.action === "expand" || result.action === "collapse") {
      const target = result.key ? mountedRows.get(result.key) : null;
      if (target) {
        patchRowRecord(target, target.object, target.position);
        remeasureRows([target.key]);
        target.link.focus();
      } else {
        syncData();
        const mounted = result.key ? mountedRows.get(result.key) : null;
        mounted?.link.focus();
      }
      return;
    }
    if (result.key !== null) {
      if (!mountedRows.has(result.key)) {
        if (virtualWindow) {
          renderWindow({ patchExisting: false });
        } else {
          syncData();
        }
      }
      if (result.action === "activate") {
        const prevCurrent = currentRefKey;
        currentRefKey = result.key;
        if (prevCurrent !== currentRefKey) {
          if (prevCurrent !== null) {
            const prevRec = mountedRows.get(prevCurrent);
            if (prevRec) {
              patchRowRecord(prevRec, prevRec.object, prevRec.position);
            }
          }
          const nextRec = mountedRows.get(currentRefKey);
          if (nextRec) {
            patchRowRecord(nextRec, nextRec.object, nextRec.position);
          }
        }
      }
      syncRowMarks();
      const target = mountedRows.get(result.key);
      target?.link.focus();
      if (result.moved && result.object) {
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
    if (windowed && !disposed && !suspended) {
      syncWindow();
    }
  }

  root.addEventListener("keydown", onKeyDown);
  scrollRoot?.addEventListener("scroll", onScroll, { passive: true });
  const unsubscribeCollection = collection.subscribe(() => {
    syncData();
  });

  syncData();

  return Object.freeze({
    element: root,
    /** Focus the active roving row if any row is present. */
    focusRow() {
      const state = model.state();
      if (!state.focused) {
        return false;
      }
      if (!mountedRows.has(state.focused)) {
        if (virtualWindow) {
          renderWindow({ patchExisting: false });
        } else {
          syncData();
        }
      }
      const record = mountedRows.get(state.focused);
      if (!record) {
        return false;
      }
      record.link.focus();
      return true;
    },
    /** @param {MetabrowserObjectRef | null} ref */
    setCurrent(ref) {
      const prevKey = currentRefKey;
      const nextKey = ref ? objectRefKey(ref) : null;
      if (prevKey === nextKey) {
        return;
      }
      currentRefKey = nextKey;
      model.setCurrent(currentRefKey);
      if (
        virtualWindow &&
        !suspended &&
        nextKey !== null &&
        !mountedRows.has(nextKey) &&
        !isEmptyState
      ) {
        renderWindow({ patchExisting: false });
      }
      if (prevKey !== null) {
        const prevRec = mountedRows.get(prevKey);
        if (prevRec) {
          patchRowRecord(prevRec, prevRec.object, prevRec.position);
        }
      }
      if (nextKey !== null) {
        const nextRec = mountedRows.get(nextKey);
        if (nextRec) {
          patchRowRecord(nextRec, nextRec.object, nextRec.position);
        }
      }
      syncRowMarks();
    },
    /** @param {"default" | "compact"} nextDensity */
    setDensity(nextDensity) {
      const normalized = nextDensity === "compact" ? "compact" : "default";
      if (normalized === density || disposed) {
        return;
      }
      density = normalized;
      root.classList.toggle("mb-object-list--compact", density === "compact");
      for (const record of mountedRows.values()) {
        record.item.classList.toggle("mb-object-item--compact", density === "compact");
        record.link.classList.toggle("mb-object-row--compact", density === "compact");
        patchRowRecord(record, record.object, record.position);
      }
      syncData();
    },
    /** Trigger a manual refresh sync (e.g., after container resize). */
    sync: syncData,
    /**
     * Re-measure one row (or all mounted rows when *ref* is omitted) in the virtualized
     * height table and reconcile spacers immediately while preserving scroll and focus.
     *
     * @param {MetabrowserObjectRef | null} [ref]
     */
    remeasure(ref = null) {
      if (ref) {
        remeasureRows([objectRefKey(ref)]);
      } else {
        remeasureRows();
      }
    },
    state: () => model.state(),
    /** Pause viewport scroll/resize listeners while the host surface is retained off-screen. */
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      if (skeletonTimer !== null) {
        clearSkeletonTimer();
        dirtyWhileSuspended = true;
      }
      scrollRoot?.removeEventListener("scroll", onScroll);
      rowResizeObserver?.disconnect();
    },
    /** Re-attach scroll/resize listeners and reconcile the visible window on surface resume. */
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      scrollRoot?.addEventListener("scroll", onScroll, { passive: true });
      if (rowResizeObserver) {
        for (const record of mountedRows.values()) {
          rowResizeObserver.observe(record.item);
        }
      }
      if (dirtyWhileSuspended) {
        dirtyWhileSuspended = false;
        syncData();
      } else {
        syncWindow();
      }
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      suspended = false;
      dirtyWhileSuspended = false;
      clearSkeletonTimer();
      unsubscribeCollection();
      root.removeEventListener("keydown", onKeyDown);
      scrollRoot?.removeEventListener("scroll", onScroll);
      rowResizeObserver?.disconnect();
      for (const record of mountedRows.values()) {
        disposeRowRecord(record);
      }
      mountedRows.clear();
      mountedSections.clear();
      mountedDividers.clear();
      spacerPool.length = 0;
      root.remove();
    },
  });
}
