#!/usr/bin/env python3
"""Small protocol peer for testing editor ownership without libmpv."""
import json
import os
import sys
import time

log = open(os.environ['MEDIA_TEST_LOG'], 'a', buffering=1)


def read():
    request = json.loads(sys.stdin.readline())
    assert request['v'] == 1
    log.write(json.dumps(dict(request, pid=os.getpid())) + '\n')
    return request


mode = os.path.basename(read()['path'])
if mode == 'crash':
    sys.exit(7)
if mode == 'incompatible':
    print('{"v":9,"event":"ready"}', flush=True)
    time.sleep(5)
if mode == 'oversized':
    print('x'*196705, flush=True)
    time.sleep(5)

sys.stdout.write('{"v":1,"event":')
sys.stdout.flush()
time.sleep(.025)
print('"ready","generation":1,"timeline":true,"duration":10}\n{"v":1,"event":"state"}\nF 1 1\t\x1b[Hinitial', flush=True)
seq = 1
generation = 1
pending = False
while True:
    cmd = read()
    op = cmd['op']
    if op == 'stop':
        if mode == 'hang':
            time.sleep(10)
        break
    if op in ('step', 'resize'):
        seq += 1
        # The last frame of the old generation arrives after the request.
        print(f'F {generation} {seq}\t\x1b[Hstale\nF {generation} {seq}\t\x1b[Hstale', flush=True)
        generation = cmd['generation']
        pending = True
    elif op == 'credit' and pending:
        assert cmd['seq'] == seq and cmd['generation'] < generation
        pending = False
        seq += 1
        print(f'F {generation} {seq}\t\x1b[Hfresh-{generation}', flush=True)
