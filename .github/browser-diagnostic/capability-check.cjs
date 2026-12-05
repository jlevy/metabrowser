"use strict";
const fs=require("node:fs");
const [stem]=process.argv.slice(2);
if(!stem)throw new Error("Usage: node capability-check.cjs STEM (without .json)");
const replay=JSON.parse(fs.readFileSync(stem+".receipts.json"));
const browser=JSON.parse(fs.readFileSync(stem+".json.browser.json"));
if (process.env.EXPECTED_CHROME_REVISION && browser.revision !== process.env.EXPECTED_CHROME_REVISION) {
  throw new Error("Chrome revision differs from the authenticated preflight receipt");
}
const events=replay.gestures.flatMap(g=>g.events);
if(replay.population!==12 || browser.product!=="Chrome/158.0.8127.88" || !events.every(e=>e.processing_verified && ["presentation-feedback","fallback"].includes(e.endpoint)) || !events.some(e=>e.endpoint==="presentation-feedback") || !events.some(e=>e.exact_ms<16 && !e.observer_selected))throw new Error("Native endpoint capability is insufficient; preserve evidence and stop before campaign");
fs.writeFileSync(stem+".capability.json",JSON.stringify({schema:"native-endpoint-capability/v1",status:"passed",browser,nonce:replay.nonce,all_input_receipts:12,below_threshold_native_events:events.filter(e=>e.exact_ms<16&&!e.observer_selected).length},null,2)+"\n",{flag:"wx"});
process.stdout.write(browser.revision+"\n");
