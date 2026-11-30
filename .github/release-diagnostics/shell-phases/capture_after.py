"""Retrieve in-memory phase evidence only after an unchanged browser capture closes."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import urlopen

parser=argparse.ArgumentParser()
parser.add_argument('--origin',required=True)
parser.add_argument('--run',required=True)
parser.add_argument('--expected-version',required=True)
parser.add_argument('--probe-sha256',required=True)
parser.add_argument('--output',type=Path,required=True)
parser.add_argument('--capture-complete',action='store_true',required=True)
a=parser.parse_args()
origin=urlparse(a.origin)
if origin.scheme!='http' or origin.hostname not in {'127.0.0.1','localhost','::1'} or origin.path not in {'','/'}:
    parser.error('Only an isolated loopback server origin is accepted')
if re.fullmatch('[0-9a-f]{32}',a.run) is None:
    parser.error('A valid measurement_run_id is required')
with urlopen(a.origin.rstrip('/')+'/__metab_ttfb_diagnostic__?run='+a.run,timeout=10) as response:
    raw=response.read()
payload=json.loads(raw)
# Always preserve the returned diagnostic, even if its evidence checks fail.
with a.output.open('xb') as output:output.write(raw+b'\n')
assert payload['instrumented_execution'] is True
assert payload['identity']['version']==a.expected_version
assert payload['identity']['probe_sha256']==a.probe_sha256
assert len(payload['records'])==1
row=payload['records'][0]
assert row['measurement_run_id']==a.run and not row['overflow'] and row['failure'] is None
header=row['header_boundary']
assert header['boundary_kind']=='response_header' and header['srv_ms'] is not None
assert {w['kind'] for w in row['worker_spans']} >= {'metadata','inventory'}
for worker in row['worker_spans']:
    assert worker['failure'] is None
    assert worker['dispatch_ns']<=worker['entry_ns']<=worker['exit_ns']<=worker['resumed_ns']<=header['at_ns']
for stage in row['async_stages']:
    assert stage['failure'] is None and stage['enter_ns']<=stage['exit_ns']<=header['at_ns']
assert row['encode_spans']
print(json.dumps({'diagnostic_only':True,'saved':str(a.output),'measurement_run_id':a.run,'srv_ms':header['srv_ms']}))
