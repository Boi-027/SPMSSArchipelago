"""Dump the name -> index tables of kdm_switch.bin (the game's named global flags/values)."""
import json, struct, sys

d = open(sys.argv[1], "rb").read()
w = lambda o: struct.unpack_from("<I", d, o)[0]


def s(o):
    if not 0 < o < len(d):
        return None
    if o and d[o - 1] != 0:
        return None
    e = d.find(b"\0", o, o + 80)
    if e <= o:
        return None
    t = d[o:e]
    return t.decode() if all(32 < c < 127 for c in t) else None


names = [w(0xE1BC + 4 * i) for i in range(7)]
print([s(n) for n in names])
tables = {}
# scan for runs of (stroff, value) pairs
o = 0xE1C0
out = {}
cur = None
pos = 0xE1D4
while pos + 8 <= len(d):
    a, b = w(pos), w(pos + 4)
    n = s(a)
    if n is None:
        pos += 4
        continue
    out[n] = b
    pos += 8
json.dump(out, open(sys.argv[2], "w"), indent=0)
print(len(out))
for pre in ["gsseq", "gf_", "gw_", "gs_", "lf_", "lsw"]:
    ks = [k for k in out if k.lower().startswith(pre)]
    print(pre, len(ks), ks[:3], [out[k] for k in ks[:3]], max((out[k] for k in ks), default=None))
