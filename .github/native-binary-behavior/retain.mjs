import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
const out=path.join(process.cwd(),'native-binary-behavior-evidence');fs.mkdirSync(out,{recursive:true});
for(const name of ['manifest.json','PROTOCOL.md','provenance.json'])fs.copyFileSync(new URL(name,import.meta.url),path.join(out,name));
if(!fs.existsSync(path.join(out,'summary.json')))fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({schema:'native-binary-behavior-pilot/v1',status:'incomplete',diagnostic_only:true,reason:'host setup did not produce a pilot summary',chrome_find:'not_verified'})+'\n');
const names=fs.readdirSync(out).filter(x=>x!=='SHA256SUMS').sort();
fs.writeFileSync(path.join(out,'SHA256SUMS'),names.map(name=>`${createHash('sha256').update(fs.readFileSync(path.join(out,name))).digest('hex')}  ${name}`).join('\n')+'\n');
