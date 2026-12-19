# 운영: 배포 · 유지보수 · 피드백

코드만큼 중요한 세 고리. 모두 코드에 끝단이 있고(아래 표), 사람이 도는 주기가 정해져 있다.

## 1. 배포

| 무엇 | 어떻게 | 끝단 |
|---|---|---|
| 데몬 버전 | `VERSION` 한 곳. 카메라 펌웨어 OTA에 포함. 관리 화면 상단과 `/api/health`에 표시 | `wsdk.__version__` |
| 패키지 호환성 | `manifest.format`(wpk/1), `target`, `backend`가 맞지 않으면 설치 거부. 규격을 바꾸면 format 번호를 올리고 데몬은 이전 번호를 1 세대 더 읽는다 | `pkg.verify` |
| 모델 교체 | 같은 id 업로드 → 이전 것은 `<id>.prev`로 보관, 실행 중이었으면 새 것을 바로 시작. 검증 실패 시 자동 복원 | `Engine.install` |
| 롤백 | `POST /api/models/<id>/rollback` 한 번. 재시작 없음 | `Engine.rollback` |
| 컴파일 서비스 | Docker 이미지 태그 = VERSION. `deploy/docker-compose.yml`. 고객 키는 `data/keys.txt`(이미지 밖) | `deploy/` |
| 릴리스 절차 | `make test` 통과 → CHANGELOG 항목 → VERSION 올림 → 태그 → 이미지 빌드 → 시범 카메라 1대 24시간 → 전체 | `CHANGELOG.md` |

## 2. 유지보수

| 무엇 | 어떻게 | 끝단 |
|---|---|---|
| 살아 있나 | `GET /api/health`: 버전, 가동 시간, 마지막 프레임 경과, 모델별 상태·지연, 오류 수, `ok` | 관리 화면 상단 띠(5초마다) |
| 무슨 일이 있었나 | `GET /api/diag`: health + 최근 오류 100건 + 최근 이벤트 50건 + 설정. 고객 문의 때 이 JSON 하나를 받는다 | `Engine.diag` |
| 지켜볼 숫자 | 모델별 `infer_ms`(기준치 대비 1.5배면 조사), `frame_age_s`(2초 넘으면 영상 경로 문제), `errors` 증가, 설치 실패율 | health |
| 로그 | 데몬 stdout(`[aid] ERROR …`) → 카메라 syslog. 서비스 `[compile]`, `[feedback]` → docker logs | |
| 주기 | 매일: health 대시보드 훑기(시범 운영 중엔). 매주: 피드백 분류 회의 30분. 매달: 오류 상위 3개 근본 원인 | |

## 3. 피드백 루프

```
사용자 ─[문제 신고 버튼]─▶ 카메라 feedback/<ts>/ (코멘트·종류·diag·스냅샷)
                                 │ --report-url 설정 시
                                 ▼
                      컴파일 서비스 /feedback 수신함 (feedback/inbox/*.json, status=new)
                                 │ 매주
                                 ▼
             분류: detection / performance / install / usability / other
             → 재현 가능? (스냅샷 + 모델 + 최근 이벤트가 같이 오므로 대부분 가능)
             → 수정 → CHANGELOG에 "신고 <ts> 반영" → 다음 릴리스 → 신고자에게 알림(contact)
```

- 신고 버튼은 **한 번 누르면 끝**이어야 한다. 사용자에게 로그를 찾아 달라고 하지 않는다. 그래서 diag와 스냅샷을 자동 첨부한다.
- 서비스가 없거나 끊겨도 카메라에 남는다(`forwarded:false`). 나중에 `/api/feedback`에서 꺼낼 수 있다.
- 분류 목록은 `GET /feedback`. 처리한 것은 JSON의 `status`를 `done`으로 바꾸고 CHANGELOG에 적는다.
- 개선의 우선순위는 **같은 종류 신고의 수 × 카메라 대수**. 한 명이 크게 불편한 것보다 열 대에서 조용히 반복되는 것을 먼저.

## 4. 지금 빠진 것 (제품 단계)

- 자동 수집 지표(옵트인): 모델 로드 수, 실패율, 지연 분포를 하루 1회 서비스로. 신고 없이도 추세를 본다.
- 신고 처리 상태를 관리 화면에서 보여 주기(접수 → 수정 중 → 반영 버전).
- 카메라 다수 운영용 대시보드(health를 모아 보는 페이지).
