"use strict";
const fs=require("node:fs"),path=require("node:path"),cp=require("node:child_process"),assert=require("node:assert/strict"),crypto=require("node:crypto");
const manifest=require("./manifest.json"),root=path.resolve(__dirname,"../..");
const hash=x=>crypto.createHash("sha256").update(x).digest("hex");
function verify(hosted=true){
  for(const [name,expected] of Object.entries(manifest.files))assert.equal(hash(fs.readFileSync(path.join(root,name))),expected,name);
  assert.equal(manifest.base,"64f7afb88bd81d5b5eab77ba579d2e2f82ea1dd3");
  assert.equal(manifest.original.original_gate_passed,false);
  if(hosted){
    const git=(...args)=>cp.execFileSync("git",args,{cwd:root,encoding:"utf8"}).trim();
    assert.equal(process.env.GITHUB_ACTIONS,"true");assert.equal(process.env.RUNNER_ENVIRONMENT,"github-hosted");
    assert.equal(git("rev-parse","HEAD"),process.env.GITHUB_SHA);
    assert.equal(git("rev-parse","HEAD^"),"cc0eb44dc3760838165221aeeca1e32ff71e8404");assert.equal(git("rev-parse","HEAD^^{tree}"),"7ac0cd32e45e045ea1851221bdccbfc4b4f69da1");
    assert.equal(git("rev-parse","HEAD~2"),manifest.base);assert.equal(git("rev-parse","HEAD~2^{tree}"),manifest.base_tree);
    assert.deepEqual(git("diff","--name-only","HEAD^","HEAD").split("\n").sort(),manifest.fixture_recovery.changed_paths);
    assert.deepEqual(git("diff","--name-only",manifest.base,"HEAD").split("\n").sort(),[...Object.keys(manifest.files),".github/first-row-clock/manifest.json"].sort());
    assert.equal(git("status","--porcelain","--untracked-files=no"),"");
  }
}
if(require.main===module)verify();
module.exports={verify};
