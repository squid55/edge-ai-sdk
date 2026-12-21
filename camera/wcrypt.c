#include "wcrypt.h"
#include <stdio.h>
#include <string.h>

/* ---- SHA-256 (FIPS 180-4) ---------------------------------------------- */
typedef struct { uint32_t h[8]; uint8_t buf[64]; size_t n; uint64_t bits; } sha_t;
static const uint32_t K[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2 };
#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void sha_block(sha_t *s, const uint8_t *p) {
    uint32_t w[64], a = s->h[0], b = s->h[1], c = s->h[2], d = s->h[3], e = s->h[4], f = s->h[5], g = s->h[6], h = s->h[7];
    for (int i = 0; i < 16; i++) w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ (w[i - 15] >> 3), s1 = ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    for (int i = 0; i < 64; i++) {
        uint32_t t1 = h + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
        uint32_t t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d; s->h[4] += e; s->h[5] += f; s->h[6] += g; s->h[7] += h;
}
static void sha_init(sha_t *s) {
    static const uint32_t iv[8] = { 0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19 };
    memcpy(s->h, iv, sizeof iv); s->n = 0; s->bits = 0;
}
static void sha_add(sha_t *s, const uint8_t *p, size_t len) {
    s->bits += (uint64_t)len * 8;
    while (len) {
        size_t k = 64 - s->n; if (k > len) k = len;
        memcpy(s->buf + s->n, p, k); s->n += k; p += k; len -= k;
        if (s->n == 64) { sha_block(s, s->buf); s->n = 0; }
    }
}
static void sha_end(sha_t *s, uint8_t out[32]) {
    uint64_t bits = s->bits; uint8_t pad[72] = { 0x80 }, lenb[8];
    for (int i = 0; i < 8; i++) lenb[i] = (uint8_t)(bits >> (56 - 8 * i));
    sha_add(s, pad, (s->n < 56 ? 56 : 120) - s->n); sha_add(s, lenb, 8);
    for (int i = 0; i < 8; i++) { out[4 * i] = (uint8_t)(s->h[i] >> 24); out[4 * i + 1] = (uint8_t)(s->h[i] >> 16); out[4 * i + 2] = (uint8_t)(s->h[i] >> 8); out[4 * i + 3] = (uint8_t)s->h[i]; }
}
void wc_sha256(const uint8_t *data, size_t len, uint8_t out[32]) { sha_t s; sha_init(&s); sha_add(&s, data, len); sha_end(&s, out); }

void wc_hmac_sha256(const uint8_t *key, size_t keylen, const uint8_t *msg, size_t msglen, uint8_t out[32]) {
    uint8_t k[64] = { 0 }, pad[64], inner[32]; sha_t s;
    if (keylen > 64) wc_sha256(key, keylen, k); else memcpy(k, key, keylen);
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x36;
    sha_init(&s); sha_add(&s, pad, 64); sha_add(&s, msg, msglen); sha_end(&s, inner);
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x5c;
    sha_init(&s); sha_add(&s, pad, 64); sha_add(&s, inner, 32); sha_end(&s, out);
}

/* ---- ChaCha20 (RFC 8439) ------------------------------------------------ */
#define ROL(x, n) (((x) << (n)) | ((x) >> (32 - (n))))
#define QR(a, b, c, d) (a += b, d ^= a, d = ROL(d, 16), c += d, b ^= c, b = ROL(b, 12), a += b, d ^= a, d = ROL(d, 8), c += d, b ^= c, b = ROL(b, 7))
static uint32_t le32(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }

void wc_chacha20(uint8_t *data, size_t len, const uint8_t key[32], const uint8_t nonce[12], uint32_t counter) {
    uint32_t st[16] = { 0x61707865, 0x3320646e, 0x79622d32, 0x6b206574 };
    for (int i = 0; i < 8; i++) st[4 + i] = le32(key + 4 * i);
    for (int i = 0; i < 3; i++) st[13 + i] = le32(nonce + 4 * i);
    for (size_t off = 0; off < len; off += 64, counter++) {
        uint32_t x[16]; st[12] = counter; memcpy(x, st, sizeof x);
        for (int r = 0; r < 10; r++) {
            QR(x[0], x[4], x[8], x[12]); QR(x[1], x[5], x[9], x[13]); QR(x[2], x[6], x[10], x[14]); QR(x[3], x[7], x[11], x[15]);
            QR(x[0], x[5], x[10], x[15]); QR(x[1], x[6], x[11], x[12]); QR(x[2], x[7], x[8], x[13]); QR(x[3], x[4], x[9], x[14]);
        }
        size_t n = len - off < 64 ? len - off : 64;
        for (size_t i = 0; i < n; i++) { uint32_t w = x[i / 4] + st[i / 4]; data[off + i] ^= (uint8_t)(w >> (8 * (i % 4))); }
    }
}

/* ---- model.<ext>.enc ----------------------------------------------------- */
int wc_unseal(uint8_t *blob, size_t len, const char *license_key, uint8_t **model, size_t *model_len, char *err, size_t errlen) {
    static const uint8_t magic[8] = { 'W', 'P', 'K', 'E', 'N', 'C', '1', 0 };
    if (len < 9 || memcmp(blob, magic, 8)) { snprintf(err, errlen, "not a protected model file"); return -1; }
    size_t n = blob[8], p = 9 + n;
    if (len < p + 44) { snprintf(err, errlen, "protected model file is cut short"); return -1; }
    char kid[256]; memcpy(kid, blob + 9, n); kid[n] = 0;
    for (char *c = kid; *c; c++) if (*c == '"' || *c == '\\' || (unsigned char)*c < 32) *c = ' ';
    if (!license_key || !*license_key) { snprintf(err, errlen, "the model in this package is locked to the licence of %.60s, and this camera has no licence key", kid); return -1; }
    uint8_t msg[16 + 255], key[32], got[32];
    memcpy(msg, "wpk/1 model key\n", 16); memcpy(msg + 16, blob + 9, n);
    wc_hmac_sha256((const uint8_t *)license_key, strlen(license_key), msg, 16 + n, key);
    uint8_t *body = blob + p + 44; size_t blen = len - p - 44;
    wc_chacha20(body, blen, key, blob + p, 1);
    wc_sha256(body, blen, got);
    uint8_t diff = 0; for (int i = 0; i < 32; i++) diff |= got[i] ^ blob[p + 12 + i];
    memset(key, 0, sizeof key);
    if (diff) { snprintf(err, errlen, "the model in this package is locked to the licence of %.60s, and this camera's licence does not open it", kid); return -1; }
    *model = body; *model_len = blen; return 0;
}
