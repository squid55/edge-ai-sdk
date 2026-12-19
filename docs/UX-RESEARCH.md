# 사용자 환경(UX) 자료 조사

2026-12-19. 목적: "사용자가 불편을 느끼지 않는" 관리 화면·컴파일 서비스를 만들기 위해 무엇을 참고할지 정한다.
세 갈래로 조사했다: ① 카메라·NVR 관리 UI 사례, ② 모델 컴파일·배포 서비스 UX, ③ 원칙·디자인 시스템·현장 조건.
출처 중 IPVM과 UniFi 도움말은 접근이 막혀(403) 반영하지 못했다. "미확인"은 검색 요약만 본 것.

## 1. 카메라·NVR 관리 UI에서 배울 것

| 제품 | 따라 할 패턴 | 사용자 불만 |
|---|---|---|
| **Axis** (AXIS OS, Object Analytics) | 시나리오 카드 + 마법사(유형 선택 → 영역 그리기 → 객체 선택). 객체는 사람/차량(차·버스·트럭·자전거). 포함 영역 다각형(최대 10점) + 제외 영역 5개. 라이브 오버레이 색 = 클래스(사람 빨강, 차량 파랑). **"Test alarm" 버튼**으로 사람이 카메라 앞을 지나지 않아도 연동을 확인. 고정 상단 메뉴: Status / Video / Audio / Recordings / Apps / System / Maintenance & troubleshoot / Analytics. 전문가용 탈출구 "Plain config". 서버 리포트 다운로드 한 곳. **민감도 슬라이더·신뢰도 숫자를 노출하지 않음** | 메뉴 약 100항목·25그룹으로 길다. 오버레이가 녹화에 구워진다. 롤백이 문서에 없다 |
| **UniFi Protect** | 스마트 감지 영역(영역마다 객체 종류·민감도 따로). 영역이 없으면 전체가 기본. 이벤트 썸네일에 사람/차량/동물 칩. 콘솔 "Support File" 한 번 다운로드. 로그가 며칠 뒤 사라지니 재시작 전에 받으라는 경고 | 나뭇잎·전조등·벌레 오탐 → 영역 민감도 낮추라는 안내가 제3자 블로그에만. 클라우드 계정 의존은 현장 장비에 부적합 |
| **Frigate** (오픈소스, UI 호평) | Review 화면 3단 토글: Alerts(진홍)/Detections(주황)/Motion(노랑) + 미확인 개수. 썸네일 카드 + 세로 타임라인, 호버로 미리보기. 카메라·날짜·라벨·영역·확인 여부 필터. 라이브 위에 마스크·영역 편집기(이름 있고 켜고 끌 수 있음). **Debug 뷰**: 모션 박스(빨강)·검출 영역(초록) = "AI가 보는 것" 미리보기 | 모션 마스크 vs 객체 마스크 구분이 어렵다. 서브스트림 해상도 안 맞으면 영역이 어긋남. YAML 유산으로 기능이 문서에만 있음 |
| **Synology SS** | 웹·데스크톱·VisualStation이 한 모델 공유. 브라우저 한계(레이아웃당 36채널)를 명시 | 업데이트 회귀로 Reolink 스트림이 깨졌는데 **롤백 불가**(이전 버전 설치 거부). 카메라당 라이선스 $50 |
| **Reolink** | "아주 단순해서 쓰기 쉽다"는 평. 사람/차량/반려동물 토글 + 민감도 + 영역 | 모바일 앱에 없는 설정이 웹에만 있음. 새·벌레 오탐 |
| **Hikvision/Dahua** | IE 플러그인에서 "no plug-in" HTML5로 이전 공식화. "Configuration check" 페이지 | 플러그인 설치 요구, Chrome 흰 화면, 설정하려고 IE 깔린 옛 PC 필요. 자체 서명 인증서 경고 |

**AI 설정을 비전문가에게 보여 주는 방식**: 시나리오·영역·객체 종류가 전부이고 **신뢰도 숫자는 숨긴다**(Axis). Frigate만 Debug 뷰에서 점수를 노출. 민감도 미리보기를 1급 기능으로 둔 제품은 없다 → 우리가 차별화할 자리.

