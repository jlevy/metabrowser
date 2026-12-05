import assert from "node:assert/strict";

export const EXPERIMENT = "native-foreground-001";
export const CASE = "source-minified-2mib";
export const PAIRS = 6;
export const SETTLE_SECONDS = 1;
export const FIXTURE_SHA256 = "d67bc592959a08c003c61d2667c1e12b90d9fa6f41bd5124119a0aff36006fda";
export const SCHEDULE = Object.freeze(Array.from({length: 7}, (_, index) =>
  (index % 2 === 0 ? ["stock", "confirmed"] : ["confirmed", "stock"]).map(condition => ({
    id: `${index === 0 ? "warmup" : `pair-${index}`}-${condition}`,
    pair: index === 0 ? null : index - 1, warmup: index === 0, condition,
  }))).flat());

export function requireHosted(env = process.env, platform = process.platform) {
  assert.equal(platform, "darwin");
  for (const [key, expected] of Object.entries({GITHUB_ACTIONS:"true", RUNNER_ENVIRONMENT:"github-hosted",
    RUNNER_OS:"macOS", CI:"true", MB_NATIVE_FOREGROUND_EXPERIMENT:EXPERIMENT})) assert.equal(env[key], expected, key);
}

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

export function phases(record) {
  const d = record.source_open_diagnostic;
  assert.equal(d?.selected_is_unique_exact_request, true);
  assert.equal(d.exact_match_count, 1);
  assert.equal(d.broad_match_count, 1);
  assert.equal(d.request_overflow, false);
  assert.equal(d.dropped_phases, 0);
  assert.equal(d.profile_error, null);
  assert.equal(d.profile?.labels_overflowed, 0);
  assert.equal(d.profile?.resource_timing_buffer_full, 0);
  const request = d.selected_open_request;
  const url = new URL(request.name);
  assert.equal(url.hostname, "127.0.0.1");
  assert.equal(url.pathname, "/api/file");
  assert.equal(url.searchParams.get("path"), "minified-2mib.txt");
  assert.equal(request.initiator_type, "fetch");
  assert(request.start_ms <= request.response_start_ms && request.response_start_ms <= request.response_end_ms);
  assert.equal(request.encoded_bytes, 2282096);
  assert.equal(request.decoded_bytes, 2282096);
  const t = label => {
    const values = d.phases.filter(x => x.label === label);
    assert(values.length > 0, `missing ${label}`);
    if (!label.startsWith("probe.raf") && !label.startsWith("probe.postRaf")) assert.equal(values.length, 1, label);
    assert(Number.isFinite(values[0].at_ms));
    return values[0].at_ms;
  };
  const delta = (a,b) => t(b)-t(a), open = record.result.open;
  assert.equal(open.loaded, 2097152);
  assert.equal(record.result.clicks.length, 0);
  for (const [actual, expected] of [[open.dom_ms,t("probe.mutation.match")], [open.layout_ms,t("probe.forceLayout.end")],
    [open.frame_ms,t("probe.frame.await.resumed")], [open.response_end_ms,request.response_end_ms],
    [open.after_response_ms,t("probe.forceLayout.end")-request.response_end_ms]]) assert(Math.abs(actual-expected)<0.051);
  return {
    resource_total_ms: request.response_end_ms-request.start_ms,
    response_end_to_headers_ms: t("file.headers.resumed")-request.response_end_ms,
    json_read_and_resume_ms: delta("file.json.start","file.json.resumed"),
    composition_await_ms: delta("renderFile.enter","composition.resumed"),
    kind_assets_await_ms: delta("composition.resumed","kind.assets.resumed"),
    escape_ms: delta("source.escape.start","source.escape.end"),
    innerHTML_ms: delta("source.innerHTML.start","source.innerHTML.end"),
    forced_layout_ms: delta("probe.forceLayout.start","probe.forceLayout.end"),
    fonts_ms: delta("fonts.start","fonts.resumed"),
    commit_ms: delta("stage.commit.start","stage.commit.end"),
    layout_to_raf_ms: delta("probe.forceLayout.end","probe.raf.enter"),
    raf_to_task_ms: delta("probe.raf.enter","probe.postRafTask.enter"),
    response_to_dom_ms: open.dom_ms-request.response_end_ms,
    response_to_layout_ms: open.after_response_ms,
    navigation_to_layout_ms: open.layout_ms,
    navigation_to_frame_ms: open.frame_ms,
  };
}

