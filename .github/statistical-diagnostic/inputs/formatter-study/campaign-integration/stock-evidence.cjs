"use strict";
const assert=require("node:assert/strict"),{hash}=require("./roster.cjs");
const prefixSize=10271960,prefixSha="5f36212eaa6b65ee969bed6232d35453f684161f83b0338b294ae78cd34177ab";
const profileFields=["first_row_ms","first_row_render_ms","interaction_input_coverage_pct","long_task_max_ms_first_5s","long_task_ms_total","animation_frame_max_ms","animation_frame_blocking_ms_total"];
function appended(bytes,arms) {
  assert(Buffer.isBuffer(bytes)&&bytes.length>=prefixSize&&bytes[prefixSize-1]===10,"ORIGINAL_LEDGER_TRUNCATED");
  assert.equal(hash(bytes.subarray(0,prefixSize)),prefixSha,"ORIGINAL_LEDGER_CHANGED");
  const tail=bytes.subarray(prefixSize).toString("utf8");assert(!tail||tail.endsWith("\n"),"PARTIAL_STOCK_RECORD");
  const rows=tail?tail.slice(0,-1).split("\n").map(line=>JSON.parse(line)):[];
  const expected=arms.filter(a=>a.status==="admitted");
  assert.deepEqual(rows,expected.map(a=>a.ledger_row),"STOCK_APPEND_DIFFERS");
  assert.deepEqual(rows.map(r=>r.measurement_run_id),expected.map(a=>a.nonce));
  assert.equal(new Set(rows.map(r=>r.measurement_run_id)).size,rows.length);return rows;
}
function admitted(raw,arm) {
  const ledger=arm.ledger_row;
  assert.equal(arm.status,"admitted");assert([0,1].includes(arm.record_exit));assert.equal(arm.hard_gate_failed,arm.record_exit===1);
  assert.equal(raw.measurement_run_id,arm.nonce);assert.equal(ledger.measurement_run_id,arm.nonce);
  assert.equal(raw.measurement_origin,ledger.measurement_origin);
  for(const k of [...profileFields,"profile_started_at_ms","time_origin_epoch_ms","window_ms","interaction_inputs","interaction_input_first_ms","interaction_input_last_ms","interaction_input_span_ms"]){
    assert(Number.isFinite(raw[k])&&raw[k]>=0,k);assert.equal(raw[k],ledger[k],k);
  }
  assert.equal(raw.profile_started_at_ms,0);assert(raw.first_row_render_ms<=raw.first_row_ms);
  const roots=raw.label_totals.filter(r=>r.label==="renderTreeNodes:root");
  assert.equal(roots.length,1);assert.equal(raw.first_row_ms,roots[0].first_end_ms);assert.equal(raw.first_row_render_ms,roots[0].first_duration_ms);
  assert(Number.isSafeInteger(raw.interaction_inputs)&&raw.interaction_inputs>=5);
  assert(raw.interaction_input_first_ms<=raw.interaction_input_last_ms&&raw.interaction_input_last_ms<=raw.window_ms);
  assert(raw.interaction_input_span_ms<=raw.window_ms&&raw.interaction_input_coverage_pct>=80&&raw.interaction_input_coverage_pct<=100);
  if(raw.first_row_ms>350)assert.equal(arm.hard_gate_failed,true,"FIRST_ROW_FLAG_MISSING");
}
module.exports={appended,admitted,profileFields};
