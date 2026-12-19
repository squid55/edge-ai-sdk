#!/bin/bash
# Needs: daemon :8080 (--autostart), compile service :8090 (--calib --eval --keys data/keys.example.txt), assets from tests/scenarios/make_assets.py.
# Prints one line per scenario (PASS/FAIL). Restarts the daemon in D21-D22.
# User-situation simulation. Prints one line per scenario: id | result | first message line.
cd ~/wisecon/edge-ai-sdk
PY=~/novatek-npu/.venv/bin/python; T=${WSDK_ASSETS:-$HOME/novatek-npu/scenario-assets}; L=examples/coco_labels.txt; K=k-demo-0001; D=http://localhost:8080; S=http://localhost:8090
OUT=${WSDK_SCEN_OUT:-/tmp/wsdk-scen}; rm -rf $OUT; mkdir -p $OUT
row(){ printf '%-4s| %-5s| %s\n' "$1" "$2" "$(echo "$3" | tr '\n' ' ' | cut -c1-170)"; }
comp(){ # id, expect(ok|err), args...
  local id=$1 exp=$2; shift 2
  local o; o=$($PY -m wsdk.compile --server $S --key $K --out $OUT/$id "$@" 2>&1); local rc=$?
  local got=ok; [ $rc -ne 0 ] && got=err
  local v=$(echo "$o" | grep -E "Verdict |Failed|No verdict" | head -1); local w=$(echo "$o" | grep -E "Note |Why " | head -2 | tr '\n' ' ')
  row "$id" "$([ "$got" = "$exp" ] && echo PASS || echo "FAIL($got)")" "$v $w"
}
up(){ # id expect file name
  local o; o=$(curl -s -X POST --data-binary @$3 "$D/api/upload?name=$4"); local got=ok; echo "$o" | grep -q '"error": "[^"]' && got=err
  row "$1" "$([ "$got" = "$2" ] && echo PASS || echo "FAIL($got)")" "$(echo "$o" | cut -c1-160)"
}
echo "== compile side =="
comp C01 ok  --onnx $T/mymodel.onnx   --labels $L --name Base   --index 20
comp C02 err --onnx $T/mymodel.onnx   --labels $L --name Base   --index 20 --key wrongkey
comp C03 err --onnx $T/bad.onnx       --labels $L --name Base   --index 20
comp C04 ok  --onnx $T/square640.onnx --labels $L --name Square --index 21          # 640x640 model, no --cfg: settings follow the model
comp C04b err --onnx $T/square640.onnx --labels $L --name Square --index 21 --cfg examples/yolov8n_coco.cfg   # given 640x384 settings: refused
comp C05 err --onnx $T/dynamic.onnx   --labels $L --name Dyn    --index 22          # dynamic shape
comp C06 err --onnx $T/oneclass.onnx  --labels $L --name One    --index 23          # 1-class model, 80 labels -> must be caught
comp C07 err --onnx $T/oneclass.onnx  --labels $T/one_label.txt --name One --index 23       # weak 1-epoch model: INT8 FAIL is legitimate
comp C07b ok --onnx $T/oneclass.onnx  --labels $T/one_label.txt --name One --index 23 --no-quantize
comp C08 ok  --onnx $T/yolo11.onnx    --labels $L --name Y11    --index 24
comp C09 ok  --onnx $T/yolov5u.onnx   --labels $L --name Y5u    --index 25
comp C10 err --onnx $T/mymodel.onnx   --labels $L --name "my model" --index 26        # non-ascii name
comp C11 err --onnx $T/mymodel.onnx   --labels $L --name Base   --index 20 --server http://localhost:8099   # service down
comp C12 err --onnx $T/mymodel.onnx   --labels $L --name Base   --index 27 --install http://localhost:8099  # device down
comp C13 err --onnx $T/mymodel.onnx   --labels $L --name Base   --index 28 --target nt98566                 # no toolchain
comp C14 ok  --onnx $T/mymodel.onnx   --labels $L --name NoQ    --index 29 --no-quantize
comp C15 ok  --onnx $T/mymodel.onnx   --labels $L --name NoE    --index 30 --no-eval
printf 'a\nb\n' > $OUT/two.txt; comp C16 err --onnx $T/mymodel.onnx --labels $OUT/two.txt --name Two --index 31   # 2 labels, 80-class model
: > $OUT/empty.txt;         comp C17 err --onnx $T/mymodel.onnx --labels $OUT/empty.txt --name Emp --index 32     # empty labels
comp C18 err --onnx $T/mymodel.onnx   --labels $L --name Base   --index 1000                                      # index out of range
comp C19 ok  --onnx $T/mymodel.onnx   --labels $L --name Base   --index 20 --version 2                            # upgrade
comp C20 ok  --onnx $T/yolo11.onnx    --labels $L --name Other  --index 20                                        # same slot, other name
echo "== device side =="
W=$OUT/C01/020_Base_1_640x384.wpk
up D01 ok  $W 020_Base_1_640x384.wpk
up D02 err $W 020_Base_1_640x384.tar.gz                              # wrong extension
up D03 err $W 002_Base_1_640x384.wpk                                 # index 002 taken by ObjectDetection
up D04 err $W 020_Base_1_640x640.wpk                                 # name says 640x640, package is 640x384
echo garbage > $OUT/g.wpk; up D05 err $OUT/g.wpk 040_G_1_640x384.wpk  # not a tar.gz
# tampered signed package: change labels inside
mkdir -p $OUT/tamper && tar xzf $W -C $OUT/tamper && sed -i 's/^person$/PERSON/' $OUT/tamper/labels.txt && tar czf $OUT/020_Base_2_640x384.wpk -C $OUT/tamper . ; up D06 err $OUT/020_Base_2_640x384.wpk 020_Base_2_640x384.wpk
# package for another target (fake manifest target)
mkdir -p $OUT/tgt && tar xzf $W -C $OUT/tgt && $PY - <<PY
import json;p='$OUT/tgt/manifest.json';m=json.load(open(p));m['target']='nt98566';m.pop('signature',None);json.dump(m,open(p,'w'))
PY
tar czf $OUT/041_Tgt_1_640x384.wpk -C $OUT/tgt . ; up D07 err $OUT/041_Tgt_1_640x384.wpk 041_Tgt_1_640x384.wpk
# 1-class model runs and labels right
up D08 ok $OUT/C07b/023_One_1_640x384.wpk 023_One_1_640x384.wpk; curl -s -X POST $D/api/models/023_One_1_640x384/start >/dev/null; sleep 5
row D09 "$(curl -s $D/api/models | $PY -c "import sys,json;m=[x for x in json.load(sys.stdin) if x['id']=='023_One_1_640x384'][0];print('PASS' if m['state']=='running' and m['stats']['frames']>0 and m['classes']==['person'] else 'FAIL')")" "1-class model running, classes=person"
row D10 "$(curl -s "$D/api/events?model=023_One_1_640x384&limit=5" | $PY -c "import sys,json;e=json.load(sys.stdin);ls={l for ev in e for l in ev['labels']};print('PASS' if ls<= {'person'} else 'FAIL '+str(ls))")" "1-class events labelled person only"
# yolo11 / v5u actually detect
for id in 024_Y11 025_Y5u; do f=$(ls $OUT/C0*/${id}_1_640x384.wpk 2>/dev/null|head -1); up D11 ok $f ${id}_1_640x384.wpk >/dev/null; curl -s -X POST $D/api/models/${id}_1_640x384/start >/dev/null; done; sleep 6
for id in 024_Y11 025_Y5u; do row D11 "$(curl -s $D/api/models | $PY -c "import sys,json;m=[x for x in json.load(sys.stdin) if x['id']=='${id}_1_640x384'][0];print(('PASS' if m['state']=='running' and (m.get('raw_count') or 0)>0 else 'FAIL'),m['state'],m.get('raw_count'),m['error'][:80])")" "$id detects on eval images"; done
# rollback with no previous version
row D12 "$(curl -s -X POST $D/api/models/023_One_1_640x384/rollback | grep -q error && echo PASS || echo FAIL)" "rollback without prev refused: $(curl -s -X POST $D/api/models/023_One_1_640x384/rollback | cut -c1-80)"
# unknown model id
row D13 "$(curl -s -o /dev/null -w '%{http_code}' -X POST $D/api/models/999_Nope_1_640x384/start | grep -qE '404|400' && echo PASS || echo FAIL)" "start unknown id -> 4xx"
# concurrent uploads of two different packages
(up D14 ok $OUT/C14/029_NoQ_1_640x384.wpk 029_NoQ_1_640x384.wpk &) ; up D14 ok $OUT/C15/030_NoE_1_640x384.wpk 030_NoE_1_640x384.wpk; sleep 2
# many models running at once: fps and health
row D15 "$(curl -s $D/api/health | $PY -c "import sys,json;h=json.load(sys.stdin);print('PASS' if h['ok'] else 'FAIL', 'running',h.get('running'), 'frame_age',h['source']['frame_age_s'])")" "health with $(curl -s $D/api/models | $PY -c "import sys,json;print(len(json.load(sys.stdin)))") models installed"
# feedback with report service down -> local keep
row D16 "$(curl -s -X POST $D/api/feedback -d '{"comment":"sim","category":"other"}' | grep -q '"id"' && echo PASS || echo FAIL)" "feedback saved: $(curl -s -X POST $D/api/feedback -d '{"comment":"sim2","category":"other"}' | cut -c1-100)"

