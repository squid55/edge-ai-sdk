# Edge AI SDK (프로토타입)

고객이 학습한 모델을 와이즈콘 카메라에 올려 돌리는 "개방형 AI SDK"의 PC 프로토타입.
세연테크 FlexWATCH AI SDK와 같은 네 부품으로 되어 있고, 지금은 onnxruntime으로 PC에서 돌아간다.
노바텍 SDK가 오면 백엔드 한 곳만 `vendor_ai`로 바꾼다.

```
   고객 PC                      컴파일 서비스                카메라 (데몬 aid)
 ┌──────────┐  onnx+cfg+labels ┌──────────────┐  .wpk   ┌────────────────────────┐
 │ 학습     │ ───────────────▶ │ 검증·양자화·  │ ──────▶ │ 업로드 → 설치 → 시작    │
 │ ONNX 추출│                  │ 변환 → 패키징 │         │ 여러 모델 동시, 무중단 교체│
 └──────────┘                  └──────────────┘         │ /events  SSE 메타데이터  │
                                                        │ /stream.mjpg 박스 합성   │
                                                        └────────────────────────┘
```

| 부품 | 파일 | 세연테크 대응 | 차이 |
|---|---|---|---|
| 패키지 형식 `.wpk` | `wsdk/pkg.py` | `nnn_Name_m_WxH.tar.gz` (bin+cfg+tab+so) | manifest.json에 해시, 입력 크기, 백엔드 명시. 검증 후 설치 |
| 컴파일 서비스 | `wsdk/compile_server.py` | 세연 서버(ID/PW) | 사내·CI·노트북 어디서나. INT8 보정 이미지로 양자화 |
| 카메라 데몬 | `wsdk/daemon.py` | FwEyenixAi + FwAiRelay | 모델 여러 개 동시, 교체 시 리붓 없음, 모델별 FPS 제한 |
| 메타데이터 | `/events` (SSE JSON) | websocket/fwstreamcgi | 박스는 원본 기준 0~1 정규화 좌표 |
| 후처리 | `wsdk/postproc.py`, 패키지 안 `postproc.py` | `libPrePostProcess.so` 10개 함수 | YOLO/YOLO_NMS 내장, CUSTOM은 플러그인 |

## 실행

```
cd ~/wisecon/edge-ai-sdk
bash examples/demo.sh          # yolov8n 패키징 → 데몬 → 설치 → 시작. http://localhost:8080/
```

서비스 따로 띄우기:

```
PY=~/novatek-npu/.venv/bin/python
$PY -m wsdk.daemon --source ~/novatek-npu/data/eval --port 8080 --autostart     # 폴더 | 영상 파일 | rtsp://
$PY -m wsdk.compile_server --port 8090 --calib ~/novatek-npu/data/calib --eval ~/novatek-npu/data/eval --keys data/keys.example.txt
```

## 내 모델 올리기

**모델(ONNX)이 있을 때** — 한 줄. 이름 규칙·API 키·판정·설치를 다 처리한다.

```
$PY -m wsdk.compile --onnx best.onnx --labels labels.txt --name MyModel --index 10 \
    --key k-demo-0001 --install http://localhost:8080        # --target nt98566, --no-quantize, --cfg 다른설정.cfg
```

출력: 패키지 경로, 판정(PASS/WARN/FAIL + 이유), 주의 사항, 잡 페이지 URL, 장치 설치 결과. FAIL이면 설치하지 않는다.
`--cfg`를 주지 않으면 YOLOv8 640×384 설정(`examples/yolov8n_coco.cfg`)을 쓴다. `labels.txt`는 한 줄에 클래스 하나.

**데이터만 있을 때** — 학습이 먼저다(이 SDK 밖, ultralytics 예):

```
$PY -m ultralytics.cfg detect train data=내데이터.yaml model=yolov8n.pt imgsz=640 epochs=50 device=cpu
$PY -c "from ultralytics import YOLO; YOLO('runs/detect/train/weights/best.pt').export(format='onnx', imgsz=[384,640], opset=13)"
```

나온 `best.onnx`로 위 한 줄. 데이터는 그 밖에 두 곳에 더 쓴다: INT8 보정 이미지(`--calib`, 현장 사진 50~200장. 없으면 FP32로 나가고 WARN)와
판정용 평가 이미지(`--eval`).

curl로 직접: `curl --fail-with-body -H "X-Api-Key: k-demo-0001" -F onnx=@best.onnx -F cfg=@examples/yolov8n_coco.cfg -F labels=@labels.txt -F name=MyModel -F index=10 http://localhost:8090/compile -o out/010_MyModel_1_640x384.wpk`
(`--fail-with-body`가 없으면 오류 JSON이 .wpk 이름으로 저장된다.)

데몬 API: `GET /api/models`, `POST /api/upload?name=<file>.wpk`(본문 = 파일, 로드 안 되는 모델은 거부), `POST /api/models/<id>/{start,stop,remove}`,
`GET /events`, `GET /stream.mjpg`, `GET /snapshot.jpg`.

## 노바텍으로 옮길 때 바뀌는 것

1. **컴파일 서비스**: `ToolchainOnnx.compile_onnx()` 대신 노바텍 변환기를 부르는 클래스. 출력 `model.bin`, `backend=vendor_ai`.
2. **데몬**: `wsdk/daemon.py`의 구조를 C로. 백엔드는 `backends.py`의 `VendorAiBackend` 주석에 적힌 `vendor_ai` 호출 순서
   (model-zoo `samples/util/util_model.c`와 같음). 입력은 HDAL videoproc 출력(NV12/RGB 평면)을 바로 넣는다.
3. **후처리 플러그인**: `postproc.py` → `.so`(`decode()` 하나).
4. 나머지(패키지 형식, 관리 API, SSE, 웹 페이지)는 그대로.

## 지금 없는 것

- 패키지 서명·암호화(세연은 고객 키로 모델 복호화). manifest 해시만 있다.
- 업로드된 `postproc.py`는 그대로 실행된다. 카메라에서는 서명된 `.so`만 허용해야 한다.
- ONVIF Profile M 메타데이터 변환, 규칙(침입·라인 통과·카운트). 메타데이터가 정규화 좌표라 서버에서 얹기 쉽다.
- 인증·HTTPS.
