// Lazy-loaded streamlined `Activity` (`Y`) root folder view: dedicated chronological Activity Feed.
//
// Starts immediately at the top with zero telemetry, releases, or branch/tag bands above it:
// - Toolbar: timeframe chips (`24h`..`All`, defaulting to `All`), branch scope (`Default branch`,
//   `All branches`), clearable contributor filter chip (`#activity&actor=...`), and freshness age.
// - Source coverage bar, honest filter chips (`counts_by_kind` + `raw_counts_by_kind`, including
//   `Comments` and conditional `Stacks`), auto-ungrouping on `Commits` and `Branches and Tags`,
//   and a subtle `Raw` (`grouped=0`) toggle under `All`.
// - Virtualized (`windowed: true`) day-grouped stream mounted on `mb.objects.mountList` rooted
//   at `#preview-pane`, verb-first wide rows with `[💬 N]` comment tallies and provenance links,
//   pre-collapsed `Associated events (N)` disclosures (inline sync + lazy `/api/updates/item`),
//   inline GitHub source-horizon dividers, automatic `mb.mountInfiniteScrollSentinel` paging
//   with pinned `anchored_now`, non-disruptive stale-update banner while scrolled down, and
//   end-of-window expansion controls.
//
// Loads `activity.css` on demand, routes `.view-header-end[data-counterpart]` to
// `view: "activity"` (`/activity`) while active, preserves avatar `<img>` nodes across repaints,
// and wires into the shell's single navigation Refresh (`refresh() => Promise<true>`).

import {
  ACTIVITY_DEFAULT_WINDOW,
  ACTIVITY_FEED_PAGE_LIMIT,
  ACTIVITY_WINDOWS,
  describeActivityView,
  describeFeedRow,
  findActivityKindGroup,
  formatActivityFragment,
  formatAgeGroupSection,
  isActivityWindow,
  parseActivityFragment,
  safeHttpUrl,
  safeRelativeHref,
  summarizeStackPlumbing,
} from "./activity-model.js";
import {
  createFolderHealthReporter,
  createGitHubNoticePainter,
  describeFolderGitHubState,
  pickWorstFolderHealth,
  retryWith,
} from "./github-notice.js";
import {
  buildActivityMemberList,
  createPreservedActorState,
  exactTimestampTip,
  headingTallyHtml,
  patchPreservedActorIdentity,
} from "./pulse-digest-rows.js";

const FIRST_PAINT_WAIT_MS = 100;
// Bounds stylesheet wait in environments where `<link>` implements `sheet` without firing `load`.
const STYLESHEET_WAIT_CAP_MS = 250;
// Scroll depth (px) past which live invalidations / 409 updates_stale surface a non-disruptive
// "New activity available" banner instead of resetting the feed back to page 1.
const SCROLLED_DOWN_THRESHOLD_PX = 120;

/** The Activity contributor filter-chip remove control glyph (matches table chips' `x` icon). */
const ACTIVITY_REMOVE_GLYPH = // Lucide `x`
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';

/** @param {MouseEvent} event @returns {boolean} */
function isPlainPrimaryClick(event) {
  return (
    !event.defaultPrevented &&
    event.button === 0 &&
    !event.metaKey &&
    !event.ctrlKey &&
    !event.shiftKey &&
    !event.altKey
  );
}

/**
 * Build a static `.git-ref` chip via `mb.refChip` for clickable feed rows (falling back cleanly
 * if a stripped browserless test mock omits `mb.refChip`).
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {string} name
 * @param {NonNullable<Parameters<MetabrowserPublicSdk["refChip"]>[1]>} options
 * @returns {HTMLElement}
 */
function createRefChipElement(mb, doc, name, options) {
  if (typeof mb.refChip === "function") {
    return mb.refChip(name, options);
  }
  const kind = options.kind === "tag" ? "tag" : options.kind === "remote" ? "remote" : "local";
  const el = doc.createElement("span");
  el.className = `git-ref git-ref-${kind}`;
  const label = doc.createElement("span");
  label.className = "git-ref-label";
  label.textContent = options.label ?? name;
  el.append(label);
  return el;
}

/**
 * Navigate to an in-app or external route from an Activity feed row, child event, comment
 * tally, or provenance link.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} rawHref
 * @param {{kind?: string | null}} [options]
 */
function navigateActivityHref(mb, rawHref, options = {}) {
  const relHref = safeRelativeHref(rawHref);
  if (relHref) {
    if (
      (relHref === "/view/" || relHref === "/view/#pulse-releases") &&
      options.kind === "release" &&
      typeof mb.navigation?.open === "function"
    ) {
      void mb.navigation.open({ path: "", fragment: "pulse-releases" }, { viewId: "pulse" });
      return;
    }
    if (typeof mb.navigation?.openRoute === "function" && mb.navigation.openRoute(relHref)) {
      return;
    }
    if (typeof location !== "undefined" && typeof location.assign === "function") {
      location.assign(relHref);
    }
    return;
  }
  const extHref = safeHttpUrl(rawHref);
  if (extHref && typeof window !== "undefined" && typeof window.open === "function") {
    window.open(extHref, "_blank", "noopener,noreferrer");
  }
}

/** @type {WeakMap<Document, {promise: Promise<void>, link: Element | null}>} */
const loadedSheets = new WeakMap();
/** @type {WeakSet<Document>} */
const settledSheets = new WeakSet();

/**
 * Activate a non-blocking `<link rel="stylesheet" media="print">` once loaded or when
 * an interactive tab render needs the stylesheet immediately.
 * @param {Element} el
 */
function activateStylesheetMedia(el) {
  if ("media" in el && /** @type {HTMLLinkElement} */ (el).media === "print") {
    /** @type {HTMLLinkElement} */ (el).media = "all";
  }
}

/**
 * Load `activity.css` once per document without adding any bytes to startup or to folders
 * that never open the Activity tab. When `options.nonBlocking` is true (T2 idle preload),
 * attaches with `media="print"` and flips to `"all"` on load so Overview paint is never blocked.
 * An interactive call (`nonBlocking !== true`) eagerly promotes any in-flight `media="print"`
 * link to `"all"`.
 *
 * @param {Document} doc
 * @param {{nonBlocking?: boolean}} [options]
 * @returns {Promise<void>}
 */
export function ensureActivityStyles(doc, options = {}) {
  const nonBlocking = options.nonBlocking === true;
  const cached = loadedSheets.get(doc);
  if (cached) {
    if (!nonBlocking && cached.link) {
      activateStylesheetMedia(cached.link);
    }
    return cached.promise;
  }
  const href = new URL("./activity.css", import.meta.url).href;
  const existing =
    typeof doc.querySelector === "function"
      ? doc.querySelector(`link[rel="stylesheet"][href="${href}"]`)
      : null;
  let failedSync = false;
  /** @type {Element | null} */
  let linkEl = null;
  /** @type {Promise<void>} */
  let pending;
  if (existing) {
    linkEl = existing;
    if (!nonBlocking) {
      activateStylesheetMedia(existing);
    }
    if (!("sheet" in existing) || /** @type {HTMLLinkElement} */ (existing).sheet) {
      activateStylesheetMedia(existing);
      settledSheets.add(doc);
      pending = Promise.resolve();
    } else {
      pending = new Promise((resolve) => {
        let done = false;
        const finish = () => {
          if (done) {
            return;
          }
          done = true;
          clearTimeout(cap);
          activateStylesheetMedia(existing);
          settledSheets.add(doc);
          resolve();
        };
        const onError = () => {
          if (done) {
            return;
          }
          done = true;
          failedSync = true;
          clearTimeout(cap);
          if (loadedSheets.get(doc)?.promise === pending) {
            loadedSheets.delete(doc);
          }
          if (typeof existing.remove === "function") {
            existing.remove();
          } else {
            existing.parentNode?.removeChild(existing);
          }
          resolve();
        };
        const cap = setTimeout(finish, STYLESHEET_WAIT_CAP_MS);
        existing.addEventListener("load", finish, { once: true });
        existing.addEventListener("error", onError, { once: true });
      });
    }
  } else if (!doc.head || typeof doc.createElement !== "function") {
    settledSheets.add(doc);
    pending = Promise.resolve();
  } else {
    const link = doc.createElement("link");
    link.rel = "stylesheet";
    link.href = href;
    linkEl = link;
    if (!("sheet" in link)) {
      doc.head.append(link);
      settledSheets.add(doc);
      pending = Promise.resolve();
    } else {
      if (nonBlocking) {
        link.media = "print";
      }
      pending = new Promise((resolve) => {
        let done = false;
        const finish = () => {
          if (done) {
            return;
          }
          done = true;
          clearTimeout(cap);
          activateStylesheetMedia(link);
          settledSheets.add(doc);
          resolve();
        };
        const onError = () => {
          if (done) {
            return;
          }
          done = true;
          failedSync = true;
          clearTimeout(cap);
          if (loadedSheets.get(doc)?.promise === pending) {
            loadedSheets.delete(doc);
          }
          if (typeof link.remove === "function") {
            link.remove();
          } else {
            link.parentNode?.removeChild(link);
          }
          resolve();
        };
        const cap = setTimeout(finish, STYLESHEET_WAIT_CAP_MS);
        link.addEventListener("load", finish, { once: true });
        link.addEventListener("error", onError, { once: true });
        doc.head.append(link);
      });
    }
  }
  if (!failedSync) {
    loadedSheets.set(doc, { promise: pending, link: linkEl });
  }
  return pending;
}

/**
 * Live getter for the cached `"github-contributors"` snapshot per object store so `"event"` and
 * `"update"` wide-row views registered once on `mb.objects` always normalize feed actors against
 * the latest cached GitHub attributions & aliases without double-registering views.
 *
 * @type {WeakMap<NonNullable<MetabrowserPublicSdk["objects"]>, () => unknown>}
 */
const feedContributorsSnapshotByStore = new WeakMap();

/**
 * @param {Window["METABROWSER_REPOSITORY_CONTEXT"] | null | undefined} repoCtx
 * @returns {boolean}
 */
function isGithubRepoRoot(repoCtx) {
  return Boolean(
    repoCtx &&
      typeof repoCtx === "object" &&
      (typeof repoCtx.served_prefix !== "string" || repoCtx.served_prefix === "") &&
      typeof repoCtx.owner === "string" &&
      repoCtx.owner.length > 0 &&
      typeof repoCtx.name === "string" &&
      repoCtx.name.length > 0,
  );
}

/**
 * Read the repository's true default branch from an already-cached `"repo-metadata"` or
 * `"git-pulse"` snapshot in `mb.objects` without issuing any extra HTTP requests.
 *
 * Never falls back to checked-out `METABROWSER_REPOSITORY_CONTEXT.branch` or
 * `METABROWSER_SOURCE_PIN.ref`, which describe the served HEAD or pinned ref rather than the
 * repository's default branch.
 *
 * @param {MetabrowserObjectsApi | null | undefined} store
 * @returns {string | null}
 */
function readCachedDefaultBranch(store) {
  if (!store) {
    return null;
  }
  if (typeof store.get === "function") {
    const rootRepo = store.get({ type: "repository", id: "root" });
    if (rootRepo && typeof rootRepo === "object") {
      const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (rootRepo));
      const standing =
        rec.standing && typeof rec.standing === "object"
          ? /** @type {Record<string, unknown>} */ (rec.standing)
          : null;
      if (typeof standing?.default_branch === "string" && standing.default_branch.trim()) {
        return standing.default_branch.trim();
      }
    }
  }
  if (typeof store.peekProjection === "function") {
    const metaSnap = store.peekProjection({ name: "repo-metadata" });
    if (metaSnap && typeof metaSnap === "object") {
      const repo = /** @type {Record<string, unknown>} */ (metaSnap).repository;
      const standing =
        repo && typeof repo === "object"
          ? /** @type {Record<string, unknown>} */ (repo).standing
          : null;
      const branch =
        standing && typeof standing === "object"
          ? /** @type {Record<string, unknown>} */ (standing).default_branch
          : null;
      if (typeof branch === "string" && branch.trim()) {
        return branch.trim();
      }
    }
    const pulseSnap = store.peekProjection({ name: "git-pulse" });
    if (pulseSnap && typeof pulseSnap === "object") {
      const branch = /** @type {Record<string, unknown>} */ (pulseSnap).default_branch;
      if (typeof branch === "string" && branch.trim()) {
        return branch.trim();
      }
    }
  }
  return null;
}

