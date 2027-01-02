// Standalone non-Python mb-backend/v1 reference server for polyglot conformance tests.
// Uses only Node.js built-in modules (zero dependencies on Metabrowser or Python).
// Exercises all mb-backend/v1 surfaces:
// - [[kind]], [[view]], [[data_hook]]
// - [[kind]].container.children virtual container tree
// - [[log_adapter]] with stateful (session_id, seq) cursor, TTL/LRU eviction, 410 Gone
// - [[table_source]] wire = true with paged rows, stale cursor_expired, invalid query refusal

import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

const args = process.argv.slice(2);
function getArg(flag, fallback = null) {
  const idx = args.indexOf(flag);
  return idx >= 0 && idx + 1 < args.length ? args[idx + 1] : fallback;
}

const backendId = getArg("--backend-id", "node-demo");
const readyFile = getArg("--ready-file", null);
const tokenEnv = getArg("--token-env", "METABROWSER_BACKEND_TOKEN");
const sessionTtlMs = Number(getArg("--session-ttl-ms", "300000"));
const maxSessions = Number(getArg("--max-sessions", "32"));
const token = (process.env[tokenEnv] || "").trim();
if (!token) {
  console.error(`missing bearer token in ${tokenEnv}`);
  process.exit(2);
}

const instanceId = crypto.randomBytes(12).toString("hex");
const indexJs = Buffer.from(
  `export function activate(mb) {
  mb.registerView("node-demo-doc", "node-card", {
    render(el, ctx) {
      el.textContent = "node backend rendered: " + ctx.path;
    },
  });
  mb.registerView("node-demo-bundle", "bundle-view", {
    render(el, ctx) {
      el.textContent = "node bundle: " + ctx.path;
    },
  });
  mb.registerView("node-demo-grid", "grid-view", {
    render(el, ctx) {
      el.textContent = "node grid: " + ctx.path;
    },
  });
  mb.registerView("node-demo-log", "log-view", {
    render(el, ctx) {
      el.textContent = "node workflow log: " + ctx.path;
    },
  });
  return () => {};
}
`,
  "utf8",
);
const indexSha = crypto.createHash("sha256").update(indexJs).digest("hex");

const manifestToml = `[plugin]
name = "node-demo"
display_name = "Node Demo"
version = "0.1.0"
sdk_version = "0.10"
requires = ["table"]

[[kind]]
id = "node-demo-doc"
priority = 120
[kind.match]
ext = ".nodedemo"

[[kind]]
id = "node-demo-bundle"
priority = 130
[kind.match]
ext = ".nodebundle"
[kind.container]
children = "bundle-children"

[[kind]]
id = "node-demo-grid"
priority = 130
[kind.match]
ext = ".nodegrid"

[[kind]]
id = "node-demo-log"
priority = 130
[kind.match]
ext = ".jsonl"
adapter = "node-workflow"

[[view]]
kind = "node-demo-doc"
id = "node-card"
label = "Node Card"
default = true

[[view]]
kind = "node-demo-bundle"
id = "bundle-view"
label = "Bundle"
default = true

[[view]]
kind = "node-demo-grid"
id = "grid-view"
label = "Table"
default = true

[[view]]
kind = "node-demo-log"
id = "log-view"
label = "Log"
default = true

[[data_hook]]
route = "echo"
methods = ["GET"]

[[data_hook]]
route = "bundle-children"
methods = ["GET"]

[[data_hook]]
route = "expire-sessions"
methods = ["POST"]

[[log_adapter]]
id = "node-workflow"
label = "Node Workflow Log"
[log_adapter.match_head]
equals = { engine = "node-wf" }
has_any_key = ["step"]

[[table_source]]
kind = "node-demo-grid"
wire = true
`;

// Stateful per-session log parser state: tracks cumulative counter and active run_id.
const logSessions = new Map();

function createParserState() {
  return { runId: null, stepCount: 0, totalDurationMs: 0 };
}

