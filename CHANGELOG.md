# Changelog

## 0.5.4 — 2026-12-19 (SDK Manager식 완성도 4/4: 배포 묶음)
- `pyproject.toml`, 패키지 이름 `wisecon-edge`, 명령 `wisecon make|imager|cameras|daemon|serve|pack`, `--version`
- 웹 파일과 기본 cfg를 패키지 안으로(`wsdk/web`, `wsdk/defaults`), 설치본이 체크아웃 밖에서 동작
- `make exe`: PyInstaller 단일 실행 파일(`dist/wisecon`), make·설치·첫 프레임 확인·imager 모두 확인
- 출력되는 명령줄·응답 파일 머리글이 설치 상태에 맞춰 `wisecon make` 또는 `python -m wsdk.compile`
- CI: `pip install .` 뒤 `wisecon` 명령으로 패키지 생성, 휠 아티팩트
- 잡 기록 위치: 체크아웃이면 `jobs/`, 설치본·실행 파일이면 `~/.wisecon/jobs` (PyInstaller 임시 폴더에 쓰던 버그 수정)

## 0.5.3 — 2026-12-19 (SDK Manager식 완성도 3/4: 라이선스 단계)
- 기본 라이선스 파일 `~/.wisecon/license.txt`(`<고객ID> <서명키>`, 0600). 터미널·Imager 모두 같은 로더(`wsdk.support.load_license`)
- Imager 2단계에 "라이선스 파일 선택"(업로드 → 저장, 형식 오류는 즉시 거부). 결과 타일 첫 칸이 서명 키 ID 또는 "시험용"
- 터미널 대화형에 라이선스 질문. 카메라가 서명 필수(`requires_signature`, 탐지 응답에 추가)인데 라이선스가 없으면 미리 경고, 설치 거부 시 해결 방법 한 줄
- 터미널이 카메라의 4xx 응답(`{"error":…}`)을 연결 실패가 아니라 메시지로 보여 줌
- smoke 4e: 서명 패키지는 서명 필수 카메라에 설치·검증, 미서명은 거부 + 안내. Imager 검사 32

## 0.5.2 — 2026-12-19 (SDK Manager식 완성도 2/4: 요약 단계·재현성, ~/nvidia 조사 반영)
- Imager: 단계 체크 목록(검사/변환/판정/패키지, 실패 단계 표시), "명령줄 복사", 응답 파일(.ini) 내려받기, 지원용 로그 묶음(zip, 모델 제외; 실패 화면에도)
- 카메라 먼저: Imager 2단계와 터미널 질문에서 LAN 카메라를 고르면 대상 장치가 따라오고, 다르면 경고
- 설치 뒤 **첫 프레임 처리 확인**이 돼야 완료(터미널 `[2/2] 첫 프레임 확인`, Imager 메시지)
- 터미널: `--export-response-file`, `.ini` `--response-file`, `--export-logs DIR`, `--list-cameras`
- 대상 목록은 `toolchains.TARGET_INFO` 한 곳. 벤더 툴체인 stdout/stderr를 `jobs/<id>.log`로 보존
- `docs/DESIGN-FROM-SDKMANAGER.md`: 조사 보고서의 7원칙 대응표

## 0.5.1 — 2026-12-19 (SDK Manager식 완성도 1/4: 카메라 자동 감지)
- `wsdk/discover.py`: UDP 18080 브로드캐스트로 같은 네트워크의 카메라를 찾음(표준 라이브러리만). 데몬이 응답(`--no-discovery`로 끔), 한 카메라의 loopback/LAN 중복 응답은 LAN 주소로 합침
- 터미널: "카메라로 보내서 실행"에서 찾은 카메라를 번호로 고름, `--install auto`
- Imager: 보내기 상자에 카메라 목록 + 다시 찾기, 주소 직접 입력은 예비
- smoke 4c(감지), imager.js 17

## 0.5.0 — 2026-12-19 (딸깍: 파일이 만들어졌습니다)
- `python -m wsdk.compile`: 기본이 **PC 로컬 컴파일**(모델이 밖으로 안 나감). 인자 없이 실행하면 SDK Manager `--cli`처럼 차례로 묻고, 실행한 명령을 보여 주고(`~/.wisecon/last.json`, `--response-file`로 무인 재실행), 4단계 진행 표시와 결과 상자. `--install`/`--sd`로 바로 전달
- `python -m wsdk.imager`: 라즈베리파이 Imager식 한 화면(모델 → 카메라 → 만들기 → "파일이 만들어졌습니다" → 폴더 열기/카메라로 보내기/카드에 복사). 로컬 서버 127.0.0.1, `--license`로 서명
- 데몬 `--sd DIR`: 메모리 카드 감시 설치. 카드의 `.wpk`를 한 번 설치·실행하고 `<이름>.result.txt`와 `wisecon-results.log`에 결과. 거부는 화면 배너에도
- 컴파일 파이프라인 progress 훅, CI에 터미널·Imager 검증, `tests/ui/imager.js`(16), smoke 4b(카드)

