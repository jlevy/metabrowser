"use strict";
const assert=require("node:assert/strict");
function validateCalibration(data,input){
  const marks=input.stages;
  const all=data.after_calibrations;
  assert(Array.isArray(all)&&all.length===3);
  const boundary=[marks.observed_row,data.observed_row,marks.stop_row_return,marks.sentinel_begin,marks.sentinel_done,marks.move_send,marks.move_ack,marks.press_send,marks.press_ack,marks.release_send,marks.release_ack,marks.after_cal_begin,
    ...all.flatMap(b=>[b.before,b.after]),marks.after_cal_end];
  for(const field of ["mono_ms","epoch_ms"]){
    const values=boundary.map(v=>v?.[field]);
    assert(values.every((v,i)=>Number.isFinite(v)&&v>0&&(i===0||values[i-1]<=v)),"POST_CALIBRATION_BOUNDARY");
  }
  let prev=data.before.cdp_s;
  for(const b of all){
    assert(Number.isFinite(b.cdp_s)&&b.cdp_s>prev && b.before.mono_ms<b.after.mono_ms,"POST_CALIBRATION_ORDER");
    prev=b.cdp_s;
  }
  const eligible=all.find(b=>b.after.mono_ms-b.before.mono_ms<=8 && b.after.epoch_ms-b.before.epoch_ms<=8);
  assert(eligible,"NO_NARROW_POST_CALIBRATION");assert.deepEqual(data.after,eligible,"POST_CALIBRATION_SELECTION");
}
module.exports={validateCalibration};
