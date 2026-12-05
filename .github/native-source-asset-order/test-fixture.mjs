import {CASE,EXPERIMENT} from "./contract.mjs";
import {CONTENT_SHA256} from "./payload.mjs";
function native(slot){
  const state={driver_pid:10,frontmost_pid:10,frontmost_owned:true,app_active:true,running_app_active:true,
    key_window:true,main_window:true,visible:true,occlusion_visible:true,regular_activation_policy:true,window_number:5,window_class:"NSWindow"};
  const events=["before_activation","activation_requested","before_navigation","measurement_completed"].map((event,sequence)=>({...state,event,sequence,kind:"marker",notification_pid:null,at_ms:[0,1,1001,9000][sequence]}));
  return {schema:"native-foreground-receipt/v1",experiment:EXPERIMENT,condition:"confirmed",slot,
    settle_seconds:1,activation_api:"NSApplication.activate(ignoringOtherApps:true)",activation_requested_at_ms:0,
    before_navigation:events[2],at_completion:events[3],events,event_overflow:0,refusals:[],
    clock:"ProcessInfo.systemUptime-relative; not subtracted from page performance.now"};
}
function fixture(slot){
  const phases={"file.fetch.start":10,"file.headers.resumed":30,"file.json.start":31,"file.json.resumed":40,
    "task.pre.raf":1,"task.pre.microtask":2,"task.pre.message":3,"task.pre.timer":4,
    "task.post.raf":80,"task.post.microtask":81,"task.post.message":90,"task.post.timer":1080,
    "control.mount.start":41,"control.mount.end":42,"control.layout.start":43,"control.layout.end":75};
  const assets=[],urls={};
  if(slot.condition==="app"){
    for(const [i,name] of ["view-composition","plugin-sdk-views","view-header"].entries()){
      phases[`asset.${name}.enter`]=17+i*3;phases[`asset.${name}.exit`]=18+i*3;phases[`asset.${name}.load`]=19+i*3;
      const url=`http://127.0.0.1:1/static/${name}.js?v=abc`;
      for(const edge of ["enter","exit","load"])urls[`asset.${name}.${edge}`]=url;
      assets.push({name:url,initiator_type:"script",start_ms:12,response_start_ms:13,response_end_ms:16+i*3});
    }
    phases["preview.begin.start"]=5;phases["preview.begin.end"]=6;phases["placeholder.scheduled"]=7;
  }
  const diagnostic={schema:"native-source-task-receipt/v1",condition:slot.condition,slot:slot.id,dropped:0,
    time_origin_ms:1,page_origin:"http://127.0.0.1:1",page_url:`http://127.0.0.1:1/${slot.condition==="app"?"view/minified-2mib.txt":"static/native-source-task-control.html"}`,
    events:Object.entries(phases).map(([label,at_ms])=>({label,at_ms,...(urls[label]?{url:urls[label]}:{}),...(label==="preview.begin.end"?{retained:false}:{})})).sort((a,b)=>a.at_ms-b.at_ms),request_count:1,
    requests:[{name:"http://127.0.0.1:1/api/file?path=minified-2mib.txt",initiator_type:"fetch",start_ms:10,response_start_ms:20,response_end_ms:35,encoded_bytes:FIXTURE_BODY_BYTES,decoded_bytes:FIXTURE_BODY_BYTES}],
    assets,asset_count:assets.length,loaded_dom:slot.condition==="app"?{matches:1,own_text_chars:2097152,own_text_sha256:CONTENT_SHA256,own_text_equals_payload:true}:null,
    payload:{content_chars:2097152,content_utf8_bytes:2097152,content_sha256:CONTENT_SHA256,canonical_json_sha256:"a".repeat(64)}};
  const mounted=slot.condition==="mount", request={...diagnostic.requests[0],transfer_bytes:FIXTURE_BODY_BYTES};
  const stockPhases={"file.fetch.start":10,"file.headers.resumed":30,"file.json.start":31,"file.json.resumed":40,"renderFile.enter":40,
    "composition.resumed":42,"kind.assets.resumed":45,"source.format.start":46,"source.escape.start":47,"source.escape.end":49,"source.format.end":50,
    "source.innerHTML.start":51,"source.innerHTML.end":60,"source.anchors.end":61,"probe.mutation.match":62,"probe.dom.await.resumed":63,
    "probe.forceLayout.start":64,"probe.forceLayout.end":75,"fonts.start":76,"fonts.resumed":77,"stage.commit.start":78,"stage.commit.end":79,
    "probe.raf.enter":80,"probe.postRafTask.enter":1080,"probe.frame.await.resumed":1081};
  return {case:CASE,engine:"webkit",condition:slot.condition,slot:slot.id,pair:slot.pair,warmup:slot.warmup,error:null,screen_locked:false,metrics:[],
    record:{foreground_experiment:native(slot.id),engine:{occlusion_detection_disabled:true},web_process_pid:11,
      environment:{visibility:"visible",visibility_at_end:"visible",viewport:{width:1200,height:820},device_pixel_ratio:1},source_task_diagnostic:diagnostic,
      result:{dom:{initial:{body_children:0,pre_count:0},body_children:mounted?1:0,pre_count:mounted?1:0,pre_is_only_body_child:mounted,
        child_nodes:mounted?[{type:3,chars:2097152}]:[],text_chars:mounted?2097152:0,
        text_sha256:mounted?CONTENT_SHA256:"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",text_equals_payload:mounted},
        geometry:{root_width:1200,root_height:820,pre_client_width:mounted?1184:null,pre_scroll_width:mounted?20000000:null},
        open:{response_end_ms:35,after_response_ms:40,frame_ms:1081,dom_ms:62,layout_ms:75,loaded:2097152},clicks:[]},
      source_open_diagnostic:{selected_is_unique_exact_request:true,dropped_phases:0,request_overflow:false,profile_error:null,time_origin_ms:1,path:"/view/minified-2mib.txt",
        profile:{labels_overflowed:0,resource_timing_buffer_full:0},exact_match_count:1,broad_match_count:1,selected_open_request:request,
        exact_file_matches:[{...request}],broad_file_matches:[{...request}],phases:Object.entries(stockPhases).map(([label,at_ms])=>({label,at_ms}))}}};
}
const FIXTURE_BODY_BYTES=2_282_095;
const expectedPayload={schema:"native-source-task-payload/v1",url:"http://127.0.0.1:1/api/file?path=minified-2mib.txt",
  body_bytes:FIXTURE_BODY_BYTES,body_sha256:"b".repeat(64),content_sha256:CONTENT_SHA256,canonical_json_sha256:"a".repeat(64)};
const meta={corpora:{"minified-2mib.txt":{sha256:CONTENT_SHA256}},expected_source_payload:expectedPayload};

export {fixture as originalFixture,meta};
