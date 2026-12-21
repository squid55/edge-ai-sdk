/* aid: camera AI daemon skeleton in C.
 *
 * Mirrors wsdk/daemon.py so the two stay in step:
 *   model table (N slots)   each slot: dir with model.cfg + labels.txt + model.<ext>, its own backend handle, fps cap
 *   frame source             here: a synthetic frame (PC build); on a camera: HDAL videoproc output for that model's size
 *   control                  commands on a FIFO:  load <dir> | start <id> | stop <id> | unload <id> | list | quit
 *   output                   one JSON line per inference on stdout (on a camera: WebSocket/SSE relay + ONVIF M)
 *   postproc                 YOLO raw head decode + class-wise NMS, same math as wsdk/postproc.py; or, when the package
 *                            holds prepost.so (OPERATION=CUSTOM), the vendor's library in a helper process (aid-prepost)
 *
 * Build (PC, mock backend):  make -C camera          -> ./camera/aid --backend mock
 * Build (Novatek):           make -C camera NVT=1    (inside the SDK env; adds -DHAVE_NVT_SDK and HDAL libs)
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <math.h>
#include <time.h>
#include <poll.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include "backend.h"
#include "prepost_ipc.h"
#include "wcrypt.h"

#define MAX_MODELS 8
#define MAX_LABELS 1000
#define MAX_OBJ 64

typedef struct { float x1, y1, x2, y2, score; int cls; } obj_t;

enum { ST_FRAME, ST_PRE, ST_INFER, ST_POST, ST_HAND, ST_EMIT, ST_TOTAL, ST_N };     /* the stages of one frame */
#define ST_KEEP 1024

typedef struct {
    int used, running;
    char id[64], dir[256], model_path[300];
    int w, h, nc;
    float conf_th, iou_th, fps; int max_obj;
    char op[16];
    char *labels[MAX_LABELS];
    void *bh; const aid_backend *be;
    double last_t; long frames; double infer_ms;
    uint8_t *input;      /* planar RGB w*h*3 */
    char lib_path[400];  /* prepost.so of the package, or empty */
    pid_t hp; int hfd, shm_fd; uint8_t *shm; uint32_t shm_size; int lib_max, lib_has_pre;
    uint8_t *frame;      /* packed RGB FRAME_W x FRAME_H, only when the library pre-processes */
    float st[ST_N][ST_KEEP]; long st_n; double st_first_ms, st_start, st_prev, st_last; long missed, objects_total;   /* timing, see st_add */
    uint32_t lib_us;     /* time the library's process reported for this frame's calls */
} model_t;

#define FRAME_W 1280
#define FRAME_H 720

static model_t g_models[MAX_MODELS];
static const aid_backend *g_backend;

static double now_s(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }

/* ---- cfg / labels ------------------------------------------------------- */
static int cfg_read(model_t *m) {
    char p[400]; snprintf(p, sizeof p, "%s/model.cfg", m->dir);
    FILE *f = fopen(p, "r"); if (!f) return -1;
    char line[256]; m->conf_th = 0.25f; m->iou_th = 0.45f; m->fps = 10; m->max_obj = MAX_OBJ; strcpy(m->op, "YOLO");
    while (fgets(line, sizeof line, f)) {
        char *h = strchr(line, '#'); if (h) *h = 0;
        char *eq = strchr(line, '='); if (!eq) continue; *eq = 0;
        char *k = line, *v = eq + 1; v[strcspn(v, "\r\n")] = 0;
        while (*k == ' ') k++;
        if (!strcmp(k, "WIDTH")) m->w = atoi(v); else if (!strcmp(k, "HEIGHT")) m->h = atoi(v);
        else if (!strcmp(k, "CONF_TH")) m->conf_th = atof(v); else if (!strcmp(k, "IOU_TH")) m->iou_th = atof(v);
        else if (!strcmp(k, "MAX_OBJECTS")) { int mo = atoi(v); if (mo > 0 && mo < MAX_OBJ) m->max_obj = mo; }
        else if (!strcmp(k, "FPS")) m->fps = atof(v); else if (!strcmp(k, "OPERATION")) snprintf(m->op, sizeof m->op, "%s", v);
    }
    fclose(f);
    snprintf(p, sizeof p, "%s/labels.txt", m->dir); f = fopen(p, "r"); if (!f) return -1;
    m->nc = 0;
    while (m->nc < MAX_LABELS && fgets(line, sizeof line, f)) { line[strcspn(line, "\r\n")] = 0; if (*line) m->labels[m->nc++] = strdup(line); }
    fclose(f);
    const char *exts[] = { "model.bin", "model.nvtm", "model.onnx", "model.bin.enc", "model.nvtm.enc", "model.onnx.enc" };
    for (int i = 0; i < 6; i++) { snprintf(p, sizeof p, "%s/%s", m->dir, exts[i]); struct stat st; if (!stat(p, &st)) { strcpy(m->model_path, p); break; } }
    snprintf(p, sizeof p, "%s/prepost.so", m->dir); { struct stat st; if (!stat(p, &st)) snprintf(m->lib_path, sizeof m->lib_path, "%s", p); }
    return (m->w && m->h && m->model_path[0]) ? 0 : -1;
}

