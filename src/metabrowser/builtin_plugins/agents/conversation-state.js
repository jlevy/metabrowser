// A branch owns its cursors, loaded identities and serial requests. This also runs in
// the browserless Conversation golden.

// The nearest human prompt in a measured tool-heavy Codex session was 1,002 records
// and 5.03 MB behind the tail. Its 21 bounded requests took 0.88 s on warm loopback
// on 2026-12-04, excluding paint. Load earlier can continue beyond the opening budget.
const OPENING_LOOKBACK_PAGES = 24;
const OPENING_PAGE_ROWS = "120";

/** @typedef {{path: string} | {agent: string, id: string, home: string}} ConversationSubject */
/** @typedef {"latest" | "before" | "after"} ConversationDirection */

/** @typedef {{
 *   agent: string, session_id: string, home: string, title: string | null,
 *   origin?: string | null,
 *   status: string, last_activity: number | null, source_paths: string[],
 *   unavailable_reason: string | null, relation_kind?: "spawn" | "result" | "reference",
 *   relation_source?: "result_record" | "spawn_record" | "catalog_and_record"
 * }} ConversationSession */

/** @typedef {{
 *   id: string | null, phase: "call" | "result" | "complete",
 *   command?: string, cwd?: string, status?: string, exit_code?: number,
 *   duration_ms?: number, output?: string, paths?: string[], patches?: {path: string, text: string}[]
 * }} ConversationToolActivity */
/** @typedef {{
 *   id: string, kind: string, role: "user" | "assistant" | null,
 *   message_id?: string | null,
 *   timestamp: number | null, title: string | null, text: string | null, tool_name: string | null,
 *   locator: {source: string, path: string | null, ordinal: number | null, offset: number | null},
 *   raw: unknown, raw_omitted?: string | null, children: ConversationSession[],
 *   tool_activity?: ConversationToolActivity, tasks?: {text: string, status?: string}[],
 *   attachments?: {kind: "image" | "document", name?: string}[]
 * }} ConversationRow */

/** @typedef {{
 *   session: ConversationSession,
 *   source: {kind: string, path: string | null, watch_path: string | null, generation: string | null, notices: string[]},
 *   before: string | null, after: string | null, more: boolean, reset: boolean,
 *   rows: ConversationRow[],
 *   family: {parent: ConversationSession | null, children: ConversationSession[], children_total: number}
 * }} ConversationPage */

/** @param {ConversationSession} child @returns {ConversationSubject} */
export function childSubject(child) {
  const path = child.relation_source === "result_record" && child.source_paths[0];
  return path ? { path } : qualifiedSubject(child);
}

/** @param {ConversationSession} session */
function qualifiedSubject(session) {
  return { agent: session.agent, id: session.session_id, home: session.home };
}

/** @param {ConversationSession} session */
export function sessionKey(session) {
  return JSON.stringify(qualifiedSubject(session));
}

/** @param {ConversationSubject} subject
 * @param {(query: Record<string, string>, signal: AbortSignal) => Promise<ConversationPage>} read
 * @param {(page: ConversationPage, rows: ConversationRow[], direction: ConversationDirection, openingOlder: boolean) => void} paint
 */
export function createConversationState(subject, read, paint) {
  /** @type {Set<string>} */
  const seen = new Set();
  /** @type {Set<string>} */
  const assistantMessages = new Set();
  /** @type {{direction: ConversationDirection, controller: AbortController} | null} */
  let pending = null;
  /** @type {string | null} */
  let before = null;
  /** @type {string | null} */
  let after = null;
  let more = false;
  let disposed = false;
  let revision = 0;
  let findingPrompt = false;

  /** @param {ConversationPage} page */
  function shouldReadEarlier(page) {
    return (
      page.before !== null &&
      page.session?.origin !== "review" &&
      !page.rows.some((row) => row.kind === "prompt")
    );
  }

  /** @param {ConversationDirection} direction @param {boolean} [openingOlder] */
  async function loadPage(direction, openingOlder = false) {
    const cursor = direction === "latest" ? null : direction === "before" ? before : after;
    if (disposed || pending || (direction !== "latest" && cursor === null)) {
      return;
    }
    const controller = new AbortController();
    const request = { direction, controller };
    pending = request;
    try {
      const query =
        cursor === null
          ? subject
          : {
              ...subject,
              [direction]: cursor,
              ...(openingOlder ? { limit: OPENING_PAGE_ROWS } : {}),
            };
      const page = await read(query, controller.signal);
      if (pending !== request) {
        return;
      }
      if (page.reset || direction === "latest") {
        seen.clear();
        assistantMessages.clear();
      }
      if (page.reset || direction !== "after") {
        before = page.before;
      }
      if (page.reset || direction !== "before") {
        after = page.after;
        more = page.more;
      }
      /** @type {ConversationRow[]} */
      const rows = [];
      for (const row of page.rows) {
        if (seen.has(row.id)) {
          continue;
        }
        seen.add(row.id);
        if (row.kind === "text" && row.role === "assistant" && row.message_id) {
          if (assistantMessages.has(row.message_id)) {
            rows.push({
              ...row,
              kind: "context",
              role: null,
              title: "Additional message source",
              text: null,
            });
            continue;
          }
          assistantMessages.add(row.message_id);
        }
        rows.push(row);
      }
      if (direction === "latest" && "path" in subject) {
        findingPrompt = shouldReadEarlier(page);
      }
      paint(page, rows, direction, openingOlder);
      return page;
    } catch (error) {
      if (pending === request) {
        throw error;
      }
    } finally {
      if (pending === request) {
        pending = null;
      }
    }
  }

  /** @param {ConversationDirection} direction */
  async function load(direction) {
    if (direction !== "latest" || !("path" in subject)) {
      await loadPage(direction);
      return;
    }
    if (pending || disposed) {
      return;
    }
    const epoch = revision;
    // The tail paints before walking backward. File reads remain serial and hide or
    // disposal cancels the active page plus the rest of the walk.
    try {
      let page = await loadPage(direction);
      for (
        let earlier = 0;
        earlier < OPENING_LOOKBACK_PAGES && epoch === revision && page && shouldReadEarlier(page);
        earlier++
      ) {
        const cursor = page.before;
        page = await loadPage("before", true);
        if (page?.reset || page?.before === cursor) {
          break;
        }
      }
    } finally {
      if (epoch === revision) {
        findingPrompt = false;
      }
    }
  }

  return {
    load,
    state: () => ({ before, after, more, pending: pending?.direction ?? null, findingPrompt }),
    /** @param {ConversationDirection} [direction] */
    cancel(direction) {
      if (direction === undefined) {
        revision++;
        findingPrompt = false;
      }
      if (pending && (!direction || pending.direction === direction)) {
        const { controller } = pending;
        pending = null;
        controller.abort();
      }
    },
    dispose() {
      disposed = true;
      this.cancel();
    },
  };
}

