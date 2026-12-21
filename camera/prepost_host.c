/* aid-prepost: runs one vendor pre/post-processing library, away from the camera daemon.
 *
 *   aid-prepost <prepost.so> <package dir> <target> <socket fd> <shm fd> <memory limit MB>
 *
 * Started by aid, never by hand. Before the library is loaded this process gives up what it
 * can: the root user (when it has it), new privileges, core dumps, file writes, most of its
 * address space, and by a system call filter: sockets, new processes and threads, exec,
 * signals to other processes, opening a file for writing, and changes to the file tree. Then it loads the library, calls
 * wpp_create, and serves requests until the socket closes.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <endian.h>
#include <grp.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include "prepost_ipc.h"

#define MAX_CFG 256
#define MAX_LABELS 1000

static char g_last_error[160];

static void on_log(void *ctx, wpp_log_level level, const char *msg) {
    (void)ctx;
    static const char *names[] = { "error", "warn", "info", "debug" };
    if (!msg) return;
    if (level <= WPP_LOG_WARN) snprintf(g_last_error, sizeof g_last_error, "%s", msg);
    if (level <= WPP_LOG_INFO) fprintf(stderr, "prepost[%s]: %s\n", names[level > 3 ? 3 : level], msg);
}

/* ---- giving up rights ---------------------------------------------------- */

#if defined(__x86_64__)
#define WPH_ARCH AUDIT_ARCH_X86_64
#elif defined(__aarch64__)
#define WPH_ARCH AUDIT_ARCH_AARCH64
#elif defined(__arm__)
#define WPH_ARCH AUDIT_ARCH_ARM
#elif defined(__riscv) && __riscv_xlen == 64
#define WPH_ARCH AUDIT_ARCH_RISCV64
#endif

static const int denied[] = {
#ifdef __NR_socket
    __NR_socket,
#endif
#ifdef __NR_socketpair
    __NR_socketpair,
#endif
#ifdef __NR_connect
    __NR_connect,
#endif
#ifdef __NR_bind
    __NR_bind,
#endif
#ifdef __NR_listen
    __NR_listen,
#endif
#ifdef __NR_accept
    __NR_accept,
#endif
#ifdef __NR_accept4
    __NR_accept4,
#endif
#ifdef __NR_fork
    __NR_fork,
#endif
#ifdef __NR_vfork
    __NR_vfork,
#endif
#ifdef __NR_clone
    __NR_clone,
#endif
#ifdef __NR_clone3
    __NR_clone3,
#endif
#ifdef __NR_execve
    __NR_execve,
#endif
#ifdef __NR_execveat
    __NR_execveat,
#endif
#ifdef __NR_ptrace
    __NR_ptrace,
#endif
#ifdef __NR_kill
    __NR_kill,
#endif
#ifdef __NR_tkill
    __NR_tkill,
#endif
#ifdef __NR_tgkill
    __NR_tgkill,
#endif
#ifdef __NR_creat
    __NR_creat,
#endif
#ifdef __NR_openat2
    __NR_openat2,
#endif
#ifdef __NR_unlink
    __NR_unlink,
#endif
#ifdef __NR_unlinkat
    __NR_unlinkat,
#endif
#ifdef __NR_rename
    __NR_rename,
#endif
#ifdef __NR_renameat
    __NR_renameat,
#endif
#ifdef __NR_renameat2
    __NR_renameat2,
#endif
#ifdef __NR_mkdir
    __NR_mkdir,
#endif
#ifdef __NR_mkdirat
    __NR_mkdirat,
#endif
#ifdef __NR_rmdir
    __NR_rmdir,
#endif
#ifdef __NR_chmod
    __NR_chmod,
#endif
#ifdef __NR_fchmod
    __NR_fchmod,
#endif
#ifdef __NR_fchmodat
    __NR_fchmodat,
#endif
#ifdef __NR_mount
    __NR_mount,
#endif
#ifdef __NR_umount2
    __NR_umount2,
#endif
#ifdef __NR_reboot
    __NR_reboot,
#endif
#ifdef __NR_init_module
    __NR_init_module,
#endif
#ifdef __NR_finit_module
    __NR_finit_module,
#endif
#ifdef __NR_delete_module
    __NR_delete_module,
#endif
};
#define N_DENIED ((int)(sizeof denied / sizeof denied[0]))

