"""Locations, Regions, and Logic Rules for Paper Mario: Sticker Star Archipelago."""
from typing import Dict, List, Set
from BaseClasses import CollectionState, Location, MultiWorld, Region
from worlds.generic.Rules import set_rule
from .data import ENGLISH_STICKERS, LEVELS, LOCATIONS, SCRAPS, THINGS
from .options import Goal, LevelUnlockMode, StickerStarOptions
from .worldmap import EDGES, NODES, SEA_NODE

LEVEL_MAP = {p: (name, wld, node) for p, name, wld, node in LEVELS}


class StickerStarLocation(Location):
    game: str = "Paper Mario: Sticker Star"


ALL_LOCATION_NAME_TO_ID: Dict[str, int] = {loc["name"]: loc["id"] for loc in LOCATIONS}
ALL_LOCATION_BY_NAME: Dict[str, dict] = {loc["name"]: loc for loc in LOCATIONS}

THING_BY_STICKER_NAME: Dict[str, str] = {t["sticker"]: f"Thing: {t['english']}" for t in THINGS}

# The 16 HP-Up Hearts, in SaveLedger.hearts_taken bit order
HEART_LOCATIONS: List[dict] = [loc for loc in LOCATIONS if loc["category"] == "heart"]
# Scrap item name -> the room its vanilla pickup is in
SCRAP_ROOMS: Dict[str, str] = {SCRAPS[loc["scrap_sort"]][1]: loc["room"] for loc in LOCATIONS if loc["category"] == "scrap"}

