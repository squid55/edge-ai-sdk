/* Example pre/post-processing library for an Ultralytics YOLOv8 raw head.
 *
 * Start from this file for your own model: keep the four exported functions,
 * change what is inside wpp_postprocess.
 *
 * Takes the head in either layout:
 *   one output   (1, 4+nc, N)             cx, cy, w, h, then nc class scores
 *   two outputs  (1, 4, N) and (1, nc, N) the layout camera converters use
 * and reads these keys from model.cfg: CONF_TH, IOU_TH, MAX_OBJECTS, Cnnn_TH.
 * The result is the same, box for box, as the SDK's built-in YOLO decoder.
 *
 * Build with -DWPP_EXAMPLE_PREPROCESS to also export wpp_preprocess (a plain
 * nearest-neighbour letterbox). Without it the camera resizes the frame.
 */
#include "wisecon_prepost.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { float x1, y1, x2, y2, score; int32_t cls, idx; } cand_t;

struct wpp_ctx {
    int32_t nc;                /* classes */
    int32_t in_w, in_h;
    wpp_format in_fmt;
    float   conf_th, iou_th;
    int32_t max_objects;
    float  *class_th;          /* per class, 0..1 */
    cand_t *cand; int32_t cand_cap;
    void  (*log)(void *, wpp_log_level, const char *);
    void   *log_ctx;
};

static const char *cfg_find(const wpp_config *cfg, const char *key) {
    for (int32_t i = 0; i < cfg->n_cfg; i++)
        if (!strcmp(cfg->cfg_keys[i], key)) return cfg->cfg_values[i];
    return NULL;
}

static float cfg_float(const wpp_config *cfg, const char *key, float fallback) {
    const char *v = cfg_find(cfg, key);
    return (v && *v) ? (float)atof(v) : fallback;
}

static void say(const wpp_ctx *c, wpp_log_level level, const char *msg) {
    if (c->log) c->log(c->log_ctx, level, msg);
}

WPP_EXPORT uint32_t wpp_abi_version(void) { return WPP_ABI_VERSION; }

WPP_EXPORT int wpp_create(const wpp_config *cfg, wpp_info *info, wpp_ctx **ctx) {
    if (ctx) *ctx = NULL;
    if (!cfg || !info || !ctx) return WPP_E_ARG;
    if (cfg->n_labels < 1) return WPP_E_CONFIG;

    wpp_ctx *c = calloc(1, sizeof *c);
    if (!c) return WPP_E_NOMEM;
    c->nc = cfg->n_labels;
    c->in_w = cfg->input_width; c->in_h = cfg->input_height; c->in_fmt = cfg->input_format;
    c->conf_th = cfg_float(cfg, "CONF_TH", 0.25f);
    c->iou_th = cfg_float(cfg, "IOU_TH", 0.45f);
    c->max_objects = (int32_t)cfg_float(cfg, "MAX_OBJECTS", 64);
    c->log = cfg->log; c->log_ctx = cfg->log_ctx;
    c->class_th = calloc((size_t)c->nc, sizeof *c->class_th);
    if (!c->class_th) { free(c); return WPP_E_NOMEM; }
    for (int32_t k = 0; k < c->nc && k < 1000; k++) {       /* C000_TH=30 means 0.30 for class 0 */
        char key[16];
        snprintf(key, sizeof key, "C%03d_TH", (int)k);
        c->class_th[k] = cfg_float(cfg, key, 0) / 100.0f;
    }

    info->struct_size = sizeof *info;
    info->vendor = "Wisecon example";
    info->version = "1.0";
    info->flags = 0;
    info->max_objects = c->max_objects;

    char msg[96];
    snprintf(msg, sizeof msg, "yolov8 decode: %d classes, conf %.2f, iou %.2f", (int)c->nc, c->conf_th, c->iou_th);
    say(c, WPP_LOG_INFO, msg);
    *ctx = c;
    return WPP_OK;
}

static float iou(const cand_t *a, const cand_t *b) {
    float x1 = fmaxf(a->x1, b->x1), y1 = fmaxf(a->y1, b->y1);
    float x2 = fminf(a->x2, b->x2), y2 = fminf(a->y2, b->y2);
    float inter = fmaxf(0, x2 - x1) * fmaxf(0, y2 - y1);
    float uni = (a->x2 - a->x1) * (a->y2 - a->y1) + (b->x2 - b->x1) * (b->y2 - b->y1) - inter;
    return inter / (uni + 1e-9f);
}

