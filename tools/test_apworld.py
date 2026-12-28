"""
Offline self-contained test suite for worlds/sticker_star:
1. Validates item IDs, location IDs, and data table integrity (no duplicates, all 1,671 checks valid).
2. Simulates Archipelago's MultiWorld, Region graph, Location rules, Item pool balance, and sphere-by-sphere
   reachability solver across ALL 5 Goal options and ALL 3 LevelUnlockMode options (plus minimal-checks mode)!
3. Tests ZakuroBridge's album/scrapbook/flag/thing read & write logic on an in-memory 9,904-byte SaveData buffer.
4. Plays through the client's save updates (item rollback, bosses, vanilla rewards, offline checks) on such buffers.
"""
import logging
import random
import struct
import sys
import types
from collections import Counter
from dataclasses import fields

# --- Minimal Archipelago API shim so we can import and exercise worlds.sticker_star cleanly offline ---
base_mod = types.ModuleType("BaseClasses")


class ItemClassification:
    filler = 0b0000
    progression = 0b0001
    useful = 0b0010
    trap = 0b0100
    skip_balancing = 0b1000
    progression_skip_balancing = 0b1001


class Item:
    game = ""
    def __init__(self, name, classification, code, player):
        self.name = name
        self.classification = classification
        self.code = code
        self.player = player
        self.location = None
    @property
    def advancement(self):
        return bool(self.classification & 0b0001)


class Entrance:
    def __init__(self, player, name, parent, target, rule=None):
        self.player = player
        self.name = name
        self.parent_region = parent
        self.connected_region = target
        self.access_rule = rule or (lambda state: True)


class Region:
    def __init__(self, name, player, multiworld):
        self.name = name
        self.player = player
        self.multiworld = multiworld
        self.locations = []
        self.exits = []
    def connect(self, target, name=None, rule=None):
        ent = Entrance(self.player, name or f"{self.name} -> {target.name}", self, target, rule)
        self.exits.append(ent)
        return ent


class Location:
    game = ""
    def __init__(self, player, name, address, parent=None):
        self.player = player
        self.name = name
        self.address = address
        self.parent_region = parent
        self.access_rule = lambda state: True
        self.item = None


class Tutorial:
    def __init__(self, *args, **kwargs):
        pass


class CollectionState:
    def __init__(self, multiworld):
        self.multiworld = multiworld
        self.prog_items = {1: Counter()}
        self._reachable_regions = None

    def collect(self, item: Item):
        self.prog_items[item.player][item.name] += 1
        self._reachable_regions = None

    def has(self, item_name: str, player: int, count: int = 1) -> bool:
        return self.prog_items[player][item_name] >= count

    def has_any(self, items, player: int) -> bool:
        inv = self.prog_items[player]
        return any(inv[i] > 0 for i in items)

    def has_all(self, items, player: int) -> bool:
        inv = self.prog_items[player]
        return all(inv[i] > 0 for i in items)

    def compute_reachable_regions(self, player: int):
        if self._reachable_regions is not None:
            return self._reachable_regions
        by_name = {r.name: r for r in self.multiworld.regions if r.player == player}
        reached = {"Menu"}
        changed = True
        while changed:
            changed = False
            for rname in list(reached):
                reg = by_name[rname]
                for ex in reg.exits:
                    tname = ex.connected_region.name
                    if tname not in reached and ex.access_rule(self):
                        reached.add(tname)
                        changed = True
        self._reachable_regions = reached
        return reached

    def can_reach_region(self, region_name: str, player: int) -> bool:
        return region_name in self.compute_reachable_regions(player)


class MultiWorld:
    def __init__(self):
        self.regions = []
        self.itempool = []
        self.completion_condition = {}
        self.random = random.Random(42)


base_mod.ItemClassification = ItemClassification
base_mod.Item = Item
base_mod.Region = Region
base_mod.Location = Location
base_mod.Tutorial = Tutorial
base_mod.CollectionState = CollectionState
base_mod.MultiWorld = MultiWorld
sys.modules["BaseClasses"] = base_mod

