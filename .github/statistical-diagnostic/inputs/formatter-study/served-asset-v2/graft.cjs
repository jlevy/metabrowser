"use strict";
const fs=require("node:fs"), assert=require("node:assert/strict"), crypto=require("node:crypto");
const base="8e99137cf14f30ecc0839f5c15a4a96f21b54db18b8579cce82fbd0b3671aaa7";
const anchor="    await cleanupCapture(chrome, session, profileDirectory, captureErrors);";
const addition='    try { await require("./formatter-study/served-asset-v2/served.cjs").retain(session, options); }\n    catch { process.stderr.write("FORMATTER_SERVED_EXPORT_FAILED\\n"); }\n';
function graft(bytes) {
  assert.equal(crypto.createHash("sha256").update(bytes).digest("hex"),base);
  const source=bytes.toString("utf8");assert.equal(source.split(anchor).length,2);
  assert(source.lastIndexOf('await require("./post-profile-timing.cjs").retain')<source.indexOf(anchor));
  return source.replace(anchor,addition+anchor);
}
if(require.main===module) fs.writeFileSync(process.argv[3],graft(fs.readFileSync(process.argv[2])),{flag:"wx"});
module.exports={base,addition,graft};
