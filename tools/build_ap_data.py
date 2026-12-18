"""Generate worlds/sticker_star/data.py from extracted RomFS binaries (dispos, switch, items, museum, pepalyze)."""
import json, os, pprint, re, sys

SCRATCH = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SPMSS_DUMP_DIR", os.path.join("build", "dumps"))
disp = json.load(open(os.path.join(SCRATCH, "dispos.json")))
sw = json.load(open(os.path.join(SCRATCH, "switch.json")))
items_raw = json.load(open(os.path.join(SCRATCH, "items.json")))
things64 = json.load(open(os.path.join(SCRATCH, "things64.json")))
museum = json.load(open(os.path.join(SCRATCH, "museum.json")))
pepalyze = json.load(open(os.path.join(SCRATCH, "pepalyze.json")))

# Level metadata: (area_prefix, level_name, world_num, wm_node)
LEVELS = [
    ("mac_1", "Decalburg", 0, "X00"),
    ("mac_2", "Surfshine Harbor", 0, "X01"),
    ("hei_5", "W1-1 Warm Fuzzy Plains", 1, "A01"),
    ("hei_3", "W1-2 Bouquet Gardens", 1, "A02"),
    ("hei_2", "W1-3 Water's Edge Way", 1, "A03"),
    ("hei_4", "W1-4 Hither Thither Hill", 1, "A04"),
    ("iwa_4", "W1-5 Whammino Mountain", 1, "A05"),
    ("iwa_2", "W1-6 Goomba Fortress", 1, "A06"),
    ("w2_sab", "W2-1 Drybake Desert", 2, "B01"),
    ("w2_yos", "W2-2 Yoshi Sphinx", 2, "B02"),
    ("w2_ise", "W2-3 Sandshifter Ruins", 2, "B03"),
    ("w2_oas", "W2-4 Damp Oasis", 2, "B04"),
    ("w2_tow", "W2-5 Drybake Stadium", 2, "B05"),
    ("w3_dok", "W3-1 Leaflitter Path", 3, "C01"),
    ("w3_cho", "W3-2 The Bafflewood", 3, "C03"),
    ("w3_tre", "W3-3 Wiggler's Tree House", 3, "C06"),
    ("w3_thr", "W3-4 Strike Lake", 3, "C05"),
    ("w3_str", "W3-5 Loop Loop River", 3, "C02"),
    ("w3_dor", "W3-6 Outlook Point", 3, "C11"),
    ("w3_sar", "W3-7 Scuttlebug Burrow", 3, "C07"),
    ("w3_sta", "W3-8 Tree Branch Trail", 3, "C04"),
    ("w3_paz", "W3-9 Gauntlet Pond", 3, "C09"),
    ("w3_bea", "W3-10 Stump Glade", 3, "C10"),
    ("w3_for", "W3-11 Holey Thicket", 3, "C08"),
    ("w3_bos", "W3-12 Whitecap Beach", 3, "C12"),
    ("w4_yuk", "W4-1 Snow Rise", 4, "D01"),
    ("w4_kaw", "W4-2 Ice Flow", 4, "D02"),
    ("w4_yak", "W4-3 The Enigmansion", 4, "D03"),
    ("w4_sho", "W4-4 Shaved Ice Cave", 4, "D06"),
    ("w4_lif", "W4-5 White-Out Valley", 4, "D04"),
    ("w4_bos", "W4-6 Bowser's Snow Fort", 4, "D05"),
    ("w5_jun", "W5-1 Shy Guy Jungle", 5, "E01"),
    ("w5_cru", "W5-2 Jungle Rapids", 5, "E02"),
    ("w5_bak", "W5-3 Long Fall Falls", 5, "E03"),
    ("w5_wan", "W5-4 Chomp Ruins", 5, "E04"),
    ("w5_mag", "W5-5 Rugged Road", 5, "E05"),
    ("w5_bos", "W5-6 Rumble Volcano", 5, "E06"),
    ("w6_gak", "W6-1 Gate Cliff", 6, "F01"),
    ("w6_sky", "W6-2 Bowser Jr.'s Flotilla", 6, "F02"),
    ("w6_bos", "W6-3 Bowser's Sky Castle", 6, "F03"),
]
LEVEL_MAP = {p: (name, wld, node) for p, name, wld, node in LEVELS}
VALID_PREFIXES = set(LEVEL_MAP.keys())

