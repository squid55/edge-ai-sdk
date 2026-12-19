# 메타데이터 v1

데몬이 추론 1회마다 이벤트 1개를 낸다. 전송: SSE `/events`(지금), WebSocket(제품), ONVIF Profile M(2단계).

```json
{"model":"002_ObjectDetection_1_640x384","name":"ObjectDetection","seq":406,"ts":1797646580.41,"infer_ms":41.1,
 "objects":[{"box":[0.0888,0.565,0.3978,0.6959],"score":0.8723,"class":2,"label":"car"}]}
```

- `box` = [x1,y1,x2,y2], 원본 프레임 기준 0~1. 스트림 해상도와 무관.
- `seq` = 프레임 번호, `ts` = 캡처 시각(초). 같은 seq의 여러 모델 이벤트를 묶으면 다단 추론 결과가 된다.
- 다음 필드는 2단계에서 추가: `track_id`, `attributes`, `crop`(JPEG base64, LPR용), `rule`(침입·라인 통과 이벤트).
- ONVIF Profile M 대응: `tt:Frame/tt:Object/tt:Appearance/tt:Shape/tt:BoundingBox` + `tt:Class/tt:Type`. 좌표는 ONVIF 정규화(-1..1)로 변환.
