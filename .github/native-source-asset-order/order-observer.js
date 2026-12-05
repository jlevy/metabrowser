// Hosted diagnostic only. Allocation and clocks are common to both arms.
(() => {
  const config=globalThis.__mbTaskConfig;
  if(config?.condition!=="app"||!["baseline","bypass"].includes(config.arm))throw Error("unknown asset-order arm");
  const names={"view-composition":"view-composition","sdk-views":"plugin-sdk-views","view-header":"view-header"};
  const cap=128,insertions=[],events=[],configured=new WeakMap();
  let overflow=0,closed=false;
  const canonical=src=>new URL(src,location.href).href;
  function target(src){
    for(const [bundle,name] of Object.entries(names)){
      const entries=globalThis.METABROWSER_ASSET_BUNDLES?.[bundle];
      if(!Array.isArray(entries)||entries.length!==1||typeof entries[0].src!=="string")throw Error("target bundle is not one classic script: "+bundle);
      const url=new URL(entries[0].src,location.href);
      if(url.origin!==location.origin||url.pathname!==`/static/${name}.js`||url.hash)throw Error("target asset URL changed");
      if(canonical(src)===url.href)return {bundle,name};
    }
    return null;
  }
  globalThis.__mbAssetOrderConfigure=(script,entry)=>{
    if(closed)return;
    const selected=target(entry.src);
    if(selected&&config.arm==="bypass")script.async=true;
    configured.set(script,selected);
  };
  globalThis.__mbAssetOrderInsert=script=>{
    if(closed)return;
    const at=performance.now();
    if(insertions.length>=cap){overflow++;return;}
    insertions.push({sequence:insertions.length,url:canonical(script.src),at_ms:at,async:script.async,
      target:configured.get(script)?.name??null,bundle:configured.get(script)?.bundle??null});
  };
  globalThis.__mbAssetOrderLoad=(src,edge)=>{
    if(closed)return;
    const at=performance.now();
    if(events.length>=cap*2){overflow++;return;}
    events.push({sequence:events.length,url:canonical(src),edge,at_ms:at});
  };
  globalThis.__mbAssetOrderFinish=()=>{
    closed=true;
    const resources=performance.getEntriesByType("resource"),urls=new Set(insertions.map(x=>x.url));
    const matches=resources.filter(e=>urls.has(e.name));
    return {schema:"native-source-asset-order-receipt/v1",arm:config.arm,slot:config.slot,time_origin_ms:performance.timeOrigin,
      insertions,events,overflow,resource_count:matches.length,resources:matches.slice(0,256).map(e=>({url:e.name,initiator_type:e.initiatorType,
        start_ms:e.startTime,response_start_ms:e.responseStart,response_end_ms:e.responseEnd,encoded_bytes:e.encodedBodySize,decoded_bytes:e.decodedBodySize})),
      ready:{composition:typeof globalThis.MetabrowserViewComposition?.createLifecycle==="function",header:typeof globalThis.MetabrowserViewHeader?.create==="function",
        anchors:typeof globalThis.MetabrowserSourceLineAnchors?.mount==="function",source:typeof globalThis.metabrowser?.renderSourceView==="function"}};
  };
})();
