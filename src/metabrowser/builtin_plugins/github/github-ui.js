// Shared GitHub UI primitives for Pull Request, Issue, and Stack pages.
//
// Owns DOM helpers, relative age & label chip builders, avatar validation, safe external
// links, header chrome shared across PR/Issue/Stack pages, and GitHub parity badges/bars:
// author-association & bot pills, reactions bar, minimized-comment disclosure, sticky scroll
// header bar, 7-character commit references, and unified entity cross-reference mentions.
//
// Loaded on demand inside `builtin_plugins/github/` (zero eager startup bytes).

import { displayIssueState, issueStateIcon } from "./issue-state.js";
import { pullStateIcon } from "./pull-state.js";

/**
 * A label as a header or metadata rail draws it. `color` is GitHub's six hex digits, or null
 * for a neutral label; `style` is the custom properties `github/styles.css` paints a colored
 * chip from; `tip` is the label's description tooltip, or null for none.
 *
 * @typedef {{name: string, color: string | null, style: string | null, tip: string | null}} PullLabel
 * @typedef {{name: string, color: string | null, description: string | null}} RepositoryLabel
 * @typedef {{content: string, count: number}} ReactionSummary
 * @typedef {{login: string, avatar_url?: string | null, avatar?: string | null, is_bot?: boolean}} ActorRecord
 */

/**
 * Whether a click event is a plain primary click without modifier keys.
 *
 * @param {Event} event
 * @returns {boolean}
 */
export function isPlainClick(event) {
  return !(
    event instanceof MouseEvent &&
    (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
  );
}

/**
 * Build a DOM element with attributes and text/Node children.
 *
 * @param {string} tag
 * @param {Record<string, string>} [attributes]
 * @param {Array<Node | string | null>} [children]
 * @returns {HTMLElement}
 */
export function h(tag, attributes = {}, children = []) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    element.setAttribute(name, value);
  }
  for (const child of children) {
    if (child !== null) {
      element.append(child);
    }
  }
  return element;
}

/**
 * Reconcile *parent*'s children to exactly *nodes* in order, leaving already-positioned
 * nodes untouched so hover, focus, tooltips, and loaded avatar images survive repaints.
 *
 * @param {Element} parent
 * @param {Element[]} nodes
 */
export function placeChildren(parent, nodes) {
  /** @type {Set<Node>} */
  const wanted = new Set(nodes);
  for (const node of [...parent.childNodes]) {
    if (!wanted.has(node)) {
      node.remove();
    }
  }
  let cursor = parent.firstChild;
  for (const node of nodes) {
    if (node === cursor) {
      cursor = cursor.nextSibling;
    } else {
      parent.insertBefore(node, cursor);
    }
  }
}

/**
 * Resolve *href* against *base* and accept only http(s) URLs.
 *
 * @param {string | null} href
 * @param {string} base
 * @returns {string | null}
 */
