PY ?= $(HOME)/novatek-npu/.venv/bin/python
.PHONY: test demo aid compile sim clean
test: ; bash tests/smoke.sh
demo: ; bash examples/demo.sh
aid: ; $(MAKE) -C camera
compile: ; $(PY) -m wsdk.compile_server --port 8090 --calib data/calib --eval data/eval --keys data/keys.example.txt
sim: ; $(PY) -m wsdk.daemon --source data/eval --port 8080 --autostart
clean: ; rm -rf out installed/_uploads camera/aid wsdk/__pycache__