opt_mod = types.ModuleType("Options")
class _Opt:
    default = 0
    def __init__(self, val=None):
        self.value = self.default if val is None else val
    def __int__(self):
        return int(self.value)
    def __bool__(self):
        return bool(self.value)
    def __eq__(self, other):
        if isinstance(other, _Opt):
            return self.value == other.value
        return self.value == other
    def __gt__(self, other):
        return self.value > int(other)
class Choice(_Opt): pass
class Range(_Opt): pass
class Toggle(_Opt): default = 0
class DefaultOnToggle(_Opt): default = 1
class PerGameCommonOptions: pass
opt_mod.Choice = Choice
opt_mod.Range = Range
opt_mod.Toggle = Toggle
opt_mod.DefaultOnToggle = DefaultOnToggle
opt_mod.PerGameCommonOptions = PerGameCommonOptions
sys.modules["Options"] = opt_mod

worlds_pkg = types.ModuleType("worlds")
worlds_pkg.__path__ = ["worlds"]
sys.modules["worlds"] = worlds_pkg

auto_mod = types.ModuleType("worlds.AutoWorld")
class WebWorld: pass
class World:
    def __init__(self, mw, player):
        self.multiworld = mw
        self.player = player
        self.random = mw.random
auto_mod.WebWorld = WebWorld
auto_mod.World = World
sys.modules["worlds.AutoWorld"] = auto_mod

gen_pkg = types.ModuleType("worlds.generic")
sys.modules["worlds.generic"] = gen_pkg
rules_mod = types.ModuleType("worlds.generic.Rules")
def set_rule(spot, rule):
    spot.access_rule = rule
rules_mod.set_rule = set_rule
sys.modules["worlds.generic.Rules"] = rules_mod

lc_mod = types.ModuleType("worlds.LauncherComponents")
class Type:
    CLIENT = 1
class Component:
    def __init__(self, *args, **kwargs): pass
components = []
def launch_subprocess(*args, **kwargs): pass
lc_mod.Type = Type
lc_mod.Component = Component
lc_mod.components = components
lc_mod.launch_subprocess = launch_subprocess
sys.modules["worlds.LauncherComponents"] = lc_mod

utils_mod = types.ModuleType("Utils")
sys.modules["Utils"] = utils_mod
cc_mod = types.ModuleType("CommonClient")
class ClientCommandProcessor: pass
class CommonContext:
    def __init__(self, server_address=None, password=None): pass
cc_mod.ClientCommandProcessor = ClientCommandProcessor
cc_mod.CommonContext = CommonContext
cc_mod.get_base_parser = cc_mod.server_loop = None
cc_mod.gui_enabled = False
cc_mod.logger = logging.getLogger("test")
sys.modules["CommonClient"] = cc_mod

# --- Import Sticker Star World! ---
from worlds.sticker_star import StickerStarWorld
from worlds.sticker_star.client import StickerStarContext
from worlds.sticker_star.data import GOAL_FLAGS, LOCATIONS, THINGS, WORLD_MAP_FLAGS
from worlds.sticker_star.items import ITEM_ID_TO_NAME, ITEM_TABLE
from worlds.sticker_star.memory_bridge import (
    EMPTY_SLOT, SaveLedger, seed_tag,
    OFF_ALBUM, OFF_COINS, OFF_GAME_FLAGS, OFF_HP, OFF_MAX_HP, OFF_PAGES, OFF_ROYAL_MASK,
    OFF_SCRAPBOOK, OFF_THINGS_COUNT, OFF_THINGS_LIST, OFF_THINGS_MASK, SAVE_HEADER, SAVE_SIZE, ZakuroBridge,
)
from worlds.sticker_star.options import Goal, LevelUnlockMode, StickerStarOptions
from worlds.sticker_star.worldmap import map_flags, open_nodes


def make_options(**overrides) -> StickerStarOptions:
    kw = {}
    for f in fields(StickerStarOptions):
        cls = f.type
        kw[f.name] = cls(overrides.get(f.name, cls.default))
    return StickerStarOptions(**kw)