/**
 * Render one associated child `EventRow` (`<li>`) inside an expanded `Associated events (N)`
 * disclosure list.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {MetabrowserObjectRecord} childRow
 * @param {unknown} githubContributorsSnapshot
 * @returns {HTMLLIElement}
 */
function createAssociatedChildRow(mb, doc, childRow, githubContributorsSnapshot) {
  const desc = describeFeedRow(childRow, {
    formatInteger: mb.formatInteger,
    shortCommit: mb.shortCommit,
    githubContributorsSnapshot,
    repository: mb.repository,
  });

  const li = doc.createElement("li");
  li.className = "pulse-digest-item folder-activity-child-item folder-activity-associated-item";

  const hasNav = desc.href && desc.href !== "#";
  const rowEl = doc.createElement(hasNav ? "a" : "span");
  rowEl.className =
    "pulse-digest-member-row folder-activity-child-row folder-activity-associated-row";
  if (hasNav) {
    rowEl.setAttribute("href", desc.href);
    if (desc.external) {
      rowEl.setAttribute("target", "_blank");
      rowEl.setAttribute("rel", "noopener noreferrer");
    } else {
      rowEl.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!isPlainPrimaryClick(mouse)) {
          return;
        }
        mouse.preventDefault();
        navigateActivityHref(mb, desc.href, { kind: desc.kind });
      });
    }
  }

  const iconEl = doc.createElement("span");
  iconEl.className = `folder-activity-child-icon folder-activity-tone-${desc.verbTone}`;
  iconEl.setAttribute("aria-hidden", "true");
  iconEl.innerHTML = mb.pulseGlyph(desc.icon);
  rowEl.append(iconEl);

  const badgeEl =
    typeof mb.statusBadge === "function"
      ? mb.statusBadge(desc.verbLabel, {
          className: `folder-activity-kind-badge folder-activity-child-badge folder-activity-badge-${desc.verbTone}`,
          compact: true,
          doc,
        })
      : (() => {
          const el = doc.createElement("span");
          el.className = `file-header-badge file-header-badge-compact folder-activity-kind-badge folder-activity-child-badge folder-activity-badge-${desc.verbTone}`;
          el.textContent = desc.verbLabel;
          return el;
        })();
  rowEl.append(badgeEl);

  if (desc.refPill && desc.refPlacement === "title") {
    rowEl.append(
      createRefChipElement(mb, doc, desc.refPill.name, {
        label: desc.refPill.label,
        kind: desc.refPill.kind,
        menu: false,
      }),
    );
  }

  if (desc.commitSha && desc.kind === "commit") {
    const sha = doc.createElement("code");
    sha.className = "git-commit-sha";
    sha.textContent = desc.commitSha;
    rowEl.append(sha);
  }

  if (!desc.hideTitleBesideRef && desc.title) {
    const titleSpan = doc.createElement("span");
    titleSpan.className = "folder-activity-child-title";
    if (typeof mb.titleNodes === "function") {
      titleSpan.replaceChildren(...mb.titleNodes(desc.title));
    } else {
      titleSpan.textContent = desc.title;
    }
    rowEl.append(titleSpan);
  } else {
    // Keep right-aligned metadata pushed to the row end even when ref chip is the whole subject.
    const spacer = doc.createElement("span");
    spacer.className = "folder-activity-child-spacer";
    spacer.setAttribute("aria-hidden", "true");
    rowEl.append(spacer);
  }

  if (desc.commitSha && desc.kind !== "commit") {
    const sha = doc.createElement("code");
    sha.className = "git-commit-sha";
    sha.textContent = desc.commitSha;
    rowEl.append(sha);
  }

  if (desc.actorName) {
    const whoWrap = doc.createElement("span");
    whoWrap.className = "pulse-digest-member-actor folder-activity-child-actor";
    const actorState = createPreservedActorState();
    patchPreservedActorIdentity(
      mb,
      doc,
      whoWrap,
      actorState,
      {
        name: desc.actorName,
        login: desc.actorLogin,
        avatarUrl: desc.avatarUrl,
      },
      {
        className: "folder-activity-actor",
        loginClassName: "pulse-digest-actor-login",
        showLogin: true,
        loading: "eager",
      },
    );
    rowEl.append(whoWrap);
  }

  if (desc.updatedEpoch !== null) {
    rowEl.append(
      mb.ageLabel(desc.updatedEpoch, {
        style: "relative",
        className: "folder-activity-child-age",
        tip: exactTimestampTip(mb, desc.updatedEpoch),
      }),
    );
  }

  if (desc.commentCount > 0) {
    const formatted = mb.formatInteger(desc.commentCount);
    const word = desc.commentCount === 1 ? "comment" : "comments";
    const tip = `${formatted} ${word}`;
    const commentEl = doc.createElement("span");
    commentEl.className = "github-comment-count folder-activity-comment-tally";
    commentEl.setAttribute("aria-label", tip);
    commentEl.setAttribute("data-tip-text", tip);
    const commentIcon = doc.createElement("span");
    commentIcon.className = "github-inline-meta-icon folder-activity-comment-tally-icon";
    commentIcon.setAttribute("aria-hidden", "true");
    commentIcon.innerHTML = mb.pulseGlyph("messageSquare");
    const commentNum = doc.createElement("span");
    commentNum.className = "github-comment-count-num";
    commentNum.textContent = formatted;
    commentEl.append(commentIcon, commentNum);
    if (desc.conversationHref) {
      const convHref = desc.conversationHref;
      commentEl.setAttribute("data-conversation-href", convHref);
      commentEl.classList.add("folder-activity-comment-tally-link");
      commentEl.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!isPlainPrimaryClick(mouse)) {
          return;
        }
        mouse.preventDefault();
        mouse.stopPropagation();
        navigateActivityHref(mb, convHref);
      });
    }
    rowEl.append(commentEl);
  }

  if (desc.entityRef) {
    const refText = doc.createElement("span");
    refText.className = "folder-activity-child-entity-ref";
    refText.textContent = desc.entityRef;
    rowEl.append(refText);
  }

  li.append(rowEl);
  return li;
}

/** Monotonic counter for unique `aria-controls` IDs on nested stack sub-disclosures. */
let stackSubGroupSeq = 0;

/**
 * Render an expanded `Associated events (N)` tree for a parent `EventRow`.
 * For `stack-merged` / `stack-opened` rows, renders member PRs directly and sub-groups
 * transitive commits and ref creations/deletions behind a pre-collapsed nested disclosure.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Document} doc
 * @param {MetabrowserObjectRecord} parentObject
 * @param {readonly MetabrowserObjectRecord[]} associatedRows
 * @param {{
 *   githubContributorsSnapshot?: unknown,
 *   subGroupExpanded?: boolean,
 *   onSubGroupToggle?: (expanded: boolean) => void,
 * }} [options]
 * @returns {HTMLUListElement}
 */
function buildAssociatedEventsList(mb, doc, parentObject, associatedRows, options = {}) {
  const parentRec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (parentObject));
  const parentKind = typeof parentRec.kind === "string" ? parentRec.kind : "";
  const isStackParent = parentKind === "stack-merged" || parentKind === "stack-opened";
  const ghSnap = options.githubContributorsSnapshot ?? null;

  const list = doc.createElement("ul");
  list.className =
    "pulse-digest-list folder-activity-children-list folder-activity-associated-list";

  if (!isStackParent) {
    for (const child of associatedRows) {
      list.append(createAssociatedChildRow(mb, doc, child, ghSnap));
    }
    return list;
  }

  /** @type {MetabrowserObjectRecord[]} */
  const prRows = [];
  /** @type {MetabrowserObjectRecord[]} */
  const plumbingRows = [];
  for (const child of associatedRows) {
    const childRec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (child));
    const subj =
      childRec.subject && typeof childRec.subject === "object"
        ? /** @type {Record<string, unknown>} */ (childRec.subject)
        : null;
    if (subj?.type === "pull-request") {
      prRows.push(child);
    } else {
      plumbingRows.push(child);
    }
  }

  for (const prChild of prRows) {
    list.append(createAssociatedChildRow(mb, doc, prChild, ghSnap));
  }

  if (plumbingRows.length > 0) {
    const summaryLabel = summarizeStackPlumbing(plumbingRows, {
      stackKind: parentKind,
      formatInteger: mb.formatInteger,
    });
    const subLi = doc.createElement("li");
    subLi.className = "folder-activity-sub-group";

    let expanded = options.subGroupExpanded === true;
    stackSubGroupSeq += 1;
    const subListId = `folder-activity-sub-group-${stackSubGroupSeq}`;
    const subBtn = doc.createElement("button");
    subBtn.type = "button";
    subBtn.className =
      "section-disclosure-trigger disclosure-toggle folder-activity-sub-disclosure";
    subBtn.setAttribute("aria-expanded", String(expanded));
    subBtn.setAttribute("aria-controls", subListId);
    subBtn.textContent = summaryLabel;

    const subList = doc.createElement("ul");
    subList.id = subListId;
    subList.className =
      "pulse-digest-list folder-activity-children-list folder-activity-sub-children-list";
    subList.hidden = !expanded;
    if (expanded) {
      for (const child of plumbingRows) {
        subList.append(createAssociatedChildRow(mb, doc, child, ghSnap));
      }
    }

    subBtn.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      expanded = !expanded;
      subBtn.setAttribute("aria-expanded", String(expanded));
      subList.hidden = !expanded;
      if (expanded && subList.childNodes.length === 0) {
        for (const child of plumbingRows) {
          subList.append(createAssociatedChildRow(mb, doc, child, ghSnap));
        }
      }
      options.onSubGroupToggle?.(expanded);
    });

    subLi.append(subBtn, subList);
    list.append(subLi);
  }

  return list;
}

/**
 * Register `"event"` and `"update"` wide-row views on *store* once so `mb.objects.mountList`
 * paints verb-first Activity Feed rows with preserved avatar `<img>` DOM nodes across repaints.
 *
 * @param {MetabrowserPublicSdk} mb
 */
