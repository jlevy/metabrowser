// The `/pulls` wide-row page and `mb.objects` pull-request bindings (mb-tbuc).
//
// Registers the `pull-request` object type, the shared `pulls` collection, and the
// `("pull-request", "wide-row")` view (`describePullWideRow` + `paintPullWideRow`) on
// `mb.objects`. Mounted at `/pulls` inside the SDK view-header frame (`mb.mountViewHeaderFrame`)
// on `mb.objects.mountList`, sharing the Pulls tab's live controller, filter state, and
// atomic `readiness` and `changes` facet lanes so navigating between the Pulls tab and `/pulls`
// paints immediately from memory with zero duplicate polling.

import { browserRequests } from "./operational-requests.js";
import { labelChip, labelColorProperties } from "./pull-page.js";
import { readinessIcon } from "./pull-readiness.js";
import { displayState, PULL_STATES, pullStateIcon } from "./pull-state.js";
import {
  createPullsController,
  getActivePullsPanel,
  publishPullFacets,
  pullsRequest,
  repositoryName,
  subscribeActivePullsPanel,
} from "./pulls-panel.js";
import { createRowLines, PULL_FILES_SUMMARY_ROUTE } from "./row-lines.js";
import { createRowReadiness, PULL_STATUSES_ROUTE } from "./row-readiness.js";

const LABELS_ROUTE = "/api/plugin/github/labels";
const VALID_STATES = new Set(["open", "draft", "merged", "closed"]);
const FILTER_TABS = Object.freeze([
  { id: "open", label: "Open" },
  { id: "closed", label: "Closed" },
  { id: "all", label: "All" },
]);

/**
 * @typedef {{name: string, color: string | null, description: string | null}} LabelMeta
 * @typedef {{
 *   number: number,
 *   href: string,
 *   state: import("./pull-state.js").PullState,
 *   stateLabel: string,
 *   title: string,
 *   author: {
 *     name: string,
 *     login: string | null,
 *     avatarUrl: string | null,
 *     contributorId: string | null,
 *   },
 *   headLabel: string | null,
 *   baseLabel: string | null,
 *   labels: {name: string, color: string | null, style: string | null, tip: string | null}[],
 *   updatedAt: string | null,
 *   changes: {
 *     files: number | null,
 *     additions: number | null,
 *     deletions: number | null,
 *     exact: boolean,
 *   } | null,
 *   readiness: import("./pull-readiness.js").ShownReadiness | null,
 *   density: "default" | "compact",
 * }} PullWideRowDescription
 */

/** @param {unknown} value */
function nonEmptyString(value) {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** @param {unknown} raw @returns {string | null} */
function safeAvatar(raw) {
  return typeof raw === "string" && raw.startsWith("https://") ? raw : null;
}

/**
 * Strict normalizer registered for the `pull-request` object type on `mb.objects`.
 * Validates required canonical summary fields at the store boundary and freezes the shape.
 *
 * @param {unknown} raw
 * @returns {MetabrowserObjectRecord}
 */
export function normalizePullRequestObject(raw) {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    throw new TypeError("pull-request object must be a plain object");
  }
  const obj = /** @type {Record<string, any>} */ (raw);
  if (typeof obj.number !== "number" || !Number.isInteger(obj.number) || obj.number <= 0) {
    throw new TypeError("pull-request requires a positive integer number");
  }
  const state = typeof obj.state === "string" ? obj.state : displayState(obj);
  if (!VALID_STATES.has(state)) {
    throw new TypeError(`pull-request has invalid state ${String(obj.state)}`);
  }
  if (!obj.base || typeof obj.base !== "object" || typeof obj.base.ref !== "string") {
    throw new TypeError("pull-request requires base.ref");
  }
  if (!obj.head || typeof obj.head !== "object" || typeof obj.head.ref !== "string") {
    throw new TypeError("pull-request requires head.ref");
  }
  if (!Array.isArray(obj.labels)) {
    throw new TypeError("pull-request requires labels array");
  }
  return /** @type {MetabrowserObjectRecord} */ (obj);
}

/**
 * Pure description of one pull request in the `wide-row` shape (`describe` of
 * `mb.objects.registerView("pull-request", "wide-row", ...)`). Runs browserlessly and is
 * pinned by `tests/golden/cli-ui-github-pulls-page.tryscript.md`.
 *
 * @param {Record<string, any>} object
 * @param {{density?: "default" | "compact", state?: {repoName?: string | null, labels?: Map<string, LabelMeta>} | null}} [ctx]
 * @returns {PullWideRowDescription}
 */
