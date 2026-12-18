"""Generate crates/zakuro/src/games/ap_data.rs from worlds/sticker_star/data.py & items.py."""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Load worlds/sticker_star/data.py and items.py using our test_apworld shim
import tools.test_apworld  # noqa: F401
from worlds.sticker_star.data import GOAL_FLAGS, LEVELS, LOCATIONS, THINGS, WORLD_MAP_FLAGS
from worlds.sticker_star.items import ITEM_TABLE

out_rs = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "patch", "ap_data.rs")

lines = [
    "//! Auto-generated Paper Mario: Sticker Star Archipelago location & item tables (1,671 checks, 238 items).",
    "#![allow(clippy::all)]",
    "",
    "#[derive(Clone, Copy, Debug)]",
    "pub enum Trigger {",
    "    GFlag(&'static [u16]),",
    "    AFlag(&'static str, &'static [u16]),",
    "    ThingBit(u8, &'static str),",
    "}",
    "",
    "#[derive(Clone, Copy, Debug)]",
    "pub struct ApLoc {",
    "    pub id: i64,",
    "    pub name: &'static str,",
    "    pub level: &'static str,",
    "    pub trigger: Trigger,",
    "}",
    "",
    "#[derive(Clone, Copy, Debug, PartialEq, Eq)]",
    "pub enum ApItemKind {",
    "    Royal,",
    "    Comet,",
    "    WorldKey,",
    "    LevelKey,",
    "    Thing,",
    "    Scrap,",
    "    Heart,",
    "    Page,",
    "    DoorPack,",
    "    Sticker,",
    "    Coins,",
    "    Trap,",
    "}",
    "",
    "#[derive(Clone, Copy, Debug)]",
    "pub struct ApItem {",
    "    pub code: i64,",
    "    pub name: &'static str,",
    "    pub kind: ApItemKind,",
    "    pub payload: i32,",
    "}",
    "",
    "#[derive(Clone, Copy, Debug)]",
    "pub struct ThingInfo {",
    "    pub bit: u8,",
    "    pub english: &'static str,",
    "    pub real_id: u16,",
    "    pub sticker_id: u16,",
    "}",
    "",
]

def q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

lines.append(f"pub const THINGS_INFO: [ThingInfo; {len(THINGS)}] = [")
for t in sorted(THINGS, key=lambda x: x["bit"]):
    lines.append(f"    ThingInfo {{ bit: {t['bit']}, english: {q(t['english'])}, real_id: {t['real_id']}, sticker_id: {t['sticker_id']} }},")
lines.append("];\n")

kind_map = {
    "royal": "ApItemKind::Royal",
    "comet": "ApItemKind::Comet",
    "world_key": "ApItemKind::WorldKey",
    "level_key": "ApItemKind::LevelKey",
    "thing": "ApItemKind::Thing",
    "scrap": "ApItemKind::Scrap",
    "heart": "ApItemKind::Heart",
    "page": "ApItemKind::Page",
    "door_pack": "ApItemKind::DoorPack",
    "sticker": "ApItemKind::Sticker",
    "coins": "ApItemKind::Coins",
    "trap": "ApItemKind::Trap",
}

sorted_items = sorted(ITEM_TABLE.items(), key=lambda kv: kv[1].code)
lines.append(f"pub const AP_ITEMS: [ApItem; {len(sorted_items)}] = [")
for name, d in sorted_items:
    lines.append(f"    ApItem {{ code: {d.code}, name: {q(name)}, kind: {kind_map[d.kind]}, payload: {d.payload} }},")
lines.append("];\n")

lines.append(f"pub const AP_LOCATIONS: [ApLoc; {len(LOCATIONS)}] = [")
for loc in LOCATIONS:
    trig = loc["trigger"]
    if trig[0] == "gflag":
        arr = "&[" + ", ".join(str(b) for b in trig[1]) + "]"
        ts = f"Trigger::GFlag({arr})"
    elif trig[0] == "aflag":
        arr = "&[" + ", ".join(str(b) for b in trig[2]) + "]"
        ts = f"Trigger::AFlag({q(trig[1])}, {arr})"
    elif trig[0] == "thing_bit":
        rm = loc.get("room", "")
        ts = f"Trigger::ThingBit({trig[1]}, {q(rm)})"
    else:
        raise ValueError(trig)
    lines.append(f"    ApLoc {{ id: {loc['id']}, name: {q(loc['name'])}, level: {q(loc['level'])}, trigger: {ts} }},")
