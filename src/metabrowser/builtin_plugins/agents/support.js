// What the agents home, the session list, and the Session view share: labels, the one
// stylesheet they load on demand, route errors, and opening a session's file.

/** The canonical agent ordering shared with `providers.py`. */
export const AGENTS = Object.freeze(["claude", "codex", "antigravity", "gemini"]);

/** The agents, as people name them. An agent is a label, never a color. */
const AGENT_LABELS = Object.freeze({
  claude: "Claude Code",
  codex: "Codex",
  antigravity: "Antigravity",
  gemini: "Gemini CLI",
});

/** @param {string} agent */
export function agentLabel(agent) {
  return Object.hasOwn(AGENT_LABELS, agent)
    ? /** @type {Record<string, string>} */ (AGENT_LABELS)[agent]
    : agent;
}

/**
 * The `folder` parameter for a page's path: the served root is "".
 *
 * @param {string | undefined} path
 */
export function folderParam(path) {
  const value = (path ?? "").replace(/^\/+/, "");
  return value === "." ? "" : value;
}

/**
 * The file a session opens, its first source file.
 *
 * @param {{source_paths?: ReadonlyArray<string>}} row
 * @returns {string | null}
 */
export function sessionFile(row) {
  return row.source_paths?.[0] ?? null;
}

/**
 * The sentence a failed route answers with, or a plain one when it answered with none.
 *
 * @param {unknown} error
 * @returns {{message: string, code: string | null, progress: import("./home-model.js").Progress | null}}
 */
export function refusal(error) {
  const payload = /** @type {{payload?: {error?: unknown, code?: unknown, progress?: unknown}}} */ (
    error
  )?.payload;
  const message = typeof payload?.error === "string" ? payload.error : null;
  const progress = payload?.progress;
  return {
    message: message ?? "The agents data could not be read.",
    code: typeof payload?.code === "string" ? payload.code : null,
    progress:
      progress && typeof progress === "object"
        ? /** @type {import("./home-model.js").Progress} */ (progress)
        : null,
  };
}

/** @type {Map<string, Promise<void>>} */
const sheets = new Map();

/**
 * Load one of the plugin's stylesheets once. The plugin has no `styles.css`, which the
 * shell would load with every folder page (the plugin offers views of that kind), so each
 * view's rules are fetched when the first view that uses them is shown. Resolves when the
 * sheet has loaded or failed; a view that cannot fetch it still reads.
 *
 * @param {string} name The file's name beside this module.
 * @param {Document} doc
 * @returns {Promise<void>}
 */
function ensureSheet(name, doc) {
  let loading = sheets.get(name);
  if (!loading) {
    loading = new Promise((resolve) => {
      const link = doc.createElement("link");
      link.rel = "stylesheet";
      link.href = new URL(`./${name}`, import.meta.url).href;
      link.addEventListener("load", () => resolve(), { once: true });
      link.addEventListener("error", () => resolve(), { once: true });
      doc.head.append(link);
    });
    sheets.set(name, loading);
  }
  return loading;
}

/**
 * The Log, Charts, and Raw views' rules and the event kinds' and tool families' color
 * tokens (`agent-log.css`).
 *
 * @param {Document} [doc]
 * @returns {Promise<void>}
 */
export function ensureLogStyles(doc = document) {
  return ensureSheet("agent-log.css", doc);
}

/**
 * The Conversation view's rules (`conversation.css`), loaded on demand with Session.
 *
 * @param {Document} [doc]
 * @returns {Promise<void>}
 */
export function ensureConversationStyles(doc = document) {
  return ensureSheet("conversation.css", doc);
}

/**
 * Fetch one bounded page from `/api/plugin/agents/conversation`.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {Record<string, string>} query
 * @param {AbortSignal} signal
 */
export async function readConversation(mb, query, signal) {
  return /** @type {import("./conversation-state.js").ConversationPage} */ (
    /** @type {unknown} */ (
      await mb.perf.measureAsync("agents:conversationRead", () =>
        mb.fetchPluginData("agents", "conversation", query, { signal }),
      )
    )
  );
}

/**
 * Fetch `/api/plugin/agents/session` conditionally through the plugin SDK with
 * `If-None-Match` so unchanged snapshots return `304 Not Modified` with zero JSON decode
 * and zero header repaint while honoring mocked `mb.fetchPluginData` seams.
 *
 * @template T
 * @param {MetabrowserPublicSdk} mb
 * @param {string} path
 * @param {{etag?: string | null, signal?: AbortSignal}} [options]
 * @returns {Promise<{modified: true, etag: string | null, data: T} | {modified: false, etag: string | null, data: null}>}
 */
export async function fetchSessionConditional(mb, path, options) {
  if (typeof mb.fetchPluginDataConditional === "function") {
    const res = await mb.fetchPluginDataConditional("agents", "session", { path }, options);
    if (!res.modified) {
      return { modified: false, etag: res.etag, data: null };
    }
    return {
      modified: true,
      etag: res.etag,
      data: /** @type {T} */ (/** @type {unknown} */ (res.data)),
    };
  }
  const data = /** @type {T} */ (
    /** @type {unknown} */ (
      await mb.fetchPluginData("agents", "session", { path }, { signal: options?.signal })
    )
  );
  return { modified: true, etag: null, data };
}

/**
 * The home's, the list's, and the session page's rules (`agents-views.css`), and the color
 * tokens their event badges and tallies use (`agent-log.css`).
 *
 * @param {Document} [doc]
 * @returns {Promise<void>}
 */
