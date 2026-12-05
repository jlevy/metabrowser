import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {admit} from './admission.mjs';
const out=path.join(process.cwd(),'native-chrome-find-evidence');fs.mkdirSync(out,{recursive:true});
for(const name of ['manifest.json','PROTOCOL.md','reuse.json','ui-source-pins.json','approved-host.json'])fs.copyFileSync(new URL(name,import.meta.url),path.join(out,name));
const pin=path.join(process.env.RUNNER_TEMP,'native-chrome-pin/evidence');if(fs.existsSync(pin))fs.cpSync(pin,path.join(out,'chrome-pin'),{recursive:true,errorOnExist:true,force:false});
const summary={schema:'chrome-native-find-summary/v1',diagnostic_only:true,run_id:process.env.GITHUB_RUN_ID,run_attempt:process.env.GITHUB_RUN_ATTEMPT,workflow_sha:process.env.GITHUB_SHA,status:'incomplete',stock_screen:'unchanged; no qualification'};
try{Object.assign(summary,admit(out));}catch(error){
 summary.status='refused';summary.reason=String(error.stack??error);
 for(const name of ['ax-preflight.json','native-ui.json'])if(fs.existsSync(path.join(out,name))){const r=JSON.parse(fs.readFileSync(path.join(out,name)));if(r.status==='inability'){summary.status='inability';summary.inability=r.reason;}}
}
if(fs.existsSync(path.join(out,'summary.json')))fs.copyFileSync(path.join(out,'summary.json'),path.join(out,'runner-summary.json'));
fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(summary,null,2)+'\n');
const walk=d=>fs.readdirSync(d,{withFileTypes:true}).flatMap(e=>{const p=path.join(d,e.name);if(e.isSymbolicLink())throw Error('evidence symlink');return e.isDirectory()?walk(p):[p];});
fs.writeFileSync(path.join(out,'SHA256SUMS'),walk(out).filter(p=>path.basename(p)!=='SHA256SUMS').sort().map(p=>`${createHash('sha256').update(fs.readFileSync(p)).digest('hex')}  ${path.relative(out,p)}`).join('\n')+'\n');
console.log(JSON.stringify(summary));if(summary.status!=='chrome_small_fixture_native_find_verified')process.exitCode=2;
