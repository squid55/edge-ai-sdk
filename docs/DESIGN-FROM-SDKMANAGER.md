# NVIDIA SDK Manager에서 가져온 설계 (2026-12-19)

출처: `~/nvidia/research/01-sdkmanager-flash-flow.md`(로컬 설치본·로그·공식 문서 조사), `HANDOFF.md`. 그 보고서의 "설계에 바로 가져갈 것 7가지"를 우리 도구(모델 → 카메라 패키지)에 대응시킨 표.

| # | SDK Manager | 우리 도구 | 상태 |
|---|---|---|---|
| 1 | 플래시 로직을 재구현하지 않고 BSP의 `nvsdkmanager_flash.sh` 한 줄에 위임 | 벤더 툴체인은 `WSDK_TC_<TARGET>` 명령 템플릿으로 호출, 로그는 `jobs/<id>.log` | 구조 있음, 노바텍 툴체인은 미입수 |
| 2 | 응답 파일 `.ini` 세 섹션이 GUI 다이얼로그·CLI 플래그와 1:1. CLI는 **최종 명령줄을 출력** | `[model] [camera] [after]` `.ini`. 터미널 `--export-response-file`/`--response-file`, Imager "응답 파일 내려받기"·"명령줄 복사". 터미널은 "다시 실행:" 한 줄 출력 | 완료 |
| 3 | 장치 탐지 2단계: USB VID/PID → EEPROM으로 모듈 확인. hwdata JSON이 메뉴를 만듦 | LAN 자동 감지(UDP) → 카메라가 알려 준 `target`으로 대상 자동 선택, 불일치면 경고. 대상 메뉴는 `toolchains.TARGET_INFO` 한 곳 | 완료 |
| 4 | 컴포넌트 = 스크립트 하나, pty 실행, 단계 문자열로 진행률, 컴포넌트별 로그 | 파이프라인 progress 훅 → 터미널 4단계 스피너, Imager 체크 목록. 벤더 툴체인 stdout/stderr 보존 | 완료 |
| 5 | 플래시 후 192.168.55.1로 SSH해 설치, "waiting for target boot-up" | 설치 후 **첫 프레임 처리 확인**(20초 안에 `frames>0`)이 돼야 완료. 안 되면 영상 입력 확인 안내 | 완료 |
| 6 | 매니페스트(sdkml1→2→3)로 다운로드·설치 명령 결정 | 해당 없음(내려받을 것이 없음). 툴체인 버전 매니페스트는 노바텍 툴체인이 생기면 | 보류 |
| 7 | Windows는 WSL2 + usbipd | Imager·터미널은 Python + 브라우저라 Windows 네이티브. 카드 목록만 OS별 분기 | 해당 |

그 밖에 가져온 것: `--list-connected` → `--list-cameras` / `python -m wsdk.discover`; `--export-logs` → 지원 묶음 zip(잡 기록 + 환경 + 툴체인 로그, **모델 제외**), 터미널 `--export-logs DIR`과 Imager 링크 양쪽; STEP 04 요약의 "Export Debug Logs"가 실패 화면에도 있는 점.

가져오지 않은 것: Electron(우리는 로컬 Python 서버 + 브라우저), DevZone 로그인(라이선스 파일로 대체), sqlite 상태 DB(`~/.wisecon/last.json`과 `jobs/`로 충분).
