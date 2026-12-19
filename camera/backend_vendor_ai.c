/* Novatek vendor_ai backend. Compiles only inside the Novatek SDK tree (-DHAVE_NVT_SDK,
 * include paths and libs from the model-zoo samples/common.mk). Call order follows
 * novaic-model-zoo samples/util/util_model.c (CNN2.5 'AI2' path). CNN3.0: s/vendor_ai_/vendor_ai3_/.
 */
#ifdef HAVE_NVT_SDK
#include "backend.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "hdal.h"
#include "vendor_ai.h"
#include "vendor_ai_cpu/vendor_ai_cpu.h"

typedef struct {
    UINT32 proc_id;
    HD_COMMON_MEM_VB_BLK blk_model, blk_work;
    UINTPTR model_pa, model_va, work_pa, work_va;
    UINT32 model_size, work_size;
    VENDOR_AI_NET_INFO info;
    VENDOR_AI_BUF *in_buf, *out_buf;
    UINT32 *in_path, *out_path;
    float *fout[AID_MAX_OUTPUTS];
} nvt_t;

static int g_inited;
static UINT32 g_next_proc;

static int nvt_global_init(char *err, size_t errlen) {
    if (g_inited) return 0;
    /* hd_common_init / hd_common_mem_init are owned by the camera app (same process as videoproc). */
    UINT32 schd = VENDOR_AI_PROC_SCHD_FAIR;
    vendor_ai_cfg_set(VENDOR_AI_CFG_PLUGIN_ENGINE, vendor_ai_cpu1_get_engine());
    vendor_ai_cfg_set(VENDOR_AI_CFG_PROC_SCHD, &schd);
    if (vendor_ai_init() != HD_OK) { snprintf(err, errlen, "vendor_ai_init failed"); return -1; }
    g_inited = 1; return 0;
}

static void *nvt_open(const char *model_path, int w, int h, char *err, size_t errlen) {
    (void)w; (void)h;
    if (nvt_global_init(err, errlen)) return NULL;
    nvt_t *m = calloc(1, sizeof *m);
    m->proc_id = g_next_proc++;                     /* one slot per model: several run at once */

    /* 1. model binary into HDAL pool memory */
    FILE *f = fopen(model_path, "rb");
    if (!f) { snprintf(err, errlen, "open %s", model_path); free(m); return NULL; }
    fseek(f, 0, SEEK_END); m->model_size = ftell(f); fseek(f, 0, SEEK_SET);
    m->blk_model = hd_common_mem_get_block(HD_COMMON_MEM_CNN_POOL, m->model_size, DDR_ID0);
    m->model_pa = hd_common_mem_blk2pa(m->blk_model);
    m->model_va = (UINTPTR)hd_common_mem_mmap(HD_COMMON_MEM_MEM_TYPE_CACHE, m->model_pa, m->model_size);
    fread((void *)m->model_va, 1, m->model_size, f); fclose(f);
    hd_common_mem_flush_cache((void *)m->model_va, m->model_size);

    /* 2. configure and open the net */
    VENDOR_AI_NET_CFG_MODEL cfg_model = { .pa = m->model_pa, .va = m->model_va, .size = m->model_size };
    vendor_ai_net_set(m->proc_id, VENDOR_AI_NET_PARAM_CFG_MODEL, &cfg_model);
    VENDOR_AI_NET_CFG_BUF_OPT opt = { .method = VENDOR_AI_NET_BUF_OPT_SHRINK };   /* 15.1 MB -> 7.8 MB for yolov8n */
    vendor_ai_net_set(m->proc_id, VENDOR_AI_NET_PARAM_CFG_BUF_OPT, &opt);
    vendor_ai_net_open(m->proc_id);

    /* 3. work buffer: ask size, allocate, hand back */
    VENDOR_AI_NET_CFG_WORKBUF wbuf = {0};
    vendor_ai_net_get(m->proc_id, VENDOR_AI_NET_PARAM_CFG_WORKBUF, &wbuf);
    m->work_size = wbuf.size;
    m->blk_work = hd_common_mem_get_block(HD_COMMON_MEM_CNN_POOL, m->work_size, DDR_ID0);
    m->work_pa = hd_common_mem_blk2pa(m->blk_work);
    m->work_va = (UINTPTR)hd_common_mem_mmap(HD_COMMON_MEM_MEM_TYPE_CACHE, m->work_pa, m->work_size);
    wbuf.pa = m->work_pa; wbuf.va = m->work_va;
    vendor_ai_net_set(m->proc_id, VENDOR_AI_NET_PARAM_CFG_WORKBUF, &wbuf);

    /* 4. start, then learn the tensors */
    vendor_ai_net_start(m->proc_id);
    vendor_ai_net_get(m->proc_id, VENDOR_AI_NET_PARAM_INFO, &m->info);
    m->in_path  = calloc(m->info.in_buf_cnt,  sizeof(UINT32));
    m->out_path = calloc(m->info.out_buf_cnt, sizeof(UINT32));
    m->in_buf   = calloc(m->info.in_buf_cnt,  sizeof(VENDOR_AI_BUF));
    m->out_buf  = calloc(m->info.out_buf_cnt, sizeof(VENDOR_AI_BUF));
    vendor_ai_net_get(m->proc_id, VENDOR_AI_NET_PARAM_IN_PATH_LIST,  m->in_path);
    vendor_ai_net_get(m->proc_id, VENDOR_AI_NET_PARAM_OUT_PATH_LIST, m->out_path);
    for (UINT32 i = 0; i < m->info.in_buf_cnt;  i++) vendor_ai_net_get(m->proc_id, m->in_path[i],  &m->in_buf[i]);
    for (UINT32 i = 0; i < m->info.out_buf_cnt; i++) {
        vendor_ai_net_get(m->proc_id, m->out_path[i], &m->out_buf[i]);
        m->fout[i] = calloc(m->out_buf[i].size, sizeof(float));
    }
    return m;
}