lines.append("];\n")

# World map unlock flag arrays
WORLD_ALL_FLAGS = {
    0: [WORLD_MAP_FLAGS["gf_wm_x00_x01"], WORLD_MAP_FLAGS["gf_wm_x01_x02"]],
    1: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_a01", "gf_wm_a01_a02", "gf_wm_a02_a03", "gf_wm_a03_a04", "gf_wm_a03_a05", "gf_wm_a04_a06", "gf_wm_a05_a06")],
    2: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_b01", "gf_wm_b01_b02", "gf_wm_b02_b03", "gf_wm_b03_b04", "gf_wm_b03_b05", "gf_wm_b04_b01")],
    3: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_c01", "gf_wm_c01_c03", "gf_wm_c02_c03", "gf_wm_c02_c11", "gf_wm_c03_c06", "gf_wm_c04_c03", "gf_wm_c05_c02", "gf_wm_c05_c08", "gf_wm_c06_c05", "gf_wm_c06_c07", "gf_wm_c06_c09", "gf_wm_c07_c04", "gf_wm_c08_c09", "gf_wm_c08_c12", "gf_wm_c09_c10", "gf_wm_c10_c07")],
    4: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_x01", "gf_wm_x01_x02", "gf_wm_x02_d01", "gf_wm_d01", "gf_wm_d01_d02", "gf_wm_d01_d04", "gf_wm_d02_d03", "gf_wm_d03_d06", "gf_wm_d04_d05")],
    5: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_x01", "gf_wm_x01_x02", "gf_wm_x02_e01", "gf_wm_e01", "gf_wm_e01_e02", "gf_wm_e02_e03", "gf_wm_e03_e01", "gf_wm_e03_e04", "gf_wm_e04_e05", "gf_wm_e05_e06")],
    6: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_x01", "gf_wm_x01_x02", "gf_wm_x02_f01", "gf_wm_f01_f02", "gf_wm_f02_f03")],
}
lines.append("pub const WORLD_UNLOCK_FLAGS: [&[u16]; 7] = [")
for w in range(7):
    lines.append("    &[" + ", ".join(str(b) for b in WORLD_ALL_FLAGS[w]) + "],")
lines.append("];\n")

lvl_entries = []
for _prefix, _lname, _wld, _node in LEVELS:
    nlow = _node.lower()
    matched = [bit for k, bit in WORLD_MAP_FLAGS.items() if k.endswith(f"_{nlow}") or k == f"gf_wm_{nlow}"]
    if _wld in (4, 5, 6):
        matched += [WORLD_MAP_FLAGS["gf_wm_x00_x01"], WORLD_MAP_FLAGS["gf_wm_x01_x02"]]
    lvl_entries.append((f"Level Unlock: {_lname}", sorted(set(matched))))

lines.append(f"pub const LEVEL_UNLOCK_FLAGS: [(&str, &[u16]); {len(lvl_entries)}] = [")
for kname, bits in lvl_entries:
    lines.append(f"    ({q(kname)}, &[" + ", ".join(str(b) for b in bits) + "]),")
lines.append("];\n")

lines.append(f"pub const FLAG_W1_START: u16 = {WORLD_MAP_FLAGS['gf_wm_x00_a01']};")
lines.append(f"pub const FLAG_W6_START: u16 = {WORLD_MAP_FLAGS['gf_wm_x02_f01']};")
lines.append(f"pub const FLAG_PARADE_SEEN: u16 = {GOAL_FLAGS['parade_seen']};")
lines.append(f"pub const FLAG_MUSEUM_ALL: u16 = {GOAL_FLAGS['museum_all_clear']};")
lines.append(f"pub const FLAG_MUSEUM_BTL: u16 = {GOAL_FLAGS['museum_battle_clear']};")
lines.append(f"pub const FLAG_MUSEUM_THG: u16 = {GOAL_FLAGS['museum_thing_clear']};")
lines.append("pub const ROYAL_GFLAGS: [u16; 5] = [219, 248, 317, 375, 399];\n")

with open(out_rs, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("Generated:", out_rs, os.path.getsize(out_rs), "bytes")