function ensureFeedObjectViews(mb) {
  const store = mb.objects;
  if (!store || typeof store.registerView !== "function") {
    return;
  }
  /** @param {MetabrowserObjectRowFrame} frame @param {import("./activity-model.js").ActivityFeedRowDescription} initial */
  const paintRow = (frame, initial) => {
    const doc = frame.element.ownerDocument ?? document;

    const iconEl = doc.createElement("span");
    iconEl.className = "folder-activity-feed-icon";
    iconEl.setAttribute("aria-hidden", "true");

    // Line 1 (verb-first): [Verb Badge] [Clean Title] [Title Ref Chip]
    // Line 2 (meta): [Actor] [into baseRef] [Meta Ref Chip] [Commit SHA] [Count] [PR Context] [Age] [💬 N] [via Parent]
    // Trailing column: upper-right `[Entity Ref (#N / Stack #N)]` aligned with Line 1, with
    // canonical `[LayersIcon 1/3]` stack pill (or stack PR count) directly below `#N` (`mb-p8gs`).
    const badgeEl =
      typeof mb.statusBadge === "function"
        ? mb.statusBadge("", { className: "folder-activity-kind-badge", doc })
        : (() => {
            const el = doc.createElement("span");
            el.className = "file-header-badge folder-activity-kind-badge";
            return el;
          })();

    const entityRefEl = doc.createElement("span");
    entityRefEl.className = "folder-activity-entity-ref";
    entityRefEl.hidden = true;

    const stackPillEl = doc.createElement("span");
    stackPillEl.className = "folder-activity-stack-pill";
    stackPillEl.hidden = true;
    const stackPillIcon = doc.createElement("span");
    stackPillIcon.className = "folder-activity-stack-icon";
    stackPillIcon.setAttribute("aria-hidden", "true");
    stackPillIcon.innerHTML = mb.pulseGlyph("layers");
    const stackPillPos = doc.createElement("span");
    stackPillPos.className = "folder-activity-stack-position";
    stackPillEl.append(stackPillIcon, stackPillPos);

    const trailCountEl = doc.createElement("span");
    trailCountEl.className = "folder-activity-trail-count";
    trailCountEl.hidden = true;

    const titleText = doc.createElement("span");
    titleText.className = "folder-activity-feed-title";

    const titleRefSlot = doc.createElement("span");
    titleRefSlot.className = "folder-activity-feed-ref";
    titleRefSlot.hidden = true;

    const targetSlot = doc.createElement("span");
    targetSlot.className = "folder-activity-feed-target";
    targetSlot.hidden = true;

    const actorSlot = doc.createElement("span");
    actorSlot.className = "folder-activity-feed-actor-slot";
    actorSlot.hidden = true;

    const metaRefSlot = doc.createElement("span");
    metaRefSlot.className = "folder-activity-feed-meta-ref";
    metaRefSlot.hidden = true;

    const shaEl = doc.createElement("code");
    shaEl.className = "git-commit-sha folder-activity-feed-sha";
    shaEl.hidden = true;

    const metaCountEl = doc.createElement("span");
    metaCountEl.className = "folder-activity-meta-count";
    metaCountEl.hidden = true;

    const pullCtxEl = doc.createElement("span");
    pullCtxEl.className = "folder-activity-pull-context";
    pullCtxEl.hidden = true;

    const commentTallyEl = doc.createElement("span");
    commentTallyEl.className = "github-comment-count folder-activity-comment-tally";
    commentTallyEl.hidden = true;
    const commentIconEl = doc.createElement("span");
    commentIconEl.className = "github-inline-meta-icon folder-activity-comment-tally-icon";
    commentIconEl.setAttribute("aria-hidden", "true");
    commentIconEl.innerHTML = mb.pulseGlyph("messageSquare");
    const commentNumEl = doc.createElement("span");
    commentNumEl.className = "github-comment-count-num";
    commentTallyEl.append(commentIconEl, commentNumEl);

    const provenanceEl = doc.createElement("span");
    provenanceEl.className = "folder-activity-provenance";
    provenanceEl.hidden = true;

    const detailEl = doc.createElement("span");
    detailEl.className = "folder-activity-feed-detail";
    detailEl.hidden = true;

    const ageSlot = doc.createElement("span");
    ageSlot.className = "folder-activity-feed-age";
    ageSlot.hidden = true;

    frame.slots.lead.replaceChildren(iconEl);
    frame.slots.title.replaceChildren(badgeEl, titleText, titleRefSlot);
    frame.slots.meta.replaceChildren(
      actorSlot,
      targetSlot,
      metaRefSlot,
      shaEl,
      metaCountEl,
      pullCtxEl,
      ageSlot,
      commentTallyEl,
      provenanceEl,
      detailEl,
    );
    frame.slots.trail.replaceChildren(entityRefEl, stackPillEl, trailCountEl);

    /** @type {string | null} */
    let activeConversationHref = null;
    /** @type {import("./activity-model.js").ActivityProvenanceLink | null} */
    let activeProvenance = null;
    /** @type {string | null} */
    let activePullCtxHref = null;
    /** @type {string | null} */
    let activeStackHref = null;

    stackPillEl.addEventListener("click", (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (!activeStackHref || !isPlainPrimaryClick(mouse)) {
        return;
      }
      mouse.preventDefault();
      mouse.stopPropagation();
      navigateActivityHref(mb, activeStackHref);
    });

    commentTallyEl.addEventListener("click", (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (!activeConversationHref || !isPlainPrimaryClick(mouse)) {
        return;
      }
      mouse.preventDefault();
      mouse.stopPropagation();
      navigateActivityHref(mb, activeConversationHref);
    });

    provenanceEl.addEventListener("click", (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (!activeProvenance || !isPlainPrimaryClick(mouse)) {
        return;
      }
      mouse.preventDefault();
      mouse.stopPropagation();
      navigateActivityHref(mb, activeProvenance.href, { kind: activeProvenance.kind });
    });

    pullCtxEl.addEventListener("click", (event) => {
      const mouse = /** @type {MouseEvent} */ (event);
      if (!activePullCtxHref || !isPlainPrimaryClick(mouse)) {
        return;
      }
      mouse.preventDefault();
      mouse.stopPropagation();
      navigateActivityHref(mb, activePullCtxHref);
    });

    const actorState = createPreservedActorState();
    let lastIcon = "";
    let lastTitleRefSig = "";
    let lastMetaRefSig = "";
    let lastTargetSig = "";
    let lastAgeEpoch = /** @type {number | null | undefined} */ (undefined);

    /** @param {import("./activity-model.js").ActivityFeedRowDescription} desc */
    function apply(desc) {
      if (desc.href && frame.element.getAttribute("href") !== desc.href) {
        frame.element.setAttribute("href", desc.href);
      }
      if (desc.external) {
        frame.element.setAttribute("target", "_blank");
        frame.element.setAttribute("rel", "noopener noreferrer");
      } else {
        frame.element.removeAttribute("target");
        frame.element.removeAttribute("rel");
      }
      if (desc.icon !== lastIcon) {
        lastIcon = desc.icon;
        iconEl.innerHTML = mb.pulseGlyph(desc.icon);
      }
      iconEl.className = `folder-activity-feed-icon folder-activity-tone-${desc.verbTone}`;

      badgeEl.textContent = desc.verbLabel;
      badgeEl.className = `file-header-badge folder-activity-kind-badge folder-activity-badge-${desc.verbTone}`;

      if (desc.entityRef) {
        entityRefEl.textContent = desc.entityRef;
        entityRefEl.hidden = false;
      } else {
        entityRefEl.textContent = "";
        entityRefEl.hidden = true;
      }

      if (!desc.hideTitleBesideRef && desc.title) {
        if (typeof mb.titleNodes === "function") {
          titleText.replaceChildren(...mb.titleNodes(desc.title));
        } else {
          titleText.textContent = desc.title;
        }
        titleText.hidden = false;
      } else {
        titleText.replaceChildren();
        titleText.hidden = true;
      }

      const titleRef = desc.refPlacement === "title" ? desc.refPill : null;
      const titleRefSig = titleRef ? `${titleRef.kind}\0${titleRef.label}` : "";
      if (titleRefSig !== lastTitleRefSig) {
        lastTitleRefSig = titleRefSig;
        if (titleRef) {
          titleRefSlot.replaceChildren(
            createRefChipElement(mb, doc, titleRef.name, {
              label: titleRef.label,
              kind: titleRef.kind,
              menu: false,
            }),
          );
          titleRefSlot.hidden = false;
        } else {
          titleRefSlot.replaceChildren();
          titleRefSlot.hidden = true;
        }
      }

      // Stack row count (`5 PRs`) sits cleanly below `Stack #N` in `slots.trail` as plain
      // count text (no invented pill box); clumped update counts (`3 pushes`) sit in `slots.meta`.
      const isStackEvent = desc.kind === "stack-merged" || desc.kind === "stack-opened";
      if (isStackEvent && desc.stackBadge) {
        trailCountEl.textContent = desc.stackBadge;
        trailCountEl.hidden = false;
      } else {
        trailCountEl.textContent = "";
        trailCountEl.hidden = true;
      }
      if (desc.type === "update" && desc.pill) {
        metaCountEl.textContent = desc.pill;
        metaCountEl.hidden = false;
      } else {
        metaCountEl.textContent = "";
        metaCountEl.hidden = true;
      }

      const targetSig = desc.baseRef ? `${desc.baseRef.kind}\0${desc.baseRef.label}` : "";
      if (targetSig !== lastTargetSig) {
        lastTargetSig = targetSig;
        if (desc.baseRef) {
          const chip = createRefChipElement(mb, doc, desc.baseRef.name, {
            label: desc.baseRef.label,
            kind: desc.baseRef.kind,
            menu: false,
          });
          targetSlot.replaceChildren(doc.createTextNode("into "), chip);
          targetSlot.hidden = false;
        } else {
          targetSlot.replaceChildren();
          targetSlot.hidden = true;
        }
      }

      const hasActor = patchPreservedActorIdentity(
        mb,
        doc,
        actorSlot,
        actorState,
        {
          name: desc.actorName,
          login: desc.actorLogin,
          avatarUrl: desc.avatarUrl,
        },
        {
          className: "folder-activity-actor",
          loginClassName: "pulse-digest-actor-login",
          showLogin: true,
          loading: "eager",
        },
      );
      actorSlot.hidden = !hasActor;

      const metaRef = desc.refPlacement === "meta" ? desc.refPill : null;
      const metaRefSig = metaRef ? `${metaRef.kind}\0${metaRef.label}` : "";
      if (metaRefSig !== lastMetaRefSig) {
        lastMetaRefSig = metaRefSig;
        if (metaRef) {
          metaRefSlot.replaceChildren(
            createRefChipElement(mb, doc, metaRef.name, {
              label: metaRef.label,
              kind: metaRef.kind,
              menu: false,
            }),
          );
          metaRefSlot.hidden = false;
        } else {
          metaRefSlot.replaceChildren();
          metaRefSlot.hidden = true;
        }
      }

      if (desc.commitSha) {
        shaEl.textContent = desc.commitSha;
        shaEl.hidden = false;
      } else {
        shaEl.textContent = "";
        shaEl.hidden = true;
      }

      // Canonical stack position pill (`[LayersIcon] 1/3`) directly below `#N` in `slots.trail`,
      // matching the PR page's stack indicator (`mb-p8gs`).
      const stackRef = !isStackEvent ? (desc.stackRef ?? null) : null;
      activeStackHref = stackRef?.href ?? null;
      if (stackRef) {
        stackPillPos.textContent = stackRef.label;
        stackPillEl.setAttribute("aria-label", stackRef.tip);
        stackPillEl.setAttribute("data-tip-text", stackRef.tip);
        stackPillEl.setAttribute("data-stack-href", stackRef.href);
        stackPillEl.hidden = false;
      } else {
        stackPillPos.textContent = "";
        stackPillEl.removeAttribute("aria-label");
        stackPillEl.removeAttribute("data-tip-text");
        stackPillEl.removeAttribute("data-stack-href");
        stackPillEl.hidden = true;
      }

      activePullCtxHref = desc.pullContextRef?.href ?? null;
      if (desc.pullContextRef) {
        pullCtxEl.textContent = desc.pullContextRef.label;
        pullCtxEl.setAttribute("data-pull-href", desc.pullContextRef.href);
        pullCtxEl.hidden = false;
      } else {
        pullCtxEl.textContent = "";
        pullCtxEl.removeAttribute("data-pull-href");
        pullCtxEl.hidden = true;
      }

      // Comment tally cue `[💬 N]` (hidden when 0 per D3/D4, clickable -> #conversation).
      activeConversationHref = desc.conversationHref;
      if (desc.commentCount > 0) {
        const formatted = mb.formatInteger(desc.commentCount);
        const word = desc.commentCount === 1 ? "comment" : "comments";
        const tip = `${formatted} ${word}`;
        commentNumEl.textContent = formatted;
        commentTallyEl.setAttribute("aria-label", tip);
        commentTallyEl.setAttribute("data-tip-text", tip);
        if (desc.conversationHref) {
          commentTallyEl.setAttribute("data-conversation-href", desc.conversationHref);
          commentTallyEl.classList.add("folder-activity-comment-tally-link");
        } else {
          commentTallyEl.removeAttribute("data-conversation-href");
          commentTallyEl.classList.remove("folder-activity-comment-tally-link");
        }
        commentTallyEl.hidden = false;
      } else {
        commentNumEl.textContent = "";
        commentTallyEl.removeAttribute("aria-label");
        commentTallyEl.removeAttribute("data-tip-text");
        commentTallyEl.removeAttribute("data-conversation-href");
        commentTallyEl.classList.remove("folder-activity-comment-tally-link");
        commentTallyEl.hidden = true;
      }

      // Provenance link (`via #42`, `via Release v0.20.0`, `via Stack #12`) on ungrouped rows.
      activeProvenance = desc.provenance;
      if (desc.provenance) {
        provenanceEl.textContent = desc.provenance.label;
        provenanceEl.setAttribute("data-provenance-href", desc.provenance.href);
        provenanceEl.hidden = false;
      } else {
        provenanceEl.textContent = "";
        provenanceEl.removeAttribute("data-provenance-href");
        provenanceEl.hidden = true;
      }

      if (desc.detailText && !desc.baseRef && !metaRef && !desc.entityRef) {
        detailEl.textContent = desc.detailText;
        detailEl.hidden = false;
      } else {
        detailEl.textContent = "";
        detailEl.hidden = true;
      }

      if (desc.updatedEpoch !== lastAgeEpoch) {
        lastAgeEpoch = desc.updatedEpoch;
        if (desc.updatedEpoch !== null) {
          ageSlot.replaceChildren(
            mb.ageLabel(desc.updatedEpoch, {
              style: "relative",
              tip: exactTimestampTip(mb, desc.updatedEpoch),
            }),
          );
          ageSlot.hidden = false;
        } else {
          ageSlot.replaceChildren();
          ageSlot.hidden = true;
        }
      }
    }

    apply(initial);
    return {
      update: apply,
      dispose() {
        actorState.identityEl = null;
        actorState.loginEl = null;
        actorState.avatarUrl = null;
      },
    };
  };

  for (const type of ["event", "update"]) {
    if (!store.getView(type, "wide-row")) {
      store.registerView(type, "wide-row", {
        describe: (obj) =>
          describeFeedRow(obj, {
            formatInteger: mb.formatInteger,
            shortCommit: mb.shortCommit,
            githubContributorsSnapshot: feedContributorsSnapshotByStore.get(store)?.() ?? null,
            repository: mb.repository,
          }),
        paint: paintRow,
      });
    }
  }
}