# Map internal SL_* battle sticker names to AP item names ("Sticker: <English>")
# Build reverse map from ENGLISH_STICKERS via data.py's museum sticker names
SL_TO_STICKER_ITEM: Dict[str, str] = {
    "SL_RAGGED_JUMP": "Sticker: Worn-Out Jump",
    "SL_JUMP": "Sticker: Jump",
    "SL_JUMP_K": "Sticker: Shiny Jump",
    "SL_JUMP_KK": "Sticker: Flashy Jump",
    "SL_DEKA_JUMP_K": "Sticker: Big Shiny Jump",
    "SL_DODEKA_JUMP_KK": "Sticker: Megaflash Jump",
    "SL_IRON_JUMP": "Sticker: Iron Jump",
    "SL_IRON_JUMP_K": "Sticker: Shiny Iron Jump",
    "SL_IRON_JUMP_KK": "Sticker: Flashy Iron Jump",
    "SL_DEKA_IRON_JUMP_K": "Sticker: Big Shiny Iron Jump",
    "SL_DODEKA_IRON_JUMP_KK": "Sticker: Megaflash Iron Jump",
    "SL_BANE_JUMP": "Sticker: Hopslipper",
    "SL_BANE_JUMP_K": "Sticker: Shiny Hopslipper",
    "SL_BANE_JUMP_KK": "Sticker: Flashy Hopslipper",
    "SL_DEKA_BANE_JUMP_K": "Sticker: Big Shiny Hopslipper",
    "SL_DODEKA_BANE_JUMP_KK": "Sticker: Megaflash Hopslipper",
    "SL_MUGEN_JUMP_KK": "Sticker: Flashy Infinijump",
    "SL_DEKA_MUGEN_JUMP_KK": "Sticker: Big Shiny Infinijump",
    "SL_DODEKA_MUGEN_JUMP_KK": "Sticker: Megaflash Infinijump",
    "SL_TSUGI_JUMP": "Sticker: Line Jump",
    "SL_TSUGI_JUMP_K": "Sticker: Shiny Line Jump",
    "SL_TSUGI_JUMP_KK": "Sticker: Flashy Line Jump",
    "SL_DEKA_TSUGI_JUMP_K": "Sticker: Big Shiny Line Jump",
    "SL_DODEKA_TSUGI_JUMP_KK": "Sticker: Megaflash Line Jump",
    "SL_BUNSIN_JUMP_KK": "Sticker: Flashy Clone Jump",
    "SL_DEKA_BUNSIN_JUMP_KK": "Sticker: Big Shiny Clone Jump",
    "SL_DODEKA_BUNSIN_JUMP_KK": "Sticker: Megaflash Clone Jump",
    "SL_RAGGED_HAMMER": "Sticker: Worn-Out Hammer",
    "SL_HAMMER": "Sticker: Hammer",
    "SL_HAMMER_K": "Sticker: Shiny Hammer",
    "SL_HAMMER_KK": "Sticker: Flashy Hammer",
    "SL_DEKA_HAMMER_K": "Sticker: Big Shiny Hammer",
    "SL_DODEKA_HAMMER_KK": "Sticker: Megaflash Hammer",
    "SL_PICO_HAMMER": "Sticker: Slaphammer",
    "SL_PICO_HAMMER_K": "Sticker: Shiny Slaphammer",
    "SL_PICO_HAMMER_KK": "Sticker: Flashy Slaphammer",
    "SL_DEKA_PICO_HAMMER_K": "Sticker: Big Shiny Slaphammer",
    "SL_DODEKA_PICO_HAMMER_KK": "Sticker: Megaflash Slaphammer",
    "SL_MEGATON_HAMMER": "Sticker: Eekhammer",
    "SL_MEGATON_HAMMER_K": "Sticker: Shiny Eekhammer",
    "SL_MEGATON_HAMMER_KK": "Sticker: Flashy Eekhammer",
    "SL_DEKA_MEGATON_HAMMER_K": "Sticker: Big Shiny Eekhammer",
    "SL_DODEKA_MEGATON_HAMMER_KK": "Sticker: Megaflash Eekhammer",
    "SL_BUN_HAMMER": "Sticker: Hurlhammer",
    "SL_BUN_HAMMER_K": "Sticker: Shiny Hurlhammer",
    "SL_BUN_HAMMER_KK": "Sticker: Flashy Hurlhammer",
    "SL_DEKA_BUN_HAMMER_K": "Sticker: Big Shiny Hurlhammer",
    "SL_DODEKA_BUN_HAMMER_KK": "Sticker: Megaflash Hurlhammer",
    "SL_MEE_HAMMER": "Sticker: Baahammer",
    "SL_DEKA_MEE_HAMMER_K": "Sticker: Big Shiny Baahammer",
    "SL_DODEKA_MEE_HAMMER_KK": "Sticker: Megaflash Baahammer",
    "SL_BURNING_HAMMER": "Sticker: Burnhammer",
    "SL_DEKA_BURNING_HAMMER_K": "Sticker: Big Shiny Burnhammer",
    "SL_DODEKA_BURNING_HAMMER_KK": "Sticker: Megaflash Burnhammer",
    "SL_SEVERE_HAMMER": "Sticker: Chillhammer",
    "SL_DEKA_SEVERE_HAMMER_K": "Sticker: Big Shiny Chillhammer",
    "SL_DODEKA_SEVERE_HAMMER_KK": "Sticker: Megaflash Chillhammer",
    "SL_DEKA_BOOTS": "Sticker: Super Boot",
    "SL_DEKA_BOOTS_K": "Sticker: Shiny Super Boot",
    "SL_DEKA_TAIL": "Sticker: Tail",
    "SL_DEKA_TAIL_K": "Sticker: Shiny Tail",
    "SL_DEKA_FROG": "Sticker: Frog Suit",
    "SL_DEKA_FROG_K": "Sticker: Shiny Frog Suit",
    "SL_TOGE_HAT": "Sticker: Spike Helmet",
    "SL_TOGE_HAT_K": "Sticker: Shiny Spike Helmet",
    "SL_TOGE_HAT_KK": "Sticker: Flashy Spike Helmet",
    "SL_FIRE_FLOWER": "Sticker: Fire Flower",
    "SL_FIRE_FLOWER_K": "Sticker: Shiny Fire Flower",
    "SL_FIRE_FLOWER_KK": "Sticker: Flashy Fire Flower",
    "SL_ICE_FLOWER": "Sticker: Ice Flower",
    "SL_ICE_FLOWER_K": "Sticker: Shiny Ice Flower",
    "SL_ICE_FLOWER_KK": "Sticker: Flashy Ice Flower",
    "SL_POW_BLOCK": "Sticker: POW Block",
    "SL_POW_BLOCK_K": "Sticker: Shiny POW Block",
    "SL_POW_BLOCK_KK": "Sticker: Flashy POW Block",
    "SL_NOKONOKO_KOURA": "Sticker: Shell",
    "SL_NOKONOKO_KOURA_K": "Sticker: Shiny Shell",
    "SL_NOKONOKO_KOURA_KK": "Sticker: Flashy Shell",
    "SL_KINOKO": "Sticker: Mushroom",
    "SL_KINOKO_K": "Sticker: Shiny Mushroom",
    "SL_KINOKO_KK": "Sticker: Flashy Mushroom",
    "SL_DEKA_1UP_KINOKO": "Sticker: Big 1-Up",
    "SL_DEKA_1UP_KINOKO_K": "Sticker: Big Shiny 1-Up",
    "SL_POISON_KINOKO": "Sticker: Poison Mushroom",
    "SL_LEAF": "Sticker: Leaf",
    "SL_LEAF_K": "Sticker: Shiny Leaf",
    "SL_DOOR": "Sticker: Secret Door",
    "SL_SNOW_BALL": "Sticker: Snowball",
    "SL_GABON_BALL": "Sticker: Spike Ball",
    "SL_BARREL": "Sticker: Barrel",
    "SL_SPANNER": "Sticker: Wrench",
    "SL_BONE": "Sticker: Bone",
    "SL_BOOMERANG": "Sticker: Boomerang",
    "SL_BOMB": "Sticker: Bomb",
    "SL_SOMBRERO": "Sticker: Sombrero",
    "SL_THROW_KNIFE": "Sticker: Throwing Star",
}


