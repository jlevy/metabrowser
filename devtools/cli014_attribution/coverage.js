(async () => {
  const viewport=document.querySelector(".tm-viewport-compact");
  const asset=performance.getEntriesByType("resource").find(e=>new URL(e.name).pathname.endsWith("/treemap-map.js")).name;
  const {layoutTree}=await import(new URL("./treemap-layout.js",asset));
  const {buildHitGrid}=await import(new URL("./treemap-hit.js",asset));
  const {withOuterBox,PAINT_MAX_CELLS}=await import(asset);
  const {decodeRollupEnvelope}=await import(new URL("./treemap-rollup-decode.js",asset));
  const box={w:viewport.clientWidth,h:viewport.clientHeight}, dpr=devicePixelRatio;
  const typeOf=ext=>window.metabrowser.fileTypes.distributionKeyForExtension(ext||"(none)");
  const trees={}, measures={};
  for(const nodes of [4000,2400,1200]){
    const response=await fetch("/api/rollup?path=&depth=max&top=max&ext_rank=dual&encoding=compact&nodes="+nodes);
    const env=decodeRollupEnvelope(await response.json());
    if(env.index_status!=="done") throw Error("unfinished project-10 inventory");
    trees[nodes]=withOuterBox(env.node);
  }
  for(const metric of ["size","files"]) for(const includeIgnored of [true,false]){
    const maps={};
    for(const nodes of [4000,2400,1200]){
      const cells=layoutTree(trees[nodes],box,{maxCells:PAINT_MAX_CELLS,minCellPx:1/dpr,labelMinW:32,labelMinH:13,metric,includeIgnored,typeOf});
      const grid=buildHitGrid(cells,box,dpr), counts=new Uint32Array(cells.length);
      const width=Math.round(box.w*dpr),height=Math.round(box.h*dpr);
      for(let y=0;y<height;y++)for(let x=0;x<width;x++){const i=grid.lookup((x+.5)/dpr,(y+.5)/dpr);if(i>=0)counts[i]++;}
      const paths=new Map(),rest=cells.reduce((n,c,i)=>n+(c.kind==="rest"?counts[i]:0),0);
      cells.forEach((c,i)=>{if(counts[i] && c.kind!=="rest")paths.set(c.kind+" "+c.path,counts[i]/(dpr*dpr));});
      maps[nodes]={paths,rest:rest/(dpr*dpr),cells:cells.length};
    }
    const summary={};
    for(const nodes of [4000,2400,1200]){
      const map=maps[nodes], buckets={};
      for(const minArea of [1,16,64,256,1024]){
        const base=[...maps[4000].paths].filter(([,a])=>a>=minArea);
        const kept=base.filter(([k])=>map.paths.has(k)), sum=l=>l.reduce((t,[,a])=>t+a,0);
        buckets[minArea]={base:base.length,kept:kept.length,baselineArea:sum(base),retainedBaselineArea:sum(kept)};
      }
      summary[nodes]={buckets,cells:map.cells,restArea:map.rest,visiblePaths:map.paths.size,largestLost:[...maps[4000].paths].filter(([k])=>!map.paths.has(k)).sort((a,b)=>b[1]-a[1]).slice(0,8)};
    }
    measures[metric+"-"+includeIgnored]=summary;
  }
  return {box,dpr,measures};
})()