/** @param {string} text */
function searchable(text) {
  return text.normalize("NFC").toLowerCase();
}

/** Search only materialized records, in transcript order. Source payloads and
 * nested branches have their own inspection surfaces and are not searched here. */
export function createConversationSearch() {
  /** @type {{ id: string, text: string }[]} */
  let records = [];
  /** @type {string[]} */
  let matches = [];
  /** @type {string | null} */
  let selected = null;
  let query = "";

  function refresh() {
    matches = query ? records.filter(({ text }) => text.includes(query)).map(({ id }) => id) : [];
    if (selected !== null && !matches.includes(selected)) {
      selected = null;
    }
  }

  return {
    /** @param {ConversationRow[]} rows @param {boolean} prepend */
    add(rows, prepend) {
      const batch = rows.map(
        ({ id, title, text, tool_name: name, tool_activity: tool, tasks, attachments }) => ({
          id,
          text: searchable(
            [
              title,
              text,
              name,
              tool?.command,
              tool?.cwd,
              tool?.output,
              ...(tool?.paths ?? []),
              ...(attachments ?? []).map(({ kind, name }) => name ?? kind),
              ...(tasks ?? []).flatMap(({ text, status }) => [text, status]),
            ]
              .filter(Boolean)
              .join("\n"),
          ),
        }),
      );
      if (prepend) {
        records = batch.concat(records);
      } else {
        records.push(...batch);
      }
      if (batch.length) {
        refresh();
      }
    },
    clear() {
      records = [];
      refresh();
    },
    /** @param {string} value */
    setQuery(value) {
      query = searchable(value.trim());
      selected = null;
      refresh();
    },
    /** @param {-1 | 1} step */
    move(step) {
      if (!matches.length) {
        return null;
      }
      const current = selected === null ? -1 : matches.indexOf(selected);
      const start = current < 0 ? (step === 1 ? -1 : 0) : current;
      selected = matches[(start + step + matches.length) % matches.length];
      return selected;
    },
    state: () => ({
      active: Boolean(query),
      count: matches.length,
      position: selected === null ? 0 : matches.indexOf(selected) + 1,
    }),
  };
}

/** Exact one-to-one links between loaded call and result records in one branch.
 * If a provider repeats an ID for distinct calls or results, remove the link
 * rather than claiming which record was its peer. */
export function createConversationToolPairs() {
  /** @type {Map<string, { call?: string, result?: string } | null>} */
  const activity = new Map();
  /** @type {Map<string, string>} */
  const peers = new Map();

  return {
    /** @param {ConversationRow} row @returns {string[]} */
    add(row) {
      const tool = row.tool_activity;
      if (!tool?.id || tool.phase === "complete") {
        return [];
      }
      const existing = activity.get(tool.id);
      if (existing === null) {
        return [];
      }
      const pair = existing ?? {};
      if (pair[tool.phase] === row.id) {
        return [];
      }
      if (pair[tool.phase]) {
        const previous = [pair.call, pair.result].filter((id) => typeof id === "string");
        for (const id of previous) {
          peers.delete(id);
        }
        activity.set(tool.id, null);
        return previous;
      }
      pair[tool.phase] = row.id;
      activity.set(tool.id, pair);
      if (pair.call && pair.result) {
        peers.set(pair.call, pair.result);
        peers.set(pair.result, pair.call);
        return [pair.call, pair.result];
      }
      return [];
    },
    /** @param {string} rowID */
    peer(rowID) {
      return peers.get(rowID);
    },
    clear() {
      peers.clear();
      activity.clear();
    },
  };
}
