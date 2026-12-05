globalThis.__binaryCountFind=async(linesPerBlock,accented=false)=>{
  const selection=getSelection();
  const frame=()=>new Promise((resolve,reject)=>{const timeout=setTimeout(()=>reject(Error('postcheck frame timeout')),5000);requestAnimationFrame(()=>setTimeout(()=>{clearTimeout(timeout);resolve();},0));});
  const needle='MB_BLOCK_COUNT_FIND_189bd7ac',host=document.createElement('div');
  host.style.cssText='position:fixed;inset:40px;overflow:auto;z-index:2147483647;white-space:pre;font:13px/20px monospace';
  for(let i=0;i<12;i++){
    const block=document.createElement('div');block.textContent=Array.from({length:linesPerBlock},(_,j)=>i===11&&j===Math.floor(linesPerBlock/2)?needle:'find fixture filler').join('\n');
    if(accented&&i===11)block.innerHTML=block.textContent.replace(needle,'<span class="binary-byte-code">MB_BLOCK_COUNT_</span><span class="binary-byte-code">FIND_189bd7ac</span>');
    block.style.cssText=`content-visibility:auto;contain-intrinsic-size:auto ${linesPerBlock*20}px`;host.append(block);
  }
  document.body.append(host);const target=host.lastElementChild;
  const snapshot=checkpoint=>{const box=host.getBoundingClientRect(),rect=target.getBoundingClientRect(),range=selection?.rangeCount?selection.getRangeAt(0).getBoundingClientRect():null;return {checkpoint,at_ms:performance.now(),scroll_top:host.scrollTop,host:{top:box.top,bottom:box.bottom},target:{top:rect.top,bottom:rect.bottom},selection:range?{top:range.top,bottom:range.bottom}:null,selected:selection?.toString()===needle,revealed:!!range&&range.top<box.bottom&&range.bottom>box.top};};
  const find={api:'window.find',available:typeof window.find==='function',found:null,initial:null,checkpoints:[],error:null,accent_spans:host.querySelectorAll('.binary-byte-code').length};
  try{
    find.initial=snapshot('before');find.initial.initially_offscreen=find.initial.target.top>=find.initial.host.bottom;
    if(find.available){
      const start=document.createRange();start.setStart(host.firstElementChild.firstChild,0);start.collapse(true);selection?.removeAllRanges();selection?.addRange(start);
      find.found=window.find(needle,false,false,true,false,false,false);find.checkpoints.push(snapshot('immediate'));
      for(let i=1;i<=4;i++){await frame();if([1,2,4].includes(i))find.checkpoints.push(snapshot(`frame-${i}`));}
    }
  }catch(error){find.error=String(error);}finally{selection?.removeAllRanges();host.remove();}
  return {...find,accented};
};