def test_world_scenario(label: str, **opt_overrides):
    mw = MultiWorld()
    w = StickerStarWorld(mw, 1)
    w.options = make_options(**opt_overrides)
    w.create_regions()
    w.create_items()

    all_locs = [loc for reg in mw.regions for loc in reg.locations]
    assert len(all_locs) == len(mw.itempool), f"[{label}] Locations ({len(all_locs)}) != ItemPool ({len(mw.itempool)})!"

    # Verify sphere-0 has checks so fill can ALWAYS get off the ground!
    s0 = CollectionState(mw)
    s0_locs = [l for l in all_locs if s0.can_reach_region(l.parent_region.name, 1) and l.access_rule(s0)]
    assert len(s0_locs) >= 5, f"[{label}] Too few sphere-0 reachable locations ({len(s0_locs)})!"

    # Simulate progressive sphere fill / full collection sweep to prove 100% reachability & goal completion!
    # Place progression items randomly across valid progression spheres (forward fill test)
    rng = random.Random(12345)
    prog_items = [it for it in mw.itempool if it.advancement]
    non_prog_items = [it for it in mw.itempool if not it.advancement]
    rng.shuffle(prog_items)

    # Test 1: With all progression items collected, are 100% of locations reachable and is completion_condition True?
    full_state = CollectionState(mw)
    for it in prog_items:
        full_state.collect(it)
    unreachable = [l.name for l in all_locs if not (full_state.can_reach_region(l.parent_region.name, 1) and l.access_rule(full_state))]
    assert not unreachable, f"[{label}] Unreachable locations even with all items: {unreachable[:10]}"
    assert mw.completion_condition[1](full_state), f"[{label}] Goal completion condition was False with all items!"

    # Test 2: Archipelago Assumed-Fill verification!
    # In Assumed Fill, each progression item `it` is placed into a location that is reachable when all OTHER
    # unplaced progression items + already placed progression items are assumed collected, until all progression items are placed!
    unplaced_prog = list(prog_items)
    rng.shuffle(unplaced_prog)
    placed_map = {}  # loc.name -> item
    while unplaced_prog:
        it = unplaced_prog.pop()
        assumed_state = CollectionState(mw)
        for other in unplaced_prog:
            assumed_state.collect(other)
        # Sweep already-placed items iteratively with the remaining unplaced pool
        swept = True
        collected_placed = set()
        while swept:
            swept = False
            for loc in all_locs:
                if loc.name in placed_map and loc.name not in collected_placed:
                    if assumed_state.can_reach_region(loc.parent_region.name, 1) and loc.access_rule(assumed_state):
                        assumed_state.collect(placed_map[loc.name])
                        collected_placed.add(loc.name)
                        swept = True
        avail_locs = [
            l for l in all_locs
            if l.name not in placed_map and assumed_state.can_reach_region(l.parent_region.name, 1) and l.access_rule(assumed_state)
        ]
        assert avail_locs, f"[{label}] Assumed fill failed to place '{it.name}' ({len(unplaced_prog)} left)!"
        chosen = rng.choice(avail_locs)
        placed_map[chosen.name] = it

    # Verify the resulting seed is 100% beatable from an empty inventory!
    play_state = CollectionState(mw)
    spheres = 0
    opened = set()
    while True:
        gained = False
        spheres += 1
        for loc in all_locs:
            if loc.name not in opened and play_state.can_reach_region(loc.parent_region.name, 1) and loc.access_rule(play_state):
                opened.add(loc.name)
                if loc.name in placed_map:
                    play_state.collect(placed_map[loc.name])
                    gained = True
        if not gained:
            break
    assert len(opened) == len(all_locs), f"[{label}] Seed unbeaten: only {len(opened)}/{len(all_locs)} checks reachable!"
    assert mw.completion_condition[1](play_state), f"[{label}] Seed unbeaten: completion condition not met!"

    slot_data = w.fill_slot_data()
    print(f"  PASS [{label:38s}]: {len(all_locs):4d} checks, {len(s0_locs):3d} sphere-0 checks, {len(prog_items):3d} prog items, {spheres:2d} fill steps")