/* ---- post-processing: YOLO raw head, joined (1, 4+nc, N) or split (boxes, scores) ---- */
static float iou(const obj_t *a, const obj_t *b) {
    float x1 = fmaxf(a->x1, b->x1), y1 = fmaxf(a->y1, b->y1), x2 = fminf(a->x2, b->x2), y2 = fminf(a->y2, b->y2);
    float in = fmaxf(0, x2 - x1) * fmaxf(0, y2 - y1);
    float ua = (a->x2 - a->x1) * (a->y2 - a->y1) + (b->x2 - b->x1) * (b->y2 - b->y1) - in;
    return ua > 0 ? in / ua : 0;
}
static int cmp_score(const void *a, const void *b) { float d = ((const obj_t *)b)->score - ((const obj_t *)a)->score; return d > 0 ? 1 : d < 0 ? -1 : 0; }

static int decode_yolo(model_t *m, const aid_outputs *o, obj_t *out) {
    /* one joined head (1, 4+nc, N), or the split form camera converters produce: boxes (1, 4, N) and scores (1, nc, N) in either order */
    const float *pb, *ps; int n;
    if (o->n >= 2) {
        int bi = o->dims[0][1] == 4 ? 0 : o->dims[1][1] == 4 ? 1 : -1;   /* both 4 (a 4-class model): boxes first */
        if (bi < 0 || o->dims[!bi][1] != m->nc || o->dims[0][2] != o->dims[1][2]) {
            fprintf(stderr, "%s: two outputs with channels %d and %d, expected 4 and %d\n", m->id, o->dims[0][1], o->dims[1][1], m->nc); return 0; }
        pb = o->data[bi]; ps = o->data[!bi]; n = o->dims[0][2];
    } else {
        int rows = o->dims[0][1]; n = o->dims[0][2];
        if (rows != 4 + m->nc) { fprintf(stderr, "%s: head rows %d != 4+%d\n", m->id, rows, m->nc); return 0; }
        pb = o->data[0]; ps = o->data[0] + 4 * n;
    }
    static obj_t cand[4096]; int nc = 0;
    for (int i = 0; i < n && nc < 4096; i++) {
        int best = 0; float bs = 0;
        for (int c = 0; c < m->nc; c++) { float s = ps[c * n + i]; if (s > bs) { bs = s; best = c; } }
        if (bs < m->conf_th) continue;
        float cx = pb[0 * n + i], cy = pb[1 * n + i], w = pb[2 * n + i], h = pb[3 * n + i];
        cand[nc++] = (obj_t){ (cx - w / 2) / m->w, (cy - h / 2) / m->h, (cx + w / 2) / m->w, (cy + h / 2) / m->h, bs, best };
    }
    qsort(cand, nc, sizeof *cand, cmp_score);
    int k = 0;
    for (int i = 0; i < nc && k < m->max_obj; i++) {
        int keep = 1;
        for (int j = 0; j < k; j++) if (out[j].cls == cand[i].cls && iou(&out[j], &cand[i]) >= m->iou_th) { keep = 0; break; }
        if (keep) out[k++] = cand[i];
    }
    return k;
}


/* ---- vendor pre/post-processing library (prepost.so), run in a helper process ----------------
 * The library is the model vendor's code. It never runs inside this daemon: one aid-prepost helper per
 * slot loads it with reduced rights, and every call has a time budget. See prepost_ipc.h. */
static char g_host[400];                 /* path of aid-prepost */
static const char *g_target = "pc";
static int g_budget_ms = 200;            /* per call; the first call (loading, wpp_create) gets 5 s */
static int g_mem_mb = 256;               /* address space limit of a helper */

static void json_text(char *s) { for (; *s; s++) if (*s == '"' || *s == '\\' || (unsigned char)*s < 32) *s = ' '; }

static void lib_stop(model_t *m) {
    if (m->hp > 0) {
        wph_req q; memset(&q, 0, sizeof q); q.op = WPH_OP_QUIT;
        if (send(m->hfd, &q, sizeof q, MSG_NOSIGNAL) == (ssize_t)sizeof q) {      /* a chance to run wpp_destroy */
            struct pollfd p = { m->hfd, POLLIN | POLLHUP, 0 }; poll(&p, 1, 200);
        }
        kill(m->hp, SIGKILL); waitpid(m->hp, 0, 0); m->hp = 0;
    }
    if (m->hfd > 0) close(m->hfd);
    if (m->shm) munmap(m->shm, m->shm_size);
    if (m->shm_fd > 0) close(m->shm_fd);
    m->hfd = m->shm_fd = 0; m->shm = 0; m->shm_size = 0;
}

static int lib_shm(model_t *m, size_t need) {
    if (need <= m->shm_size) return 0;
    need = (need + 0xffff) & ~(size_t)0xffff;
    if (ftruncate(m->shm_fd, (off_t)need)) return -1;
    if (m->shm) munmap(m->shm, m->shm_size);
    m->shm = mmap(0, need, PROT_READ | PROT_WRITE, MAP_SHARED, m->shm_fd, 0);
    if (m->shm == MAP_FAILED) { m->shm = 0; m->shm_size = 0; return -1; }
    m->shm_size = (uint32_t)need; return 0;
}

/* Wait for n bytes within the budget. 0 ok, -1 time budget exceeded, -2 the helper is gone. */
static int lib_read(model_t *m, void *buf, size_t n, int budget_ms) {
    double end = now_s() + budget_ms / 1e3;
    for (size_t got = 0; got < n;) {
        int left = (int)((end - now_s()) * 1e3); if (left <= 0) return -1;
        struct pollfd p = { m->hfd, POLLIN, 0 };
        int r = poll(&p, 1, left);
        if (r == 0) return -1;
        if (r < 0) { if (errno == EINTR) continue; return -2; }
        ssize_t k = read(m->hfd, (char *)buf + got, n - got);
        if (k <= 0) return -2;
        got += (size_t)k;
    }
    return 0;
}