export function describePullWideRow(object, ctx = {}) {
  const state = /** @type {import("./pull-state.js").PullState} */ (
    VALID_STATES.has(object.state) ? object.state : displayState(object)
  );
  const actor = object.actor && typeof object.actor === "object" ? object.actor : null;
  const login = nonEmptyString(actor?.login);
  const name = nonEmptyString(actor?.name) ?? login ?? "ghost";
  const repoName = ctx.state?.repoName ?? null;
  const labelMap = ctx.state?.labels ?? null;

  const baseRef = nonEmptyString(object.base?.ref);
  const headRef = nonEmptyString(object.head?.ref);
  const headRepo = nonEmptyString(object.head?.repository);
  const headLabel =
    headRef === null
      ? null
      : headRepo !== null && repoName !== null && headRepo.toLowerCase() !== repoName.toLowerCase()
        ? `${headRepo}:${headRef}`
        : headRef;

  const rawLabels = Array.isArray(object.labels) ? object.labels : [];
  const labels = rawLabels.flatMap((entry) => {
    const labelName =
      typeof entry === "string"
        ? entry
        : entry && typeof entry === "object" && typeof entry.name === "string"
          ? entry.name
          : null;
    if (!labelName) {
      return [];
    }
    const known = labelMap?.get(labelName) ?? null;
    const rawColor =
      (entry && typeof entry === "object" && typeof entry.color === "string"
        ? entry.color
        : null) ??
      known?.color ??
      null;
    const color =
      rawColor !== null && /^[0-9a-fA-F]{6}$/.test(rawColor) ? rawColor.toLowerCase() : null;
    const description =
      (entry && typeof entry === "object" && typeof entry.description === "string"
        ? entry.description
        : null) ??
      known?.description ??
      null;
    return [
      {
        name: labelName,
        color,
        style: color !== null ? labelColorProperties(color) : null,
        tip: description,
      },
    ];
  });

  const rawChanges = object.changes && typeof object.changes === "object" ? object.changes : null;
  const changes =
    rawChanges !== null &&
    (typeof rawChanges.additions === "number" ||
      typeof rawChanges.deletions === "number" ||
      typeof rawChanges.files === "number")
      ? {
          files: typeof rawChanges.files === "number" ? rawChanges.files : null,
          additions: typeof rawChanges.additions === "number" ? rawChanges.additions : null,
          deletions: typeof rawChanges.deletions === "number" ? rawChanges.deletions : null,
          exact: rawChanges.exact !== false,
        }
      : null;

  const rawReadiness =
    object.readiness && typeof object.readiness === "object" ? object.readiness : null;
  const readiness =
    rawReadiness !== null &&
    typeof rawReadiness.verdict === "string" &&
    typeof rawReadiness.tone === "string" &&
    typeof rawReadiness.label === "string"
      ? /** @type {import("./pull-readiness.js").ShownReadiness} */ ({
          verdict: rawReadiness.verdict,
          tone: rawReadiness.tone,
          label: rawReadiness.label,
        })
      : null;

  return {
    number: object.number,
    href: typeof object.href === "string" ? object.href : `/pull/${object.number}`,
    state,
    stateLabel: PULL_STATES[state].label,
    title: typeof object.title === "string" ? object.title : "",
    author: {
      name,
      login,
      avatarUrl: safeAvatar(actor?.avatar_url),
      contributorId: nonEmptyString(actor?.contributor_id),
    },
    headLabel,
    baseLabel: baseRef,
    labels,
    updatedAt: typeof object.updated_at === "string" ? object.updated_at : null,
    changes,
    readiness,
    density: ctx.density === "compact" ? "compact" : "default",
  };
}

/**
 * Paint one `wide-row` pull request into `mountList`'s four slots (`lead`, `title`, `meta`,
 * `trail`). Patches in place on `update(next)` so unchanged avatar `<img>` nodes keep their
 * identity and async `changes` / `readiness` facets fill reserved slots with zero layout shift.
 *
 * @param {MetabrowserObjectRowFrame} frame
 * @param {PullWideRowDescription} initial
 * @param {MetabrowserPublicSdk | null} mb
 * @returns {{update(next: unknown): void, dispose(): void}}
 */