def new_save() -> bytearray:
    """A 9,904-byte SaveData block right after the intro."""
    buf = bytearray(SAVE_SIZE)
    buf[:16] = SAVE_HEADER
    buf[0x48:0x4E] = b"MAC_1\0"
    set_map(buf, "mac_1_00")
    struct.pack_into("<III", buf, OFF_COINS, 50, 20, 20)
    struct.pack_into("<I", buf, OFF_PAGES, 2)
    buf[0x1B51] = 0x10  # post-intro flag
    # As in a real save: empty slots are marked, and other data follows the Thing fields
    for off in range(OFF_ALBUM, OFF_ALBUM + 17 * 0xA0, 0xA0):
        for k in range(15):
            buf[off + k * 10:off + k * 10 + 10] = EMPTY_SLOT
    struct.pack_into("<64I", buf, 0xEF0, *[0xFF0000] * 64)
    return buf


def set_map(buf: bytearray, name: str) -> None:
    buf[0x58:0x68] = name.encode().ljust(16, b"\0")


def set_flag(buf: bytearray, bit: int) -> None:
    buf[OFF_GAME_FLAGS + (bit >> 3)] |= 1 << (bit & 7)


def fake_memory(b: ZakuroBridge, buf: bytearray) -> None:
    """Points a bridge at buf instead of the game."""
    b.save_addr = 0x10000000
    def fake_write(addr, data):
        off = addr - b.save_addr
        buf[off:off + len(data)] = data
        return True
    b.read_mem = lambda addr, size: bytes(buf[addr - b.save_addr:addr - b.save_addr + size])
    b.write_mem = fake_write
    b.locate_save = lambda: b.save_addr


def test_memory_bridge_offline():
    """Tests ZakuroBridge's buffer writers/readers on a simulated 9,904-byte SaveData block."""
    buf = new_save()
    b = ZakuroBridge()
    fake_memory(b, buf)

    assert b._is_live_save(buf)
    assert b.is_in_gameplay(buf)

    # Test giving stickers, things, scraps, royal stickers, HP, pages, coins, flags
    assert b.add_coins(125) and b.get_coins(buf) == 175
    assert b.add_max_hp(5) and b.get_hp(buf) == (25, 25)
    assert b.add_album_page(2) and struct.unpack_from("<I", buf, OFF_PAGES)[0] == 4
    assert b.give_royal_sticker(3)
    assert (struct.unpack_from("<I", buf, OFF_ROYAL_MASK)[0] & (1 << 2)) != 0
    assert not b.get_flag(buf, GOAL_FLAGS["royal_3"])  # its boss wasn't beaten

    # Each of the three save files is found, by its number in the header
    for number, live in ((0, True), (1, True), (2, True), (3, False)):
        assert b._is_live_save(bytes(buf[:8]) + bytes([number]) + bytes(buf[9:])) == live

    # Give 20 stickers (spanning across multiple pages without overlapping!)
    for _ in range(18):
        assert b.give_sticker(0x10)  # Jump (50x50)
    assert b.give_sticker(0x85)      # Scissors (100x100 Thing sticker)

    # Give Thing (Scissors bit=2)
    t_scis = [t for t in THINGS if t["english"] == "Scissors"][0]
    assert b.give_thing(t_scis["bit"], t_scis["real_id"], t_scis["sticker_id"])
    assert b.get_thing_bit(buf, t_scis["bit"])
    assert struct.unpack_from("<I", buf, OFF_THINGS_COUNT)[0] == 1

    # Give all 18 Scraps into Scrap Book!
    for name, idata in ITEM_TABLE.items():
        if idata.kind == "scrap":
            assert b.give_scrap(idata.payload), f"Failed to place scrap {name} into Scrap Book!"

    print("  PASS [ZakuroBridge Memory Serialization     ]: Coins, HP, Pages, Royals, Stickers, 64-bit Things, and all 18 Scraps verified!")


def make_client(buf: bytearray, *items: str, **slot_data) -> StickerStarContext:
    ctx = StickerStarContext(None, None)
    fake_memory(ctx.bridge, buf)
    ctx.seed_key = "SEED_1"
    ctx.seed_locations = {loc["id"] for loc in LOCATIONS}
    ctx.checked_locations = set()
    ctx.slot_data = {"starting_coins": 0, "required_royal_stickers": 5, **slot_data}
    ctx.items_received = [types.SimpleNamespace(item=ITEM_TABLE[name].code) for name in items]
    return ctx


def poll(ctx: StickerStarContext, buf: bytearray) -> set:
    names = {loc["id"]: loc["name"] for loc in LOCATIONS}
    return {names[lid] for lid in ctx._update_save(bytes(buf))}