static int nvt_run(void *h, const uint8_t *img, aid_outputs *o) {
    nvt_t *m = h;
    VENDOR_AI_BUF *in = &m->in_buf[0];
    /* image mode: planar uint8 planes at the input tensor's address (or NV12 if the model was built for it) */
    memcpy((void *)in->va, img, in->size);
    hd_common_mem_flush_cache((void *)in->va, in->size);
    vendor_ai_net_set(m->proc_id, m->in_path[0], in);
    if (vendor_ai_net_proc(m->proc_id) != HD_OK) return -1;      /* blocks ~15 ms yolov8n 640x384 on NT98566 */
    o->n = m->info.out_buf_cnt;
    for (UINT32 i = 0; i < m->info.out_buf_cnt; i++) {
        VENDOR_AI_BUF *ob = &m->out_buf[i];
        hd_common_mem_flush_cache((void *)ob->va, ob->size);
        /* fixed-point -> float with the tensor's scale; dims from the buffer header */
        vendor_ai_cpu_util_fixed2float((void *)ob->va, ob->fmt, m->fout[i], ob->scale_ratio, ob->width * ob->height * ob->channel);
        o->data[i] = m->fout[i]; o->ndim[i] = 4;
        o->dims[i][0] = 1; o->dims[i][1] = ob->channel; o->dims[i][2] = ob->height; o->dims[i][3] = ob->width;
    }
    return 0;
}

static void nvt_close(void *h) {
    nvt_t *m = h; if (!m) return;
    vendor_ai_net_stop(m->proc_id); vendor_ai_net_close(m->proc_id);
    for (UINT32 i = 0; i < m->info.out_buf_cnt; i++) free(m->fout[i]);
    hd_common_mem_munmap((void *)m->work_va, m->work_size);  hd_common_mem_release_block(m->blk_work);
    hd_common_mem_munmap((void *)m->model_va, m->model_size); hd_common_mem_release_block(m->blk_model);
    free(m->in_path); free(m->out_path); free(m->in_buf); free(m->out_buf); free(m);
}

const aid_backend aid_backend_vendor_ai = { "vendor_ai", nvt_open, nvt_run, nvt_close, 1 };
#endif
