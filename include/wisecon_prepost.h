/* wisecon_prepost.h: pre- and post-processing plug-in interface, ABI 1
 *
 * A model vendor implements the functions below and builds them into a
 * shared library. The library travels inside the .wpk package next to the
 * model, and the camera calls it once per frame:
 *
 *     camera frame -> [wpp_preprocess] -> NPU runs the model -> [wpp_postprocess] -> objects
 *
 * What the vendor writes:
 *     wpp_abi_version   required
 *     wpp_create        required
 *     wpp_postprocess   required
 *     wpp_destroy       required
 *     wpp_preprocess    optional. Leave it out and the camera resizes the
 *                       frame itself, as model.cfg says (WIDTH, HEIGHT,
 *                       LETTERBOX, INPUT_FORMAT).
 *
 * The same source is built twice, and both files go into the package:
 *     prepost.so      for the camera's processor. The camera loads this one.
 *     prepost.pc.so   for the PC that builds the package. It is used there
 *                     for the accuracy verdict and by the simulator, and a
 *                     camera never loads it.
 * A package for the PC simulator alone (target "pc") carries prepost.pc.so
 * only. examples/prepost_yolov8 builds both from one file.
 *
 * Results are boxes (wpp_object). Key points, masks and free-form
 * attributes are not part of ABI 1.
 * The model file is protected by the package tool (--protect), not by this
 * library: there is no decryption hook in ABI 1.
 *
 * Rules for the library:
 *   - C linkage, no dependency other than libc and libm. C++ inside is fine
 *     if the C++ runtime is linked statically.
 *   - The camera owns every buffer it passes in. Do not keep a pointer to
 *     one after the call returns, and do not free it.
 *   - One context serves one model slot and is called from one thread at a
 *     time. Keep all state in the context, none in globals: two slots may
 *     load the same library.
 *   - Do not start threads, open sockets, or touch files outside
 *     wpp_config.package_dir. The camera runs the library with reduced
 *     rights and stops a call that runs past its time budget.
 *   - Do not write to stdout or stderr. Use wpp_config.log.
 *   - Return WPP_OK or a negative WPP_E_* code. Never exit() or abort().
 *
 * Loaded by the PC simulator and the verdict (wsdk/prepost.py) and by the
 * camera daemon, which runs it in a helper process (camera/prepost_host.c).
 * Points still open are at the end of the file.
 */
#ifndef WISECON_PREPOST_H
#define WISECON_PREPOST_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define WPP_ABI_VERSION 1u

#if defined(_WIN32)
#define WPP_EXPORT __declspec(dllexport)
#else
#define WPP_EXPORT __attribute__((visibility("default")))
#endif

/* ---- result codes ------------------------------------------------------ */

enum {
    WPP_OK            =  0,
    WPP_E_ARG         = -1,  /* bad argument or unexpected tensor shape */
    WPP_E_CONFIG      = -2,  /* a key in model.cfg is missing or invalid */
    WPP_E_NOMEM       = -3,
    WPP_E_UNSUPPORTED = -4,  /* frame format or tensor type not handled */
    WPP_E_INTERNAL    = -5
};

/* ---- images ------------------------------------------------------------ */

typedef enum {
    WPP_FMT_NV12       = 1,  /* plane 0: Y, plane 1: interleaved UV */
    WPP_FMT_RGB_PLANAR = 2,  /* planes 0,1,2: R, G, B */
    WPP_FMT_BGR_PLANAR = 3,  /* planes 0,1,2: B, G, R */
    WPP_FMT_RGB_PACKED = 4,  /* plane 0: RGBRGB... */
    WPP_FMT_BGR_PACKED = 5,  /* plane 0: BGRBGR... */
    WPP_FMT_GRAY       = 6   /* plane 0: Y */
} wpp_format;

typedef struct {
    uint32_t       struct_size;   /* sizeof(wpp_image), set by the camera */
    wpp_format     format;
    int32_t        width;         /* pixels */
    int32_t        height;
    uint8_t       *plane[3];      /* the source frame is read-only: write only into the destination of wpp_preprocess */
    int32_t        stride[3];     /* bytes per row of each plane */
    uint64_t       timestamp_us;  /* capture time, monotonic */
    uint32_t       sequence;      /* frame counter */
} wpp_image;

/* How the model input maps back to the source frame.
 *   model_x = frame_x * scale_x + pad_x
 *   model_y = frame_y * scale_y + pad_y
 * wpp_preprocess fills it; wpp_postprocess receives the same values. When
 * the camera does the resizing it fills the structure itself. */
typedef struct {
    float   scale_x, scale_y;
    float   pad_x, pad_y;             /* pixels in model input space */
    int32_t frame_width, frame_height;
    int32_t input_width, input_height;
} wpp_geometry;

/* ---- tensors ----------------------------------------------------------- */

typedef enum {
    WPP_DT_FLOAT32 = 1,
    WPP_DT_INT8    = 2,
    WPP_DT_UINT8   = 3,
    WPP_DT_INT16   = 4
} wpp_dtype;

#define WPP_MAX_DIMS 6

/* One model output. real_value = (stored_value - zero_point) * scale.
 * For WPP_DT_FLOAT32, scale is 1 and zero_point is 0.
 * The camera hands over FLOAT32 unless the library sets
 * WPP_FLAG_RAW_OUTPUTS in wpp_info.flags. */
