"""Items for Paper Mario: Sticker Star Archipelago."""
from typing import Dict, NamedTuple, Optional
from BaseClasses import Item, ItemClassification
from .data import BASE_ID, ENGLISH_STICKERS, LEVELS, SCRAPS, THINGS


class StickerStarItem(Item):
    game: str = "Paper Mario: Sticker Star"


class ItemData(NamedTuple):
    code: int
    classification: ItemClassification
    kind: str  # "royal", "comet", "world_key", "level_key", "thing", "scrap", "heart", "page", "door_pack", "sticker", "coins", "trap"
    payload: int = 0  # sticker_id, thing_bit, coins amount, world num, etc.


# Progression Things required by puzzles, bosses, or secret areas
PROGRESSION_THINGS = {
    "Scissors", "Hair Shears", "Tailor Shears", "Sewing Scissors",
    "Fan", "Paper Fan", "Bellows",
    "Vacuum", "Upright Vacuum", "Mini Vacuum",
    "Faucet", "Lightbulb", "Flashlight", "Searchlight",
    "Trumpet", "Bowling Ball", "Bat", "Sponge", "Fishhook",
    "Radiator", "Hair Dryer", "Matches", "Lighter", "Oven",
    "Shaved Ice", "Air Conditioner", "Refrigerator",
    "Thumbtack", "Tape", "Stapler", "Goat", "Jackhammer",
}


# Battle Stickers the logic asks for
KEY_BATTLE_STICKERS = {"Fire Flower", "Tail", "Shiny Tail", "Eekhammer", "Baahammer", "Secret Door"}


def _build_item_table() -> Dict[str, ItemData]:
    table: Dict[str, ItemData] = {}
    cid = BASE_ID + 10000

    def add(name: str, cls: ItemClassification, kind: str, payload: int = 0):
        nonlocal cid
        cid += 1
        table[name] = ItemData(cid, cls, kind, payload)

    # 1. 5 Royal Stickers
    for w in range(1, 6):
        add(f"Royal Sticker {w}", ItemClassification.progression, "royal", w)

    # 2. Comet Piece (41 in pool when Comet Piece Hunt or progression filler)
    add("Comet Piece", ItemClassification.progression_skip_balancing, "comet", 1)

    # 3. World Unlocks (Worlds 2..5 + Harbor)
    add("Surfshine Harbor Unlock", ItemClassification.progression, "world_key", 0)
    for w in range(2, 6):
        add(f"World {w} Unlock", ItemClassification.progression, "world_key", w)

    # 4. Individual Level Unlocks (for level_keys mode)
    for prefix, lname, wld, _ in LEVELS:
        if prefix in ("mac_1", "hei_5"):
            continue
        add(f"Level Unlock: {lname}", ItemClassification.progression, "level_key", 0)

    # 5. All 64 Things (granting both the Thing bit in Sling-a-Thing AND placing its Thing Sticker in the album)
    for t in sorted(THINGS, key=lambda x: x["bit"]):
        tname = f"Thing: {t['english']}"
        # All 64 Things are also needed if Museumsanity or Sticker Museum goal is active, so mark progression!
        cls = ItemClassification.progression if t["english"] in PROGRESSION_THINGS else ItemClassification.progression_skip_balancing
        add(tname, cls, "thing", t["bit"])

    # 6. All 18 Field Scraps (granting the Scrap into the player's Scrap Book)
    SCRAP_ITEM_IDS = {
        "PK_HEI_4_DOKAN_1": 0x111,
        "PK_HEI_5_BRIDGE": 0x112,
        "PK_IWA_4_DOOR": 0x113,
        "PK_HEI_2_GOAL_STAR": 0x114,
        "PK_TOW_ENTRANCE_3": 0x11A,
        "PK_TRE_STUMP_R": 0x11B,
        "PK_TRE_STUMP_L": 0x11C,
        "PK_SAR_WOOD_DOOR": 0x11D,
        "PK_BIG_KOOPA_TAPE": 0x11E,
        "PK_MAC_2_RUDDER": 0x125,
        "PK_TOW_04_DOOR": 0x128,
        "PK_W4_YUK_PORTRAIT_DOOR": 0x12D,
        "PK_W4_YAK_VAULT": 0x130,
        "PK_W4_LIF_LIFT": 0x131,
        "PK_W4_YUK_DOKAN": 0x132,
        "PK_W4_RAIL_EXIT": 0x136,
        "PK_W5_JUN_BRIDGE_2": 0x138,
        "PK_W5_WAN_PIT": 0x140,
        "PK_W5_MAG_FLOOR": 0x145,
    }
    seen_scraps = set()
    for field_sort, (pk_name, eng_name) in sorted(SCRAPS.items()):
        if eng_name in seen_scraps:
            continue
        seen_scraps.add(eng_name)
        add(eng_name, ItemClassification.progression, "scrap", SCRAP_ITEM_IDS[pk_name])

    # 7. Progression / Useful Upgrades
    add("Secret Door Sticker Pack", ItemClassification.progression, "door_pack", 0x77)
    add("HP-Up Heart", ItemClassification.useful, "heart", 5)
    add("Album Page Upgrade", ItemClassification.useful, "page", 1)

    # 8. All 96 Battle Stickers (IDs 0x0F..0x47, 0x5A..0x80)
    # Needed for Museumsanity (progression_skip_balancing when museum is active, useful/filler otherwise; safe as useful/progression_skip_balancing)
    for sid, sname in sorted(ENGLISH_STICKERS.items()):
        if sname.startswith("Thing:"):
            continue
        cls = ItemClassification.progression if sname in KEY_BATTLE_STICKERS else ItemClassification.useful
        add(f"Sticker: {sname}", cls, "sticker", sid)

    # 9. Coin Bundles (Filler)
    add("10 Coins", ItemClassification.filler, "coins", 10)
    add("25 Coins", ItemClassification.filler, "coins", 25)
    add("50 Coins", ItemClassification.filler, "coins", 50)
    add("100 Coins", ItemClassification.useful, "coins", 100)

    # 10. Traps
    add("Poison Mushroom Trap", ItemClassification.trap, "trap", 1)
    add("Coin Tax Trap", ItemClassification.trap, "trap", 2)
    add("Worn-Out Sticker Trap", ItemClassification.trap, "trap", 3)

    return table