def is_location_enabled(loc: dict, opts: StickerStarOptions) -> bool:
    cat = loc["category"]
    if loc.get("secret_door") and not opts.doorsanity:
        # Still keep Thing checks behind secret doors if museumsanity or sticker_museum goal is on!
        if cat == "thing" and (opts.museumsanity or opts.goal == Goal.option_sticker_museum):
            return True
        return False
    if cat in ("comet", "boss", "thing", "heart", "scrap"):
        return True
    if cat == "door":
        return bool(opts.doorsanity)
    if cat == "toad":
        return bool(opts.toadsanity)
    if cat in ("puzzle", "bowser_tape", "luigi", "shop"):
        return bool(opts.puzzlesanity)
    if cat == "museum":
        return bool(opts.museumsanity) or opts.goal == Goal.option_sticker_museum
    if cat in ("block", "hidden_block", "paperize_block"):
        return bool(opts.blocksanity)
    if cat == "sticker":
        return bool(opts.stickersanity)
    if cat in ("brick_coin", "area_coin"):
        return bool(opts.coinsanity)
    return True


def has_cutting_thing(state: CollectionState, player: int) -> bool:
    return state.has_any({"Thing: Scissors", "Thing: Hair Shears", "Thing: Tailor Shears", "Thing: Sewing Scissors"}, player)


def has_wind_thing(state: CollectionState, player: int) -> bool:
    return state.has_any({"Thing: Fan", "Thing: Paper Fan", "Thing: Bellows"}, player)


def has_fire_thing(state: CollectionState, player: int) -> bool:
    return state.has_any({"Thing: Radiator", "Thing: Hair Dryer", "Thing: Matches", "Thing: Lighter", "Thing: Oven"}, player)


def has_ice_thing(state: CollectionState, player: int) -> bool:
    return state.has_any({"Thing: Shaved Ice", "Thing: Air Conditioner", "Thing: Refrigerator"}, player)


def has_vacuum_thing(state: CollectionState, player: int) -> bool:
    return state.has_any({"Thing: Vacuum", "Thing: Upright Vacuum", "Thing: Mini Vacuum"}, player)


def has_pin_thing(state: CollectionState, player: int) -> bool:
    return state.has_any({"Thing: Thumbtack", "Thing: Tape", "Thing: Stapler"}, player)