typedef struct {
    uint32_t    struct_size;
    const char *name;                 /* output name from the model, may be "" */
    wpp_dtype   dtype;
    int32_t     ndim;
    int32_t     dims[WPP_MAX_DIMS];   /* as the model defines them */
    const void *data;                 /* dims product * element size bytes */
    float       scale;
    int32_t     zero_point;
} wpp_tensor;

/* ---- results ----------------------------------------------------------- */

/* One detected object. The box is in the SOURCE frame, each value 0..1
 * (x1,y1 top-left, x2,y2 bottom-right). Clamp to 0..1 before returning. */
typedef struct {
    float    x1, y1, x2, y2;
    float    score;       /* 0..1 */
    int32_t  class_id;    /* line number in labels.txt, from 0 */
    int32_t  track_id;    /* -1 if the library does not track */
    uint32_t reserved[4]; /* set to 0 */
} wpp_object;

/* ---- set-up ------------------------------------------------------------ */

typedef enum { WPP_LOG_ERROR = 0, WPP_LOG_WARN = 1, WPP_LOG_INFO = 2, WPP_LOG_DEBUG = 3 } wpp_log_level;

typedef struct {
    uint32_t struct_size;

    /* model.cfg, already parsed. Vendor keys are allowed; prefix them "X_". */
    int32_t             n_cfg;
    const char *const  *cfg_keys;
    const char *const  *cfg_values;

    /* labels.txt, one name per class */
    int32_t             n_labels;
    const char *const  *labels;

    /* what the model takes */
    int32_t    input_width, input_height;
    wpp_format input_format;      /* format wpp_preprocess must produce */

    /* unpacked package directory, read-only. Extra vendor files live here. */
    const char *package_dir;

    /* "nt98566", "pc", ... (manifest.json "target") */
    const char *target;

    /* message sink: one finished line of text per call (format it with
     * snprintf first). Safe to call from any wpp_* function. */
    void (*log)(void *log_ctx, wpp_log_level level, const char *message);
    void  *log_ctx;
} wpp_config;

#define WPP_FLAG_RAW_OUTPUTS  0x1u  /* pass outputs in the model's own type, not FLOAT32 */
#define WPP_FLAG_HAS_TRACKING 0x2u  /* track_id is filled */

typedef struct {
    uint32_t    struct_size;
    const char *vendor;       /* shown on the camera web page */
    const char *version;      /* the library's own version string */
    uint32_t    flags;        /* WPP_FLAG_* */
    int32_t     max_objects;  /* most objects one call can return; the camera sizes the result buffer from it. 0 = use MAX_OBJECTS from model.cfg */
} wpp_info;

typedef struct wpp_ctx wpp_ctx;   /* defined by the library */

/* ---- functions the library exports --------------------------------------- */

/* Return WPP_ABI_VERSION. The camera refuses a library built for another
 * major version before calling anything else. */
WPP_EXPORT uint32_t wpp_abi_version(void);

/* Called once when the model slot starts. Read the configuration, allocate
 * what is needed, fill *info and return the context in *ctx.
 * cfg and everything it points to are valid only during this call: copy
 * what you need (the log callback and log_ctx stay valid until wpp_destroy).
 * On failure return a WPP_E_* code and leave *ctx NULL. */
WPP_EXPORT int wpp_create(const wpp_config *cfg, wpp_info *info, wpp_ctx **ctx);

/* OPTIONAL. Turn one camera frame into the model input image.
 * Geometry and colour only: crop, resize, letterbox, colour conversion.
 * Numeric normalisation (scale, mean) stays in model.cfg and is applied by
 * the camera or baked into the converted model.
 *   src   camera frame
 *   dst   buffer of input_width x input_height in cfg.input_format,
 *         allocated by the camera; write the pixels into dst->plane[]
 *   geom  fill it so boxes can be mapped back to the frame */
WPP_EXPORT int wpp_preprocess(wpp_ctx *ctx, const wpp_image *src,
                              const wpp_image *dst, wpp_geometry *geom);

/* Turn the model outputs of one frame into objects.
 *   outputs, n_outputs  in the order the model declares them
 *   geom                mapping from this frame's pre-processing
 *   objects             result buffer owned by the camera
 *   max_objects         its capacity; write no more than this
 *   n_objects           how many were written. 0 is a normal result.
 * Thresholds and suppression of duplicate boxes are the library's job. */
WPP_EXPORT int wpp_postprocess(wpp_ctx *ctx,
                               const wpp_tensor *outputs, int32_t n_outputs,
                               const wpp_geometry *geom,
                               wpp_object *objects, int32_t max_objects,
                               int32_t *n_objects);

/* Called once when the slot stops. Free everything wpp_create allocated.
 * ctx may be NULL. */
WPP_EXPORT void wpp_destroy(wpp_ctx *ctx);

#ifdef __cplusplus
}
#endif

/* Still open
 *
 * 1. The time budget per call is 200 ms by default (the slot stops when it
 *    is exceeded). The right figure per camera model is to be set from board
 *    measurements.
 * 2. Whether wpp_preprocess costs the fast path on targets where the NPU
 *    takes the camera's NV12 frame through the hardware scaler. To be
 *    measured on a board.
 */
#endif /* WISECON_PREPOST_H */
