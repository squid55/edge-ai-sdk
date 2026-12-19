#!/bin/bash
# End-to-end demo on this PC: pack yolov8n -> start daemon -> install via API -> start model.
# Uses the venv and the ONNX already exported in ~/novatek-npu.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-$HOME/novatek-npu/.venv/bin/python}
ONNX=${ONNX:-$HOME/novatek-npu/models/yolov8n_384x640.onnx}
SRC=${SRC:-$HOME/novatek-npu/data/eval}
PORT=${PORT:-8080}

[ -f "$ONNX" ] || { echo "ONNX not found: $ONNX (run ~/novatek-npu/baseline.py first)"; exit 1; }
[ -f examples/coco_labels.txt ] || "$PY" -c "from ultralytics import YOLO;import sys;n=YOLO('$HOME/novatek-npu/models/yolov8n.pt').names;open('examples/coco_labels.txt','w').write('\n'.join(n[i] for i in range(len(n)))+'\n')"

mkdir -p out
"$PY" -m wsdk.pack --model "$ONNX" --cfg examples/yolov8n_coco.cfg --labels examples/coco_labels.txt \
      --name ObjectDetection --index 2 --out out
WPK=$(ls -t out/002_ObjectDetection_*.wpk | head -1)

"$PY" -m wsdk.daemon --source "$SRC" --port "$PORT" &
DPID=$!
trap 'kill $DPID 2>/dev/null' EXIT
for i in $(seq 1 30); do curl -sf "http://localhost:$PORT/api/models" >/dev/null && break; sleep 0.5; done

curl -sf --data-binary "@$WPK" "http://localhost:$PORT/api/upload?name=$(basename "$WPK")" | head -c 300; echo
ID=$(basename "$WPK" .wpk)
curl -sf -X POST "http://localhost:$PORT/api/models/$ID/start" | head -c 300; echo
echo
echo "admin   : http://localhost:$PORT/"
echo "events  : curl -N http://localhost:$PORT/events"
echo "Ctrl-C stops the daemon."
wait $DPID
