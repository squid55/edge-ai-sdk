#include "backend.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Emits a YOLO-style raw head (1, 4+nc, N) with one confident box per run so the
 * decode path, metadata and overlay can be exercised on a PC without an NPU. */
typedef struct { int w, h, nc, n; float *buf; } mock_t;

static void *mock_open(const char *model_path, int w, int h, char *err, size_t errlen) {
    if (getenv("AID_MOCK_ECHO")) {      /* test aid: say what the daemon handed over as the model */
        FILE *f = fopen(model_path, "rb"); unsigned char head[8] = { 0 }; long len = 0;
        if (f) { size_t k = fread(head, 1, sizeof head, f); (void)k; fseek(f, 0, SEEK_END); len = ftell(f); fclose(f); }
        fprintf(stderr, "mock: model %ld bytes, starts %02x%02x%02x%02x%02x%02x%02x%02x\n", len, head[0], head[1], head[2], head[3], head[4], head[5], head[6], head[7]);
    }
    mock_t *m = calloc(1, sizeof *m);
    if (!m) { snprintf(err, errlen, "oom"); return NULL; }
    m->w = w; m->h = h; m->nc = 80; m->n = 8;
    m->buf = calloc((size_t)(4 + m->nc) * m->n, sizeof(float));
    return m;
}

static int mock_run(void *h, const uint8_t *img, aid_outputs *o) {
    mock_t *m = h; (void)img;
    if (getenv("AID_MOCK_DELAY_MS")) usleep((useconds_t)(atof(getenv("AID_MOCK_DELAY_MS")) * 1000));     /* test aid: a slow NPU */
    int rows = 4 + m->nc, n = m->n;
    memset(m->buf, 0, sizeof(float) * rows * n);
    /* candidate 0: a 'person' (class 0) box in the middle, score 0.9 */
    m->buf[0 * n + 0] = m->w * 0.5f; m->buf[1 * n + 0] = m->h * 0.5f;
    m->buf[2 * n + 0] = m->w * 0.2f; m->buf[3 * n + 0] = m->h * 0.6f;
    m->buf[(4 + 0) * n + 0] = 0.9f;
    /* candidate 1: a 'car' (class 2) bottom-left, score 0.7 */
    m->buf[0 * n + 1] = m->w * 0.2f; m->buf[1 * n + 1] = m->h * 0.75f;
    m->buf[2 * n + 1] = m->w * 0.3f; m->buf[3 * n + 1] = m->h * 0.3f;
    m->buf[(4 + 2) * n + 1] = 0.7f;
    if (getenv("AID_MOCK_SPLIT")) {     /* the layout a camera converter gives: scores first, then boxes, as in Novatek's own models */
        o->n = 2;
        o->data[0] = m->buf + 4 * n; o->ndim[0] = 3; o->dims[0][0] = 1; o->dims[0][1] = m->nc; o->dims[0][2] = n; o->dims[0][3] = 1;
        o->data[1] = m->buf;         o->ndim[1] = 3; o->dims[1][0] = 1; o->dims[1][1] = 4;     o->dims[1][2] = n; o->dims[1][3] = 1;
        return 0;
    }
    o->n = 1; o->data[0] = m->buf; o->ndim[0] = 3;
    o->dims[0][0] = 1; o->dims[0][1] = rows; o->dims[0][2] = n; o->dims[0][3] = 1;
    return 0;
}

static void mock_close(void *h) { mock_t *m = h; if (m) { free(m->buf); free(m); } }

const aid_backend aid_backend_mock = { "mock", mock_open, mock_run, mock_close, 0 };
