import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import overlay from './overlays.cjs';
const relative='metabrowser/builtin_plugins/binary/bytes-view.js';
export function verifyInstalled(pristine,receipt){
 const base=fs.realpathSync(pristine.location);assert.equal(receipt.site_packages,base);
 assert.equal(receipt.resource,relative);assert.equal(receipt.original_sha256,pristine.files[relative]);
 const inventory=dir=>fs.readdirSync(path.join(base,dir),{withFileTypes:true}).flatMap(entry=>{
  const name=path.posix.join(dir,entry.name);
  if(entry.isDirectory())return entry.name==='__pycache__'?[]:inventory(name);
  assert(entry.isFile(),'unexpected installed package entry: '+name);return[name];
 });
 assert.deepEqual(inventory('metabrowser').sort(),Object.keys(pristine.files).sort(),'installed package inventory changed');
 let checked=0;
 for(const [name,digest]of Object.entries(pristine.files)){
  const file=fs.realpathSync(path.join(base,name));assert(file.startsWith(base+path.sep),name);
  assert.equal(overlay.sha256(fs.readFileSync(file)),name===relative?receipt.overlay_sha256:digest,name);checked++;
 }
 assert(checked>1);return checked;
}
export function installOverlay(pristine,environment,candidate,outputs){
 const base=fs.realpathSync(pristine.location),env=fs.realpathSync(environment);assert(base.startsWith(env+path.sep));
 const original=pristine.files[relative];assert.equal(original,overlay.config.source_sha256['src/'+relative]);
 for(const[name,digest]of Object.entries(pristine.files))assert.equal(overlay.sha256(fs.readFileSync(path.join(base,name))),digest,name);
 const modified=outputs['src/'+relative];assert.equal(typeof modified,'string');
 assert.equal(modified.replace('const LINES_PER_BLOCK = globalThis.__binaryBlockLines;','const LINES_PER_BLOCK = 128;'),fs.readFileSync(path.join(candidate,'src/'+relative),'utf8'));
 const receipt={schema:1,diagnostic_only:true,wheel_sha256:overlay.config.product.wheel_sha256,cli_commit:overlay.config.cli_commit,
  resource:relative,site_packages:base,original_sha256:original,overlay_sha256:overlay.sha256(modified),all_other_package_files_unchanged:true};
 fs.writeFileSync(path.join(base,relative),modified);receipt.checked_package_files=verifyInstalled(pristine,receipt);return receipt;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href){
 const [candidate,environment,pristinePath,output]=process.argv.slice(2);assert(candidate&&environment&&pristinePath&&output);assert(!fs.existsSync(output));
 const pristine=JSON.parse(fs.readFileSync(pristinePath));const outputs=overlay.overlays(p=>fs.readFileSync(path.join(candidate,p)));
 const receipt=installOverlay(pristine,environment,candidate,outputs);fs.writeFileSync(output,JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
}
