#!/bin/bash
# Same checks as tests/smoke.sh step 4, against any daemon reachable over HTTP (PC sim or a board).
# Usage: DP_HOST=<ip> [DP_PORT=8080] bash tests/board_smoke.sh <package.wpk> [seconds]
# Output: one JSON line (machine-readable, consumed by tests/perf_gate.py) after human lines.
set -euo pipefail
WPK=$1; SECS=${2:-10}; H=${DP_HOST:-localhost}; P=${DP_PORT:-8080}; URL=http://$H:$P
NAME=$(basename "$WPK"); ID=${NAME%.wpk}
echo "target $URL  package $NAME"
H0=$(curl -sf $URL/api/health); echo "health: $(echo "$H0" | python3 -c 'import json,sys;h=json.load(sys.stdin);print(h["version"],h["target"],h["backend"],"ok" if h["ok"] else "NOT OK")')"
curl -sf --data-binary @"$WPK" "$URL/api/upload?name=$NAME" >/dev/null && echo "install: ok"
curl -sf -X POST "$URL/api/models/$ID/start" >/dev/null && echo "start: ok"
sleep 2
EV=$(timeout "$SECS" curl -sN "$URL/events" | grep "\"model\": \"$ID\"" || true)
curl -sf -X POST "$URL/api/models/$ID/stop" >/dev/null
python3 - "$ID" "$SECS" <<PY
import json, sys, statistics as st
lines = """$EV""".strip().splitlines()
evs = [json.loads(l[6:]) for l in lines if l.startswith('data: ')]
ms = [e['infer_ms'] for e in evs]; nobj = [len(e['objects']) for e in evs]
r = {'id': sys.argv[1], 'events': len(evs), 'fps': round(len(evs) / float(sys.argv[2]), 2),
     'infer_ms_p50': round(st.median(ms), 1) if ms else None, 'infer_ms_p95': round(sorted(ms)[int(len(ms) * .95) - 1], 1) if len(ms) >= 2 else None,
     'objects_per_frame': round(sum(nobj) / len(nobj), 2) if nobj else None, 'health': json.loads('''$H0''')['ok']}
print(f"events {r['events']} in {sys.argv[2]}s = {r['fps']} fps, infer p50 {r['infer_ms_p50']} ms p95 {r['infer_ms_p95']} ms, {r['objects_per_frame']} obj/frame")
print('RESULT ' + json.dumps(r))
PY
