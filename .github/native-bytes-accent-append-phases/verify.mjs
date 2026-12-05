import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';import {execFileSync} from 'node:child_process';import {createHash} from 'node:crypto';
const root=process.cwd(),manifest=JSON.parse(fs.readFileSync(new URL('./manifest.json',import.meta.url)));
const command=args=>execFileSync('git',args,{encoding:'utf8'}).trim();
assert.equal(command(['rev-parse','HEAD']),process.env.GITHUB_SHA);assert.equal(command(['rev-parse','HEAD^']),manifest.base);assert.equal(command(['rev-parse','HEAD^^{tree}']),manifest.base_tree);
assert.equal(command(['status','--porcelain','--untracked-files=no']),'');
assert.deepEqual(command(['diff-tree','--no-commit-id','--name-only','-r','HEAD']).split('\n').sort(),[...Object.keys(manifest.files),'.github/native-bytes-accent-append-phases/manifest.json'].sort());
for(const[p,h]of Object.entries(manifest.files))assert.equal(createHash('sha256').update(fs.readFileSync(path.join(root,p))).digest('hex'),h,p);
console.log('Exact diagnostic branch, source pins and manifest verified.');
