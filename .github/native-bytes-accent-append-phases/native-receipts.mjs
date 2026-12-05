import assert from "node:assert/strict";
export const EXPERIMENT="native-bytes-accent-append-phases-001";
const SETTLE_SECONDS=1;
export function foreground(state) {
  return state?.window_class === "NSWindow" && Number.isInteger(state.driver_pid) && state.driver_pid > 0 &&
    state.frontmost_pid === state.driver_pid &&
    ["frontmost_owned", "app_active", "running_app_active", "key_window", "visible", "occlusion_visible", "regular_activation_policy"]
      .every(key => state[key] === true);
}

export function exposure(state) {
  if (foreground(state)) return "foreground";
  if (Number.isInteger(state?.frontmost_pid) && state.frontmost_pid > 0 &&
      state.frontmost_pid !== state.driver_pid && state.frontmost_owned === false &&
      state.app_active === false && state.running_app_active === false && state.key_window === false)
    return "observed_inactive";
  return "mixed_or_unknown";
}

const notificationNames = {
  app_activated:"NSApplicationDidBecomeActiveNotification",
  app_deactivated:"NSApplicationDidResignActiveNotification",
  window_key_gained:"NSWindowDidBecomeKeyNotification",
  window_key_lost:"NSWindowDidResignKeyNotification",
  window_occlusion:"NSWindowDidChangeOcclusionStateNotification",
  workspace_activated:"NSWorkspaceDidActivateApplicationNotification",
};
export function validateNative(f, sample) {
  assert.equal(f?.schema, "native-foreground-receipt/v1");
  assert.equal(f.experiment, EXPERIMENT);
  assert.equal(f.condition, sample.condition);
  assert(["stock","confirmed"].includes(f.condition));
  assert.equal(f.slot, sample.slot);
  assert.equal(f.settle_seconds, SETTLE_SECONDS);
  assert.equal(f.activation_api, f.condition === "confirmed" ? "NSApplication.activate(ignoringOtherApps:true)" : "NSApplication.activate()");
  assert.equal(f.clock,"ProcessInfo.systemUptime-relative; not subtracted from page performance.now");
  assert.equal(f.event_overflow, 0);
  assert.deepEqual(f.refusals, []);
  assert(Array.isArray(f.events) && f.events.length>=4 && f.events.length<=256,"native events missing or out of bounds");
  const markers=["before_activation","activation_requested","before_navigation","measurement_completed"];
  const markerRows=markers.map(name=>{
    const matches=f.events.filter(x=>x.kind==="marker" && x.event===name);
    assert.equal(matches.length,1,`required native marker ${name}`);
    return matches[0];
  });
  assert.deepEqual(f.events.filter(x=>x.kind==="marker").map(x=>x.event),markers);
  assert.equal(markerRows[0].sequence,0);
  assert.equal(markerRows[3].sequence,f.events.length-1);
  assert.deepEqual(f.before_navigation,markerRows[2]);
  assert.deepEqual(f.at_completion,markerRows[3]);
  assert(Number.isFinite(f.activation_requested_at_ms) && f.activation_requested_at_ms>=markerRows[0].at_ms &&
    f.activation_requested_at_ms<=markerRows[1].at_ms);
  assert(f.before_navigation.at_ms-markerRows[1].at_ms>=SETTLE_SECONDS*1000-1);
  const pid=f.before_navigation.driver_pid, window=f.before_navigation.window_number;
  assert(Number.isInteger(pid) && pid>0);
  assert(Number.isInteger(window) && window>0);
  for (const [index,event] of f.events.entries()) {
    assert.equal(event.sequence,index);
    assert(Number.isFinite(event.at_ms) && event.at_ms>=0);
    if(index) assert(event.at_ms>=f.events[index-1].at_ms,"native clock moved backwards");
    assert.equal(event.driver_pid,pid);
    assert.equal(event.window_class,"NSWindow");
    assert(Number.isInteger(event.window_number));
    for(const key of ["frontmost_owned","app_active","running_app_active","key_window","main_window","visible","occlusion_visible","regular_activation_policy"])
      assert.equal(typeof event[key],"boolean",`missing native ${key}`);
    assert(event.frontmost_pid===null || (Number.isInteger(event.frontmost_pid) && event.frontmost_pid>0));
    assert.equal(event.frontmost_owned,event.frontmost_pid===pid,"PID ownership mismatch");
    if(event.kind==="marker") assert.equal(event.notification_pid,null);
    else {
      assert(Object.hasOwn(notificationNames,event.kind),"unknown native notification kind");
      assert.equal(notificationNames[event.kind],event.event,"unknown native notification");
      if(event.kind==="workspace_activated") assert(Number.isInteger(event.notification_pid) && event.notification_pid>0);
      else assert.equal(event.notification_pid,null);
    }
    if(index>=f.before_navigation.sequence) {
      assert.equal(event.window_number,window,"window identity changed");
      assert.equal(event.regular_activation_policy,true);
      if(f.condition==="confirmed") {
        assert(foreground(event),"foreground loss recorded");
        assert(!["app_deactivated","window_key_lost"].includes(event.kind),"typed foreground loss recorded");
        if(event.kind==="workspace_activated") assert.equal(event.notification_pid,pid,"another application activated");
      }
    }
  }
}

