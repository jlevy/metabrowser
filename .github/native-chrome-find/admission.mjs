import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {validateRecord} from './validate.mjs';
export function admit(out){
 const read=name=>JSON.parse(fs.readFileSync(path.join(out,name)));
 return admitWith(read);
}
export function admitWith(read){
 const host=read('host-finalization.json');assert.deepEqual(host,{exit_code:0,snapshot_ready:true,end_code:0,detach_code:0},'host finalization failed');
 assert.deepEqual(read('cleanup.json'),{complete:true},'owned process cleanup failed');
 const approved=JSON.parse(fs.readFileSync(new URL('./approved-host.json',import.meta.url)));
 const start=read('chrome-pin/start-files.json'),end=read('chrome-pin/end-files.json');
 assert.deepEqual(start,end,'immutable snapshot changed');assert.equal(start.verification.strict,true);assert.deepEqual(start.content,approved.chrome);
 for(const phase of ['start','end'])assert.deepEqual(read(`chrome-pin/${phase}-runtime.json`),approved.runtime);
 const eligibility=read('ax-preflight.json');assert.equal(eligibility.status,'eligible');assert.equal(eligibility.trusted,true);assert.equal(eligibility.prompt_requested,false);assert.equal(eligibility.tcc_changed,false);
 const display=read('display-admission.json');assert.equal(display.width,1600);assert.equal(display.height,1200);assert.equal(display.scale,1);assert.equal(display.refreshHz,60);assert(display.visibleWidth>=1200&&display.visibleHeight>=842);
 const record=read('chrome-record.json'),identity=read('fixture-identity.json');
 assert.equal(start.fileStamps.length,6);assert.equal(record.process_mapping.files.length,2);
 assert.deepEqual(record.process_mapping.files.map(f=>f.stamp),[start.fileStamps[1],start.fileStamps[3]],'measured process mapped different file identities');
 const origin=new URL(identity.url);assert.equal(origin.protocol,'http:');assert.equal(origin.hostname,'127.0.0.1');assert.match(origin.port,/^\d+$/);assert.equal(origin.pathname,'/fixture.html');assert.equal(origin.search,'');assert.equal(origin.hash,'');
 assert(record.executable.endsWith('/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome'));
 const requests=read('server-requests.json'),expected=['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)];
 assert.deepEqual(requests.filter(x=>x.status===200).map(x=>x.url).sort(),expected.slice().sort());assert(requests.every(x=>x.method==='GET'&&(x.status===200||x.url==='/favicon.ico')));
 assert.deepEqual(requests.filter(x=>x.url.startsWith('/clock-payload.txt')).map(x=>x.url),expected.slice(3));
 const manifest=read('manifest.json');
 for(const request of requests.filter(x=>x.status===200)){
  const name=new URL(request.url,identity.url).pathname.slice(1),expectedFile=identity.files[name];
  assert.equal(request.sha256,manifest.files[`.github/native-chrome-find/${name}`]);assert.equal(request.sha256,expectedFile.sha256);assert.equal(request.bytes,expectedFile.bytes);
 }
 const ui=read('native-ui.json');assert.deepEqual(record.native_ui,ui);assert.deepEqual(read('native-ui-exit.json'),{code:0,signal:null,error:null});
 assert.deepEqual(record.native_zero_ui,read('native-ui-zero.json'));
 return validateRecord(record,identity.url);
}
