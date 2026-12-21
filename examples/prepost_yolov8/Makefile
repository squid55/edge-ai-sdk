# Builds the pre/post-processing library twice from one source.
#
#   make                         prepost.pc.so   for this PC (verdict and simulator)
#   make CROSS_COMPILE=<prefix>  also prepost.so for the camera, with the camera's compiler
#                                (the prefix that the camera SDK sets, e.g. arm-ca9-linux-gnueabihf-)
#   make PREPROCESS=1            also export wpp_preprocess
#
# Then:  wisecon make ... --prepost-pc prepost.pc.so [--prepost prepost.so]
SRC     = prepost_yolov8.c
INC     = -I../../include
CFLAGS ?= -O2 -Wall -Wextra -std=c99
CFLAGS += -fPIC -fvisibility=hidden $(INC)
ifeq ($(PREPROCESS),1)
CFLAGS += -DWPP_EXAMPLE_PREPROCESS
endif
HOSTCC ?= cc

all: prepost.pc.so $(if $(CROSS_COMPILE),prepost.so)

prepost.pc.so: $(SRC) ../../include/wisecon_prepost.h
	$(HOSTCC) $(CFLAGS) -shared -o $@ $(SRC) -lm

prepost.so: $(SRC) ../../include/wisecon_prepost.h
	@test -n "$(CROSS_COMPILE)" || { echo "Set CROSS_COMPILE to the camera compiler prefix"; exit 1; }
	$(CROSS_COMPILE)gcc $(CFLAGS) -shared -o $@ $(SRC) -lm

clean:
	rm -f prepost.pc.so prepost.so
.PHONY: all clean