def has_secret_door(state: CollectionState, player: int) -> bool:
    return state.has_any({"Secret Door Sticker Pack", "Sticker: Secret Door"}, player)


def has_royal_count(state: CollectionState, player: int, count: int) -> bool:
    got = sum(1 for w in range(1, 6) if state.has(f"Royal Sticker {w}", player))
    return got >= count


# Per-level baseline requirements to complete the level / reach deeper rooms safely
LEVEL_REQUIREMENTS = {
    "hei_5": lambda s, p: has_cutting_thing(s, p) and s.has("W1-1 Bridge Scrap", p),
    "hei_2": lambda s, p: s.has("W1-3 Comet Piece Scrap", p),
    "hei_4": lambda s, p: s.has("Thing: Fan", p) and s.has("W1-4 Green Pipe Scrap", p),
    "iwa_4": lambda s, p: s.has("W1-5 Mountain Door Scrap", p),
    "iwa_2": lambda s, p: has_cutting_thing(s, p) or s.has("Thing: Fan", p),
    "mac_2": lambda s, p: s.has("Ship Wheel Scrap", p) and s.has("Thing: Lightbulb", p) and has_cutting_thing(s, p) and s.has("Thing: Fishhook", p),
    "w2_oas": lambda s, p: s.has("Thing: Vacuum", p) and s.has("Thing: Faucet", p),
    "w2_tow": lambda s, p: s.has("W2-5 Stadium Entrance Scrap", p) and s.has("W2-5 Stadium Door Scrap", p) and s.has("Thing: Bat", p),
    "w3_dok": lambda s, p: s.has("Thing: Trumpet", p),
    "w3_tre": lambda s, p: s.has("W3-3 Left Tree Stump Scrap", p) and s.has("W3-3 Right Tree Stump Scrap", p),
    "w3_thr": lambda s, p: s.has("Thing: Bowling Ball", p),
    "w3_sar": lambda s, p: s.has("W3-7 Wooden Door Scrap", p),
    "w3_for": lambda s, p: s.has("W3-11 Giant Bowser Tape Scrap", p),
    "w3_bos": lambda s, p: s.has("Thing: Sponge", p) and s.has("Thing: Trumpet", p),
    "w4_yuk": lambda s, p: s.has("Thing: Radiator", p) and s.has("W4-1 Pipe Scrap", p) and (s.has("Sticker: Fire Flower", p) or has_fire_thing(s, p)),
    "w4_yak": lambda s, p: s.has("Thing: Fan", p) and s.has("W4-3 Steward Portrait Scrap", p) and s.has("W4-3 Painted Door Scrap", p),
    "w4_lif": lambda s, p: s.has("W4-5 Chairlift Scrap", p),
    "w4_bos": lambda s, p: has_fire_thing(s, p) and s.has("W4-6 Minecart Exit Rail Scrap", p),
    "w5_jun": lambda s, p: s.has("W5-1 Jungle Bridge Scrap", p) and (s.has("Thing: Goat", p) or has_vacuum_thing(s, p)),
    "w5_wan": lambda s, p: s.has("W5-4 Ruins Pit Scrap", p) and s.has("Sticker: Baahammer", p),
    "w5_mag": lambda s, p: has_ice_thing(s, p) and s.has("W5-5 Volcano Floor Scrap", p),
    "w6_bos": lambda s, p: has_pin_thing(s, p) and has_cutting_thing(s, p) and has_ice_thing(s, p) and s.has_any({"Sticker: Tail", "Sticker: Shiny Tail", "Sticker: Eekhammer"}, p),
}