# slot semantics: v2 replaces v1 in slot 20, v1 kept, rollback restores v1 with its own id
curl -s -X POST $D/api/models/020_Base_1_640x384/start >/dev/null; sleep 1
up D17 ok $OUT/C19/020_Base_2_640x384.wpk 020_Base_2_640x384.wpk >/dev/null
row D17 "$(curl -s $D/api/models | $PY -c "import sys,json;ids={m['id']:m for m in json.load(sys.stdin)};m=ids.get('020_Base_2_640x384');print('PASS' if m and m['state']=='running' and m['has_prev'] and '020_Base_1_640x384' not in ids else 'FAIL '+str([(k,v['state']) for k,v in ids.items() if k.startswith('020')]))")" "v2 replaces v1 in slot 020, keeps running, has_prev"
row D18 "$(curl -s -X POST $D/api/models/020_Base_2_640x384/rollback | $PY -c "import sys,json;m=json.load(sys.stdin);print('PASS' if m.get('id')=='020_Base_1_640x384' and m.get('state')=='running' else 'FAIL '+str(m)[:100])")" "rollback restores v1 under its own id, running"
up D19 ok $OUT/C20/020_Other_1_640x384.wpk 020_Other_1_640x384.wpk >/dev/null
row D19 "$(curl -s $D/api/models | $PY -c "import sys,json;ids=[m['id'] for m in json.load(sys.stdin)];print('PASS' if '020_Other_1_640x384' in ids and not any(i.startswith('020_Base') for i in ids) else 'FAIL '+str([i for i in ids if i.startswith('020')]))")" "other name into slot 020 replaces Base"
row D20 "$(curl -s -X POST $D/api/models/020_Other_1_640x384/rollback | grep -q 'Base_1' && echo PASS || echo FAIL)" "rollback from Other back to Base v1"
# daemon restart: installed models persist, autostart brings the running ones back
pkill -f wsdk.daemon; sleep 1; (nohup $PY -m wsdk.daemon --source ~/novatek-npu/data/eval --port 8080 --autostart --report-url $S >/tmp/wsdk-daemon.log 2>&1 &); sleep 6
row D21 "$(curl -s $D/api/models | $PY -c "import sys,json;ms=json.load(sys.stdin);print('PASS' if len(ms)>=4 and any(m['state']=='running' for m in ms) else 'FAIL', len(ms),'models',sum(m['state']=='running' for m in ms),'running')")" "daemon restart keeps models and autostarts"
# source gone: empty folder
pkill -f wsdk.daemon; sleep 1; mkdir -p $OUT/empty; (nohup $PY -m wsdk.daemon --source $OUT/empty --port 8080 --autostart >/tmp/wsdk-daemon2.log 2>&1 &); sleep 5
row D22 "$(curl -s $D/api/health | $PY -c "import sys,json;h=json.load(sys.stdin);print('PASS' if h['source']['frame_age_s'] is None and not h['ok'] else 'FAIL', h['source'], h['ok'])")" "no frames -> health not ok, banner 'no video input'"
pkill -f wsdk.daemon; sleep 1; (nohup $PY -m wsdk.daemon --source ~/novatek-npu/data/eval --port 8080 --autostart --report-url $S >/tmp/wsdk-daemon.log 2>&1 &); sleep 5