/* Best score first. Equal scores are common after INT8 conversion, so the order among them is fixed
 * (lower class, then earlier candidate): the same boxes come out on every run and on every platform. */
static int by_score(const void *pa, const void *pb) {
    const cand_t *a = pa, *b = pb;
    if (a->score != b->score) return a->score < b->score ? 1 : -1;
    if (a->cls != b->cls) return a->cls < b->cls ? -1 : 1;
    return a->idx < b->idx ? -1 : a->idx > b->idx;
}

static float clamp01(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

WPP_EXPORT int wpp_postprocess(wpp_ctx *c, const wpp_tensor *outputs, int32_t n_outputs,
                               const wpp_geometry *g, wpp_object *objects, int32_t max_objects,
                               int32_t *n_objects) {
    if (!c || !outputs || !g || !objects || !n_objects) return WPP_E_ARG;
    *n_objects = 0;

    /* find the box rows and the score rows */
    const float *boxes, *scores;
    int32_t n;
    for (int32_t i = 0; i < n_outputs; i++)
        if (outputs[i].dtype != WPP_DT_FLOAT32 || outputs[i].ndim != 3) return WPP_E_UNSUPPORTED;
    if (n_outputs == 1) {
        if (outputs[0].dims[1] != 4 + c->nc) { say(c, WPP_LOG_ERROR, "head rows differ from 4 + classes"); return WPP_E_ARG; }
        n = outputs[0].dims[2];
        boxes = outputs[0].data; scores = boxes + 4 * (size_t)n;
    } else if (n_outputs == 2) {
        int32_t bi = outputs[0].dims[1] == 4 ? 0 : outputs[1].dims[1] == 4 ? 1 : -1;   /* both 4: boxes first */
        if (bi < 0 || outputs[!bi].dims[1] != c->nc || outputs[0].dims[2] != outputs[1].dims[2]) {
            say(c, WPP_LOG_ERROR, "two outputs, but not boxes (4 rows) and scores (one row per class)"); return WPP_E_ARG; }
        n = outputs[0].dims[2];
        boxes = outputs[bi].data; scores = outputs[!bi].data;
    } else {
        return WPP_E_ARG;
    }

    if (n > c->cand_cap) {
        cand_t *p = realloc(c->cand, (size_t)n * sizeof *p);
        if (!p) return WPP_E_NOMEM;
        c->cand = p; c->cand_cap = n;
    }

    /* best class per candidate, keep those at or above CONF_TH. Boxes in model input pixels. */
    int32_t m = 0;
    for (int32_t i = 0; i < n; i++) {
        int32_t best = 0; float bs = scores[i];
        for (int32_t k = 1; k < c->nc; k++) {
            float s = scores[(size_t)k * n + i];
            if (s > bs) { bs = s; best = k; }
        }
        if (bs < c->conf_th) continue;
        float cx = boxes[i], cy = boxes[(size_t)n + i], w = boxes[2 * (size_t)n + i], h = boxes[3 * (size_t)n + i];
        c->cand[m++] = (cand_t){ cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, bs, best, i };
    }
    qsort(c->cand, (size_t)m, sizeof *c->cand, by_score);

    /* suppress duplicates within a class: walk from the best score down, keep a box unless it overlaps a kept one */
    int32_t kept = 0;
    for (int32_t i = 0; i < m; i++) {
        int keep = 1;
        for (int32_t j = 0; j < kept; j++)
            if (c->cand[j].cls == c->cand[i].cls && iou(&c->cand[j], &c->cand[i]) >= c->iou_th) { keep = 0; break; }
        if (keep) c->cand[kept++] = c->cand[i];
    }

    /* per-class threshold, then back to the source frame as 0..1 */
    int32_t limit = max_objects < c->max_objects ? max_objects : c->max_objects, out = 0;
    for (int32_t i = 0; i < kept && out < limit; i++) {
        const cand_t *b = &c->cand[i];
        if (b->score < c->class_th[b->cls]) continue;
        wpp_object *o = &objects[out++];
        memset(o, 0, sizeof *o);
        o->x1 = clamp01((b->x1 - g->pad_x) / g->scale_x / (float)g->frame_width);
        o->y1 = clamp01((b->y1 - g->pad_y) / g->scale_y / (float)g->frame_height);
        o->x2 = clamp01((b->x2 - g->pad_x) / g->scale_x / (float)g->frame_width);
        o->y2 = clamp01((b->y2 - g->pad_y) / g->scale_y / (float)g->frame_height);
        o->score = b->score;
        o->class_id = b->cls;
        o->track_id = -1;
    }
    *n_objects = out;
    return WPP_OK;
}

WPP_EXPORT void wpp_destroy(wpp_ctx *c) {
    if (!c) return;
    free(c->cand);
    free(c->class_th);
    free(c);
}

#ifdef WPP_EXAMPLE_PREPROCESS
/* Letterbox: keep the aspect ratio, centre the picture, fill the rest with grey 114.
 * Nearest-neighbour sampling, to keep the example short. Packed RGB or BGR in,
 * planar or packed RGB or BGR out. */
static int channels_of(wpp_format f, int *packed, int *bgr) {
    switch (f) {
    case WPP_FMT_RGB_PACKED: *packed = 1; *bgr = 0; return 0;
    case WPP_FMT_BGR_PACKED: *packed = 1; *bgr = 1; return 0;
    case WPP_FMT_RGB_PLANAR: *packed = 0; *bgr = 0; return 0;
    case WPP_FMT_BGR_PLANAR: *packed = 0; *bgr = 1; return 0;
    default: return -1;
    }
}

WPP_EXPORT int wpp_preprocess(wpp_ctx *c, const wpp_image *src, const wpp_image *dst, wpp_geometry *g) {
    if (!c || !src || !dst || !g) return WPP_E_ARG;
    int sp, sb, dp, db;
    if (channels_of(src->format, &sp, &sb) || !sp || channels_of(dst->format, &dp, &db)) return WPP_E_UNSUPPORTED;

    int32_t iw = src->width, ih = src->height, w = dst->width, h = dst->height;
    float s = fminf((float)h / ih, (float)w / iw);
    int32_t nw = (int32_t)lroundf(iw * s), nh = (int32_t)lroundf(ih * s);
    if (nw < 1) nw = 1;
    if (nh < 1) nh = 1;
    if (nw > w) nw = w;
    if (nh > h) nh = h;
    int32_t left = (w - nw) / 2, top = (h - nh) / 2;

    for (int32_t y = 0; y < h; y++) {
        int32_t sy = (int32_t)((y - top + 0.5f) * ih / nh);
        int inside_y = y >= top && y < top + nh;
        if (sy < 0) sy = 0;
        if (sy >= ih) sy = ih - 1;
        const uint8_t *row = src->plane[0] + (size_t)sy * src->stride[0];
        for (int32_t x = 0; x < w; x++) {
            uint8_t px[3] = { 114, 114, 114 };                 /* r, g, b */
            if (inside_y && x >= left && x < left + nw) {
                int32_t sx = (int32_t)((x - left + 0.5f) * iw / nw);
                if (sx >= iw) sx = iw - 1;
                const uint8_t *p = row + 3 * (size_t)sx;
                px[0] = sb ? p[2] : p[0]; px[1] = p[1]; px[2] = sb ? p[0] : p[2];
            }
            uint8_t first = db ? px[2] : px[0], last = db ? px[0] : px[2];
            if (dp) {
                uint8_t *q = dst->plane[0] + (size_t)y * dst->stride[0] + 3 * (size_t)x;
                q[0] = first; q[1] = px[1]; q[2] = last;
            } else {
                dst->plane[0][(size_t)y * dst->stride[0] + x] = first;
                dst->plane[1][(size_t)y * dst->stride[1] + x] = px[1];
                dst->plane[2][(size_t)y * dst->stride[2] + x] = last;
            }
        }
    }
    g->scale_x = g->scale_y = s;
    g->pad_x = (float)left; g->pad_y = (float)top;
    g->frame_width = iw; g->frame_height = ih;
    g->input_width = w; g->input_height = h;
    return WPP_OK;
}
#endif
