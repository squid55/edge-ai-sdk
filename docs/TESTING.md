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

## 점검 항목 (2026-12-19, 57/57)
| 화면 | 컨트롤 | 확인 방법 |
|---|---|---|
| 공통 | 탭 5개, aria-current, 상태 칩(단어), 갱신 시각, EN/한 전환 | DOM + `lang` 속성 |
| 상태 | 카드 3개, 조치 필요 목록, 마법사 버튼 | `/api/health` 값과 일치 |
| 라이브 | 스트림 시작/해제, 영역·점수 토글, 스냅샷 | 스트림 URL 파라미터, `/snapshot.jpg` content-type |
| 모델 | 잘못된 파일명 거부, 실제 .wpk 업로드, 이전 버전 보관 | `/api/models` `has_prev` |
| 모델 | 종류 칩 끄기 / 모두 / 모두 해제 | `settings.classes` |
| 모델 | 영역 대화상자 → 3점 → 저장 → 이벤트에 영역 이름 → 삭제 | `settings.zones`, `/api/events` `zones` |
| 모델 | 시험 모드 → 이벤트 `test`, 시험 알람 → `alarm` 이벤트 + 결과 문구, 최소 점수 | `settings.test`, `/api/events` |
| 모델 | 정지 / 시작 / 롤백(확인창 문구 포함) / 삭제 확인창·취소 | `state`, `has_prev` |
| 이벤트 | 썸네일 그리드, 썸네일 로드, 모델·종류·시험 필터, 확대 | DOM + `/api/events?test=0` |
| 유지보수 | 버전 표, 리포트 .zip, 빈 신고 거부, 신고 저장·전달, SEQ, 오류 패널, 원시 로그 | `/api/report.zip`, `/api/feedback` |

## 아직 사람이 해야 하는 것
- 설치자 3명: 상자 열고 첫 검출까지 시간(마법사가 재 줌), SEQ.
- 태블릿 실물(터치, 햇빛)에서 라이브·영역 그리기.
- 보드에서 같은 화면 (`board_smoke.sh`가 API, 화면은 이 점검을 `DP_HOST`로 돌리면 됨).
