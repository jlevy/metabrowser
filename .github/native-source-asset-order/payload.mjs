import assert from "node:assert/strict";
import {createHash} from "node:crypto";

const digest = bytes => createHash("sha256").update(bytes).digest("hex");
export const CONTENT_SHA256 = "d67bc592959a08c003c61d2667c1e12b90d9fa6f41bd5124119a0aff36006fda";
export const FILE_API = "/api/file?path=minified-2mib.txt";

export function validatePayloadReceipt(receipt, origin) {
  assert.equal(receipt?.schema, "native-source-task-payload/v1", "missing independent preflight receipt");
  const url = new URL(receipt.url);
  assert.equal(url.protocol, "http:");
  assert.equal(url.hostname, "127.0.0.1");
  assert.equal(url.href, new URL(FILE_API, origin ?? url.origin).href);
  assert(Number.isSafeInteger(receipt.body_bytes) && receipt.body_bytes >= 2 ** 21);
  assert.equal(receipt.content_sha256, CONTENT_SHA256);
  for (const field of ["body_sha256", "canonical_json_sha256"]) {
    assert.match(receipt[field], /^[a-f0-9]{64}$/);
  }
  return receipt;
}

export async function capturePayloadReceipt(origin, request = fetch) {
  const url = new URL(FILE_API, origin);
  assert.equal(url.protocol, "http:");
  assert.equal(url.hostname, "127.0.0.1");
  assert.equal(url.origin, origin);
  const response = await request(url, {
    redirect: "error", headers: {"accept-encoding": "identity"}, signal: AbortSignal.timeout(10_000),
  });
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^application\/json(?:;|$)/i);
  assert([null, "identity"].includes(response.headers.get("content-encoding")));
  const body = Buffer.from(await response.arrayBuffer());
  assert.equal(Number(response.headers.get("content-length")), body.byteLength);
  const payload = JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(body));
  assert.equal(typeof payload.content, "string");
  assert.equal(payload.content.length, 2 ** 21);
  assert.equal(Buffer.byteLength(payload.content), 2 ** 21);
  return validatePayloadReceipt({
    schema: "native-source-task-payload/v1", url: url.href, body_bytes: body.byteLength,
    body_sha256: digest(body), content_sha256: digest(payload.content),
    canonical_json_sha256: digest(JSON.stringify(payload)),
  }, origin);
}
