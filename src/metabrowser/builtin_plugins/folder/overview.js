/** @typedef {{key: string, data: unknown} | null} PanelResolution */
/** @typedef {{dispose: () => void, suspend?: () => void, resume?: () => void, preferDetached?: boolean, dependentPaths?: Set<string> | ReadonlyArray<string>, ready?: Promise<void>, refresh?: () => Promise<void>, update?: (context: {path?: string, raw?: unknown}, data: unknown) => void | Promise<void>}} PanelHandle */
/** @typedef {{label: string, href: string, className?: string, viewId?: string, fragment?: string}} PanelHeadingAction */
/** @typedef {{id: string, label: string, placement: "summary" | "content" | "supplemental", presentation: "surface" | "document", collapsible?: boolean, defaultExpanded?: boolean, persistCollapsed?: boolean, sectionName?: string, headingAction?: PanelHeadingAction, printable?: boolean, required?: boolean, classifyError?: (error: unknown) => {message: string, retryable: boolean}, resolve: (context: {path?: string, raw?: unknown}, options: {signal: AbortSignal}) => PanelResolution | Promise<PanelResolution>, mount: (container: HTMLElement, context: {path?: string, raw?: unknown}, data: unknown, options: {signal?: AbortSignal}) => void | PanelHandle | Promise<void | PanelHandle>}} PanelDescriptor */
/** @typedef {{descriptor: PanelDescriptor, slot: HTMLElement, body: HTMLElement, disposeDisclosure: () => void, generation: number, resolveController: AbortController | null, mountController: AbortController | null, handle: PanelHandle | null, key: string | null, retry: (() => void) | null, mounted: boolean}} PanelRecord */
/** @typedef {{listPanels: () => ReadonlyArray<PanelDescriptor>}} PanelRegistry */

export const OVERVIEW_COLLAPSED_PREF_KEY = "folder.overview.collapsed";

let panelSlotSequence = 0;

/** @param {unknown} raw @returns {Record<string, boolean>} */
function sanitizeCollapsedMap(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return {};
  }
  /** @type {Record<string, boolean>} */
  const out = {};
  for (const [key, value] of Object.entries(raw)) {
    if (
      typeof key === "string" &&
      key.length > 0 &&
      key.length <= 64 &&
      typeof value === "boolean"
    ) {
      out[key] = value;
    }
  }
  return out;
}

/** @param {MetabrowserPublicSdk | undefined} mb @param {string} panelId @returns {boolean | null} */
function readPersistedCollapsed(mb, panelId) {
  try {
    if (mb?.prefs && typeof mb.prefs.get === "function") {
      const map = sanitizeCollapsedMap(mb.prefs.get(OVERVIEW_COLLAPSED_PREF_KEY, null));
      if (Object.hasOwn(map, panelId)) {
        return map[panelId];
      }
    }
  } catch {
    // Unreadable preferences degrade cleanly to descriptor.defaultExpanded.
  }
  return null;
}

/**
 * @param {MetabrowserPublicSdk | undefined} mb
 * @param {string} panelId
 * @param {boolean} collapsed
 * @param {boolean} defaultCollapsed
 */
function writePersistedCollapsed(mb, panelId, collapsed, defaultCollapsed) {
  try {
    if (mb?.prefs && typeof mb.prefs.get === "function" && typeof mb.prefs.set === "function") {
      const map = sanitizeCollapsedMap(mb.prefs.get(OVERVIEW_COLLAPSED_PREF_KEY, null));
      if (collapsed === defaultCollapsed) {
        delete map[panelId];
      } else {
        map[panelId] = collapsed;
      }
      mb.prefs.set(OVERVIEW_COLLAPSED_PREF_KEY, map);
    }
  } catch {
    // Ignore storage failures in restricted contexts.
  }
}

/**
 * @param {PanelDescriptor} descriptor
 * @param {MetabrowserPublicSdk} [mb]
 * @param {() => string} [getPath]
 */
