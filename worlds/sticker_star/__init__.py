"""Archipelago World definition for Paper Mario: Sticker Star (PC Remaster / Zakuro)."""
from typing import Any, ClassVar, Dict, List
from BaseClasses import ItemClassification, Tutorial
from worlds.AutoWorld import WebWorld, World
from worlds.LauncherComponents import Component, Type, components, launch_subprocess
from .data import LEVELS
from .items import FILLER_ITEMS, ITEM_TABLE, StickerStarItem, TRAP_ITEMS
from .locations import ALL_LOCATION_NAME_TO_ID, SL_TO_STICKER_ITEM, build_regions_and_locations
from .options import Goal, LevelUnlockMode, StickerStarOptions


def launch_client(*args: str) -> None:
    from .client import launch
    launch_subprocess(launch, name="StickerStarClient", args=args)


components.append(
    Component(
        "Paper Mario: Sticker Star Client",
        func=launch_client,
        component_type=Type.CLIENT,
    )
)


class StickerStarWeb(WebWorld):
    theme = "partyTime"
    tutorials = [
        Tutorial(
            "Multiworld Setup Guide",
            "A guide to playing Paper Mario: Sticker Star Archipelago on the Zakuro PC Remaster.",
            "English",
            "setup_en.md",
            "setup/en",
            ["Antigravity"],
        )
    ]


