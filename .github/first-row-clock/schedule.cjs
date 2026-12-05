"use strict";
const assert=require("node:assert/strict");
const experiment=require("./study.json").experiment,shards=["pilot"];
function units(shard){assert.equal(shard,"pilot");return [{"id":"pilot-u01","kind":"ordinary","roles":["held"]}];}
module.exports={experiment,shards,units};
