# CI/CD 추천안

두 줄기로 나눈다. **PC에서 되는 것은 전부 PR마다**, **보드가 필요한 것은 사내 러너에서 밤마다**. 배포는 태그 한 번으로 이미지·릴리스가 나오고, 카메라에는 OTA 채널로 단계 배포한다.

## 1. 저장소와 브랜치
- 저장소 하나(이 레포). `main` 보호, PR 필수, CI 녹색이어야 머지.
- 버전은 `VERSION` 한 곳. 태그 `vX.Y.Z` = VERSION (릴리스 잡이 대조한다).
- 벤더 SDK는 레포에 넣지 않는다. 사내 러너의 경로(`$NVT_SDK`)와 Docker 이미지 `nvt-sdk`로만 쓴다.

## 2. PR마다 (GitHub-hosted, 5~8분) — `.github/workflows/ci.yml`
| 단계 | 잡는 것 |
|---|---|
| 규격 테스트 (`tests/test_pkg.py`) | 패키지 빌드·검증·서명·호환성 거부, cfg 파서, YOLO 디코드 |
| C 데몬 mock 빌드 + 1회 실행 | 데몬 골격이 깨지지 않았는지, 출력 JSON 형식 |
| 전체 고객 흐름 (`tests/smoke.sh`) | 컴파일(키·양자화·보고서) → 서명 검증 → 설치 거부/허용 → 이벤트 → C 데몬. **양자화 보고서 일치율 < 0.9 이면 실패**로 두어 툴체인 회귀를 잡는다 |
| Docker 이미지 빌드 | 컴파일 서비스가 항상 빌드되는지 |

## 3. 밤마다 보드 (self-hosted, 사내 PC) — `.github/workflows/board.yml`
- 이 PC가 러너. 라벨 `board, nt98566`(EN683 보드가 붙으면 `en683` 라벨 러너 추가). 이미 있는 것: `nvt-sdk` 컨테이너, NFS 공유, TFTP.
- 순서: SDK 컨테이너에서 `make NVT=1` → 컴파일 서비스로 칩용 wpk → NFS로 복사·재시작 → **PC 시뮬과 같은 API로 같은 스모크** → 성능 게이트(기준 JSON 대비 지연 +20% 또는 일치율 −2%p면 실패) → 결과 아티팩트.
- 기준값 파일 `tests/baselines/<target>.json`은 사람이 올린다(의도한 변화만 기준이 바뀌게).

## 4. 배포
| 대상 | 방법 |
|---|---|
| 컴파일 서비스 | 태그 → `ghcr.io/.../compile:X.Y.Z` → 사내 서버에서 `docker compose pull && up -d`. 롤백 = 이전 태그로 `up` |
| 카메라 데몬 | 펌웨어 OTA에 포함. 채널 3단계: `dev`(벤치 보드) → `pilot`(고객 5~10대, 1주) → `stable`. health의 `errors`와 피드백 수신함이 조용하면 다음 채널 |
| 모델 패키지 | 고객이 직접 업로드(지금) → 제품 단계에서는 서비스가 카메라 그룹에 푸시, 카메라는 `.prev` 보관으로 즉시 롤백 |

## 5. 피드백과 연결
- 수신함(`/feedback`)의 신고에 `status: fixed-in: X.Y.Z`를 적으면 릴리스 노트 생성 때 모은다(`generate_release_notes` + 라벨).
- 신고에서 재현된 케이스는 `tests/fixtures/`에 이미지·기대 박스로 추가 → 회귀 테스트가 자라는 구조.

## 6. 안 하는 것
- PR마다 보드 테스트(느리고 보드 1대 경쟁). 밤마다 + 수동 트리거로 충분.
- 벤더 툴체인 바이너리를 CI 이미지에 굽기(라이선스). 러너 호스트 경로 마운트.
- 모델 학습을 CI에서(고객 몫).

## 지금 레포에 있는 것 / 만들 것
있음: `ci.yml`, `board.yml`, `tests/smoke.sh`, Dockerfile, VERSION.
만들 것: `tests/test_pkg.py`(규격 단위 테스트), `tests/fixtures/`(샘플 패키지 디렉터리·ONNX), `tests/board_smoke.sh`, `tests/perf_gate.py`, `tests/baselines/nt98566.json`(보드 첫 측정 후).