## 0.4.1 — 2026-12-19 (dogfooding: 학습 → 컴파일 → 설치 한 바퀴 + 상황 시뮬레이션 43건)
- 컴파일 거부: 라벨 수 ≠ 모델 클래스 수, 빈 라벨, 이름 규칙(영문·숫자 32자), index 0~999
- 장치: 파일 이름 ≠ 패키지 내용 거부. **인덱스 = 슬롯**: 새 버전/다른 이름을 같은 인덱스에 올리면 교체하고 이전 것을 `_prev/<index>/`에 보관, 롤백은 원래 id로 복원. 재시작 시 정지해 둔 모델은 정지 유지(`desired.json`)
- `tests/scenarios/` 시나리오 러너 + 자산 생성기, `docs/DOGFOOD-2026-12-19.md`
- **버그**: opset 12 모델을 INT8로 양자화하면 로드되지 않는 패키지가 나왔고 서비스는 성공으로 넘겼다(DequantizeLinear `axis`는 opset 13부터). 이제 opset < 13은 텐서별 양자화, 양자화 결과를 열어 보고 실패하면 FP32로 대체 + WARN. 보정 이미지가 없을 때도 조용히 FP32로 나가던 것을 WARN으로
- 데몬 설치 시 로드 확인: 열리지 않는 모델은 설치 단계에서 거부(시작 눌러서야 오류 나던 것)
- `python -m wsdk.compile` 클라이언트: 이름 규칙·키·판정·잡 URL·장치 설치를 한 줄로. 오류 본문이 .wpk로 저장되던 README curl 교정
- `eval` 기본 1(판정 없는 패키지가 기본이던 것), `X-Job-Url` 절대 URL
- `~/novatek-npu/data/calib`가 비어 있었음 → COCO 샘플 120장

## 0.4.0 — 2026-12-19
- 관리 화면을 핵심만 남김: **라이브, 모델, 문제 신고**. 모델 카드는 상태·통계 3개·시작/정지·삭제. 조치 배너는 문제가 있을 때만
- 상태·이벤트·유지보수 탭, 검출 종류·영역·시험 모드·시험 알람·고급, 첫 설정 마법사는 `web/index.full.html`로 보관(API는 유지). 필요가 확인되면 하나씩 복귀
- iOS 느낌 테마(theme-ios) 유지

## 0.3.0 — 2026-12-19
- 첫 설정 마법사 5단계(시작·장치 점검 → 모델 선택/업로드 → 검출 종류 → 감지 영역 → 시험 모드 확인·시험 알람 → 실운영 전환). 첫 검출까지 시간을 재서 `/api/setup`과 피드백(`onboarding`)에 기록. 설정 전에는 자동으로 열리고 상태 탭에서 다시 열 수 있음
- 관리 화면 v2 (docs/UX-RESEARCH.md 결정 반영): Pico.css 단일 파일, 메뉴 5개(상태·라이브·모델·이벤트·유지보수), 한/영 전환, 밝은 테마 기본, 44px 터치
- 상태 탭: 상태는 색 대신 단어+아이콘(정상은 회색), 갱신 시각, "조치 필요" 목록은 항목마다 조치 문장
- 모델 → 시나리오 카드: 검출 종류 선택, 감지 영역 그리기(캔버스 다각형), 시험 모드, 시험 알람, 고급(최소 점수·컴파일·보고서·잡 링크)
- 삭제·롤백은 대상과 결과를 적은 확인창
- 이벤트 탭: 썸네일 + 클래스 칩 + 영역 + 필터 (메모리 300건)
- 유지보수 탭: 지원 리포트 .zip 한 번에, 버전·롤백 표, 최근 오류, 신고 폼(첨부 항목 확인·해제, 신고 후 SEQ 한 문항)
- 데몬 API: `settings`, `test-alarm`, `/api/events`, `/api/report.zip`, 오버레이 `scores/zones/names` 파라미터, 이벤트 `zone`·`test`
- 컴파일 서비스: 잡 ID·URL과 잡 페이지(판정 배너 → 정확도 → 속도 → 연산 배치 표), 사전 점검, 고정 형식 오류(무엇이/왜/어떻게/문서)
- 수정: 보관된 `.prev` 디렉터리가 모델로 로드되던 문제

## 0.2.0 — 2026-12-19
- 운영 고리: `/api/health`, `/api/diag`, 설치 시 이전 버전 보관과 `rollback`, 오류 기록
- 피드백: 관리 화면 "문제 신고" → 카메라 `feedback/` 보관 → 서비스 `/feedback` 수신함
- 관리 화면에 컴파일 정보·서명·양자화 보고서 표시
- INT8 양자화를 Conv/MatMul로 한정(YOLO 출력 텐서 양자화로 점수가 0이 되던 문제)

## 0.1.0 — 2026-12-19
- 첫 프로토타입: `.wpk` 규격, 컴파일 서비스(onnx 툴체인, API 키, 서명, 평가 보고서), PC 데몬, C 데몬 골격, 문서