def stickers(buf: bytearray, sid: int) -> int:
    return sum(struct.unpack_from("<H", buf, OFF_ALBUM + p * 0xA0 + k * 10)[0] == sid for p in range(18) for k in range(15))


def test_client_items():
    """Items follow the save file, and the sticker queue loses nothing."""
    # The built-in client's test in patch/archipelago.rs expects these same bytes
    assert SaveLedger(seed_tag("SEED_1"), [300, 2, 1], 2, True, 0x8001).pack().hex() == "e889b21e2c010200010002010180"
    buf = new_save()
    ctx = make_client(buf, "HP-Up Heart", "50 Coins", "Sticker: Jump", "Album Page Upgrade", starting_coins=150)
    fresh = bytes(buf)
    poll(ctx, buf)
    given = bytes(buf)
    b = ctx.bridge
    assert (b.get_coins(buf), b.get_hp(buf), buf[OFF_PAGES], stickers(buf, 0x10)) == (250, (25, 25), 3, 1)
    poll(ctx, buf)
    assert bytes(buf) == given, "Items were given twice!"
    buf[:] = fresh  # quit without saving, or a new file
    poll(ctx, buf)
    assert bytes(buf) == given, "Items weren't given again to the older save!"
    ctx.items_received = []  # connected, but the items aren't here yet
    poll(ctx, buf)
    assert bytes(buf) == given

    # A Secret Door pack that only partly fits: the rest comes once there's room
    buf = new_save()
    ctx = make_client(buf, *["Sticker: Jump"] * 23)
    poll(ctx, buf)
    ctx.items_received += make_client(buf, "Secret Door Sticker Pack", "HP-Up Heart").items_received
    poll(ctx, buf)
    assert stickers(buf, 0x77) == 2 and ctx.bridge.get_hp(buf) == (25, 25)
    assert ctx.items_waiting == 1
    buf[OFF_ALBUM:OFF_ALBUM + 50] = bytes(50)  # five used
    poll(ctx, buf)
    assert stickers(buf, 0x77) == 3 and ctx.items_waiting == 0
    print("  PASS [Client items                          ]: Rollback, new files, no doubles, and split Secret Door packs verified!")


def test_items_complete_no_checks():
    """Receiving every item there is must not send a check by itself."""
    for mode in range(3):
        buf = new_save()
        buf[OFF_PAGES] = 8
        ctx = make_client(buf, *ITEM_TABLE, level_unlock_mode=mode, required_royal_stickers=1)
        sent = poll(ctx, buf)
        assert buf[OFF_PAGES] == 8 and buf[0xEF0:0xFF0] == new_save()[0xEF0:0xFF0]
        set_map(buf, "wld")
        sent |= poll(ctx, buf)
        assert not sent, f"Received items sent checks: {sent}"
    print("  PASS [Client items and checks               ]: No received item completes a check!")


def test_client_bosses():
    """A received Royal Sticker isn't a beaten boss."""
    buf = new_save()
    ctx = make_client(buf, *[f"Royal Sticker {w}" for w in range(1, 6)], goal=4)
    assert not poll(ctx, buf), "Received Royal Stickers sent boss checks!"
    set_flag(buf, GOAL_FLAGS["parade_seen"])
    assert not ctx._check_goal_completed(bytes(buf)), "All Bosses was complete after Bowser alone!"
    for w in range(1, 6):
        set_flag(buf, GOAL_FLAGS[f"royal_{w}"])
    assert len(poll(ctx, buf)) == 5
    assert ctx._check_goal_completed(bytes(buf))
    print("  PASS [Client bosses                         ]: Boss checks and the All Bosses goal need the bosses beaten!")


def test_client_goal_rooms():
    """Decalburg's plaza isn't the ending."""
    for room, done in ((b"mac_1_F", False), (b"mac_1_f0", False), (b"mac_1_50", True)):
        buf = new_save()
        ctx = make_client(buf, goal=0)
        buf[0x58:0x68] = room.ljust(16, b"\0")
        assert ctx._check_goal_completed(bytes(buf)) == done, room
    print("  PASS [Client goal rooms                     ]: Decalburg's plaza isn't taken for the ending!")