ENGLISH_STICKERS = {
    0x0F: "Worn-Out Jump", 0x10: "Jump", 0x11: "Shiny Jump", 0x12: "Flashy Jump",
    0x13: "Iron Jump", 0x14: "Shiny Iron Jump", 0x15: "Flashy Iron Jump", 0x16: "Big Shiny Iron Jump", 0x17: "Megaflash Iron Jump",
    0x18: "Big Shiny Jump", 0x19: "Megaflash Jump",
    0x1A: "Hopslipper", 0x1B: "Shiny Hopslipper", 0x1C: "Flashy Hopslipper", 0x1D: "Big Shiny Hopslipper", 0x1E: "Megaflash Hopslipper",
    0x1F: "Flashy Infinijump", 0x20: "Big Shiny Infinijump", 0x21: "Megaflash Infinijump",
    0x22: "Line Jump", 0x23: "Shiny Line Jump", 0x24: "Flashy Line Jump", 0x25: "Big Shiny Line Jump", 0x26: "Megaflash Line Jump",
    0x27: "Flashy Clone Jump", 0x28: "Big Shiny Clone Jump", 0x29: "Megaflash Clone Jump",
    0x2A: "Worn-Out Hammer", 0x2B: "Hammer", 0x2C: "Shiny Hammer", 0x2D: "Flashy Hammer", 0x2E: "Big Shiny Hammer", 0x2F: "Megaflash Hammer",
    0x30: "Slaphammer", 0x31: "Shiny Slaphammer", 0x32: "Flashy Slaphammer", 0x33: "Big Shiny Slaphammer", 0x34: "Megaflash Slaphammer",
    0x35: "Eekhammer", 0x36: "Shiny Eekhammer", 0x37: "Flashy Eekhammer", 0x38: "Big Shiny Eekhammer", 0x39: "Megaflash Eekhammer",
    0x3A: "Hurlhammer", 0x3B: "Shiny Hurlhammer", 0x3C: "Flashy Hurlhammer", 0x3D: "Big Shiny Hurlhammer", 0x3E: "Megaflash Hurlhammer",
    0x3F: "Baahammer", 0x40: "Big Shiny Baahammer", 0x41: "Megaflash Baahammer",
    0x42: "Burnhammer", 0x43: "Big Shiny Burnhammer", 0x44: "Megaflash Burnhammer",
    0x45: "Chillhammer", 0x46: "Big Shiny Chillhammer", 0x47: "Megaflash Chillhammer",
    0x5A: "Super Boot", 0x5B: "Shiny Super Boot", 0x5C: "Tail", 0x5D: "Shiny Tail",
    0x5E: "Frog Suit", 0x5F: "Shiny Frog Suit", 0x60: "Spike Helmet", 0x61: "Shiny Spike Helmet", 0x62: "Flashy Spike Helmet",
    0x63: "Fire Flower", 0x64: "Shiny Fire Flower", 0x65: "Flashy Fire Flower",
    0x66: "Ice Flower", 0x67: "Shiny Ice Flower", 0x68: "Flashy Ice Flower",
    0x69: "POW Block", 0x6A: "Shiny POW Block", 0x6B: "Flashy POW Block",
    0x6C: "Shell", 0x6D: "Shiny Shell", 0x6E: "Flashy Shell",
    0x6F: "Mushroom", 0x70: "Shiny Mushroom", 0x71: "Flashy Mushroom",
    0x72: "Big 1-Up", 0x73: "Big Shiny 1-Up", 0x74: "Poison Mushroom",
    0x75: "Leaf", 0x76: "Shiny Leaf", 0x77: "Secret Door",
    0x78: "Snowball", 0x79: "Spike Ball", 0x7A: "Barrel", 0x7B: "Wrench", 0x7C: "Bone",
    0x7D: "Boomerang", 0x7E: "Bomb", 0x7F: "Sombrero", 0x80: "Throwing Star",
}

THING_ENGLISH = {
    "REAL_JAPANESE_SCISSORS": "Sewing Scissors", "REAL_HAIRCUT_SCISSORS": "Hair Shears",
    "REAL_SCISSORS": "Scissors", "REAL_CLOTH_SCISSORS": "Tailor Shears",
    "REAL_BELLOWS": "Bellows", "REAL_PAPER_FAN": "Paper Fan", "REAL_FAN": "Fan",
    "REAL_HANDY_CLEANER": "Mini Vacuum", "REAL_UPLIGHT_CLEANER": "Upright Vacuum", "REAL_CLEANER": "Vacuum",
    "REAL_WATERING_CAN": "Watering Can", "REAL_TAP": "Faucet", "REAL_KETTLE": "Teapot",
    "REAL_TRUMPET": "Trumpet", "REAL_VIOLIN": "Violin", "REAL_GUITAR": "Guitar",
    "REAL_NEWSPAPER_BAT": "Newspaper", "REAL_PLASTIC_BAT": "Plastic Bat", "REAL_BAT": "Bat",
    "REAL_ITTOKAN": "Square Can", "REAL_TUB": "Basin", "REAL_DRUMKAN": "Drum",
    "REAL_LAMP": "Lightbulb", "REAL_FLASHLIGHT": "Flashlight", "REAL_SEARCHLIGHT": "Searchlight",
    "REAL_BATTERY_BUTTON": "Watch Battery", "REAL_BATTERY_1": "D-Cell Battery", "REAL_BATTERY_CAR": "Car Battery",
    "REAL_BILLIARD_BALL": "Billiard Ball", "REAL_CURLING_STONE": "Curling Stone", "REAL_BOWLING": "Bowling Ball",
    "REAL_TROPHY": "Trophy", "REAL_MOBILE_PHONE": "Cell Phone", "REAL_JACKHAMMER": "Jackhammer",
    "REAL_OIL_HEATER": "Radiator", "REAL_DRYER": "Hair Dryer", "REAL_OVEN": "Oven",
    "REAL_MAGNIFYING_GLASS": "Magnifying Glass", "REAL_MATCH": "Matches", "REAL_LIGHTER": "Lighter",
    "REAL_SHAVED_ICE": "Shaved Ice", "REAL_AIR_CONDITIONER": "Air Conditioner", "REAL_FRIDGE": "Refrigerator",
    "REAL_JUICE": "Soda", "REAL_WATER_PISTOL": "Squirt Gun", "REAL_DUCK": "Rubber Ducky",
    "REAL_POWDER_PUFF": "Powder Puff", "REAL_SPONGE": "Sponge", "REAL_CAR_WASH_SPONGE": "Car Sponge",
    "REAL_PILLOW": "Pillow", "REAL_BED": "Bed", "REAL_CANOPY_BED": "Luxurious Bed",
    "REAL_CELLOPHANE_TAPE": "Tape", "REAL_THUMBTACK": "Thumbtack", "REAL_STAPLER": "Stapler",
    "REAL_FOOK": "Fishhook", "REAL_BALLOON": "Balloon", "REAL_CLOCK": "Pocket Watch",
    "REAL_MANEKINEKO": "Cat-o-Luck", "REAL_HIGHHEEL": "High Heel", "REAL_GOAT": "Goat",
    "REAL_TURKEY": "Turkey", "REAL_CAKE": "Cake", "REAL_BOOM_BOX": "Boombox",
}