/* One request, one response. On any failure err says what happened, in words a vendor can act on. */
static int lib_call(model_t *m, wph_req *q, wph_rsp *r, char *err, size_t errlen) {
    q->shm_size = m->shm_size;
    int rc = send(m->hfd, q, sizeof *q, MSG_NOSIGNAL) == (ssize_t)sizeof *q ? lib_read(m, r, sizeof *r, g_budget_ms) : -2;
    if (rc == -1) { snprintf(err, errlen, "the library did not answer within %d ms and was stopped", g_budget_ms); return -1; }
    if (rc == -2) {
        int st = 0; pid_t w = 0;
        for (int i = 0; i < 50 && (w = waitpid(m->hp, &st, WNOHANG)) == 0; i++) usleep(2000);   /* the socket closes just before the exit status is ready */
        if (w == m->hp) m->hp = 0;
        if (w > 0 && WIFSIGNALED(st)) snprintf(err, errlen, "the library crashed (signal %d)", WTERMSIG(st));
        else snprintf(err, errlen, "the library's process ended");
        return -1;
    }
    m->lib_us += r->lib_us;
    if (r->rc != WPP_OK) { r->error[sizeof r->error - 1] = 0; snprintf(err, errlen, "the library returned code %d%s%s", r->rc, r->error[0] ? ": " : "", r->error); return -1; }
    return 0;
}

static int lib_start(model_t *m, char *err, size_t errlen) {
    int sv[2]; char shm_name[64] = "/dev/shm/aid-XXXXXX";
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, sv)) { snprintf(err, errlen, "socketpair: %s", strerror(errno)); return -1; }
    m->shm_fd = mkstemp(shm_name);
    if (m->shm_fd < 0) { strcpy(shm_name, "/tmp/aid-XXXXXX"); m->shm_fd = mkstemp(shm_name); }
    if (m->shm_fd < 0) { snprintf(err, errlen, "no shared memory file: %s", strerror(errno)); close(sv[0]); close(sv[1]); m->shm_fd = 0; return -1; }
    unlink(shm_name); fchmod(m->shm_fd, 0666);      /* the helper keeps the open file after it drops the root user */
    m->hfd = sv[0];
    if (lib_shm(m, 1 << 16)) { snprintf(err, errlen, "cannot map shared memory"); close(sv[1]); lib_stop(m); return -1; }
    fflush(stdout); fflush(stderr);
    m->hp = fork();
    if (m->hp < 0) { snprintf(err, errlen, "fork: %s", strerror(errno)); m->hp = 0; close(sv[1]); lib_stop(m); return -1; }
    if (m->hp == 0) {
        for (int fd = 3; fd < 1024; fd++) if (fd != sv[1] && fd != m->shm_fd) close(fd);    /* the library sees none of the daemon's files */
        char a[16], b[16], c[16];
        snprintf(a, sizeof a, "%d", sv[1]); snprintf(b, sizeof b, "%d", m->shm_fd); snprintf(c, sizeof c, "%d", g_mem_mb);
        execl(g_host, "aid-prepost", m->lib_path, m->dir, g_target, a, b, c, (char *)0);
        fprintf(stderr, "cannot start %s: %s\n", g_host, strerror(errno)); _exit(127);
    }
    close(sv[1]);
    wph_hello h; memset(&h, 0, sizeof h);
    int rc = lib_read(m, &h, sizeof h, 5000);
    if (rc) { snprintf(err, errlen, rc == -1 ? "the library did not start within 5 s" : "the helper %s could not be started", g_host); lib_stop(m); return -1; }
    h.error[sizeof h.error - 1] = 0; h.vendor[sizeof h.vendor - 1] = 0; h.version[sizeof h.version - 1] = 0;
    if (h.rc != WPP_OK) { snprintf(err, errlen, "%s", h.error[0] ? h.error : "the library could not be started"); lib_stop(m); return -1; }
    m->lib_has_pre = h.has_pre;
    m->lib_max = h.max_objects > 0 && h.max_objects < MAX_OBJ ? h.max_objects : MAX_OBJ;
    json_text(h.vendor); json_text(h.version);
    fprintf(stderr, "%s: library by %s %s, %s wpp_preprocess, user %s, system call filter %s, %d ms per call\n", m->id, h.vendor, h.version,
            h.has_pre ? "with" : "without", h.sandbox & 1 ? "dropped" : "kept (not root)", h.sandbox & 2 ? "on" : "OFF", g_budget_ms);
    return 0;
}

/* Model outputs -> objects through the library. Returns the count, or -1 with err set. */
static int lib_decode(model_t *m, const aid_outputs *o, const wpp_geometry *g, obj_t *out, char *err, size_t errlen) {
    wph_req q; wph_rsp r; memset(&q, 0, sizeof q);
    size_t off = 0;
    if (o->n > WPH_MAX_OUTPUTS) { snprintf(err, errlen, "the model has %d outputs, the interface carries %d", o->n, WPH_MAX_OUTPUTS); return -1; }
    for (int i = 0; i < o->n; i++) {
        size_t count = 1; for (int d = 0; d < o->ndim[i]; d++) count *= (size_t)o->dims[i][d];
        q.out[i].ndim = o->ndim[i]; for (int d = 0; d < o->ndim[i]; d++) q.out[i].dims[d] = o->dims[i][d];
        q.out[i].offset = (uint32_t)off; off += count * sizeof(float);
    }
    size_t obj_off = (off + 15) & ~(size_t)15, need = obj_off + (size_t)m->lib_max * sizeof(wpp_object);
    if (lib_shm(m, need)) { snprintf(err, errlen, "cannot grow shared memory to %zu bytes", need); return -1; }
    for (int i = 0; i < o->n; i++) {
        size_t count = 1; for (int d = 0; d < o->ndim[i]; d++) count *= (size_t)o->dims[i][d];
        memcpy(m->shm + q.out[i].offset, o->data[i], count * sizeof(float));
    }
    q.op = WPH_OP_POST; q.n_outputs = o->n; q.geom = *g; q.obj_offset = (uint32_t)obj_off; q.max_objects = m->lib_max;
    if (lib_call(m, &q, &r, err, errlen)) return -1;
    if (r.n_objects < 0 || r.n_objects > m->lib_max) { snprintf(err, errlen, "the library reported %d objects", r.n_objects); return -1; }
    const wpp_object *w = (const wpp_object *)(m->shm + obj_off);
    for (int i = 0; i < r.n_objects; i++) {
        float v[4] = { w[i].x1, w[i].y1, w[i].x2, w[i].y2 };
        for (int k = 0; k < 4; k++) v[k] = v[k] >= 0 ? (v[k] <= 1 ? v[k] : 1) : 0;      /* also turns NaN into 0 */
        out[i] = (obj_t){ v[0], v[1], v[2], v[3], w[i].score, w[i].class_id };
    }
    return r.n_objects;
}

