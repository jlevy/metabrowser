// Untimed diagnostic after the unchanged stock scroll sequence. No callback is recurring.
globalThis.__binaryCountPostcheck = async (content,scrollOwner) => {
  const started=performance.now(),linesPerBlock=globalThis.__binaryBlockLines;
  const chunkResources=performance.getEntriesByType('resource').filter(e=>e.name.includes('chunk')).map(e=>({url:e.name,initiator_type:e.initiatorType,start_ms:e.startTime,response_start_ms:e.responseStart,response_end_ms:e.responseEnd}));
  if(chunkResources.length>64)throw Error('bounded chunk resource history exceeded');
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
  const receipt={schema:'binary-block-count-dom/v1',arm:globalThis.__binaryBlockArm,lines_per_block:linesPerBlock,post_timing:true,
    page_time_origin:performance.timeOrigin,page_url:location.href,blocks:blocks.length,line_counts:counts,lines:counts.reduce((a,b)=>a+b,0),
    literal_dom_characters:text.reduce((n,x)=>n+x.length,0),canonical_characters:canonical.length,canonical_utf8_bytes:encoded.length,canonical_sha256:digest,
    nodes,geometry,scroll_height:height,errors,chunk_resources:chunkResources};
  try{
    receipt.semantics=await globalThis.__binaryCrossSemantics(content,blocks,text,scrollOwner,frame);
    receipt.find=await globalThis.__binaryCountFind(linesPerBlock,false);
    receipt.accent_find=await globalThis.__binaryCountFind(linesPerBlock,true);
  }catch(error){receipt.error=String(error);}
  receipt.elapsed_ms=performance.now()-started;return receipt;
};