SCRAP_ENGLISH = {
    "PK_FIELD_MAC_2_RUDDER": ("PK_MAC_2_RUDDER", "Ship Wheel Scrap"),
    "PK_FIELD_BRIDGE_KUSYA": ("PK_HEI_5_BRIDGE", "W1-1 Bridge Scrap"),
    "PK_FIELD_STAR_KUSYA": ("PK_HEI_2_GOAL_STAR", "W1-3 Comet Piece Scrap"),
    "PK_FIELD_DOKAN_KUSYA": ("PK_HEI_4_DOKAN_1", "W1-4 Green Pipe Scrap"),
    "PK_FIELD_IWA_4_DOOR": ("PK_IWA_4_DOOR", "W1-5 Mountain Door Scrap"),
    "PK_FIELD_TOW_ENTRANCE_3": ("PK_TOW_ENTRANCE_3", "W2-5 Stadium Entrance Scrap"),
    "PK_FIELD_TOW_04_DOOR": ("PK_TOW_04_DOOR", "W2-5 Stadium Door Scrap"),
    "PK_FIELD_W3_TREE_R": ("PK_TRE_STUMP_R", "W3-3 Right Tree Stump Scrap"),
    "PK_FIELD_W3_TREE_L": ("PK_TRE_STUMP_L", "W3-3 Left Tree Stump Scrap"),
    "PK_FIELD_W3_DOOR": ("PK_SAR_WOOD_DOOR", "W3-7 Wooden Door Scrap"),
    "PK_FIELD_W3_KOOPA_TAPE": ("PK_BIG_KOOPA_TAPE", "W3-11 Giant Bowser Tape Scrap"),
    "PK_FIELD_YUK_00_DOKAN": ("PK_W4_YUK_DOKAN", "W4-1 Pipe Scrap"),
    "PK_FIELD_W4_LIFT": ("PK_W4_LIF_LIFT", "W4-5 Chairlift Scrap"),
    "PK_FIELD_W4_YAK_VAULT": ("PK_W4_YAK_VAULT", "W4-3 Steward Portrait Scrap"),
    "PK_FIELD_W4_YUK_PORTRAIT_DOOR": ("PK_W4_YUK_PORTRAIT_DOOR", "W4-3 Painted Door Scrap"),
    "PK_FIELD_W4_RAIL_EXIT": ("PK_W4_RAIL_EXIT", "W4-6 Minecart Exit Rail Scrap"),
    "PK_FIELD_W5_JUN_BRIDGE_2": ("PK_W5_JUN_BRIDGE_2", "W5-1 Jungle Bridge Scrap"),
    "PK_FIELD_W5_WAN_PIT": ("PK_W5_WAN_PIT", "W5-4 Ruins Pit Scrap"),
    "PK_FIELD_W5_MAG_FLOOR": ("PK_W5_MAG_FLOOR", "W5-5 Volcano Floor Scrap"),
}

sl_to_id = {x["sticker"]: x["id"] for x in items_raw["stickers"] if x["sticker"] and x["id"] > 0}

for t in things64:
    t["english"] = THING_ENGLISH[t["real"]]
    t["sticker_id"] = sl_to_id[t["sticker"]]
    t["real_id"] = sl_to_id.get(t["real"], sl_to_id.get("REAL_POCKET_WATCH", 0x100))

def level_prefix(room: str) -> str:
    parts = room.split("_")
    p2 = "_".join(parts[:2])
    if p2 in ("mac_m", "mac_mb", "mac_mr"):
        return "mac_1"
    return p2

def base_room(r: str) -> str:
    r = re.sub(r"_(after|before|evt|bs|fish|real)$", "", r)
    r = re.sub(r"^(w2_ise_\d+)_1$", r"\1", r)
    r = re.sub(r"^(mac_1_f)_?\d+$", r"\1", r)
    r = re.sub(r"^(hei_5_11)_[abc]$", r"\1", r)
    r = re.sub(r"^(hei_5_00)_b$", r"\1", r)
    return r

def is_secret_door_room(room: str) -> bool:
    return room.endswith("_d1")

# Collect ALL locations!
# Each location dict:
#   id: int (base 77440000 + offset)
#   name: str (unique human-readable)
#   category: str ("comet", "boss", "thing", "heart", "scrap", "door", "toad", "luigi", "museum", "shop", "puzzle", "sticker", "block", "coin_tape")
#   level: str (area_prefix e.g. "hei_5")
#   secret_door: bool (requires SL_DOOR / Secret Door access)
#   trigger: tuple describing how client detects it:
#       ("gflag", [bit1, bit2, ...])            -- global flag bit(s) at save + 0x1B44
#       ("thing_bit", bit_0_to_63)              -- Thing acquired bitmask at save + 0xFA0
#       ("aflag", level_prefix, [flag1, ...])   -- area flag (>=10000) while in level_prefix
#   req_things: list[str] (logical requirements, filled in rules.py / region rules)

locations = []
used_names = set()

def add_loc(name, category, level, trigger, secret_door=False, extra=None):
    orig = name
    n = 2
    while name in used_names:
        name = f"{orig} ({n})"
        n += 1
    used_names.add(name)
    loc = {
        "name": name,
        "category": category,
        "level": level,
        "secret_door": secret_door,
        "trigger": trigger,
    }
    if extra:
        loc.update(extra)
    locations.append(loc)

# 1. 41 COMET PIECES (BLOCK_GOAL with global flag)
comet_groups = {}
for o in disp:
    lp = level_prefix(o["room"])
    if lp not in VALID_PREFIXES:
        continue
    if o["sort"] == "BLOCK_GOAL" and 0 <= o["flag"] < 10000:
        br = base_room(o["room"])
        comet_groups.setdefault((lp, br, o["name"].lower()), []).append((o["room"], o["flag"]))

per_lvl_comet = {}
for (lp, br, nm), entries in sorted(comet_groups.items()):
    per_lvl_comet.setdefault(lp, []).append((br, nm, sorted(set(f for _, f in entries)), any(is_secret_door_room(r) for r, _ in entries)))

for lp, _, _, _ in LEVELS:
    cs = per_lvl_comet.get(lp, [])
    lname = LEVEL_MAP[lp][0]
    for idx, (br, nm, flags, sdoor) in enumerate(cs, 1):
        label = f"{lname} - Comet Piece" if len(cs) == 1 else f"{lname} - Comet Piece #{idx} ({br})"
        add_loc(label, "comet", lp, ("gflag", flags), secret_door=sdoor, extra={"room": br})