/* A camera frame -> the model input through the library's wpp_preprocess. 0 ok, -1 with err set. */
static int lib_preprocess(model_t *m, const uint8_t *frame, int fw, int fh, uint32_t seq, wpp_geometry *g, char *err, size_t errlen) {
    wph_req q; wph_rsp r; memset(&q, 0, sizeof q);
    size_t src = (size_t)fw * fh * 3, dst = (size_t)m->w * m->h * 3;
    if (lib_shm(m, src + dst)) { snprintf(err, errlen, "cannot grow shared memory"); return -1; }
    memcpy(m->shm, frame, src);
    q.op = WPH_OP_PRE; q.src_offset = 0; q.dst_offset = (uint32_t)src; q.sequence = seq;
    q.src_w = fw; q.src_h = fh; q.src_fmt = WPP_FMT_RGB_PACKED; q.dst_w = m->w; q.dst_h = m->h; q.dst_fmt = WPP_FMT_RGB_PLANAR;
    if (lib_call(m, &q, &r, err, errlen)) return -1;
    if (!(r.geom.scale_x > 0) || !(r.geom.scale_y > 0)) { snprintf(err, errlen, "wpp_preprocess did not fill the geometry"); return -1; }
    memcpy(m->input, m->shm + src, dst); *g = r.geom;
    return 0;
}

/* ---- protected model (model.<ext>.enc): opened with the licence key into memory, never onto storage ----------
 * The backend wants a path, so the model goes into a memory file that has no name; the backend reads it
 * through /proc/self/fd and the file is gone as soon as it is closed. */
static char g_license[256];

static int open_protected(model_t *m, char *path, size_t pathlen, char *err, size_t errlen) {
    FILE *f = fopen(m->model_path, "rb"); if (!f) { snprintf(err, errlen, "cannot read the model file"); return -1; }
    fseek(f, 0, SEEK_END); long len = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *blob = len > 0 ? malloc((size_t)len) : 0, *model; size_t mlen;
    if (!blob || fread(blob, 1, (size_t)len, f) != (size_t)len) { fclose(f); free(blob); snprintf(err, errlen, "cannot read the model file"); return -1; }
    fclose(f);
    if (wc_unseal(blob, (size_t)len, g_license, &model, &mlen, err, errlen)) { free(blob); return -1; }
    char name[64] = "/dev/shm/aid-model-XXXXXX"; int fd = mkstemp(name);
    if (fd < 0) { snprintf(err, errlen, "no memory file for the model: %s", strerror(errno)); memset(blob, 0, (size_t)len); free(blob); return -1; }
    unlink(name);
    int ok = write(fd, model, mlen) == (ssize_t)mlen;
    memset(blob, 0, (size_t)len); free(blob);
    if (!ok) { close(fd); snprintf(err, errlen, "not enough memory for the model"); return -1; }
    snprintf(path, pathlen, "/proc/self/fd/%d", fd);
    return fd;
}

/* ---- model table -------------------------------------------------------- */
static model_t *find(const char *id) { for (int i = 0; i < MAX_MODELS; i++) if (g_models[i].used && !strcmp(g_models[i].id, id)) return &g_models[i]; return 0; }

static int cmd_load(const char *dir) {
    model_t *m = 0; for (int i = 0; i < MAX_MODELS; i++) if (!g_models[i].used) { m = &g_models[i]; break; }
    if (!m) { puts("{\"error\":\"model table full\"}"); return -1; }
    memset(m, 0, sizeof *m); snprintf(m->dir, sizeof m->dir, "%s", dir);
    const char *b = strrchr(dir, '/'); snprintf(m->id, sizeof m->id, "%s", b ? b + 1 : dir);
    if (cfg_read(m)) { printf("{\"error\":\"bad package dir %s\"}\n", dir); return -1; }
    m->used = 1; printf("{\"loaded\":\"%s\",\"input\":[%d,%d],\"classes\":%d}\n", m->id, m->w, m->h, m->nc); return 0;
}
/* ---- timing: where the time of a frame goes -------------------------------------------------
 * Every frame is split into stages and the last ST_KEEP frames are kept per model, so the report gives the
 * median, the 95th percentile and the worst case instead of one average. The first frame is kept apart: it
 * carries one-time set-up. "handoff" is the part of pre+post spent passing data to the library's process. */
static const char *st_name[ST_N] = { "frame", "pre", "infer", "post", "handoff", "emit", "total" };
static int g_bench; static const char *g_bench_out;