**상태·진단**: "지원팀에 보낼 리포트 다운로드" 버튼이 한 곳(Axis 서버 리포트, UniFi Support File) + 로그가 휘발성이라는 경고.

**임베디드 웹 제약(출처 기반)**: 플러그인 금지, 외부 라이브러리 최소(Axis가 옛 UI를 버린 이유), 브라우저 한계 명시, 자체 서명 HTTPS 안내 필요, 오버레이는 한 스트림 해상도에만.

### 빈도순 15개 패턴
1. 라이브 위에 포함·제외 다각형 그리기 (Axis, UniFi, Frigate, Reolink)
2. 클래스 색 오버레이 + 켜기/끄기 토글 (Axis, Frigate)
3. 모델 라벨이 아닌 평이한 이름의 클래스 선택기 (Axis, UniFi, Reolink)
4. 썸네일 이벤트 목록 + 클래스 칩 + 확인/미확인 (Frigate, UniFi)
5. 영역·시나리오별 민감도 (UniFi, Reolink)
6. **Test alarm 버튼** (Axis)
7. 지원 리포트 다운로드 한 곳 + 로그 휘발 경고 (Axis, UniFi)
8. 전문가용 Debug/Raw 뷰는 토글 뒤에 (Frigate, Axis)
9. 첫 설정 마법사 (Axis, Reolink)
10. 플러그인 없는 HTML5 라이브 (Hanwha, Hikvision, Axis)
11. 이름 있는 마스크·영역 (Frigate)
12. 카메라·날짜·라벨·영역 필터 (Frigate)
13. 고정된 "유지보수·문제해결" 구역 (Axis)
14. 전문가 탈출구(Plain config, YAML)는 주 흐름과 분리 (Axis, Frigate)
15. 브라우저·스트림 해상도 한계를 보이는 곳에 (Synology, Frigate, Axis)

## 2. 모델 컴파일·배포 서비스에서 배울 것

| 제품 | 배울 점 | 피할 점 |
|---|---|---|
| **Qualcomm AI Hub** | Upload → Compile → **실제 장치에서 Profile** → Download. 잡마다 짧은 ID와 URL(`aihub.qualcomm.com/jobs/jgl3yqr2g`), 상태 라벨("Results Ready"), 장치, 시각. 컴파일/프로파일/추론이 별도 잡이라 실패가 단계별로 격리. 상태(provisioning/running/success/failed)가 명시적, 멈춘 잡은 서버가 실패 처리 | 잡 페이지가 JS 렌더라 상세 레이아웃은 직접 가입해 확인 필요 |
| **Google Coral 컴파일러** | 결과 요약 문장이 명확: "On-chip memory 4.21 MiB / 6.91 MiB, Off-chip 0 B"(0이면 다 들어감). `--show_operations`로 연산마다 "Edge TPU / CPU" 매핑. **런타임 버전 불일치 오류가 모범**: "Package requires runtime version (12), newer than this runtime (10)" + 버전 대응표 | 실패 시 "지원팀에 메일" 수준. 정확도는 안 알려 줌. 저장되는 잡 기록이 없어 비교·링크 불가 |
| **Hailo DFC** | parse → optimize(양자화) → compile(HEF) → evaluate. 레이어별 SNR 차트, 10 dB 미만 표시 | **SNR이 좋아도 정확도가 무너진 사례**(MobileNetV3) → 레이어 지표는 진단일 뿐, **작업 수준 float vs INT8 비교가 헤드라인**이어야 함. 오류 해석이 커뮤니티 포럼에 산다 |
| **Edge Impulse** | Model testing 페이지(혼동 행렬) + **Live classification**(연결된 장치·폰으로 브라우저에서 즉시 시험). 임계값은 이름 있는 컨트롤 + 도움말 + **모델에서 유도한 추천값**. Deployment에서 RAM/ROM/지연을 타깃별로, **float32/int8 토글로 나란히 비교** | |
| **Roboflow** | 버전마다 "View Evaluation"(혼동 행렬 + 잘/못 맞춘 이미지 클러스터). 모델 주소 `project/version`. Inference server가 하드웨어에 맞는 이미지 자동 선택 | |
| **Axis 모델 변환** | SoC별 변환 경로를 한 페이지에(ARTPEC-8/9 → INT8 tflite, CV25/75 → .bin). `larod-client`로 장치 벤치마크 | 호스팅 컴파일 서비스 없음, 미지원 연산 진단·정확도 검사 문서 없음 → **우리 서비스가 명확히 나은 지점** |
| **NVIDIA TAO/DeepStream** | | 내보내기가 TensorRT·DeepStream 버전에 묶임. 캘리브레이션 캐시 없으면 **조용히 FP16으로 강등**. 오류가 TensorRT 원문("Unsupported operation _BatchTilePlugin_TRT") |
| **Apple Core ML/Xcode** | 실제 장치 성능 리포트: 로드·예측 시간 + 레이어별 실행 유닛(채운 체크 = 실행, 빈 체크 = 지원하나 미선택, 다이아 = 미지원) | "ANE 지원인데 GPU/CPU로 돌아감" 이유 없음 → **폴백 이유를 항상 설명** |

