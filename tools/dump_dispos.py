"""Dump every room's placed items/objects with their collected flags from kdm_dispos_data.bin (port of Zakuro's placements())."""
import json, struct, sys
from collections import Counter

data = open(sys.argv[1], "rb").read()
w = lambda at: struct.unpack_from("<I", data, at)[0] if at + 4 <= len(data) else 0


def text(at):
    if at == 0 or at >= len(data):
        return None
    end = data.find(b"\0", at, at + 48)
    if end <= at:
        return None
    t = data[at:end]
    return t.decode() if all(33 <= c < 127 for c in t) else None


KINDS = {0x23: ("people", 156), 0x26: ("objects", 48), 0x28: ("items", 40)}
out = []
for table in range(0, len(data) - 16, 4):
    lead = w(table)
    kind, fields = lead & 0xFFFF, lead >> 16
    if fields != 3 or kind not in KINDS:
        continue
    start, count = w(table + 8), w(table + 12)
    room = text(w(table + 4))
    cat, size = KINDS[kind]
    if not room or room.startswith("X_") or not 1 <= count <= 256 or start % 4 or start + size * count > len(data):
        continue
    for i in range(count):
        at = start + size * i
        name = text(w(at))
        if not name:
            continue
        flag = -1 if cat == "people" else struct.unpack_from("<i", data, at + 0x20)[0]
        out.append({"room": room.lower(), "cat": cat, "name": name, "sort": text(w(at + 4)) or "", "flag": flag})
json.dump(out, open(sys.argv[2], "w"), indent=0)
c = Counter((o["cat"], o["sort"]) for o in out if o["cat"] != "people")
for k, v in sorted(c.items(), key=lambda kv: -kv[1])[:120]:
    print(v, k)