static void st_reset(model_t *m) { m->st_n = 0; m->st_first_ms = 0; m->st_start = m->st_prev = m->st_last = 0; m->missed = 0; m->objects_total = 0; m->lib_us = 0; }

static void st_add(model_t *m, const double ms[ST_N], double t, int n_objects) {
    double period = 1.0 / m->fps;
    if (m->st_prev > 0 && t - m->st_prev > 1.5 * period) m->missed += (long)((t - m->st_prev) / period + 0.5) - 1;
    if (m->st_start == 0) { m->st_start = t; m->st_first_ms = ms[ST_TOTAL]; }      /* the first frame is not a sample */
    else { for (int s = 0; s < ST_N; s++) m->st[s][m->st_n % ST_KEEP] = (float)ms[s]; m->st_n++; m->objects_total += n_objects; }
    m->st_prev = t; m->st_last = t + ms[ST_TOTAL] / 1e3;
}

static int cmp_float(const void *a, const void *b) { float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }
typedef struct { double p50, p95, max, mean; } st_sum;
static st_sum st_get(const model_t *m, int s) {
    static float tmp[ST_KEEP]; st_sum r = { 0, 0, 0, 0 };
    int n = m->st_n < ST_KEEP ? (int)m->st_n : ST_KEEP; if (!n) return r;
    memcpy(tmp, m->st[s], (size_t)n * sizeof(float)); qsort(tmp, (size_t)n, sizeof(float), cmp_float);
    for (int i = 0; i < n; i++) r.mean += tmp[i];
    r.mean /= n; r.p50 = tmp[n / 2]; r.p95 = tmp[(int)(0.95 * (n - 1) + 0.5)]; r.max = tmp[n - 1];
    return r;
}

static long proc_kb(pid_t pid, const char *key) {       /* VmHWM (peak) or VmRSS (now) of a process, in kB */
    char path[64], line[128]; long v = 0; size_t kl = strlen(key);
    snprintf(path, sizeof path, "/proc/%d/status", (int)pid);
    FILE *f = fopen(path, "r"); if (!f) return 0;
    while (fgets(line, sizeof line, f)) if (!strncmp(line, key, kl)) { v = atol(line + kl + 1); break; }
    fclose(f); return v;
}

/* What the numbers mean, as sentences a model vendor can act on. Shares only: no figure here depends on a camera model. */
static int st_hints(const model_t *m, const st_sum sum[ST_N], double fps, char hints[][300], int max) {
    int n = 0; double tot = sum[ST_TOTAL].mean > 0 ? sum[ST_TOTAL].mean : 1, period = 1000.0 / m->fps;
    int big = ST_INFER; for (int s = ST_FRAME; s <= ST_EMIT; s++) if (s != ST_HAND && sum[s].mean > sum[big].mean) big = s;
    if (n < max && (m->missed > 0 || fps < 0.9 * m->fps))
        snprintf(hints[n++], 300, "The camera does not keep FPS=%g: it reached %.1f and missed %ld frames. A frame takes %.1f ms (95th percentile) and the period is %.1f ms. Lower FPS in model.cfg or shorten the largest stage (%s)", m->fps, fps, m->missed, sum[ST_TOTAL].p95, period, st_name[big]);
    if (n < max && sum[ST_POST].mean > 0.3 * tot)
        snprintf(hints[n++], 300, "Post-processing takes %.0f%% of a frame. Raise CONF_TH, lower MAX_OBJECTS, or drop weak candidates before the box maths", 100 * sum[ST_POST].mean / tot);
    if (n < max && sum[ST_PRE].mean > 0.3 * tot)
        snprintf(hints[n++], 300, "Pre-processing takes %.0f%% of a frame. Leave wpp_preprocess out if a plain resize is enough: the camera's scaler then makes the model input", 100 * sum[ST_PRE].mean / tot);
    if (n < max && m->lib_path[0] && sum[ST_HAND].mean > 0.3 * (sum[ST_PRE].mean + sum[ST_POST].mean) && sum[ST_HAND].mean > 0.1 * tot)
        snprintf(hints[n++], 300, "%.0f%% of the library's time is passing data to its process, not its own work: the model's outputs are large. Cut the head so the model gives fewer or smaller outputs", 100 * sum[ST_HAND].mean / (sum[ST_PRE].mean + sum[ST_POST].mean));
    if (n < max && m->lib_path[0] && sum[ST_POST].p95 > 0.5 * g_budget_ms)
        snprintf(hints[n++], 300, "wpp_postprocess uses %.0f%% of its %d ms budget (95th percentile %.1f ms, worst %.1f ms). A call that passes the budget stops the model", 100 * sum[ST_POST].p95 / g_budget_ms, g_budget_ms, sum[ST_POST].p95, sum[ST_POST].max);
    if (n < max && m->st_n >= 50 && sum[ST_TOTAL].max > 3 * sum[ST_TOTAL].p50)
        snprintf(hints[n++], 300, "Some frames take much longer than usual (worst %.1f ms, median %.1f ms). Look for work that depends on the scene, such as many objects, or for other load on the camera", sum[ST_TOTAL].max, sum[ST_TOTAL].p50);
    if (n < max && !strcmp(g_backend->name, "mock"))
        snprintf(hints[n++], 300, "Measured with the mock backend: the infer figure is not a camera's. The other stages are real for this machine");
    return n;
}