# 2. BOSSES & MINI-BOSSES (event global flags)
BOSS_CHECKS = [
    ("W1-1 Warm Fuzzy Plains - Bowser Jr. First Fight", "hei_5", [sw["gf_evt_1_1_koopajr_battle"]]),
    ("W1-3 Water's Edge Way - Kamek Fight", "hei_2", [sw["gf_evt_1_3_kameck_battle"]]),
    ("W1-4 Hither Thither Hill - Big Buzzy Beetle Fight", "hei_4", [sw["gf_evt_1_4_dekamet"]]),
    ("W1-6 Goomba Fortress - Megasparkle Goomba Boss", "iwa_2", [sw["gf_evt_1_6_royal_seal"], sw["gf_evt_1_6_boss"]]),
    ("W2-2 Yoshi Sphinx - Kamek Fight", "w2_yos", [sw["gf_evt_2_2_kameck_battle"]]),
    ("W2-5 Drybake Stadium - Tower Power Pokey Boss", "w2_tow", [sw["gf_evt_2_5_royal_seal"], sw["gf_evt_2_5_boss"]]),
    ("W3-1 Leaflitter Path - Boomerang Bros. Fight", "w3_dok", [sw["gf_evt_3_1_bmbros_battle"]]),
    ("W3-7 Scuttlebug Burrow - Big Scuttlebug Fight", "w3_sar", [sw["gf_evt_3_7_gasagoso"]]),
    ("W3-8 Tree Branch Trail - Blooper Wiggler Segment Fight", "w3_sta", [sw["gf_evt_3_8_hanachan_gesso"]]),
    ("W3-12 Whitecap Beach - Gooper Blooper Boss", "w3_bos", [sw["gf_evt_3_12_royal_seal"], sw["gf_evt_3_12_boss"]]),
    ("Surfshine Harbor - Big Cheep Cheep Fight", "mac_2", [sw["gf_evt_mac_2_dekapuku"]]),
    ("Surfshine Harbor - Bowser Jr. Ship Ambush", "mac_2", [sw["gf_evt_mac_2_koopajr"]]),
    ("W4-3 The Enigmansion - Big Boo Boss", "w4_yak", [sw["gf_evt_4_3_boss_teresa"]]),
    ("W4-6 Bowser's Snow Fort - Mizzter Blizzard Boss", "w4_bos", [sw["gf_evt_4_5_royal_seal"], sw["gf_evt_4_5_boss"]]),
    ("W5-4 Chomp Ruins - Big Chain Chomp Freed", "w5_wan", [sw["gf_w5_wan_00_bigwan_escape"]]),
    ("W5-6 Rumble Volcano - Petey Piranha Boss", "w5_bos", [sw["gf_evt_5_6_royal_seal"], sw["gf_evt_5_6_boss"]]),
    ("W6-2 Bowser Jr.'s Flotilla - Bowser Jr. Final Fight", "w6_sky", [sw["gf_evt_6_2_koopajr_battle"]]),
    ("W6-3 Bowser's Sky Castle - Kamek Final Fight", "w6_bos", [sw["gf_evt_6_3_kameck"]]),
]
for bname, lp, flags in BOSS_CHECKS:
    add_loc(bname, "boss", lp, ("gflag", flags))

# 3. ALL 64 THINGS!
# Map each REAL_* to its room & level from dispos (plus the 2 script-spawned Things: Faucet in hei_2_04, Curling Stone in w4_kaw_00)
thing_by_real = {t["real"]: t for t in things64}
real_rooms = {}
for o in disp:
    lp = level_prefix(o["room"])
    if lp in VALID_PREFIXES and o["sort"].startswith("REAL_"):
        real_rooms.setdefault(o["sort"], []).append(o["room"])
# Add REAL_CLOCK alias for REAL_POCKET_WATCH
if "REAL_POCKET_WATCH" in real_rooms:
    real_rooms["REAL_CLOCK"] = real_rooms["REAL_POCKET_WATCH"]
real_rooms.setdefault("REAL_TAP", ["hei_2_04"])
real_rooms.setdefault("REAL_CURLING_STONE", ["w4_kaw_00"])

for t in sorted(things64, key=lambda x: x["bit"]):
    rooms = real_rooms.get(t["real"], ["mac_1_00"])
    rm = sorted(rooms)[0]
    lp = level_prefix(rm)
    lname = LEVEL_MAP[lp][0]
    sdoor = all(is_secret_door_room(r) for r in rooms)
    suffix = " (Secret Door)" if sdoor else ""
    add_loc(f"{lname} - Thing: {t['english']}{suffix}", "thing", lp, ("thing_bit", t["bit"]), secret_door=sdoor, extra={"room": base_room(rm), "thing_name": t["english"]})

# 4. ALL 16 HP-UP HEARTS (13 field IC_HP_PLUS + 3 NPC gift event flags)
heart_groups = {}
for o in disp:
    lp = level_prefix(o["room"])
    if lp in VALID_PREFIXES and o["sort"] == "IC_HP_PLUS" and 0 <= o["flag"] < 10000:
        br = base_room(o["room"])
        heart_groups.setdefault((lp, br, o["name"].lower()), []).append((o["room"], o["flag"]))

for (lp, br, nm), entries in sorted(heart_groups.items()):
    lname = LEVEL_MAP[lp][0]
    flags = sorted(set(f for _, f in entries))
    sdoor = any(is_secret_door_room(r) for r, _ in entries)
    add_loc(f"{lname} - HP-Up Heart ({br})", "heart", lp, ("gflag", flags), secret_door=sdoor, extra={"room": br})

