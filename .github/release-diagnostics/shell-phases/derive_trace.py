"""Derive non-additive phase intervals; never reinterpret them as a release gate."""
import json
import sys
from pathlib import Path

payload=json.loads(Path(sys.argv[1]).read_text())
rows=payload.get('records',payload.get('synthetic_traces',[]))
ms=lambda value:value/1_000_000
out=[]
for row in rows:
    h=row['header_boundary']
    if row['overflow'] or row['failure'] or h['boundary_kind']!='response_header':
        raise SystemExit('Refusing incomplete, failed or overflowed diagnostic')
    workers=[]
    for w in row['worker_spans']:
        if w['failure'] or not (w['dispatch_ns']<=w['entry_ns']<=w['exit_ns']<=w['resumed_ns']<=h['at_ns']):
            raise SystemExit('Refusing incomplete or inconsistent worker boundaries')
        workers.append({'kind':w['kind'],
                        'dispatch_to_worker_ms':ms(w['entry_ns']-w['dispatch_ns']),
                        'worker_wall_ms':ms(w['exit_ns']-w['entry_ns']),
                        'worker_cpu_ms':ms(w['worker_cpu_ns']),
                        'worker_wall_minus_cpu_ms':ms(w['exit_ns']-w['entry_ns']-w['worker_cpu_ns']),
                        'worker_exit_to_await_resume_ms':ms(w['resumed_ns']-w['exit_ns'])})
    out.append({'measurement_run_id':row['measurement_run_id'],'srv_ms':h['srv_ms'],
                'existing_encode_ms':h['existing_phase_ms'].get('encode'),
                'wrapper_to_header_ms':ms(h['at_ns']-row['middleware_wrapper_enter_ns']),
                'request_task_cpu_ms':ms(row['request_event_loop_cpu_ns']),
                'request_active_segment_wall_ms':ms(row['request_active_segment_wall_ns']),
                'workers':workers,
                'async_stages_ms':[{'name':s['name'],'wall_ms':ms(s['exit_ns']-s['enter_ns'])} for s in row['async_stages']],
                'gzip_wall_ms':sum(ms(s['exit_ns']-s['enter_ns']) for s in row['encode_spans']),
                'gzip_cpu_ms':sum(ms(s['cpu_ns']) for s in row['encode_spans'])})
print(json.dumps({'diagnostic_only':True,'synthetic_only':payload.get('synthetic_only',False),
                  'intervals_overlap_do_not_sum':True,'rows':out},indent=2))
