import fs from 'node:fs';import path from 'node:path';import {createHash} from 'node:crypto';
const root=process.env.GITHUB_WORKSPACE,dir=path.join(root,'native-binary-cross-engine-evidence'),protocol=path.join(root,'.github/native-binary-cross-engine');
fs.mkdirSync(dir,{recursive:true});
for(const name of ['manifest.json','config.json','schedule.json','PROTOCOL.md','prior-run.json'])fs.copyFileSync(path.join(protocol,name),path.join(dir,name));
for(const name of ['product-pins.json','approved-host.json'])fs.copyFileSync(path.join(protocol,'../native-final',name),path.join(dir,name));
if(!fs.existsSync(path.join(dir,'campaign/campaign.json'))){
 const schedule=JSON.parse(fs.readFileSync(path.join(protocol,'schedule.json')));
 fs.writeFileSync(path.join(dir,'setup-refusal.json'),JSON.stringify({diagnostic_only:true,status:'no_campaign_receipt',shard_id:process.env.BINARY_FIXTURE,units:schedule.shards.find(s=>s.id===process.env.BINARY_FIXTURE)?.units??[],reason:'Setup or campaign did not retain its initial checkpoint; all planned slots remain unobserved.'},null,2)+'\n');
}
const walk=d=>fs.readdirSync(d,{withFileTypes:true}).flatMap(e=>['corpus','scratch'].includes(e.name)?[]:e.isDirectory()?walk(path.join(d,e.name)):[path.join(d,e.name)]);
const lines=walk(dir).filter(p=>path.basename(p)!=='SHA256SUMS').sort().map(p=>`${createHash('sha256').update(fs.readFileSync(p)).digest('hex')}  ${path.relative(dir,p)}`);
fs.writeFileSync(path.join(dir,'SHA256SUMS'),lines.join('\n')+'\n');
