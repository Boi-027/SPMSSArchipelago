"""Extract (and BLZ-decompress) code.bin from a decrypted .3ds. Usage: extract_code.py game.3ds out.bin"""
import struct, sys

MEDIA = 0x200


def blz_decompress(data):
    data = bytearray(data)
    footer = struct.unpack_from("<II", data, len(data) - 8)
    buf_top_and_bottom, inc_len = footer
    top = buf_top_and_bottom & 0xFFFFFF
    bottom = buf_top_and_bottom >> 24
    out_len = len(data) + inc_len
    out = bytearray(out_len)
    out[:len(data)] = data
    src = len(data) - bottom
    dst = out_len
    end = len(data) - top
    while src > end:
        src -= 1
        flags = data[src]
        for _ in range(8):
            if src <= end:
                break
            if flags & 0x80:
                src -= 2
                v = data[src] | (data[src + 1] << 8)
                size = ((v >> 12) & 0xF) + 3
                disp = (v & 0xFFF) + 3
                for _ in range(size):
                    dst -= 1
                    out[dst] = out[dst + disp]
            else:
                src -= 1
                dst -= 1
                out[dst] = data[src]
            flags = (flags << 1) & 0xFF
    return bytes(out)


def main(path, outp):
    f = open(path, "rb")
    head = f.read(0x200)
    part0 = struct.unpack_from("<I", head, 0x120)[0] * MEDIA
    f.seek(part0)
    ncch = f.read(0x200)
    exh = f.read(0x400)
    compressed = exh[0xD] & 1
    exefs = part0 + struct.unpack_from("<I", ncch, 0x1A0)[0] * MEDIA
    f.seek(exefs)
    eh = f.read(0x200)
    for i in range(10):
        name = eh[i * 16:i * 16 + 8].rstrip(b"\0")
        off, size = struct.unpack_from("<II", eh, i * 16 + 8)
        if name == b".code":
            f.seek(exefs + 0x200 + off)
            code = f.read(size)
            if compressed:
                code = blz_decompress(code)
            open(outp, "wb").write(code)
            print("code.bin", len(code), "compressed" if compressed else "plain")
            print("text addr %#x size %#x" % struct.unpack_from("<II", exh, 0x10)[::1])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
