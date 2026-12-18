"""Extract the RomFS of a decrypted .3ds (NCSD) into a folder. Usage: extract_romfs.py game.3ds outdir"""
import os, struct, sys

MEDIA = 0x200


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def main(path, out):
    f = open(path, "rb")
    head = f.read(0x200)
    assert head[0x100:0x104] == b"NCSD", "not an NCSD image"
    part0 = u32(head, 0x120) * MEDIA
    f.seek(part0)
    ncch = f.read(0x200)
    assert ncch[0x100:0x104] == b"NCCH"
    romfs_off = part0 + u32(ncch, 0x1B0) * MEDIA
    f.seek(romfs_off)
    ivfc = f.read(0x60)
    assert ivfc[:4] == b"IVFC"
    master_size = u32(ivfc, 0x08)
    block_log = u32(ivfc, 0x4C)
    block = 1 << block_log
    lvl3 = romfs_off + ((0x60 + master_size + block - 1) // block) * block
    f.seek(lvl3)
    h = f.read(0x28)
    dir_meta, dir_meta_len = u32(h, 0x0C), u32(h, 0x10)
    file_meta, file_meta_len = u32(h, 0x1C), u32(h, 0x20)
    data_off = u32(h, 0x24)
    f.seek(lvl3 + dir_meta); dirs = f.read(dir_meta_len)
    f.seek(lvl3 + file_meta); files = f.read(file_meta_len)
    count = 0

    def name_of(tbl, o, ln):
        return tbl[o:o + ln].decode("utf-16-le")

    def walk_dir(off, base):
        nonlocal count
        child, ffile = u32(dirs, off + 8), u32(dirs, off + 0xC)
        while ffile != 0xFFFFFFFF:
            nxt = u32(files, ffile + 4)
            doff = struct.unpack_from("<Q", files, ffile + 8)[0]
            dlen = struct.unpack_from("<Q", files, ffile + 0x10)[0]
            nlen = u32(files, ffile + 0x1C)
            name = name_of(files, ffile + 0x20, nlen)
            p = os.path.join(base, name)
            os.makedirs(base, exist_ok=True)
            f.seek(lvl3 + data_off + doff)
            with open(p, "wb") as o:
                left = dlen
                while left:
                    chunk = f.read(min(left, 1 << 20)); o.write(chunk); left -= len(chunk)
            count += 1
            ffile = nxt
        while child != 0xFFFFFFFF:
            nlen = u32(dirs, child + 0x14)
            name = name_of(dirs, child + 0x18, nlen)
            walk_dir(child, os.path.join(base, name))
            child = u32(dirs, child + 4)

    walk_dir(0, out)
    print("extracted", count, "files")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
