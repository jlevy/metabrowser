import assert from "node:assert/strict";
export function phases(record, bodyBytes) {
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
  assert.equal(request.encoded_bytes, bodyBytes);
  assert.equal(request.decoded_bytes, bodyBytes);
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