export function createPanelSlot(descriptor, mb, getPath = () => "") {
  const slotSequence = ++panelSlotSequence;
  const idStem = descriptor.id.replace(/[^a-zA-Z0-9_-]/g, "-");
  const slot = document.createElement("section");
  slot.className = `folder-overview-panel folder-overview-panel-${descriptor.presentation}`;
  slot.dataset.panelId = descriptor.id;
  if (descriptor.sectionName) {
    slot.dataset.section = descriptor.sectionName;
  }
  slot.hidden = false;
  const heading = document.createElement("h2");
  heading.className = "section-heading folder-overview-panel-heading";
  const toggleId = `folder-overview-panel-toggle-${slotSequence}-${idStem}`;
  const bodyId = `folder-overview-panel-body-${slotSequence}-${idStem}`;
  const body = document.createElement("div");
  body.className = "folder-overview-panel-body";
  body.setAttribute("id", bodyId);
  const collapsible = descriptor.collapsible !== false;
  /** @type {Array<() => void>} */
  const cleanups = [];
  if (collapsible) {
    const toggle = document.createElement("button");
    toggle.className = "folder-overview-panel-toggle section-disclosure-trigger disclosure-toggle";
    toggle.type = "button";
    toggle.textContent = descriptor.label;
    toggle.setAttribute("id", toggleId);
    toggle.setAttribute("aria-controls", bodyId);
    const defaultExpanded = descriptor.defaultExpanded !== false;
    const persistCollapsed = descriptor.persistCollapsed === true;
    const persistedCollapsed = persistCollapsed ? readPersistedCollapsed(mb, descriptor.id) : null;
    let expanded = persistedCollapsed !== null ? !persistedCollapsed : defaultExpanded;
    // The collapsed state is marked on the panel as well as the body: with the
    // body hidden, the heading's rule and trailing space are separating a
    // heading from the next heading rather than from any content, so the
    // heading styling keys off the panel (see overview.css).
    const applyExpanded = () => {
      toggle.setAttribute("aria-expanded", String(expanded));
      body.classList.toggle("folder-overview-panel-body-collapsed", !expanded);
      slot.classList.toggle("folder-overview-panel-collapsed", !expanded);
    };
    applyExpanded();
    const toggleDisclosure = () => {
      expanded = !expanded;
      applyExpanded();
      if (persistCollapsed) {
        writePersistedCollapsed(mb, descriptor.id, !expanded, !defaultExpanded);
      }
    };
    toggle.addEventListener("click", toggleDisclosure);
    cleanups.push(() => toggle.removeEventListener("click", toggleDisclosure));
    heading.append(toggle);
  } else {
    const label = document.createElement("span");
    label.className = "folder-overview-panel-label";
    label.textContent = descriptor.label;
    label.setAttribute("id", toggleId);
    heading.append(label);
  }
  if (descriptor.headingAction) {
    const action = descriptor.headingAction;
    const actionLink = document.createElement("a");
    actionLink.className = action.className
      ? `folder-overview-panel-action ${action.className}`
      : "folder-overview-panel-action";
    actionLink.setAttribute("href", action.href);
    actionLink.textContent = action.label;
    /** @param {Event} event */
    const onActionClick = (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (
        mouse.defaultPrevented ||
        mouse.button !== 0 ||
        mouse.metaKey ||
        mouse.ctrlKey ||
        mouse.shiftKey ||
        mouse.altKey
      ) {
        return;
      }
      if (action.viewId && typeof mb?.navigation?.open === "function") {
        mouse.preventDefault();
        const activePath = typeof getPath === "function" ? (getPath() ?? "") : "";
        const target = action.fragment
          ? { path: activePath, fragment: action.fragment }
          : { path: activePath };
        void mb.navigation.open(target, { viewId: action.viewId });
        return;
      }
      if (typeof mb?.navigation?.openRoute === "function" && mb.navigation.openRoute(action.href)) {
        mouse.preventDefault();
      }
    };
    actionLink.addEventListener("click", onActionClick);
    cleanups.push(() => actionLink.removeEventListener("click", onActionClick));
    heading.append(actionLink);
  }
  slot.setAttribute("aria-labelledby", toggleId);
  slot.append(heading, body);
  return {
    body,
    slot,
    disposeDisclosure() {
      for (const cleanup of cleanups) {
        cleanup();
      }
    },
  };
}

