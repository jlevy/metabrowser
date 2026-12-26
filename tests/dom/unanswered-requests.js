// What a recorded server was sent, and the ways it leaves a request without an answer, for
// the sessions that tell what a view of the GitHub plugin does then. Such a session makes
// its server of `recordRequests`, so a story sets the server's `fault` and reads its `log`.

/** The ways a server that cannot answer is met. */
const FAULTS = ["refused", "answered 500", "never answered"];
/** The one more there is for what an answer carries: its body never ends. */
const UNFINISHED = "never finished";

/** One answer, as a page reads what `fetch` gives it. A *body* left out is not JSON. */
function response(status, body, headers = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (name) => headers[name] ?? null },
    json: async () => {
      if (body === undefined) {
        throw new SyntaxError("Unexpected token 'S', \"Server got \"... is not valid JSON");
      }
      return body;
    },
  };
}

/**
 * The requests a server is sent from now on, each at its second on *clock*. *bounded* tells
 * whether a signal ends at a deadline (`clockDeadlines` in request-deadlines.js).
 */
function recordRequests({ clock, bounded }) {
  const from = clock.now();
  const server = {
    /** How each request `faulty` picks goes without an answer, or null while none does. */
    fault: /** @type {string | null} */ (null),
    faulty: (_request) => true,
    log: /** @type {{at: number, line: string}[]} */ ([]),
    note(line) {
      const at = (clock.now() - from) / 1000;
      server.log.push({ at, line: `${String(at).padStart(3)} s ${line}` });
    },
    /** Note *what* was sent under *signal*, saying so if no deadline ends it. */
    sent(what, signal, outcome) {
      server.note(`${what}${bounded(signal) ? "" : " (no deadline)"} -> ${outcome}`);
    },
    /** What `fetch` gives for a request with no answer, or null when the routes have one. */
    unanswered(request, what, signal) {
      const { fault } = server;
      if (fault === null || !server.faulty(request)) {
        return null;
      }
      server.sent(what, signal, fault);
      if (fault === "refused") {
        return Promise.reject(new TypeError("Failed to fetch"));
      }
      if (fault === "answered 500") {
        return Promise.resolve(response(500, undefined));
      }
      const nothing = new Promise((_resolve, reject) => {
        signal?.addEventListener(
          "abort",
          () => {
            server.note(`given up: ${what}`);
            reject(signal.reason);
          },
          { once: true },
        );
      });
      return fault === UNFINISHED
        ? Promise.resolve({ ...response(200), json: () => nothing })
        : nothing;
    },
  };
  return server;
}

module.exports = { FAULTS, recordRequests, response, UNFINISHED };
