// All work runs after stock opening, append and scrolling measurements finish.
globalThis.__binaryRenderedPayload=async(texts,expectedBytes)=>{
  if(!Number.isSafeInteger(expectedBytes)||expectedBytes<1||expectedBytes>33554432)throw Error('invalid rendered payload bound');
  const bytes=new Uint8Array(expectedBytes);let offset=0;
  for(const text of texts)for(let i=0;i<text.length;i++){
    const code=text.charCodeAt(i);if(code===10)continue;
    if(offset>=bytes.length)throw Error('rendered payload exceeds fixture');
    if(code===0x2039){const token=text.slice(i,i+4);if(!/^‹[0-9A-F]{2}›$/.test(token))throw Error('invalid byte token');bytes[offset++]=Number.parseInt(token.slice(1,3),16);i+=3;}
    else{if(code<0x20||code>0x7e)throw Error('nonliteral display unit');bytes[offset++]=code;}
  }
  if(offset!==expectedBytes)throw Error('rendered payload incomplete');
  return {bytes:offset,sha256:Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('')};
};
globalThis.__binaryCrossSemantics=async(content,blocks,text,scrollOwner,frame)=>{
  const digest=async value=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value))),x=>x.toString(16).padStart(2,'0')).join('');
  const runs=[];let position=0,accentCharacters=0,spanCount=0,tokenValid=true;
  const leaves=[];
  for(const [i,block]of blocks.entries()){
    const nodes=[],walker=document.createTreeWalker(block,NodeFilter.SHOW_TEXT);let seen=0;
    while(walker.nextNode()){
      const node=walker.currentNode,value=node.textContent??'',accent=node.parentElement?.closest('.binary-byte-code');
      nodes.push(node);seen+=value.length;
      if(accent){
        if(!block.contains(accent)||!/^(?:‹[0-9A-F]{2}›)+$/.test(value))tokenValid=false;
        accentCharacters+=value.length;
        const previous=runs.at(-1);if(previous&&previous[0]+previous[1]===position)previous[1]+=value.length;else runs.push([position,value.length]);
      }
      position+=value.length;
    }
    if(seen!==text[i].length)throw Error('text traversal differs from rendered block');
    spanCount+=block.querySelectorAll('.binary-byte-code').length;
    if(runs.length>500000||spanCount>500000)throw Error('accent receipt bound exceeded');
    leaves.push(nodes);if(i+1<blocks.length)position++;
  }
  const selection=getSelection(),boundaries=[];let line=0;
  for(let i=0;i<blocks.length-1;i++){
    line+=text[i].split('\n').length;if(![256,512,768].includes(line))continue;
    blocks[i+1].scrollIntoView({block:'start',behavior:'instant'});scrollOwner.scrollTop=Math.max(0,scrollOwner.scrollTop-scrollOwner.clientHeight/2);await frame();
    const left=leaves[i].at(-1),right=leaves[i+1][0];if(!left||!right)throw Error('empty boundary nodes');
    const tail=left.textContent.slice(-16),head=right.textContent.slice(0,16),range=document.createRange();
    range.setStart(left,left.textContent.length-tail.length);range.setEnd(right,head.length);
    selection?.removeAllRanges();selection?.addRange(range);
    const selected=selection?.toString()??'',raw=range.cloneContents().textContent;
    boundaries.push({line,tail_chars:tail.length,expected:tail+head,range_text:raw,selected_text:selected,
      valid:raw===tail+head&&(selected===tail+head||selected===tail+'\n'+head)});
  }
  selection?.removeAllRanges();
  if(boundaries.length!==3||boundaries.some(x=>!x.valid))throw Error('cross-block selection mismatch');
  let accentSelection=null;
  const first=content.querySelector('.binary-byte-code');
  if(first){const range=document.createRange();range.selectNodeContents(first);selection?.addRange(range);accentSelection={text:first.textContent,selected:selection?.toString()===first.textContent};selection?.removeAllRanges();}
  const resources=performance.getEntriesByType('resource').filter(e=>{const u=new URL(e.name);return u.origin===location.origin&&u.pathname==='/plugin-static/binary/bytes-view.js';});
  if(resources.length<1||resources.length>4||new Set(resources.map(e=>e.name)).size!==1)throw Error('ambiguous Bytes module URL');
  const resource=resources[0],response=await fetch(resource.name,{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000)});
  if(response.status!==200)throw Error('fresh Bytes module request failed');
  const bytes=await response.arrayBuffer();if(bytes.byteLength>100000)throw Error('unexpected Bytes module size');
  const moduleHash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
  return {schema:'binary-cross-semantics/v1',rendered_payload:await globalThis.__binaryRenderedPayload(text,globalThis.__binaryFixtureBytes),accent:{span_count:spanCount,characters:accentCharacters,range_count:runs.length,coverage_sha256:await digest(JSON.stringify(runs)),tokens_valid:tokenValid,selection:accentSelection},
    boundaries,module:{url:resource.name,resource_count:resources.length,resources:resources.map(e=>({url:e.name,initiator_type:e.initiatorType,start_ms:e.startTime,response_end_ms:e.responseEnd})),
      fresh_status:response.status,fresh_bytes:bytes.byteLength,fresh_sha256:moduleHash,after_stock_timing:true}};
};
