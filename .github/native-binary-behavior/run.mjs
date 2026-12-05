import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import {createHash} from 'node:crypto';
import {spawn} from 'node:child_process';
import {validateBehavior,validateEligibility} from './validate.mjs';
const here=path.dirname(new URL(import.meta.url).pathname),[driver,out]=process.argv.slice(2);
assert.equal(process.platform,'darwin');for(const [k,v]of Object.entries({GITHUB_ACTIONS:'true',RUNNER_ENVIRONMENT:'github-hosted',RUNNER_OS:'macOS',CI:'true'}))assert.equal(process.env[k],v);
assert(!process.env.GH_TOKEN&&!process.env.GITHUB_TOKEN);assert(driver&&out);fs.mkdirSync(out,{recursive:true});
const hash=x=>createHash('sha256').update(x).digest('hex'),write=(name,x)=>fs.writeFileSync(path.join(out,name),JSON.stringify(x,null,2)+'\n');
const names=['fixture.html','passive-reveal.js','fixture.js','clock-payload.txt'],files=Object.fromEntries(names.map(n=>[n,fs.readFileSync(path.join(here,n))]));
const requests=[],summary={schema:'native-binary-behavior-pilot/v1',diagnostic_only:true,run_id:process.env.GITHUB_RUN_ID,run_attempt:process.env.GITHUB_RUN_ATTEMPT,workflow_sha:process.env.GITHUB_SHA,status:'incomplete',chrome_find:'not_verified'};
let child=null,server=null;
async function execute(args,name){
 return await new Promise((resolve,reject)=>{
  child=spawn(driver,args,{env:process.env,stdio:['ignore','pipe','pipe']});
  let stdout='',stderr='',failure=null;
  const timer=setTimeout(()=>{failure=Error('driver timeout');child?.kill('SIGKILL');},70000);
  child.stdout.on('data',chunk=>{stdout+=chunk;if(stdout.length>2000000){failure=Error('bounded stdout exceeded');child?.kill('SIGKILL');}});
  child.stderr.on('data',chunk=>{stderr=(stderr+chunk).slice(-200000);});
  child.on('error',error=>{failure=error;});
  child.on('close',(code,signal)=>{clearTimeout(timer);child=null;fs.writeFileSync(path.join(out,name+'.stdout'),stdout);fs.writeFileSync(path.join(out,name+'.stderr'),stderr);write(name+'-exit.json',{code,signal,error:failure?.message??null});if(failure||code!==0)reject(failure??Error(`driver exit ${code} ${signal}`));else resolve(stdout);});
 });
}
const stop=()=>{child?.kill('SIGKILL');server?.close();};
const interrupted=(signal,code)=>{summary.status='interrupted';summary.error=signal;stop();write('server-requests.json',requests);write('summary.json',summary);process.exit(code);};
process.once('SIGTERM',()=>interrupted('SIGTERM',143));process.once('SIGINT',()=>interrupted('SIGINT',130));
try{
 const eligibility=JSON.parse((await execute(['ax-preflight'],'chrome-eligibility')).trim());validateEligibility(eligibility);write('chrome-eligibility.json',eligibility);
 server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://127.0.0.1'),name=url.pathname.slice(1);const allowed=Object.hasOwn(files,name)&&(name==='clock-payload.txt'?/^\?sample=(?:[0-9]|10|11)$/.test(url.search):url.search==='');
  const bytes=allowed?files[name]:Buffer.from('not found');const status=allowed?200:404;
  if(requests.length>=40){res.writeHead(429);res.end();return;}
  requests.push({url:req.url,method:req.method,status,bytes:bytes.length,sha256:hash(bytes)});
  res.writeHead(status,{'content-type':name.endsWith('.js')?'application/javascript; charset=utf-8':name.endsWith('.html')?'text/html; charset=utf-8':'text/plain; charset=utf-8','cache-control':'no-store','content-length':bytes.length,'content-security-policy':"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"});res.end(bytes);
 });
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
 const url=`http://127.0.0.1:${server.address().port}/fixture.html`;write('fixture-identity.json',{url,files:Object.fromEntries(names.map(n=>[n,{bytes:files[n].length,sha256:hash(files[n])}]))});
 await execute([url,path.join(here,'clock.js'),path.join(out,'webkit-record.json')],'webkit');
 const record=JSON.parse(fs.readFileSync(path.join(out,'webkit-record.json')));Object.assign(summary,validateBehavior(record,url));
 const expected=['/fixture.html','/passive-reveal.js','/fixture.js',...Array.from({length:12},(_,i)=>`/clock-payload.txt?sample=${i}`)];
 assert.deepEqual(requests.filter(x=>x.status===200).map(x=>x.url).sort(),expected.slice().sort());assert(requests.every(x=>x.method==='GET'&&(x.status===200||x.url==='/favicon.ico')));
 assert.deepEqual(requests.filter(x=>x.url.startsWith('/clock-payload.txt')).map(x=>x.url),expected.slice(3));
}catch(error){summary.status='refused';summary.error=String(error.stack??error);process.exitCode=2;}
finally{stop();if(server)await new Promise(resolve=>server.close(resolve));write('server-requests.json',requests);write('summary.json',summary);}
