// Called after the stock opening frame, before remaining appends, and again
// after stock scrolling. Never derive provenance from a guessed unstamped URL.
globalThis.__binaryModuleProof=()=>{
 const fail=message=>{throw Error('Bytes module provenance: '+message);};
 if(typeof globalThis.__binaryExecutedModuleUrl!=='function')fail('executing module accessor missing');
 const actual=globalThis.__binaryExecutedModuleUrl(),expected=globalThis.__binaryExpectedModulePath;
 if(typeof actual!=='string'||typeof expected!=='string'||!/^\/plugin-static\/binary\/@[a-f0-9]{16}\/bytes-view\.js$/.test(expected))fail('invalid module identity');
 const url=new URL(actual);
 if(url.origin!==location.origin||url.pathname!==expected||url.search||url.hash||url.username||url.password)fail('executing URL differs from the installed production stamp');
 return {schema:'executing-bytes-module/v1',url:url.href,expected_path:expected,source:'import.meta.url',document_clock:globalThis.__binaryLayoutClock.snapshot(),page_time_origin:globalThis.__binaryLayoutClock.origin,checked_at_ms:performance.now()};
};
