PY ?= $(HOME)/novatek-npu/.venv/bin/python
.PHONY: test demo aid compile sim clean
test: ; bash tests/smoke.sh
demo: ; bash examples/demo.sh
version: ; cp VERSION wsdk/VERSION
wheel: version ; uv build --wheel -o dist && ls dist/*.whl
exe: version ; $(PY) -m PyInstaller -y --clean --onefile --name wisecon --add-data wsdk/web:wsdk/web --add-data wsdk/VERSION:wsdk --add-data wsdk/defaults:wsdk/defaults --collect-all onnxruntime --hidden-import wsdk.term --hidden-import readline --hidden-import wsdk.compile --hidden-import wsdk.verify --hidden-import wsdk.split --hidden-import wsdk.imager --hidden-import wsdk.daemon --hidden-import wsdk.compile_server --hidden-import wsdk.pack --hidden-import wsdk.discover --paths . deploy/wisecon_launcher.py && ls -la dist/wisecon
aid: ; $(MAKE) -C camera
compile: ; $(PY) -m wsdk.compile_server --port 8090 --calib data/calib --eval data/eval --keys data/keys.example.txt
sim: ; $(PY) -m wsdk.daemon --source data/eval --port 8080 --autostart
clean: ; rm -rf out installed/_uploads camera/aid wsdk/__pycache__

ui-test:  ## admin page functional checks against a running daemon on :8080
	$(PY) tests/ui/cdp.py http://localhost:8080 out/003_ObjectDetectionQ_2_640x384.wpk

imager-test: ## imager page checks against python -m wsdk.imager on :8095 (needs a daemon on :8080 for the send step)
	$(PY) tests/ui/cdp.py http://localhost:8095 tests/ui/imager.js $(HOME)/novatek-npu/models/yolov8n_384x640.onnx examples/coco_labels.txt

scenarios:   ## user-situation simulation (needs both services + tests/scenarios/make_assets.py)
	bash tests/scenarios/run.sh
