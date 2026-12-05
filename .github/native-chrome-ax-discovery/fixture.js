(() => {
  'use strict';
  const clock = globalThis.__behaviorClock;
  if (!clock) throw Error('document-start clock absent');
  const host = document.getElementById('fixture');
  const totalLines = 1536, targetLine = 1472;
  const cases = [
    {id: 'visible-plain', cap: 128, auto: false, accent: false},
    {id: 'auto128-plain', cap: 128, auto: true, accent: false},
    {id: 'auto256-plain', cap: 256, auto: true, accent: false},
    {id: 'visible-accent', cap: 128, auto: false, accent: true},
    {id: 'auto128-accent', cap: 128, auto: true, accent: true},
    {id: 'auto256-accent', cap: 256, auto: true, accent: true},
  ];
  const frame = () => new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(Error('frame timeout')), 5000);
    requestAnimationFrame(() => setTimeout(() => { clearTimeout(timeout); resolve(); }, 0));
  });
  let current = null, observer = null, intersectionsObserver = null, mutations = [];
  const bounds = r => ({top:r.top, bottom:r.bottom, left:r.left, right:r.right});
  host.addEventListener('scroll', event=>{
    if(!current?.observing) return;
    if(current.scroll_events.length>=16){current.passive_overflow=true;return;}
    current.scroll_events.push({clock:clock.snapshot(),scroll_top:host.scrollTop,is_trusted:event.isTrusted});
  },{passive:true});
  function targetRange() {
    const range = document.createRange();
    range.setStart(current.nodes[0], 0);
    range.setEnd(current.nodes.at(-1), current.nodes.at(-1).length);
    return range;
  }
  function snapshot(checkpoint) {
    mutations.push(...(observer?.takeRecords() || []).map(x => x.type));
    const selection = getSelection(), target = targetRange();
    const before = checkpoint === 'before_native_find';
    let rangeReadAt=null;
    const reveal=before||!current.armed_clock?null:globalThis.__readPassivelyRevealedTarget({scroll_top:host.scrollTop,initial_scroll_top:0,
      armed_at_ms:current.armed_clock.at_ms,scroll_events:current.scroll_events,intersections:current.intersections,
      line_offset:targetLine%current.cap,line_height:20,cap:current.cap,viewport:{width:innerWidth,height:innerHeight}},()=>{
        rangeReadAt=performance.now();return bounds(target.getBoundingClientRect());
      });
    const passive=current.intersections.at(-1),rect=reveal?.rect??passive.target_block,box=passive.host;
    const selected = selection?.rangeCount ? selection.getRangeAt(0) : null;
    return {checkpoint, clock:clock.snapshot(), scroll_top:host.scrollTop, geometry_kind:reveal?'target_range':'target_block',
      passive_reveal:reveal,range_read_at_ms:rangeReadAt,armed_clock:current.armed_clock,
      scroll_events:current.scroll_events.slice(),intersections:current.intersections.slice(),passive_overflow:current.passive_overflow,
      host:box, target:rect, selected_text:selected?.toString() ?? '',
      selection_collapsed:selection?.isCollapsed??true,range_collapsed:selected?.collapsed??true,
      selection_in_fixture:!!selected && host.contains(selected.startContainer) && host.contains(selected.endContainer),
      exact_target_range:!!selected && selected.compareBoundaryPoints(Range.START_TO_START,target)===0 && selected.compareBoundaryPoints(Range.END_TO_END,target)===0,
      target_text:target.toString(), revealed:!!reveal&&rect.top>=box.top && rect.bottom<=box.bottom && rect.left>=box.left && rect.right<=box.right,
      viewport:{width:innerWidth,height:innerHeight,dpr:devicePixelRatio}, mutations:mutations.slice(),
    };
  }
  async function prepare(id) {
    observer?.disconnect();intersectionsObserver?.disconnect();if(current){current.armed=false;current.observing=false;}mutations=[];
    getSelection()?.removeAllRanges();
    const spec = cases.find(x => x.id === id); if (!spec) throw Error('unknown fixture case');
    const needle = `MB_NATIVE_FIND_${id.replaceAll('-', '_')}_189bd7ac`;
    host.replaceChildren(); current={...spec,needle,nodes:[],scroll_events:[],intersections:[],passive_overflow:false,armed:false,armed_clock:null,observing:false};
    for (let base=0;base<totalLines;base+=spec.cap) {
      const block=document.createElement('div'); block.className='binary-bytes-block';
      block.style.contentVisibility=spec.auto?'auto':'visible';
      block.style.containIntrinsicSize=`auto ${spec.cap*20}px`;
      for(let line=base;line<base+spec.cap;line++) {
        if(line>base) block.append(document.createTextNode('\n'));
        if(line===targetLine) {
          if(spec.accent) {
            for(const text of [needle.slice(0,18),needle.slice(18)]) {const span=document.createElement('span');span.className='binary-byte-code';const node=document.createTextNode(text);span.append(node);block.append(span);current.nodes.push(node);}
          } else {const node=document.createTextNode(needle);block.append(node);current.nodes.push(node);}
        } else block.append(document.createTextNode(`fixture filler ${String(line).padStart(4,'0')}`));
      }
      host.append(block);
    }
    host.scrollTop=0;
    const range=document.createRange();range.setStart(host.firstElementChild.firstChild,0);range.collapse(true);getSelection()?.addRange(range);
    await frame();
    const blocks=Array.from(host.children), canonical=blocks.map(x=>x.textContent).join('\n');
    const normalized=canonical.replace(needle,'MB_NATIVE_FIND_TARGET');
    const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(normalized))),x=>x.toString(16).padStart(2,'0')).join('');
    const observed={lines:blocks.reduce((n,b)=>n+b.textContent.split('\n').length,0),needle_count:canonical.split(needle).length-1,sentinel_count:canonical.split('~').length-1,
      normalized_sha256:digest,content_visibility:blocks.map(b=>getComputedStyle(b).contentVisibility),
      line_height:getComputedStyle(host).lineHeight,white_space:getComputedStyle(host).whiteSpace,overflow_y:getComputedStyle(host).overflowY,
      overflow_anchor_supported:CSS.supports('overflow-anchor','none'),overflow_anchor:getComputedStyle(host).overflowAnchor??null,
      scroll_behavior:getComputedStyle(host).scrollBehavior};
    current.target_block=current.nodes[0].parentElement.closest('.binary-bytes-block');
    const observedCase=current;
    await new Promise((resolve,reject)=>{
      const timeout=setTimeout(()=>reject(Error('initial passive intersection timeout')),5000);
      intersectionsObserver=new IntersectionObserver(entries=>{
        if(current!==observedCase) return;
        for(const entry of entries){
          if(current.intersections.length>=16){current.passive_overflow=true;continue;}
          current.intersections.push({clock:clock.snapshot(),entry_time_ms:entry.time,scroll_top:host.scrollTop,
            target_owned:entry.target===current.target_block,is_intersecting:entry.isIntersecting,intersection_ratio:entry.intersectionRatio,
            target_block:bounds(entry.boundingClientRect),host:entry.rootBounds?bounds(entry.rootBounds):null,intersection:bounds(entry.intersectionRect)});
        }
        clearTimeout(timeout);resolve();
      },{root:host,threshold:[0]});
      intersectionsObserver.observe(current.target_block);
    });
    observer=new MutationObserver(rows=>{if(mutations.length<64)mutations.push(...rows.map(x=>x.type));});
    observer.observe(host,{subtree:true,childList:true,characterData:true,attributes:true});
    const initial=snapshot('before_native_find');current.observing=true;
    return {spec,needle,total_lines:totalLines,target_line:targetLine,blocks:host.childElementCount,observed,
      accent_spans:host.querySelectorAll('.binary-byte-code').length,initial,armed_clock:current.armed_clock};
  }
  async function zeroAndArm() {
    if(!current?.observing||current.armed_clock)throw Error('unexpected native Find arming state');
    intersectionsObserver.unobserve(current.target_block);intersectionsObserver.observe(current.target_block);
    await frame();
    const zero=snapshot('zero_result_before_arm');
    if(zero.scroll_top!==0||zero.scroll_events.length||zero.revealed||zero.range_read_at_ms!==null||
       zero.target.top<zero.host.bottom||zero.mutations.length||zero.passive_overflow||
       zero.selected_text!==''||!zero.selection_collapsed||!zero.range_collapsed||zero.exact_target_range||
       zero.intersections.some(x=>x.scroll_top!==0||x.is_intersecting))throw Error('sentinel query changed offscreen page before final edit');
    current.armed_clock=clock.snapshot();current.armed=true;
    return {zero,armed_clock:current.armed_clock};
  }
  async function checkpoints() {
    const rows=[snapshot('native_callback')];
    for(let i=1;i<=4;i++){
      // Re-observe the block to request a fresh passive rendering receipt. This
      // does not synchronously measure the target text or scroll anything.
      intersectionsObserver.unobserve(current.target_block);intersectionsObserver.observe(current.target_block);
      await frame();if([1,2,4].includes(i))rows.push(snapshot(`frame-${i}`));
    }
    observer.disconnect();intersectionsObserver.disconnect();current.armed=false;current.observing=false;return rows;
  }
  const clockRows=[];
  const clockDone=(async()=>{
    for(let i=0;i<12;i++) {
      await new Promise(resolve=>setTimeout(resolve,1000));
      const before=clock.snapshot(), url=new URL(`/clock-payload.txt?sample=${i}`,location.href).href;
      const response=await fetch(url,{cache:'no-store'});const body=await response.text();
      const after=clock.snapshot();await frame();
      const resources=performance.getEntriesByName(url,'resource').map(r=>({name:r.name,initiator:r.initiatorType,start_ms:r.startTime,response_start_ms:r.responseStart,response_end_ms:r.responseEnd}));
      clockRows.push({index:i,before,after,status:response.status,body,resources});
    }
    return clockRows;
  })();
  clockDone.catch(()=>{}); // The native caller awaits and retains the original rejection.
  Object.defineProperty(globalThis,'__behaviorFixture',{value:Object.freeze({cases,prepare,zeroAndArm,checkpoints,clockDone,
    export:()=>({clock:clock.snapshot(),clock_rows:clockRows.slice(),current_case:current?.id??null})}),writable:false,configurable:false});
})();