export function ensureViewStyles(doc = document) {
  return Promise.all([ensureSheet("agents-views.css", doc), ensureLogStyles(doc)]).then(() => {});
}

/**
 * Open a session's file on a plain click, leaving a modified click or a middle click to
 * the browser, which opens the anchor's own address.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {MouseEvent} event
 * @param {HTMLElement} root The view's container: only anchors inside it count.
 * @returns {boolean} True when the click was handled.
 */
export function openSessionLink(mb, event, root) {
  const target = /** @type {Element | null} */ (event.target);
  const anchor = target?.closest?.("a[data-agents-open]");
  if (!anchor || !root.contains(anchor)) {
    return false;
  }
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
    return false;
  }
  const path = anchor.getAttribute("data-agents-open");
  if (!path) {
    return false;
  }
  event.preventDefault();
  void mb.navigation.open({ path });
  return true;
}

/**
 * HTML attributes that turn any anchor into a session opener.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} path
 */
export function sessionLinkAttributes(mb, path) {
  const href = mb.escapeHtml(mb.navigation.href({ path }));
  return `href="${href}" data-agents-open="${mb.escapeHtml(path)}"`;
}

/**
 * An anchor to a session's file, or its title alone when it has no file.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string} title
 * @param {string | null} path
 * @param {string} [className]
 */
export function sessionLinkHtml(mb, title, path, className = "agents-session-link") {
  const text = mb.escapeHtml(title);
  if (!path) {
    return `<span class="${className} agents-no-file">${text}</span>`;
  }
  return `<a class="${className}" ${sessionLinkAttributes(mb, path)}>${text}</a>`;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * @param {{title?: string | null, session_id: string}} row
 * @returns {string} A session's title, or a compact id when it has none.
 */
export function titleOf(row) {
  const title = row.title?.trim();
  if (title) {
    return title;
  }
  return UUID_RE.test(row.session_id) ? row.session_id.slice(0, 8) : row.session_id;
}

/**
 * A count summary's parts as markup, painted by the shell's one painter: each number bold,
 * the comma and the dot between groups muted, the dot hidden from assistive technology
 * (docs/design-system.md, "Count Summaries Bold Their Numbers"). The nodes are the SDK's;
 * this serializes them, since the views paint with `innerHTML`.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {MetabrowserCountParts} parts
 * @returns {string}
 */
export function countHtml(mb, parts) {
  return mb
    .countPartsNodes(parts)
    .map((node) =>
      typeof node === "string" ? mb.escapeHtml(node) : /** @type {Element} */ (node).outerHTML,
    )
    .join("");
}

/**
 * The dot between a line's groups, with a space either side so a line that wraps breaks
 * after it.
 *
 * @param {MetabrowserPublicSdk} mb
 * @returns {string}
 */
export function separatorHtml(mb) {
  return ` ${countHtml(mb, [{ separator: "·" }])} `;
}

/**
 * Markup groups joined by the design's separator; an empty group is left out.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {ReadonlyArray<string>} groups
 * @returns {string}
 */
export function joinGroups(mb, groups) {
  return groups.filter((group) => group !== "").join(separatorHtml(mb));
}

/** Renewal interval for an active `POST /api/plugin/agents/watch` lease (half the 30 s TTL). */
const WATCH_RENEW_MS = 15_000;
const WATCH_TTL_SECONDS = 30;
let nextLeaseSeq = 0;

/**
 * Maintain a deduplicated server-side SessionMonitor watch lease while a view is visible,
 * releasing only this view's `lease_id` on hide or dispose so sibling tabs stay live and
 * stopping renewals on terminal 4xx refusals (e.g. non-home files).
 *
 * @param {Record<string, unknown>} payload Scope descriptor (`{ scope: "home", folder }` or `{ scope: "session", path }`)
 * @param {{isVisible: () => boolean, subscribeVisibility: (listener: () => void) => () => void}} visibility
 * @returns {{dispose: () => void}}
 */
export function createWatchLease(payload, visibility) {
  const leaseId = `lease-${++nextLeaseSeq}-${Math.random().toString(36).slice(2, 10)}`;
  let disposed = false;
  let refused = false;
  let active = false;
  /** @type {number | null} */
  let timer = null;

  function clearTimer() {
    if (timer !== null) {
      window.clearInterval(timer);
      timer = null;
    }
  }

  /** @param {"watch" | "unwatch"} action */
  function post(action) {
    if (typeof fetch !== "function") {
      return;
    }
    const body =
      action === "watch"
        ? { ...payload, action: "watch", lease_id: leaseId, ttl: WATCH_TTL_SECONDS }
        : { ...payload, action: "unwatch", lease_id: leaseId };
    void fetch("/api/plugin/agents/watch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      keepalive: action === "unwatch",
    })
      .then((res) => {
        if (action === "watch" && (res.status === 400 || res.status === 404)) {
          refused = true;
          active = false;
          clearTimer();
        }
      })
      .catch(() => {});
  }

  function sync() {
    if (disposed || refused) {
      return;
    }
    const want = visibility.isVisible();
    if (want && !active) {
      active = true;
      post("watch");
      timer = window.setInterval(() => {
        if (!disposed && !refused && visibility.isVisible()) {
          post("watch");
        }
      }, WATCH_RENEW_MS);
    } else if (!want && active) {
      active = false;
      clearTimer();
      post("unwatch");
    }
  }

  const unsub = visibility.subscribeVisibility(sync);
  sync();

  return Object.freeze({
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      unsub();
      clearTimer();
      if (active) {
        active = false;
        post("unwatch");
      }
    },
  });
}
