# 뼈대 (Architecture)

와이즈콘 개방형 AI SDK: 고객이 학습한 모델을 와이즈콘 카메라(노바텍 NPU)에서 돌리게 하는 서비스.
세연테크 FlexWATCH AI SDK에서 확인된 뼈대(업로드 → 패키지 → 데몬 → 메타데이터)를 따르고,
세연이 못 하는 것(다중 모델, 무중단 교체, 양자화 품질 보고, 서명)을 더한다.

```
 고객 PC                    와이즈콘 컴파일 서비스 (사내 서버)             카메라 (노바텍 SoC)
┌──────────────┐  POST /jobs  ┌──────────────────────────────┐  .wpk   ┌───────────────────────────────┐
│ 학습 → ONNX  │ ───────────▶ │ 1 검증  2 양자화  3 NPU 변환   │ ──────▶ │ 웹/API: 업로드·설치·시작·정지     │
│ wsdk CLI     │ ◀─────────── │ 4 PC 시뮬 평가  5 서명·패키징  │         │ aid 데몬: 모델 N개, proc_id 별    │
│ (pack/eval/  │  wpk+report  │ 고객별 API 키, 작업 기록        │         │ videoproc → NPU → 후처리 → 메타   │
│  submit/sim) │              └──────────────────────────────┘         │ 출력: WS/SSE JSON, ONVIF M, 오버레이│
└──────────────┘                                                       └───────────────────────────────┘
```

## 부품과 책임

| # | 부품 | 어디서 | 책임 | 상태 |
|---|---|---|---|---|
| 1 | `.wpk` 패키지 규격 | 공통 | 모델+cfg+라벨+후처리를 한 파일로. 해시, 서명, 대상 칩 명시 | `docs/SPEC-wpk.md`, `wsdk/pkg.py` |
| 2 | 컴파일 서비스 | 사내 서버(Docker) | ONNX → 양자화 → NPU 변환 → 평가 보고서 → 서명 → wpk. 고객별 키 | `wsdk/compile_server.py` (툴체인은 onnx; 노바텍 플러그인 자리) |
| 3 | 고객 CLI `wsdk` | 고객 PC | pack / submit / eval / sim(PC에서 카메라 데몬과 같은 동작) | `wsdk/pack.py`, `wsdk/eval.py`, `wsdk/daemon.py`(=sim) |
| 4 | 카메라 데몬 `aid` | 카메라 | 패키지 설치·검증, 모델 N개 동시 실행, 모델별 FPS, 메타데이터 출력 | PC 프로토타입(Python) + C 골격 `camera/` |
| 5 | 백엔드 | 카메라 | `vendor_ai`(CNN2.5) / `vendor_ai3`(CNN3.0) / mock(PC) 를 같은 vtable로 | `camera/backend.h`, `backend_mock.c`, `backend_vendor_ai.c` |
| 6 | 메타데이터 | 카메라→VMS | JSON 이벤트(정규화 좌표). ONVIF Profile M 변환은 2단계 | `docs/METADATA.md` |
| 7 | 관리 UI | 카메라 웹 | 업로드·목록·시작/정지·라이브·로그 | `web/index.html` |

## 카메라 쪽 데이터 흐름 (노바텍)

```
센서 → videocap → videoproc ─┬─ 메인 스트림 → videoenc → RTSP
                             ├─ 서브 스트림 → videoenc
                             └─ AI 경로(모델 입력 크기, NV12/RGB) → [aid] vendor_ai_net_proc(proc_id_k) → 후처리 → 메타
                                      ▲ 모델별로 videoproc 출력 1개씩 (최대 N), 크기가 같은 모델은 공유
```
세연 EN675는 AI 입력 평면(UYV)이 하나라서 모델 교체 시 영상 경로를 다시 잡고 재시작한다.
노바텍은 videoproc 출력 경로를 여러 개 열 수 있고 `proc_id`가 독립이라 모델별로 열고 닫으면 된다.

## 세연과 다른 설계 결정

| 결정 | 이유 |
|---|---|
| 컴파일 서비스를 사내 서버 + HTTP API로, 보고서 동봉 | 고객이 양자화 손실을 숫자로 보고 결정. 세연은 bin만 돌려줌 |
| 모델 N개 동시, 교체 시 재시작 없음 | 노바텍 proc_id 구조가 허용. LPD→LPR 다단, 검출+화질 보조 병행 |
| 패키지 서명(고객 키) | 세연 `PrePostProcess4Decryption`과 같은 목적(모델 보호)을 표준 방식으로 |
| 후처리는 카메라에서 서명된 플러그인만 | 임의 코드 실행 차단 |
| 메타데이터는 정규화 좌표 JSON | 스트림 해상도와 무관, VMS 규칙 엔진에 바로 |

## 단계

1. **PC 단계(지금)**: 규격, 컴파일 서비스(onnx 툴체인), CLI, 시뮬 데몬, C 골격. 고객 워크플로를 PC에서 끝까지 돌려 봄.
2. **보드 단계(SDK 입수 후)**: 노바텍 툴체인 플러그인, `backend_vendor_ai.c` 실장, HDAL AI 경로 연결, 웹 서버 통합. 목표: yolov8n 640×384 30 fps, 모델 2개 동시.
3. **제품 단계**: ONVIF Profile M 메타데이터, 규칙(침입·라인·카운트), 고객 포털(계정·작업 이력), 서명 키 관리, OTA로 모델 배포.

## 벤더 독립 (EN683 등 추가)

칩이 바뀌어도 바뀌는 파일은 두 개뿐이다. 나머지(패키지 규격, 컴파일 API, 데몬 관리 API, UI, 메타데이터, 고객 CLI)는 공통이다.

| 칩 | 컴파일 서비스 플러그인 (`wsdk/toolchains.py`) | 카메라 백엔드 (`camera/backend_*.c`) | 입력 경로 |
|---|---|---|---|
| PC(시뮬) | `ToolchainOnnx` — 동작 | `backend_mock.c` — 동작 | 합성 프레임 |
| 노바텍 NT9856x | `ToolchainNovatek` (`WSDK_TC_NT98566` 명령) | `backend_vendor_ai.c` — SDK 안에서 빌드 | videoproc 출력 경로, 모델별 proc_id |
| 노바텍 NT9869x | `ToolchainNovatekAI3` | 같은 파일, `vendor_ai3_*` | 동일 |
| 아이닉스 EN683/EN675 | `ToolchainEyenix` (`WSDK_TC_EN683`) | `backend_eyenix.c` — 골격 | UYV 평면(크기별 1개), 세연 펌웨어에서 확인한 방식 |

패키지 `manifest.target`(pc, nt98566, en683…)과 `backend`로 카메라가 자기 것이 아닌 패키지를 거부한다.
고객 쪽에서는 `target=` 하나만 바꿔 같은 ONNX를 여러 칩용으로 컴파일한다.
