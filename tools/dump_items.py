"""Dump all REAL_ Things and SL_ Stickers from kdm_item_data.bin."""
import json, struct, sys

d = open(sys.argv[1], "rb").read()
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

things = []
stickers = []
scraps = []
for o in range(0, len(d) - 16, 4):
    tag = w(o)
    if tag == 0x7001c:  # REAL_ Thing record (7 words after 2 tag words)
        real_name = s(w(o + 4))
        sl_name = s(w(o + 12))
        bit_idx = w(o + 16)
        things.append({"bit": bit_idx, "real": real_name, "sticker": sl_name})
    elif tag == 0x4001d:  # PK_FIELD_ scrap record
        pk_field = s(w(o + 4))
        pk_name = s(w(o + 12))
        scraps.append({"field": pk_field, "scrap": pk_name})
    elif tag == 0x14001e:  # SL_ Sticker record (20 words)
        sl_name = s(w(o + 4))
        help_name = s(w(o + 16))
        num_str = s(w(o + 20))
        item_id = w(o + 64)  # wait: 0xda48 + 0x40 = 0xda88!
        stickers.append({"id": item_id, "sticker": sl_name, "num": num_str, "help": help_name})

out = {"things": things, "stickers": stickers, "scraps": scraps}
json.dump(out, open(sys.argv[2], "w"), indent=2)
print(f"things={len(things)} stickers={len(stickers)} scraps={len(scraps)}")
for t in sorted(things, key=lambda x: x["bit"])[:15]:
    print("  thing:", t)
for t in sorted(things, key=lambda x: x["bit"])[-5:]:
    print("  thing:", t)
print("stickers sample:", stickers[:10], "...", [x for x in stickers if x["sticker"] in ("SL_SCISSORS", "SL_FAN", "SL_DOOR")])
print("scraps:", scraps)