/* Returns 1 when the filter is on. A denied call fails with EPERM; the process goes on. */
static int filter_syscalls(void) {
#ifdef WPH_ARCH
    static struct sock_filter prog[20 + 2 * sizeof denied / sizeof denied[0]];
    int n = 0;
    prog[n++] = (struct sock_filter)BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch));
    prog[n++] = (struct sock_filter)BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, WPH_ARCH, 1, 0);
    prog[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);   /* a call made through another ABI */
    prog[n++] = (struct sock_filter)BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr));
#if defined(__x86_64__)
    prog[n++] = (struct sock_filter)BPF_JUMP(BPF_JMP | BPF_JGE | BPF_K, 0x40000000u, 0, 1);  /* x32 calls */
    prog[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);
#endif
    /* files may be opened for reading only: open(path, flags) and openat(dir, path, flags) with a write or create flag fail */
    static const struct { int nr, arg; } opens[] = {
#ifdef __NR_open
        { __NR_open, 1 },
#endif
#ifdef __NR_openat
        { __NR_openat, 2 },
#endif
    };
    for (unsigned i = 0; i < sizeof opens / sizeof opens[0]; i++) {
        unsigned off = (unsigned)offsetof(struct seccomp_data, args) + 8u * (unsigned)opens[i].arg + (__BYTE_ORDER == __BIG_ENDIAN ? 4u : 0u);
        prog[n++] = (struct sock_filter)BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)opens[i].nr, 0, 4);
        prog[n++] = (struct sock_filter)BPF_STMT(BPF_LD | BPF_W | BPF_ABS, off);
        prog[n++] = (struct sock_filter)BPF_JUMP(BPF_JMP | BPF_JSET | BPF_K, O_WRONLY | O_RDWR | O_CREAT | O_TRUNC | O_APPEND, 0, 1);
        prog[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | (EPERM & SECCOMP_RET_DATA));
        prog[n++] = (struct sock_filter)BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr));
    }
    for (int i = 0; i < N_DENIED; i++) {
        prog[n++] = (struct sock_filter)BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, (unsigned)denied[i], 0, 1);
        prog[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | (EPERM & SECCOMP_RET_DATA));
    }
    prog[n++] = (struct sock_filter)BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW);
    struct sock_fprog fp = { (unsigned short)n, prog };
    return prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &fp) == 0;
#else
    return 0;
#endif
}

static int drop_rights(long mem_mb) {
    int state = 0;
    if (dup2(2, 1) < 0) { /* the library's printf must not reach aid's result stream */ }
    if (geteuid() == 0) {                       /* cameras run their daemons as root: the library does not */
        gid_t g = 65534;
        if (!setgroups(1, &g) && !setgid(65534) && !setuid(65534)) state |= 1;
    }
    prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);
    struct rlimit zero = { 0, 0 }, mem = { (rlim_t)mem_mb << 20, (rlim_t)mem_mb << 20 };
    setrlimit(RLIMIT_CORE, &zero);
    setrlimit(RLIMIT_FSIZE, &zero);             /* no file can grow */
    signal(SIGXFSZ, SIG_IGN);                   /* a write past that limit fails instead of ending the process */
    if (mem_mb > 0) setrlimit(RLIMIT_AS, &mem);
    if (filter_syscalls()) state |= 2;
    return state;
}

/* ---- model.cfg and labels.txt, the same text the daemon reads -------------- */

static char *g_keys[MAX_CFG], *g_vals[MAX_CFG], *g_labels[MAX_LABELS];
static int g_ncfg, g_nlabels;

