"use strict";
const assert = require("node:assert/strict");
const study=require("./study.json");
const experiment = study.experiment;
const shards = study.pilot ? ["pilot"] : ["h01", "h02", "h03"];
function units(shard) {
  const h = shards.indexOf(shard);
  assert(h >= 0, "unplanned host");
  if(study.pilot)return [{"id":"pilot-u01","kind":"both","roles":["held"]},{"id":"pilot-u02","kind":"neither","roles":["held"]},{"id":"pilot-u03","kind":"observer-only","roles":["held"]},{"id":"pilot-u04","kind":"netlog-only","roles":["held"]}];
  return Array.from({length: 6}, (_, i) => {
    const traced = (i + h) % 3 !== 1;
    return {id: shard + "-u0" + (i + 1), kind: traced ? "trace" : "ordinary",
      roles: (i + h) % 2 === 0 ? ["held","published"] : ["published","held"]};
  });
}
module.exports = {experiment, shards, units};
