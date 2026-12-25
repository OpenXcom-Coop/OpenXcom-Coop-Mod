"""The room service's sealed calls (tools/room_service/src/sealed.js), written a second time and without any package, for
the stand-in and the checks. For tests only: it is slow and leaks its keys through the time it takes."""

import hashlib
import hmac
import os
import struct

TYPE = "application/x-openxcom-sealed"
KEY, NONCE, TAG = 32, 12, 16
_P = 2 ** 255 - 19


class BadSeal(Exception):
    pass


def x25519(scalar, point=b"\x09" + bytes(31)):  # RFC 7748
    k = (int.from_bytes(scalar, "little") & ~7 & (2 ** 255 - 1)) | 2 ** 254
    u = int.from_bytes(point, "little") & (2 ** 255 - 1)
    x2, z2, x3, z3, swap = 1, 0, u, 1, 0
    for t in range(254, -1, -1):
        bit = k >> t & 1
        if swap ^ bit:
            x2, z2, x3, z3 = x3, z3, x2, z2
        swap = bit
        a, b, c, d = x2 + z2, x2 - z2, x3 + z3, x3 - z3
        da, cb, aa, bb = d * a % _P, c * b % _P, a * a % _P, b * b % _P
        x3, z3 = (da + cb) ** 2 % _P, u * (da - cb) ** 2 % _P
        e = aa - bb
        x2, z2 = aa * bb % _P, e * (aa + 121665 * e) % _P
    if swap:
        x2, z2 = x3, z3
    return (x2 * pow(z2, _P - 2, _P) % _P).to_bytes(32, "little")


def _chacha20(key, nonce, counter, data):  # RFC 8439
    out = bytearray()
    start = struct.unpack("<4I", b"expand 32-byte k") + struct.unpack("<8I", key) + (0,) + struct.unpack("<3I", nonce)
    for at in range(0, len(data), 64):
        first = start[:12] + (counter + at // 64,) + start[13:]
        s = list(first)
        for _ in range(10):
            for a, b, c, d in ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
                               (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14)):
                for x, y, z, turn in ((a, b, d, 16), (c, d, b, 12), (a, b, d, 8), (c, d, b, 7)):
                    s[x] = s[x] + s[y] & 0xFFFFFFFF
                    v = s[z] ^ s[x]
                    s[z] = (v << turn | v >> 32 - turn) & 0xFFFFFFFF
        block = struct.pack("<16I", *(v + w & 0xFFFFFFFF for v, w in zip(s, first)))
        out += bytes(x ^ y for x, y in zip(data[at:at + 64], block))
    return bytes(out)


def _tag(key, nonce, aad, sealed):
    one_time = _chacha20(key, nonce, 0, bytes(32))
    r = int.from_bytes(one_time[:16], "little") & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    text = b"".join(part + bytes(-len(part) % 16) for part in (aad, sealed)) + struct.pack("<2Q", len(aad), len(sealed))
    a = 0
    for at in range(0, len(text), 16):
        a = (a + int.from_bytes(text[at:at + 16] + b"\x01", "little")) * r % (2 ** 130 - 5)
    return ((a + int.from_bytes(one_time[16:], "little")) % 2 ** 128).to_bytes(16, "little")


def _encrypt(key, aad, text):
    nonce = os.urandom(NONCE)
    sealed = _chacha20(key, nonce, 1, text)
    return nonce + sealed + _tag(key, nonce, aad, sealed)


def _decrypt(key, aad, raw):
    nonce, sealed, tag = raw[:NONCE], raw[NONCE:-TAG], raw[-TAG:]
    if len(raw) < NONCE + TAG or not hmac.compare_digest(tag, _tag(key, nonce, aad, sealed)):
        raise BadSeal()
    return _chacha20(key, nonce, 1, sealed)


def _keys(own, other, caller, service):
    shared = x25519(own, other)
    return [hmac.new(shared, b"OpenXcom sealed %s\n" % use + caller + service, hashlib.sha256).digest() for use in (b"call", b"answer")]


def seal_call(service_key, path, text):
    """A game's call: what it sends, and the function that opens the answer."""
    own = os.urandom(KEY)
    caller = x25519(own)
    call_key, answer_key = _keys(own, service_key, caller, service_key)
    return caller + _encrypt(call_key, path.encode(), text), lambda raw: _decrypt(answer_key, path.encode(), raw)


def open_call(private_key, path, raw):
    """The service's side: what the game sent, and the function that seals the answer. Raises BadSeal."""
    if len(raw) < KEY + NONCE + TAG:
        raise BadSeal()
    caller = raw[:KEY]
    call_key, answer_key = _keys(private_key, caller, caller, x25519(private_key))
    return _decrypt(call_key, path.encode(), raw[KEY:]), lambda text: _encrypt(answer_key, path.encode(), text)