export function paintPullWideRow(frame, initial, mb) {
  const doc = frame.element.ownerDocument;

  const leadWrap = doc.createElement("span");
  leadWrap.className = "github-pull-wide-state";
  frame.slots.lead.replaceChildren(leadWrap);

  const numberEl = doc.createElement("span");
  numberEl.className = "github-pull-wide-number";
  const titleText = doc.createElement("span");
  titleText.className = "github-pull-wide-title-text";
  const labelsEl = doc.createElement("span");
  labelsEl.className = "github-pull-wide-labels";
  frame.slots.title.replaceChildren(numberEl, titleText, labelsEl);

  const authorHost = doc.createElement("span");
  authorHost.className = "github-pull-wide-author";
  const branchesHost = doc.createElement("span");
  branchesHost.className = "github-pull-wide-branches";
  const ageHost = doc.createElement("span");
  ageHost.className = "github-pull-wide-age";
  frame.slots.meta.replaceChildren(authorHost, branchesHost, ageHost);

  // Reserved trailing slots: async `changes` and `readiness` facets arrive without layout shift.
  const changesHost = doc.createElement("span");
  changesHost.className = "github-pull-wide-changes";
  const readinessHost = doc.createElement("span");
  readinessHost.className = "github-pull-wide-readiness";
  frame.slots.trail.replaceChildren(changesHost, readinessHost);

  /** @type {string | null} */
  let lastState = null;
  /** @type {string | null} */
  let lastTitle = null;
  /** @type {string | null} */
  let lastAuthorKey = null;
  /** @type {string | null} */
  let lastBranchesKey = null;
  /** @type {string | null} */
  let lastLabelsKey = null;
  /** @type {string | null} */
  let lastUpdatedAt = null;
  /** @type {string | null} */
  let lastChangesKey = null;
  /** @type {string | null} */
  let lastReadinessKey = null;

  /** @param {PullWideRowDescription} desc */
  function update(desc) {
    if (desc.state !== lastState) {
      lastState = desc.state;
      leadWrap.replaceChildren(pullStateIcon(desc.state, { named: true }));
    }

    numberEl.textContent = `#${desc.number}`;

    if (desc.title !== lastTitle) {
      lastTitle = desc.title;
      if (mb && typeof mb.titleNodes === "function") {
        titleText.replaceChildren(...mb.titleNodes(desc.title));
      } else {
        titleText.textContent = desc.title;
      }
    }

    const labelsKey = desc.labels.map((l) => `${l.name}:${l.color ?? ""}`).join("\0");
    if (labelsKey !== lastLabelsKey) {
      lastLabelsKey = labelsKey;
      labelsEl.hidden = desc.labels.length === 0;
      if (desc.labels.length === 0) {
        labelsEl.replaceChildren();
      } else {
        labelsEl.replaceChildren(...desc.labels.map((label) => labelChip(label)));
      }
    }

    // Preserve the actor node and its avatar `<img>` element across live updates whenever the
    // author identity and avatar URL did not change.
    const authorKey = `${desc.author.name}\0${desc.author.avatarUrl ?? ""}`;
    if (authorKey !== lastAuthorKey) {
      lastAuthorKey = authorKey;
      if (mb && typeof mb.actorIdentity === "function") {
        authorHost.replaceChildren(
          mb.actorIdentity(desc.author.name, {
            avatar: desc.author.avatarUrl,
          }),
        );
      } else {
        const strong = doc.createElement("strong");
        strong.className = "actor-name";
        strong.textContent = desc.author.name;
        authorHost.replaceChildren(strong);
      }
    }

    const branchesKey = `${desc.headLabel ?? ""}\0${desc.baseLabel ?? ""}`;
    if (branchesKey !== lastBranchesKey) {
      lastBranchesKey = branchesKey;
      if (
        desc.headLabel &&
        desc.baseLabel &&
        desc.density !== "compact" &&
        mb &&
        typeof mb.mergeRefs === "function"
      ) {
        branchesHost.hidden = false;
        branchesHost.replaceChildren(
          mb.mergeRefs(
            { name: desc.headLabel, menu: false, copy: false },
            { name: desc.baseLabel, menu: false, copy: false },
          ),
        );
      } else {
        branchesHost.hidden = true;
        branchesHost.replaceChildren();
      }
    }

    if (desc.updatedAt !== lastUpdatedAt) {
      lastUpdatedAt = desc.updatedAt;
      const epoch = desc.updatedAt ? Date.parse(desc.updatedAt) / 1000 : Number.NaN;
      if (Number.isFinite(epoch) && mb && typeof mb.ageLabel === "function") {
        ageHost.replaceChildren(mb.ageLabel(epoch));
      } else {
        ageHost.textContent = desc.updatedAt ?? "";
      }
    }

    const changesKey = desc.changes
      ? `${desc.changes.files ?? ""}:${desc.changes.additions ?? ""}:${desc.changes.deletions ?? ""}:${desc.changes.exact}`
      : "";
    if (changesKey !== lastChangesKey) {
      lastChangesKey = changesKey;
      if (
        desc.changes &&
        mb &&
        typeof mb.changeLine === "function" &&
        typeof mb.changeLineNodes === "function"
      ) {
        const line = mb.changeLine({
          statuses: [],
          additions: desc.changes.additions,
          deletions: desc.changes.deletions,
        });
        changesHost.replaceChildren(...mb.changeLineNodes(line));
      } else if (desc.changes) {
        const parts = [];
        if (typeof desc.changes.additions === "number") {
          parts.push(`+${desc.changes.additions}`);
        }
        if (typeof desc.changes.deletions === "number") {
          parts.push(`−${desc.changes.deletions}`);
        }
        changesHost.textContent = parts.join(" ");
      } else {
        changesHost.replaceChildren();
      }
    }

    const readinessKey = desc.readiness
      ? `${desc.readiness.verdict}:${desc.readiness.tone}:${desc.readiness.label}`
      : "";
    if (readinessKey !== lastReadinessKey) {
      lastReadinessKey = readinessKey;
      const icon = readinessIcon(desc.readiness);
      if (icon !== null) {
        readinessHost.replaceChildren(icon);
      } else {
        readinessHost.replaceChildren();
      }
    }
  }

  update(initial);
  return {
    update: /** @type {(next: unknown) => void} */ (update),
    dispose() {},
  };
}