### 컴파일+배포 UX 12개 패턴(순서대로)
1. **컴파일마다 불변 잡 페이지 + 짧은 ID·URL** (상태 배지, 모델명·버전, 타깃, 컴파일러 버전, 시각, 요약). 지원 메일과 카메라 관리 화면에서 링크.
2. **판정 배너 먼저**: PASS / WARN / FAIL + 이유 한 문장. 아래에 "N/M 연산이 NPU, K개 CPU".
3. **사용자 데이터 기준 float vs INT8 정확도 차**를 지연보다 위에. 출력별(클래스·박스)로.
4. 장치 지연(중앙값·p95, 실행 횟수·조건)과 메모리(사용/가용, Coral 식) + 뜻 한 문장.
5. 연산 표에 **이유 열**("이 SoC는 dilation 미지원") + 제안. 접힘, CPU 폴백 먼저.
6. 레이어별 양자화 표(SNR/오차, 최악 몇 개 강조), 접힘, CSV 다운로드. 10 dB는 힌트일 뿐.
7. 실패 메시지는 고정 형식: 무엇이(연산·입력 이름·노드) / 왜 / 어떻게 / 문서 링크. 사용자 몫 vs 우리 몫 구분. **큐 전 사전 점검**(opset, 입력 형상, 동적 차원)은 수 초 안에 실패. 폴백은 절대 조용히 하지 않음.
8. **믿기 전에 시험, 두 곳에서**: 웹에서 이미지·짧은 클립 올려 float/INT8 박스 나란히; 카메라에서 켜기 전 "시험 모드". 임계값은 이름·도움말·추천 기본값.
9. 패키지 계약: 모델 + 매니페스트(이름·버전·SoC·컴파일러 버전·입력·라벨·임계값·캘리브레이션 해시) + 리포트. 불일치 거부 메시지에 **두 버전을 모두 표기**(Coral 식).
10. 버전·롤백: `name:version`, 여러 개 설치·슬롯당 하나 활성, 이전 버전 보관, 롤백 버튼 하나, 누가 언제 설치했는지.
11. 자격 증명: 토큰 페이지(한 번만 표시, 이름, 폐기, 마지막 사용) + 토큰 옆에 복붙 curl. CLI와 웹이 같은 잡 ID 공유. `wait`/`status`는 실패 시 0이 아닌 종료.
12. 문서는 "5단계 + 샘플": 토큰 → 샘플 ONNX curl → 잡 URL → 다운로드 → 카메라 설치. **일부러 망가뜨린 샘플**도 제공해 오류와 해결을 미리 보게. 버전 호환표.

반(反)패턴: 조용한 정밀도·CPU 강등, 툴체인 버전 묶임, 레이어 지표만 있고 정확도 없음, "지원팀에 메일", "지원되지만 미사용" 이유 없음, 오류 해석이 포럼에, 저장 안 되는 텍스트 리포트, 수동 변환·벤치.

## 3. 원칙·디자인 시스템·현장 조건

