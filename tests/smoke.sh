#!/bin/bash
# Whole customer flow on this PC: compile(with key, quantize, eval report) -> signed wpk -> daemon with license key -> events.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-$HOME/novatek-npu/.venv/bin/python}
ONNX=${ONNX:-$HOME/novatek-npu/models/yolov8n_384x640.onnx}
CP=${CP:-8091}; DP=${DP:-8081}
T=$(mktemp -d); trap 'kill $(jobs -p) 2>/dev/null; rm -rf $T' EXIT

"$PY" -m wsdk.compile_server --port $CP --calib data/calib --eval data/eval --keys data/keys.example.txt >$T/c.log 2>&1 &
"$PY" -m wsdk.daemon --source data/eval --port $DP --install-dir $T/inst --license-key s-demo-secret-change-me >$T/d.log 2>&1 &
for i in $(seq 1 40); do curl -sf localhost:$CP/ >/dev/null && curl -sf localhost:$DP/api/models >/dev/null && break; sleep 0.5; done

echo "1. compile without key -> 401"
code=$(curl -s -o /dev/null -w '%{http_code}' -F onnx=@$ONNX -F cfg=@examples/yolov8n_coco.cfg -F labels=@examples/coco_labels.txt localhost:$CP/compile); [ "$code" = 401 ] && echo "   ok" || { echo "   FAIL $code"; exit 1; }

echo "2. compile with key, quantize=1 eval=1"
curl -sf -H 'X-Api-Key: k-demo-0001' -F onnx=@$ONNX -F cfg=@examples/yolov8n_coco.cfg -F labels=@examples/coco_labels.txt \
     -F name=SmokeQ -F index=9 -F quantize=1 -F eval=1 -D $T/h localhost:$CP/compile -o $T/pkg.wpk
"$PY" - "$T/pkg.wpk" <<'PYEOF'
import sys, json
from wsdk import pkg
m = pkg.verify(sys.argv[1], key='s-demo-secret-change-me')
r = m['compile']['report']
if r['match_rate'] is None or r['match_rate'] < 0.9: print('   FAIL: quantisation match_rate', r['match_rate'], '< 0.9'); sys.exit(1)
print(f"   signed by {m['signature']['key_id']}, quantized={m['compile']['quantized']}, match_rate={r['match_rate']} mean_iou={r['mean_iou']} ref {r['ref_ms']}ms -> {r['test_ms']}ms")
try:
    pkg.verify(sys.argv[1], key='wrong'); print('   FAIL: wrong key accepted'); sys.exit(1)
except ValueError as e: print('   wrong key rejected:', e)
PYEOF

echo "3. unsigned package is refused by a daemon with a license key"
"$PY" -m wsdk.pack --model $ONNX --cfg examples/yolov8n_coco.cfg --labels examples/coco_labels.txt --name Unsigned --index 8 --out $T >/dev/null
curl -s --data-binary @$T/008_Unsigned_1_640x384.wpk "localhost:$DP/api/upload?name=008_Unsigned_1_640x384.wpk" | grep -q 'not signed' && echo "   ok"

echo "4. signed package installs, starts, emits events"
curl -sf --data-binary @$T/pkg.wpk "localhost:$DP/api/upload?name=009_SmokeQ_1_640x384.wpk" >/dev/null
curl -sf -X POST localhost:$DP/api/models/009_SmokeQ_1_640x384/start >/dev/null
n=$(timeout 4 curl -sN localhost:$DP/events | grep -c '"objects"' || true); [ "$n" -ge 2 ] && echo "   $n events" || { echo "   FAIL"; cat $T/d.log; exit 1; }