/**
 * Render and mount the streamlined `Activity` (`Y`) root folder view into *container*.
 *
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} _ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{
 *   isGithub?: boolean,
 *   defaultBranch?: string | null,
 *   pagePath?: string,
 *   fetch?: typeof fetch,
 *   nowMs?: number,
 *   useUtcDaySections?: boolean,
 *   initialWindow?: import("./activity-model.js").ActivityWindow,
 * }} [options]
 * @returns {Promise<Readonly<{ready: Promise<void>, refresh: () => Promise<boolean>, suspend: () => void, resume: () => void, dispose: () => void}>>}
 */
export async function renderActivityView(container, _ctx, mb, options = {}) {
  const doc = container.ownerDocument ?? document;
  const stylesReady = ensureActivityStyles(doc);
  ensureFeedObjectViews(mb);

  const repoCtx = typeof window !== "undefined" ? window.METABROWSER_REPOSITORY_CONTEXT : null;
  const isGithub =
    options.isGithub !== undefined ? options.isGithub === true : isGithubRepoRoot(repoCtx);
  /** @returns {string | null} */
  const resolveDefaultBranch = () =>
    options.defaultBranch !== undefined
      ? options.defaultBranch
      : readCachedDefaultBranch(mb.objects);

  /** @type {typeof fetch} */
  const fetchImpl = (input, init) => {
    const fn = options.fetch ?? (typeof fetch === "function" ? fetch : null);
    if (typeof fn !== "function") {
      return Promise.reject(new Error("fetch is unavailable"));
    }
    return fn(input, init);
  };

  /** @returns {string} */
  const currentPathname = () => {
    if (typeof options.pagePath === "string" && options.pagePath) {
      return options.pagePath;
    }
    if (typeof location !== "undefined" && typeof location.pathname === "string") {
      return location.pathname;
    }
    return "/view/";
  };
  const mountedPagePath = currentPathname();

  /** @returns {Element | null} */
  const findCounterpartSlot = () => {
    const sibling =
      container.parentElement && typeof container.parentElement.querySelector === "function"
        ? container.parentElement.querySelector(".view-header-end[data-counterpart]")
        : null;
    if (sibling) {
      return sibling;
    }
    return typeof doc.querySelector === "function"
      ? doc.querySelector(".view-header-end[data-counterpart]")
      : null;
  };

  /** @returns {import("./activity-model.js").ParsedActivityFragment} */
  const readCurrentFragment = () => {
    const navFrag = mb.navigation?.current?.()?.fragment;
    const parsedNav = parseActivityFragment(navFrag);
    if (parsedNav.matched) {
      return parsedNav;
    }
    const hashFrag = typeof location !== "undefined" ? location.hash : "";
    return parseActivityFragment(hashFrag);
  };

  const initialFragment = readCurrentFragment();

  // ── View state ────────────────────────────────────────────────────────
  /** @type {import("./activity-model.js").ActivityWindow} */
  let activeWindow =
    options.initialWindow && isActivityWindow(options.initialWindow)
      ? options.initialWindow
      : ACTIVITY_DEFAULT_WINDOW;
  /** @type {import("./activity-model.js").ActivityScope} */
  let activeScope = "default";
  /** @type {import("./activity-model.js").ActivityKindGroupId} */
  let activeKindGroup = "all";
  let activeRawMode = false;
  /** @type {string | null} */
  let actorFilter = initialFragment.actor;

  let disposed = false;
  let claimedCounterpart = false;
  let loadingMore = false;
  let loadedPageCount = 1;
  let staleUpdateAvailable = false;
  /** @type {Record<string, unknown> | null} */
  let lastRenderedUpdatesSnap = null;
  let pinChangedEventSeen =
    typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true;

  // ── Root DOM structure ────────────────────────────────────────────────
  const root = doc.createElement("div");
  root.className = "folder-activity";

  // Toolbar
  const filterControls = mb.filterControls;
  const toolbar = doc.createElement("div");
  toolbar.className = "folder-activity-toolbar";

  const choicesWrap = doc.createElement("div");
  choicesWrap.className = "folder-activity-toolbar-group folder-activity-choice-groups";
  let lastChoicesSig = "";

  /** @param {string | null} defaultBranch */
  function paintChoiceGroups(defaultBranch) {
    const scopeLabel = defaultBranch ? `Default branch (${defaultBranch})` : "Default branch";
    const sig = JSON.stringify([activeWindow, activeScope, scopeLabel]);
    if (sig === lastChoicesSig) {
      return;
    }
    lastChoicesSig = sig;
    if (filterControls) {
      choicesWrap.innerHTML =
        filterControls.groupHtml({
          key: "activity-window",
          select: "one",
          layout: "joined",
          label: "Time window",
          options: ACTIVITY_WINDOWS.map((w) => ({ value: w.id, label: w.label })),
          value: activeWindow,
        }) +
        filterControls.groupHtml({
          key: "activity-scope",
          select: "one",
          layout: "joined",
          label: "Branch scope",
          options: [
            { value: "default", label: scopeLabel },
            { value: "all", label: "All branches" },
          ],
          value: activeScope,
        });
    }
  }
  paintChoiceGroups(resolveDefaultBranch());

  const activeFiltersWrap = doc.createElement("div");
  activeFiltersWrap.className = "folder-activity-toolbar-group folder-activity-active-filters";
  activeFiltersWrap.hidden = true;

  const freshnessEl = doc.createElement("span");
  freshnessEl.className = "folder-activity-freshness";
  freshnessEl.hidden = true;

  const toolbarEnd = doc.createElement("div");
  toolbarEnd.className = "folder-activity-toolbar-end";
  toolbarEnd.append(activeFiltersWrap, freshnessEl);

  toolbar.append(choicesWrap, toolbarEnd);

  /** @param {import("./activity-model.js").ActivityWindow} nextWin */
  function switchWindow(nextWin) {
    if (activeWindow === nextWin) {
      return;
    }
    activeWindow = nextWin;
    acquireGhActivity();
    acquireUpdates();
    repaint();
  }

  const unbindToolbarControls = filterControls
    ? filterControls.bind(toolbar, {
        onChange(key, value, select) {
          if (select !== "one") {
            return;
          }
          if (key === "activity-window" && isActivityWindow(value)) {
            switchWindow(value);
          } else if (key === "activity-scope" && (value === "default" || value === "all")) {
            if (activeScope === value) {
              return;
            }
            activeScope = value;
            acquireUpdates();
            repaint();
          }
        },
      })
    : () => {};

  const noticeSlot = doc.createElement("div");
  noticeSlot.className = "folder-activity-notice-slot";
  noticeSlot.hidden = true;

  // Non-disruptive stale-update banner slot surfaced when live invalidations or 409 updates_stale
  // arrive while the reader is scrolled down mid-feed. Mounted only while active so zero hidden
  // `.notice` nodes sit in the DOM at rest.
  const staleBannerSlot = doc.createElement("div");
  staleBannerSlot.className = "folder-activity-stale-slot";
  staleBannerSlot.hidden = true;
  let lastStaleBannerShown = false;

  /** @param {boolean} show */
  function paintStaleBanner(show) {
    if (show === lastStaleBannerShown) {
      return;
    }
    lastStaleBannerShown = show;
    if (!show) {
      staleBannerSlot.hidden = true;
      staleBannerSlot.replaceChildren();
      return;
    }
    const banner = doc.createElement("div");
    banner.className = "notice folder-activity-stale-banner";
    banner.setAttribute("role", "status");
    const msg = doc.createElement("span");
    msg.textContent = "New activity available.";
    const btn = doc.createElement("button");
    btn.type = "button";
    btn.className = "btn folder-activity-stale-refresh";
    btn.textContent = "Refresh";
    btn.addEventListener("click", () => {
      void reloadFromTop();
    });
    banner.append(msg, btn);
    staleBannerSlot.replaceChildren(banner);
    staleBannerSlot.hidden = false;
  }

  const stateSlot = doc.createElement("div");
  stateSlot.className = "folder-activity-state-slot";
  stateSlot.hidden = true;

  const contentEl = doc.createElement("div");
  contentEl.className = "folder-activity-content";
  contentEl.hidden = true;

  // Dedicated Chronological Activity Feed (immediately at top; zero bands above it)
  const feedBand = doc.createElement("section");
  feedBand.className = "folder-activity-feed";
  feedBand.setAttribute("aria-label", "Activity feed");

  const feedHead = doc.createElement("div");
  feedHead.className = "folder-activity-feed-head";
  const feedHeading = doc.createElement("h2");
  feedHeading.className = "section-heading folder-activity-feed-heading";
  const coverageBar = doc.createElement("div");
  coverageBar.className = "folder-activity-coverage";
  coverageBar.hidden = true;
  feedHead.append(feedHeading, coverageBar);

  const kindChipsRow = doc.createElement("div");
  kindChipsRow.className = "folder-activity-kind-bar";

  const kindChipsBar = doc.createElement("div");
  kindChipsBar.className = "folder-activity-kind-chips";
  const unbindKindControls = filterControls
    ? filterControls.bind(kindChipsBar, {
        onChange(key, value, select) {
          if (select !== "one" || key !== "activity-kind" || typeof value !== "string") {
            return;
          }
          const nextKind = findActivityKindGroup(value).id;
          if (activeKindGroup === nextKind) {
            return;
          }
          activeKindGroup = nextKind;
          if (nextKind !== "all") {
            activeRawMode = false;
          }
          acquireUpdates();
          repaint();
        },
      })
    : () => {};

  const rawToggleWrap = doc.createElement("div");
  rawToggleWrap.className = "folder-activity-raw-toggle";
  const unbindRawToggle = filterControls
    ? filterControls.bind(rawToggleWrap, {
        onToggle(key, pressed) {
          if (key !== "activity-raw") {
            return;
          }
          const nextRaw = pressed === true;
          if (activeRawMode === nextRaw) {
            return;
          }
          activeRawMode = nextRaw;
          acquireUpdates();
          repaint();
        },
      })
    : () => {};

  kindChipsRow.append(kindChipsBar, rawToggleWrap);

  const feedListHost = doc.createElement("div");
  feedListHost.className = "folder-activity-feed-list-host";

  const paginationRow = doc.createElement("div");
  paginationRow.className = "folder-activity-pagination";
  paginationRow.hidden = true;
  const paginationSentinelHost = doc.createElement("div");
  paginationSentinelHost.className = "folder-activity-pagination-sentinel";
  const endFooterEl = doc.createElement("div");
  endFooterEl.className = "folder-activity-end-footer";
  endFooterEl.hidden = true;
  paginationRow.append(paginationSentinelHost, endFooterEl);

  feedBand.append(feedHead, kindChipsRow, feedListHost, paginationRow);

  const scrollRoot =
    (typeof container.closest === "function" ? container.closest("#preview-pane") : null) ??
    (typeof doc.getElementById === "function" ? doc.getElementById("preview-pane") : null);

  /** @returns {boolean} */
  function isScrolledDown() {
    const top = scrollRoot ? scrollRoot.scrollTop || 0 : container.scrollTop || 0;
    return top > SCROLLED_DOWN_THRESHOLD_PX || loadedPageCount > 1;
  }

  let canLoadMore = false;
  /** @type {string | null} */
  let loadMoreError = null;
  const paginationSentinel = mb.mountInfiniteScrollSentinel(paginationSentinelHost, {
    ...(scrollRoot ? { scroller: /** @type {HTMLElement} */ (scrollRoot) } : {}),
    label: "Loading older events",
    canLoadMore: () => canLoadMore && !staleUpdateAvailable,
    isLoading: () => loadingMore,
    hasError: () => loadMoreError !== null,
    errorMessage: () => loadMoreError ?? "Could not read the next page.",
    onLoadMore: () => loadNextFeedPage(),
    onRetry: () => loadNextFeedPage(),
    doc,
  });

  contentEl.append(feedBand);
  root.append(toolbar, noticeSlot, staleBannerSlot, stateSlot, contentEl);

  // ── Shared projection handles ─────────────────────────────────────────
  /** @type {MetabrowserProjectionHandle | null} */
  let updatesHandle = null;
  /** @type {() => void} */
  let unsubUpdates = () => {};
  let updatesKey = "";

  /** @type {MetabrowserProjectionHandle | null} */
  let ghActivityHandle = null;
  /** @type {() => void} */
  let unsubGhActivity = () => {};
  let ghActivityKey = "";
  /** @type {string | null} */
  let lastSeenGhRevision = null;
  /** @type {string | null} */
  let lastRefreshedUpdatesForGhRev = null;
  let sawGhRefreshing = false;
  let inManualRefresh = false;

  /** @type {MetabrowserProjectionHandle | null} */
  let githubContributorsHandle = null;
  if (isGithub) {
    try {
      githubContributorsHandle = mb.objects.projection({ name: "github-contributors" });
    } catch {
      githubContributorsHandle = null;
    }
  }
  const readGithubContributorsSnap = () => githubContributorsHandle?.get() ?? null;
  if (mb.objects) {
    feedContributorsSnapshotByStore.set(mb.objects, readGithubContributorsSnap);
  }
  const unsubGithubContributors = githubContributorsHandle
    ? githubContributorsHandle.subscribe(() => repaint())
    : () => {};
  const unsubRootRepo =
    options.defaultBranch === undefined && typeof mb.objects?.subscribe === "function"
      ? mb.objects.subscribe({ type: "repository", id: "root" }, () => repaint())
      : () => {};

  /** @type {() => void} */
  let resolveInitial = () => {};
  const initialSettled = new Promise((resolve) => {
    resolveInitial = () => resolve(undefined);
  });

  const healthReporter = createFolderHealthReporter(mb, "folder.activity");
  const paintNotice = createGitHubNoticePainter(
    noticeSlot,
    "notice folder-activity-notice",
    mb.savedGitHubData,
  );
  let lastStatusSig = "";
  let lastFreshnessSig = "";
  let lastActiveFiltersSig = "";
  let lastKindChipsSig = "";
  let lastRawToggleSig = "";
  let lastCoverageSig = "";
  let lastEndFooterSig = "";
  let lastFeedRowsRef = /** @type {readonly MetabrowserObjectRecord[] | null} */ (null);
  let lastFeedGhContributorsRef = /** @type {unknown} */ (null);
  let lastFeedEmptyText = "";
  let lastFeedError = /** @type {Readonly<{message: string, retryable: boolean}> | null} */ (null);
  let activeSourceHorizon =
    /** @type {import("./activity-model.js").ActivitySourceHorizon | null} */ (null);
  let lastSourceHorizonSig = "";

  // ── Reactive collection adapter for `mb.objects.mountList` ────────────
  /** @type {Set<() => void>} */
  const feedCollectionListeners = new Set();
  /** @type {readonly MetabrowserObjectRecord[]} */
  let currentFeedRows = Object.freeze([]);
  /** @type {MetabrowserFreshness} */
  let currentFeedFreshness = "pending";

  /** @type {MetabrowserCollectionHandle} */
  const feedCollection = Object.freeze({
    ref: Object.freeze({ name: "activity-updates" }),
    rows: () => currentFeedRows,
    freshness: () => currentFeedFreshness,
    error: () => updatesHandle?.error() ?? null,
    refresh: () =>
      updatesHandle ? updatesHandle.refresh().then(() => undefined) : Promise.resolve(undefined),
    more: () =>
      updatesHandle
        ? updatesHandle.refresh({ more: true }).then(() => undefined)
        : Promise.resolve(undefined),
    /** @param {() => void} listener */
    subscribe(listener) {
      feedCollectionListeners.add(listener);
      return () => {
        feedCollectionListeners.delete(listener);
      };
    },
    release() {},
  });

  function notifyFeedCollection() {
    for (const listener of [...feedCollectionListeners]) {
      listener();
    }
  }

  /** @type {MetabrowserObjectListHandle | null} */
  let feedListHandle = null;
  /** @type {Set<() => void>} */
  const activeChildDisposers = new Set();
  /** @type {Map<string, readonly MetabrowserObjectRecord[]>} */
  const associatedRowsCache = new Map();
  /** @type {Set<string>} */
  const expandedSubGroupKeys = new Set();

  /**
   * Render pre-collapsed `Associated events (N)` for an `EventRow` (synchronously when
   * inline and complete, or lazily via `GET /api/updates/item?type=event` when truncated),
   * or member summaries for a clumped `UpdateRow`.
   *
   * @param {HTMLElement} host
   * @param {MetabrowserObjectRecord} object
   * @param {Readonly<{remeasure: () => void}>} [ctx]
   * @returns {() => void}
   */
  function renderFeedChildren(host, object, ctx) {
    const remeasure = () => {
      ctx?.remeasure?.();
      feedListHandle?.remeasure?.(object);
    };
    const rowObj = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));

    if (rowObj.type === "event") {
      return renderAssociatedEventChildren(host, object, remeasure);
    }
    return renderClumpedUpdateChildren(host, object, remeasure);
  }

  /**
   * @param {HTMLElement} host
   * @param {MetabrowserObjectRecord} object
   * @param {() => void} remeasure
   * @returns {() => void}
   */
  function renderAssociatedEventChildren(host, object, remeasure) {
    const rowObj = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
    const inlineRows = Array.isArray(rowObj.associated)
      ? /** @type {MetabrowserObjectRecord[]} */ (
          rowObj.associated.filter((item) => Boolean(item && typeof item === "object"))
        )
      : [];
    const totalCount =
      typeof rowObj.associated_count === "number" && Number.isFinite(rowObj.associated_count)
        ? Math.max(inlineRows.length, Math.trunc(rowObj.associated_count))
        : inlineRows.length;
    const isTruncated = rowObj.associated_truncated === true || totalCount > inlineRows.length;

    const snapForKey = lastRenderedUpdatesSnap ?? updatesHandle?.get();
    const generationKey =
      snapForKey &&
      typeof snapForKey === "object" &&
      typeof (/** @type {Record<string, unknown>} */ (snapForKey).generation) === "string"
        ? /** @type {string} */ (/** @type {Record<string, unknown>} */ (snapForKey).generation)
        : "";
    const cacheKey = `${generationKey}\0${object.id}`;

    let closed = false;
    let subGroupExpanded = expandedSubGroupKeys.has(cacheKey);
    /** @type {readonly MetabrowserObjectRecord[] | null} */
    let loadedRows =
      !isTruncated && inlineRows.length > 0
        ? inlineRows
        : (associatedRowsCache.get(cacheKey) ?? null);
    /** @type {AbortController | null} */
    let activeController = null;
    /** @type {() => void} */
    let unsubContributors = () => {};

    const paintAssociated = () => {
      if (closed || disposed || !loadedRows) {
        return;
      }
      if (loadedRows.length === 0) {
        const empty = doc.createElement("p");
        empty.className = "folder-activity-child-empty";
        empty.textContent = "No associated events available.";
        host.replaceChildren(empty);
        remeasure();
        return;
      }
      const list = buildAssociatedEventsList(mb, doc, object, loadedRows, {
        githubContributorsSnapshot: readGithubContributorsSnap(),
        subGroupExpanded,
        onSubGroupToggle(nextExpanded) {
          subGroupExpanded = nextExpanded;
          if (nextExpanded) {
            expandedSubGroupKeys.add(cacheKey);
          } else {
            expandedSubGroupKeys.delete(cacheKey);
          }
          remeasure();
        },
      });
      host.replaceChildren(list);
      remeasure();
    };

    const bindContributors = () => {
      if (githubContributorsHandle && !closed && !disposed) {
        unsubContributors();
        unsubContributors = githubContributorsHandle.subscribe(() => {
          paintAssociated();
        });
      }
    };

    const cleanup = () => {
      if (closed) {
        return;
      }
      closed = true;
      activeChildDisposers.delete(cleanup);
      activeController?.abort();
      activeController = null;
      unsubContributors();
      unsubContributors = () => {};
    };
    activeChildDisposers.add(cleanup);

    // Inline complete associated list: paint synchronously with zero network round-trip.
    if (loadedRows !== null) {
      paintAssociated();
      bindContributors();
      return cleanup;
    }

    const fetchAssociated = () => {
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;
      const loading = mb.createLoadingProgress("missing", "Loading associated events", doc);
      host.replaceChildren(loading);
      remeasure();

      const snap = lastRenderedUpdatesSnap ?? updatesHandle?.get();
      const anchoredNow =
        snap &&
        typeof snap === "object" &&
        typeof (/** @type {Record<string, unknown>} */ (snap).anchored_now) === "number"
          ? Math.trunc(
              /** @type {number} */ (/** @type {Record<string, unknown>} */ (snap).anchored_now),
            )
          : null;

      // Omit `window` so `/api/updates/item` narrows around the item's embedded timestamp and
      // still resolves items older than `UPDATES_COMMITS_CAP`.
      const params = new URLSearchParams({
        type: "event",
        id: object.id,
        scope: activeScope,
        grouped: "1",
      });
      if (anchoredNow !== null) {
        params.set("now", String(anchoredNow));
      }
      const route = `/api/updates/item?${params.toString()}`;

      void fetchImpl(route, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: controller.signal,
      })
        .then(async (response) => {
          if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
          }
          return response.json();
        })
        .then((payload) => {
          if (closed || controller.signal.aborted || disposed) {
            return;
          }
          const rec =
            payload && typeof payload === "object"
              ? /** @type {Record<string, unknown>} */ (payload)
              : null;
          const fetched = Array.isArray(rec?.associated_events)
            ? /** @type {MetabrowserObjectRecord[]} */ (
                rec.associated_events.filter((item) => Boolean(item && typeof item === "object"))
              )
            : inlineRows;
          loadedRows = fetched;
          associatedRowsCache.set(cacheKey, fetched);
          paintAssociated();
          bindContributors();
        })
        .catch(() => {
          if (closed || controller.signal.aborted || disposed) {
            return;
          }
          const box = doc.createElement("div");
          box.className = "notice folder-activity-child-error";
          box.setAttribute("data-severity", "error");
          box.setAttribute("role", "alert");
          const msg = doc.createElement("span");
          msg.textContent = "Could not load associated events.";
          const retryBtn = doc.createElement("button");
          retryBtn.type = "button";
          retryBtn.className = "btn";
          retryBtn.textContent = "Retry";
          retryBtn.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();
            fetchAssociated();
          });
          box.append(msg, retryBtn);
          host.replaceChildren(box);
          remeasure();
        });
    };

    fetchAssociated();
    return cleanup;
  }

  /**
   * Lazily fetch `/api/updates/item` when a clumped `UpdateRow` is expanded inside the feed.
   *
   * @param {HTMLElement} host
   * @param {MetabrowserObjectRecord} object
   * @param {() => void} remeasure
   * @returns {() => void}
   */
  function renderClumpedUpdateChildren(host, object, remeasure) {
    /** @type {AbortController | null} */
    let activeController = null;
    let closed = false;
    /** @type {readonly unknown[] | null} */
    let loadedSummaries = null;
    /** @type {() => void} */
    let unsubContributors = () => {};

    const rowObj = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
    const paintMembers = () => {
      if (closed || disposed || !loadedSummaries) {
        return;
      }
      const list = buildActivityMemberList(mb, doc, loadedSummaries, {
        githubContributorsSnapshot: readGithubContributorsSnap(),
      });
      /** @type {Node[]} */
      const nodes = [list];
      if (rowObj.members_truncated === true) {
        const note = doc.createElement("p");
        note.className = "folder-activity-child-note";
        note.textContent = "Additional items in this group are omitted.";
        nodes.push(note);
      }
      host.replaceChildren(...nodes);
      remeasure();
    };

    const cleanup = () => {
      if (closed) {
        return;
      }
      closed = true;
      activeChildDisposers.delete(cleanup);
      activeController?.abort();
      activeController = null;
      unsubContributors();
      unsubContributors = () => {};
    };
    activeChildDisposers.add(cleanup);

    const fetchMembers = () => {
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;
      const loading = mb.createLoadingProgress("missing", "Loading activity details", doc);
      host.replaceChildren(loading);
      remeasure();

      const snap = lastRenderedUpdatesSnap ?? updatesHandle?.get();
      const anchoredNow =
        snap &&
        typeof snap === "object" &&
        typeof (/** @type {Record<string, unknown>} */ (snap).anchored_now) === "number"
          ? Math.trunc(
              /** @type {number} */ (/** @type {Record<string, unknown>} */ (snap).anchored_now),
            )
          : null;

      // Omit `window` so `/api/updates/item` narrows around the update bucket and resolves
      // groups older than `UPDATES_COMMITS_CAP`.
      const params = new URLSearchParams({
        type: "update",
        id: object.id,
        scope: activeScope,
      });
      if (anchoredNow !== null) {
        params.set("now", String(anchoredNow));
      }
      const route = `/api/updates/item?${params.toString()}`;

      void fetchImpl(route, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: controller.signal,
      })
        .then(async (response) => {
          if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
          }
          return response.json();
        })
        .then((payload) => {
          if (closed || controller.signal.aborted || disposed) {
            return;
          }
          const rec =
            payload && typeof payload === "object"
              ? /** @type {Record<string, unknown>} */ (payload)
              : null;
          const summaries = Array.isArray(rec?.member_summaries) ? rec.member_summaries : [];
          if (summaries.length === 0) {
            const empty = doc.createElement("p");
            empty.className = "folder-activity-child-empty";
            empty.textContent = "No member details available.";
            host.replaceChildren(empty);
            remeasure();
            return;
          }
          loadedSummaries = summaries;
          paintMembers();
          if (githubContributorsHandle) {
            unsubContributors();
            unsubContributors = githubContributorsHandle.subscribe(() => {
              paintMembers();
            });
          }
        })
        .catch(() => {
          if (closed || controller.signal.aborted || disposed) {
            return;
          }
          const box = doc.createElement("div");
          box.className = "notice folder-activity-child-error";
          box.setAttribute("data-severity", "error");
          box.setAttribute("role", "alert");
          const msg = doc.createElement("span");
          msg.textContent = "Could not load group details.";
          const retryBtn = doc.createElement("button");
          retryBtn.type = "button";
          retryBtn.className = "btn";
          retryBtn.textContent = "Retry";
          retryBtn.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();
            fetchMembers();
          });
          box.append(msg, retryBtn);
          host.replaceChildren(box);
          remeasure();
        });
    };

    fetchMembers();
    return cleanup;
  }

  /** @param {MetabrowserObjectRecord} object */
  function activateFeedRow(object) {
    const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (object));
    const kind = typeof rec.kind === "string" ? rec.kind : null;
    const desc = describeFeedRow(object, { repository: mb.repository });
    const rawHref = typeof object.href === "string" ? object.href : "";
    navigateActivityHref(mb, desc.href || rawHref, { kind });
  }

  const mountListPromise =
    typeof mb.objects?.mountList === "function"
      ? mb.objects
          .mountList(feedListHost, {
            collection: feedCollection,
            store: mb.objects,
            shape: "wide-row",
            windowed: true,
            scrollRoot: /** @type {HTMLElement | null} */ (scrollRoot),
            activation: "enter",
            ariaLabel: "Repository activity feed",
            sectionOf: (obj) =>
              formatAgeGroupSection(obj, {
                nowMs: options.nowMs,
                windows:
                  typeof window !== "undefined"
                    ? (window.METABROWSER_SETTINGS?.RECENT_WINDOW_SECONDS ?? null)
                    : null,
              }),
            dividerBefore: (obj) => {
              if (!activeSourceHorizon) {
                return null;
              }
              const key = `${obj.type}\0${obj.id}`;
              if (key !== activeSourceHorizon.beforeRowKey) {
                return null;
              }
              return {
                id: "github-activity-horizon",
                label: activeSourceHorizon.label,
              };
            },
            canExpand: (obj) => {
              const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (obj));
              if (rec.type === "event") {
                const count =
                  typeof rec.associated_count === "number" && Number.isFinite(rec.associated_count)
                    ? Math.trunc(rec.associated_count)
                    : Array.isArray(rec.associated)
                      ? rec.associated.length
                      : 0;
                return count > 0;
              }
              return rec.type === "update" && Array.isArray(rec.members) && rec.members.length > 0;
            },
            disclosureLabel: (obj) => {
              const rec = /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (obj));
              if (rec.type === "event") {
                const count =
                  typeof rec.associated_count === "number" && Number.isFinite(rec.associated_count)
                    ? Math.trunc(rec.associated_count)
                    : Array.isArray(rec.associated)
                      ? rec.associated.length
                      : 0;
                return count > 0 ? `Associated events (${mb.formatInteger(count)})` : null;
              }
              if (rec.type === "update" && Array.isArray(rec.members) && rec.members.length > 0) {
                return `Associated events (${mb.formatInteger(rec.members.length)})`;
              }
              return null;
            },
            renderChildren: renderFeedChildren,
            onActivate: (obj) => {
              activateFeedRow(obj);
            },
            renderEmpty: (el) => {
              if (lastFeedError) {
                const box = doc.createElement("div");
                box.className = "notice folder-activity-notice";
                box.setAttribute("data-severity", "error");
                box.setAttribute("role", "alert");
                const msg = doc.createElement("span");
                msg.textContent = lastFeedError.message;
                box.append(msg);
                if (lastFeedError.retryable && updatesHandle) {
                  const retryBtn = doc.createElement("button");
                  retryBtn.type = "button";
                  retryBtn.className = "btn";
                  retryBtn.textContent = "Retry";
                  retryBtn.addEventListener("click", () => {
                    void updatesHandle?.refresh().catch(() => {});
                  });
                  box.append(retryBtn);
                }
                el.replaceChildren(box);
                return;
              }
              const empty = doc.createElement("p");
              empty.className = "folder-activity-empty";
              empty.textContent = lastFeedEmptyText || "No activity in this time window.";
              el.replaceChildren(empty);
            },
          })
          .then((handle) => {
            if (disposed) {
              handle.dispose();
              return;
            }
            feedListHandle = handle;
            feedListHandle.sync();
            repaint();
          })
          .catch(() => {})
      : Promise.resolve();

  // ── Projection acquisition helpers ────────────────────────────────────
  function acquireUpdates() {
    /** @type {Record<string, string>} */
    const params = {
      window: activeWindow,
      scope: activeScope,
    };
    const group = findActivityKindGroup(activeKindGroup);
    if (group.kinds.length > 0) {
      params.kinds = group.kinds.join(",");
    }
    // Only send `grouped=0` for explicit `Raw` mode under `All`. Lower-level chips (`Commits`,
    // `Branches and Tags`) let the server auto-lift subsumption on Tier 2/3 `kinds` while
    // preserving grouped `counts_by_kind` so `All`, `Pull Requests`, and conditional `Stacks`
    // chip tallies stay stable.
    if (activeKindGroup === "all" && activeRawMode) {
      params.grouped = "0";
    }
    if (actorFilter) {
      params.actor = actorFilter;
    }
    if (ACTIVITY_FEED_PAGE_LIMIT !== 50) {
      params.limit = String(ACTIVITY_FEED_PAGE_LIMIT);
    }
    const nextKey = JSON.stringify(params);
    if (updatesHandle && nextKey === updatesKey) {
      return;
    }
    associatedRowsCache.clear();
    expandedSubGroupKeys.clear();
    loadingMore = false;
    loadMoreError = null;
    loadedPageCount = 1;
    staleUpdateAvailable = false;
    lastRenderedUpdatesSnap = null;
    paginationSentinel.sync();
    unsubUpdates();
    updatesHandle?.release();
    updatesKey = nextKey;
    updatesHandle = mb.objects.projection({ name: "updates", params });
    unsubUpdates = updatesHandle.subscribe(() => {
      handleUpdatesNotification();
      handleGhActivitySettlement();
      repaint();
    });
    handleGhActivitySettlement();
  }

  /**
   * Handle live scope invalidation (`freshness === "absent"` while we already rendered rows)
   * without blanking the scrolled feed back to page 1.
   */
  function handleUpdatesNotification() {
    if (disposed || !updatesHandle) {
      return;
    }
    const snap = updatesHandle.get();
    if (snap && typeof snap === "object") {
      const rec = /** @type {Record<string, unknown>} */ (snap);
      const isNewSnap = rec !== lastRenderedUpdatesSnap;
      lastRenderedUpdatesSnap = rec;
      if (isNewSnap) {
        staleUpdateAvailable = rec.stale_update_available === true;
      }
      return;
    }
    // Live scope invalidation cleared `updatesHandle.get()` while we already painted data.
    if (lastRenderedUpdatesSnap !== null && updatesHandle.freshness() === "absent") {
      if (isScrolledDown()) {
        staleUpdateAvailable = true;
      } else if (!inManualRefresh && !pinChangedEventSeen) {
        void updatesHandle.refresh().catch(() => {});
      }
    }
  }

  function acquireGhActivity() {
    if (!isGithub) {
      return;
    }
    const params = { window: activeWindow };
    const nextKey = JSON.stringify(params);
    if (ghActivityHandle && nextKey === ghActivityKey) {
      return;
    }
    unsubGhActivity();
    ghActivityHandle?.release();
    ghActivityKey = nextKey;
    lastSeenGhRevision = null;
    sawGhRefreshing = false;
    ghActivityHandle = mb.objects.projection({ name: "github-activity", params });
    unsubGhActivity = ghActivityHandle.subscribe(() => {
      handleGhActivitySettlement();
      repaint();
    });
  }

  /**
   * Automatically refresh `"updates"` once whenever `"github-activity"` settles with a newer
   * content-derived `revision` (or arrives already `"current"` while `"updates"` still reports
   * `github-activity` as non-ready). When the reader is scrolled down mid-feed, surface the
   * non-disruptive `"New activity available"` banner instead of yanking scroll depth back to
   * page 1.
   */
  function handleGhActivitySettlement() {
    if (!isGithub || disposed || !ghActivityHandle) {
      return;
    }
    const ghFreshness = ghActivityHandle.freshness();
    if (ghFreshness === "pending") {
      return;
    }
    const snap = ghActivityHandle.get();
    if (!snap || typeof snap !== "object") {
      if (ghFreshness === "refreshing") {
        sawGhRefreshing = true;
      }
      return;
    }
    const rec = /** @type {Record<string, unknown>} */ (snap);
    if (rec.refreshing === true || ghFreshness === "refreshing") {
      const shown = typeof rec.revision === "string" && rec.revision ? rec.revision : null;
      if (rec.refreshing !== true && lastSeenGhRevision === null && shown !== null) {
        lastSeenGhRevision = shown;
      }
      sawGhRefreshing = true;
      return;
    }
    const rev = typeof rec.revision === "string" && rec.revision ? rec.revision : null;
    if (!rev) {
      sawGhRefreshing = false;
      return;
    }
    const prevRev = lastSeenGhRevision;
    lastSeenGhRevision = rev;
    if (inManualRefresh) {
      sawGhRefreshing = false;
      return;
    }
    if (rec.state === "stale" && !sawGhRefreshing) {
      return;
    }
    const updatesSnap = updatesHandle?.get() ?? lastRenderedUpdatesSnap;
    const updatesHasPendingGh = Boolean(
      updatesSnap &&
        typeof updatesSnap === "object" &&
        Array.isArray(/** @type {Record<string, unknown>} */ (updatesSnap).sources) &&
        /** @type {Array<Record<string, unknown>>} */ (
          /** @type {Record<string, unknown>} */ (updatesSnap).sources
        ).some((s) => s && s.id === "github-activity" && s.state !== "ready"),
    );
    const settledFromRefresh =
      sawGhRefreshing &&
      (prevRev === null || rev !== prevRev || (rec.state === "current" && updatesHasPendingGh));
    const revChanged = prevRev !== null && rev !== prevRev;
    const currentAheadOfUpdates = rec.state === "current" && updatesHasPendingGh;
    const revKey = `${updatesKey}\0${rev}`;
    const shouldRefreshUpdates =
      revKey !== lastRefreshedUpdatesForGhRev &&
      (settledFromRefresh || revChanged || currentAheadOfUpdates);
    sawGhRefreshing = false;
    if (shouldRefreshUpdates && updatesHandle && !pinChangedEventSeen) {
      lastRefreshedUpdatesForGhRev = revKey;
      if (isScrolledDown() && lastRenderedUpdatesSnap !== null) {
        staleUpdateAvailable = true;
      } else {
        void updatesHandle.refresh().catch(() => {});
      }
    }
  }

  async function reloadFromTop() {
    if (disposed || !updatesHandle) {
      return;
    }
    staleUpdateAvailable = false;
    loadMoreError = null;
    loadedPageCount = 1;
    if (scrollRoot) {
      scrollRoot.scrollTop = 0;
    }
    repaint();
    await updatesHandle.refresh().catch(() => undefined);
    if (!disposed) {
      repaint();
    }
  }

  async function loadNextFeedPage() {
    if (disposed || loadingMore || staleUpdateAvailable || !updatesHandle) {
      return;
    }
    const handle = updatesHandle;
    const snap = handle.get() ?? lastRenderedUpdatesSnap;
    const rec =
      snap && typeof snap === "object" ? /** @type {Record<string, unknown>} */ (snap) : null;
    const nextAfter =
      typeof rec?.next_after === "string" && rec.next_after.length > 0 ? rec.next_after : null;
    if (!nextAfter) {
      return;
    }
    const prevGeneration =
      typeof rec?.generation === "string" && rec.generation.length > 0 ? rec.generation : null;
    const prevCount = Array.isArray(rec?.rows) ? rec.rows.length : 0;
    const scrolledDeep = isScrolledDown();
    loadingMore = true;
    loadMoreError = null;
    paginationSentinel.sync();
    try {
      const refreshed = await handle.refresh({
        after: nextAfter,
        preserveOnStale: scrolledDeep,
      });
      if (
        !disposed &&
        !inManualRefresh &&
        updatesHandle === handle &&
        refreshed &&
        typeof refreshed === "object" &&
        refreshed === handle.get()
      ) {
        const afterRec = /** @type {Record<string, unknown>} */ (refreshed);
        if (afterRec.stale_update_available === true) {
          staleUpdateAvailable = true;
          return;
        }
        const afterGeneration =
          typeof afterRec.generation === "string" && afterRec.generation.length > 0
            ? afterRec.generation
            : null;
        const afterCount = Array.isArray(afterRec.rows) ? afterRec.rows.length : 0;
        const freshAfter =
          typeof afterRec.next_after === "string" && afterRec.next_after.length > 0
            ? afterRec.next_after
            : null;
        if (afterCount > prevCount) {
          loadedPageCount += 1;
        } else if (
          !scrolledDeep &&
          prevGeneration !== null &&
          afterGeneration !== null &&
          afterGeneration !== prevGeneration &&
          afterCount <= prevCount &&
          freshAfter !== null &&
          freshAfter !== nextAfter
        ) {
          // Near the top of page 1: silently recover from 409 updates_stale by fetching page 2
          // against the fresh generation cursor.
          const retried = await handle.refresh({ after: freshAfter });
          if (
            !disposed &&
            updatesHandle === handle &&
            retried &&
            typeof retried === "object" &&
            Array.isArray(/** @type {Record<string, unknown>} */ (retried).rows) &&
            /** @type {unknown[]} */ (/** @type {Record<string, unknown>} */ (retried).rows)
              .length > afterCount
          ) {
            loadedPageCount += 1;
          }
        }
      }
    } catch {
      if (!disposed && updatesHandle === handle) {
        loadMoreError = "Could not read the next page.";
      }
    } finally {
      if (!disposed && updatesHandle === handle) {
        loadingMore = false;
        repaint();
      }
    }
  }

  /** @param {string | null} nextActor */
  function setActorFilter(nextActor) {
    if (actorFilter === nextActor) {
      return;
    }
    actorFilter = nextActor;
    if (typeof mb.navigation?.open === "function") {
      void mb.navigation
        .open(
          { path: "", fragment: formatActivityFragment({ actor: actorFilter }) },
          { replace: true, viewId: "activity" },
        )
        .catch(() => {});
    }
    acquireUpdates();
    repaint();
  }

  // ── Painters ──────────────────────────────────────────────────────────
  /** @param {import("./activity-model.js").ActivityViewDescription["freshness"]} freshness */
  function paintFreshness(freshness) {
    const sig = JSON.stringify(freshness);
    if (sig === lastFreshnessSig) {
      return;
    }
    lastFreshnessSig = sig;
    if (freshness.updatedEpoch === null) {
      freshnessEl.hidden = true;
      freshnessEl.replaceChildren();
      return;
    }
    const age = mb.ageLabel(freshness.updatedEpoch, {
      style: "relative",
      className: "folder-activity-freshness-age",
      tip: exactTimestampTip(mb, freshness.updatedEpoch),
    });
    freshnessEl.replaceChildren(doc.createTextNode("Updated "), age);
    freshnessEl.hidden = false;
  }

  /** @param {import("./activity-model.js").ActivityViewDescription} desc */
  function paintActiveFilterChips(desc) {
    const sig = JSON.stringify([desc.actorFilter, desc.actorLabel]);
    if (sig === lastActiveFiltersSig) {
      return;
    }
    lastActiveFiltersSig = sig;
    /** @type {Node[]} */
    const chips = [];
    if (desc.actorFilter && desc.actorLabel) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "chip folder-activity-filter-chip folder-activity-actor-chip";
      btn.setAttribute("data-active", "true");
      btn.setAttribute("aria-label", `Clear contributor filter ${desc.actorLabel}`);
      const labelEl = doc.createElement("span");
      labelEl.textContent = `Contributor: ${desc.actorLabel}`;
      const removeEl = doc.createElement("span");
      removeEl.className = "folder-activity-chip-remove";
      removeEl.setAttribute("aria-hidden", "true");
      removeEl.innerHTML = ACTIVITY_REMOVE_GLYPH;
      btn.append(labelEl, removeEl);
      btn.addEventListener("click", () => {
        setActorFilter(null);
      });
      chips.push(btn);
    }
    activeFiltersWrap.replaceChildren(...chips);
    activeFiltersWrap.hidden = chips.length === 0;
  }

  /** @param {import("./activity-model.js").ActivityEndOfWindow} endOfWindow @param {boolean} show */
  function paintEndFooter(endOfWindow, show) {
    const sig = JSON.stringify([show, endOfWindow]);
    if (sig === lastEndFooterSig) {
      return;
    }
    lastEndFooterSig = sig;
    if (!show) {
      endFooterEl.hidden = true;
      endFooterEl.replaceChildren();
      return;
    }
    const labelEl = doc.createElement("span");
    labelEl.className = "folder-activity-end-label";
    labelEl.textContent = endOfWindow.label;
    /** @type {Node[]} */
    const nodes = [labelEl];
    if (endOfWindow.nextWindow && endOfWindow.nextWindowLabel) {
      const nextWin = endOfWindow.nextWindow;
      const nextBtn = doc.createElement("button");
      nextBtn.type = "button";
      nextBtn.className = "btn folder-activity-window-expand";
      nextBtn.setAttribute("data-expand-window", nextWin);
      nextBtn.textContent =
        nextWin === "all" ? "Show all history" : `Switch to ${endOfWindow.nextWindowLabel}`;
      nextBtn.addEventListener("click", () => {
        switchWindow(nextWin);
      });
      nodes.push(nextBtn);
    }
    if (endOfWindow.showAllAction) {
      const allBtn = doc.createElement("button");
      allBtn.type = "button";
      allBtn.className = "btn folder-activity-window-expand";
      allBtn.setAttribute("data-expand-window", "all");
      allBtn.textContent = "Show all history";
      allBtn.addEventListener("click", () => {
        switchWindow("all");
      });
      nodes.push(allBtn);
    }
    endFooterEl.replaceChildren(...nodes);
    endFooterEl.hidden = false;
  }

  /**
   * @param {import("./activity-model.js").ActivityViewDescription["feed"]} feed
   * @param {import("./activity-model.js").ActivityViewDescription} viewDesc
   */
  function paintFeedBand(feed, viewDesc) {
    const totalCount = feed.kindChips.find((c) => c.id === "all")?.count ?? 0;
    feedHeading.innerHTML = headingTallyHtml(
      "Activity Feed",
      totalCount > 0 ? mb.formatInteger(totalCount) : null,
    );

    const coverageSig = JSON.stringify([feed.coverageSummary, feed.coverage]);
    if (coverageSig !== lastCoverageSig) {
      lastCoverageSig = coverageSig;
      if (feed.coverageSummary) {
        coverageBar.textContent = feed.coverageSummary;
        coverageBar.hidden = false;
      } else {
        coverageBar.textContent = "";
        coverageBar.hidden = true;
      }
    }

    const chipsSig = JSON.stringify(feed.kindChips);
    if (chipsSig !== lastKindChipsSig) {
      lastKindChipsSig = chipsSig;
      if (filterControls) {
        kindChipsBar.innerHTML = filterControls.groupHtml({
          key: "activity-kind",
          select: "one",
          layout: "wrap",
          label: "Filter activity by kind",
          className: "folder-activity-kind-group",
          options: feed.kindChips.map((chip) => ({
            value: chip.id,
            label: chip.label,
            tally: chip.count > 0 ? mb.formatInteger(chip.count) : undefined,
            className: "folder-activity-kind-chip",
          })),
          value: activeKindGroup,
        });
      }
    }

    const rawToggleSig = JSON.stringify([viewDesc.showRawToggle, viewDesc.rawMode]);
    if (rawToggleSig !== lastRawToggleSig) {
      lastRawToggleSig = rawToggleSig;
      rawToggleWrap.hidden = !viewDesc.showRawToggle;
      if (filterControls && viewDesc.showRawToggle) {
        rawToggleWrap.innerHTML = filterControls.toggleHtml({
          key: "activity-raw",
          label: "Raw",
          pressed: viewDesc.rawMode,
          className: "folder-activity-raw-chip",
          tip: "Show ungrouped raw Git and GitHub events",
        });
      }
    }

    const horizonSig = JSON.stringify(feed.sourceHorizon);
    const horizonChanged = horizonSig !== lastSourceHorizonSig;
    lastSourceHorizonSig = horizonSig;
    activeSourceHorizon = feed.sourceHorizon;

    const ghContributorsSnap = readGithubContributorsSnap();
    const nextFreshness = feed.loading
      ? "pending"
      : feed.error
        ? "error"
        : (updatesHandle?.freshness() ?? "current");
    const shouldNotify =
      feed.rows !== lastFeedRowsRef ||
      ghContributorsSnap !== lastFeedGhContributorsRef ||
      nextFreshness !== currentFeedFreshness ||
      feed.emptyText !== lastFeedEmptyText ||
      horizonChanged ||
      JSON.stringify(feed.error) !== JSON.stringify(lastFeedError);

    lastFeedRowsRef = feed.rows;
    lastFeedGhContributorsRef = ghContributorsSnap;
    currentFeedRows = feed.rows;
    currentFeedFreshness = nextFreshness;
    lastFeedEmptyText = feed.emptyText;
    lastFeedError = feed.error;

    if (shouldNotify) {
      notifyFeedCollection();
    }

    canLoadMore = Boolean(feedListHandle && feed.hasMore);
    const showEndFooter = Boolean(
      !canLoadMore && !loadingMore && loadMoreError === null && feed.rows.length > 0,
    );
    paintEndFooter(feed.endOfWindow, showEndFooter);
    paginationRow.hidden = !(canLoadMore || loadingMore || loadMoreError !== null || showEndFooter);
    paginationSentinel.sync();
  }

  function repaint() {
    if (disposed) {
      return;
    }
    const pinStale =
      pinChangedEventSeen ||
      (typeof window !== "undefined" && window.MetabrowserSourcePinGuard?.hasChanged?.() === true);
    const liveUpdatesSnap = updatesHandle?.get() ?? null;
    if (liveUpdatesSnap && typeof liveUpdatesSnap === "object") {
      lastRenderedUpdatesSnap = /** @type {Record<string, unknown>} */ (liveUpdatesSnap);
    }
    // Keep rendering the last loaded snapshot when scrolled down during a live scope
    // invalidation so scroll depth and loaded pages are never wiped out from under the reader.
    const updatesSnap =
      liveUpdatesSnap ??
      (staleUpdateAvailable && lastRenderedUpdatesSnap ? lastRenderedUpdatesSnap : null);
    const ghSnap = ghActivityHandle?.get() ?? null;
    const ghContributorsSnap = readGithubContributorsSnap();

    const updatesError =
      updatesHandle?.error() ?? (updatesHandle?.freshness() === "error" ? true : null);
    const ghError = ghActivityHandle
      ? (ghActivityHandle.error() ?? (ghActivityHandle.freshness() === "error" ? true : null))
      : null;
    const updatesLoading = Boolean(
      updatesHandle &&
        (updatesHandle.freshness() === "pending" || updatesHandle.freshness() === "absent") &&
        !updatesSnap,
    );

    const desc = describeActivityView(
      updatesSnap,
      ghSnap,
      {
        window: activeWindow,
        scope: activeScope,
        kindGroup: activeKindGroup,
        actorFilter,
        rawMode: activeRawMode,
      },
      {
        isGithub,
        defaultBranch: resolveDefaultBranch(),
        githubContributorsSnapshot: ghContributorsSnap,
        updatesError,
        ghError,
        updatesLoading,
        githubInFlight: ghActivityHandle
          ? mb.refreshWork(ghActivityHandle).state === "in_flight"
          : false,
        pinStale,
        staleUpdateAvailable,
      },
    );

    paintChoiceGroups(desc.defaultBranch);
    paintActiveFilterChips(desc);
    paintFreshness(desc.freshness);
    paintNotice(desc.githubNotice, retryWith(ghActivityHandle));
    paintStaleBanner(desc.staleUpdateAvailable);

    if (desc.status === "not_repo") {
      healthReporter.update(null, { isGithub: false });
    } else {
      const contribObj =
        ghContributorsSnap && typeof ghContributorsSnap === "object"
          ? /** @type {Record<string, unknown>} */ (ghContributorsSnap)
          : null;
      const contribError = githubContributorsHandle
        ? (githubContributorsHandle.error() ??
          (githubContributorsHandle.freshness() === "error" ? true : null))
        : null;
      const contribHealth = isGithub
        ? describeFolderGitHubState(contribObj, {
            isGithub,
            pinStale,
            hasLocalData: true,
            hasCachedData: contribObj?.state === "current" || contribObj?.state === "stale",
            error: contribError,
            fallbackText: "Could not load GitHub contributor profiles.",
          }).health
        : null;
      healthReporter.update(pickWorstFolderHealth(desc.githubHealth, contribHealth), {
        isGithub,
        refreshing: desc.freshness.refreshing,
      });
    }

    if (desc.status === "loading") {
      contentEl.hidden = true;
      if (lastStatusSig !== "loading") {
        lastStatusSig = "loading";
        const loading = mb.createLoadingProgress("missing", "Loading repository activity", doc);
        loading.classList.add("folder-activity-loading");
        stateSlot.replaceChildren(loading);
      }
      stateSlot.hidden = false;
      return;
    }

    if (desc.status === "not_repo") {
      contentEl.hidden = true;
      if (lastStatusSig !== "not_repo") {
        lastStatusSig = "not_repo";
        const empty = doc.createElement("p");
        empty.className = "folder-activity-empty";
        empty.textContent = "This folder is not a Git repository.";
        stateSlot.replaceChildren(empty);
      }
      stateSlot.hidden = false;
      resolveInitial();
      return;
    }

    if (desc.status === "error") {
      contentEl.hidden = true;
      const sig = JSON.stringify(["error", desc.errorMessage, desc.errorRetryable]);
      if (lastStatusSig !== sig) {
        lastStatusSig = sig;
        const alert = doc.createElement("div");
        alert.className = "notice folder-activity-notice";
        alert.setAttribute("data-severity", "error");
        alert.setAttribute("role", "alert");
        const msg = doc.createElement("span");
        msg.textContent = desc.errorMessage ?? "Could not load repository activity.";
        alert.append(msg);
        if (desc.errorRetryable && updatesHandle) {
          const retry = doc.createElement("button");
          retry.type = "button";
          retry.className = "btn";
          retry.textContent = "Retry";
          retry.addEventListener("click", () => {
            void updatesHandle?.refresh().catch(() => {});
          });
          alert.append(retry);
        }
        stateSlot.replaceChildren(alert);
      }
      stateSlot.hidden = false;
      resolveInitial();
      return;
    }

    lastStatusSig = "";
    stateSlot.hidden = true;
    stateSlot.replaceChildren();
    contentEl.hidden = false;

    paintFeedBand(desc.feed, desc);
    resolveInitial();
  }

  // ── Counterpart URL switching while active ────────────────────────────
  /** @param {boolean} active */
  const handleActiveChange = (active) => {
    if (disposed) {
      return;
    }
    if (active) {
      paginationSentinel.sync();
    }
    const slot = findCounterpartSlot();
    if (!slot || typeof mb.mountCounterpart !== "function") {
      return;
    }
    if (active) {
      claimedCounterpart = true;
      void mb.mountCounterpart(slot, currentPathname(), { view: "activity" });
    } else if (claimedCounterpart) {
      claimedCounterpart = false;
      void mb.mountCounterpart(slot, currentPathname(), { releaseView: "activity" });
    }
  };
  const unsubActive =
    typeof mb.viewState?.subscribeActive === "function"
      ? mb.viewState.subscribeActive(container, handleActiveChange)
      : () => {};

  let suspended = false;
  let pinChangedWhileSuspended = false;

  function isHostSuspendedOrDetached() {
    if (suspended || container.isConnected === false) {
      return true;
    }
    if (typeof container.closest === "function") {
      try {
        if (
          container.closest(
            '[data-surface-state="suspended"], [data-surface-state="staged"], [inert]',
          ) !== null
        ) {
          return true;
        }
      } catch {
        // Minimal DOM stubs may not support complex closest() selectors.
      }
    }
    return false;
  }

  // ── Live fragment handoff & pin-changed listener ──────────────────────
  /** @param {Event} event */
  const onNavigationFragment = (event) => {
    if (disposed || isHostSuspendedOrDetached()) {
      return;
    }
    const detail = /** @type {CustomEvent<{target?: {path?: string, fragment?: string}}>} */ (event)
      .detail;
    const target = detail?.target;
    if (!target || (target.path || "") !== "") {
      return;
    }
    const parsed = parseActivityFragment(target.fragment);
    if (!parsed.matched) {
      return;
    }
    if (parsed.actor !== actorFilter) {
      actorFilter = parsed.actor;
      acquireUpdates();
      repaint();
    }
  };
  const onPinChanged = () => {
    if (disposed) {
      return;
    }
    if (isHostSuspendedOrDetached()) {
      pinChangedWhileSuspended = true;
      return;
    }
    pinChangedEventSeen = true;
    repaint();
  };
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("metabrowser:navigation-fragment", onNavigationFragment);
    window.addEventListener("metabrowser:pin-changed", onPinChanged);
  }

  acquireGhActivity();
  acquireUpdates();
  if (!settledSheets.has(doc)) {
    await stylesReady;
  }
  container.replaceChildren(root);
  repaint();

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let readyTimer;
  const ready = Promise.all([
    stylesReady,
    mountListPromise,
    Promise.race([
      initialSettled,
      new Promise((resolve) => {
        readyTimer = setTimeout(resolve, FIRST_PAINT_WAIT_MS);
      }),
    ]),
  ]).then(() => {
    clearTimeout(readyTimer);
  });

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    healthReporter.dispose();
    lastStatusSig = "";
    clearTimeout(readyTimer);
    resolveInitial();
    unbindToolbarControls();
    unbindKindControls();
    unbindRawToggle();
    unsubActive();
    if (claimedCounterpart) {
      claimedCounterpart = false;
      const slot = findCounterpartSlot();
      if (
        slot &&
        slot.isConnected !== false &&
        currentPathname() === mountedPagePath &&
        typeof mb.mountCounterpart === "function"
      ) {
        void mb.mountCounterpart(slot, mountedPagePath, { releaseView: "activity" });
      }
    }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("metabrowser:navigation-fragment", onNavigationFragment);
      window.removeEventListener("metabrowser:pin-changed", onPinChanged);
    }
    loadingMore = false;
    canLoadMore = false;
    loadMoreError = null;
    staleUpdateAvailable = false;
    lastRenderedUpdatesSnap = null;
    paginationSentinel.dispose();
    for (const cleanupChild of [...activeChildDisposers]) {
      cleanupChild();
    }
    activeChildDisposers.clear();
    associatedRowsCache.clear();
    expandedSubGroupKeys.clear();
    feedListHandle?.dispose();
    feedListHandle = null;
    feedCollectionListeners.clear();
    unsubUpdates();
    updatesHandle?.release();
    updatesHandle = null;
    unsubGhActivity();
    ghActivityHandle?.release();
    ghActivityHandle = null;
    unsubGithubContributors();
    githubContributorsHandle?.release();
    githubContributorsHandle = null;
    unsubRootRepo();
    if (
      mb.objects &&
      feedContributorsSnapshotByStore.get(mb.objects) === readGithubContributorsSnap
    ) {
      feedContributorsSnapshotByStore.delete(mb.objects);
    }
    mb.tooltip?.hide?.(container);
  }

  function suspend() {
    if (disposed || suspended) {
      return;
    }
    suspended = true;
    mb.tooltip?.hide?.(container);
  }

  function resume() {
    if (disposed || !suspended) {
      return;
    }
    suspended = false;
    if (pinChangedWhileSuspended) {
      pinChangedWhileSuspended = false;
      pinChangedEventSeen = true;
      repaint();
    }
    paginationSentinel.sync();
  }

  return Object.freeze({
    ready,
    async refresh() {
      if (disposed) {
        return false;
      }
      inManualRefresh = true;
      staleUpdateAvailable = false;
      loadMoreError = null;
      loadedPageCount = 1;
      try {
        if (ghActivityHandle) {
          await ghActivityHandle.refresh({ retry: true }).catch(() => undefined);
        }
        // Refresh updates once after GitHub activity settles so freshly fetched items appear immediately.
        if (!disposed && updatesHandle) {
          if (lastSeenGhRevision) {
            lastRefreshedUpdatesForGhRev = `${updatesKey}\0${lastSeenGhRevision}`;
          }
          await updatesHandle.refresh().catch(() => undefined);
        }
      } finally {
        inManualRefresh = false;
      }
      if (!disposed) {
        repaint();
      }
      return true;
    },
    suspend,
    resume,
    dispose,
  });
}
