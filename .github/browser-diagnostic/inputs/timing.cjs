"use strict";
const fs = require("node:fs");
const CAP = 4096;
async function start(session) {
  const state = {events: [], seen: 0};
  for (const method of ["Network.requestWillBeSent", "Network.responseReceived", "Network.loadingFinished", "Network.loadingFailed"]) {
    session.on(method, params => {
      state.seen++;
      if (state.events.length < CAP) {
        const {request, response} = params;
        const timingFields = ["requestTime", "proxyStart", "proxyEnd", "dnsStart", "dnsEnd", "connectStart", "connectEnd", "sslStart", "sslEnd", "workerStart", "workerReady", "workerFetchStart", "workerRespondWithSettled", "sendStart", "sendEnd", "receiveHeadersStart", "receiveHeadersEnd"];
        state.events.push({method, requestId:params.requestId, loaderId:params.loaderId,
          timestamp:params.timestamp, wallTime:params.wallTime, type:params.type,
          encodedDataLength:params.encodedDataLength, errorText:params.errorText,
          canceled:params.canceled, initiatorType:params.initiator?.type,
          request: request && {url: request.url, method: request.method},
          response: response && {url: response.url, status: response.status,
            timing:response.timing && Object.fromEntries(timingFields.filter(key=>Number.isFinite(response.timing[key])).map(key=>[key,response.timing[key]])),
            protocol: response.protocol, fromDiskCache: response.fromDiskCache,
            headers: Object.fromEntries(Object.entries(response.headers).filter(([name]) => ["x-mb-diagnostic-request", "server-timing", "content-encoding"].includes(name.toLowerCase())))}});
      }
    });
  }
  await session.send("Network.enable");
  return state;
}
async function finish(session, options, state) {
  if (!session || !state) return;
  const result = await session.send("Runtime.evaluate", {returnByValue: true, timeout: 1000,
    expression: `(() => {const all=performance.getEntriesByType("resource");const copy=e=>({...e.toJSON(),serverTiming:Array.from(e.serverTiming||[],s=>({name:s.name,duration:s.duration,description:s.description}))});return {timeOrigin:performance.timeOrigin,now:performance.now(),navigation:performance.getEntriesByType("navigation").map(copy),resources:all.slice(0,2048).map(copy),resources_dropped:Math.max(0,all.length-2048),visibility:document.visibilityState};})()`});
  fs.writeFileSync(options.output + ".network.json", JSON.stringify({schema:"browser-hypotheses-network/v1", cap:CAP, dropped:state.seen-state.events.length, events:state.events, page:result.result?.value, exception:result.exceptionDetails},null,2)+"\n",{flag:"wx"});
}
module.exports={start,finish};