/**
 * Create a standalone pulls session when `/pulls` is opened before the Pulls sidebar tab
 * has mounted (for example on a direct cold load of `/pulls`).
 *
 * @param {MetabrowserPublicSdk} mb
 */
function createStandalonePullsSession(mb) {
  const requests = browserRequests;
  const listening = new AbortController();
  const { signal } = listening;
  const objects = mb.objects ?? null;
  let disposed = false;

  const controller = createPullsController(
    {
      objects,
      requests,
      request: (method, route, options) =>
        pullsRequest(mb.perf, method, route, {
          ...options,
          signal: options.signal ?? signal,
          reportFailure: mb.eventReports?.failure,
        }),
      schedule: (callback, delayMs) => window.setTimeout(callback, delayMs),
      cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
      now: () => Date.now(),
      isVisible: () => document.visibilityState === "visible",
      isOnline: () => window.navigator?.onLine !== false,
      formatTime: (iso) => mb.formatTimestamp(Date.parse(iso) / 1000),
      formatCount: (count) => mb.formatInteger(count),
      render() {},
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open() {},
      filterChanged() {},
    },
    { filter: "open" },
  );

  const rowLines =
    typeof mb.whenIdle !== "function"
      ? null
      : createRowLines({
          read: (numbers, readSignal) =>
            requests.readMetadata(
              (s) =>
                pullsRequest(
                  mb.perf,
                  "GET",
                  `${PULL_FILES_SUMMARY_ROUTE}?numbers=${numbers.join(",")}`,
                  {
                    signal: s,
                  },
                ),
              readSignal,
            ),
          schedule: (callback) => mb.whenIdle(callback, { timeout: 250 }),
          cancel: (cancel) => /** @type {() => void} */ (cancel)(),
          settle() {},
          isVisible: () => document.visibilityState === "visible",
          now: () => Date.now(),
          changed(numbers) {
            if (objects) {
              const source = controller.source();
              const targets = numbers ?? controller.model().rows.map((r) => r.number);
              publishPullFacets(objects, source, targets, (n) => controller.object(n));
            }
          },
        });

  const rowReadiness =
    typeof mb.whenIdle !== "function"
      ? null
      : createRowReadiness({
          requests,
          read: (numbers, readSignal) =>
            pullsRequest(mb.perf, "GET", `${PULL_STATUSES_ROUTE}?numbers=${numbers.join(",")}`, {
              signal: readSignal,
            }),
          schedule: (callback) => mb.whenIdle(callback, { timeout: 400 }),
          cancel: (cancel) => /** @type {() => void} */ (cancel)(),
          settle() {},
          isVisible: () => document.visibilityState === "visible",
          now: () => Date.now(),
          changed(numbers) {
            if (objects) {
              const source = controller.source();
              const targets = numbers ?? controller.model().rows.map((r) => r.number);
              publishPullFacets(objects, source, targets, (n) => controller.object(n));
            }
          },
        });

  const releaseRefresh = objects
    ? objects.registerRefreshPart("pulls", () => controller.refresh())
    : () => {};

  void controller.start({ shown: true });

  return {
    controller,
    rowLines,
    rowReadiness,
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      releaseRefresh();
      listening.abort();
      rowLines?.dispose();
      rowReadiness?.dispose();
      controller.dispose();
    },
  };
}