echo "4b. memory-card install: good package -> running + OK result, bad file -> FAIL result, same file not installed twice"
mkdir -p $T/sd; SP=$((DP+1))
"$PY" -m wsdk.daemon --source data/eval --port $SP --install-dir $T/inst2 --sd $T/sd >$T/s.log 2>&1 &
for i in $(seq 1 40); do curl -sf localhost:$SP/api/models >/dev/null && break; sleep 0.5; done
cp $T/pkg.wpk $T/sd/009_SmokeQ_1_640x384.wpk; echo garbage > $T/sd/010_Bad_1_640x384.wpk; touch -d '10 seconds ago' $T/sd/*.wpk
for i in $(seq 1 40); do [ -f $T/sd/009_SmokeQ_1_640x384.result.txt ] && [ -f $T/sd/010_Bad_1_640x384.result.txt ] && break; sleep 0.5; done
head -1 $T/sd/009_SmokeQ_1_640x384.result.txt | grep -q OK && head -1 $T/sd/010_Bad_1_640x384.result.txt | grep -q FAIL && echo "   result files ok" || { echo "   FAIL"; cat $T/sd/*.result.txt $T/s.log; exit 1; }
sleep 3; curl -sf localhost:$SP/api/models | grep -q '"state": "running"' && echo "   installed from card and running" || { echo "   FAIL not running"; exit 1; }
curl -sf localhost:$SP/api/health | grep -q '"ok": false' && echo "   health reports the refused file" || { echo "   FAIL health"; exit 1; }
n=$(grep -c . $T/sd/wisecon-results.log); sleep 5; [ "$(grep -c . $T/sd/wisecon-results.log)" = "$n" ] && echo "   not re-installed on rescan" || { echo "   FAIL re-installed"; exit 1; }

echo "4c. LAN discovery finds the daemons (UDP broadcast, no address typed)"
"$PY" -m wsdk.discover | grep -q ":$DP " && "$PY" -m wsdk.discover | grep -q ":$SP " && echo "   found :$DP and :$SP" || { echo "   FAIL"; "$PY" -m wsdk.discover; exit 1; }

echo "4d. terminal tool: local compile, response .ini export + replay, support bundle, first-frame verification on the camera"
"$PY" -m wsdk.compile --onnx $ONNX --labels examples/coco_labels.txt --name Cli --index 41 --calib data/calib --eval data/eval --out $T/cli --install http://localhost:$SP --export-response-file $T/cli/run.ini --export-logs $T/cli > $T/cli.log 2>&1 || { cat $T/cli.log; exit 1; }
grep -q "the camera is processing" $T/cli.log && echo "   installed and verified on the camera" || { echo "   FAIL verify"; cat $T/cli.log; exit 1; }
grep -q "^\[model\]" $T/cli/run.ini && grep -q "name = Cli" $T/cli/run.ini && echo "   response file written" || { echo "   FAIL ini"; exit 1; }
ls $T/cli/support-*.zip >/dev/null && LIST=$(unzip -l $T/cli/support-*.zip) && echo "$LIST" | grep -q environment.json && echo "   support bundle written" || { echo "   FAIL bundle"; exit 1; }
"$PY" -m wsdk.compile --response-file $T/cli/run.ini --print-command | grep -q -- "--name Cli --index 41" && echo "   .ini replays" || { echo "   FAIL replay"; exit 1; }
"$PY" -m wsdk.compile --list-cameras | grep -q ":$SP " && echo "   --list-cameras" || { echo "   FAIL list"; exit 1; }

echo "4e. licence: signed by --license installs on the camera that requires a signature; unsigned is refused with a hint"
printf 'demo s-demo-secret-change-me\n' > $T/lic.txt
"$PY" -m wsdk.compile --onnx $ONNX --labels examples/coco_labels.txt --name Lic --index 42 --no-quantize --no-eval --out $T/lic --license $T/lic.txt --install http://localhost:$DP > $T/lic.log 2>&1 && grep -q "the camera is processing" $T/lic.log && echo "   signed package accepted by the licensed camera" || { echo "   FAIL signed"; cat $T/lic.log; exit 1; }
WSDK_LICENSE=/nonexistent "$PY" -m wsdk.compile --onnx $ONNX --labels examples/coco_labels.txt --name Unl --index 43 --no-quantize --no-eval --out $T/unl --install http://localhost:$DP > $T/unl.log 2>&1 || true; grep -q "signed packages only" $T/unl.log && echo "   unsigned refused with licence hint" || { echo "   FAIL unsigned"; cat $T/unl.log; exit 1; }

PT=${PT:-$HOME/novatek-npu/models/yolov8n.pt}
if [ -f "$PT" ] && "$PY" -c "import ultralytics" 2>/dev/null; then
echo "4f. .pt given directly, no labels.txt: exported on this PC, class names read from the model"
"$PY" -m wsdk.compile --model $PT --name FromPt --index 45 --no-quantize --no-eval --out $T/pt > $T/pt.log 2>&1 && grep -q "read from the model: person" $T/pt.log && tar xzOf $T/pt/045_FromPt_1_640x384.wpk labels.txt | sed -n 3p | grep -qx car && echo "   ok" || { echo "   FAIL"; cat $T/pt.log; exit 1; }
else echo "4f. skipped (no .pt or no ultralytics)"; fi

echo "5. C daemon (mock backend) runs the same package dir"
make -s -C camera >/dev/null
./camera/aid --backend mock --ctl $T/ctl --load $T/inst/009_SmokeQ_1_640x384 --once 2>/dev/null | grep -q '"label":"person"' && echo "   ok"
echo "5b. C daemon decodes the split head (boxes and scores as two outputs) to the same objects"
J=$(./camera/aid --backend mock --ctl $T/ctl1 --load $T/inst/009_SmokeQ_1_640x384 --once 2>/dev/null | grep '"objects"' | sed -E 's/"ts":[0-9.]*//;s/"[a-z_]*ms":[0-9.]*//g')
S=$(AID_MOCK_SPLIT=1 ./camera/aid --backend mock --ctl $T/ctl2 --load $T/inst/009_SmokeQ_1_640x384 --once 2>/dev/null | grep '"objects"' | sed -E 's/"ts":[0-9.]*//;s/"[a-z_]*ms":[0-9.]*//g')
[ -n "$J" ] && [ "$J" = "$S" ] && echo "   ok" || { echo "FAIL split decode"; exit 1; }
echo "SMOKE OK"