/** @param {HTMLElement} container @param {Array<PanelRecord>} records @param {MetabrowserPublicSdk} mb */
export function publishPrintState(container, records, mb) {
  const printable = records.some((record) => record.mounted && record.descriptor.printable);
  mb.setViewPrintState(container, {
    printable,
    profile: printable ? "document" : "plain",
    runtime: printable ? "kpress" : undefined,
  });
}

/**
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} initialContext
 * @param {MetabrowserPublicSdk} mb
 * @param {PanelRegistry} registry
 */
export function mountOverview(container, initialContext, mb, registry) {
  container.replaceChildren();
  const stack = document.createElement("div");
  stack.className = "folder-overview-stack";
  container.append(stack);
  let disposed = false;
  let suspended = false;
  let active = mb.viewState.isActive(container);
  let stale = false;
  let rereadOnReveal = false;
  let context = initialContext;
  /** @type {Promise<void> | null} */
  let initialReady = null;
  /** @type {Set<string>} */
  const dependentPaths = new Set();

  function syncRetentionMetadata() {
    dependentPaths.clear();
    for (const record of records) {
      if (!record.mounted || !record.handle?.dependentPaths) {
        continue;
      }
      for (const dep of record.handle.dependentPaths) {
        if (typeof dep === "string" && dep) {
          dependentPaths.add(dep);
        }
      }
    }
  }

  /** @type {Array<PanelRecord>} */
  const records = registry.listPanels().map((descriptor) => {
    const elements = createPanelSlot(descriptor, mb, () => context.path ?? "");
    const loading = document.createElement("div");
    loading.className = "folder-overview-loading mb-delayed-loading";
    loading.setAttribute("aria-hidden", "true");
    elements.body.append(loading);
    stack.append(elements.slot);
    return {
      descriptor,
      slot: elements.slot,
      body: elements.body,
      disposeDisclosure: elements.disposeDisclosure,
      generation: 0,
      resolveController: null,
      mountController: null,
      handle: null,
      key: null,
      retry: null,
      mounted: false,
    };
  });

  /** @param {PanelRecord} record */
  function disposeMount(record) {
    record.mountController?.abort();
    record.mountController = null;
    if (record.handle) {
      const handle = record.handle;
      record.handle = null;
      handle.dispose();
    }
    record.mounted = false;
    syncRetentionMetadata();
  }

  /** @param {PanelRecord} record @param {unknown} error */
  function renderFailure(record, error) {
    if (mb.errors.isAbortError(error) || disposed) {
      return;
    }
    const classification = record.descriptor.classifyError
      ? record.descriptor.classifyError(error)
      : mb.errors.classifyRequestError(error);
    record.body.replaceChildren();
    const failure = document.createElement("div");
    failure.className = "notice folder-overview-panel-error";
    failure.setAttribute("data-severity", "error");
    failure.setAttribute("role", "alert");
    const message = document.createElement("span");
    message.textContent = classification.message;
    failure.append(message);
    if (classification.retryable) {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "btn";
      retry.textContent = "Retry";
      const listener = () => void resolvePanel(record);
      retry.addEventListener("click", listener);
      record.retry = () => retry.removeEventListener("click", listener);
      failure.append(retry);
    }
    record.body.append(failure);
    record.slot.hidden = false;
    publishPrintState(container, records, mb);
  }

  /** @param {PanelRecord} record @param {PanelResolution} result @param {number} generation @param {boolean} reread */
  async function applyResolution(record, result, generation, reread) {
    if (disposed || generation !== record.generation) {
      return;
    }
    record.retry?.();
    record.retry = null;
    if (result === null) {
      if (record.descriptor.required) {
        disposeMount(record);
        record.key = null;
        renderFailure(record, new Error("A required Overview panel returned no content."));
      } else {
        disposeMount(record);
        record.key = null;
        record.slot.hidden = true;
      }
      publishPrintState(container, records, mb);
      return;
    }
    if (record.mounted && record.key === result.key && (!reread || record.handle?.refresh)) {
      try {
        await record.handle?.update?.(context, result.data);
        if (reread) {
          await record.handle?.refresh?.();
        }
      } catch (error) {
        disposeMount(record);
        record.key = null;
        throw error;
      }
      return;
    }
    record.slot.hidden = false;
    disposeMount(record);
    record.body.replaceChildren();
    record.key = result.key;
    const mountController = new AbortController();
    record.mountController = mountController;
    try {
      const handle = await record.descriptor.mount(record.body, context, result.data, {
        signal: mountController.signal,
      });
      // A panel can hold the Overview's first paint for data it is about to show, so the
      // section paints at the height it keeps (file-overview-panel.js).
      await handle?.ready;
      if (disposed || generation !== record.generation) {
        mountController.abort();
        handle?.dispose();
        if (record.mountController === mountController) {
          record.mountController = null;
        }
        return;
      }
      record.handle = handle || { dispose() {} };
      record.mounted = true;
      syncRetentionMetadata();
      if (suspended) {
        record.handle.suspend?.();
      }
      publishPrintState(container, records, mb);
    } catch (error) {
      mountController.abort();
      if (record.mountController === mountController) {
        record.mountController = null;
      }
      if (disposed || generation !== record.generation) {
        return;
      }
      renderFailure(record, error);
    }
  }

  /** @param {PanelRecord} record */
  async function resolvePanel(record, reread = false) {
    record.resolveController?.abort();
    const resolveController = new AbortController();
    record.resolveController = resolveController;
    const generation = ++record.generation;
    try {
      const result = await record.descriptor.resolve(context, {
        signal: resolveController.signal,
      });
      await applyResolution(record, result, generation, reread);
    } catch (error) {
      if (generation === record.generation) {
        renderFailure(record, error);
      }
    }
  }

  function reconcile(reread = false) {
    stale = false;
    rereadOnReveal = false;
    const work = Promise.all(records.map((record) => resolvePanel(record, reread))).then(() => {});
    initialReady ??= work;
    return work;
  }

  const unsubscribeContext = mb.folderContext.subscribe(initialContext.path || "", (envelope) => {
    if (context.raw === envelope) {
      return;
    }
    context = { ...context, path: envelope.path, raw: envelope };
    if (active && !suspended) {
      void reconcile();
    } else {
      stale = true;
    }
  });
  const unsubscribeActive = mb.viewState.subscribeActive(container, (nextActive) => {
    active = nextActive;
    if (active && !suspended && stale) {
      void reconcile(rereadOnReveal);
    }
  });
  if (active && records.every((record) => record.generation === 0)) {
    void reconcile();
  }
  const ready = initialReady ?? Promise.resolve();

  publishPrintState(container, records, mb);
  return Object.freeze({
    ready,
    dependentPaths,
    get preferDetached() {
      return records.some((record) => record.mounted && record.handle?.preferDetached === true);
    },
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      for (const record of records) {
        if (record.mounted) {
          record.handle?.suspend?.();
        }
      }
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      for (const record of records) {
        if (record.mounted) {
          record.handle?.resume?.();
        }
      }
      if (active && stale) {
        void reconcile(rereadOnReveal);
      }
    },
    /** @param {MetabrowserPublicRenderContext} next */
    async refresh(next) {
      context = next;
      if (active && !suspended) {
        await reconcile(true);
      } else {
        stale = true;
        rereadOnReveal = true;
      }
      return true;
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      suspended = false;
      unsubscribeActive();
      unsubscribeContext();
      for (const record of [...records].reverse()) {
        record.resolveController?.abort();
        record.retry?.();
        disposeMount(record);
        record.disposeDisclosure();
      }
      mb.setViewPrintState(container, { printable: false, profile: "plain" });
    },
  });
}

/** @param {MetabrowserPublicSdk} mb @param {PanelRegistry} registry */
export function createOverviewView(mb, registry) {
  return Object.freeze({
    /** @param {HTMLElement} container @param {{path?: string, raw?: unknown}} context */
    render: (container, context) => mountOverview(container, context, mb, registry),
  });
}
