import assert from 'node:assert/strict';
import fs from 'node:fs';
const sources=['clock.js','append-phases.js','module-proof.js','semantics.js','postcheck.js'].map(n=>fs.readFileSync(new URL('./'+n,import.meta.url),'utf8')).join('\n');
const probe=fs.readFileSync(new URL('./stock-probe.js',import.meta.url),'utf8');
export function assemble(arm,modulePath){
 assert(['A','B'].includes(arm));assert.match(modulePath,/^\/plugin-static\/binary\/@[a-f0-9]{16}\/bytes-view\.js$/);
 return `globalThis.__binaryExpectedModulePath=${JSON.stringify(modulePath)};globalThis.__binaryFixtureBytes=8388608;globalThis.__binaryBlockLines=128;globalThis.__binaryAppendPhaseEnabled=${arm==='B'};globalThis.__binaryBlockArm=${JSON.stringify(arm)};\nglobalThis.__webkitGateConfig=${JSON.stringify({case:'binary',timeoutMs:120000})};\n${sources}\n${probe}`;
}