export function admissionErrors(sample) {
  const errors = [];
  const check = fn => {try {fn();} catch (error) {errors.push(String(error.message ?? error));}};
  check(() => {
    assert.equal(sample.case, CASE);
    assert.equal(sample.engine, "webkit");
    assert.equal(sample.screen_locked, false);
    assert.equal(sample.error, null);
    const f = sample.record?.foreground_experiment;
    validateNative(f,sample);
    const env = sample.record.environment;
    assert.equal(env?.visibility, "visible");
    assert.equal(env.visibility_at_end, "visible");
    assert.deepEqual(env.viewport, {width:1200,height:820});
    assert.equal(env.device_pixel_ratio, 1);
    assert(Number.isFinite(env.frame_interval_ms) && env.frame_interval_ms > 0);
    assert.equal(sample.record.engine?.occlusion_detection_disabled, true);
    assert(Number.isInteger(sample.record.web_process_pid) && sample.record.web_process_pid > 0);
    phases(sample.record);
  });
  return errors;
}

const median = values => {const a=values.toSorted((x,y)=>x-y), i=Math.floor(a.length/2); return a.length ? a.length%2 ? a[i] : (a[i-1]+a[i])/2 : null;};
export function summarizeForeground(meta, samples) {
  const errors = [];
  if (meta.corpora?.["minified-2mib.txt"]?.sha256 !== FIXTURE_SHA256) errors.push("fixture digest mismatch");
  if (samples.length !== SCHEDULE.length) errors.push(`expected ${SCHEDULE.length} records, retained ${samples.length}`);
  const rows = SCHEDULE.map((slot, i) => {
    const sample = samples[i];
    const reasons = sample ? admissionErrors(sample) : ["not_attempted_or_no_retained_sample"];
    if (sample && (sample.slot !== slot.id || sample.pair !== slot.pair || sample.warmup !== slot.warmup || sample.condition !== slot.condition)) reasons.push("schedule identity mismatch");
    if (reasons.length) errors.push(`${slot.id}: ${reasons.join("; ")}`);
    return {...slot, admitted:reasons.length===0, refusals:reasons,
      exposure:sample && reasons.length===0 ? exposure(sample.record.foreground_experiment.before_navigation) : "unverified",
      actual_foreground:sample && reasons.length===0 ? foreground(sample.record.foreground_experiment.before_navigation) : null,
      actual_foreground_at_end:sample && reasons.length===0 ? foreground(sample.record.foreground_experiment.at_completion) : null,
      phases:sample && reasons.length===0 ? phases(sample.record) : null,
      stock_metrics: sample?.metrics ?? [], footprint_error:sample?.record?.footprint_error ?? null,
      load_average:sample?.load_average ?? null};
  });
  const pairs = Array.from({length:PAIRS}, (_,pair) => {
    const stock = rows.find(x=>!x.warmup && x.pair===pair && x.condition==="stock");
    const confirmed = rows.find(x=>!x.warmup && x.pair===pair && x.condition==="confirmed");
    const complete = stock.admitted && confirmed.admitted;
    return {pair, complete, exposure_contrast:complete && stock.exposure==="observed_inactive" && confirmed.exposure==="foreground",
      stock:stock.phases, confirmed:confirmed.phases,
      confirmed_minus_stock_ms:complete ? Object.fromEntries(Object.keys(stock.phases).map(k=>[k,confirmed.phases[k]-stock.phases[k]])) : null};
  });
  const complete = pairs.filter(x=>x.complete);
  const medians = complete.length ? Object.fromEntries(Object.keys(complete[0].stock).map(k=>[k,{
    stock:median(complete.map(x=>x.stock[k])), confirmed:median(complete.map(x=>x.confirmed[k])),
    paired_delta:median(complete.map(x=>x.confirmed_minus_stock_ms[k])),
  }])) : {};
  return {schema:"native-foreground-summary/v1", experiment:EXPERIMENT, diagnostic_only:true,
    status:errors.length ? "incomplete_or_refused" : "complete_diagnostic", errors,
    release_qualification:"unchanged and held; this is neither a native engine comparison nor CLI qualification",
    complete_pairs:complete.length, pairs_with_exposure_contrast:pairs.filter(x=>x.exposure_contrast).length,
    inference:"descriptive fixed six pairs on one hosted machine; no significance test or release verdict", rows,pairs,medians};
}
