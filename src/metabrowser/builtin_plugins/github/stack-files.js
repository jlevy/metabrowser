// A native stack's combined changed files, for the tree under its Stack Overview row in the
// Pulls tab (mb-odt4): the files the stack's own page lists in its Diff summary, from the
// same two reads, so the two cannot differ.
//
// The stack's page reads `GET stack` for the stack's combined comparison and then that
// comparison through the diff view, and its Diff summary lists the comparison's files
// (stack-page.js, `showSummary`). `createStackFileList` makes the same two reads and answers
// them as a list of changed files in the envelope a pull request's `pull-files` route
// answers (pull-files-tree.js, `FileListSource`), so the Pulls tab's one tree controller and
// one paint draw a stack's files as they draw a pull request's: the same rows, folders, keys,
// loading line, and notices. The rows are the Diff summary's own, which the diff view makes
// of the comparison it read (`summaryRows` in builtin_plugins/diff/index.js), and the shared
// changed-files tree orders them, as it orders the Diff summary's.
//
// When it is read, and what it costs: nothing until a reader opens the Stack Overview row's
// files, as a pull request's list is read when its row opens. Then one `GET stack`, which
// runs no GitHub call and no fetch (pull_stack.py), and, once for each comparison, the
// comparison itself, at the address the stack's page asks, so the browser's cache and the
// document's keep of comparisons answer whichever of the two asks second. While the tree
// stays open the stack is read again once a freshness window, and a comparison already
// read is not read again.
//
// A stack whose members are not all fetched (`pending`) has no comparison yet. Opening
// the tree asks `pull-refresh` for the missing members, using the stack page's rule for
// members without a cached comparison. An ask the server did not start is settled. An
// accepted ask is settled after two later reads find its member still pending and idle.
// When the server caps admissions, the tree continues when a member frees a slot.
// Once no fetch is underway, a settled failure offers Retry through the same file tree.
//
// Nothing here touches the DOM: tests/dom/github-pulls-stack-files-session.js runs it from
// the command line.

import { browserRequests } from "./operational-requests.js";
import { diffComparison, STACK_ROUTE, stackMemberRefresh } from "./stack-page.js";

const REFRESH_ROUTE = "/api/plugin/github/pull-refresh";
// How long a stack's list read whole is taken as fresh before the open tree reads the stack
// again: the pull routes' own freshness window (`FRESHNESS_WINDOW_S`, mirror_refresh.py),
// which a pull request's list answers in `fresh_for_s` and the `stack` route does not
// answer, so it is stated here, and tests/test_github_stack_design.py holds it to the
// server's value. A read is `GET stack`, cached parses and no Git once the comparison is
// listed (pull_stack.py, "What a read runs").
export const STACK_FILES_FRESH_S = 60;
// How many reads must find a member still pending, with no fetch of it running, after the
// server took the ask for it, before its fetch is taken as failed: the first may have been
// answered as the fetch ended and before its record was written, as the stack's page allows
// (stack-page.js, `asksAfterRead`).
const FAILED_AFTER_READS = 2;
// The outcome a stack with no combined comparison is listed with, which the tree words
// (pull-files-tree.js, `FILE_FAILURES`).
export const STACK_NOT_ONE_COMPARISON = "stack_not_one_comparison";

/**
 * @typedef {import("./stack-page.js").StackEnvelope} StackEnvelope
 * @typedef {import("./pull-files-tree.js").FilesEnvelope} FilesEnvelope
 * @typedef {import("./pull-files-tree.js").FileListSource} FileListSource
 */

/**
 * A stack's answer as far as the list reads it.
 *
 * @param {unknown} value
 * @returns {value is StackEnvelope}
 */
function isStackAnswer(value) {
  const answer = /** @type {Record<string, unknown> | null} */ (value);
  return (
    answer !== null &&
    typeof answer === "object" &&
    typeof answer.state === "string" &&
    Array.isArray(answer.members) &&
    typeof answer.truncated === "boolean"
  );
}

/**
 * A stack's answer as a list of changed files. Pure.
 *
 * *rows* are the files of the answer's comparison, or null while it has none or they are
 * not read; *offset* is the window asked for, which a list whose rows are held asks past
 * (`holdFileList`), so a read that changes nothing carries no rows. A stack with a
 * comparison is `current`, whole, and listed from it, under the comparison's key; one
 * waiting on its members is `pending`, `refreshing` while a member is fetched; one whose
 * member could not be fetched (*failed*), or that cannot be shown as one comparison, is
 * `absent`, its last refresh ended so, and the tree says which.
 *
 * @param {StackEnvelope} answer
 * @param {MetabrowserChangedFileRow[] | null} rows
 * @param {number} offset
 * @param {{failed?: boolean, refreshing?: boolean, at?: string}} [how]
 * @returns {FilesEnvelope}
 */
