# 보드 팜 연계

`~/board-farm`의 책상 위 팜(10인치 랙, 관리형 PoE 스위치, USB-UART, labgrid, 미니 PC 호스트)에
**카메라 보드를 자리(place) 하나로 추가**한다. 새 팜을 만들지 않는다.

## 왜 카메라가 보드 팜에 잘 맞나
- IP 카메라는 원래 PoE 장치다. 다른 보드는 PoE HAT·스플리터가 필요하지만 카메라는 **랜선 하나로 전원·네트워크가 끝나고**, 스위치 포트 끄기 = 전원 리셋이다.
- 콘솔은 UART 3.3V(노바텍·아이닉스 모두). 팜의 USB-UART 어댑터 하나를 더 쓴다.
- 부팅은 플래시에서. CI는 NFS로 `aid`와 `.wpk`만 바꾸므로 플래싱이 없고 한 사이클이 2~3분이다. 펌웨어 전체를 시험할 때만 U-Boot TFTP 부팅(팜에 이미 있음).

## 자리 배치 (랙)
| 층 | 지금 계획 | 추가 |
|---|---|---|
| 1U | PoE 스위치 | 포트 5 = 노바텍 카메라, 포트 6 = EN683 카메라 |
| … | Orin, RPi5+Hailo, Radxa, SiFive | 그대로 |
| 1U | (추가 선반) | 카메라 모듈 보드 2대를 3D 프린트 브래킷으로. 렌즈는 랙 밖 테스트 차트(인쇄한 보행자·차량 사진)를 향하게 |
| 하단 | 미니 PC + USB 허브 | 미니 PC가 GitHub self-hosted 러너 + labgrid 코디네이터 + NFS/TFTP + 컴파일 서비스(Docker) |

**테스트 차트**가 중요하다. 카메라는 센서로 들어오는 영상을 쓰므로, 매번 같은 장면을 보여 줘야 수치가 비교된다. A4 두 장(차량·보행자)을 랙 뒤 벽에 붙이고 조명을 고정한다. 영상 파일 입력은 PC 시뮬에서만.

## 소프트웨어 연결
```
GitHub Actions (board.yml, 밤마다)
  └─ self-hosted 러너(미니 PC)
       ├─ docker nvt-sdk: make -C camera NVT=1          ← SDK는 호스트 경로 마운트
       ├─ 컴파일 서비스: target=nt98566 → ci.wpk
       ├─ labgrid-client -p nvt-nt98566 lock            ← 사람·다른 잡과 보드 공유
       ├─ pytest tests/board --lg-env tests/board/labgrid.yaml
       │     power.cycle() → 콘솔 로그인 → NFS에서 aid 복사·기동 → HTTP 스모크(board_smoke.sh) → perf_gate.py
       └─ 결과 아티팩트 + 기준 JSON 대비 게이트
```
- `tests/board_smoke.sh`는 PC 시뮬과 보드에 **같은 스크립트**를 쓴다. 오늘 PC에서 돌린 결과가 `tests/baselines/pc.json`.
- 보드 첫 측정 후 `python tests/perf_gate.py result.txt tests/baselines/nt98566.json --update`로 기준을 만든다.
- 사람이 보드를 쓸 때도 `labgrid-client lock`을 쓰면 밤 CI와 충돌하지 않는다. 콘솔은 `labgrid-client console`.

## 팜의 다른 보드가 주는 보너스
벤더 독립 구조 덕분에 팜의 보드들이 그대로 SDK의 시험 대상이 된다. 세연테크가 Hailo-15H·Jetson을 라인업에 둔 것과 같은 축이다.

| 팜 보드 | 툴체인 플러그인 | 백엔드 | 의미 |
|---|---|---|---|
| RPi5 + Hailo-8L | `ToolchainHailo` (Dataflow Compiler → .hef) | `backend_hailo.c` (HailoRT) | 20 TOPS급 프리미엄 라인 검증 |
| Jetson Orin Nano | `ToolchainTensorRT` (.engine) | Python 데몬 그대로(onnx/TensorRT EP) | AI 박스·브리지 제품 |
| Radxa QCS6490 | QNN/SNPE | 선택 | 참고용 |
| 카메라(노바텍, EN683) | 위 문서 | `backend_vendor_ai.c`, `backend_eyenix.c` | 본 제품 |

같은 `.wpk`(target만 다름)·같은 데몬 API·같은 `board_smoke.sh`가 다섯 보드에서 돌면, "벤더 종속 없음"이 문서가 아니라 밤마다 도는 테스트가 된다.

## 구매 목록에 더할 것
| 품목 | 수량 | 비고 |
|---|---|---|
| USB-UART(CP2102, 3.3V) | +2 | 카메라 2대 |
| 짧은 랜 케이블 | +2 | |
| 카메라 모듈 브래킷(3D 프린트) | 2 | 모듈 보드 42×42/38×38 |
| 테스트 차트 인쇄물 + 소형 LED 조명 | 1세트 | 조명 고정이 수치 안정의 핵심 |
| (선택) HDMI 캡처 | — | 카메라에는 불필요, RTSP가 있음 |

## 순서
1. PC 시뮬 기준 확보(완료: `tests/baselines/pc.json`).
2. 팜 1단계(RPi5로 전원·콘솔·부팅)가 끝나면 노바텍 카메라를 포트 5에 추가, `labgrid.yaml`의 IP·포트 채움.
3. `board.yml`을 수동 트리거로 1회 → 기준 JSON → 밤마다.
4. EN683 보드 포트 6. 그다음 Hailo 플러그인.
