PY ?= $(HOME)/novatek-npu/.venv/bin/python
.PHONY: test demo aid compile sim clean
test: ; bash tests/smoke.sh
demo: ; bash examples/demo.sh
aid: ; $(MAKE) -C camera
compile: ; $(PY) -m wsdk.compile_server --port 8090 --calib data/calib --eval data/eval --keys data/keys.example.txt
sim: ; $(PY) -m wsdk.daemon --source data/eval --port 8080 --autostart
clean: ; rm -rf out installed/_uploads camera/aid wsdk/__pycache__

ui-test:  ## admin page functional checks against a running daemon on :8080
	$(PY) tests/ui/cdp.py http://localhost:8080 out/003_ObjectDetectionQ_2_640x384.wpk

scenarios:   ## user-situation simulation (needs both services + tests/scenarios/make_assets.py)
	bash tests/scenarios/run.sh