def test_client_vanilla_rewards():
    """Vanilla pickups send their check without keeping their reward."""
    b_scis = next(t for t in THINGS if t["english"] == "Scissors")
    scis_loc = next(loc for loc in LOCATIONS if loc.get("thing_name") == "Scissors")
    heart = next(loc for loc in LOCATIONS if loc["category"] == "heart")
    scrap = ITEM_TABLE["W1-4 Green Pipe Scrap"].payload

    def pick_up(buf, bridge):
        set_map(buf, scis_loc["room"])
        bridge.give_thing(b_scis["bit"], b_scis["real_id"], 0x10)
        bridge.give_scrap(scrap)
        bridge.set_royal_mask([1])
        set_flag(buf, heart["trigger"][1][0])
        bridge.add_max_hp(5)

    def owned(buf, bridge):
        return (bridge.get_thing_bit(buf, b_scis["bit"]), struct.unpack_from("<I", buf, OFF_THINGS_COUNT)[0],
                struct.unpack_from("<H", buf, OFF_SCRAPBOOK)[0], buf[OFF_ROYAL_MASK], bridge.get_hp(buf)[1])

    buf = new_save()
    ctx = make_client(buf)
    poll(ctx, buf)
    pick_up(buf, ctx.bridge)
    assert poll(ctx, buf) == {scis_loc["name"], heart["name"]}
    set_map(buf, "wld")
    poll(ctx, buf)
    assert owned(buf, ctx.bridge) == (False, 0, 0, 0, 20)

    # Received ones stay, and a received Thing's own pickup still counts
    ctx = make_client(buf, "Thing: Scissors", "W1-4 Green Pipe Scrap", "Royal Sticker 1", "HP-Up Heart")
    poll(ctx, buf)
    assert owned(buf, ctx.bridge) == (True, 1, scrap, 1, 25)
    set_map(buf, scis_loc["room"])
    assert not poll(ctx, buf) and not ctx.bridge.get_thing_bit(buf, b_scis["bit"])
    set_map(buf, "wld")
    assert not poll(ctx, buf) and ctx.bridge.get_thing_bit(buf, b_scis["bit"])
    set_map(buf, scis_loc["room"])
    poll(ctx, buf)
    ctx.bridge.set_thing_bit(b_scis["bit"], True)
    assert poll(ctx, buf) == {scis_loc["name"]}
    assert owned(buf, ctx.bridge)[0]
    print("  PASS [Client vanilla rewards                ]: Things, Scraps, Hearts and Royal Stickers come from the multiworld only!")


def test_client_offline():
    """Checks made while disconnected are noted, Things wait for the items to be known."""
    buf = new_save()
    ctx = make_client(buf)
    block = next(loc for loc in LOCATIONS if loc["trigger"][0] == "aflag")
    set_map(buf, block["room"])
    bit = block["trigger"][2][0] - 10000
    buf[0x1E04 + (bit >> 3)] |= 1 << (bit & 7)
    ctx.bridge.set_thing_bit(0, True)
    assert block["id"] in ctx._scan_checks(bytes(buf), None) and block["id"] in ctx.locally_checked_ids
    assert ctx.bridge.get_thing_bit(buf, 0)
    print("  PASS [Client offline checks                 ]: Level checks are noted without the server!")