**휴리스틱(Nielsen, Shneiderman) 적용**
- 상태는 색만이 아니라 **단어 + 아이콘**. 라이브 패널마다 "갱신 12:04:31 (8초 전)", 오래되면 주황. 연결 끊긴 장비는 "마지막 응답 10분 전"이지 "OK"가 아님.
- 오류 예방: 인라인 검증, 유효·변경 전까지 Apply 비활성, 적용 전 변경 diff.
- 되돌리기: 네트워크 변경은 **"60초 안에 확인 없으면 복원"**(모니터 해상도 변경 패턴). 펌웨어 전 설정 내보내기. 되돌릴 수 있는 것은 확인창 대신 Undo.
- 파괴적 행동: 버튼에 대상과 결과를 쓴다("SD 카드 지우기(모든 녹화)"). 타이핑 확인은 공장 초기화·포맷에만. 빨강은 여기에만.
- 점진적 공개: 기본(라이브·네트워크·시간·상태) / 고급(코덱·ISP·NPU). 설치자가 첫날 쓰는 건 숨기지 않음.
- 저장 바 하나로 통일("변경 N개 미저장"), 용어는 매뉴얼·API와 동일, 입력 옆에 단위·범위.

**산업 HMI(ISA-101, ISA-18.2)에서 가져올 것**: 평소 **회색, 색은 이상에만**. 정상 95%가 초록인 표는 소음. 심각도순 정렬 + 상단 요약("3 오프라인, 1 저하, 24 정상"). 값 옆 스파크라인 + 정상 범위. 모든 알림에 **조작자 행동**이 있어야 하고, 플래핑은 히스테리시스·디바운스, 심각도 3단계 이하, "조치 필요" 목록과 이벤트 로그 분리. 가져오지 말 것: 어두운 관제실 룩, 24시간 상주 가정.

**디자인 시스템(카메라에서 직접 서빙 조건: 단일 파일, CDN 없음, 빌드 없음)**

| 후보 | 적합 | 메모 |
|---|---|---|
| **Pico.css** | **카메라 페이지 1순위** | 클래스 없는 시맨틱 CSS, `prefers-color-scheme`/`data-theme` 다크, 10~15 kB gzip(실측 필요), 일반 표. 배지·정렬은 직접(약 100줄). MIT |
| Open Props | 토큰 층 | CSS 변수만. MIT |
| Web Awesome | 운영 대시보드용 | 웹 컴포넌트(배지·다이얼로그·탭), 셀프호스트 가능하나 카메라엔 무거움. Font Awesome 셀프호스트 필요 |
| Shoelace | 신규엔 비권장 | Web Awesome으로 승계(sunset) |
| Tabler | 대시보드용 | Bootstrap 기반, 표·상태점·다크 좋음, 카메라엔 무거움 |
| Carbon / Fluent 2 / Primer | 패턴 참고만 | 빌드·런타임 필요. Carbon = 데이터 밀집 표·다크, Primer = 상태 라벨·빈 상태 패턴 |

한국어 폰트·i18n은 어느 것도 안 줌 → JSON 문자열표 + `lang` 직접.

**접근성·현장**: 본문 대비 4.5:1(햇빛은 7:1 목표), **밝은 테마 기본**(다크는 햇빛에 씻김), 16 px 이상·얇은 굵기 금지. 터치 44 px·간격 8 px. `:focus-visible` 링, Esc 닫기. 빨강/초록 의존 금지 → 파랑/주황/회색(Okabe-Ito) + 아이콘 + 단어. 태블릿 1280×800·800×1280 모두 시험, 900 px 아래 1열, IP 입력에 `inputmode`, 저장 바는 하단 고정.

**한국어+영어**: 영어가 20~30% 길다 → 고정폭 버튼 금지, 긴 언어로 시험. `word-break: keep-all` + `overflow-wrap: anywhere`(MAC·URL). 시각은 `Intl.DateTimeFormat`, 로그는 ISO + 시간대 명시, **"시계 미설정" 경고**(카메라 장애의 흔한 원인). 표는 `tabular-nums`. 폰트는 **시스템 폰트 기본**(Malgun Gothic, Apple SD Gothic Neo, Noto Sans CJK KR, system-ui). 전체 한글 폰트는 수 MB라 카메라 플래시에 부적합; 꼭 필요하면 Pretendard 서브셋 1굵기만.

