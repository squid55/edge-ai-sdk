/* aid backend interface: one vtable, three implementations.
 *   backend_mock.c       PC build, returns canned boxes; proves the daemon shape
 *   backend_vendor_ai.c  Novatek CNN2.5 (vendor_ai, NT9856x) / CNN3.0 (vendor_ai3) under -DHAVE_NVT_SDK
 *   backend_eyenix.c     Eyenix EN683/EN675 under -DHAVE_ENX_SDK (stub)
 * The daemon never includes a vendor header; only the backend .c does. */
#ifndef AID_BACKEND_H
#define AID_BACKEND_H
#include <stdint.h>
#include <stddef.h>

#define AID_MAX_OUTPUTS 8

typedef struct {
    int      n;              /* number of outputs */
    float   *data[AID_MAX_OUTPUTS];
    int      dims[AID_MAX_OUTPUTS][4];   /* N,C,H,W or N,A,B,1 as the model defines */
    int      ndim[AID_MAX_OUTPUTS];
} aid_outputs;

typedef struct aid_backend aid_backend;
struct aid_backend {
    const char *name;
    /* open one model slot. model_path: model.bin/.onnx; w,h: input size from cfg. returns handle or NULL */
    void *(*open)(const char *model_path, int w, int h, char *err, size_t errlen);
    /* run one frame. img: planar uint8 (3 x h x w) or NV12 per backend caps; fills outs (owned by backend until next run) */
    int   (*run)(void *h, const uint8_t *img, aid_outputs *outs);
    void  (*close)(void *h);
    int   input_is_nv12;     /* 1: backend wants the camera's NV12 directly (Novatek image mode), 0: planar RGB */
};

extern const aid_backend aid_backend_mock;
#ifdef HAVE_NVT_SDK
extern const aid_backend aid_backend_vendor_ai;
#endif
#ifdef HAVE_ENX_SDK
extern const aid_backend aid_backend_eyenix;
#endif

/* pick by name ("mock", "vendor_ai", "eyenix"); the daemon's --backend and the package manifest's backend must agree */
static inline const aid_backend *aid_backend_by_name(const char *n) {
    extern int strcmp(const char *, const char *);
    if (!strcmp(n, "mock")) return &aid_backend_mock;
#ifdef HAVE_NVT_SDK
    if (!strcmp(n, "vendor_ai")) return &aid_backend_vendor_ai;
#endif
#ifdef HAVE_ENX_SDK
    if (!strcmp(n, "eyenix")) return &aid_backend_eyenix;
#endif
    return 0;
}
#endif
