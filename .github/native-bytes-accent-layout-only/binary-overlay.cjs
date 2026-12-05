const assert=require('node:assert/strict');
const original='const LINES_PER_BLOCK = 128;';
// Common diagnostic provenance, read after the opening frame and after all
// stock timings. Only the injected block count differs between A and B.
const observed='const LINES_PER_BLOCK = globalThis.__binaryBlockLines;\nglobalThis.__binaryExecutedModuleUrl = () => import.meta.url;';
exports.binaryOverlay=source=>{assert.equal(source.split(original).length,2);return source.replace(original,observed);};
exports.restoreBytes=source=>{assert.equal(source.split(observed).length,2);return source.replace(observed,original);};