GIFT_HEARTS = [
    ("W1-2 Bouquet Gardens - Gardener Toad HP-Up Heart", "hei_3", [sw["gf_hei_3_01_evt_flower_end"]]),
    ("W4-3 The Enigmansion - Forebear Boo HP-Up Heart", "w4_yak", [sw["gf_evt_4_4_sendai_keirei"]]),
    ("Decalburg - Traveling Toad Postcard HP-Up Heart", "mac_1", [sw["gf_mac_read_mail_w5"]]),
]
for hname, lp, flags in GIFT_HEARTS:
    add_loc(hname, "heart", lp, ("gflag", flags))

# 5. ALL FIELD SCRAPS (18 unique PK_FIELD_* pickups)
scrap_groups = {}
for o in disp:
    lp = level_prefix(o["room"])
    if lp in VALID_PREFIXES and o["sort"].startswith("PK_FIELD_") and 0 <= o["flag"] < 10000:
        scrap_groups.setdefault((lp, o["sort"]), []).append((o["room"], o["flag"]))

for (lp, sort), entries in sorted(scrap_groups.items()):
    lname = LEVEL_MAP[lp][0]
    _, eng = SCRAP_ENGLISH.get(sort, (sort, sort))
    flags = sorted(set(f for _, f in entries))
    br = base_room(entries[0][0])
    add_loc(f"{lname} - {eng}", "scrap", lp, ("gflag", flags), extra={"room": br, "scrap_sort": sort})

# 6. ALL 36 SECRET DOORS (SL_DOOR spots in kdm_pepalyze + Enigmansion shortcut door)
for rec in pepalyze:
    if rec["sticker"] == "SL_DOOR" and rec["flag"] and not rec["flag"].endswith("_LUIGI") and rec["bit"] is not None:
        lp = level_prefix(rec["room"])
        if lp in VALID_PREFIXES:
            lname = LEVEL_MAP[lp][0]
            add_loc(f"{lname} - Secret Door ({rec['room']})", "door", lp, ("gflag", [rec["bit"]]), secret_door=True, extra={"room": base_room(rec["room"])})
add_loc("W4-3 The Enigmansion - Decalburg Shortcut Door", "door", "w4_yak", ("gflag", [sw["gf_evt_4_3_mac_door"]]))

# 7. ALL 5 LUIGI SIGHTINGS + LUIGI REWARD
for rec in pepalyze:
    if rec["flag"] and rec["flag"].endswith("_LUIGI") and rec["bit"] is not None:
        lp = level_prefix(rec["room"])
        lname = LEVEL_MAP[lp][0]
        add_loc(f"{lname} - Peel Luigi ({rec['room']})", "luigi", lp, ("gflag", [rec["bit"]]), extra={"room": base_room(rec["room"])})

# 8. HIDDEN / RESCUED TOADS & QUEST EVENTS (Decalburg rolled Toads, bullied Toads, Traveling Toad, Enigmansion Boos, Wiggler segments, Quiz)
for i in range(1, 15):
    # Note: post-intro skip sets some maki_kinopio flags; only include Toads NOT pre-set by skip_intro, OR include rescued Toads across levels!
    pass
# Let's check which flags are NOT in POST_INTRO_FLAGS!
POST_INTRO_BITS = {2, 108, 121, 122, 123, 124, 125, 126, 127, 128, 129, 131, 133, 134, 136, 137, 138, 139, 140, 141, 142, 144, 145, 149, 150, 1053}

