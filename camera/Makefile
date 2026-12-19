# PC:      make            (mock backend)
# Novatek: make NVT=1      inside the SDK build env: NVT_HDAL_DIR, NVT_VOS_DIR, CROSS_COMPILE set (see model-zoo samples/common.mk)
# Eyenix:  make ENX=1      inside the EN683 BSP env (stub)
CC ?= $(CROSS_COMPILE)gcc
CFLAGS ?= -O2 -Wall -Wextra -std=gnu11
LDFLAGS ?= -lm
SRC = aid.c backend_mock.c backend_vendor_ai.c backend_eyenix.c
ifeq ($(NVT),1)
CFLAGS += -DHAVE_NVT_SDK -I$(NVT_HDAL_DIR)/include -I$(NVT_HDAL_DIR)/vendor/ai2/include -I$(NVT_HDAL_DIR)/vendor/ai2/source_pub/include -I$(NVT_VOS_DIR)/include
LDFLAGS += -L$(NVT_HDAL_DIR)/output -lhdal -L$(NVT_VOS_DIR)/output -lvos -L$(NVT_HDAL_DIR)/vendor/ai2/source -lvendor_ai2 -L$(NVT_HDAL_DIR)/vendor/ai2/source_pub -lvendor_ai2_pub2 -lpthread
endif
ifeq ($(ENX),1)
CFLAGS += -DHAVE_ENX_SDK
endif
aid: $(SRC) backend.h
	$(CC) $(CFLAGS) -o $@ $(SRC) $(LDFLAGS)
clean:
	rm -f aid
.PHONY: clean
