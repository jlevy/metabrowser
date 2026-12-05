import assert from 'node:assert/strict';
const finite=x=>assert(Number.isFinite(x)&&x>=0,'finite nonnegative page clock');
export function validateClock(row,identity,url){
 assert.equal(row.token,identity.token,'document token changed');
 assert.match(row.token,/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
 assert.equal(row.sampled_time_origin,identity.sampled_time_origin,'sampled origin changed');
 assert(Number.isFinite(row.sampled_time_origin)&&row.sampled_time_origin>0);
 assert(Number.isFinite(row.fresh_time_origin)&&row.fresh_time_origin>0);
 assert.equal(row.injected_at_ms,identity.injected_at_ms);finite(row.injected_at_ms);finite(row.at_ms);assert(row.at_ms>=row.injected_at_ms);
 assert.equal(row.page_url,url);assert.equal(row.same_document,true);assert.equal(row.same_performance,true);
 assert.equal(row.visibility,'visible');assert.deepEqual(row.exits,[]);
 assert.deepEqual(row.marker,identity.marker);assert.equal(row.marker.length,1);assert.equal(row.marker[0].name,`behavior-document-${row.token}`);
 finite(row.marker[0].start_ms);assert(row.marker[0].start_ms>=row.injected_at_ms&&row.marker[0].start_ms<=row.at_ms);
 assert.deepEqual(row.navigation,[{name:url,start_ms:0,type:'navigate'}]);
}