**마이크로카피(Material, GOV.UK)**: 오류 = 무엇이 / 왜 / 어떻게("IP를 저장하지 못했습니다. 게이트웨이가 서브넷 밖입니다. 192.168.1.x로 바꾸세요"). 빈 상태 = 이유 + 행동 하나. 확인 = 동사+대상+결과("카메라 재시작. 라이브가 약 40초 멈춥니다"). 성공 = 결과 + 적용 시점("저장됨. 재시작 후 적용"). 긴 작업 = 단계·진행률·"전원을 끄지 마세요"·예상 시간. 문장형 대소문자, 능동태, 같은 것엔 같은 말.

**불편을 숫자로**: SUS(10문항, 평균 68, 8~12명/회, 릴리스마다 설치자 대상), SEQ(작업 직후 7점 한 문항, 기준 약 5.5), **첫 검출까지 시간**(전원 → 라이브 → 첫 객체)을 온보딩 헤드라인 지표로, 작업당 오류 수. 제품 내: 원클릭 신고 + 자동 첨부(버전·모델·가동시간·로그 200줄·네트워크·비밀 제거 설정) + **첨부 내용을 보여 주고 끌 수 있게**, 웃음/찡그림 평가, 리포트 ID 표시, 인터넷 없으면 자동 전송 없음.

## 4. 지금 화면 평가 (체크리스트 10항)

| # | 항목 | 지금 | 조치 |
|---|---|---|---|
| 1 | 상태는 아이콘+단어, 정상은 회색 | ✗ 초록/빨강 점만 | 단어 추가, 정상 회색 |
| 2 | 라이브 패널마다 갱신 시각·지연 경고 | ✗ | SSE 끊기면 주황 "n초 전" |
| 3 | 네트워크 변경 확인-타임아웃 | 해당 없음(아직 네트워크 설정 없음) | 설정 추가 시 |
| 4 | 파괴적 버튼에 대상·결과 | △ "삭제"만 | "002 ObjectDetection 삭제(이전 버전도 지움)" |
| 5 | 인라인 검증·미저장 바 | 해당 없음 | 임계값 편집 추가 시 |
| 6 | 대비 4.5:1·포커스 링 | ✗ 어두운 테마 기본, 회색 글씨 | 밝은 테마 기본, 다크는 OS 설정 |
| 7 | 터치 44 px, 태블릿 1열 | ✗ 작은 버튼, 2열 고정 | |
| 8 | 한/영 둘 다, keep-all, 시간대 | ✗ 한국어 하드코딩 | 문자열표 |
| 9 | 오류·빈 상태·성공 문구 what/why/do, 첫 검출까지 문서 없이 | ✗ 빈 상태 없음, 업로드 실패 시 alert | |
| 10 | 원클릭 신고 + 첨부 확인, SUS/SEQ | △ 신고 있음, 첨부 내용 안 보여 줌 | 첨부 체크박스, 신고 후 SEQ 한 문항 |

10항 중 통과 0, 부분 2, 해당 없음 2. 기능 확인용 페이지이지 제품이 아니다.

## 4b. v2 재평가 (0.3.0)

| # | 항목 | v2 |
|---|---|---|
| 1 | 상태 아이콘+단어, 정상 회색 | ✓ |
| 2 | 갱신 시각·지연 경고 | ✓ (상단 "갱신 n초 전", 15초 넘으면 주황) |
| 3 | 네트워크 변경 확인-타임아웃 | 해당 없음 |
| 4 | 파괴적 버튼에 대상·결과 | ✓ 확인창 |
| 5 | 인라인 검증·미저장 바 | △ 설정은 즉시 저장(미저장 상태 없음), 업로드 파일명 사전 검증 |
| 6 | 대비·포커스 링 | ✓ Pico 기본(밝은 테마, 포커스 링) |
| 7 | 44 px, 태블릿 1열 | ✓ (800px 세로 확인) |
| 8 | 한/영, keep-all, 시간대 | ✓ 문자열표, 시계 상태 표시 |
| 9 | 오류·빈 상태·성공 문구 | ✓ what/why/do, 빈 상태 문구, 컴파일 오류 고정 형식 |
| 10 | 원클릭 신고 + 첨부 확인, SEQ | ✓ |

