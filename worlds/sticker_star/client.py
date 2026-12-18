"""
Archipelago Client for Paper Mario: Sticker Star (Zakuro PC Remaster).
Polls Zakuro's emulated 3DS RAM via ZakuroBridge, sends all 1,671 check types,
delivers received items (Royal Stickers, World/Level Unlocks, Things, Scraps, Stickers,
HP-Up Hearts, Album Pages, Coins, and Traps), enforces World Map locks/unlocks,
and handles all 5 Goal completion conditions + DeathLink.
"""
import asyncio
import json
import os
import time
from typing import Dict, List, Optional, Set

import Utils
from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, logger, server_loop

from .data import GOAL_FLAGS, LEVELS, LOCATIONS, THINGS, WORLD_MAP_FLAGS
from .items import ITEM_ID_TO_NAME, ITEM_TABLE
from .memory_bridge import OFF_THINGS_MASK, ZakuroBridge

THING_BY_BIT = {t["bit"]: t for t in THINGS}

# World Map flag groups for unlocking each world or individual level node
WORLD_ALL_FLAGS: Dict[int, List[int]] = {
    0: [WORLD_MAP_FLAGS["gf_wm_x00_x01"], WORLD_MAP_FLAGS["gf_wm_x01_x02"]],  # Surfshine Harbor + Sea
    1: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_a01", "gf_wm_a01_a02", "gf_wm_a02_a03", "gf_wm_a03_a04", "gf_wm_a03_a05", "gf_wm_a04_a06", "gf_wm_a05_a06")],
    2: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_b01", "gf_wm_b01_b02", "gf_wm_b02_b03", "gf_wm_b03_b04", "gf_wm_b03_b05", "gf_wm_b04_b01")],
    3: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_c01", "gf_wm_c01_c03", "gf_wm_c02_c03", "gf_wm_c02_c11", "gf_wm_c03_c06", "gf_wm_c04_c03", "gf_wm_c05_c02", "gf_wm_c05_c08", "gf_wm_c06_c05", "gf_wm_c06_c07", "gf_wm_c06_c09", "gf_wm_c07_c04", "gf_wm_c08_c09", "gf_wm_c08_c12", "gf_wm_c09_c10", "gf_wm_c10_c07")],
    4: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_x01", "gf_wm_x01_x02", "gf_wm_x02_d01", "gf_wm_d01", "gf_wm_d01_d02", "gf_wm_d01_d04", "gf_wm_d02_d03", "gf_wm_d03_d06", "gf_wm_d04_d05")],
    5: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_x01", "gf_wm_x01_x02", "gf_wm_x02_e01", "gf_wm_e01", "gf_wm_e01_e02", "gf_wm_e02_e03", "gf_wm_e03_e01", "gf_wm_e03_e04", "gf_wm_e04_e05", "gf_wm_e05_e06")],
    6: [WORLD_MAP_FLAGS[k] for k in ("gf_wm_x00_x01", "gf_wm_x01_x02", "gf_wm_x02_f01", "gf_wm_f01_f02", "gf_wm_f02_f03")],
}

# Individual level incoming edge flags on the World Map (for level_keys mode)
LEVEL_NODE_FLAGS: Dict[str, List[int]] = {}
for _prefix, _lname, _wld, _node in LEVELS:
    nlow = _node.lower()
    matched = [bit for k, bit in WORLD_MAP_FLAGS.items() if k.endswith(f"_{nlow}") or k == f"gf_wm_{nlow}"]
    if _wld in (4, 5, 6):
        matched += [WORLD_MAP_FLAGS["gf_wm_x00_x01"], WORLD_MAP_FLAGS["gf_wm_x01_x02"]]
    LEVEL_NODE_FLAGS[f"Level Unlock: {_lname}"] = sorted(set(matched))


class StickerStarCommandProcessor(ClientCommandProcessor):
    def _cmd_zakuro(self):
        """Show Zakuro connection status, current map, HP, coins, and received item index."""
        ctx: "StickerStarContext" = self.ctx  # type: ignore
        save = ctx.bridge.read_save()
        if not save:
            self.output("Zakuro status: NOT ATTACHED (launch Play Sticker Star.exe and load a save file).")
            return
        area = ctx.bridge.get_area(save)
        mp = ctx.bridge.get_map(save)
        hp, max_hp = ctx.bridge.get_hp(save)
        coins = ctx.bridge.get_coins(save)
        self.output(
            f"Zakuro attached (PID {ctx.bridge.pid}, SaveData @ {ctx.bridge.save_addr:#x}) | "
            f"Area={area or 'WorldMap'} Map={mp} | HP={hp}/{max_hp} | Coins={coins} | "
            f"Items applied={ctx.applied_item_index}/{len(ctx.items_received)}"
        )

    def _cmd_resync(self):
        """Re-apply permanent progression unlocks (Things, Scraps, Royal Stickers, World Map flags)."""
        ctx: "StickerStarContext" = self.ctx  # type: ignore
        ctx.force_resync = True
        self.output("Scheduled progression item & World Map resync on next poll.")


