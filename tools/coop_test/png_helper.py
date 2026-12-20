"""Small PNG writer and reader for the harness tests: 8-bit palette and 8-bit-per-channel RGB / RGBA images without
interlacing, which is what the game writes. No third-party modules.

    data = png_rgb(40, 30, lambda x, y: (x * 6, y * 8, 0))
    width, height, depth, pixel = read_png(data)   # pixel(x, y) -> (r, g, b)
"""
import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)


def _png(width, height, colour_type, rows, extra=b"", level=9):
    raw = b"".join(b"\x00" + row for row in rows)
    return (SIGNATURE + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, colour_type, 0, 0, 0)) + extra
            + _chunk(b"IDAT", zlib.compress(raw, level)) + _chunk(b"IEND", b""))


def png_rgb(width, height, pixel, level=9):
    """a 24-bit RGB PNG; pixel(x, y) -> (r, g, b)"""
    return _png(width, height, 2, [bytes(c for x in range(width) for c in pixel(x, y)) for y in range(height)],
                level=level)


def png_palette(width, height, palette, index, level=9):
    """an 8-bit palette PNG; palette = [(r, g, b), ...] (at most 256), index(x, y) -> palette index"""
    plte = _chunk(b"PLTE", bytes(c for rgb in palette for c in rgb))
    return _png(width, height, 3, [bytes(index(x, y) for x in range(width)) for y in range(height)], plte, level)


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def read_png(data):
    """(width, height, depth, pixel) for an 8-bit palette, RGB or RGBA PNG without interlacing; depth is the bits per
    pixel (8, 24 or 32) and pixel(x, y) -> (r, g, b). Raises ValueError on anything else."""
    if data[:8] != SIGNATURE:
        raise ValueError("not a PNG")
    at, idat, palette, header = 8, [], None, None
    while at < len(data):
        n, tag = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + n]
        at += 12 + n
        if tag == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif tag == b"PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif tag == b"IDAT":
            idat.append(body)
        elif tag == b"IEND":
            break
    if not header:
        raise ValueError("no IHDR")
    width, height, bits, colour_type, _c, _f, interlace = header
    channels = {3: 1, 2: 3, 6: 4}.get(colour_type)
    if bits != 8 or channels is None or interlace != 0 or (colour_type == 3 and not palette):
        raise ValueError("unsupported PNG: bit depth %d, colour type %d, interlace %d" % (bits, colour_type, interlace))
    raw = zlib.decompress(b"".join(idat))
    stride = width * channels
    rows, prev, pos = [], bytearray(stride), 0
    for _y in range(height):
        kind, line = raw[pos], bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        for i in range(stride):
            a = line[i - channels] if i >= channels else 0
            b = prev[i]
            c = prev[i - channels] if i >= channels else 0
            if kind == 1:
                line[i] = (line[i] + a) & 0xff
            elif kind == 2:
                line[i] = (line[i] + b) & 0xff
            elif kind == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 0xff
            elif kind == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 0xff
        rows.append(line)
        prev = line

    def pixel(x, y):
        row = rows[y]
        if colour_type == 3:
            return palette[row[x]]
        return tuple(row[x * channels:x * channels + 3])

    return width, height, 8 * channels, pixel