static const char *cfg_get(const char *key, const char *fallback) {
    for (int i = 0; i < g_ncfg; i++) if (!strcmp(g_keys[i], key)) return g_vals[i];
    return fallback;
}

static int read_package(const char *dir) {
    char p[512], line[512];
    snprintf(p, sizeof p, "%s/model.cfg", dir);
    FILE *f = fopen(p, "r"); if (!f) return -1;
    while (g_ncfg < MAX_CFG && fgets(line, sizeof line, f)) {
        char *h = strchr(line, '#'); if (h) *h = 0;
        char *eq = strchr(line, '='); if (!eq) continue; *eq = 0;
        char *k = line, *v = eq + 1;
        while (*k == ' ' || *k == '\t') k++;
        char *e = k + strlen(k); while (e > k && (e[-1] == ' ' || e[-1] == '\t')) *--e = 0;
        while (*v == ' ' || *v == '\t') v++;
        v[strcspn(v, "\r\n")] = 0;
        e = v + strlen(v); while (e > v && (e[-1] == ' ' || e[-1] == '\t')) *--e = 0;
        for (char *c = k; *c; c++) if (*c >= 'a' && *c <= 'z') *c -= 32;
        g_keys[g_ncfg] = strdup(k); g_vals[g_ncfg] = strdup(v); g_ncfg++;
    }
    fclose(f);
    snprintf(p, sizeof p, "%s/labels.txt", dir);
    f = fopen(p, "r"); if (!f) return -1;
    while (g_nlabels < MAX_LABELS && fgets(line, sizeof line, f)) { line[strcspn(line, "\r\n")] = 0; if (*line) g_labels[g_nlabels++] = strdup(line); }
    fclose(f);
    return 0;
}

static int read_all(int fd, void *buf, size_t n) {
    for (size_t got = 0; got < n;) { ssize_t r = read(fd, (char *)buf + got, n - got); if (r <= 0) { if (r < 0 && errno == EINTR) continue; return -1; } got += (size_t)r; }
    return 0;
}
static int write_all(int fd, const void *buf, size_t n) {
    for (size_t put = 0; put < n;) { ssize_t r = write(fd, (const char *)buf + put, n - put); if (r <= 0) { if (r < 0 && errno == EINTR) continue; return -1; } put += (size_t)r; }
    return 0;
}

static int in_range(uint64_t off, uint64_t len, uint64_t size) { return off <= size && len <= size - off; }

static size_t image_bytes(int fmt, int w, int h) {
    if (fmt == WPP_FMT_NV12) return (size_t)w * h * 3 / 2;
    if (fmt == WPP_FMT_GRAY) return (size_t)w * h;
    return (size_t)w * h * 3;
}

static void image_planes(wpp_image *im, uint8_t *base) {
    size_t wh = (size_t)im->width * im->height;
    switch (im->format) {
    case WPP_FMT_NV12: im->plane[0] = base; im->plane[1] = base + wh; im->stride[0] = im->stride[1] = im->width; break;
    case WPP_FMT_RGB_PLANAR: case WPP_FMT_BGR_PLANAR:
        for (int k = 0; k < 3; k++) { im->plane[k] = base + k * wh; im->stride[k] = im->width; } break;
    case WPP_FMT_GRAY: im->plane[0] = base; im->stride[0] = im->width; break;
    default: im->plane[0] = base; im->stride[0] = im->width * 3; break;
    }
}

