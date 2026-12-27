// What a recorded server was sent, and the ways it leaves a request without an answer, for
// the sessions that tell what a view of the GitHub plugin does then. Such a session makes
// its server of `recordRequests`, so a story sets the server's `fault` and reads its `log`.

/**
 * The ways a server that cannot answer is met. The third is what every route of a plugin
 * that raised, or that refused with a 5xx, is answered with (`pluginError`).
 */
const FAULTS = ["refused", "answered 500", "answered plugin_error", "never answered"];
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
 * The body the dispatcher sends, with HTTP 200, in place of what *route* would have answered
 * (`_plugin_error_response` in plugin_loader/static_assets.py).
 */
function pluginError(route) {
  return {
    type: "plugin_error",
    plugin: "github",
    route,
    error: "Could not load this view's data.",
    detail: "in use, try again in a moment",
    warning:
      "Metabrowser returned a degraded plugin warning instead of a server 500. " +
      "Check the server log for the traceback.",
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
    /** How many seconds the answer to a request takes. It says how things were when sent. */
    late: (_request) => 0,
    log: /** @type {{at: number, line: string}[]} */ ([]),
    note(line) {
      const at = (clock.now() - from) / 1000;
      server.log.push({ at, line: `${String(at).padStart(3)} s ${line}` });
    },
    /** Note *what* was sent under *signal*, saying so if no deadline ends it. */
    sent(what, signal, outcome) {
      server.note(`${what}${bounded(signal) ? "" : " (no deadline)"} -> ${outcome}`);
    },
    /** What `fetch` gives for a request *answered* so: at once, or `late` seconds after. */
    answer(request, what, signal, answered) {
      const seconds = server.late(request);
      if (seconds === 0) {
        return Promise.resolve(answered);
      }
      return new Promise((resolve, reject) => {
        const arrives = clock.setTimeout(() => {
          server.note(`the answer arrives: ${what}`);
          resolve(answered);
        }, seconds * 1000);
        signal?.addEventListener(
          "abort",
          () => {
            clock.clearTimeout(arrives);
            server.note(`given up: ${what}`);
            reject(signal.reason);
          },
          { once: true },
        );
      });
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
      if (fault === "answered plugin_error") {
        return Promise.resolve(response(200, pluginError(request.route)));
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

module.exports = { FAULTS, pluginError, recordRequests, response, UNFINISHED };
