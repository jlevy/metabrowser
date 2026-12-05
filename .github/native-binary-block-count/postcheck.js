// Untimed diagnostic after the unchanged stock scroll sequence. No callback is recurring.
globalThis.__binaryCountPostcheck = async (content,scrollOwner) => {
  const started=performance.now(),linesPerBlock=globalThis.__binaryBlockLines;
  const blocks=Array.from(content.querySelectorAll('.binary-bytes-block'));
  if(![128,256].includes(linesPerBlock)||!blocks.length||blocks.length>20000)throw Error('invalid block roster');
  const text=blocks.map(x=>x.textContent??''),counts=text.map(x=>x.split('\n').length);
  const errors=[];
  if(counts.some(x=>x<1||x>linesPerBlock)||!counts.includes(linesPerBlock))errors.push('block grouping mismatch');
  // A block boundary is a rendered line boundary. Restore that separator for a
  // grouping-independent digest; record literal DOM text length separately.
  const canonical=text.join('\n');
  if(canonical.length>180000000)throw Error('bounded canonical text exceeded');
  const encoded=new TextEncoder().encode(canonical);
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',encoded)),x=>x.toString(16).padStart(2,'0')).join('');
  const selection=getSelection(),geometry=[];
  const frame=()=>new Promise((resolve,reject)=>{const timeout=setTimeout(()=>reject(Error('postcheck frame timeout')),5000);requestAnimationFrame(()=>setTimeout(()=>{clearTimeout(timeout);resolve();},0));});
  for(const index of [...new Set([0,Math.floor(blocks.length/2),blocks.length-1])]){
    const block=blocks[index];block.scrollIntoView({block:'center',behavior:'instant'});await frame();
    const style=getComputedStyle(block),rect=block.getBoundingClientRect(),range=document.createRange();
    range.selectNodeContents(block);selection?.removeAllRanges();selection?.addRange(range);
    const row={index,lines:counts[index],line_height:Number.parseFloat(style.lineHeight),height:rect.height,text_height:range.getBoundingClientRect().height,
      selected:selection?.toString()===text[index],content_visibility:style.contentVisibility,contain:style.contain,inline:block.getAttribute('style')};
    row.expected_height=row.lines*row.line_height;row.size_error_px=Math.abs(row.height-row.expected_height);
    if(!row.selected||!Number.isFinite(row.size_error_px)||row.size_error_px>1||row.text_height>row.height+1||row.content_visibility!=='auto'||/\bsize\b/.test(row.contain))errors.push(`geometry-${index}`);
    geometry.push(row);
  }
  selection?.removeAllRanges();
  const nodes={elements:content.querySelectorAll('*').length,text_nodes:0,text_characters:0};
  const walker=document.createTreeWalker(content,NodeFilter.SHOW_TEXT);
  while(walker.nextNode()){nodes.text_nodes++;nodes.text_characters+=walker.currentNode.textContent.length;}
  const height=scrollOwner.scrollHeight;
  // This is engine window.find on a separate synthetic fixture, not native app
  // Find-menu qualification. Never scroll the target into view after window.find.
  const needle='MB_BLOCK_COUNT_FIND_189bd7ac',host=document.createElement('div');
  host.style.cssText='position:fixed;inset:40px;overflow:auto;z-index:2147483647;white-space:pre;font:13px/20px monospace';
  for(let i=0;i<12;i++){
    const block=document.createElement('div');block.textContent=Array.from({length:linesPerBlock},(_,j)=>i===11&&j===Math.floor(linesPerBlock/2)?needle:'find fixture filler').join('\n');
    block.style.cssText=`content-visibility:auto;contain-intrinsic-size:auto ${linesPerBlock*20}px`;host.append(block);
  }
  document.body.append(host);const target=host.lastElementChild;
  const snapshot=checkpoint=>{const box=host.getBoundingClientRect(),rect=target.getBoundingClientRect(),range=selection?.rangeCount?selection.getRangeAt(0).getBoundingClientRect():null;return {checkpoint,at_ms:performance.now(),scroll_top:host.scrollTop,host:{top:box.top,bottom:box.bottom},target:{top:rect.top,bottom:rect.bottom},selection:range?{top:range.top,bottom:range.bottom}:null,selected:selection?.toString()===needle,revealed:!!range&&range.top<box.bottom&&range.bottom>box.top};};
  const find={api:'window.find',available:typeof window.find==='function',found:null,initial:null,checkpoints:[],error:null};
  try{
    find.initial=snapshot('before');find.initial.initially_offscreen=find.initial.target.top>=find.initial.host.bottom;
    if(find.available){
      const start=document.createRange();start.setStart(host.firstElementChild.firstChild,0);start.collapse(true);selection?.removeAllRanges();selection?.addRange(start);
      find.found=window.find(needle,false,false,true,false,false,false);find.checkpoints.push(snapshot('immediate'));
      for(let i=1;i<=4;i++){await frame();if([1,2,4].includes(i))find.checkpoints.push(snapshot(`frame-${i}`));}
    }
  }catch(error){find.error=String(error);}finally{selection?.removeAllRanges();host.remove();}
  return {schema:'binary-block-count-dom/v1',arm:globalThis.__binaryBlockArm,lines_per_block:linesPerBlock,post_timing:true,
    page_time_origin:performance.timeOrigin,page_url:location.href,blocks:blocks.length,line_counts:counts,lines:counts.reduce((a,b)=>a+b,0),
    literal_dom_characters:text.reduce((n,x)=>n+x.length,0),canonical_characters:canonical.length,canonical_utf8_bytes:encoded.length,canonical_sha256:digest,
    nodes,geometry,scroll_height:height,errors,find,elapsed_ms:performance.now()-started};
};
