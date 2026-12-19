# API

## 카메라 데몬 (aid)

자동 감지: UDP 18080으로 `WISECON-DISCOVER 1`을 보내면 `{host, url, version, target, running, models}` JSON 한 줄로 답한다(`python -m wsdk.discover`). `--no-discovery`로 끈다.

슬롯 규칙: 패키지의 `index`가 장치 슬롯이다. 같은 인덱스에 올리면 이름·버전과 무관하게 교체되고, 이전 것은 `_prev/<index>/`에 하나 보관된다. `rollback`은 그 슬롯의 이전 패키지를 원래 id로 되살린다(응답의 `id`가 바뀔 수 있음). 파일 이름은 `NNN_Name_V_WxH.wpk`이며 패키지 내용과 일치해야 한다. 재시작 시 `--autostart`는 마지막으로 실행 중이던 모델만 다시 켠다.
| 메서드 | 경로 | 내용 |
|---|---|---|
| GET | `/` | 관리 페이지 (상태·라이브·모델·이벤트·유지보수, 한/영). 단일 HTML + `/pico.min.css`, 외부 요청 없음 |
| GET | `/api/health` | 버전, 대상/백엔드, 가동, 시계(`clock_ok`), 입력 프레임 경과, 실행 모델 수, 오류 수, `ok` |
| GET | `/api/diag` | health + 오류 100건 + 최근 이벤트 50건 + 설정 (지원용) |
| GET | `/api/report.zip` | 지원 리포트 한 파일: diag.json, events.json, snapshot.jpg, 모델별 settings.json |
| GET/POST | `/api/setup` | 첫 설정 상태 `{done, model, time_to_first_detection_s, lang, ts}`. `done`이 아니면 관리 페이지가 설정 마법사를 자동으로 연다 |
| GET | `/api/models` | 설치 모델 목록: 상태, 통계, `settings`, `has_prev`, `installed_at`, 컴파일 정보·판정 |
| POST | `/api/upload?name=<file>.wpk` | 본문=파일. 검증 + **로드 확인** 후 설치(열리지 않는 모델은 `{"error":"모델을 열 수 없음 …"}`로 거부, 이전 버전 복원). 같은 id는 교체, 이전 버전 `.prev` 보관 |
| POST | `/api/models/<id>/start` `stop` `remove` `rollback` | 실행 제어. 재시작 없음 |
| POST | `/api/models/<id>/settings` | JSON: `classes` (라벨 배열 또는 null=모두), `zones` ([{name, points:[[x,y]…] 0..1}]), `test` (bool), `min_score` (패키지 임계값 이상으로만). 모델 디렉터리 `settings.json`에 저장 |
| POST | `/api/models/<id>/test-alarm` | 가짜 검출 1건을 모든 출력으로 발행 (`test:true, alarm:true`). 연동 확인용 |
| GET | `/api/events?model=&label=&limit=&test=0` | 썸네일 있는 최근 검출 300건 (메모리, 모델당 초당 1건) |
| GET | `/api/events/<id>.jpg` | 이벤트 썸네일 (320px, 박스 포함) |
| POST | `/api/feedback` | `{comment, category, model?, attach:{diag,snapshot,events}, seq?}` → 카메라 `feedback/<ts>/` 보관 + 서비스 `/feedback` 전달. `category=seq`는 한 문항 난이도(1..7) |
| GET | `/events` | SSE 메타데이터. 객체에 `zone`이 붙고, 시험 모드면 이벤트에 `test:true` |
| GET | `/stream.mjpg` `/snapshot.jpg` | 오버레이 영상. `?scores=0`(점수·속도 숨김) `?zones=0` `?names=0` |

## 컴파일 서비스
| 메서드 | 경로 | 내용 |
|---|---|---|
| GET | `/` | 서비스·툴체인 정보 |
| POST | `/compile` | multipart: `onnx` `cfg` `labels` [`postproc`] 필드 `name` `index` `version` `target=pc|nt98566|nt9869x|en683|en675` `quantize=1` `eval=1`(기본 1). 헤더 `X-Api-Key`. 응답 = .wpk, 헤더 `X-Manifest`, `X-Job-Id`, `X-Job-Url`(절대 URL). 클라이언트: `python -m wsdk.compile` |
| GET | `/jobs/<id>` | 잡 페이지: 판정 배너(PASS/WARN/FAIL/평가없음) → 정확도(FP32 대비) → 속도 → 연산 배치 표(이유 열) → 다음 단계. 실패 잡은 무엇이/왜/어떻게/문서 |
| GET | `/jobs/<id>.json` | 잡 기록 원본 |
| GET/POST | `/feedback` | 수신함 목록 / 카메라가 보내는 신고 |

### 오류 형식 (모든 4xx/5xx)
```json
{"error": {"what": "cfg와 입력 크기 불일치 / cfg size != model input",
           "why": "model 640x384, cfg 640x640",
           "fix": "cfg의 WIDTH=640 HEIGHT=384로 맞추거나 모델을 다시 내보내세요",
           "doc": "docs/SPEC-wpk.md", "job": "aa614264abfa", "job_url": "/jobs/aa614264abfa"}}
```
사전 점검(큐 전, 수 초): ONNX 파싱, opset ≥ 11, 입력 1개, NCHW, 정적 크기, cfg WIDTH/HEIGHT 일치. 사용자 몫 오류는 400, 서비스 몫은 500("사용자 입력 문제가 아닙니다").

### 판정 기준
PASS: 박스 일치율 ≥ 0.9 이고 평균 IoU ≥ 0.9 · WARN: 일치율 ≥ 0.75, 또는 INT8 요청됐으나 FP32로 나감(보정 이미지 없음 / 양자화 결과 로드 실패) · FAIL: 그 아래 · NOEVAL: `eval=0` 또는 평가 이미지 없음.
양자화 안전장치: opset < 13이면 텐서별 양자화(채널별은 opset 13 필요), 양자화 결과를 onnxruntime으로 열어 보고 실패하면 FP32로 대체하고 `compile.warnings`에 이유를 남긴다. 보정 이미지 50장 미만도 경고.
정밀도 폴백은 조용히 하지 않는다: FP32로 남긴 연산은 표에 이유와 함께 나온다.

## 고객 CLI
```
wsdk.pack    --model m.onnx --cfg c.cfg --labels l.txt --name N --index 2 [--sign-key K --key-id ID]
wsdk.eval    --ref fp32.onnx --wpk out/002_N_1_640x384.wpk --images data/eval   # 박스 일치율·점수 차
wsdk.daemon  --source <폴더|영상|rtsp> [--license-key K]                         # PC 시뮬 = 카메라와 같은 API
```
