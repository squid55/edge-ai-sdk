/* Eyenix EN683/EN675 backend (stub). Shape taken from Seyeon FlexWATCH rv firmware
 * (FwEyenixAi) and the EN683 BSP: the NPU reads a dedicated down-scaled plane
 * ("UYV") produced by the ISP path, so the input size must be set on the video
 * core (videocoreparamedit UYVO/UYVH/UYVV on Seyeon; our BSP's equivalent) before
 * the model runs. One UYV plane per size: models with the same input share it.
 * Fill in with the in-house EN683 SDK (ENX_UYV_CAPTURE_*, /dev/npu, enx_npu.ko).
 */
#ifdef HAVE_ENX_SDK
#include "backend.h"
#include <stdio.h>
#include <stdlib.h>

typedef struct { int w, h; /* enx npu handle, uyv channel ... */ } enx_t;

static void *enx_open(const char *model_path, int w, int h, char *err, size_t errlen) {
    (void)model_path; enx_t *m = calloc(1, sizeof *m); m->w = w; m->h = h;
    /* ENX_UYV_CAPTURE_Init(); ENX_UYV_CAPTURE_CH_SetAttr(ch, w, h); ENX_UYV_CAPTURE_CH_Start(ch);
       npu_load(model_path) */
    snprintf(err, errlen, "eyenix backend not implemented"); free(m); return NULL;
}
static int enx_run(void *h, const uint8_t *img, aid_outputs *o) { (void)h; (void)img; (void)o; return -1; }
static void enx_close(void *h) { free(h); }

const aid_backend aid_backend_eyenix = { "eyenix", enx_open, enx_run, enx_close, 1 };
#endif
