(() => {
  'use strict';
  if (Object.hasOwn(globalThis, '__binaryAppendPhases')) throw Error('duplicate append phase injection');
  const clock=globalThis.__binaryLayoutClock,enabled=globalThis.__binaryAppendPhaseEnabled===true,arm=globalThis.__binaryBlockArm;
  if(!clock||!['A','B'].includes(arm)||enabled!==(arm==='B')||globalThis.__binaryBlockLines!==128)throw Error('append phase configuration');
  const rows=[],stack=[],counts={},limit=256;let overflow=0,errors=0,frozen=false;
  const begin=(kind,data)=>{
    if(!enabled||frozen)return null;
    counts[kind]=(counts[kind]??0)+1;
    if(rows.length>=limit){overflow++;return null;}
    const row={id:rows.length,kind,parent_id:stack.at(-1)?.id??null,start_ms:performance.now(),end_ms:null,status:null,data,result:null};
    rows.push(row);stack.push(row);return row;
  };
  const end=(row,status,result={})=>{
    if(!row)return;
    const at=performance.now();if(stack.at(-1)!==row||row.end_ms!==null){errors++;return;}
    stack.pop();row.end_ms=at;row.status=status;row.result=result;
  };
  const point=(kind,data)=>{const row=begin(kind,data);if(row){stack.pop();row.end_ms=row.start_ms;row.status='point';row.result={};}};
  const finish=()=>{
    if(frozen)throw Error('append phases already frozen');frozen=true;
    return {schema:'native-bytes-append-phases/v1',enabled,arm,lines_per_block:128,limit,overflow,errors,open_spans:stack.map(x=>x.id),counts,rows,
      document_clock:clock.snapshot(),page_url:location.href,page_time_origin:clock.origin,executing_module_url:globalThis.__binaryExecutedModuleUrl(),frozen_after_stock_scroll:true};
  };
  Object.defineProperty(globalThis,'__binaryAppendPhases',{value:Object.freeze({begin,end,point,finish}),writable:false,configurable:false});
})();