function parseWorkflowLine(state, rawLine) {
  let obj;
  try {
    obj = JSON.parse(rawLine);
  } catch {
    return [
      {
        kind: "system",
        summary: "malformed jsonl line",
        adapter: "node-workflow",
        is_error: true,
        raw: { _text: rawLine },
      },
    ];
  }
  if (obj.run_id) state.runId = String(obj.run_id);
  state.stepCount += 1;
  const dur = Number(obj.duration_ms || 0);
  state.totalDurationMs += dur;
  return [
    {
      kind: obj.status === "done" ? "result" : "tool_call",
      summary: `[run=${state.runId || "unknown"} #${state.stepCount}] ${obj.step || "step"} (cum=${state.totalDurationMs}ms)`,
      adapter: "node-workflow",
      tool_name: obj.step ? String(obj.step) : null,
      is_error: obj.status === "error",
      is_done: obj.status === "done",
      duration_s: dur / 1000,
      raw: {
        ...obj,
        _run_id: state.runId,
        _step_index: state.stepCount,
        _cumulative_ms: state.totalDurationMs,
      },
    },
  ];
}

function pruneExpiredSessions(now) {
  for (const [sid, entry] of logSessions.entries()) {
    if (now - entry.lastUsed > sessionTtlMs) {
      logSessions.delete(sid);
    }
  }
}

function safeResolveUnderRoot(rootDir, relPath) {
  const canonicalRoot = fs.realpathSync(rootDir);
  const cleaned = String(relPath || "").replace(/^\/+/, "");
  if (!cleaned || cleaned.includes("..")) return null;
  const candidate = path.resolve(canonicalRoot, cleaned);
  if (!candidate.startsWith(canonicalRoot + path.sep) && candidate !== canonicalRoot) return null;
  return candidate;
}

function readGridFile(rootDir, relPath) {
  const target = safeResolveUnderRoot(rootDir, relPath);
  if (!target || !fs.existsSync(target) || !fs.statSync(target).isFile()) {
    return null;
  }
  const st = fs.statSync(target);
  const generation = `g${Math.floor(st.mtimeMs)}_${st.size}`;
  const parsed = JSON.parse(fs.readFileSync(target, "utf8"));
  const rows = Array.isArray(parsed.rows) ? parsed.rows : [];
  return { generation, rows };
}

function checkAuth(req) {
  const auth = req.headers.authorization || "";
  if (!auth.startsWith("Bearer ")) return false;
  const supplied = Buffer.from(auth.slice(7).trim(), "utf8");
  const expected = Buffer.from(token, "utf8");
  if (supplied.length !== expected.length) return false;
  return crypto.timingSafeEqual(supplied, expected);
}

function sendJson(res, status, payload) {
  const raw = Buffer.from(JSON.stringify(payload), "utf8");
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": String(raw.length),
    "X-Content-Type-Options": "nosniff",
    Connection: "close",
  });
  res.end(raw);
}

function readBody(req) {
  return new Promise((resolve) => {
    const chunks = [];
    req.on("data", (chunk) => chunks.push(chunk));
    req.on("end", () => resolve(Buffer.concat(chunks)));
  });
}

