# 기능 점검

세 층으로 점검한다. 전부 `make test`(PC)와 CI에서 돈다. 보드는 `board.yml`.

| 층 | 파일 | 무엇을 |
|---|---|---|
| 규격 | `tests/test_pkg.py` | 패키지 이름·해시·서명·호환성 거부, cfg 파서, YOLO 디코드·NMS·레터박스 (13) |
| 흐름 | `tests/smoke.sh` | 컴파일(키·INT8·보고서 ≥0.9) → 서명 검증 → 설치 거부/허용 → 이벤트 → C 데몬 |
| 화면 | `tests/ui/checks.js` + `tests/ui/cdp.py` | **관리 화면의 모든 컨트롤을 실제 핸들러로 누르고 API 상태로 확인** (57) |

## 화면 점검 실행
```
python -m wsdk.daemon --source data/eval --port 8080 --autostart --report-url http://localhost:8090 &
python tests/ui/cdp.py http://localhost:8080 out/003_ObjectDetectionQ_2_640x384.wpk
```
헤드리스 Chrome을 DevTools 프로토콜로 띄워 페이지 안에서 `checks.js`를 실행한다. 파일 업로드는 진짜 `<input type=file>`에 File 객체를 넣어 change 이벤트를 쏘고, 영역은 캔버스에 pointerdown을 보낸다. 모든 확인은 화면 문구가 아니라 `/api/*` 응답으로 한다.

## 점검 항목 (핵심 화면, 2026-12-19)
핵심 화면은 **라이브·모델 두 페이지 + 문제 신고 버튼**뿐이다. 상태·이벤트·유지보수 탭, 영역·종류·시험 모드·마법사는 `web/index.full.html`에 보관하고, 현장에서 필요가 확인되면 하나씩 되살린다. API는 전부 남아 있다.

| 화면 | 컨트롤 | 확인 방법 |
|---|---|---|
| 공통 | 탭 2개, aria-current, 상태 칩(단어), EN/한 전환, 조치 배너(있을 때만) | DOM + `lang` |
| 라이브 | 스트림 시작/해제, 스냅샷, 실행 모델 범례 | 스트림 URL, `/snapshot.jpg` |
| 모델 | 잘못된 파일명 거부, 실제 .wpk 업로드, 재설치 시 이전 버전 보관·실행 유지, 통계 타일, 상태 단어, 프레임 처리 | `/api/models` |
| 모델 | 정지 / 시작 / 삭제 확인창·취소 | `state` |
| 신고 | 헤더 버튼 → 대화상자, 빈 내용 거부, 저장·전달, 리포트 .zip 링크 | `/api/feedback`, `/api/report.zip` |

## 아직 사람이 해야 하는 것
- 설치자 3명: 상자 열고 첫 검출까지 시간(마법사가 재 줌), SEQ.
- 태블릿 실물(터치, 햇빛)에서 라이브·영역 그리기.
- 보드에서 같은 화면 (`board_smoke.sh`가 API, 화면은 이 점검을 `DP_HOST`로 돌리면 됨).