/* The report of one model as one JSON object. Keys infer_ms_p50, fps, objects_per_frame and events are the ones tests/perf_gate.py reads. */
static void st_json(FILE *f, const model_t *m) {
    st_sum sum[ST_N]; for (int s = 0; s < ST_N; s++) sum[s] = st_get(m, s);
    double secs = m->st_last - m->st_start, fps = m->st_prev > m->st_start ? (double)m->st_n / (m->st_prev - m->st_start) : 0, tot = sum[ST_TOTAL].mean > 0 ? sum[ST_TOTAL].mean : 1;
    fprintf(f, "{\"model\":\"%s\",\"backend\":\"%s\",\"input\":[%d,%d],\"frames\":%ld,\"seconds\":%.2f,\"fps\":%.2f,\"fps_target\":%g,\"missed\":%ld,\"max_fps\":%.1f,\"first_ms\":%.2f,",
            m->id, g_backend ? g_backend->name : "", m->w, m->h, m->st_n ? m->st_n + 1 : (m->st_start > 0), secs, fps, m->fps, m->missed, sum[ST_TOTAL].p50 > 0 ? 1000 / sum[ST_TOTAL].p50 : 0, m->st_first_ms);
    fprintf(f, "\"infer_ms_p50\":%.2f,\"objects_per_frame\":%.2f,\"events\":%ld,\"stages\":{", sum[ST_INFER].p50, m->st_n ? (double)m->objects_total / m->st_n : 0, m->st_n);
    for (int s = 0; s < ST_N; s++) fprintf(f, "%s\"%s\":{\"p50\":%.3f,\"p95\":%.3f,\"max\":%.3f,\"share\":%.1f}", s ? "," : "", st_name[s], sum[s].p50, sum[s].p95, sum[s].max, 100 * sum[s].mean / tot);
    fprintf(f, "},\"memory_kb\":{\"daemon_peak\":%ld,\"daemon_now\":%ld", proc_kb(getpid(), "VmHWM"), proc_kb(getpid(), "VmRSS"));
    if (m->hp > 0) fprintf(f, ",\"library_peak\":%ld,\"library_now\":%ld", proc_kb(m->hp, "VmHWM"), proc_kb(m->hp, "VmRSS"));
    fprintf(f, "}");
    if (m->lib_path[0]) fprintf(f, ",\"library\":{\"budget_ms\":%d,\"post_p95_pct\":%.1f,\"preprocess\":%s}", g_budget_ms, 100 * sum[ST_POST].p95 / g_budget_ms, m->lib_has_pre ? "true" : "false");
    char hints[8][300]; int nh = m->st_n && g_backend ? st_hints(m, sum, fps, hints, 8) : 0;
    fprintf(f, ",\"hints\":[");
    for (int i = 0; i < nh; i++) fprintf(f, "%s\"%s\"", i ? "," : "", hints[i]);
    fprintf(f, "]}");
}

/* The same report as a table for a person (stderr of --bench). */
static void st_table(FILE *f, const model_t *m) {
    st_sum sum[ST_N]; for (int s = 0; s < ST_N; s++) sum[s] = st_get(m, s);
    double secs = m->st_last - m->st_start, fps = m->st_prev > m->st_start ? (double)m->st_n / (m->st_prev - m->st_start) : 0, tot = sum[ST_TOTAL].mean > 0 ? sum[ST_TOTAL].mean : 1;
    fprintf(f, "\n%s  %dx%d  backend %s  %s\n", m->id, m->w, m->h, g_backend->name, m->lib_path[0] ? (m->lib_has_pre ? "own library (pre + post)" : "own library (post)") : "built-in decoder");
    fprintf(f, "%ld frames in %.1f s: %.1f fps of %g asked, %ld missed. Back to back it could do %.1f fps. First frame %.1f ms\n\n", m->st_n + 1, secs, fps, m->fps, m->missed, sum[ST_TOTAL].p50 > 0 ? 1000 / sum[ST_TOTAL].p50 : 0, m->st_first_ms);
    fprintf(f, "  %-9s %9s %9s %9s %7s\n", "stage", "median", "95%", "worst", "share");
    for (int s = 0; s < ST_N; s++) {
        if (s == ST_HAND && !m->lib_path[0]) continue;
        if (s == ST_TOTAL) fprintf(f, "  %s\n", "-----------------------------------------------");
        fprintf(f, "  %-9s %7.2f ms %6.2f ms %6.2f ms %6.0f%%%s\n", st_name[s], sum[s].p50, sum[s].p95, sum[s].max, 100 * sum[s].mean / tot, s == ST_HAND ? "  (inside pre + post)" : "");
    }
    fprintf(f, "\n  memory: daemon %.1f MB peak", proc_kb(getpid(), "VmHWM") / 1024.0);
    if (m->hp > 0) fprintf(f, ", library process %.1f MB peak", proc_kb(m->hp, "VmHWM") / 1024.0);
    if (m->lib_path[0]) fprintf(f, "\n  time budget: wpp_postprocess uses %.0f%% of %d ms (95%%)", 100 * sum[ST_POST].p95 / g_budget_ms, g_budget_ms);
    fprintf(f, "\n");
    char hints[8][300]; int nh = st_hints(m, sum, fps, hints, 8);
    for (int i = 0; i < nh; i++) fprintf(f, "  - %s\n", hints[i]);
    if (!nh) fprintf(f, "  - No stage stands out\n");
}