# Crucial early checks inside a level that do NOT require that level's end-of-level item (preventing self-locks!)
EARLY_ROOM_CHECKS: Set[str] = {
    # W1-1 Scissors are found BEFORE Bowser Jr. & the Bridge Scrap!
    "W1-1 Warm Fuzzy Plains - Thing: Scissors",
    # W1-3 Faucet & Comet Piece Scrap are found BEFORE restoring the Comet Piece!
    "W1-3 Water's Edge Way - Thing: Faucet",
    "W1-3 Water's Edge Way - W1-3 Comet Piece Scrap",
    "W1-3 Water's Edge Way - Kamek Fight",
    # W1-4 Pipe Scrap is found BEFORE restoring the pipe (though after/around windmill, keep Fan requirement only on deeper rooms)
    "W1-4 Hither Thither Hill - W1-4 Green Pipe Scrap",
    # W1-5 Mountain Door Scrap is found BEFORE restoring the Mountain Door!
    "W1-5 Whammino Mountain - W1-5 Mountain Door Scrap",
    "W1-5 Whammino Mountain - Topple Domino Stones",
    "W1-5 Whammino Mountain - Visit Mountain Shop",
    # Surfshine Harbor Vacuum & Ship Wheel Scrap & HP Heart are found BEFORE Fishhook / sailing!
    "Surfshine Harbor - Thing: Vacuum",
    "Surfshine Harbor - HP-Up Heart (mac_2_20)",
    "Surfshine Harbor - Repair Warehouse Door",
    "Surfshine Harbor - Wake Sleeping Toad",
    # W2-4 Shaved Ice & Stadium Entrance Scrap require Vacuum+Faucet, so keep level rule
    # W2-5 Stadium Door Scrap is inside W2-5 after Entrance Scrap
    # W3-1 Trumpet is required to wake Wiggler, secret door is in w3_dok_02
    # W3-4 Billiard Ball is found before Bowling Ball pins
    "W3-4 Strike Lake - Thing: Billiard Ball",
    # W3-7 Wooden Door Scrap is found BEFORE restoring Wooden Door!
    "W3-7 Scuttlebug Burrow - W3-7 Wooden Door Scrap",
    "W3-7 Scuttlebug Burrow - Big Scuttlebug Fight",
    "W3-7 Scuttlebug Burrow - Rescue Kersti from Web",
    # W3-11 Giant Bowser Tape Scrap is found BEFORE restoring Giant Bowser Tape!
    "W3-11 Holey Thicket - W3-11 Giant Bowser Tape Scrap",
    "W3-11 Holey Thicket - Fling Thing in Forest",
    # W4-1 Pipe Scrap & Goat
    "W4-1 Snow Rise - Visit Snow Shop",
    # W4-3 Enigmansion Scraps and Things inside rooms before Big Boo
    "W4-3 The Enigmansion - W4-3 Steward Portrait Scrap",
    "W4-3 The Enigmansion - W4-3 Painted Door Scrap",
    "W4-3 The Enigmansion - Thing: Stapler",
    "W4-3 The Enigmansion - Thing: Refrigerator",
    "W4-3 The Enigmansion - Thing: Oven",
    "W4-3 The Enigmansion - Thing: Cake",
    # W4-6 Minecart Exit Rail Scrap & Sewing Scissors are found BEFORE Mizzter Blizzard!
    "W4-6 Bowser's Snow Fort - W4-6 Minecart Exit Rail Scrap",
    "W4-6 Bowser's Snow Fort - Thing: Sewing Scissors",
    # W5-1 Jungle Bridge Scrap is found BEFORE restoring the 3rd bridge!
    "W5-1 Shy Guy Jungle - W5-1 Jungle Bridge Scrap",
    # W5-4 Ruins Pit Scrap & D-Cell Battery & Teapot are found BEFORE freeing Big Chain Chomp!
    "W5-4 Chomp Ruins - W5-4 Ruins Pit Scrap",
    "W5-4 Chomp Ruins - Thing: D-Cell Battery",
    "W5-4 Chomp Ruins - Thing: Teapot",
    # W5-5 Volcano Floor Scrap is found after freezing lava, keep ice requirement
}