첫 설정 마법사 추가(0.3.0): 5단계, 첫 검출까지 시간 자동 측정(헤드리스 시험에서 7초). 남은 것: 이벤트 "확인함" 상태, 설치자 측정(⑥).

## 5. 결정과 다음 단계

**결정**
- 카메라 페이지: **Pico.css + 자체 CSS 변수**, 시스템 한글 폰트, 밝은 테마 기본. 단일 HTML, 외부 요청 0.
- 정보 구조(Axis식 고정 메뉴, 적게): **상태 · 라이브 · 모델 · 이벤트 · 유지보수**.
- AI 설정은 시나리오 언어로(객체 종류 선택, 영역 그리기, 시험 모드). 신뢰도 숫자는 "고급" 뒤로.
- 컴파일 서비스: 잡 페이지(ID·URL·판정 배너·정확도 차 → 지연 → 연산표 → 레이어표), 사전 점검, 고정 형식 오류.
- 측정: 첫 검출까지 시간, SEQ 한 문항(신고 후), SUS 릴리스마다.

**다음 단계(순서)**
1. 관리 화면 v2 뼈대: 5메뉴, Pico, 상태 단어·갱신 시각, 44 px, 한/영 문자열표. (CC 1~2시간)
2. 모델 카드 → 시나리오 카드: 객체 종류 체크(사람·차량·…), 영역 그리기(캔버스 다각형), **시험 모드**(오버레이만, 이벤트 발행 안 함), Test alarm.
3. 이벤트 탭: 썸네일 + 클래스 칩 + 필터.
4. 유지보수 탭: 버전·롤백·리포트 다운로드·신고(첨부 확인) 한 곳.
5. 컴파일 서비스 잡 페이지 + 사전 점검 + 오류 형식.
6. 설치자 3명에게 "박스 열고 첫 검출까지" 시간 측정 + SEQ.

## 출처
Axis: https://help.axis.com/axis-os-web-interface-help · https://help.axis.com/en-us/axis-object-analytics · https://developer.axis.com/computer-vision/on-device/dlpu-model-conversion/
UniFi: https://blog.ui.com/article/introducing-unifi-protect-6-2 · Frigate: https://docs.frigate.video/usage/review · https://docs.frigate.video/configuration/masks
Synology: https://www.synology.com/en-eu/dsm/7.4/software_spec/surveillance_station · Hikvision: https://supportusa.hikvision.com/support/solutions/articles/17000107875
Qualcomm: https://workbench.aihub.qualcomm.com/docs/hub/compile_examples.html · Coral: https://coral.ai/docs/edgetpu/compiler/ · Hailo: https://community.hailo.ai/t/accuracy-loss-after-hailo-compilation-step/18722
Edge Impulse: https://docs.edgeimpulse.com/studio/projects/model-testing · https://docs.edgeimpulse.com/docs/edge-impulse-studio/eon-tuner · Roboflow: https://docs.roboflow.com/models/evaluate/evaluate-trained-models
NVIDIA: https://forums.developer.nvidia.com/t/198422 · Apple: https://developer.apple.com/videos/play/wwdc2022-10027
Nielsen: https://www.nngroup.com/articles/ten-usability-heuristics/ · ISA-101: https://www.isa.org/web/acom/article/the-high-performance-hmi · https://control.com/technical-articles/going-gray/
WCAG 2.2: https://www.w3.org/TR/WCAG22/ · Pico: https://picocss.com · Pretendard: https://github.com/orioncactus/pretendard
Material 글쓰기: https://m3.material.io/foundations/content-design/style-guide · GOV.UK: https://design-system.service.gov.uk/components/error-message/
SUS/SEQ: https://measuringu.com/sus/ · https://measuringu.com/seq10/
