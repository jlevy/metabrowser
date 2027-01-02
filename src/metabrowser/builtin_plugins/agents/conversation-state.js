// A conversation branch owns its cursors, loaded identities, activity grouping,
// windowed-DOM trim planning, loaded-record search, and 1:1 tool call/result pairing.
// Runs browserlessly in `tests/dom/agents-conversation-session.js`.

/** Maximum rendered top-level groups retained in one conversation branch's DOM.
 * Keeps multi-thousand-step (20+ MiB) sessions smooth during scroll and live tailing. */
export const MAX_RENDERED_GROUPS = 200;

/** Maximum rows merged into one collapsible Activity block so long tool-only runs remain
 * bounded by MAX_RENDERED_GROUPS instead of growing one giant disclosure node indefinitely. */
export const MAX_ACTIVITY_GROUP_ROWS = 80;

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
 *   lookback_pages?: number,
 *   rows: ConversationRow[],
 *   family: {parent: ConversationSession | null, children: ConversationSession[], children_total: number}
 * }} ConversationPage */

/** @typedef {{kind: "message" | "activity", rows: ConversationRow[]}} ConversationGroup */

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

/** Maximum unique prose fragments pre-rendered synchronously before first paint.
 * Covers the newest visible viewport turns (zero raw-Markdown flash on Frame 1) while
 * deferring older off-screen turns on multi-dozen-turn pages to a post-paint batch.
 * Measured at 5.6 ms cold (1-IPC batch) and < 1 ms warm for 8 fragments vs. 40.5 ms
 * for 64 fragments (2027-01-01). */
export const TAIL_PRERENDER_MAX_FRAGMENTS = 8;

/** Collect unique prose Markdown strings on a Conversation page that should be
 * batch-rendered before first paint so assistant messages never flash unformatted raw text.
 * Structured JSON messages are excluded so they continue mounting via StructuredTree.
 *
 * @param {ReadonlyArray<ConversationRow>} rows
 * @param {(text: string) => boolean} isStructured
 * @returns {string[]}
 */
export function collectPrerenderableProse(rows, isStructured) {
  /** @type {Set<string>} */
  const unique = new Set();
  for (const row of rows) {
    const prose = (row.kind === "text" && row.role === "assistant") || row.kind === "plan";
    if (!prose || typeof row.text !== "string" || !row.text) {
      continue;
    }
    if (isStructured(row.text)) {
      continue;
    }
    unique.add(row.text);
  }
  return [...unique];
}

/** Split collected prose into the visible edge (awaited before `paint()`) and
 * off-screen turns (hydrated in a background batch immediately after `paint()`).
 *
 * Opening loads (`direction === "latest"`) render chronologically at `scrollTop = 0`,
 * so `"start"` prerenders the top visible turns on Frame 1 with zero raw-Markdown flash
 * and defers off-screen lower turns. Prepended (`"before"`) and appended (`"after"`)
 * pages sit adjacent to the reader's boundary at the end of their slice, so `"end"`
 * prerenders their tail first.
 *
 * @param {ReadonlyArray<string>} proseTexts
 * @param {number} [limit]
 * @param {"start" | "end"} [edge]
 * @returns {{immediate: string[], deferred: string[]}}
 */
export function splitPrerenderProse(
  proseTexts,
  limit = TAIL_PRERENDER_MAX_FRAGMENTS,
  edge = "start",
) {
  if (limit <= 0) {
    return { immediate: [], deferred: [...proseTexts] };
  }
  if (proseTexts.length <= limit) {
    return { immediate: [...proseTexts], deferred: [] };
  }
  if (edge === "end") {
    const cut = proseTexts.length - limit;
    return {
      immediate: proseTexts.slice(cut),
      deferred: proseTexts.slice(0, cut),
    };
  }
  return {
    immediate: proseTexts.slice(0, limit),
    deferred: proseTexts.slice(limit),
  };
}

/** Group consecutive non-message rows into bounded collapsible activity blocks while
 * keeping user prompts and assistant replies standalone.
 * @param {ConversationRow[]} rows
 * @param {number} [maxActivityRows]
 * @returns {ConversationGroup[]}
 */
export function conversationGroups(rows, maxActivityRows = MAX_ACTIVITY_GROUP_ROWS) {
  /** @type {ConversationGroup[]} */
  const groups = [];
  for (const row of rows) {
    const message = row.kind === "prompt" || (row.kind === "text" && row.role === "assistant");
    const previous = groups.at(-1);
    if (!message && previous?.kind === "activity" && previous.rows.length < maxActivityRows) {
      previous.rows.push(row);
    } else {
      groups.push({ kind: message ? "message" : "activity", rows: [row] });
    }
  }
  return groups;
}