const server = http.createServer(async (req, res) => {
  if (!checkAuth(req)) {
    sendJson(res, 401, { error: "unauthorized" });
    return;
  }
  const parsed = new URL(req.url || "/", "http://127.0.0.1");
  const pathname = parsed.pathname;
  const rootHeader = req.headers["x-metabrowser-root"] || process.cwd();

  if (req.method === "GET" && pathname === "/_mb/health") {
    sendJson(res, 200, {
      protocol: "mb-backend/v1",
      backend_id: backendId,
      instance_id: instanceId,
      status: "ok",
      plugins: ["node-demo"],
      capabilities: ["log_adapter", "table_source"],
    });
    return;
  }

  if (req.method === "GET" && pathname === "/_mb/manifest") {
    sendJson(res, 200, {
      protocol: "mb-backend/v1",
      generation: indexSha.slice(0, 16),
      plugins: [
        {
          name: "node-demo",
          manifest_toml: manifestToml,
          assets: [{ path: "index.js", sha256: indexSha, bytes: indexJs.length }],
        },
      ],
    });
    return;
  }

  if (req.method === "GET" && pathname.startsWith("/_mb/static/node-demo/")) {
    const rel = decodeURIComponent(pathname.slice("/_mb/static/node-demo/".length));
    if (rel === "index.js") {
      res.writeHead(200, {
        "Content-Type": "text/javascript; charset=utf-8",
        "Content-Length": String(indexJs.length),
        "X-Content-Type-Options": "nosniff",
        Connection: "close",
      });
      res.end(indexJs);
      return;
    }
    sendJson(res, 404, { error: "not found" });
    return;
  }

  if (req.method === "GET" && pathname === "/_mb/hook/node-demo/echo") {
    sendJson(res, 200, {
      ok: true,
      root: rootHeader,
      query: Object.fromEntries(parsed.searchParams.entries()),
    });
    return;
  }

  if (req.method === "GET" && pathname === "/_mb/hook/node-demo/bundle-children") {
    const rel = parsed.searchParams.get("path") || "";
    const target = safeResolveUnderRoot(rootHeader, rel);
    if (!target || !fs.existsSync(target)) {
      sendJson(res, 404, { error: "bundle not found" });
      return;
    }
    const content = JSON.parse(fs.readFileSync(target, "utf8"));
    const items = Array.isArray(content.entries) ? content.entries : [];
    sendJson(res, 200, {
      children: items.map((item) => ({
        name: String(item.name),
        path: `${rel}/${item.name}`,
        badge: item.badge || "item",
      })),
    });
    return;
  }

  if (req.method === "POST" && pathname === "/_mb/hook/node-demo/expire-sessions") {
    const count = logSessions.size;
    logSessions.clear();
    sendJson(res, 200, { cleared: count });
    return;
  }

  if (req.method === "POST" && pathname === "/_mb/log-adapter/node-demo/node-workflow/parse") {
    const rawBody = await readBody(req);
    let payload = {};
    try {
      payload = rawBody.length ? JSON.parse(rawBody.toString("utf8")) : {};
    } catch {
      sendJson(res, 400, { error: "invalid json" });
      return;
    }
    const lines = Array.isArray(payload.lines) ? payload.lines : [];
    const sessionId = payload.session_id || null;
    const seq = typeof payload.seq === "number" ? payload.seq : null;
    const close = Boolean(payload.close);
    const now = Date.now();
    pruneExpiredSessions(now);

    if (!sessionId) {
      const state = createParserState();
      const events = [];
      for (const line of lines) events.push(...parseWorkflowLine(state, String(line)));
      sendJson(res, 200, { events });
      return;
    }

    let sess = logSessions.get(sessionId);
    if (!sess) {
      if (seq !== null && seq !== 0) {
        sendJson(res, 410, { error: "session_not_found" });
        return;
      }
      if (logSessions.size >= maxSessions) {
        let oldestKey = null;
        let oldestTs = Infinity;
        for (const [k, v] of logSessions.entries()) {
          if (v.lastUsed < oldestTs) {
            oldestTs = v.lastUsed;
            oldestKey = k;
          }
        }
        if (oldestKey) logSessions.delete(oldestKey);
      }
      sess = { state: createParserState(), lastSeq: -1, lastUsed: now };
      logSessions.set(sessionId, sess);
    }

    if (seq !== null && seq !== sess.lastSeq + 1) {
      logSessions.delete(sessionId);
      sendJson(res, 410, { error: "session_out_of_order" });
      return;
    }

    const events = [];
    for (const line of lines) events.push(...parseWorkflowLine(sess.state, String(line)));
    sess.lastSeq = seq === null ? sess.lastSeq + 1 : seq;
    sess.lastUsed = now;
    if (close) logSessions.delete(sessionId);
    sendJson(res, 200, { events });
    return;
  }

  if (req.method === "GET" && pathname.startsWith("/_mb/table/node-demo/node-demo-grid/")) {
    const action = pathname.slice("/_mb/table/node-demo/node-demo-grid/".length);
    const rel = parsed.searchParams.get("path") || "";
    const grid = readGridFile(rootHeader, rel);
    if (!grid) {
      sendJson(res, 404, { type: "table_error", path: rel, code: "not_found", error: "not found" });
      return;
    }
    const { generation, rows } = grid;
    const fields = [
      { name: "id", type: "integer", key: true, sortable: true, filterable: true, numeric: true },
      { name: "task", type: "text", sortable: true, filterable: true },
      { name: "score", type: "real", sortable: true, filterable: true, numeric: true },
    ];
    if (action === "tables") {
      sendJson(res, 200, {
        path: rel,
        generation,
        tables: [{ id: "", label: path.basename(rel), group: "tables", keyed: true, estimate: rows.length }],
      });
      return;
    }
    if (action === "schema") {
      sendJson(res, 200, {
        path: rel,
        table: "",
        generation,
        fields,
        key: ["id"],
        default_columns: ["id", "task", "score"],
        references: [],
        referenced_by: [],
      });
      return;
    }
    if (action === "rows") {
      const sortField = parsed.searchParams.get("sort");
      if (sortField && !["id", "task", "score"].includes(sortField)) {
        sendJson(res, 400, {
          type: "table_error",
          path: rel,
          code: "bad_query",
          param: "sort",
          error: `unknown sort field '${sortField}'`,
        });
        return;
      }
      const order = parsed.searchParams.get("order") === "desc" ? -1 : 1;
      const limit = Math.max(1, Math.min(100, Number(parsed.searchParams.get("limit") || "10")));
      const after = parsed.searchParams.get("after");
      let startIdx = 0;
      if (after) {
        const m = /^p\.(\d+)\.(.+)$/.exec(after);
        if (!m || m[2] !== generation) {
          sendJson(res, 200, {
            path: rel,
            table: "",
            rows: [],
            columns: ["id", "task", "score"],
            next_after: null,
            complete: false,
            truncated: false,
            generation,
            count: rows.length,
            count_complete: true,
            reason: "cursor_expired",
          });
          return;
        }
        startIdx = Number(m[1]);
      }
      const sorted = [...rows];
      if (sortField) {
        sorted.sort((a, b) => {
          if (a[sortField] < b[sortField]) return -1 * order;
          if (a[sortField] > b[sortField]) return 1 * order;
          return 0;
        });
      }
      const pageRows = sorted.slice(startIdx, startIdx + limit);
      const nextIdx = startIdx + pageRows.length;
      const nextAfter = nextIdx < sorted.length ? `p.${nextIdx}.${generation}` : null;
      sendJson(res, 200, {
        path: rel,
        table: "",
        rows: pageRows.map((r) => ({ key: `k.${r.id}`, cells: r })),
        columns: ["id", "task", "score"],
        next_after: nextAfter,
        complete: true,
        truncated: false,
        generation,
        count: sorted.length,
        count_complete: true,
      });
      return;
    }
    if (action === "record" || action === "card") {
      const key = parsed.searchParams.get("key") || "";
      const row = rows.find((r) => `k.${r.id}` === key);
      if (!row) {
        sendJson(res, 404, {
          type: "table_error",
          path: rel,
          code: "record_not_found",
          error: `record '${key}' not found`,
        });
        return;
      }
      if (action === "card") {
        sendJson(res, 200, { path: rel, key, label: String(row.task), fields: row });
      } else {
        sendJson(res, 200, { path: rel, table: "", key, generation, fields: row, backrefs: [] });
      }
      return;
    }
    sendJson(res, 404, { type: "table_error", path: rel, code: "not_found", error: "unknown table action" });
    return;
  }

  sendJson(res, 404, { error: "not found" });
});

server.listen(0, "127.0.0.1", () => {
  const addr = server.address();
  if (readyFile && addr && typeof addr === "object") {
    const dir = path.dirname(readyFile);
    fs.mkdirSync(dir, { recursive: true });
    const tmp = path.join(dir, `.ready-${process.pid}.tmp`);
    fs.writeFileSync(tmp, JSON.stringify({ port: addr.port, instance_id: instanceId }), {
      mode: 0o600,
    });
    fs.renameSync(tmp, readyFile);
  }
});

if (args.includes("--exit-on-eof")) {
  process.stdin.resume();
  process.stdin.on("end", () => {
    server.close(() => process.exit(0));
  });
}
