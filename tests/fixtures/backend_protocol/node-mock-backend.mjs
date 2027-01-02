// Standalone non-Python mb-backend/v1 reference server for polyglot conformance tests.
// Uses only Node.js built-in modules (zero dependencies on Metabrowser or Python).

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

[[kind]]
id = "node-demo-doc"
priority = 120
[kind.match]
ext = ".nodedemo"

[[view]]
kind = "node-demo-doc"
id = "node-card"
label = "Node Card"
default = true

[[data_hook]]
route = "echo"
methods = ["GET"]
`;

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

const server = http.createServer((req, res) => {
  if (!checkAuth(req)) {
    sendJson(res, 401, { error: "unauthorized" });
    return;
  }
  const parsed = new URL(req.url || "/", "http://127.0.0.1");
  const pathname = parsed.pathname;

  if (req.method === "GET" && pathname === "/_mb/health") {
    sendJson(res, 200, {
      protocol: "mb-backend/v1",
      backend_id: backendId,
      instance_id: instanceId,
      status: "ok",
      plugins: ["node-demo"],
      capabilities: [],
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
      root: req.headers["x-metabrowser-root"] || "",
      query: Object.fromEntries(parsed.searchParams.entries()),
    });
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
