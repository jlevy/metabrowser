// A branch owns its cursors, loaded identities and serial requests. This also runs in
// the browserless Conversation golden.

/** @typedef {{path: string} | {agent: string, id: string, home: string}} ConversationSubject */
/** @typedef {"latest" | "before" | "after"} ConversationDirection */

/** @typedef {{
 *   agent: string, session_id: string, home: string, title: string | null,
 *   status: string, last_activity: number | null, source_paths: string[],
 *   unavailable_reason: string | null, relation_kind?: "spawn" | "result" | "reference"
 * }} ConversationSession */

/** @typedef {{
 *   id: string, kind: string, role: "user" | "assistant" | null,
 *   timestamp: number | null, title: string | null, text: string | null, tool_name: string | null,
 *   locator: {source: string, path: string | null, ordinal: number | null, offset: number | null},
 *   raw: unknown, raw_omitted?: string | null, children: ConversationSession[]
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
  return { agent: child.agent, id: child.session_id, home: child.home };
}

/** @param {ConversationSession} session */
export function sessionKey(session) {
  return JSON.stringify(childSubject(session));
}

/** @param {ConversationSubject} subject
 * @param {(query: Record<string, string>, signal: AbortSignal) => Promise<ConversationPage>} read
 * @param {(page: ConversationPage, rows: ConversationRow[], direction: ConversationDirection) => void} paint
 */
export function createConversationState(subject, read, paint) {
  /** @type {Set<string>} */
  const seen = new Set();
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
      if (page.reset || direction === "latest") {
        seen.clear();
      }
      if (page.reset || direction !== "after") {
        before = page.before;
      }
      if (page.reset || direction !== "before") {
        after = page.after;
        more = page.more;
      }
      const rows = page.rows.filter(({ id }) => {
        if (seen.has(id)) {
          return false;
        }
        seen.add(id);
        return true;
      });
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
