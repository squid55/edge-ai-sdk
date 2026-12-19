# .wpk 패키지 규격 v1

tar.gz. 파일명 `NNN_Name_V_WxH.wpk` (NNN 슬롯 번호, Name 영숫자, V 버전, WxH 입력 크기).

| 멤버 | 필수 | 내용 |
|---|---|---|
| `manifest.json` | ○ | 아래 |
| `model.onnx` / `model.bin` / `model.nvtm` | ○ (하나) | 백엔드별 모델. onnx=PC 시뮬, bin=노바텍 `nvt_model.bin` |
| `model.cfg` | ○ | key=value. 전·후처리 파라미터 (`wsdk/pkg.py` 머리말 참조) |
| `labels.txt` | ○ | 클래스 이름, 줄 번호 = 클래스 번호 |
| `postproc.py` / `postproc.so` | △ | OPERATION=CUSTOM 일 때. `decode(outputs, cfg, labels, geom, size)` |

manifest.json:
```json
{"format":"wpk/1","name":"ObjectDetection","version":1,"index":2,
 "backend":"onnx|vendor_ai|vendor_ai3","target":"pc|nt98566|nt98530|...",
 "input":{"width":640,"height":384},"operation":"YOLO","classes":80,
 "created":"...","compile":{"toolchain":"...","quantized":true,"report":{...}},
 "files":{"model.onnx":{"sha256":"...","bytes":123}, ...},
 "signature":{"alg":"hmac-sha256","key_id":"cust-01","value":"hex"}}
```

- 설치 전 검증: 멤버 경로 안전성, 모든 파일 해시, 모델 파일 존재, (키가 설정돼 있으면) 서명.
- 서명 대상: `files` 항목을 이름순으로 `name:sha256\n` 이어 붙인 바이트열. v1은 HMAC-SHA256(고객 비밀키); 제품에서는 ed25519(고객 개인키 서명, 카메라에 공개키).
- 호환성: 카메라는 `backend`와 `target`이 자기 것과 맞지 않으면 설치를 거부한다.
