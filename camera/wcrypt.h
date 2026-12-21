/* What the daemon needs to open a protected model (wsdk/protect.py): SHA-256, HMAC-SHA256 and ChaCha20 (RFC 8439).
 * Small and self-contained so the daemon has no library to depend on. Checked against the Python side in
 * tests/test_protect.py. */
#ifndef AID_WCRYPT_H
#define AID_WCRYPT_H
#include <stddef.h>
#include <stdint.h>

void wc_sha256(const uint8_t *data, size_t len, uint8_t out[32]);
void wc_hmac_sha256(const uint8_t *key, size_t keylen, const uint8_t *msg, size_t msglen, uint8_t out[32]);
void wc_chacha20(uint8_t *data, size_t len, const uint8_t key[32], const uint8_t nonce[12], uint32_t counter);

/* Open the bytes of a model.<ext>.enc file in place. On success *model and *model_len point inside blob.
 * Returns 0, or -1 with a reason in err (not a protected file, no licence, wrong licence). */
int wc_unseal(uint8_t *blob, size_t len, const char *license_key, uint8_t **model, size_t *model_len, char *err, size_t errlen);
#endif
