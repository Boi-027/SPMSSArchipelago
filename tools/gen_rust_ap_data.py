"""Generate crates/zakuro/src/games/ap_data.rs from worlds/sticker_star/data.py & items.py."""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Load worlds/sticker_star/data.py and items.py using our test_apworld shim
import tools.test_apworld  # noqa: F401
from worlds.sticker_star.data import GOAL_FLAGS, LOCATIONS, THINGS
from worlds.sticker_star.items import ITEM_TABLE, KEY_STICKER_IDS
from worlds.sticker_star.locations import HEART_LOCATIONS, SCRAP_ROOMS
from worlds.sticker_star.worldmap import ARRIVAL_FLAGS, EDGES, NODES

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

lines.append(f"/// (map node, its world, its level key), see worldmap.py\npub const MAP_NODES: [(&str, u8, &str); {len(NODES)}] = [")
for node, (_, lname, world) in NODES.items():
    lines.append(f"    ({q(node)}, {world}, {q('Level Unlock: ' + lname)}),")
lines.append("];\n")
lines.append(f"/// (flag, node, node) of every map path\npub const MAP_EDGES: [(u16, &str, &str); {len(EDGES)}] = [")
for bit, a, b in EDGES:
    lines.append(f"    ({bit}, {q(a)}, {q(b)}),")
lines.append("];\n")
lines.append(f"pub const ARRIVAL_FLAGS: [(&str, u16); {len(ARRIVAL_FLAGS)}] = [" + ", ".join(f"({q(n)}, {b})" for n, b in ARRIVAL_FLAGS.items()) + "];")
lines.append(f"/// location & flags of each HP-Up Heart, in SaveLedger::hearts_taken bit order\npub const HEARTS: [(i64, &[u16]); {len(HEART_LOCATIONS)}] = [")
for loc in HEART_LOCATIONS:
    lines.append(f"    ({loc['id']}, &[" + ", ".join(str(b) for b in loc["trigger"][1]) + "]),")
lines.append("];")
lines.append(f"/// Scrap item & the room its vanilla pickup is in\npub const SCRAP_ROOMS: [(u16, &str); {len(SCRAP_ROOMS)}] = [")
for name, room in SCRAP_ROOMS.items():
    lines.append(f"    ({ITEM_TABLE[name].payload:#x}, {q(room)}),")
lines.append("];")
lines.append(f"/// Battle Stickers the logic asks for, given before the others\npub const KEY_STICKERS: [u16; {len(KEY_STICKER_IDS)}] = [" + ", ".join(hex(i) for i in sorted(KEY_STICKER_IDS)) + "];\n")
lines.append(f"pub const FLAG_PARADE_SEEN: u16 = {GOAL_FLAGS['parade_seen']};")
lines.append(f"pub const FLAG_MUSEUM_ALL: u16 = {GOAL_FLAGS['museum_all_clear']};")
lines.append(f"pub const FLAG_MUSEUM_BTL: u16 = {GOAL_FLAGS['museum_battle_clear']};")
lines.append(f"pub const FLAG_MUSEUM_THG: u16 = {GOAL_FLAGS['museum_thing_clear']};")
lines.append("pub const ROYAL_GFLAGS: [u16; 5] = [" + ", ".join(str(GOAL_FLAGS[f"royal_{w}"]) for w in range(1, 6)) + "];\n")

with open(out_rs, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("Generated:", out_rs, os.path.getsize(out_rs), "bytes")