TOAD_AND_EVENT_CHECKS = [
    # Decalburg & Surfshine rescues not set in post-intro
    ("Decalburg - Rescue Fountain Toad", "toad", "mac_1", [sw["gf_mac_fountain_rescue"]]),
    ("Decalburg - Repair Town Fountain", "puzzle", "mac_1", [sw["gf_mac_fountain_repair"]]),
    ("Decalburg - Rescue Box Toad", "toad", "mac_1", [sw["gf_evt_mac_festa_box_kinopio"]]),
    ("Decalburg - Rescue Hiding Toad", "toad", "mac_1", [sw["gf_evt_mac_hide_kinopio"]]),
    ("Decalburg - Rescue Rolled Toad #10", "toad", "mac_1", [sw["gf_evt_mac_maki_kinopio10"]]),
    ("Decalburg - Rescue Rolled Toad #12", "toad", "mac_1", [sw["gf_evt_mac_maki_kinopio12"]]),
    ("Decalburg - Open Sticker Museum", "puzzle", "mac_1", [sw["gf_mac_m_is_in"]]),
    ("Surfshine Harbor - Wake Sleeping Toad", "toad", "mac_2", [sw["gf_evt_mac_2_kinopio_awake"]]),
    ("Surfshine Harbor - Repair Warehouse Door", "puzzle", "mac_2", [sw["gf_mac_2_warehouse_door_lock"]]),
    ("Surfshine Harbor - Install Ship Wheel", "puzzle", "mac_2", [sw["gf_mac_rudder"]]),
    ("Surfshine Harbor - Light Dark Basement", "puzzle", "mac_2", [sw["gf_mac_2_lamp"]]),
    ("Surfshine Harbor - Cut Boat Mooring Rope", "puzzle", "mac_2", [sw["gf_mac_2_mooring"]]),
    # World 1 Toads & puzzles
    ("W1-1 Warm Fuzzy Plains - Rescue Bridge Toads", "toad", "hei_5", [sw["gf_evt_1_1_kinopio_join"]]),
    ("W1-1 Warm Fuzzy Plains - Repair Bridge", "puzzle", "hei_5", [sw["gf_hei_5_11_mappice_bridge"]]),
    ("W1-2 Bouquet Gardens - Rescue Bullied Toad", "toad", "hei_3", [sw["gf_evt_1_2_karamare_kinopio"]]),
    ("W1-2 Bouquet Gardens - 5-Goomba Wheel Ambush", "puzzle", "hei_3", [sw["gf_evt_kuriboo_5ren_battle"]]),
    ("W1-3 Water's Edge Way - Rescue Toad from Kamek", "toad", "hei_2", [sw["gf_evt_1_3_kinopio_escape"]]),
    ("W1-3 Water's Edge Way - Restore Comet Piece Scrap", "puzzle", "hei_2", [sw["gf_hei_2_1_plock"]]),
    ("W1-3 Water's Edge Way - Rescue Traveling Toad (W1)", "toad", "hei_2", [sw["gf_hei_2_04_tourism_1"], sw["gf_mac_read_mail_w1"]]),
    ("W1-4 Hither Thither Hill - Rescue Underground Toad", "toad", "hei_4", [sw["gf_evt_1_4_kinopio_return"], sw["gf_evt_1_4_kinopio_escape"]]),
    ("W1-4 Hither Thither Hill - Spin Windmill", "puzzle", "hei_4", [sw["gf_hei_4_windmill"]]),
    ("W1-4 Hither Thither Hill - Restore Green Pipe", "puzzle", "hei_4", [sw["gf_hei_4_dokan_plock_02"]]),
    ("W1-5 Whammino Mountain - Topple Domino Stones", "puzzle", "iwa_4", [sw["gf_evt_1_5_domino"]]),
    ("W1-5 Whammino Mountain - Restore Fortress Entrance Door", "puzzle", "iwa_4", [sw["gf_iwa_4_toride_door"]]),
    ("W1-6 Goomba Fortress - Plug Both Air Ducts", "puzzle", "iwa_2", [sw["gf_evt_1_6_wind_end"]]),
    # World 2 Toads & puzzles
    ("W2-1 Drybake Desert - Rescue Cactus Toad (Traveling Toad W2)", "toad", "w2_sab", [sw["gf_evt_2_1_karamare_kinopio"], sw["gf_mac_read_mail_w2"]]),
    ("W2-1 Drybake Desert - Open 6-Sticker Pyramid Gate", "puzzle", "w2_sab", [sw["gf_evt_2_1_six_seal"]]),
    ("W2-2 Yoshi Sphinx - Defeat Paratroopa Ambush", "puzzle", "w2_yos", [sw["gf_evt_2_2_patapata_battle"]]),
    ("W2-4 Damp Oasis - Rescue Stone Slab Toad", "toad", "w2_oas", [sw["gf_evt_2_4_stone_slab_kinopio"]]),
    ("W2-4 Damp Oasis - Vacuum Sandstorm", "puzzle", "w2_oas", [sw["gf_w2_00_pepa_souziki"]]),
    ("W2-4 Damp Oasis - Restore Oasis Water with Faucet", "puzzle", "w2_oas", [sw["gf_w2_01_pepa_jaguti"]]),
    ("W2-5 Drybake Stadium - Raise Tower from Sand", "puzzle", "w2_tow", [sw["gf_w2_tou_00_entrance_3"]]),
    ("W2-5 Drybake Stadium - Restore Tower Door", "puzzle", "w2_tow", [sw["gf_w2_tou_04_door"]]),
    # World 3 Toads, Wiggler segments & puzzles
    ("W3-1 Leaflitter Path - Wake Sleeping Wiggler", "puzzle", "w3_dok", [sw["gf_w3_dok_trumpet"]]),
    ("W3-2 The Bafflewood - Rescue Traveling Toad (W3-2)", "toad", "w3_cho", [sw["gf_w3_cho_06_tourism_1"]]),
    ("W3-3 Wiggler's Tree House - Restore Left & Right Stumps", "puzzle", "w3_tre", [sw["gf_w3_stump_l"]]),
    ("W3-4 Strike Lake - Bowl Giant Pins", "puzzle", "w3_thr", [sw["gf_w3_thr_bowling"]]),
    ("W3-6 Outlook Point - Return Wiggler Segment #1", "toad", "w3_dor", [sw["gf_evt_3_6_hanachan_return_1"]]),
    ("W3-6 Outlook Point - Return Wiggler Segment #2", "toad", "w3_dor", [sw["gf_evt_3_6_hanachan_return_2"]]),
    ("W3-6 Outlook Point - Return Wiggler Segment #3", "toad", "w3_dor", [sw["gf_evt_3_6_hanachan_return_3"]]),
    ("W3-6 Outlook Point - Return Wiggler Segment #4", "toad", "w3_dor", [sw["gf_evt_3_6_hanachan_return_4"], sw["gf_evt_3_6_hanachan_thanks_4"]]),
    ("W3-6 Outlook Point - Traveling Toad Sightseeing", "toad", "w3_dor", [sw["gf_w3_dor_00_tourism_1"]]),
    ("W3-7 Scuttlebug Burrow - Rescue Kersti from Web", "toad", "w3_sar", [sw["gf_evt_3_7_lucie_reunion"]]),
    ("W3-7 Scuttlebug Burrow - Restore Wooden Door", "puzzle", "w3_sar", [sw["gf_w3_wood_door"]]),
    ("W3-8 Tree Branch Trail - Rescue Bullied Toad", "toad", "w3_sta", [sw["gf_evt_3_8_karamare_kinopio"]]),
    ("W3-8 Tree Branch Trail - Traveling Toad", "toad", "w3_sta", [sw["gf_w3_sta_02_tourism_1"]]),
    ("W3-10 Stump Glade - Win Snifit or Whiffit", "puzzle", "w3_bea", [sw["gf_evt_3_10_quiz"]]),
    ("W3-10 Stump Glade - Win Snifit or Whiffit Bonus Round", "puzzle", "w3_bea", [sw["gf_evt_3_10_quiz_2"]]),
    ("W3-10 Stump Glade - Traveling Toad", "toad", "w3_bea", [sw["gf_w3_bea_01_tourism_1"], sw["gf_mac_read_mail_w3"]]),
    ("W3-11 Holey Thicket - Restore Giant Bowser Tape", "puzzle", "w3_for", [sw["gf_w3_for_big_koopa_tape"]]),
    # World 4 Enigmansion Boos, Toads & puzzles
    ("W4-1 Snow Rise - Melt Giant Snowball", "puzzle", "w4_yuk", [sw["gf_w4_yuk_00_ice_bool"]]),
    ("W4-1 Snow Rise - Defrost Snowy Wall with Radiator", "puzzle", "w4_yuk", [sw["gf_w4_yuk_01_defrost"]]),
    ("W4-1 Snow Rise - Restore Pipe", "puzzle", "w4_yuk", [sw["gf_w4_yuk_02_dokan"]]),
    ("W4-1 Snow Rise - Meet Birdo", "puzzle", "w4_yuk", [sw["gf_w4_yuk_04_meet_catherine_first"]]),
    ("W4-3 The Enigmansion - Obtain Book of Sealing", "puzzle", "w4_yak", [sw["gf_evt_4_3_book_get"]]),
    ("W4-3 The Enigmansion - Catch Bonfire Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_bonfire"]]),
    ("W4-3 The Enigmansion - Catch Fridge Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_fridge"]]),
    ("W4-3 The Enigmansion - Catch Entrance Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_entrance"]]),
    ("W4-3 The Enigmansion - Catch Garden Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_garden"]]),
    ("W4-3 The Enigmansion - Catch Greenhouse Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_hothouse"]]),
    ("W4-3 The Enigmansion - Catch Safe Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_cashbox"]]),
    ("W4-3 The Enigmansion - Catch Bookshelf Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_shelf"]]),
    ("W4-3 The Enigmansion - Catch Clock Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_clock"]]),
    ("W4-3 The Enigmansion - Catch Portrait Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_portrait"]]),
    ("W4-3 The Enigmansion - Catch Frame Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_frame"]]),
    ("W4-3 The Enigmansion - Catch Poltergeist Boo", "toad", "w4_yak", [sw["gf_evt_4_3_teresa_poltergeist"]]),
    ("W4-3 The Enigmansion - Rescue Steward Toad", "toad", "w4_yak", [sw["gf_evt_4_3_get_kinopio_master"]]),
    ("W4-5 White-Out Valley - Restore Chairlift", "puzzle", "w4_lif", [sw["gf_w4_lif_00_lift"]]),
    ("W4-5 White-Out Valley - Rescue Traveling Toad (W4)", "toad", "w4_lif", [sw["gf_evt_4_5_karamare_kinopio"], sw["gf_mac_read_mail_w4"]]),
    ("W4-6 Bowser's Snow Fort - Restore Exit Minecart Rail", "puzzle", "w4_bos", [sw["gf_w4_bos_04_rail_exit"]]),
    # World 5 Toads & puzzles
    ("W5-1 Shy Guy Jungle - Restore All 3 Jungle Bridges", "puzzle", "w5_jun", [sw["gf_w5_jun_03_pepa_bridge_3"]]),
    ("W5-1 Shy Guy Jungle - Clear Junk Pile with Goat", "puzzle", "w5_jun", [sw["gf_w5_jun_04_pepa_goat"]]),
    ("W5-2 Jungle Rapids - Rescue Traveling Toad (W5)", "toad", "w5_cru", [sw["gf_evt_5_2_karamare_kinopio"], sw["gf_mac_read_mail_w5"]]),
    ("W5-3 Long Fall Falls - Flip Floodgate", "puzzle", "w5_bak", [sw["gf_w5_bak_01_gate_lock"]]),
    ("W5-4 Chomp Ruins - Flip Ruins Stairs", "puzzle", "w5_wan", [sw["gf_w5_wan_02_pepa_stairs_lock"]]),
    ("W5-4 Chomp Ruins - Flip Ruins Block", "puzzle", "w5_wan", [sw["gf_w5_wan_04_pepa_block_lock"]]),
    ("W5-4 Chomp Ruins - Restore Ruins Pit", "puzzle", "w5_wan", [sw["gf_w5_wan_05_pepa_pit"]]),
    ("W5-5 Rugged Road - Freeze Volcano Lava", "puzzle", "w5_mag", [sw["gf_w5_mag_00_pepa_fridge"]]),
    ("W5-5 Rugged Road - Restore Volcano Floor", "puzzle", "w5_mag", [sw["gf_w5_mag_05_pepa_floor"]]),
    # World 6 puzzles
    ("W6-1 Gate Cliff - Open Bowser's Castle Gate", "puzzle", "w6_gak", [sw["gf_w6_koopa_castle_gate_lock"]]),
    ("W6-2 Bowser Jr.'s Flotilla - Flip Bullet Bill Cannon", "puzzle", "w6_sky", [sw["gf_w6_killer_cannon_lock"]]),
    # Shop & Sling-a-Thing interactions
    ("Decalburg - First Sticker Shop Purchase", "shop", "mac_1", [sw["gf_shop_buy_02"], sw["gf_shop_thanks"]]),
    ("Decalburg - Fling First Thing (Sling-a-Thing)", "shop", "mac_1", [sw["gf_pouch_get_monoart"], sw["gf_evt_mac_monoart_created"]]),
    ("Decalburg - First Shady Toad Thing Purchase", "shop", "mac_1", [sw["gf_monoshop_thanks"]]),
    ("W1-5 Whammino Mountain - Visit Mountain Shop", "shop", "iwa_4", [sw["gf_shop_hi_saka"]]),
    ("W3-6 Outlook Point - Visit Forest Shop", "shop", "w3_dor", [sw["gf_shop_hi_mori"]]),
    ("W3-11 Holey Thicket - Fling Thing in Forest", "shop", "w3_for", [sw["gf_evt_3_11_monoart_first"]]),
    ("W4-1 Snow Rise - Visit Snow Shop", "shop", "w4_yuk", [sw["gf_shop_hi_kumo"]]),
    ("W5-5 Rugged Road - Visit Volcano Shop", "shop", "w5_mag", [sw["gf_shop_hi_kazan"]]),
]
for tname, cat, lp, flags in TOAD_AND_EVENT_CHECKS:
    assert all(b not in POST_INTRO_BITS for b in flags), f"Pre-set flag in {tname}: {flags}"
    add_loc(tname, cat, lp, ("gflag", flags))