static int cmd_start(const char *id) {
    model_t *m = find(id); if (!m) { puts("{\"error\":\"no such model\"}"); return -1; }
    if (m->running) return 0;
    char err[256] = "";
    if (!strcmp(m->op, "CUSTOM") && !m->lib_path[0]) { printf("{\"error\":\"%s: OPERATION=CUSTOM, and the package has no prepost.so\"}\n", id); return -1; }
    if (m->lib_path[0] && lib_start(m, err, sizeof err)) { json_text(err); printf("{\"error\":\"%s: %s\"}\n", id, err); return -1; }
    const char *mp = m->model_path; char mem_path[64]; int mem_fd = -1; size_t pl = strlen(m->model_path);
    if (pl > 4 && !strcmp(m->model_path + pl - 4, ".enc")) {
        mem_fd = open_protected(m, mem_path, sizeof mem_path, err, sizeof err);
        if (mem_fd < 0) { lib_stop(m); printf("{\"error\":\"%s: %s\"}\n", id, err); return -1; }
        mp = mem_path;
    }
    m->be = g_backend; m->bh = m->be->open(mp, m->w, m->h, err, sizeof err);
    if (mem_fd >= 0) close(mem_fd);
    if (!m->bh) { lib_stop(m); printf("{\"error\":\"open failed: %s\"}\n", err); return -1; }
    m->input = calloc((size_t)m->w * m->h * 3, 1);
    if (m->lib_has_pre) m->frame = calloc((size_t)FRAME_W * FRAME_H * 3, 1);
    st_reset(m);
    m->running = 1; printf("{\"started\":\"%s\"}\n", id); return 0;
}
static void cmd_stop(const char *id) { model_t *m = find(id); if (!m || !m->running) return; lib_stop(m); m->be->close(m->bh); free(m->input); free(m->frame); m->input = m->frame = 0; m->running = 0; printf("{\"stopped\":\"%s\"}\n", id); }
static void cmd_unload(const char *id) { model_t *m = find(id); if (!m) return; cmd_stop(id); for (int i = 0; i < m->nc; i++) free(m->labels[i]); m->used = 0; printf("{\"unloaded\":\"%s\"}\n", id); }
static void cmd_list(void) {
    printf("{\"models\":[");
    int first = 1;
    for (int i = 0; i < MAX_MODELS; i++) if (g_models[i].used) {
        model_t *m = &g_models[i];
        printf("%s{\"id\":\"%s\",\"running\":%d,\"input\":[%d,%d],\"fps\":%.1f,\"frames\":%ld,\"infer_ms\":%.1f", first ? "" : ",", m->id, m->running, m->w, m->h, m->fps, m->frames, m->infer_ms);
        if (m->st_n) { printf(",\"stats\":"); st_json(stdout, m); }
        putchar('}');
        first = 0;
    }
    puts("]}");
}

/* ---- frame source (PC: synthetic; camera: videoproc pull for this model's size) ------------- */
static long g_seq;
static void get_frame(model_t *m) {
    if (m->frame) memset(m->frame, (g_seq & 0xff), (size_t)FRAME_W * FRAME_H * 3);    /* the library makes the model input from it */
    else memset(m->input, (g_seq & 0xff), (size_t)m->w * m->h * 3);
}

/* The library failed: say why once, stop this slot, leave the others and the daemon running. */
static void lib_failed(model_t *m, char *err) {
    json_text(err); printf("{\"error\":\"%s: %s\",\"model\":\"%s\",\"stopped\":true}\n", m->id, err, m->id); fflush(stdout);
    char id[64]; snprintf(id, sizeof id, "%s", m->id); cmd_stop(id);
}

/* ---- main loop ---------------------------------------------------------- */
static int handle(char *line) {
    char cmd[16], arg[300] = ""; if (sscanf(line, "%15s %299s", cmd, arg) < 1) return 0;
    if (!strcmp(cmd, "load")) cmd_load(arg); else if (!strcmp(cmd, "start")) cmd_start(arg);
    else if (!strcmp(cmd, "stop")) cmd_stop(arg); else if (!strcmp(cmd, "unload")) cmd_unload(arg);
    else if (!strcmp(cmd, "stats")) { model_t *m = find(arg); if (m && m->st_n) { printf("{\"stats\":"); st_json(stdout, m); puts("}"); } else printf("{\"error\":\"no measured frames for %s\"}\n", arg); }
    else if (!strcmp(cmd, "list")) cmd_list(); else if (!strcmp(cmd, "quit")) return 1;
    else printf("{\"error\":\"unknown command %s\"}\n", cmd);
    fflush(stdout); return 0;
}