int main(int argc, char **argv) {
    if (argc != 7) { fprintf(stderr, "aid-prepost is started by aid\n"); return 2; }
    const char *so = argv[1], *dir = argv[2], *target = argv[3];
    int ctl = atoi(argv[4]), shm_fd = atoi(argv[5]); long mem_mb = atol(argv[6]);

    wph_hello hello; memset(&hello, 0, sizeof hello);
    hello.sandbox = drop_rights(mem_mb);

    uint32_t (*f_abi)(void) = 0;
    int (*f_create)(const wpp_config *, wpp_info *, wpp_ctx **) = 0;
    int (*f_post)(wpp_ctx *, const wpp_tensor *, int32_t, const wpp_geometry *, wpp_object *, int32_t, int32_t *) = 0;
    int (*f_pre)(wpp_ctx *, const wpp_image *, const wpp_image *, wpp_geometry *) = 0;
    void (*f_destroy)(wpp_ctx *) = 0;
    wpp_ctx *ctx = 0;

    hello.rc = WPP_E_INTERNAL;
    if (read_package(dir)) { snprintf(hello.error, sizeof hello.error, "cannot read model.cfg and labels.txt in the package"); goto greet; }
    void *lib = dlopen(so, RTLD_NOW | RTLD_LOCAL);
    if (!lib) { snprintf(hello.error, sizeof hello.error, "cannot load the library: %s", dlerror()); goto greet; }
    *(void **)&f_abi = dlsym(lib, "wpp_abi_version"); *(void **)&f_create = dlsym(lib, "wpp_create");
    *(void **)&f_post = dlsym(lib, "wpp_postprocess"); *(void **)&f_destroy = dlsym(lib, "wpp_destroy");
    *(void **)&f_pre = dlsym(lib, "wpp_preprocess");
    if (!f_abi || !f_create || !f_post || !f_destroy) { snprintf(hello.error, sizeof hello.error, "the library does not export the four required functions"); goto greet; }
    hello.abi = f_abi();
    if (hello.abi != WPP_ABI_VERSION) { snprintf(hello.error, sizeof hello.error, "the library is built for interface version %u, this camera uses %u", hello.abi, WPP_ABI_VERSION); goto greet; }

    wpp_config cfg; memset(&cfg, 0, sizeof cfg);
    cfg.struct_size = sizeof cfg;
    cfg.n_cfg = g_ncfg; cfg.cfg_keys = (const char *const *)g_keys; cfg.cfg_values = (const char *const *)g_vals;
    cfg.n_labels = g_nlabels; cfg.labels = (const char *const *)g_labels;
    cfg.input_width = atoi(cfg_get("WIDTH", "0")); cfg.input_height = atoi(cfg_get("HEIGHT", "0"));
    cfg.input_format = !strcmp(cfg_get("INPUT_FORMAT", "RGB"), "BGR") ? WPP_FMT_BGR_PLANAR : WPP_FMT_RGB_PLANAR;
    cfg.package_dir = dir; cfg.target = target; cfg.log = on_log;
    wpp_info info; memset(&info, 0, sizeof info); info.struct_size = sizeof info;
    hello.rc = f_create(&cfg, &info, &ctx);
    if (hello.rc != WPP_OK || !ctx) {
        if (hello.rc == WPP_OK) hello.rc = WPP_E_INTERNAL;
        snprintf(hello.error, sizeof hello.error, "wpp_create failed (code %d)%s%.110s", hello.rc, *g_last_error ? ": " : "", g_last_error);
        ctx = 0; goto greet;
    }
    hello.flags = info.flags; hello.max_objects = info.max_objects; hello.has_pre = f_pre != 0;
    if (info.vendor) snprintf(hello.vendor, sizeof hello.vendor, "%s", info.vendor);
    if (info.version) snprintf(hello.version, sizeof hello.version, "%s", info.version);

greet:
    if (write_all(ctl, &hello, sizeof hello) || hello.rc != WPP_OK) return 1;

    uint8_t *shm = 0; uint32_t shm_size = 0;
    for (;;) {
        wph_req rq; wph_rsp rs; memset(&rs, 0, sizeof rs);
        if (read_all(ctl, &rq, sizeof rq) || rq.op == WPH_OP_QUIT) break;
        struct timespec ta, tb; clock_gettime(CLOCK_MONOTONIC, &ta);
        if (rq.shm_size != shm_size) {
            if (shm) munmap(shm, shm_size);
            shm = mmap(0, rq.shm_size, PROT_READ | PROT_WRITE, MAP_SHARED, shm_fd, 0);
            if (shm == MAP_FAILED) { shm = 0; shm_size = 0; rs.rc = WPP_E_NOMEM; snprintf(rs.error, sizeof rs.error, "cannot map %u bytes of shared memory", rq.shm_size); goto answer; }
            shm_size = rq.shm_size;
        }
        g_last_error[0] = 0;
        if (rq.op == WPH_OP_POST) {
            wpp_tensor t[WPH_MAX_OUTPUTS]; memset(t, 0, sizeof t);
            if (rq.n_outputs < 0 || rq.n_outputs > WPH_MAX_OUTPUTS || rq.max_objects < 0 ||
                !in_range(rq.obj_offset, (uint64_t)rq.max_objects * sizeof(wpp_object), shm_size)) { rs.rc = WPP_E_ARG; goto answer; }
            for (int i = 0; i < rq.n_outputs; i++) {
                uint64_t count = 1;
                if (rq.out[i].ndim < 0 || rq.out[i].ndim > WPP_MAX_DIMS) { rs.rc = WPP_E_ARG; goto answer; }
                for (int d = 0; d < rq.out[i].ndim; d++) { t[i].dims[d] = rq.out[i].dims[d]; count *= (uint64_t)(rq.out[i].dims[d] > 0 ? rq.out[i].dims[d] : 0); }
                if (!in_range(rq.out[i].offset, count * sizeof(float), shm_size)) { rs.rc = WPP_E_ARG; goto answer; }
                t[i].struct_size = sizeof t[i]; t[i].name = ""; t[i].dtype = WPP_DT_FLOAT32; t[i].ndim = rq.out[i].ndim;
                t[i].data = shm + rq.out[i].offset; t[i].scale = 1.0f;
            }
            int32_t n = 0;
            rs.rc = f_post(ctx, t, rq.n_outputs, &rq.geom, (wpp_object *)(shm + rq.obj_offset), rq.max_objects, &n);
            if (rs.rc == WPP_OK && (n < 0 || n > rq.max_objects)) { rs.rc = WPP_E_INTERNAL; snprintf(g_last_error, sizeof g_last_error, "the library reported %d objects for a buffer of %d", n, rq.max_objects); n = 0; }
            rs.n_objects = n;
        } else if (rq.op == WPH_OP_PRE && f_pre) {
            wpp_image src, dst; memset(&src, 0, sizeof src); memset(&dst, 0, sizeof dst);
            src.struct_size = dst.struct_size = sizeof src;
            src.format = (wpp_format)rq.src_fmt; src.width = rq.src_w; src.height = rq.src_h; src.sequence = rq.sequence;
            dst.format = (wpp_format)rq.dst_fmt; dst.width = rq.dst_w; dst.height = rq.dst_h;
            if (rq.src_w <= 0 || rq.src_h <= 0 || rq.dst_w <= 0 || rq.dst_h <= 0 ||
                !in_range(rq.src_offset, image_bytes(rq.src_fmt, rq.src_w, rq.src_h), shm_size) ||
                !in_range(rq.dst_offset, image_bytes(rq.dst_fmt, rq.dst_w, rq.dst_h), shm_size)) { rs.rc = WPP_E_ARG; goto answer; }
            image_planes(&src, shm + rq.src_offset); image_planes(&dst, shm + rq.dst_offset);
            rs.rc = f_pre(ctx, &src, &dst, &rs.geom);
        } else {
            rs.rc = WPP_E_UNSUPPORTED;
        }
    answer:
        clock_gettime(CLOCK_MONOTONIC, &tb); rs.lib_us = (uint32_t)((tb.tv_sec - ta.tv_sec) * 1000000L + (tb.tv_nsec - ta.tv_nsec) / 1000);
        if (!rs.error[0]) snprintf(rs.error, sizeof rs.error, "%s", g_last_error);
        if (write_all(ctl, &rs, sizeof rs)) break;
    }
    if (ctx) f_destroy(ctx);
    return 0;
}
