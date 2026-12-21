/* Messages between aid and aid-prepost, the helper process that runs a vendor's
 * pre/post-processing library (prepost.so, include/wisecon_prepost.h).
 *
 * The library never runs inside aid. aid starts one helper per model slot, passes it
 * a socket and a shared memory file, and waits for each answer with a time budget.
 * A library that crashes, hangs or misbehaves takes down its helper only.
 *
 * Bulk data (model outputs, objects, frames) lives in the shared memory; the socket
 * carries these fixed-size messages, one request and one response per call. */
#ifndef AID_PREPOST_IPC_H
#define AID_PREPOST_IPC_H
#include <stdint.h>
#include "wisecon_prepost.h"

#define WPH_MAX_OUTPUTS 8
enum { WPH_OP_POST = 1, WPH_OP_PRE = 2, WPH_OP_QUIT = 3 };

/* helper -> aid, once, after wpp_create */
typedef struct {
    int32_t  rc;            /* WPP_OK, or why the library could not be started */
    uint32_t abi;
    uint32_t flags;
    int32_t  max_objects;   /* 0: the library leaves it to MAX_OBJECTS in model.cfg */
    int32_t  has_pre;
    int32_t  sandbox;       /* bit 0: user dropped, bit 1: system call filter on */
    char     vendor[48], version[24];
    char     error[160];
} wph_hello;

/* aid -> helper. Offsets are into the shared memory. */
typedef struct {
    uint32_t op;
    uint32_t shm_size;      /* the helper maps again when this grows */
    /* WPH_OP_POST */
    int32_t  n_outputs;
    struct { int32_t ndim; int32_t dims[WPP_MAX_DIMS]; uint32_t offset; } out[WPH_MAX_OUTPUTS];   /* float32 */
    wpp_geometry geom;
    uint32_t obj_offset;    /* wpp_object[max_objects] */
    int32_t  max_objects;
    /* WPH_OP_PRE */
    uint32_t src_offset, dst_offset;
    int32_t  src_w, src_h, src_fmt, dst_w, dst_h, dst_fmt;
    uint32_t sequence;
} wph_req;

/* helper -> aid */
typedef struct {
    int32_t rc;
    int32_t n_objects;
    wpp_geometry geom;      /* filled by WPH_OP_PRE */
    char    error[160];     /* the library's last error line, if any */
    uint32_t lib_us;        /* time this request took inside the helper, microseconds */
} wph_rsp;

#endif