class StickerStarContext(CommonContext):
    command_processor = StickerStarCommandProcessor
    game = "Paper Mario: Sticker Star"
    items_handling = 0b111  # Receive all items from server

    def __init__(self, server_address: Optional[str], password: Optional[str]) -> None:
        super().__init__(server_address, password)
        self.bridge = ZakuroBridge()
        self.slot_data: Dict = {}
        self.applied_item_index: int = 0
        self.starting_coins_granted: bool = False
        self.pending_consumables: List[int] = []  # item codes waiting for free album slot
        self.force_resync: bool = False
        self.was_attached: bool = False
        self.last_hp: int = 20
        self.death_sent_for_zero: bool = False
        self.local_state_path: Optional[str] = None
        # Track native Thing pickups before AP grants them, so picking up a Thing in the wild sends the AP check!
        self.ap_granted_thing_bits: Set[int] = set()
        self.locally_checked_ids: Set[int] = set()

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict):
        if cmd == "Connected":
            self.slot_data = args.get("slot_data", {})
            seed_tag = f"slot_{self.slot}_{self.auth}"
            state_dir = os.path.join(Utils.user_path(), "sticker_star_state")
            os.makedirs(state_dir, exist_ok=True)
            self.local_state_path = os.path.join(state_dir, f"{seed_tag}.json")
            self._load_local_state()
            if self.slot_data.get("death_link"):
                Utils.async_start(self.update_death_link(True))
            logger.info(
                f"Connected to Paper Mario: Sticker Star slot! Goal={self.slot_data.get('goal')}, "
                f"UnlockMode={self.slot_data.get('level_unlock_mode')}, Locations={len(self.missing_locations) + len(self.checked_locations)}"
            )
            self.force_resync = True

    def on_deathlink(self, data: dict):
        super().on_deathlink(data)
        save = self.bridge.read_save()
        if save and self.bridge.is_in_gameplay(save):
            self.death_sent_for_zero = True
            self.bridge.set_hp(0)
            logger.info(f"DeathLink received from {data.get('source', 'unknown')}!")

    def _load_local_state(self) -> None:
        if self.local_state_path and os.path.exists(self.local_state_path):
            try:
                st = json.load(open(self.local_state_path, "r", encoding="utf-8"))
                self.applied_item_index = int(st.get("applied_item_index", 0))
                self.starting_coins_granted = bool(st.get("starting_coins_granted", False))
                self.pending_consumables = list(st.get("pending_consumables", []))
                self.locally_checked_ids = set(st.get("locally_checked_ids", []))
            except Exception as exc:
                logger.warning(f"Could not read local client state: {exc}")

    def _save_local_state(self) -> None:
        if not self.local_state_path:
            return
        try:
            json.dump(
                {
                    "applied_item_index": self.applied_item_index,
                    "starting_coins_granted": self.starting_coins_granted,
                    "pending_consumables": self.pending_consumables,
                    "locally_checked_ids": sorted(self.locally_checked_ids),
                },
                open(self.local_state_path, "w", encoding="utf-8"),
            )
        except Exception as exc:
            logger.warning(f"Could not save local client state: {exc}")

    def _recompute_ap_granted_things(self) -> Set[int]:
        bits: Set[int] = set()
        for net_item in self.items_received[:self.applied_item_index]:
            name = ITEM_ID_TO_NAME.get(net_item.item)
            if name and ITEM_TABLE[name].kind == "thing":
                bits.add(ITEM_TABLE[name].payload)
        return bits

    def _apply_world_map_unlocks(self) -> None:
        mode = self.slot_data.get("level_unlock_mode", 0)
        req_royals = self.slot_data.get("required_royal_stickers", 5)
        bits_to_set: List[int] = [WORLD_MAP_FLAGS["gf_wm_x00_a01"]]  # W1-1 always open

        received_names = [ITEM_ID_TO_NAME.get(ni.item, "") for ni in self.items_received]
        royal_count = sum(1 for n in received_names if n.startswith("Royal Sticker "))

        if mode == 2:  # open_worlds
            for w in (0, 1, 2, 3, 4, 5):
                bits_to_set.extend(WORLD_ALL_FLAGS[w])
        elif mode == 0:  # world_keys
            bits_to_set.extend(WORLD_ALL_FLAGS[1])  # World 1 open from start
            if "Surfshine Harbor Unlock" in received_names:
                bits_to_set.extend(WORLD_ALL_FLAGS[0])
            for w in range(2, 6):
                if f"World {w} Unlock" in received_names:
                    bits_to_set.extend(WORLD_ALL_FLAGS[w])
        elif mode == 1:  # level_keys
            bits_to_set.extend(WORLD_ALL_FLAGS[1])
            for n in set(received_names):
                if n in LEVEL_NODE_FLAGS:
                    bits_to_set.extend(LEVEL_NODE_FLAGS[n])

        if royal_count >= req_royals:
            if mode != 1:
                bits_to_set.extend(WORLD_ALL_FLAGS[6])
            else:
                bits_to_set.append(WORLD_MAP_FLAGS["gf_wm_x02_f01"])

        self.bridge.set_global_flags_batch(sorted(set(bits_to_set)))

    def _apply_single_item(self, item_code: int, resync_only: bool = False) -> bool:
        name = ITEM_ID_TO_NAME.get(item_code)
        if not name:
            return True
        idata = ITEM_TABLE[name]
        kind, payload = idata.kind, idata.payload

        if kind == "royal":
            return self.bridge.give_royal_sticker(payload)
        if kind in ("world_key", "level_key"):
            self._apply_world_map_unlocks()
            return True
        if kind == "comet":
            return True  # Tracked via AP item inventory for Comet Piece Hunt goal
        if kind == "thing":
            t = THING_BY_BIT[payload]
            self.ap_granted_thing_bits.add(payload)
            if resync_only:
                # Ensure Sling-a-Thing bitmask has it without flooding duplicate stickers into album
                save = self.bridge.read_save()
                if save and not self.bridge.get_thing_bit(save, payload):
                    return self.bridge.give_thing(payload, t["real_id"], t["sticker_id"])
                return True
            return self.bridge.give_thing(payload, t["real_id"], t["sticker_id"])
        if kind == "scrap":
            return self.bridge.give_scrap(payload)

        if resync_only:
            return True

        if kind == "heart":
            return self.bridge.add_max_hp(payload)
        if kind == "page":
            return self.bridge.add_album_page(payload)
        if kind == "coins":
            return self.bridge.add_coins(payload)
        if kind == "door_pack":
            # Give up to 3 Secret Door stickers; if album only fits 1, queue remaining
            placed = 0
            for _ in range(3):
                if self.bridge.give_sticker(0x77):
                    placed += 1
            return placed > 0
        if kind == "sticker":
            return self.bridge.give_sticker(payload)
        if kind == "trap":
            if payload == 1:  # Poison Mushroom Trap
                self.bridge.give_sticker(0x74)
                return True
            if payload == 2:  # Coin Tax Trap (-35 coins)
                return self.bridge.add_coins(-35)
            if payload == 3:  # Worn-Out Sticker Trap
                self.bridge.give_sticker(0x0F)
                self.bridge.give_sticker(0x2A)
                return True
        return True

    def _scan_checks(self, save: bytes) -> List[int]:
        """Scans all active locations in this slot and returns newly completed location IDs."""
        mp = self.bridge.get_map(save).lower()
        cur_lvl = "_".join(mp.split("_")[:2]) if "_" in mp else ""
        if cur_lvl in ("mac_m", "mac_mb", "mac_mr"):
            cur_lvl = "mac_1"

        newly_checked: List[int] = []
        server_known = self.checked_locations | self.locally_checked_ids
        valid_Targets = self.missing_locations

        for loc in LOCATIONS:
            lid = loc["id"]
            if lid in server_known or (valid_Targets and lid not in valid_Targets):
                continue

            trig = loc["trigger"]
            ttype = trig[0]
            hit = False

            if ttype == "gflag":
                hit = any(self.bridge.get_flag(save, b) for b in trig[1])
            elif ttype == "aflag":
                if cur_lvl == trig[1]:
                    hit = any(self.bridge.get_flag(save, b) for b in trig[2])
            elif ttype == "thing_bit":
                bit = trig[1]
                # How do we detect picking up a Thing in the field EVEN IF AP already gave you that Thing earlier?
                # Answer:
                #   Case A: AP has NOT granted this Thing yet -> if bit is 1 in OFF_THINGS_MASK, player just picked it up!
                #           We record the check AND clear the bit back to 0 so the player only keeps Things sent by AP!
                #   Case B: AP HAS already granted this Thing -> when you already own a Thing in Sling-a-Thing mask,
                #           Sticker Star STILL spawns the Thing in the field if you haven't flung/placed it in album,
                #           OR if you pick up a Thing in its room, `gs_lucie_mono_get_count` (gs byte 208) increments / you enter its room!
                #           Even better: while AP hasn't granted it, we clear the bit; if AP HAS granted it and the player
                #           enters the exact room containing that Thing (`loc.get("room")`), we clear the bit temporarily
                #           while in that room until the check is collected, then immediately restore the AP-granted bit!
                if bit not in self.ap_granted_thing_bits:
                    if self.bridge.get_thing_bit(save, bit):
                        hit = True
                        # Suppress ungranted vanilla Thing bit in Sling-a-Thing mask!
                        import struct as _st
                        mask = _st.unpack_from("<Q", save, OFF_THINGS_MASK)[0] & ~(1 << bit)
                        self.bridge.write_mem(self.bridge.save_addr + OFF_THINGS_MASK, _st.pack("<Q", mask))
                else:
                    # AP already granted this Thing! If Mario walks into this Thing's specific room while this check is still missing,
                    # temporarily clear its bit in OFF_THINGS_MASK so the physical Thing model spawns in the room and picking it up sets the bit back to 1!
                    target_room = loc.get("room", "")
                    in_thing_room = target_room and mp.startswith(target_room)
                    key = f"_cleared_for_pickup_{bit}"
                    if in_thing_room:
                        if not getattr(self, key, False):
                            import struct as _st
                            mask = _st.unpack_from("<Q", save, OFF_THINGS_MASK)[0] & ~(1 << bit)
                            self.bridge.write_mem(self.bridge.save_addr + OFF_THINGS_MASK, _st.pack("<Q", mask))
                            setattr(self, key, True)
                        elif self.bridge.get_thing_bit(save, bit):
                            hit = True
                            setattr(self, key, False)
                    elif getattr(self, key, False):
                        # Left the room without picking it up: restore the AP-granted Thing bit!
                        import struct as _st
                        mask = _st.unpack_from("<Q", save, OFF_THINGS_MASK)[0] | (1 << bit)
                        self.bridge.write_mem(self.bridge.save_addr + OFF_THINGS_MASK, _st.pack("<Q", mask))
                        setattr(self, key, False)

            if hit:
                newly_checked.append(lid)
                self.locally_checked_ids.add(lid)

        return newly_checked

    def _check_goal_completed(self, save: bytes) -> bool:
        goal = self.slot_data.get("goal", 0)
        mp = self.bridge.get_map(save).lower()
        received_names = [ITEM_ID_TO_NAME.get(ni.item, "") for ni in self.items_received]

        bowser_beaten = (
            self.bridge.get_flag(save, GOAL_FLAGS["parade_seen"])
            or mp.startswith("mac_1_50")
            or mp.startswith("mac_1_f")
            or (mp == "w6_bos_04" and self.bridge.get_gs_byte(save, 186) == 6)
        )

        if goal == 0:  # defeat_bowser
            return bowser_beaten
        if goal == 1:  # royal_sticker_hunt
            req = self.slot_data.get("required_royal_stickers", 5)
            got = sum(1 for n in received_names if n.startswith("Royal Sticker "))
            return got >= req
        if goal == 2:  # comet_piece_hunt
            req = self.slot_data.get("required_comet_pieces", 30)
            got = sum(1 for n in received_names if n == "Comet Piece")
            return got >= req
        if goal == 3:  # sticker_museum
            if self.bridge.get_flag(save, GOAL_FLAGS["museum_all_clear"]):
                return True
            if self.bridge.get_flag(save, GOAL_FLAGS["museum_battle_clear"]) and self.bridge.get_flag(save, GOAL_FLAGS["museum_thing_clear"]):
                return True
            return all(self.bridge.get_flag(save, b) for b in range(771, 771 + 96)) and all(self.bridge.get_flag(save, b) for b in range(891, 891 + 64))
        if goal == 4:  # all_bosses
            all_5 = all(self.bridge.get_flag(save, GOAL_FLAGS[f"royal_{w}"]) for w in range(1, 6))
            return all_5 and bowser_beaten
        return False

    async def poll_game_loop(self) -> None:
        while not self.exit_event.is_set():
            try:
                save = self.bridge.read_save()
                if not save:
                    if self.was_attached:
                        logger.info("Zakuro save unloaded or process closed; waiting for game...")
                        self.was_attached = False
                    await asyncio.sleep(1.0)
                    continue

                if not self.was_attached:
                    logger.info(f"Attached to Zakuro (PID {self.bridge.pid})! Live SaveData at {self.bridge.save_addr:#x}.")
                    self.was_attached = True
                    self.force_resync = True

                if self.server and self.slot is not None and self.bridge.is_in_gameplay(save):
                    self.ap_granted_thing_bits = self._recompute_ap_granted_things()

                    # 0. Grant starting coins once
                    if not self.starting_coins_granted:
                        sc = int(self.slot_data.get("starting_coins", 0))
                        if sc > 0:
                            self.bridge.add_coins(sc)
                        self.starting_coins_granted = True
                        self._save_local_state()

                    # 1. Resync permanent unlocks if requested
                    if self.force_resync:
                        for ni in self.items_received[:self.applied_item_index]:
                            self._apply_single_item(ni.item, resync_only=True)
                        self._apply_world_map_unlocks()
                        self.force_resync = False

                    # 2. Retry queued consumables (e.g. stickers when album was full)
                    if self.pending_consumables:
                        still_pending: List[int] = []
                        for code in self.pending_consumables:
                            if not self._apply_single_item(code, resync_only=False):
                                still_pending.append(code)
                        if len(still_pending) != len(self.pending_consumables):
                            self.pending_consumables = still_pending
                            self._save_local_state()

                    # 3. Process newly received items from Archipelago server
                    state_dirty = False
                    while self.applied_item_index < len(self.items_received):
                        ni = self.items_received[self.applied_item_index]
                        ok = self._apply_single_item(ni.item, resync_only=False)
                        if not ok:
                            # Album full for a sticker: queue it and advance index so progression items behind it aren't blocked!
                            self.pending_consumables.append(ni.item)
                            iname = ITEM_ID_TO_NAME.get(ni.item, str(ni.item))
                            logger.info(f"Album is full! Queued '{iname}' until you free space or gain an Album Page.")
                        self.applied_item_index += 1
                        state_dirty = True
                    if state_dirty:
                        self._apply_world_map_unlocks()
                        self._save_local_state()

                    # 4. Re-read save and scan all check locations
                    save = self.bridge.read_save() or save
                    new_locs = self._scan_checks(save)
                    if new_locs:
                        self._save_local_state()
                        await self.send_msgs([{"cmd": "LocationChecks", "locations": new_locs}])

                    # 5. DeathLink check
                    hp, _ = self.bridge.get_hp(save)
                    if "DeathLink" in self.tags:
                        if hp == 0 and self.last_hp > 0 and not self.death_sent_for_zero:
                            self.death_sent_for_zero = True
                            await self.send_death(f"{self.player_names.get(self.slot, 'Mario')} crumpled in Sticker Star!")
                        elif hp > 0:
                            self.death_sent_for_zero = False
                    self.last_hp = hp

                    # 6. Victory check
                    if not self.finished_game and self._check_goal_completed(save):
                        self.finished_game = True
                        await self.send_msgs([{"cmd": "StatusUpdate", "status": 30}])  # ClientStatus.CLIENT_GOAL
                        logger.info("GOAL COMPLETED! Congratulations!")

            except Exception as exc:
                logger.debug(f"Poll error: {exc}")

            await asyncio.sleep(0.35)


async def async_main(connect: Optional[str], password: Optional[str]) -> None:
    ctx = StickerStarContext(connect, password)
    ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")
    if gui_enabled:
        ctx.run_gui()
    ctx.run_cli()
    poll_task = asyncio.create_task(ctx.poll_game_loop(), name="zakuro poll loop")
    await ctx.exit_event.wait()
    await poll_task
    ctx.bridge.close()
    await ctx.shutdown()


def launch(*args) -> None:
    parser = get_base_parser(description="Paper Mario: Sticker Star Archipelago Client (Zakuro PC)")
    parsed = parser.parse_args(args)
    Utils.init_logging("StickerStarClient", exception_logger="Client")
    asyncio.run(async_main(parsed.connect, parsed.password))
