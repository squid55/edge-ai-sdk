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

## 설치

세 가지 중 하나.

```bash
pip install wisecon-edge            # (배포 후) 또는 체크아웃에서: pip install .
wisecon make                        # 모델 → 카메라 패키지. 인자 없이 치면 단계별로 묻는다
wisecon imager                      # 브라우저 한 페이지 도구
wisecon cameras                     # 같은 네트워크의 카메라
```

Python이 없는 PC에는 단일 실행 파일: `make exe` → `dist/wisecon` (리눅스 300 MB, onnxruntime 포함). 같은 명령을 그대로 쓴다.
체크아웃에서 설치 없이 쓰려면 아래 `python -m wsdk.…` 형태.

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

## 내 모델 올리기 — 세 가지 방법

모델은 PC 밖으로 나가지 않는다. 결과는 언제나 파일 하나(`NNN_이름_버전_가로x세로.wpk`)이고, 그 파일을 카메라 웹 화면·네트워크·메모리 카드 중 편한 길로 옮기면 된다.

**1. 터미널** (NVIDIA SDK Manager `--cli`처럼: 묻고, 실행한 명령을 보여 주고, 단계별 진행)

```
$PY -m wsdk.compile                 # 인자 없이: 모델·라벨·이름·슬롯·카메라·INT8·다음 할 일을 차례로 물음
$PY -m wsdk.compile --onnx best.onnx --labels labels.txt --name Helmet --index 10 [--install http://카메라:8080 | --sd /media/CARD]
$PY -m wsdk.compile --response-file ~/.wisecon/last.json      # 지난번 답 그대로 무인 실행
```

```
[1/4] 검사          ✓ 0.8s  opset 12, 입력 640×384, 80 클래스, 연산 234개
[2/4] 변환 (INT8)   ✓ 7.9s  Conv/MatMul 64개 INT8, 170개 FP32
[3/4] 정확도 판정   ✓ 6.2s  PASS  박스 일치율 100%, IoU 0.948
[4/4] 패키지        ✓       서명: 없음 (시험용)
┌ 파일이 만들어졌습니다 ───
│ out/010_Helmet_1_640x384.wpk  (2027 KB, 17.0s)
│ 판정 PASS …
└
```

**2. Imager 화면** (라즈베리파이 Imager처럼 한 화면)

```
$PY -m wsdk.imager --calib 현장사진폴더 --eval 평가사진폴더      # 브라우저가 열림: 모델 → 카메라 → 만들기
```

끝나면 "파일이 만들어졌습니다" + 판정, 그리고 폴더 열기 / 카메라로 보내기 / 카드에 복사.

**3. 컴파일 서비스** (여러 고객을 받는 호스팅형; 모델이 서버로 올라간다)

```
$PY -m wsdk.compile --server http://host:8090 --key k-demo-0001 --onnx ... --labels ... --name ... --index ...
```

**데이터만 있을 때** — 학습이 먼저다(이 SDK 밖, ultralytics 예):

```
$PY -m ultralytics.cfg detect train data=내데이터.yaml model=yolov8n.pt imgsz=640 epochs=50 device=cpu
$PY -c "from ultralytics import YOLO; YOLO('runs/detect/train/weights/best.pt').export(format='onnx', imgsz=[384,640], opset=13)"
```

데이터는 두 곳에 더 쓴다: INT8 보정 이미지(현장 사진 50~200장, 없으면 FP32로 나가고 WARN)와 판정용 평가 이미지.

**카메라에 넣기**: 웹 화면 모델 탭에서 파일 선택, 또는 `--install`(같은 네트워크의 카메라는 자동으로 찾아 고름, `--install auto`), 또는 카드 루트에 복사해 꽂기(데몬 `--sd` 폴더 감시, 결과는 카드의 `<이름>.result.txt`).

데몬 API: `GET /api/models`, `POST /api/upload?name=<file>.wpk`(본문 = 파일, 로드 안 되는 모델은 거부), `POST /api/models/<id>/{start,stop,remove,rollback}`,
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