# 9. ALL 160 STICKER MUSEUM SLOTS (96 Battle Stickers + 64 Thing Stickers)
for rec in museum:
    sid = sl_to_id[rec["sticker"]]
    sname = ENGLISH_STICKERS.get(sid, rec["sticker"])
    is_thing = rec["flag"].startswith("GF_MUSEUM_ROBJ_")
    sub = "Thing Exhibit" if is_thing else "Sticker Exhibit"
    num = rec["flag"].rsplit("_", 1)[-1]
    add_loc(
        f"Sticker Museum - {sub} #{num}: {sname}",
        "museum",
        "mac_1",
        ("gflag", [rec["bit"]]),
        extra={"museum_sticker": rec["sticker"], "museum_is_thing": is_thing},
    )

# 10. GLOBAL FIELD PLACEMENTS: Bowser Tape (51), Global Stickers (18), Global Red/Big Coins (38), Treasure Chests (4)
def collect_dispos_category(cat_name, pred, label_fn):
    groups = {}
    for o in disp:
        lp = level_prefix(o["room"])
        if lp not in VALID_PREFIXES or o["flag"] < 0:
            continue
        if not pred(o):
            continue
        br = base_room(o["room"])
        groups.setdefault((lp, br, o["name"].lower()), []).append(o)
    for (lp, br, nm), entries in sorted(groups.items()):
        lname = LEVEL_MAP[lp][0]
        sdoor = any(is_secret_door_room(e["room"]) for e in entries)
        gflags = sorted(set(e["flag"] for e in entries if e["flag"] < 10000))
        aflags = sorted(set(e["flag"] for e in entries if e["flag"] >= 10000))
        if gflags:
            trig = ("gflag", gflags)
        else:
            trig = ("aflag", lp, aflags)
        sort = entries[0]["sort"]
        add_loc(label_fn(lname, br, nm, sort), cat_name, lp, trig, secret_door=sdoor, extra={"room": br, "sort": sort})

