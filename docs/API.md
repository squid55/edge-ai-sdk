# API

## 카메라 데몬 (aid)
| 메서드 | 경로 | 내용 |
|---|---|---|
| GET | `/api/models` | 설치 모델 목록, 상태, 통계 |
| POST | `/api/upload?name=<file>.wpk` | 본문=파일. 검증 후 설치(기존 동일 id는 교체) |
| POST | `/api/models/<id>/start` `stop` `remove` | 실행 제어. 재시작 없음 |
| GET | `/events` | SSE 메타데이터 |
| GET | `/stream.mjpg` `/snapshot.jpg` | 오버레이 영상 (디버그·데모용) |
| GET | `/` | 관리 페이지 |

## 컴파일 서비스
| 메서드 | 경로 | 내용 |
|---|---|---|
| GET | `/` | 서비스·툴체인 정보 |
| POST | `/compile` | multipart: `onnx` `cfg` `labels` [`postproc`] 필드 `name` `index` `version` `target=pc|nt98566|nt9869x|en683|en675` `quantize=1` `eval=1`. 헤더 `X-Api-Key`. 응답 = .wpk, `X-Manifest` 헤더에 manifest(보고서 포함) |

## 고객 CLI
```
wsdk.pack    --model m.onnx --cfg c.cfg --labels l.txt --name N --index 2 [--sign-key K --key-id ID]
wsdk.eval    --ref fp32.onnx --wpk out/002_N_1_640x384.wpk --images data/eval   # 박스 일치율·점수 차
wsdk.daemon  --source <폴더|영상|rtsp> [--license-key K]                         # PC 시뮬 = 카메라와 같은 API
```