export function stackFilesEnvelope(answer, rows, offset, how = {}) {
  const comparison = answer.state === "current" ? answer.comparison : null;
  /** @type {FilesEnvelope} */
  const none = {
    state: "absent",
    reason: answer.reason,
    number: answer.number,
    source: null,
    generation: null,
    listed_from: null,
    fetched_at: answer.fetched_at,
    reader: null,
    head: null,
    base: null,
    fresh_for_s: STACK_FILES_FRESH_S,
    refreshing: false,
    last_refresh: null,
    fetched: 0,
    pages: 0,
    last_page: null,
    complete: false,
    capped: false,
    truncated: false,
    offset: 0,
    limit: 0,
    rows: [],
  };
  if (comparison !== null && rows !== null) {
    return {
      ...none,
      state: "current",
      reason: null,
      generation: comparison.key,
      listed_from: "comparison",
      head: comparison.right,
      base: comparison.left,
      fetched: rows.length,
      pages: 1,
      complete: true,
      truncated: answer.truncated,
      offset,
      limit: rows.length,
      rows: rows.slice(offset),
    };
  }
  /** @param {string} outcome */
  const ended = (outcome) => ({ outcome, message: null, reset_at: null, at: how.at ?? "" });
  if (answer.state === "absent") {
    // A stack that is one no longer, or cannot be shown as one comparison, has no list a
    // wait would bring: the tree says so at once, with Retry, where a server that serves
    // no GitHub repository keeps its own words (`not_github`).
    return answer.reason === "not_github"
      ? none
      : { ...none, last_refresh: ended(STACK_NOT_ONE_COMPARISON) };
  }
  if (how.failed === true) {
    return { ...none, reason: null, last_refresh: ended("gh_failed") };
  }
  return {
    ...none,
    state: "pending",
    reason: null,
    refreshing: how.refreshing === true,
  };
}

/**
 * One stack's list of changed files, read as its page reads them.
 *
 * `request` is the panel's; `rows` reads a comparison's files, the Diff summary's rows of it,
 * or null where they cannot be had, which the panel answers through the diff view; `now`
 * says when a failure was found. The shared metadata policy bounds stack reads and
 * refresh acknowledgements, never comparison downloads.
 *
 * @param {{
 *   requests?: import("./operational-requests.js").OperationalRequests,
 *   request(
 *     method: "GET" | "POST",
 *     route: string,
 *     options: {body?: unknown, signal?: AbortSignal},
 *   ): Promise<{status: number, body: unknown}>,
 *   rows(
 *     comparison: ReturnType<typeof diffComparison>,
 *     signal: AbortSignal,
 *   ): Promise<MetabrowserChangedFileRow[] | null>,
 *   now(): number,
 * }} deps
 * @param {number} stack
 * @param {string} label What the tree is called, before its count.
 * @returns {FileListSource}
 */