collect_dispos_category(
    "bowser_tape",
    lambda o: 0 <= o["flag"] < 10000 and o["sort"].startswith("ACC_KOOPA_TAPE"),
    lambda lname, br, nm, sort: f"{lname} - Peel Bowser Tape ({br} {nm})",
)

collect_dispos_category(
    "sticker",
    lambda o: o["sort"].startswith("SL_"),
    lambda lname, br, nm, sort: f"{lname} - Peel {ENGLISH_STICKERS.get(sl_to_id.get(sort, -1), sort)} ({br} {nm})",
)

collect_dispos_category(
    "block",
    lambda o: o["sort"].startswith("BLOCK_HATENA") or o["sort"] == "BLOCK_3_HATENA",
    lambda lname, br, nm, sort: f"{lname} - ? Block ({br} {nm})",
)

collect_dispos_category(
    "hidden_block",
    lambda o: o["sort"].startswith("BLOCK_KAKURE"),
    lambda lname, br, nm, sort: f"{lname} - Hidden Block ({br} {nm})",
)

collect_dispos_category(
    "paperize_block",
    lambda o: o["sort"] == "BLOCK_PEPALYZE",
    lambda lname, br, nm, sort: f"{lname} - Paperize Block ({br} {nm})",
)

collect_dispos_category(
    "brick_coin",
    lambda o: o["sort"] in ("BLOCK_RENGA", "TREASURE_FILE") or (0 <= o["flag"] < 10000 and o["sort"].startswith("IC_COIN")),
    lambda lname, br, nm, sort: f"{lname} - {'Treasure' if sort == 'TREASURE_FILE' else 'Coin' if sort.startswith('IC_COIN') else 'Brick Block'} ({br} {nm})",
)

collect_dispos_category(
    "area_coin",
    lambda o: o["flag"] >= 10000 and o["sort"].startswith("IC_COIN"),
    lambda lname, br, nm, sort: f"{lname} - Field Coin ({br} {nm})",
)

BASE_ID = 77440000
for idx, loc in enumerate(locations, 1):
    loc["id"] = BASE_ID + idx

from collections import Counter
cats = Counter(l["category"] for l in locations)
print("TOTAL LOCATIONS GENERATED:", len(locations))
for k, v in cats.most_common():
    print(f"  {k:18s}: {v:4d}")

# Write worlds/sticker_star/data.py
os.makedirs("worlds/sticker_star", exist_ok=True)
with open("worlds/sticker_star/data.py", "w", encoding="utf-8") as f:
    f.write('"""Auto-generated Paper Mario: Sticker Star master data table (EU 00040000000A5F00)."""\n\n')
    f.write(f"BASE_ID = {BASE_ID}\n\n")
    f.write("LEVELS = " + pprint.pformat(LEVELS, width=120) + "\n\n")
    f.write("THINGS = " + pprint.pformat(things64, width=120) + "\n\n")
    f.write("SCRAPS = " + pprint.pformat(SCRAP_ENGLISH, width=120) + "\n\n")
    f.write("ENGLISH_STICKERS = " + pprint.pformat(ENGLISH_STICKERS, width=120) + "\n\n")
    f.write("WORLD_MAP_FLAGS = " + pprint.pformat({k: v for k, v in sw.items() if k.startswith("gf_wm_")}, width=120) + "\n\n")
    f.write("GOAL_FLAGS = " + pprint.pformat({
        "royal_1": sw["gf_evt_1_6_royal_seal"],
        "royal_2": sw["gf_evt_2_5_royal_seal"],
        "royal_3": sw["gf_evt_3_12_royal_seal"],
        "royal_4": sw["gf_evt_4_5_royal_seal"],
        "royal_5": sw["gf_evt_5_6_royal_seal"],
        "parade_seen": sw["gf_clear_parade_seen"],
        "museum_battle_clear": sw["gf_mac_museum_battle_clear"],
        "museum_thing_clear": sw["gf_mac_museum_robj_clear"],
        "museum_all_clear": sw["gf_mac_museum_all_clear"],
    }, width=120) + "\n\n")
    f.write("LOCATIONS = " + pprint.pformat(locations, width=140, sort_dicts=False) + "\n")
print("Wrote worlds/sticker_star/data.py")