int main(int argc, char **argv) {
    const char *fifo = "/tmp/aid.ctl", *bname = "mock"; int once = 0, load_failed = 0;
    signal(SIGPIPE, SIG_IGN);
    if (getenv("AID_LICENSE_KEY")) snprintf(g_license, sizeof g_license, "%s", getenv("AID_LICENSE_KEY"));
    {   /* aid-prepost sits next to this program unless --prepost-host says otherwise */
        char self[300]; ssize_t k = readlink("/proc/self/exe", self, sizeof self - 1);
        if (k > 0) { self[k] = 0; char *s = strrchr(self, '/'); if (s) { *s = 0; snprintf(g_host, sizeof g_host, "%s/aid-prepost", self); } }
        if (!g_host[0]) snprintf(g_host, sizeof g_host, "aid-prepost");
    }
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--ctl") && i + 1 < argc) fifo = argv[++i];
        else if (!strcmp(argv[i], "--backend") && i + 1 < argc) bname = argv[++i];
        else if (!strcmp(argv[i], "--load") && i + 1 < argc) { if (!cmd_load(argv[++i])) { model_t *m = &g_models[0]; for (int k = 0; k < MAX_MODELS; k++) if (g_models[k].used) m = &g_models[k]; g_backend = aid_backend_by_name(bname); if (g_backend && cmd_start(m->id)) load_failed = 1; } else load_failed = 1; }
        else if (!strcmp(argv[i], "--once")) once = 1;
        else if (!strcmp(argv[i], "--bench") && i + 1 < argc) g_bench = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--bench-out") && i + 1 < argc) g_bench_out = argv[++i];
        else if (!strcmp(argv[i], "--prepost-host") && i + 1 < argc) snprintf(g_host, sizeof g_host, "%s", argv[++i]);
        else if (!strcmp(argv[i], "--prepost-budget-ms") && i + 1 < argc) g_budget_ms = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--prepost-mem-mb") && i + 1 < argc) g_mem_mb = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--target") && i + 1 < argc) g_target = argv[++i];
        else if (!strcmp(argv[i], "--license-key-file") && i + 1 < argc) {      /* a file, not an argument: arguments show in the process list */
            FILE *lf = fopen(argv[++i], "r");
            if (!lf || !fgets(g_license, sizeof g_license, lf)) { fprintf(stderr, "cannot read the licence key file %s\n", argv[i]); return 2; }
            fclose(lf); g_license[strcspn(g_license, "\r\n")] = 0;
        }
    }
    if ((once || g_bench) && load_failed) { fflush(stdout); return 1; }       /* --once with a model that did not start: nothing to wait for */
    g_backend = aid_backend_by_name(bname);
    if (!g_backend) { fprintf(stderr, "no backend %s in this build\n", bname); return 2; }
    unlink(fifo); if (mkfifo(fifo, 0666)) { perror("mkfifo"); return 1; }
    int fd = open(fifo, O_RDONLY | O_NONBLOCK); FILE *cf = fdopen(fd, "r");
    fprintf(stderr, "aid: backend=%s control fifo=%s\n", g_backend->name, fifo);
    char line[400]; obj_t objs[MAX_OBJ]; aid_outputs outs; int rc = 0;
    for (;;) {
        while (fgets(line, sizeof line, cf)) if (handle(line)) goto out;
        clearerr(cf);
        int did = 0; double t = now_s(); g_seq++;
        for (int i = 0; i < MAX_MODELS; i++) {
            model_t *m = &g_models[i];
            if (!m->used || !m->running || t - m->last_t < 1.0 / m->fps) continue;
            m->last_t = t; m->lib_us = 0; double c0 = now_s(); get_frame(m); double c1 = now_s();
            char lerr[256] = ""; wpp_geometry geom = { 1, 1, 0, 0, m->w, m->h, m->w, m->h };
            if (m->frame && lib_preprocess(m, m->frame, FRAME_W, FRAME_H, (uint32_t)g_seq, &geom, lerr, sizeof lerr)) { lib_failed(m, lerr); if (once || g_bench) { rc = 1; goto out; } continue; }
            double t0 = now_s();
            if (m->be->run(m->bh, m->input, &outs)) { fprintf(stderr, "%s: run failed\n", m->id); continue; }
            double c3 = now_s(), ms = (c3 - t0) * 1e3; m->frames++; m->infer_ms = m->frames == 1 ? ms : 0.9 * m->infer_ms + 0.1 * ms;
            int n = m->lib_path[0] ? lib_decode(m, &outs, &geom, objs, lerr, sizeof lerr) : decode_yolo(m, &outs, objs);
            if (n < 0) { lib_failed(m, lerr); if (once || g_bench) { rc = 1; goto out; } continue; }
            double c4 = now_s();
            printf("{\"model\":\"%s\",\"seq\":%ld,\"ts\":%.3f,\"infer_ms\":%.1f,\"pre_ms\":%.2f,\"post_ms\":%.2f,\"objects\":[", m->id, g_seq, t, ms, (t0 - c1) * 1e3, (c4 - c3) * 1e3);
            for (int k = 0; k < n; k++) printf("%s{\"box\":[%.4f,%.4f,%.4f,%.4f],\"score\":%.4f,\"class\":%d,\"label\":\"%s\"}", k ? "," : "", objs[k].x1, objs[k].y1, objs[k].x2, objs[k].y2, objs[k].score, objs[k].cls, objs[k].cls < m->nc ? m->labels[objs[k].cls] : "?");
            puts("]}"); fflush(stdout); did = 1;
            {   double c5 = now_s(), hand = (t0 - c1 + c4 - c3) * 1e3 - m->lib_us / 1e3;
                double st[ST_N] = { (c1 - c0) * 1e3, (t0 - c1) * 1e3, ms, (c4 - c3) * 1e3, m->lib_path[0] && hand > 0 ? hand : 0, (c5 - c4) * 1e3, (c5 - c0) * 1e3 };
                st_add(m, st, c0, n); }
            if (once) goto out;
        }
        if (g_bench) {      /* done when every running model has its frames */
            int left = 0, any = 0;
            for (int i = 0; i < MAX_MODELS; i++) if (g_models[i].used && g_models[i].running) { any = 1; if (g_models[i].st_n + 1 < g_bench) left = 1; }
            if (!any) { rc = 1; goto out; }
            if (!left) {
                FILE *bo = g_bench_out ? fopen(g_bench_out, "w") : 0;
                for (int i = 0; i < MAX_MODELS; i++) if (g_models[i].used && g_models[i].running) {
                    st_table(stderr, &g_models[i]); printf("RESULT "); st_json(stdout, &g_models[i]); putchar('\n');
                    if (bo) { st_json(bo, &g_models[i]); fputc('\n', bo); }
                }
                if (bo) fclose(bo);
                fflush(stdout); goto out;
            }
        }
        if (!did) usleep(g_bench ? 500 : 5000);
    }
out:
    for (int i = 0; i < MAX_MODELS; i++) if (g_models[i].used) cmd_unload(g_models[i].id);
    fclose(cf); unlink(fifo); return rc;
}
