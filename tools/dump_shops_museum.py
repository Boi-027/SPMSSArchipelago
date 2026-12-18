"""Inspect kdm_shop.bin and kdm_pepalyze_museum.bin in detail."""
import json, struct, sys

def dump_shop(path):
    d = open(path, "rb").read()
    w = lambda o: struct.unpack_from("<I", d, o)[0]
    def s(o):
        if not (0 < o < len(d)):
            return None
        if o and d[o - 1] != 0:
            return None
        e = d.find(b"\0", o, o + 64)
        if e <= o:
            return None
        try:
            t = d[o:e].decode("ascii")
            return t if all(32 < ord(c) < 127 for c in t) else None
        except Exception:
            return None
    print("=== SHOP ===")
    for name in [b"SHOP_TOWN\0", b"SHOP_IWA\0", b"SHOP_DOR\0", b"SHOP_SNOW\0", b"SHOP_KAZAN\0", b"SHOP_KOOPA\0", b"SHOP_MONO\0"]:
        idx = d.find(name)
        refs = [o for o in range(0, len(d) - 4, 4) if w(o) == idx]
        print(name.rstrip(b"\0").decode(), "str@", hex(idx), "refs:", [hex(r) for r in refs])
        for r in refs:
            print("  words:", [hex(w(r + 4 * k)) for k in range(-2, 6)])
    # Also print all runs of (item_str, price?, flag_str?) in kdm_shop
    for o in range(0, len(d) - 12, 4):
        n = s(w(o))
        if n and (n.startswith("SL_") or n.startswith("REAL_")):
            w1, w2, w3 = w(o + 4), w(o + 8), w(o + 12)
            print(f"  {hex(o)}: {n:28s} {w1:6d} ({hex(w1)})  {s(w2) or hex(w2)}  {s(w3) or hex(w3)}")

dump_shop(sys.argv[1])
