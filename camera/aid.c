/* aid: camera AI daemon skeleton in C.
 *
 * Mirrors wsdk/daemon.py so the two stay in step:
 *   model table (N slots)   each slot: dir with model.cfg + labels.txt + model.<ext>, its own backend handle, fps cap
 *   frame source             here: a synthetic frame (PC build); on a camera: HDAL videoproc output for that model's size
 *   control                  commands on a FIFO:  load <dir> | start <id> | stop <id> | unload <id> | list | quit
 *   output                   one JSON line per inference on stdout (on a camera: WebSocket/SSE relay + ONVIF M)
 *   postproc                 YOLO raw head decode + class-wise NMS, same math as wsdk/postproc.py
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
#include <sys/stat.h>
#include "backend.h"

#define MAX_MODELS 8
#define MAX_LABELS 1000
#define MAX_OBJ 64

typedef struct { float x1, y1, x2, y2, score; int cls; } obj_t;

typedef struct {
    int used, running;
    char id[64], dir[256], model_path[300];
    int w, h, nc;
    float conf_th, iou_th, fps;
    char op[16];
    char *labels[MAX_LABELS];
    void *bh; const aid_backend *be;
    double last_t; long frames; double infer_ms;
    uint8_t *input;      /* planar RGB w*h*3 */
} model_t;

static model_t g_models[MAX_MODELS];
static const aid_backend *g_backend;

static double now_s(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }

/* ---- cfg / labels ------------------------------------------------------- */
static int cfg_read(model_t *m) {
    char p[400]; snprintf(p, sizeof p, "%s/model.cfg", m->dir);
    FILE *f = fopen(p, "r"); if (!f) return -1;
    char line[256]; m->conf_th = 0.25f; m->iou_th = 0.45f; m->fps = 10; strcpy(m->op, "YOLO");
    while (fgets(line, sizeof line, f)) {
        char *h = strchr(line, '#'); if (h) *h = 0;
        char *eq = strchr(line, '='); if (!eq) continue; *eq = 0;
        char *k = line, *v = eq + 1; v[strcspn(v, "\r\n")] = 0;
        while (*k == ' ') k++;
        if (!strcmp(k, "WIDTH")) m->w = atoi(v); else if (!strcmp(k, "HEIGHT")) m->h = atoi(v);
        else if (!strcmp(k, "CONF_TH")) m->conf_th = atof(v); else if (!strcmp(k, "IOU_TH")) m->iou_th = atof(v);
        else if (!strcmp(k, "FPS")) m->fps = atof(v); else if (!strcmp(k, "OPERATION")) snprintf(m->op, sizeof m->op, "%s", v);
    }
    fclose(f);
    snprintf(p, sizeof p, "%s/labels.txt", m->dir); f = fopen(p, "r"); if (!f) return -1;
    m->nc = 0;
    while (m->nc < MAX_LABELS && fgets(line, sizeof line, f)) { line[strcspn(line, "\r\n")] = 0; if (*line) m->labels[m->nc++] = strdup(line); }
    fclose(f);
    const char *exts[] = { "model.bin", "model.nvtm", "model.onnx" };
    for (int i = 0; i < 3; i++) { snprintf(p, sizeof p, "%s/%s", m->dir, exts[i]); struct stat st; if (!stat(p, &st)) { strcpy(m->model_path, p); break; } }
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
    for (int i = 0; i < nc && k < MAX_OBJ; i++) {
        int keep = 1;
        for (int j = 0; j < k; j++) if (out[j].cls == cand[i].cls && iou(&out[j], &cand[i]) >= m->iou_th) { keep = 0; break; }
        if (keep) out[k++] = cand[i];
    }
    return k;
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
static int cmd_start(const char *id) {
    model_t *m = find(id); if (!m) { puts("{\"error\":\"no such model\"}"); return -1; }
    if (m->running) return 0;
    char err[128] = "";
    m->be = g_backend; m->bh = m->be->open(m->model_path, m->w, m->h, err, sizeof err);
    if (!m->bh) { printf("{\"error\":\"open failed: %s\"}\n", err); return -1; }
    m->input = calloc((size_t)m->w * m->h * 3, 1); m->running = 1; printf("{\"started\":\"%s\"}\n", id); return 0;
}
static void cmd_stop(const char *id) { model_t *m = find(id); if (!m || !m->running) return; m->be->close(m->bh); free(m->input); m->input = 0; m->running = 0; printf("{\"stopped\":\"%s\"}\n", id); }
static void cmd_unload(const char *id) { model_t *m = find(id); if (!m) return; cmd_stop(id); for (int i = 0; i < m->nc; i++) free(m->labels[i]); m->used = 0; printf("{\"unloaded\":\"%s\"}\n", id); }
static void cmd_list(void) {
    printf("{\"models\":[");
    int first = 1;
    for (int i = 0; i < MAX_MODELS; i++) if (g_models[i].used) {
        model_t *m = &g_models[i];
        printf("%s{\"id\":\"%s\",\"running\":%d,\"input\":[%d,%d],\"fps\":%.1f,\"frames\":%ld,\"infer_ms\":%.1f}", first ? "" : ",", m->id, m->running, m->w, m->h, m->fps, m->frames, m->infer_ms);
        first = 0;
    }
    puts("]}");
}

/* ---- frame source (PC: synthetic; camera: videoproc pull for this model's size) ------------- */
static long g_seq;
static void get_frame(model_t *m) { memset(m->input, (g_seq & 0xff), (size_t)m->w * m->h * 3); }

/* ---- main loop ---------------------------------------------------------- */
static int handle(char *line) {
    char cmd[16], arg[300] = ""; if (sscanf(line, "%15s %299s", cmd, arg) < 1) return 0;
    if (!strcmp(cmd, "load")) cmd_load(arg); else if (!strcmp(cmd, "start")) cmd_start(arg);
    else if (!strcmp(cmd, "stop")) cmd_stop(arg); else if (!strcmp(cmd, "unload")) cmd_unload(arg);
    else if (!strcmp(cmd, "list")) cmd_list(); else if (!strcmp(cmd, "quit")) return 1;
    else printf("{\"error\":\"unknown command %s\"}\n", cmd);
    fflush(stdout); return 0;
}

int main(int argc, char **argv) {
    const char *fifo = "/tmp/aid.ctl", *bname = "mock"; int once = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--ctl") && i + 1 < argc) fifo = argv[++i];
        else if (!strcmp(argv[i], "--backend") && i + 1 < argc) bname = argv[++i];
        else if (!strcmp(argv[i], "--load") && i + 1 < argc) { if (!cmd_load(argv[++i])) { model_t *m = &g_models[0]; for (int k = 0; k < MAX_MODELS; k++) if (g_models[k].used) m = &g_models[k]; g_backend = aid_backend_by_name(bname); if (g_backend) cmd_start(m->id); } }
        else if (!strcmp(argv[i], "--once")) once = 1;
    }
    g_backend = aid_backend_by_name(bname);
    if (!g_backend) { fprintf(stderr, "no backend %s in this build\n", bname); return 2; }
    unlink(fifo); if (mkfifo(fifo, 0666)) { perror("mkfifo"); return 1; }
    int fd = open(fifo, O_RDONLY | O_NONBLOCK); FILE *cf = fdopen(fd, "r");
    fprintf(stderr, "aid: backend=%s control fifo=%s\n", g_backend->name, fifo);
    char line[400]; obj_t objs[MAX_OBJ]; aid_outputs outs;
    for (;;) {
        while (fgets(line, sizeof line, cf)) if (handle(line)) goto out;
        clearerr(cf);
        int did = 0; double t = now_s(); g_seq++;
        for (int i = 0; i < MAX_MODELS; i++) {
            model_t *m = &g_models[i];
            if (!m->used || !m->running || t - m->last_t < 1.0 / m->fps) continue;
            m->last_t = t; get_frame(m);
            double t0 = now_s();
            if (m->be->run(m->bh, m->input, &outs)) { fprintf(stderr, "%s: run failed\n", m->id); continue; }
            double ms = (now_s() - t0) * 1e3; m->frames++; m->infer_ms = m->frames == 1 ? ms : 0.9 * m->infer_ms + 0.1 * ms;
            int n = decode_yolo(m, &outs, objs);
            printf("{\"model\":\"%s\",\"seq\":%ld,\"ts\":%.3f,\"infer_ms\":%.1f,\"objects\":[", m->id, g_seq, t, ms);
            for (int k = 0; k < n; k++) printf("%s{\"box\":[%.4f,%.4f,%.4f,%.4f],\"score\":%.4f,\"class\":%d,\"label\":\"%s\"}", k ? "," : "", objs[k].x1, objs[k].y1, objs[k].x2, objs[k].y2, objs[k].score, objs[k].cls, objs[k].cls < m->nc ? m->labels[objs[k].cls] : "?");
            puts("]}"); fflush(stdout); did = 1;
            if (once) goto out;
        }
        if (!did) usleep(5000);
    }
out:
    for (int i = 0; i < MAX_MODELS; i++) if (g_models[i].used) cmd_unload(g_models[i].id);
    fclose(cf); unlink(fifo); return 0;
}