/**
 * Wrap a pulls controller as a `MetabrowserCollectionSource` for `mb.objects`.
 *
 * @param {() => ReturnType<typeof createPullsController> | null} getController
 * @param {string | null} fixedFilter
 * @returns {MetabrowserCollectionSource}
 */
export function createPullsCollectionSource(getController, fixedFilter = null) {
  /** @type {Set<() => void>} */
  const listeners = new Set();
  /** @type {(() => void) | null} */
  let unsubController = null;
  /** @type {(() => void) | null} */
  let detachSurface = null;
  /** @type {ReturnType<typeof createPullsController> | null} */
  let attached = null;

  const emit = () => {
    for (const listener of [...listeners]) {
      try {
        listener();
      } catch (error) {
        console.error("pulls collection subscriber error", error);
      }
    }
  };

  function bind() {
    const next = getController();
    if (next === attached) {
      return next;
    }
    unsubController?.();
    detachSurface?.();
    unsubController = null;
    detachSurface = null;
    attached = next;
    if (attached !== null) {
      detachSurface = attached.attachSurface();
      unsubController = attached.subscribe(emit);
    }
    return attached;
  }

  bind();

  return {
    scope: "repository",
    rows() {
      const ctrl = bind();
      if (!ctrl) {
        return [];
      }
      const listFilter = fixedFilter ?? ctrl.model().filter;
      return /** @type {MetabrowserObjectRecord[]} */ (ctrl.objects(listFilter));
    },
    freshness() {
      const ctrl = bind();
      if (!ctrl) {
        return "pending";
      }
      const model = ctrl.model();
      const refreshing =
        model.connection?.refreshing === true || model.connection?.state === "working";
      if (
        model.rows.length === 0 &&
        (model.status === "loading" || model.status === "pending" || refreshing)
      ) {
        return "pending";
      }
      if (model.status === "unavailable" || model.status === "stale") {
        return "stale";
      }
      if (model.status === "absent") {
        return "absent";
      }
      return refreshing ? "stale" : "current";
    },
    more() {
      const ctrl = bind();
      if (ctrl) {
        ctrl.reachedEnd();
      }
      return Promise.resolve();
    },
    refresh() {
      const ctrl = bind();
      if (ctrl) {
        ctrl.refresh();
      }
      return Promise.resolve();
    },
    subscribe(listener) {
      bind();
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    release() {
      unsubController?.();
      detachSurface?.();
      unsubController = null;
      detachSurface = null;
      attached = null;
      listeners.clear();
    },
  };
}

/** @type {WeakSet<MetabrowserObjectsApi>} */
const registeredStores = new WeakSet();

/**
 * Register the `pull-request` object type, the `pulls` collection, and the
 * `("pull-request", "wide-row")` view on `mb.objects`. Safe to call multiple times.
 *
 * @param {MetabrowserPublicSdk} mb
 */
export function registerPullRequestObjects(mb) {
  const objects = mb.objects;
  if (!objects || registeredStores.has(objects)) {
    return;
  }
  registeredStores.add(objects);

  objects.registerType("pull-request", {
    scope: "repository",
    normalize: normalizePullRequestObject,
  });

  objects.registerCollection("pulls", (ref) => {
    const requestedFilter =
      ref.params && typeof ref.params.state === "string" ? ref.params.state : null;
    return createPullsCollectionSource(
      () => getActivePullsPanel()?.controller ?? null,
      requestedFilter,
    );
  });

  objects.registerView("pull-request", "wide-row", {
    describe: (obj, ctx) =>
      describePullWideRow(obj, {
        density: ctx.density,
        state: /** @type {{repoName?: string | null, labels?: Map<string, LabelMeta>} | null} */ (
          ctx.state ?? null
        ),
      }),
    paint: (frame, initial) =>
      paintPullWideRow(frame, /** @type {PullWideRowDescription} */ (initial), mb),
  });
}

/**
 * Format a `MetabrowserCountParts` array as plain text for header summaries.
 *
 * @param {MetabrowserCountParts | null | undefined} parts
 * @returns {string}
 */
function formatCountPartsText(parts) {
  if (!Array.isArray(parts)) {
    return "";
  }
  return parts
    .map((part) => (typeof part === "string" ? part : part.text))
    .join("")
    .trim();
}

/**
 * Build the view-header metadata line HTML from the current controller model.
 *
 * @param {ReturnType<ReturnType<typeof createPullsController>["model"]>} model
 * @param {MetabrowserPublicSdk} mb
 * @returns {string}
 */
function buildHeaderLineHtml(model, mb) {
  const items = [];
  if (model.countSummary) {
    const total = formatCountPartsText(model.countSummary.total);
    const scope = formatCountPartsText(model.countSummary.scope);
    const text = scope ? `${total} · ${scope}` : total;
    if (text) {
      items.push(`<span class="view-header-item">${mb.escapeHtml(text)}</span>`);
    }
  }
  const refreshing = model.connection?.refreshing === true || model.connection?.state === "working";
  if (refreshing) {
    items.push('<span class="view-header-item mb-refreshing-text">Refreshing…</span>');
  }
  return items.join(
    '<span class="summary-punctuation view-header-sep" aria-hidden="true">·</span>',
  );
}

/**
 * Build the three `.tab-btn` filter tabs (`Open`, `Closed`, `All`) as real DOM buttons once
 * so live count updates never recreate the tab buttons or drop focus.
 *
 * @param {Document} doc
 * @param {(filter: string) => void} onSelect
 * @param {MetabrowserPublicSdk} mb
 */
function createFilterTabs(doc, onSelect, mb) {
  /** @type {Map<string, {button: HTMLButtonElement, count: HTMLSpanElement}>} */
  const buttons = new Map();
  const nodes = FILTER_TABS.map((tab) => {
    const button = doc.createElement("button");
    button.type = "button";
    button.className = "tab-btn";
    button.setAttribute("role", "tab");
    button.setAttribute("data-pulls-filter", tab.id);
    button.setAttribute("aria-selected", "false");
    const label = doc.createElement("span");
    label.textContent = tab.label;
    const count = doc.createElement("span");
    count.className = "github-pulls-filter-count";
    count.hidden = true;
    button.append(label, count);
    button.addEventListener("click", () => onSelect(tab.id));
    buttons.set(tab.id, { button, count });
    return button;
  });

  /**
   * @param {string} activeFilter
   * @param {Record<string, number> | null | undefined} totals
   */
  function sync(activeFilter, totals) {
    for (const tab of FILTER_TABS) {
      const entry = buttons.get(tab.id);
      if (!entry) {
        continue;
      }
      const active = tab.id === activeFilter;
      entry.button.classList.toggle("active", active);
      entry.button.setAttribute("aria-selected", active ? "true" : "false");
      const num = totals && typeof totals[tab.id] === "number" ? totals[tab.id] : null;
      if (num !== null) {
        entry.count.hidden = false;
        entry.count.textContent = ` ${mb.formatInteger(num)}`;
      } else {
        entry.count.hidden = true;
        entry.count.textContent = "";
      }
    }
  }

  return { nodes, sync };
}

/**
 * Mount the `/pulls` wide-row page in *container* (replaces the former placeholder landing).
 * Shares the Pulls tab's live controller, filter state, `mb.objects` store, and facet lanes
 * (`row-readiness.js` and `row-lines.js`), or starts a standalone session on direct `/pulls` loads.
 *
 * @param {HTMLElement} container
 * @param {Record<string, any>} _ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountPullsPage(container, _ctx, mb) {
  registerPullRequestObjects(mb);

  const doc = container.ownerDocument;
  const root = doc.createElement("div");
  root.className = "github-pulls-page";
  const headerHost = doc.createElement("div");
  headerHost.className = "github-pulls-page-header";
  const bodyHost = doc.createElement("div");
  bodyHost.className = "github-pulls-page-body";
  const listHost = doc.createElement("div");
  listHost.className = "github-pulls-page-list";
  const footHost = doc.createElement("div");
  footHost.className = "github-pulls-page-foot";
  bodyHost.append(listHost, footHost);
  root.append(headerHost, bodyHost);
  container.removeAttribute("data-preview-empty");
  container.replaceChildren(root);

  let disposed = false;
  let labelsRequested = false;
  /** @type {Map<string, LabelMeta>} */
  const labelMap = new Map();
  /** @type {{repoName: string | null, labels: Map<string, LabelMeta>}} */
  const viewState = { repoName: null, labels: labelMap };

  /** Load cached repository label colors once, only after rows with uncolored labels appear. */
  function ensureLabelColors() {
    if (labelsRequested || disposed || !mb.objects) {
      return;
    }
    const ctrl = currentController();
    if (!ctrl) {
      return;
    }
    const needsColors = ctrl
      .objects()
      .some(
        (obj) =>
          Array.isArray(obj.labels) &&
          obj.labels.some(
            (entry) =>
              entry && typeof entry === "object" && typeof entry.name === "string" && !entry.color,
          ),
      );
    if (!needsColors) {
      return;
    }
    labelsRequested = true;
    void pullsRequest(mb.perf, "GET", LABELS_ROUTE, {})
      .then((answer) => {
        if (disposed || answer.status !== 200 || !answer.body || typeof answer.body !== "object") {
          return;
        }
        const raw = /** @type {{labels?: unknown[]}} */ (answer.body).labels;
        if (!Array.isArray(raw)) {
          return;
        }
        let added = false;
        for (const item of raw) {
          if (item && typeof item === "object") {
            const entry = /** @type {Record<string, unknown>} */ (item);
            if (typeof entry.name === "string") {
              labelMap.set(entry.name, {
                name: entry.name,
                color: typeof entry.color === "string" ? entry.color : null,
                description: typeof entry.description === "string" ? entry.description : null,
              });
              added = true;
            }
          }
        }
        if (added) {
          listHandle?.sync();
        }
      })
      .catch(() => {});
  }

  let standalone = /** @type {ReturnType<typeof createStandalonePullsSession> | null} */ (null);
  let activeSession = getActivePullsPanel();
  if (activeSession === null) {
    standalone = createStandalonePullsSession(mb);
  }
  const currentSession = () => activeSession ?? standalone;
  const currentController = () => currentSession()?.controller ?? null;

  /** @type {MetabrowserViewHeaderFrameHandle | null} */
  let headerFrame = null;
  /** @type {ReturnType<typeof createFilterTabs> | null} */
  let filterTabs = null;
  /** @type {MetabrowserObjectListHandle | null} */
  let listHandle = null;
  /** @type {(() => void) | null} */
  let detachSurface = null;
  /** @type {(() => void) | null} */
  let unsubController = null;
  /** @type {MetabrowserCollectionSource | null} */
  let collectionSource = null;

  const repoCtx = window.METABROWSER_REPOSITORY_CONTEXT;
  if (repoCtx && typeof repoCtx.owner === "string" && typeof repoCtx.name === "string") {
    viewState.repoName = `${repoCtx.owner}/${repoCtx.name}`;
  }

  /** Ask `rowLines` and `rowReadiness` for the currently listed rows so facets flow into `mb.objects`. */
  function requestVisibleFacets() {
    const session = currentSession();
    const ctrl = session?.controller;
    if (!session || !ctrl) {
      return;
    }
    const model = ctrl.model();
    const source = ctrl.source();
    const slice = model.rows.slice(0, 100);
    if (slice.length === 0) {
      return;
    }
    session.rowLines?.want(
      slice.map((row) => ({ number: row.number, head: row.head })),
      source,
    );
    session.rowReadiness?.want(
      slice.map((row) => ({ number: row.number, head: row.head, state: row.state })),
      source,
    );
  }

  /** Sync header counts, filter tabs, and footer Load more button from the shared controller. */
  function syncChrome() {
    if (disposed) {
      return;
    }
    const ctrl = currentController();
    if (!ctrl) {
      return;
    }
    const model = ctrl.model();
    const repo = repositoryName(ctrl.source() ?? model.github);
    if (repo !== null) {
      viewState.repoName = repo;
    }
    if (headerFrame !== null) {
      const eyebrowHtml = viewState.repoName
        ? `<span class="file-header-path">${mb.escapeHtml(viewState.repoName)}</span>`
        : "";
      headerFrame.update({
        eyebrowHtml,
        lineHtml: buildHeaderLineHtml(model, mb),
      });
      filterTabs?.sync(model.filter, model.filterTotals);
    }
    if (model.progress !== null) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "btn github-pulls-load-more";
      btn.textContent = "Load more pull requests";
      btn.addEventListener("click", () => {
        ctrl.reachedEnd();
      });
      footHost.replaceChildren(btn);
    } else {
      footHost.replaceChildren();
    }
    requestVisibleFacets();
    ensureLabelColors();
  }

  function bindController() {
    unsubController?.();
    detachSurface?.();
    unsubController = null;
    detachSurface = null;
    const ctrl = currentController();
    if (ctrl !== null) {
      detachSurface = ctrl.attachSurface();
      unsubController = ctrl.subscribe(() => {
        syncChrome();
      });
    }
    syncChrome();
  }

  const unsubActivePanel = subscribeActivePullsPanel((next) => {
    if (disposed) {
      return;
    }
    if (next !== null && standalone !== null) {
      const currentFilter = standalone.controller.model().filter;
      standalone.dispose();
      standalone = null;
      activeSession = next;
      if (next.controller.model().filter !== currentFilter) {
        next.controller.setFilter(currentFilter);
      }
      bindController();
      listHandle?.sync();
    } else if (next === null && activeSession !== null) {
      activeSession = null;
      standalone = createStandalonePullsSession(mb);
      bindController();
      listHandle?.sync();
    }
  });

  bindController();

  // Mount SDK view-header frame and shared object list asynchronously.
  const iconEl = pullStateIcon("open", { named: false });
  const iconHtml = iconEl.outerHTML ?? "";
  const initialModel = currentController()?.model();

  const headerReady =
    typeof mb.mountViewHeaderFrame === "function"
      ? mb
          .mountViewHeaderFrame(headerHost, {
            eyebrowHtml: viewState.repoName
              ? `<span class="file-header-path">${mb.escapeHtml(viewState.repoName)}</span>`
              : "",
            iconHtml,
            title: "Pull Requests",
            lineHtml: initialModel ? buildHeaderLineHtml(initialModel, mb) : "",
            tabsHtml: " ",
            counterpart: true,
          })
          .then((frame) => {
            if (disposed) {
              frame.dispose();
              return;
            }
            headerFrame = frame;
            if (frame.slots.tabs !== null) {
              filterTabs = createFilterTabs(
                doc,
                (nextFilter) => {
                  currentController()?.setFilter(nextFilter);
                },
                mb,
              );
              frame.slots.tabs.replaceChildren(...filterTabs.nodes);
            }
            if (typeof mb.mountCounterpart === "function") {
              void mb.mountCounterpart(frame.slots.end, "/pulls");
            }
            syncChrome();
          })
          .catch((error) => {
            console.error("Failed to mount /pulls header frame", error);
          })
      : Promise.resolve();

  collectionSource = createPullsCollectionSource(currentController, null);
  const collectionHandle = /** @type {MetabrowserCollectionHandle} */ (
    Object.freeze({
      ref: { name: "pulls" },
      rows: () => collectionSource?.rows() ?? [],
      freshness: () => collectionSource?.freshness() ?? "pending",
      more: () => collectionSource?.more?.() ?? Promise.resolve(),
      refresh: () => collectionSource?.refresh?.() ?? Promise.resolve(),
      subscribe: (/** @type {() => void} */ listener) =>
        collectionSource?.subscribe(listener) ?? (() => {}),
      release: () => {
        collectionSource?.release?.();
      },
    })
  );

  const scrollRoot =
    /** @type {HTMLElement | null} */ (container.closest?.("#preview-pane")) ?? container;

  const listReady =
    mb.objects && typeof mb.objects.mountList === "function"
      ? mb.objects
          .mountList(listHost, {
            collection: collectionHandle,
            shape: "wide-row",
            activation: "enter",
            windowed: true,
            scrollRoot,
            ariaLabel: "Pull requests",
            emptyText: "No pull requests match this filter.",
            state: viewState,
            onActivate(object) {
              if (typeof object.href === "string" && mb.navigation?.open) {
                void mb.navigation.open({ path: object.href });
              } else if (typeof object.href === "string") {
                window.location.assign(object.href);
              }
            },
          })
          .then((handle) => {
            if (disposed) {
              handle.dispose();
              return;
            }
            listHandle = handle;
            requestVisibleFacets();
          })
          .catch((error) => {
            console.error("Failed to mount /pulls object list", error);
          })
      : Promise.resolve();

  void Promise.all([headerReady, listReady]);

  return Object.freeze({
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      unsubActivePanel();
      unsubController?.();
      detachSurface?.();
      listHandle?.dispose();
      collectionSource?.release?.();
      headerFrame?.dispose();
      standalone?.dispose();
      root.remove();
    },
  });
}