export function safeLink(href, base) {
  if (!href) {
    return null;
  }
  try {
    const parsed = base ? new URL(href, base) : new URL(href);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}

const INTERNAL_ROUTE_RE =
  /^\/(?!\/)(?:issue\/[1-9][0-9]*|pull\/[1-9][0-9]*(?:\/(?:files|checks|commits(?:\/[0-9a-fA-F]{7,40})?))?|commit\/[0-9a-fA-F]{7,40}|issues|pulls|stack\/[^\s/?#\\]+)(?:[?#][^\s]*)?$/;

/**
 * Validate a same-origin internal GitHub route path (single leading `/`, never `//`,
 * allowlisted route prefix, no whitespace/control characters, backslashes, or `..` segments).
 *
 * @param {unknown} href
 * @returns {string | null}
 */
export function safeInternalHref(href) {
  if (typeof href !== "string" || href.length === 0 || href.length > 2048) {
    return null;
  }
  for (let i = 0; i < href.length; i += 1) {
    const code = href.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) {
      return null;
    }
  }
  if (href.includes("\\") || /(?:^|\/)\.\.(?:\/|[?#]|$)/.test(href)) {
    return null;
  }
  return INTERNAL_ROUTE_RE.test(href) ? href : null;
}

/**
 * Derive canonical issue display state (`open`, `completed`, `not_planned`) for mentions
 * and rail links, mapping both `not_planned` and `duplicate` closed reasons to `not_planned`.
 *
 * @param {string | null | undefined} state
 * @param {string | null | undefined} [stateReason]
 * @returns {import("./issue-state.js").IssueDisplayState}
 */
export function issueMentionState(state, stateReason = null) {
  const normalizedState = typeof state === "string" && state.trim() ? state.trim() : "open";
  if (normalizedState.toLowerCase() === "duplicate") {
    return "not_planned";
  }
  return displayIssueState({ state: normalizedState, state_reason: stateReason ?? null });
}

/**
 * Optional cached avatar URLs are revalidated before becoming browser requests.
 *
 * @param {unknown} value
 * @returns {string | null}
 */
export function avatarUrl(value) {
  return typeof value === "string" &&
    /^https:\/\/avatars\.githubusercontent\.com\/(?:u|in)\/[0-9]{1,20}\?s=40$/.test(value)
    ? value
    : null;
}

/**
 * How long ago an ISO timestamp was, matching the freshness row.
 *
 * @param {string | null} iso
 * @param {number} nowMs
 * @returns {string}
 */
export function relativeAge(iso, nowMs) {
  const at = iso === null ? Number.NaN : Date.parse(iso);
  if (!Number.isFinite(at)) {
    return "at an unknown time";
  }
  const seconds = Math.max(0, Math.floor((nowMs - at) / 1000));
  if (seconds < 60) {
    return "just now";
  }
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    return `${minutes} min ago`;
  }
  const hours = Math.floor(minutes / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.floor(hours / 24)} d ago`;
}

/**
 * A freshness note sized to its widest relative age ("59 min ago") so ticking ages
 * never jitter layout.
 *
 * @param {string} note
 * @returns {string}
 */
export function widestNote(note) {
  const widest = note.replace(/just now|\d+ (?:min|h|d) ago/, "59 min ago");
  return widest.length >= note.length ? widest : note;
}

/**
 * Short wall-clock time for when a rate-limit hold lifts.
 *
 * @param {number} liftMs
 * @param {number} nowMs
 * @param {string | undefined} [locale]
 * @param {string | undefined} [timeZone]
 * @returns {string}
 */
export function holdLiftText(liftMs, nowMs, locale = undefined, timeZone = undefined) {
  const day = new Intl.DateTimeFormat(locale, {
    timeZone,
    year: "numeric",
    month: "numeric",
    day: "numeric",
  });
  const today = day.format(liftMs) === day.format(nowMs);
  return new Intl.DateTimeFormat(
    locale,
    today ? { timeZone, timeStyle: "short" } : { timeZone, dateStyle: "short", timeStyle: "short" },
  ).format(liftMs);
}

const AGE_STYLE = Object.freeze({ style: /** @type {const} */ ("relative") });

/**
 * An age drawn through `mb.ageLabel` with exact timestamp tooltip and `data-age-at`
 * so `retellAges` updates kept DOM nodes in place.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} iso
 * @param {{label: string, iso: string} | null} [also]
 * @returns {HTMLElement}
 */
export function pullAge(mb, iso, also = null) {
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) {
    return h("span", {}, [iso]);
  }
  /** @param {number} ms */
  const exact = (ms) => mb.formatTimestamp(ms / 1000);
  const alsoAt = also === null ? Number.NaN : Date.parse(also.iso);
  const tip =
    also !== null && Number.isFinite(alsoAt)
      ? `${exact(at)} · ${also.label} ${exact(alsoAt)}`
      : exact(at);
  const element = mb.ageLabel(at / 1000, { ...AGE_STYLE, className: "github-pull-age", tip });
  element.setAttribute("data-age-at", String(at));
  return element;
}

/**
 * Retell all kept `.github-pull-age` elements under *node* in place.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Element} node
 */
export function retellAges(mb, node) {
  for (const element of node.querySelectorAll(".github-pull-age")) {
    const at = Number(element.getAttribute("data-age-at"));
    if (Number.isFinite(at)) {
      mb.retellAge(element, at / 1000, AGE_STYLE);
    }
  }
}

/**
 * Render an actor via the shell's shared `mb.actorIdentity` component.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} name
 * @param {unknown} url
 * @param {string} [className]
 * @param {{loading?: "lazy" | "eager", placeholder?: boolean}} [options]
 * @returns {HTMLElement}
 */
export function authorLabel(
  mb,
  name,
  url,
  className = "",
  { loading = "lazy", placeholder = true } = {},
) {
  return mb.actorIdentity(name, {
    avatar: avatarUrl(url),
    loading,
    placeholder,
    className: "github-pull-identity",
    nameClass: `github-pull-author${className ? ` ${className}` : ""}`,
  });
}

/**
 * Attach a hover tooltip showing *node*'s full text whenever it overflows horizontally.
 *
 * @template {HTMLElement} T
 * @param {T} node
 * @param {AbortSignal} [signal]
 * @returns {T}
 */
export function tipWhenCut(node, signal) {
  node.addEventListener(
    "pointerenter",
    () => {
      if (node.scrollWidth > node.clientWidth) {
        node.dataset.tipText = node.textContent ?? "";
      } else {
        delete node.dataset.tipText;
      }
    },
    { signal },
  );
  return node;
}

/**
 * An outside link opening in a new tab with no opener/referrer, decorated by the SDK.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string | null} href
 * @param {string} base
 * @param {Array<Node | string | null>} children
 * @param {string} [className]
 * @param {Parameters<MetabrowserPublicSdk["decorateExternalLink"]>[1]} [decoration]
 * @returns {HTMLElement}
 */
export function outside(mb, href, base, children, className = "", decoration = undefined) {
  const safe = safeLink(href, base);
  if (safe === null) {
    return h("span", className ? { class: className } : {}, children);
  }
  const anchor = h(
    "a",
    {
      href: safe,
      target: "_blank",
      rel: "noopener noreferrer",
      ...(className ? { class: className } : {}),
    },
    children,
  );
  return decoration === undefined
    ? mb.decorateExternalLink(anchor)
    : mb.decorateExternalLink(anchor, decoration);
}

/**
 * Custom properties matching GitHub's label color formula for 6-hex-digit colors.
 *
 * @param {unknown} color
 * @returns {string | null}
 */
export function labelColorProperties(color) {
  if (typeof color !== "string" || !/^[0-9a-fA-F]{6}$/.test(color)) {
    return null;
  }
  const [r, g, b] = [0, 2, 4].map((at) => Number.parseInt(color.slice(at, at + 2), 16));
  const [red, green, blue] = [r, g, b].map((channel) => channel / 255);
  const max = Math.max(red, green, blue);
  const min = Math.min(red, green, blue);
  const chroma = max - min;
  const lightness = (max + min) / 2;
  let hue = 0;
  let saturation = 0;
  if (chroma > 0) {
    saturation = chroma / (1 - Math.abs(2 * lightness - 1));
    const sector =
      max === red
        ? ((green - blue) / chroma) % 6
        : max === green
          ? (blue - red) / chroma + 2
          : (red - green) / chroma + 4;
    hue = sector * 60;
    if (hue < 0) {
      hue += 360;
    }
  }
  const [hVal, sVal, lVal] = [hue, saturation * 100, lightness * 100].map(Math.round);
  return `--github-label-r:${r};--github-label-g:${g};--github-label-b:${b};--github-label-h:${hVal};--github-label-s:${sVal};--github-label-l:${lVal}`;
}

/**
 * Build a colored GitHub label chip with optional description tooltip.
 *
 * @param {PullLabel} label
 * @param {{ compact?: boolean }} [options]
 * @returns {HTMLElement}
 */
export function labelChip(label, options) {
  const compact = options?.compact === true;
  /** @type {Record<string, string>} */
  const attributes = {
    class: compact ? "github-pull-label github-pull-label-compact" : "github-pull-label",
  };
  if (label.color !== null && label.style !== null) {
    attributes["data-color"] = label.color;
    attributes.style = label.style;
  }
  if (label.tip !== null) {
    attributes["data-tip-text"] = label.tip;
  }
  return h("span", attributes, [label.name]);
}

/**
 * Build a lookup map of repository label entries by name.
 *
 * @param {unknown} entries
 * @returns {Map<string, RepositoryLabel>}
 */
export function knownLabels(entries) {
  /** @type {Map<string, RepositoryLabel>} */
  const known = new Map();
  if (!Array.isArray(entries)) {
    return known;
  }
  for (const entry of entries) {
    if (entry !== null && typeof entry === "object" && typeof entry.name === "string") {
      known.set(entry.name, {
        name: entry.name,
        color: typeof entry.color === "string" ? entry.color : null,
        description: typeof entry.description === "string" ? entry.description : null,
      });
    }
  }
  return known;
}

/**
 * Normalize a raw label object against optional repository-level label definitions.
 *
 * @param {unknown} value
 * @param {ReadonlyMap<string, RepositoryLabel>} [known]
 * @returns {PullLabel}
 */
export function describeLabel(value, known = new Map()) {
  const label =
    value !== null && typeof value === "object"
      ? /** @type {Record<string, unknown>} */ (value)
      : {};
  const name = typeof label.name === "string" ? label.name : "";
  const own = labelColorProperties(label.color);
  const repository = own === null ? known.get(name) : undefined;
  const color = own !== null ? label.color : repository?.color;
  const style = own ?? labelColorProperties(color);
  const rawDesc =
    (typeof label.description === "string" && label.description) ||
    (typeof repository?.description === "string" && repository.description) ||
    "";
  return {
    name,
    color: style === null ? null : String(color).toLowerCase(),
    style,
    tip: rawDesc.trim() ? rawDesc : null,
  };
}

/**
 * Build a state pill badge (`Open`, `Merged`, `Closed`, `Completed`, `Not planned`, `Approved`, etc.).
 *
 * @param {string} state
 * @param {string} label
 * @param {string} [kind]
 * @returns {HTMLElement}
 */
export function stateBadge(state, label, kind = "state") {
  return h(
    "span",
    { class: `file-header-badge github-pull-badge github-pull-${kind}`, "data-state": state },
    [`${label.charAt(0).toUpperCase()}${label.slice(1)}`],
  );
}

/**
 * Build an Issue state pill badge using issue state tokens (`open`, `completed`, `not_planned`).
 *
 * @param {import("./issue-state.js").IssueDisplayState} state
 * @param {string} label
 * @returns {HTMLElement}
 */
export function issueStateBadge(state, label) {
  return h("span", { class: "file-header-badge github-issue-badge", "data-state": state }, [
    `${label.charAt(0).toUpperCase()}${label.slice(1)}`,
  ]);
}

/**
 * Build a standard-height Issue Type badge for the unified header badges & labels row,
 * matching `.file-header-badge` / `.github-issue-badge` / `.github-pull-label` sizing.
 *
 * @param {{name: string, description?: string | null}} issueType
 * @returns {HTMLElement}
 */
export function issueTypeBadge(issueType) {
  return h(
    "span",
    {
      class: "file-header-badge github-issue-type-badge",
      ...(issueType.description ? { "data-tip-text": issueType.description } : {}),
    },
    [issueType.name],
  );
}

/**
 * Build a notice box on the shell's `.notice` primitive.
 *
 * @param {"warning" | "error" | null} severity
 * @param {Array<Node | string | null>} children
 * @returns {HTMLElement}
 */
export function notice(severity, children) {
  return h(
    "div",
    {
      class: "notice github-pull-notice",
      ...(severity === null ? {} : { "data-severity": severity }),
    },
    children,
  );
}

/**
 * Build a delayed skeleton loading block with accessible sr-only status label.
 *
 * @param {{"aria-label": string}} named
 * @returns {HTMLElement}
 */
export function pendingSection(named) {
  return h("div", { class: "mb-delayed-loading", role: "status", ...named }, [
    h("div", {
      class: "recent-loading github-pull-loading github-pull-section-loading",
      "aria-hidden": "true",
    }),
  ]);
}

/**
 * Build a page title heading: state icon, two-line clamped title, and bold `#N` number.
 *
 * @param {Node} icon
 * @param {Array<Node | string>} words
 * @param {number} number
 */
export function titleHeading(icon, words, number) {
  const titleText = h("span", { class: "github-pull-title-text" }, words);
  const heading = h(
    "h1",
    { class: "page-heading github-pull-title github-pull-title-with-state" },
    [icon, titleText, " ", h("span", { class: "github-pull-number" }, [`#${number}`])],
  );
  return { heading, titleText };
}

/**
 * Shared header row skeleton for PR, Issue, and Stack pages in the 5-tier hierarchy:
 * Title -> Who & when (`meta`) -> Badges & labels (`labels`) -> Branches & browsing
 * (`branches`) -> Details of the change (`size`, `summary`), with `status` when non-empty.
 */
export function pageHeaderParts() {
  const line = tipWhenCut(h("span", { class: "github-pull-freshness mb-refreshing-muted" }));
  const sizer = h("span", { class: "github-pull-freshness-sizer", "aria-hidden": "true" });
  const sep = h("span", { class: "github-pull-note-sep", "aria-hidden": "true" }, ["·"]);
  const note = h("span", { class: "github-pull-note" }, [
    sep,
    h("span", { class: "github-pull-freshness-slot" }, [line, sizer]),
  ]);
  const details = h("span", { class: "github-pull-meta-details" });
  const primary = h("span", { class: "github-pull-meta-primary" }, [details]);
  const lead = h("span", { class: "github-pull-meta-lead" }, [primary, note]);
  const list = h("div", { class: "github-pull-label-list" });
  return {
    header: h("div", { class: "github-pull-header page-header page-reading-column" }),
    meta: {
      row: h("div", { class: "github-pull-meta page-header-line" }, [lead]),
      lead,
      primary,
      details,
      note,
      sep,
      line,
      sizer,
    },
    labels: { row: h("div", { class: "github-pull-labels" }, [list]), list },
    branches: h("div", { class: "github-pull-branches page-header-line" }),
    status: h("div", { class: "github-pull-status page-header-line" }),
    comments: h("div", { class: "github-pull-comments page-header-line" }),
    size: h("div", { class: "github-pull-size page-header-line page-header-size" }),
    summary: h("div", { class: "github-pull-summary metabrowser-diff-host page-header-line" }),
  };
}

/**
 * Update the header freshness note in place without restarting breathing animations.
 *
 * @param {ReturnType<typeof pageHeaderParts>["meta"]} meta
 * @param {string | null} text
 * @param {{sized: boolean, after: boolean}} how
 */
export function showNote(meta, text, { sized, after }) {
  meta.note.hidden = text === null;
  meta.sep.hidden = !after;
  if (meta.line.textContent !== (text ?? "")) {
    meta.line.textContent = text ?? "";
  }
  const width = text !== null && sized ? widestNote(text) : "";
  if (meta.sizer.textContent !== width) {
    meta.sizer.textContent = width;
  }
}

/**
 * Quiet ages span and optional trailing non-wrapping links span (such as the comment tally)
 * rendered inside `.github-pull-meta-primary`. Keeping them as sibling spans lets the ages
 * ellipsize first on narrow panes while trailing links stay whole beside the author sentence.
 *
 * @param {Array<Node | string>} ages
 * @param {Array<Node | string>} [links]
 * @returns {HTMLElement[]}
 */
export function agesLine(ages, links = []) {
  return [
    ...(ages.length === 0
      ? []
      : [h("span", { class: "github-pull-quiet github-pull-ages" }, ages)]),
    ...(links.length === 0
      ? []
      : [h("span", { class: "github-pull-quiet github-pull-ages-links" }, links)]),
  ];
}

/**
 * Hidden chip-height strut keeping header rows consistent whether or not a stack chip is shown.
 *
 * @returns {HTMLElement}
 */
export function rowStrut() {
  return h(
    "span",
    {
      class: "btn github-pull-stack-trigger github-pull-stack-strut inline-text-box",
      "aria-hidden": "true",
    },
    [h("span", { class: "github-pull-stack-icon" }), "\u00a0"],
  );
}

/**
 * Build actor list followed by action span.
 *
 * @param {Array<{login: string, avatar: string | null}>} actors
 * @param {(actor: {login: string, avatar: string | null}) => HTMLElement} identity
 * @param {HTMLElement} action
 * @returns {HTMLElement[]}
 */
export function actorSentence(actors, identity, action) {
  return [
    ...actors.flatMap((actor, at) => [
      identity(actor),
      ...(at < actors.length - 1 ? [h("span", { class: "github-pull-actor-sep" }, [","])] : []),
    ]),
    action,
  ];
}

/**
 * Build the sentence action span.
 *
 * @param {string} action
 * @param {boolean} afterActor
 * @returns {HTMLElement}
 */
export function actionText(action, afterActor) {
  return h("span", { class: "github-pull-action" }, [`${afterActor ? " " : ""}${action}`]);
}

/**
 * Shared header status-line builders.
 */
export const statusLine = Object.freeze({
  /** @param {string} text */
  message: (text) => h("span", { class: "github-pull-message" }, [text]),
  /**
   * @param {string} text
   * @param {AbortSignal} [signal]
   */
  failure: (text, signal) =>
    tipWhenCut(h("span", { class: "github-pull-failure" }, [text]), signal),
  end: () => h("span", { class: "github-pull-status-end" }),
  /** @param {string} label */
  action: (label) =>
    h("button", { type: "button", class: "github-pull-text-action github-pull-remedy" }, [label]),
  /**
   * @param {Array<Node | string>} sentence
   * @param {HTMLElement} control
   * @param {AbortSignal} [signal]
   */
  offer: (sentence, control, signal) =>
    h("span", { class: "github-pull-offer" }, [
      tipWhenCut(h("span", { class: "github-pull-offer-text" }, sentence), signal),
      " ",
      control,
    ]),
  /**
   * @param {HTMLElement} line
   * @param {boolean} failed
   */
  failed: (line, failed) => line.classList.toggle("github-pull-status-failed", failed),
});

// ── GitHub parity badges, reactions, disclosures, sticky bar, mentions ──────────────────

/** @type {Readonly<Record<string, string>>} */
const ASSOCIATION_LABELS = Object.freeze({
  owner: "Owner",
  member: "Member",
  collaborator: "Collaborator",
  contributor: "Contributor",
  first_time_contributor: "First-time contributor",
  first_timer: "First-timer",
  author: "Author",
});

/**
 * Build a compact GitHub role badge (`Owner`, `Member`, `Collaborator`, `Contributor`, `Author`).
 * Returns null for `"none"` or unrecognized associations.
 *
 * @param {string | null | undefined} association
 * @returns {HTMLElement | null}
 */
export function authorAssociationBadge(association) {
  if (typeof association !== "string") {
    return null;
  }
  const key = association.trim().toLowerCase();
  const label = ASSOCIATION_LABELS[key];
  if (!label) {
    return null;
  }
  return h("span", { class: "file-header-badge github-role-badge", "data-role": key }, [label]);
}

/**
 * Build a compact `bot` pill when an actor is a GitHub App or bot account.
 *
 * @param {boolean | null | undefined} isBot
 * @returns {HTMLElement | null}
 */
export function botBadge(isBot) {
  if (isBot !== true) {
    return null;
  }
  return h("span", { class: "file-header-badge github-role-badge", "data-role": "bot" }, ["bot"]);
}

/**
 * Build a muted `edited` cue with an exact local-time tooltip when a comment/body was edited.
 *
 * @param {string | null | undefined} editedAt
 * @param {MetabrowserPublicSdk} mb
 * @returns {HTMLElement | null}
 */
export function editedCue(editedAt, mb) {
  if (typeof editedAt !== "string" || !editedAt) {
    return null;
  }
  const ms = Date.parse(editedAt);
  const tip = Number.isFinite(ms) ? `Edited ${mb.formatTimestamp(ms / 1000)}` : "Edited";
  return h("span", { class: "github-edited-cue", "data-tip-text": tip }, ["edited"]);
}

/**
 * Build a tabular count pill inside a `.tab-btn`.
 *
 * @param {number | null | undefined} count
 * @param {MetabrowserPublicSdk} mb
 * @returns {HTMLElement | null}
 */
export function tabCountPill(count, mb) {
  if (typeof count !== "number" || !Number.isFinite(count) || count < 0) {
    return null;
  }
  return h("span", { class: "github-section-count" }, [mb.formatInteger(Math.trunc(count))]);
}

/**
 * Canonical GitHub reaction content -> glyph & accessible name.
 * Each glyph is cataloged in `docs/design-system-icons.md` as a Text row.
 *
 * @type {Readonly<Record<string, Readonly<{glyph: string, label: string}>>>}
 */
export const REACTION_GLYPHS = Object.freeze({
  "+1": Object.freeze({ glyph: "👍", label: "thumbs up" }),
  "-1": Object.freeze({ glyph: "👎", label: "thumbs down" }),
  laugh: Object.freeze({ glyph: "😄", label: "laugh" }),
  hooray: Object.freeze({ glyph: "🎉", label: "hooray" }),
  confused: Object.freeze({ glyph: "😕", label: "confused" }),
  heart: Object.freeze({ glyph: "❤", label: "heart" }),
  rocket: Object.freeze({ glyph: "🚀", label: "rocket" }),
  eyes: Object.freeze({ glyph: "👀", label: "eyes" }),
});

/**
 * Build a read-only GitHub reactions pill bar (`👍 6`, `🚀 1`, ...). Returns null when empty.
 *
 * @param {ReadonlyArray<ReactionSummary> | null | undefined} reactions
 * @param {MetabrowserPublicSdk} mb
 * @returns {HTMLElement | null}
 */
export function reactionsBar(reactions, mb) {
  if (!Array.isArray(reactions) || reactions.length === 0) {
    return null;
  }
  /** @type {HTMLElement[]} */
  const pills = [];
  for (const item of reactions) {
    if (
      !item ||
      typeof item.content !== "string" ||
      item.content.length === 0 ||
      item.content.length > 32 ||
      typeof item.count !== "number" ||
      !Number.isFinite(item.count) ||
      item.count <= 0
    ) {
      continue;
    }
    const spec = REACTION_GLYPHS[item.content.toLowerCase()];
    const glyph = spec ? spec.glyph : item.content;
    const label = spec ? spec.label : item.content;
    const countText = mb.formatInteger(Math.trunc(item.count));
    pills.push(
      h(
        "span",
        {
          class: "github-reaction-pill",
          role: "listitem",
          "aria-label": `${countText} ${label} ${item.count === 1 ? "reaction" : "reactions"}`,
          "data-reaction": item.content,
        },
        [
          h("span", { class: "github-reaction-glyph", "aria-hidden": "true" }, [glyph]),
          h("span", { class: "github-reaction-count" }, [countText]),
        ],
      ),
    );
  }
  if (pills.length === 0) {
    return null;
  }
  return h(
    "div",
    { class: "github-reactions-bar", role: "list", "aria-label": "Reactions" },
    pills,
  );
}

/**
 * Wrap a minimized/hidden comment in a native `<details>` disclosure matching GitHub's
 * collapsed comment bar (`This comment was hidden as <reason>.`).
 *
 * @param {string | null | undefined} reason
 * @param {HTMLElement} content
 * @returns {HTMLElement}
 */
export function minimizedDisclosure(reason, content) {
  const normalized =
    typeof reason === "string" && reason.trim()
      ? reason.trim().toLowerCase().replaceAll("_", " ")
      : "minimized";
  return h("details", { class: "github-minimized-disclosure" }, [
    h("summary", { class: "fold-expander disclosure-toggle github-minimized-summary" }, [
      h("span", {}, [`This comment was hidden as ${normalized}.`]),
    ]),
    h("div", { class: "github-minimized-body" }, [content]),
  ]);
}

/**
 * Build a sticky compact header bar that reveals when the main header scrolls out of view.
 *
 * @param {{
 *   headerEl: HTMLElement,
 *   paneEl: HTMLElement | null,
 *   stateIcon: Node,
 *   titleNodes: Array<Node | string>,
 *   number: number,
 *   subtitle?: Node | string | null,
 *   signal?: AbortSignal,
 * }} options
 * @returns {{element: HTMLElement, update: (next: {stateIcon: Node, titleNodes: Array<Node | string>, number: number, subtitle?: Node | string | null}) => void, dispose: () => void}}
 */
export function stickyHeaderBar(options) {
  const iconSlot = h("span", { class: "github-sticky-icon" }, [options.stateIcon]);
  const titleEl = h("span", { class: "github-sticky-title" }, options.titleNodes);
  const numEl = h("span", { class: "github-pull-number github-sticky-number" }, [
    `#${options.number}`,
  ]);
  const subEl = h("span", { class: "github-sticky-subtitle" });
  /** @param {Node | string | null | undefined} value */
  function paintSubtitle(value) {
    if (value === null || value === undefined || value === "") {
      subEl.replaceChildren();
      subEl.hidden = true;
      return;
    }
    if (typeof value === "string") {
      subEl.textContent = value;
      subEl.hidden = false;
      return;
    }
    subEl.replaceChildren(value);
    subEl.hidden = /** @type {{hidden?: boolean}} */ (value).hidden === true;
  }
  paintSubtitle(options.subtitle);
  const bar = h("div", { class: "github-sticky-header", hidden: "" }, [
    iconSlot,
    titleEl,
    numEl,
    subEl,
  ]);
  /** @type {IntersectionObserver | null} */
  let observer = null;
  if (typeof IntersectionObserver === "function") {
    observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const rootTop = entry.rootBounds?.top ?? 0;
          bar.hidden =
            entry.isIntersecting ||
            entry.boundingClientRect.height === 0 ||
            entry.boundingClientRect.bottom > rootTop;
        }
      },
      { root: options.paneEl, threshold: 0 },
    );
    observer.observe(options.headerEl);
    options.signal?.addEventListener("abort", () => observer?.disconnect(), { once: true });
  }
  return {
    element: bar,
    update(next) {
      iconSlot.replaceChildren(next.stateIcon);
      titleEl.replaceChildren(...next.titleNodes);
      numEl.textContent = `#${next.number}`;
      paintSubtitle(next.subtitle);
    },
    dispose() {
      observer?.disconnect();
      observer = null;
    },
  };
}

/**
 * Render a 7-character commit reference (`.git-commit-sha`) with optional in-app or
 * external link and optional delegated full-SHA copy button.
 *
 * @param {{
 *   oid: string,
 *   href?: string | null,
 *   external?: boolean,
 *   copyable?: boolean,
 *   onOpen?: (href: string) => void,
 *   mb: MetabrowserPublicSdk,
 * }} options
 * @returns {HTMLElement}
 */
export function commitRef(options) {
  const shortSha = options.mb.shortCommit(options.oid);
  /** @type {HTMLElement} */
  let shaNode;
  if (options.href) {
    if (options.external) {
      shaNode = outside(
        options.mb,
        options.href,
        "",
        [shortSha],
        "github-pull-commit-id git-commit-sha",
        { icon: "github" },
      );
    } else {
      const safeHref = safeInternalHref(options.href);
      if (safeHref !== null) {
        const link = h(
          "a",
          {
            href: safeHref,
            class: "github-pull-commit-id git-commit-sha",
            "data-tip-text": options.oid,
          },
          [shortSha],
        );
        if (options.onOpen) {
          const onOpen = options.onOpen;
          link.addEventListener("click", (event) => {
            if (isPlainClick(event)) {
              event.preventDefault();
              onOpen(safeHref);
            }
          });
        }
        shaNode = link;
      } else {
        shaNode = h("span", { class: "git-commit-sha", "data-tip-text": options.oid }, [shortSha]);
      }
    }
  } else {
    shaNode = h("span", { class: "git-commit-sha", "data-tip-text": options.oid }, [shortSha]);
  }
  if (!options.copyable) {
    return shaNode;
  }
  const copySvg = registryIcon(options.mb, "copy");
  const copyBtn = h(
    "button",
    {
      type: "button",
      class: "icon-btn github-commit-copy-btn",
      "data-mb-copy": "text",
      "data-mb-copy-text": options.oid,
      "data-mb-copy-label": "Copy commit hash",
      "data-tip-text": "Copy full commit hash",
      "aria-label": "Copy commit hash",
    },
    copySvg ? [copySvg] : [],
  );
  if (typeof options.mb.ownDelegate === "function") {
    options.mb.ownDelegate(copyBtn);
  }
  return h("span", { class: "github-commit-ref" }, [shaNode, copyBtn]);
}

/** @type {Map<string, Element | null>} */
const parsedRegistryIcons = new Map();
const MAX_PARSED_REGISTRY_ICONS = 64;

/**
 * Parse one shell registry SVG icon once via DOMParser and clone the cached template.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} name
 * @returns {Node | null}
 */
export function registryIcon(mb, name) {
  const markup = mb.icons?.[name];
  if (typeof markup !== "string" || !markup) {
    return null;
  }
  let svg = parsedRegistryIcons.get(markup);
  if (svg === undefined) {
    if (typeof DOMParser === "undefined") {
      return null;
    }
    svg = new DOMParser().parseFromString(markup, "text/html").body.querySelector("svg");
    if (parsedRegistryIcons.size >= MAX_PARSED_REGISTRY_ICONS) {
      const oldest = parsedRegistryIcons.keys().next().value;
      if (oldest !== undefined) {
        parsedRegistryIcons.delete(oldest);
      }
    }
    parsedRegistryIcons.set(markup, svg);
  }
  return svg ? document.importNode(svg, true) : null;
}

/**
 * Render a unified cross-reference mention for a Pull Request or Issue:
 * `[state glyph] [bold title via mb.titleNodes] [#N bold] [muted repo if cross-repo · age]`.
 *
 * @param {{
 *   kind: "pull" | "issue",
 *   state: string,
 *   state_reason?: string | null,
 *   title: string,
 *   number: number,
 *   href?: string | null,
 *   external?: boolean,
 *   repository?: string | null,
 *   ageNode?: HTMLElement | null,
 *   onOpen?: (href: string) => void,
 *   mb: MetabrowserPublicSdk,
 * }} options
 * @returns {HTMLElement}
 */
export function entityMention(options) {
  const icon =
    options.kind === "pull"
      ? pullStateIcon(
          options.state === "merged" || options.state === "closed" || options.state === "draft"
            ? options.state
            : "open",
          { named: true },
        )
      : issueStateIcon(issueMentionState(options.state, options.state_reason), { named: true });
  const titleText =
    options.title || `${options.kind === "pull" ? "Pull request" : "Issue"} #${options.number}`;
  const titleSpan = h(
    "span",
    { class: "github-entity-mention-title" },
    options.mb.titleNodes(titleText),
  );
  const numberSpan = h("span", { class: "github-pull-number github-entity-mention-number" }, [
    `#${options.number}`,
  ]);
  const inner = [icon, titleSpan, " ", numberSpan];
  /** @type {HTMLElement} */
  let main;
  if (options.href) {
    if (options.external) {
      main = outside(options.mb, options.href, "", inner, "github-entity-mention-link");
    } else {
      const safeHref = safeInternalHref(options.href);
      if (safeHref !== null) {
        const link = h("a", { href: safeHref, class: "github-entity-mention-link" }, inner);
        if (options.onOpen) {
          const onOpen = options.onOpen;
          link.addEventListener("click", (event) => {
            if (isPlainClick(event)) {
              event.preventDefault();
              onOpen(safeHref);
            }
          });
        }
        main = link;
      } else {
        main = h("span", { class: "github-entity-mention-link" }, inner);
      }
    }
  } else {
    main = h("span", { class: "github-entity-mention-link" }, inner);
  }
  /** @type {Array<Node | string | null>} */
  const parts = [main];
  if (options.repository) {
    parts.push(
      " ",
      h("span", { class: "github-pull-quiet github-entity-mention-repo" }, [options.repository]),
    );
  }
  if (options.ageNode) {
    parts.push(" ", h("span", { class: "github-pull-quiet" }, ["·"]), " ", options.ageNode);
  }
  return h("span", { class: "github-entity-mention" }, parts);
}

/**
 * Build the shared `.view-header-eyebrow` breadcrumb bar mounted at the top of GitHub
 * detail pages (`/pull/<n>`, `/stack/<n>`, `/issue/<n>`):
 *   `[↑] owner/repo / Pull requests /`  or  `[↑] owner/repo / Issues /`
 *
 * Mounts synchronously on frame 0 outside `.github-pull-cold` so the eyebrow divider rule
 * stays aligned with `.app-header` and the title baseline never shifts when the record lands.
 *
 * @param {{
 *   entity: "pull" | "issue",
 *   repoName?: string | null,
 *   overviewHref?: () => string,
 *   mb: MetabrowserPublicSdk,
 *   onOpenRoute?: (href: string) => boolean,
 *   signal?: AbortSignal,
 * }} options
 */
export function detailEyebrow(options) {
  const isPull = options.entity === "pull";
  const defaultHref = isPull ? "/pulls" : "/issues";
  const listLabel = isPull ? "Pull requests" : "Issues";
  const upLabel = `Open ${listLabel}`;
  const resolveOverview = () => {
    if (typeof options.overviewHref === "function") {
      return options.overviewHref() || defaultHref;
    }
    return isPull
      ? (window.MetabrowserPullsNav?.overviewHref?.() ?? defaultHref)
      : (window.MetabrowserIssuesNav?.overviewHref?.() ?? defaultHref);
  };
  const openOverview = () => {
    const href = resolveOverview();
    if (options.onOpenRoute?.(href) === true) {
      return;
    }
    if (options.mb.navigation?.openRoute?.(href) === true) {
      return;
    }
    window.location.assign(href);
  };
  const openRoot = () => {
    if (typeof options.mb.navigation?.open === "function") {
      void options.mb.navigation.open({ path: "" });
      return;
    }
    window.location.assign("/view/");
  };

  const upBtn = h(
    "button",
    {
      type: "button",
      class: "icon-btn folder-up",
      "data-nav-route": defaultHref,
      "data-tip-text": upLabel,
      "aria-label": upLabel,
    },
    [h("span", { class: "parent-nav-arrow", "aria-hidden": "true" }, ["↑"])],
  );
  upBtn.addEventListener(
    "click",
    (event) => {
      if (!isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      openOverview();
    },
    { signal: options.signal },
  );

  const listCrumb = h("a", { class: "folder-crumb", href: defaultHref }, [listLabel]);
  listCrumb.addEventListener(
    "click",
    (event) => {
      if (!isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      openOverview();
    },
    { signal: options.signal },
  );
  const trailSep = h("span", { class: "folder-crumb-sep", "aria-hidden": "true" }, ["/"]);

  const breadcrumb = h("span", { class: "file-header-path folder-breadcrumb" });
  /** @type {string | null} */
  let shownRepo = null;
  let rendered = false;

  /** @param {string | null | undefined} nextRepo */
  function setRepo(nextRepo) {
    const clean = typeof nextRepo === "string" && nextRepo.trim() ? nextRepo.trim() : null;
    if (rendered && clean === shownRepo) {
      return;
    }
    rendered = true;
    shownRepo = clean;
    if (clean !== null) {
      const repoCrumb = tipWhenCut(
        h("a", { class: "folder-crumb folder-crumb-root", href: "/view/" }, [
          h("bdi", {}, [clean]),
        ]),
        options.signal,
      );
      repoCrumb.addEventListener(
        "click",
        (event) => {
          if (!isPlainClick(event)) {
            return;
          }
          event.preventDefault();
          openRoot();
        },
        { signal: options.signal },
      );
      const repoSep = h("span", { class: "folder-crumb-sep", "aria-hidden": "true" }, ["/"]);
      breadcrumb.replaceChildren(repoCrumb, repoSep, listCrumb, trailSep);
    } else {
      breadcrumb.replaceChildren(listCrumb, trailSep);
    }
  }

  const repoCtx = typeof window !== "undefined" ? window.METABROWSER_REPOSITORY_CONTEXT : undefined;
  const initialRepo =
    options.repoName ??
    (repoCtx && typeof repoCtx.owner === "string" && typeof repoCtx.name === "string"
      ? `${repoCtx.owner}/${repoCtx.name}`
      : null);
  setRepo(initialRepo);

  const element = h(
    "div",
    { class: "view-header-eyebrow github-detail-eyebrow", "data-kbd-badge-anchor": "" },
    [upBtn, breadcrumb],
  );
  return { element, setRepo };
}

/**
 * Extract `owner/repo` from a GitHub source URL (`https://github.com/owner/repo`), or null.
 *
 * @param {string | null | undefined} source
 * @returns {string | null}
 */
export function repoNameFromSource(source) {
  if (typeof source !== "string" || !source) {
    return null;
  }
  try {
    const parts = new URL(source).pathname.replace(/^\/+|\/+$/g, "").split("/");
    return parts.length >= 2 && parts[0] && parts[1]
      ? `${parts[0]}/${parts[1].replace(/\.git$/i, "")}`
      : null;
  } catch {
    return null;
  }
}