/** Plan cross-page activity merging when prepending (`direction === "before"`) or
 * appending (`direction === "after"`) new groups beside an existing list whose edge
 * group may already be an `"activity"` block (respecting `maxActivityRows`).
 *
 * @param {ConversationGroup[]} incoming
 * @param {"before" | "after"} direction
 * @param {boolean} edgeIsActivity
 * @param {number} [edgeCount]
 * @param {number} [maxActivityRows]
 * @returns {{mergedRows: ConversationRow[], standaloneGroups: ConversationGroup[]}}
 */
export function planBoundaryActivityMerge(
  incoming,
  direction,
  edgeIsActivity,
  edgeCount = 0,
  maxActivityRows = MAX_ACTIVITY_GROUP_ROWS,
) {
  const room = Math.max(0, maxActivityRows - edgeCount);
  if (!edgeIsActivity || incoming.length === 0 || room === 0) {
    return { mergedRows: [], standaloneGroups: incoming };
  }
  if (direction === "before") {
    const last = incoming.at(-1);
    if (last?.kind === "activity" && last.rows.length <= room) {
      return { mergedRows: last.rows, standaloneGroups: incoming.slice(0, -1) };
    }
    return { mergedRows: [], standaloneGroups: incoming };
  }
  const first = incoming[0];
  if (first?.kind === "activity" && first.rows.length <= room) {
    return { mergedRows: first.rows, standaloneGroups: incoming.slice(1) };
  }
  return { mergedRows: [], standaloneGroups: incoming };
}

/** Compute how many far-offscreen groups to evict to keep rendered DOM groups within
 * `maxGroups` (`MAX_RENDERED_GROUPS`). When prepending earlier messages, evicts from the
 * bottom (`"end"`); when appending newer messages, evicts from the top (`"start"`).
 *
 * @param {number} currentCount
 * @param {"before" | "after" | "latest"} direction
 * @param {number} [maxGroups]
 * @returns {{side: "start" | "end", dropCount: number}}
 */
export function computeWindowTrim(currentCount, direction, maxGroups = MAX_RENDERED_GROUPS) {
  const excess = currentCount - maxGroups;
  if (excess <= 0) {
    return { side: direction === "before" ? "end" : "start", dropCount: 0 };
  }
  return { side: direction === "before" ? "end" : "start", dropCount: excess };
}

/** @param {ConversationSubject} subject
 * @param {(query: Record<string, string>, signal: AbortSignal) => Promise<ConversationPage>} read
 * @param {(page: ConversationPage, rows: ConversationRow[], direction: ConversationDirection) => void} paint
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

  /** @param {ConversationDirection} direction */
  async function load(direction) {
    const cursor = direction === "latest" ? null : direction === "before" ? before : after;
    if (disposed || pending || (direction !== "latest" && cursor === null)) {
      return;
    }
    const controller = new AbortController();
    const request = { direction, controller };
    pending = request;
    try {
      const query = cursor === null ? subject : { ...subject, [direction]: cursor };
      const page = await read(query, controller.signal);
      if (pending !== request) {
        return;
      }
      // Never clobber live cursors if a non-reset incremental page returns unavailable.
      if (direction !== "latest" && !page.reset && page.source.kind === "unavailable") {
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
      paint(page, rows, direction);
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

  return {
    load,
    state: () => ({ before, after, more, pending: pending?.direction ?? null }),
    /** @param {ConversationDirection} [direction] */
    cancel(direction) {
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
              ...(attachments ?? []).map(({ kind, name: attName }) => attName ?? kind),
              ...(tasks ?? []).flatMap(({ text: taskText, status }) => [taskText, status]),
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
    /** Remove evicted row IDs when windowed DOM trims far-offscreen groups.
     * @param {ReadonlySet<string>} evictedIds
     */
    remove(evictedIds) {
      if (!evictedIds.size) {
        return;
      }
      records = records.filter(({ id }) => !evictedIds.has(id));
      refresh();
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
    /** Remove evicted row IDs and return surviving peer IDs whose links became dangling.
     * @param {ReadonlySet<string>} evictedIds
     * @returns {string[]}
     */
    remove(evictedIds) {
      if (!evictedIds.size) {
        return [];
      }
      /** @type {string[]} */
      const affected = [];
      for (const id of evictedIds) {
        const peer = peers.get(id);
        peers.delete(id);
        if (peer && !evictedIds.has(peer)) {
          peers.delete(peer);
          affected.push(peer);
        }
      }
      for (const [toolId, pair] of activity) {
        if (!pair) {
          continue;
        }
        if (
          (pair.call && evictedIds.has(pair.call)) ||
          (pair.result && evictedIds.has(pair.result))
        ) {
          if (pair.call && evictedIds.has(pair.call)) {
            delete pair.call;
          }
          if (pair.result && evictedIds.has(pair.result)) {
            delete pair.result;
          }
          if (!pair.call && !pair.result) {
            activity.delete(toolId);
          }
        }
      }
      return affected;
    },
    clear() {
      peers.clear();
      activity.clear();
    },
  };
}
