import assert from "node:assert/strict";
import {EXPERIMENT, validateNative} from "./native-receipts.mjs";
import {phases as stockPhases} from "./stock-phases.mjs";
import {CONTENT_SHA256, FILE_API, validatePayloadReceipt} from "./payload.mjs";
export {EXPERIMENT};
export {CONTENT_SHA256};
export const CASE="source-minified-2mib", PAIRS=6;
export const CONDITIONS=["bare","mount","app"];
// Six balanced Latin-order blocks: every condition occupies each position twice.
const ORDERS=[CONDITIONS,["mount","app","bare"],["app","bare","mount"],CONDITIONS,["mount","app","bare"],["app","bare","mount"]];
export const SCHEDULE=[...CONDITIONS.map(condition=>({id:`warmup-${condition}`,condition,pair:null,warmup:true})),
  ...ORDERS.flatMap((order,pair)=>order.map(condition=>({id:`block-${pair+1}-${condition}`,condition,pair,warmup:false})))];
export function requireHosted(env=process.env,platform=process.platform){
  assert.equal(platform,"darwin");
  for(const [key,value] of Object.entries({GITHUB_ACTIONS:"true",RUNNER_ENVIRONMENT:"github-hosted",RUNNER_OS:"macOS",CI:"true",MB_NATIVE_FOREGROUND_EXPERIMENT:EXPERIMENT}))assert.equal(env[key],value,key);
}
export function taskPhases(record, expectedPayload){
  const d=record.source_task_diagnostic;
  assert.equal(d?.schema,"native-source-task-receipt/v1");assert.equal(d.dropped,0);
  assert(CONDITIONS.includes(d.condition));
  assert(Number.isFinite(d.time_origin_ms)&&d.time_origin_ms>0,"missing page time origin");
  const page=new URL(d.page_url);
  assert.equal(page.origin,d.page_origin);assert.equal(page.protocol,"http:");assert.equal(page.hostname,"127.0.0.1");
  assert.equal(page.username,"");assert.equal(page.password,"");assert.equal(page.hash,"");assert.equal(page.search,"");
  assert.equal(page.pathname,d.condition==="app"?"/view/minified-2mib.txt":"/static/native-source-task-control.html");
  const expected=validatePayloadReceipt(expectedPayload,page.origin);
  assert(Array.isArray(d.events)&&d.events.length<=128);
  for(const [i,event] of d.events.entries()){
    assert(typeof event.label==="string"&&Number.isFinite(event.at_ms)&&event.at_ms>=0);
    if(i)assert(event.at_ms>=d.events[i-1].at_ms,"diagnostic clock moved backwards");
  }
  const row=label=>{const rows=d.events.filter(x=>x.label===label);assert.equal(rows.length,1,label);return rows[0];};
  const t=label=>row(label).at_ms;
  const ordered=labels=>{const times=labels.map(t);for(let i=1;i<times.length;i++)assert(times[i]>=times[i-1],`phase order ${labels[i-1]} -> ${labels[i]}`);};
  assert.equal(d.request_count,1);assert.equal(d.requests.length,1);
  const r=d.requests[0],url=new URL(r.name);
  assert.equal(r.name,new URL(FILE_API,page).href);
  assert.equal(url.origin,page.origin);assert.equal(url.pathname,"/api/file");assert.deepEqual([...url.searchParams],[['path','minified-2mib.txt']]);assert.equal(url.hash,"");
  assert.equal(r.initiator_type,"fetch");assert.equal(r.encoded_bytes,expected.body_bytes);assert.equal(r.decoded_bytes,expected.body_bytes);
  for(const key of ["start_ms","response_start_ms","response_end_ms"])assert(Number.isFinite(r[key])&&r[key]>=0);
  assert(r.start_ms<=r.response_start_ms&&r.response_start_ms<=r.response_end_ms);
  ordered(["file.fetch.start","file.headers.resumed","file.json.start","file.json.resumed"]);
  assert(t("file.fetch.start")<=r.start_ms&&r.response_start_ms<=t("file.headers.resumed")&&r.response_end_ms<=t("file.json.resumed"));
  assert.equal(d.payload.content_chars,2097152);assert.equal(d.payload.content_utf8_bytes,2097152);
  assert.equal(d.payload.content_sha256,CONTENT_SHA256);assert.equal(d.payload.canonical_json_sha256,expected.canonical_json_sha256);
  const values={resource_total_ms:r.response_end_ms-r.start_ms,response_end_to_headers_ms:t("file.headers.resumed")-r.response_end_ms,
    json_ms:t("file.json.resumed")-t("file.json.start")};
  for(const phase of ["pre","post"]){
    const start=t(`task.${phase}.raf`);
    for(const lane of ["microtask","message","timer"]){const elapsed=t(`task.${phase}.${lane}`)-start;assert(elapsed>=0);values[`${phase}_raf_to_${lane}_ms`]=elapsed;}
    assert(t(`task.${phase}.microtask`)<=t(`task.${phase}.message`)&&t(`task.${phase}.microtask`)<=t(`task.${phase}.timer`));
  }
  if(d.condition==="app"){
    assert.equal(d.asset_count,3);assert.equal(d.assets.length,3,"ambiguous asset resource instances");
    for(const name of ["view-composition","plugin-sdk-views","view-header"]){
      const rs=d.assets.filter(x=>new URL(x.name).pathname===`/static/${name}.js`);
      assert.equal(rs.length,1,`ambiguous ${name} resource`);
      const resource=rs[0],assetUrl=new URL(resource.name);
      assert.equal(assetUrl.origin,page.origin);assert.equal(resource.initiator_type,"script");
      for(const edge of ["enter","exit","load"])assert.equal(row(`asset.${name}.${edge}`).url,resource.name,`wrong ${name} ${edge} URL`);
      const start=t(`asset.${name}.enter`),end=t(`asset.${name}.exit`),loaded=t(`asset.${name}.load`);
      for(const key of ["start_ms","response_start_ms","response_end_ms"])assert(Number.isFinite(resource[key])&&resource[key]>=0);
      assert(resource.start_ms<=resource.response_start_ms&&resource.response_start_ms<=resource.response_end_ms&&resource.response_end_ms<=start);
      assert(end>=start&&loaded>=end);
      values[`asset_${name}_execute_ms`]=end-start;
      values[`asset_${name}_response_to_execute_ms`]=start-resource.response_end_ms;
      values[`asset_${name}_exit_to_load_ms`]=loaded-end;
    }
    const open=record.result.open,stock=record.source_open_diagnostic;
    stockPhases(record,expected.body_bytes);
    assert.equal(stock.time_origin_ms,d.time_origin_ms,"app observers have different document clocks");
    assert.equal(stock.path,page.pathname);
    for(const key of Object.keys(r))assert.equal(stock.selected_open_request[key],r[key],`selected request ${key} differs`);
    assert.equal(stock.exact_file_matches.length,1);assert.equal(stock.broad_file_matches.length,1);
    for(const item of [stock.exact_file_matches[0],stock.broad_file_matches[0]])for(const key of Object.keys(r))assert.equal(item[key],r[key]);
    const p=label=>{const rows=stock.phases.filter(x=>x.label===label);assert(rows.length);return rows[0].at_ms;};
    const stockOrder=["file.fetch.start","file.headers.resumed","file.json.start","file.json.resumed","renderFile.enter",
      "composition.resumed","kind.assets.resumed","source.format.start","source.escape.start","source.escape.end","source.format.end",
      "source.innerHTML.start","source.innerHTML.end","source.anchors.end","probe.mutation.match","probe.dom.await.resumed",
      "probe.forceLayout.start","probe.forceLayout.end","fonts.start","fonts.resumed","stage.commit.start","stage.commit.end",
      "probe.raf.enter","probe.postRafTask.enter","probe.frame.await.resumed"];
    for(let i=1;i<stockOrder.length;i++)assert(p(stockOrder[i])>=p(stockOrder[i-1]),`stock phase order ${stockOrder[i]}`);
    const boundaries=["file.fetch.start","file.headers.resumed","file.json.start","file.json.resumed","renderFile.enter"];
    for(let i=0;i<4;i++)assert(p(boundaries[i])<=t(boundaries[i])&&t(boundaries[i])<=p(boundaries[i+1]),`app continuation ${boundaries[i]}`);
    assert(p("probe.forceLayout.end")<=p("probe.raf.enter")&&p("probe.raf.enter")<=t("task.post.raf")&&t("task.post.raf")<=p("probe.postRafTask.enter"));
    assert(p("probe.postRafTask.enter")<=t("task.post.timer")&&t("task.post.timer")<=p("probe.frame.await.resumed"));
    assert.equal(d.loaded_dom?.matches,1);assert.equal(d.loaded_dom.own_text_chars,2097152);
    assert.equal(d.loaded_dom.own_text_sha256,CONTENT_SHA256);assert.equal(d.loaded_dom.own_text_equals_payload,true);
    values.forced_layout_ms=p("probe.forceLayout.end")-p("probe.forceLayout.start");
    values.stock_response_to_layout_ms=open.after_response_ms;values.stock_navigation_to_frame_ms=open.frame_ms;
    values.escape_ms=p("source.escape.end")-p("source.escape.start");
    values.innerHTML_ms=p("source.innerHTML.end")-p("source.innerHTML.start");
    ordered(["preview.begin.start","preview.begin.end","file.fetch.start"]);
    assert.equal(typeof row("preview.begin.end").retained,"boolean");
    const scheduled=d.events.filter(x=>x.label==="placeholder.scheduled"),starts=d.events.filter(x=>x.label==="placeholder.callback.start"),ends=d.events.filter(x=>x.label==="placeholder.callback.end");
    assert.equal(scheduled.length,row("preview.begin.end").retained?0:1);
    assert.equal(starts.length,ends.length);assert(starts.length<=1);
    if(scheduled.length)ordered(["preview.begin.end","placeholder.scheduled","file.fetch.start"]);
    if(starts.length){assert.equal(scheduled.length,1);ordered(["file.fetch.start","placeholder.callback.start","placeholder.callback.end","file.json.resumed"]);}
    values.preview_begin_count=1;values.preview_begin_total_ms=t("preview.begin.end")-t("preview.begin.start");
    values.placeholder_callback_count=starts.length;values.placeholder_callback_total_ms=starts.length?ends[0].at_ms-starts[0].at_ms:0;
  } else {
    assert.equal(d.asset_count,0);assert.deepEqual(d.assets,[]);assert.equal(d.loaded_dom,null);
    ordered(["file.json.resumed","control.mount.start","control.mount.end","control.layout.start","control.layout.end","task.post.raf"]);
    values.mount_ms=t("control.mount.end")-t("control.mount.start");
    values.forced_layout_ms=t("control.layout.end")-t("control.layout.start");
    const dom=record.result.dom,g=record.result.geometry;
    assert.deepEqual(dom.initial,{body_children:0,pre_count:0});
    for(const key of ["root_width","root_height"])assert(Number.isFinite(g[key])&&g[key]>0);
    if(d.condition==="mount"){
      assert.equal(dom.body_children,1);assert.equal(dom.pre_count,1);assert.equal(dom.pre_is_only_body_child,true);
      assert.deepEqual(dom.child_nodes,[{type:3,chars:2097152}]);assert.equal(dom.text_chars,2097152);
      assert.equal(dom.text_sha256,CONTENT_SHA256);assert.equal(dom.text_equals_payload,true);
      assert(Number.isFinite(g.pre_client_width)&&g.pre_client_width>0&&Number.isFinite(g.pre_scroll_width)&&g.pre_scroll_width>g.pre_client_width);
    }else{
      assert.equal(dom.body_children,0);assert.equal(dom.pre_count,0);assert.equal(dom.pre_is_only_body_child,false);assert.deepEqual(dom.child_nodes,[]);
      assert.equal(dom.text_chars,0);assert.equal(dom.text_sha256,"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");assert.equal(dom.text_equals_payload,false);
      assert.equal(g.pre_client_width,null);assert.equal(g.pre_scroll_width,null);
    }
  }
  return values;
}
export function admissionErrors(sample, expectedPayload){
  try{
    assert.equal(sample.case,CASE);assert.equal(sample.engine,"webkit");assert(CONDITIONS.includes(sample.condition));
    assert.equal(sample.error,null);assert.equal(sample.screen_locked,false);
    validateNative(sample.record?.foreground_experiment,{condition:"confirmed",slot:sample.slot});
    const e=sample.record.environment;
    assert.equal(e.visibility,"visible");assert.equal(e.visibility_at_end,"visible");assert.deepEqual(e.viewport,{width:1200,height:820});assert.equal(e.device_pixel_ratio,1);
    assert.equal(sample.record.engine?.occlusion_detection_disabled,true);
    assert(Number.isInteger(sample.record.web_process_pid)&&sample.record.web_process_pid>0);
    const d=sample.record.source_task_diagnostic;assert.equal(d.condition,sample.condition);assert.equal(d.slot,sample.slot);
    taskPhases(sample.record,expectedPayload);return [];
  }catch(error){return [String(error.message??error)];}
}
const median=values=>{const a=values.toSorted((a,b)=>a-b),i=Math.floor(a.length/2);return a.length?a.length%2?a[i]:(a[i-1]+a[i])/2:null;};
export function summarizeForeground(meta,samples){
  const errors=[];
  const expectedPayload=meta.expected_source_payload;
  const fixtureMatches=meta.corpora?.["minified-2mib.txt"]?.sha256===CONTENT_SHA256;
  if(!fixtureMatches)errors.push("fixture digest mismatch");
  if(samples.length!==SCHEDULE.length)errors.push(`retained ${samples.length} of ${SCHEDULE.length} slots`);
  const rows=SCHEDULE.map((slot,i)=>{
    const s=samples[i],reasons=s?admissionErrors(s,expectedPayload):["not_attempted_or_no_retained_sample"];
    if(s&&(s.slot!==slot.id||s.condition!==slot.condition||s.pair!==slot.pair||s.warmup!==slot.warmup))reasons.push("schedule identity mismatch");
    if(reasons.length)errors.push(`${slot.id}: ${reasons.join("; ")}`);
    return {...slot,admitted:reasons.length===0,refusals:reasons,phases:s&&reasons.length===0?taskPhases(s.record,expectedPayload):null,
      payload_sha256:s?.record?.source_task_diagnostic?.payload?.canonical_json_sha256??null,
      stock_metrics:s?.metrics??[],load:s?.load_average??null};
  });
  const hashes=new Set(rows.filter(x=>x.admitted).map(x=>x.payload_sha256));
  const observedHashes=new Set(rows.map(x=>x.payload_sha256).filter(x=>x!==null));
  const payloadComparable=hashes.size===1&&observedHashes.size===1&&fixtureMatches&&samples.length<=SCHEDULE.length;
  if(!payloadComparable)errors.push("campaign payload or roster identity is ambiguous; comparisons suppressed");
  const blocks=Array.from({length:PAIRS},(_,pair)=>{
    const arms=Object.fromEntries(CONDITIONS.map(c=>[c,rows.find(x=>!x.warmup&&x.pair===pair&&x.condition===c)]));
    const retainedComplete=Object.values(arms).every(x=>x.admitted);
    return {pair,retained_complete:retainedComplete,complete:retainedComplete&&payloadComparable,
      comparison_refusal:payloadComparable?null:"ambiguous current-run payload identity",arms};
  });
  const complete=blocks.filter(x=>x.complete),medians={};
  for(const c of CONDITIONS){
    const keys=new Set(complete.flatMap(b=>Object.keys(b.arms[c].phases)));
    medians[c]=Object.fromEntries([...keys].map(k=>[k,median(complete.map(b=>b.arms[c].phases[k]))]));
  }
  return {schema:"native-source-task-summary/v1",experiment:EXPERIMENT,diagnostic_only:true,status:errors.length?"incomplete_or_refused":"complete_diagnostic",errors,
    release_qualification:"unchanged and held; diagnostic task lanes are not release timing substitutes",
    complete_blocks:complete.length,complete_pairs:complete.length,pairs_with_exposure_contrast:null,
    payload_comparable:payloadComparable,payload_hashes:[...hashes],rows,blocks,medians};
}