export function createStackFileList(deps, stack, label) {
  const requests = deps.requests ?? browserRequests;
  /** The comparison whose files are held. @type {{key: string, rows: MetabrowserChangedFileRow[]} | null} */
  let held = null;
  /** The comparison whose files are being read. @type {{key: string} | null} */
  let readingRows = null;
  /** The stack's last answer, which a refresh asks about. @type {StackEnvelope | null} */
  let last = null;
  let reads = 0;
  // A refused admission holds the remaining requests until a read sees a slot free.
  let admissionBlocked = false;
  let admissionVersion = 0;
  /** Only reads sent after an accepted ask can confirm it ended. A declined ask has no
   * job to wait for. Keys include the held head so a new member version can be asked.
   * @type {Map<string, {after: number, idleReadsLeft: number, uncertain: boolean}>}
   */
  const asked = new Map();

  /** @param {StackEnvelope} answer */
  function fetching(answer) {
    return (
      answer.members.some((member) => member.fetching === true) ||
      [...asked.values()].some((ask) => ask.idleReadsLeft > 0)
    );
  }

  /** @param {StackEnvelope} answer */
  function candidates(answer) {
    return answer.members
      .filter((member) => member.pending && member.fetching !== true)
      .map(stackMemberRefresh)
      .filter((member) => !asked.has(member.key));
  }

  /** @param {StackEnvelope} answer */
  function refreshDue(answer) {
    return answer.state === "pending" && !admissionBlocked && candidates(answer).length > 0;
  }

  /** @param {StackEnvelope} answer @param {number} read */
  function noteEnded(answer, read) {
    const pending = new Map(
      answer.members
        .filter((member) => member.pending)
        .map((member) => [stackMemberRefresh(member).key, member]),
    );
    const stillFetching = new Set(
      answer.members.filter((member) => member.fetching === true).map((member) => member.number),
    );
    let released =
      last?.members.some(
        (member) => member.fetching === true && !stillFetching.has(member.number),
      ) === true;
    for (const [key, ask] of asked) {
      const member = pending.get(key);
      if (member === undefined) {
        released ||= read > ask.after && (ask.idleReadsLeft > 0 || ask.uncertain);
        asked.delete(key);
      } else if (read > ask.after) {
        if (member.fetching === true && ask.uncertain) {
          ask.uncertain = false;
          released = true;
        }
        if (ask.idleReadsLeft > 0) {
          ask.idleReadsLeft = member.fetching === true ? FAILED_AFTER_READS : ask.idleReadsLeft - 1;
          released ||= ask.idleReadsLeft === 0;
        }
      }
    }
    // A lost acknowledgement pauses the batch until that member's job is observed or
    // Retry is explicit. Idle polls cannot start N more sequentially stalled requests.
    const uncertain = [...asked.values()].some((ask) => ask.uncertain);
    if ((!uncertain && released) || (last?.state === "pending" && answer.state !== "pending")) {
      admissionBlocked = false;
      admissionVersion += 1;
    }
  }

  /** @param {StackEnvelope} answer @param {number} offset */
  function fileEnvelope(answer, offset) {
    const key = answer.state === "current" ? answer.comparison?.key : undefined;
    const rows = held !== null && held.key === key ? held.rows : null;
    const refreshing = (readingRows !== null && readingRows.key === key) || fetching(answer);
    return stackFilesEnvelope(answer, rows, offset, {
      refreshing,
      failed: answer.state === "pending" && !refreshing && !refreshDue(answer),
      at: new Date(deps.now()).toISOString(),
    });
  }

  return {
    label,
    async read(query, signal) {
      const read = ++reads;
      const answer = await requests.readMetadata(
        (child) =>
          deps.request("GET", `${STACK_ROUTE}?number=${stack}`, {
            signal: child,
          }),
        signal,
      );
      signal.throwIfAborted();
      if (answer.status !== 200 || !isStackAnswer(answer.body)) {
        return { status: answer.status === 200 ? 502 : answer.status, body: null };
      }
      noteEnded(answer.body, read);
      last = answer.body;
      const comparison = last.state === "current" ? last.comparison : null;
      if (comparison === null) {
        held = null;
      } else if (held?.key !== comparison.key) {
        const reading = { key: comparison.key };
        readingRows = reading;
        try {
          const rows = await deps.rows(diffComparison(comparison), signal);
          signal.throwIfAborted();
          if (rows === null) {
            return { status: 502, body: null };
          }
          held = { key: comparison.key, rows };
        } finally {
          if (readingRows === reading) {
            readingRows = null;
          }
        }
      }
      const offset = Number(/(?:^|&)offset=(\d+)$/.exec(query)?.[1] ?? 0);
      return {
        status: 200,
        body: fileEnvelope(last, offset),
      };
    },
    refreshDue: () => last !== null && refreshDue(last),
    async refresh(retry, signal) {
      signal.throwIfAborted();
      if (last === null) {
        return { status: 409, body: { code: null } };
      }
      if (retry) {
        asked.clear();
        admissionBlocked = false;
      }
      /** @type {string | null} */
      let refused = null;
      let taken = 0;
      for (const member of candidates(last)) {
        if (admissionBlocked || last.state !== "pending") {
          break;
        }
        // The stack may have changed while a previous POST was on its way.
        if (
          !last.members.some(
            (current) =>
              current.pending &&
              current.fetching !== true &&
              stackMemberRefresh(current).key === member.key,
          )
        ) {
          continue;
        }
        // Closing the tree drops unsent asks. A POST already sent can admit its job, so
        // only its acknowledgement deadline aborts the transport, not the tree's owner.
        signal.throwIfAborted();
        const version = admissionVersion;
        const answer = await requests
          .acknowledge((child) =>
            deps.request("POST", REFRESH_ROUTE, {
              body: { number: member.number, ...(retry || member.retry ? { retry: true } : {}) },
              signal: child,
            }),
          )
          .catch(() => null);
        signal.throwIfAborted();
        const accepted = answer?.status === 202;
        const code = /** @type {{code?: unknown} | null | undefined} */ (answer?.body)?.code;
        if (answer?.status === 429 && code === "too_many") {
          if (version === admissionVersion) {
            admissionBlocked = true;
            refused = code;
          }
          break;
        }
        if (
          last.members.some(
            (current) => current.pending && stackMemberRefresh(current).key === member.key,
          )
        ) {
          asked.set(member.key, {
            after: reads,
            // A lost acknowledgement can still have started a job. Observe the same
            // grace as an accepted ask before treating an idle member as failed.
            idleReadsLeft: accepted || answer === null ? FAILED_AFTER_READS : 0,
            uncertain: answer === null,
          });
          if (answer === null) {
            admissionBlocked = true;
          }
        }
        if (accepted) {
          taken += 1;
        } else if (answer?.status !== 200) {
          refused ??= typeof code === "string" ? code : "";
        }
        if (answer === null) {
          break;
        }
      }
      const files = fileEnvelope(last, 0);
      if (refused !== null && files.state === "absent") {
        return { status: 503, body: { code: refused === "" ? null : refused } };
      }
      return {
        status: taken > 0 ? 202 : 200,
        body: {
          // A refresh's answer carries no rows.
          files: { ...files, rows: [] },
        },
      };
    },
  };
}