ITEM_TABLE: Dict[str, ItemData] = _build_item_table()
KEY_STICKER_IDS = {ITEM_TABLE[f"Sticker: {name}"].payload for name in KEY_BATTLE_STICKERS}
ITEM_ID_TO_NAME: Dict[int, str] = {d.code: name for name, d in ITEM_TABLE.items()}

FILLER_ITEMS = [
    "10 Coins", "25 Coins", "50 Coins",
    "Sticker: Jump", "Sticker: Shiny Jump", "Sticker: Flashy Jump",
    "Sticker: Hammer", "Sticker: Shiny Hammer", "Sticker: Flashy Hammer",
    "Sticker: Mushroom", "Sticker: Shiny Mushroom",
    "Sticker: Fire Flower", "Sticker: Ice Flower",
    "Sticker: Iron Jump", "Sticker: Hopslipper", "Sticker: Line Jump",
    "Sticker: Slaphammer", "Sticker: Eekhammer", "Sticker: Hurlhammer",
    "Sticker: POW Block", "Sticker: Shell", "Sticker: Spike Helmet",
]

TRAP_ITEMS = [
    "Poison Mushroom Trap",
    "Coin Tax Trap",
    "Worn-Out Sticker Trap",
]


def item_lane(data: ItemData) -> int:
    """Which SaveLedger cursor an item goes by: 0 needs no album space, 1 key stickers, 2 other stickers."""
    if data.kind == "door_pack" or (data.kind == "sticker" and data.payload in KEY_STICKER_IDS):
        return 1
    return 2 if data.kind == "sticker" else 0