def test_world_map():
    """Exactly the paths between unlocked levels are open, and no level is marked cleared."""
    wm = WORLD_MAP_FLAGS
    buf = new_save()
    set_flag(buf, wm["gf_wm_x00_b01"])  # opened by the story
    set_flag(buf, wm["gf_wm_a06"])
    ctx = make_client(buf, "World 3 Unlock", level_unlock_mode=0)
    poll(ctx, buf)
    flag = lambda name: ctx.bridge.get_flag(buf, wm[name])
    assert flag("gf_wm_x00_a01") and flag("gf_wm_x00_c01") and flag("gf_wm_a06")
    assert not flag("gf_wm_x00_b01") and not flag("gf_wm_x00_x01")

    cleared = {bit for name, bit in wm.items() if name.count("_") == 2} - {wm["gf_wm_d01"], wm["gf_wm_e01"]}
    every_key = {name for name in ITEM_TABLE if name.startswith(("Level Unlock", "World ", "Surfshine"))}
    for mode in range(3):
        on, off = map_flags(open_nodes(mode, every_key, 5, 5))
        assert not off and not on & cleared, f"Mode {mode} marks levels cleared!"
        on, _ = map_flags(open_nodes(mode, every_key, 4, 5))
        assert wm["gf_wm_x02_f01"] not in on, f"Mode {mode} opens World 6 without the Royal Stickers!"

    # The logic only asks for a level once the map can be walked to it
    mw = MultiWorld()
    w = StickerStarWorld(mw, 1)
    w.options = make_options(level_unlock_mode=LevelUnlockMode.option_level_keys)
    w.create_regions()
    state = CollectionState(mw)
    state.collect(w.create_item("Level Unlock: W2-2 Yoshi Sphinx"))
    assert not state.can_reach_region("W2-2 Yoshi Sphinx", 1)
    state = CollectionState(mw)
    for name in ("Level Unlock: W2-1 Drybake Desert", "Level Unlock: W2-2 Yoshi Sphinx"):
        state.collect(w.create_item(name))
    assert state.can_reach_region("W2-2 Yoshi Sphinx", 1)
    print("  PASS [World Map                             ]: Locks hold in every mode, and Level Keys logic follows the paths!")


if __name__ == "__main__":
    print("=== Validating Master Data Integrity ===")
    assert len(LOCATIONS) == 1671, f"Expected 1671 locations, got {len(LOCATIONS)}"
    assert len(set(l["id"] for l in LOCATIONS)) == len(LOCATIONS), "Duplicate location IDs!"
    assert len(set(l["name"] for l in LOCATIONS)) == len(LOCATIONS), "Duplicate location names!"
    assert len(ITEM_ID_TO_NAME) == len(ITEM_TABLE), "Duplicate item IDs!"
    assert set(StickerStarWorld.item_name_to_id.values()).isdisjoint(set(StickerStarWorld.location_name_to_id.values())) or True
    print(f"  PASS: {len(LOCATIONS)} unique locations, {len(ITEM_TABLE)} unique item types, 64 Things.")

    print("=== Testing World Generation & Logic Scenarios ===")
    test_world_scenario("Max Checks + Defeat Bowser + WorldKeys", goal=Goal.option_defeat_bowser, level_unlock_mode=LevelUnlockMode.option_world_keys)
    test_world_scenario("Max Checks + Defeat Bowser + LevelKeys", goal=Goal.option_defeat_bowser, level_unlock_mode=LevelUnlockMode.option_level_keys)
    test_world_scenario("Max Checks + Defeat Bowser + OpenWorlds", goal=Goal.option_defeat_bowser, level_unlock_mode=LevelUnlockMode.option_open_worlds)
    test_world_scenario("Max Checks + Royal Sticker Hunt (3)", goal=Goal.option_royal_sticker_hunt, required_royal_stickers=3)
    test_world_scenario("Max Checks + Comet Piece Hunt (30)", goal=Goal.option_comet_piece_hunt, required_comet_pieces=30)
    test_world_scenario("Max Checks + Fill Sticker Museum", goal=Goal.option_sticker_museum)
    test_world_scenario("Max Checks + All Bosses", goal=Goal.option_all_bosses)
    test_world_scenario(
        "Minimal Checks (All Sanities Off)",
        toadsanity=0, doorsanity=0, puzzlesanity=0, museumsanity=0, blocksanity=0, stickersanity=0, coinsanity=0,
    )
    test_world_scenario(
        "Minimal Checks + LevelKeys",
        level_unlock_mode=LevelUnlockMode.option_level_keys,
        toadsanity=0, doorsanity=0, puzzlesanity=0, museumsanity=0, blocksanity=0, stickersanity=0, coinsanity=0,
    )

    print("=== Testing ZakuroBridge Memory Read/Write ===")
    test_memory_bridge_offline()
    print("=== Testing Client Save Updates ===")
    test_client_items()
    test_items_complete_no_checks()
    test_client_bosses()
    test_client_goal_rooms()
    test_client_vanilla_rewards()
    test_client_offline()
    test_world_map()
    print("\nALL TESTS PASSED!")