class StickerStarWorld(World):
    """
    Paper Mario: Sticker Star is a 2012 papercraft action-adventure RPG where Mario and Kersti travel across
    six worlds to recover the Royal Stickers scattered by Bowser, solving puzzles with real-world Things and
    battling enemies with peelable Stickers.
    """
    game = "Paper Mario: Sticker Star"
    web = StickerStarWeb()
    options_dataclass = StickerStarOptions
    options: StickerStarOptions

    item_name_to_id: ClassVar[Dict[str, int]] = {name: data.code for name, data in ITEM_TABLE.items()}
    location_name_to_id: ClassVar[Dict[str, int]] = ALL_LOCATION_NAME_TO_ID

    enabled_locations: List[str]

    def create_regions(self) -> None:
        self.enabled_locations = build_regions_and_locations(self.multiworld, self.player, self.options)

    def create_item(self, name: str) -> StickerStarItem:
        data = ITEM_TABLE[name]
        cls = data.classification
        museum_active = bool(self.options.museumsanity) or self.options.goal == Goal.option_sticker_museum
        if data.kind == "thing" and cls != ItemClassification.progression and not museum_active:
            cls = ItemClassification.useful
        return StickerStarItem(name, cls, data.code, self.player)

    def get_filler_item_name(self) -> str:
        trap_pct = int(self.options.trap_percentage)
        if trap_pct > 0 and self.random.randint(1, 100) <= trap_pct:
            return self.random.choice(TRAP_ITEMS)
        # Do not pick progression-marked battle stickers from FILLER_ITEMS when filling!
        return self.random.choice(["10 Coins", "25 Coins", "50 Coins", "Sticker: Jump", "Sticker: Shiny Jump", "Sticker: Hammer", "Sticker: Shiny Hammer", "Sticker: Mushroom", "Sticker: Shiny Mushroom", "Sticker: Ice Flower", "Sticker: Iron Jump", "Sticker: Hopslipper", "Sticker: Slaphammer", "Sticker: Hurlhammer", "Sticker: POW Block", "Sticker: Shell"])

    def create_items(self) -> None:
        total_locations = len(self.enabled_locations)
        pool: List[str] = []

        # 1. 5 Royal Stickers
        for w in range(1, 6):
            pool.append(f"Royal Sticker {w}")

        # 2. World / Level Unlocks
        if self.options.level_unlock_mode == LevelUnlockMode.option_world_keys:
            pool.append("Surfshine Harbor Unlock")
            for w in range(2, 6):
                pool.append(f"World {w} Unlock")
        elif self.options.level_unlock_mode == LevelUnlockMode.option_level_keys:
            for prefix, lname, wld, _ in LEVELS:
                if prefix != "mac_1" and wld != 1:
                    pool.append(f"Level Unlock: {lname}")

        # 3. All 64 Things
        for name, data in ITEM_TABLE.items():
            if data.kind == "thing":
                pool.append(name)

        # 4. All 18 Field Scraps
        for name, data in ITEM_TABLE.items():
            if data.kind == "scrap":
                pool.append(name)

        # 5. Comet Pieces (only progression in Comet Piece Hunt)
        if self.options.goal == Goal.option_comet_piece_hunt:
            for _ in range(min(41, int(self.options.required_comet_pieces) + 5)):
                pool.append("Comet Piece")

        # 6. Secret Door Sticker Packs (12 packs of 3 = 36 doors, plus shop access)
        door_packs = 12 if self.options.doorsanity else 3
        for _ in range(door_packs):
            pool.append("Secret Door Sticker Pack")

        # 7. 16 HP-Up Hearts & 6 Album Page Upgrades
        for _ in range(16):
            pool.append("HP-Up Heart")
        for _ in range(6):
            pool.append("Album Page Upgrade")

        # 8. One copy of every Battle Sticker (96 total) so Museumsanity / Sticker Museum goal is always 100% completable even without farming!
        museum_active = bool(self.options.museumsanity) or self.options.goal == Goal.option_sticker_museum
        key_stickers = {"Sticker: Fire Flower", "Sticker: Tail", "Sticker: Shiny Tail", "Sticker: Eekhammer", "Sticker: Baahammer", "Sticker: Secret Door"}
        museum_prog_stickers: List[StickerStarItem] = []
        for st_item in sorted(set(SL_TO_STICKER_ITEM.values())):
            if museum_active:
                it = self.create_item(st_item)
                if it.classification != ItemClassification.progression:
                    it.classification = ItemClassification.progression_skip_balancing
                museum_prog_stickers.append(it)
            elif st_item in key_stickers:
                pool.append(st_item)

        # If somehow total_locations < len(pool) (e.g. minimal checks YAML with level_keys), trim non-progression first!
        if len(pool) > total_locations:
            prog = []
            non_prog = []
            for name in pool:
                it = self.create_item(name)
                if it.advancement:
                    prog.append(name)
                else:
                    non_prog.append(name)
            keep_non_prog = max(0, total_locations - len(prog))
            pool = prog + non_prog[:keep_non_prog]
            # If still larger (e.g. Comet Pieces when not Comet Piece Hunt), trim surplus Comet Pieces
            while len(pool) > total_locations and self.options.goal != Goal.option_comet_piece_hunt and "Comet Piece" in pool:
                pool.remove("Comet Piece")

        # Fill remaining spots with filler & traps
        remaining = total_locations - (len(pool) + len(museum_prog_stickers))
        for _ in range(max(0, remaining)):
            pool.append(self.get_filler_item_name())

        self.multiworld.itempool += [self.create_item(name) for name in pool] + museum_prog_stickers

    def fill_slot_data(self) -> Dict[str, Any]:
        return {
            "goal": int(self.options.goal),
            "required_royal_stickers": int(self.options.required_royal_stickers),
            "required_comet_pieces": int(self.options.required_comet_pieces),
            "level_unlock_mode": int(self.options.level_unlock_mode),
            "toadsanity": int(self.options.toadsanity),
            "doorsanity": int(self.options.doorsanity),
            "puzzlesanity": int(self.options.puzzlesanity),
            "museumsanity": int(self.options.museumsanity),
            "blocksanity": int(self.options.blocksanity),
            "stickersanity": int(self.options.stickersanity),
            "coinsanity": int(self.options.coinsanity),
            "starting_coins": int(self.options.starting_coins),
            "death_link": int(self.options.death_link),
        }
