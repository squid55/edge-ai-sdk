"""Model protection: the model file inside a signed package is encrypted with a key made from the licence.

    key  = HMAC-SHA256(licence sign key, "wpk/1 model key\\n" + customer id)
    data = ChaCha20(key, random 96-bit nonce, counter 1)            RFC 8439 section 2.4

A camera (or simulator) that holds the same licence key opens it in memory; nothing else can. The package hash
and signature cover the encrypted file, so a changed file is refused before it is opened; the hash of the
original model is kept in the file header to tell a wrong licence from a good one.

What this does and does not do: the model cannot be read from a package file or a memory card, and it does not
load on a camera of another customer. It is one key per licence, not per camera, and a person with full access
to a camera that holds the licence can still take the model out of memory.

File layout (model.<ext>.enc):  "WPKENC1\\0" | u8 id length | customer id | 12-byte nonce | 32-byte SHA-256 of the model | data
"""
import hashlib
import hmac
import os

import numpy as np

MAGIC = b'WPKENC1\x00'
SUFFIX = '.enc'


def derive_key(sign_key, key_id):
    return hmac.new(sign_key.encode(), b'wpk/1 model key\n' + key_id.encode(), 'sha256').digest()


def _rotl(x, n):
    return (x << np.uint32(n)) | (x >> np.uint32(32 - n))


def chacha20(data, key, nonce, counter=1):
    """XOR data with the ChaCha20 key stream (RFC 8439). The same call encrypts and decrypts."""
    if len(key) != 32 or len(nonce) != 12:
        raise ValueError('ChaCha20 needs a 32-byte key and a 12-byte nonce')
    const = np.frombuffer(b'expand 32-byte k', '<u4'); k = np.frombuffer(key, '<u4'); nn = np.frombuffer(nonce, '<u4')
    src = np.frombuffer(data, np.uint8); out = np.empty(len(src), np.uint8)
    step = 1 << 15                                                   # blocks per round: 2 MB of key stream at a time
    for first in range(0, (len(src) + 63) // 64, step):
        nb = min(step, (len(src) + 63) // 64 - first)
        s = np.empty((16, nb), np.uint32)
        s[0:4] = const[:, None]; s[4:12] = k[:, None]; s[13:16] = nn[:, None]
        s[12] = ((counter + first + np.arange(nb, dtype=np.uint64)) & 0xffffffff).astype(np.uint32)
        x = s.copy()

        def qr(a, b, c, d):
            x[a] += x[b]; x[d] = _rotl(x[d] ^ x[a], 16)
            x[c] += x[d]; x[b] = _rotl(x[b] ^ x[c], 12)
            x[a] += x[b]; x[d] = _rotl(x[d] ^ x[a], 8)
            x[c] += x[d]; x[b] = _rotl(x[b] ^ x[c], 7)
        for _ in range(10):
            qr(0, 4, 8, 12); qr(1, 5, 9, 13); qr(2, 6, 10, 14); qr(3, 7, 11, 15)
            qr(0, 5, 10, 15); qr(1, 6, 11, 12); qr(2, 7, 8, 13); qr(3, 4, 9, 14)
        x += s
        stream = np.frombuffer(np.ascontiguousarray(x.T).astype('<u4').tobytes(), np.uint8)
        lo = first * 64; hi = min(len(src), lo + nb * 64)
        out[lo:hi] = src[lo:hi] ^ stream[:hi - lo]
    return out.tobytes()


def seal(model_bytes, sign_key, key_id, nonce=None):
    """Returns the bytes of model.<ext>.enc."""
    kid = key_id.encode()
    if len(kid) > 255:
        raise ValueError('customer id is too long')
    nonce = nonce or os.urandom(12)
    return MAGIC + bytes([len(kid)]) + kid + nonce + hashlib.sha256(model_bytes).digest() + chacha20(model_bytes, derive_key(sign_key, key_id), nonce)


def is_sealed(path_or_bytes):
    if isinstance(path_or_bytes, (bytes, bytearray)):
        return bytes(path_or_bytes[:8]) == MAGIC
    with open(path_or_bytes, 'rb') as f:
        return f.read(8) == MAGIC


def unseal(blob, sign_key):
    """Returns the model bytes. ValueError when the licence is missing or is not the one the package was made with."""
    if blob[:8] != MAGIC:
        raise ValueError('not a protected model file')
    n = blob[8]; kid = blob[9:9 + n].decode('utf-8', 'replace'); p = 9 + n
    nonce = blob[p:p + 12]; want = blob[p + 12:p + 44]; body = blob[p + 44:]
    if not sign_key:
        raise ValueError(f'the model in this package is locked to the licence of {kid}. Start with that licence key')
    plain = chacha20(body, derive_key(sign_key, kid), nonce)
    if not hmac.compare_digest(hashlib.sha256(plain).digest(), want):
        raise ValueError(f'the model in this package is locked to the licence of {kid}, and this licence does not open it')
    return plain