def build_regions_and_locations(multiworld: MultiWorld, player: int, opts: StickerStarOptions) -> List[str]:
    menu = Region("Menu", player, multiworld)
    decalburg = Region("Decalburg", player, multiworld)
    multiworld.regions += [menu, decalburg]
    menu.connect(decalburg)

    level_regions: Dict[str, Region] = {"mac_1": decalburg}
    for prefix, lname, wld, _ in LEVELS:
        if prefix == "mac_1":
            continue
        reg = Region(lname, player, multiworld)
        multiworld.regions.append(reg)
        level_regions[prefix] = reg

        # Connect from Decalburg based on LevelUnlockMode
        if opts.level_unlock_mode == LevelUnlockMode.option_level_keys:
            continue  # connected along the map's paths below
        if wld == 6:
            req_royals = int(opts.required_royal_stickers)
            decalburg.connect(reg, rule=lambda s, p=player, r=req_royals: has_royal_count(s, p, r))
        elif wld == 1 or opts.level_unlock_mode == LevelUnlockMode.option_open_worlds:
            decalburg.connect(reg)
        else:
            # Worlds 4 & 5 are across the sea, but their unlock opens the way through the harbor too
            key_name = "Surfshine Harbor Unlock" if wld == 0 else f"World {wld} Unlock"
            decalburg.connect(reg, rule=lambda s, p=player, k=key_name: s.has(k, p))

    if opts.level_unlock_mode == LevelUnlockMode.option_level_keys:
        # Mario walks the map node by node, so a level is only reachable along a path of unlocked levels
        def connect_level(source: str, target: str) -> None:
            _, lname, wld = NODES[target]
            src, dst = level_regions[NODES[source][0]], level_regions[NODES[target][0]]
            key = f"Level Unlock: {lname}"
            if target == "X00" or wld == 1:
                src.connect(dst)
            elif wld == 6:
                src.connect(dst, rule=lambda s, p=player, r=int(opts.required_royal_stickers), k=key: has_royal_count(s, p, r) and s.has(k, p))
            else:
                src.connect(dst, rule=lambda s, p=player, k=key: s.has(k, p))

        for _, a, b in EDGES:
            if b == SEA_NODE:
                continue
            a = "X00" if a == SEA_NODE else a  # any level across the sea opens the harbor and the sea by itself
            connect_level(a, b)
            connect_level(b, a)

    enabled_names: List[str] = []
    for loc_data in LOCATIONS:
        if not is_location_enabled(loc_data, opts):
            continue
        lname = loc_data["name"]
        enabled_names.append(lname)
        prefix = loc_data["level"]
        reg = level_regions[prefix]
        ap_loc = StickerStarLocation(player, lname, loc_data["id"], reg)

        # Build access rule for this location
        rules = []
        if loc_data.get("secret_door"):
            rules.append(lambda s, p=player: has_secret_door(s, p))

        if loc_data["category"] == "museum":
            # Museum requires opening the museum (accessible in Decalburg) AND having the specific Thing or Battle Sticker!
            mst = loc_data["museum_sticker"]
            if loc_data["museum_is_thing"]:
                req_item = THING_BY_STICKER_NAME[mst]
                rules.append(lambda s, p=player, it=req_item: s.has(it, p))
            else:
                req_item = SL_TO_STICKER_ITEM[mst]
                rules.append(lambda s, p=player, it=req_item: s.has(it, p))
        elif lname not in EARLY_ROOM_CHECKS and prefix in LEVEL_REQUIREMENTS:
            lvl_fn = LEVEL_REQUIREMENTS[prefix]
            rules.append(lambda s, p=player, fn=lvl_fn: fn(s, p))

        # Extra cross-level rules for special checks
        if lname == "Surfshine Harbor - Light Dark Basement":
            rules = [lambda s, p=player: s.has("Ship Wheel Scrap", p) and s.has("Thing: Lightbulb", p)]
        elif lname == "Surfshine Harbor - Install Ship Wheel":
            rules = [lambda s, p=player: s.has("Ship Wheel Scrap", p)]
        elif lname == "Surfshine Harbor - Ship Wheel Scrap":
            rules = [lambda s, p=player: s.has("Thing: Lightbulb", p)]
        elif lname == "Decalburg - Traveling Toad Postcard HP-Up Heart":
            # Requires rescuing Traveling Toad across W1..W5!
            for req_p in ("hei_2", "w2_sab", "w3_cho", "w3_sta", "w3_bea", "w3_dor", "w4_lif", "w5_cru"):
                r_reg = LEVEL_MAP[req_p][0]
                rules.append(lambda s, p=player, rn=r_reg: s.can_reach_region(rn, p))
                if req_p in LEVEL_REQUIREMENTS:
                    fn = LEVEL_REQUIREMENTS[req_p]
                    rules.append(lambda s, p=player, f=fn: f(s, p))
        elif lname in (
            "W3-10 Stump Glade - HP-Up Heart (w3_bea_04)",
            "W3-10 Stump Glade - Win Snifit or Whiffit Bonus Round",
            "W3-1 Leaflitter Path - HP-Up Heart (w3_dok_03)",
        ):
            # Post-Gooper Blooper checks in World 3
            rules.append(lambda s, p=player: s.can_reach_region("W3-12 Whitecap Beach", p) and LEVEL_REQUIREMENTS["w3_bos"](s, p))
        elif lname == "W4-3 The Enigmansion - Forebear Boo HP-Up Heart":
            rules.append(lambda s, p=player: s.can_reach_region("W4-5 White-Out Valley", p) and LEVEL_REQUIREMENTS["w4_lif"](s, p))
        elif lname == "W1-2 Bouquet Gardens - Gardener Toad HP-Up Heart":
            rules.append(lambda s, p=player: s.has_any({"Sticker: Fire Flower", "Sticker: Ice Flower"}, p))
        elif lname in ("W3-6 Outlook Point - Return Wiggler Segment #1", "W3-6 Outlook Point - Return Wiggler Segment #2", "W3-6 Outlook Point - Return Wiggler Segment #3", "W3-6 Outlook Point - Return Wiggler Segment #4"):
            for req_p in ("w3_dok", "w3_cho", "w3_thr", "w3_sar", "w3_sta", "w3_paz", "w3_for"):
                r_reg = LEVEL_MAP[req_p][0]
                rules.append(lambda s, p=player, rn=r_reg: s.can_reach_region(rn, p))
                if req_p in LEVEL_REQUIREMENTS:
                    fn = LEVEL_REQUIREMENTS[req_p]
                    rules.append(lambda s, p=player, f=fn: f(s, p))

        if rules:
            set_rule(ap_loc, lambda s, rs=tuple(rules): all(r(s) for r in rs))

        reg.locations.append(ap_loc)

    # Set completion condition based on Goal option!
    if opts.goal == Goal.option_defeat_bowser:
        multiworld.completion_condition[player] = lambda s, p=player: (
            s.can_reach_region("W6-3 Bowser's Sky Castle", p) and LEVEL_REQUIREMENTS["w6_bos"](s, p)
        )
    elif opts.goal == Goal.option_royal_sticker_hunt:
        req = int(opts.required_royal_stickers)
        multiworld.completion_condition[player] = lambda s, p=player, r=req: has_royal_count(s, p, r)
    elif opts.goal == Goal.option_comet_piece_hunt:
        req = int(opts.required_comet_pieces)
        multiworld.completion_condition[player] = lambda s, p=player, r=req: s.has("Comet Piece", p, r)
    elif opts.goal == Goal.option_sticker_museum:
        all_museum_items = list(THING_BY_STICKER_NAME.values()) + list(SL_TO_STICKER_ITEM.values())
        multiworld.completion_condition[player] = lambda s, p=player, reqs=tuple(all_museum_items): s.has_all(reqs, p)
    elif opts.goal == Goal.option_all_bosses:
        boss_regions = [
            ("W1-6 Goomba Fortress", "iwa_2"),
            ("W2-5 Drybake Stadium", "w2_tow"),
            ("W3-12 Whitecap Beach", "w3_bos"),
            ("W4-6 Bowser's Snow Fort", "w4_bos"),
            ("W5-6 Rumble Volcano", "w5_bos"),
            ("W6-3 Bowser's Sky Castle", "w6_bos"),
        ]
        multiworld.completion_condition[player] = lambda s, p=player, brs=tuple(boss_regions): all(
            s.can_reach_region(rn, p) and (prf not in LEVEL_REQUIREMENTS or LEVEL_REQUIREMENTS[prf](s, p))
            for rn, prf in brs
        )

    return enabled_names
