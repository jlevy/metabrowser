import assert from 'node:assert/strict';
import fs from 'node:fs';
const config=JSON.parse(fs.readFileSync(new URL('./config.json',import.meta.url)));
// These are consistency receipts, not artifact authentication. The collector
// independently verifies each archive ID/digest against this same hosted run.
export function hostedIdentity(record){
 const {run_id,run_attempt,workflow_sha,repository,workflow_ref}=record??{};
 assert(typeof run_id==='string'&&/^[1-9][0-9]*$/.test(run_id),'hosted run ID');
 assert(typeof run_attempt==='string'&&/^[1-9][0-9]*$/.test(run_attempt),'hosted attempt');
 assert(typeof workflow_sha==='string'&&/^[a-f0-9]{40}$/.test(workflow_sha),'workflow head');
 assert.equal(repository,'jlevy/metabrowser');
 assert.equal(workflow_ref,`${repository}/.github/workflows/cli-0170-native-binary-cross-engine.yml@refs/heads/${config.branch}`);
 return {run_id,run_attempt,workflow_sha,repository,workflow_ref};
}
export function requireCommonHostedRun(records){
 assert.equal(records.length,3,'exact artifact trio required');
 const identities=records.map(hostedIdentity);
 for(const identity of identities.slice(1))assert.deepEqual(identity,identities[0],'archive trio must share exact run, attempt and workflow head');
 return identities[0];
}
