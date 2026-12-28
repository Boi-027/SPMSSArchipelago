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
from typing import Dict, List, Optional, Set

import Utils
from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, logger, server_loop

from .data import GOAL_FLAGS, LOCATIONS, THINGS
from .items import ITEM_ID_TO_NAME, ITEM_TABLE, item_lane
from .locations import HEART_LOCATIONS, SCRAP_ROOMS
from .memory_bridge import SaveLedger, ZakuroBridge, seed_tag
from .worldmap import map_flags, open_nodes

THING_BY_BIT = {t["bit"]: t for t in THINGS}
THING_ROOMS: Dict[int, str] = {loc["trigger"][1]: loc["room"] for loc in LOCATIONS if loc["category"] == "thing"}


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
            f"Items applied={len(ctx.items_received) - ctx.items_waiting}/{len(ctx.items_received)}"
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
        self.seed_key: str = ""  # kept after a disconnect, so checks are still noted
        self.seed_locations: Set[int] = set()
        self.items_waiting: int = 0  # stickers waiting for album space
        self.force_resync: bool = False
        self.was_attached: bool = False
        self.last_hp: int = 20
        self.death_sent_for_zero: bool = False
        self.local_state_path: Optional[str] = None
        self.things_lent: Set[int] = set()  # AP Things taken away while in their room, so the vanilla pickup shows
        self.locally_checked_ids: Set[int] = set()
        self.goal_reached: bool = False

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict):
        if cmd == "Connected":
            self.slot_data = args.get("slot_data", {})
            self.seed_key = f"{self.seed_name}_{self.slot}"
            self.seed_locations = set(self.missing_locations) | set(self.checked_locations)
            self.finished_game = False
            state_dir = os.path.join(Utils.user_path(), "sticker_star_state")
            os.makedirs(state_dir, exist_ok=True)
            self.local_state_path = os.path.join(state_dir, f"slot_{self.seed_key}.json")
            self._load_local_state()
            unsent = sorted(self.locally_checked_ids & set(self.missing_locations))
            if unsent:  # checked while disconnected
                Utils.async_start(self.send_msgs([{"cmd": "LocationChecks", "locations": unsent}]))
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
        self.locally_checked_ids, self.goal_reached = set(), False
        if self.local_state_path and os.path.exists(self.local_state_path):
            try:
                with open(self.local_state_path, "r", encoding="utf-8") as f:
                    st = json.load(f)
                self.locally_checked_ids = set(st.get("locally_checked_ids", []))
                self.goal_reached = bool(st.get("goal_done", False))
            except Exception as exc:
                logger.warning(f"Could not read local client state: {exc}")

    def _save_local_state(self) -> None:
        if not self.local_state_path:
            return
        try:
            with open(self.local_state_path, "w", encoding="utf-8") as f:
                json.dump({"locally_checked_ids": sorted(self.locally_checked_ids), "goal_done": self.goal_reached}, f)
        except Exception as exc:
            logger.warning(f"Could not save local client state: {exc}")

    def _granted(self, ledger: SaveLedger) -> Dict[str, Set[int]]:
        """Payloads by kind of the items this save has been given (those needing no album space)."""
        granted: Dict[str, Set[int]] = {"thing": set(), "scrap": set(), "royal": set()}
        for net_item in self.items_received[:ledger.cursors[0]]:
            data = ITEM_TABLE.get(ITEM_ID_TO_NAME.get(net_item.item, ""))
            if data and data.kind in granted:
                granted[data.kind].add(data.payload)
        return granted

    def _apply_world_map_unlocks(self) -> None:
        """Opens exactly the map paths the received items unlock, and closes any the story opened."""
        received = {ITEM_ID_TO_NAME.get(ni.item, "") for ni in self.items_received}
        nodes = open_nodes(
            self.slot_data.get("level_unlock_mode", 0),
            received,
            sum(1 for w in range(1, 6) if f"Royal Sticker {w}" in received),
            self.slot_data.get("required_royal_stickers", 5),
        )
        self.bridge.write_flags(*map_flags(nodes))

    def _take_back_vanilla_rewards(self, save: bytes, ledger: SaveLedger) -> None:
        """What a check's vanilla pickup gave is the multiworld's to give. Things and Scraps go once Mario has left
        the pickup's room, and Royal Stickers on the World Map, so no pickup scene is running."""
        mp = self.bridge.get_map(save).lower()
        granted = self._granted(ledger)
        for i, loc in enumerate(HEART_LOCATIONS):
            if loc["id"] in self.seed_locations and not ledger.hearts_taken >> i & 1 and any(self.bridge.get_flag(save, b) for b in loc["trigger"][1]):
                if self.bridge.add_max_hp(-5):
                    ledger.hearts_taken |= 1 << i
        unearned = [
            loc["trigger"][1] for loc in LOCATIONS
            if loc["category"] == "thing" and loc["id"] in self.seed_locations
            and loc["trigger"][1] not in granted["thing"] and not mp.startswith(loc["room"])
        ]
        for bit in unearned:
            if self.bridge.get_thing_bit(save, bit):
                self.bridge.set_thing_bit(bit, False)
        self.bridge.remove_things({THING_BY_BIT[bit]["real_id"] for bit in unearned})
        self.bridge.remove_scraps({
            ITEM_TABLE[name].payload for name, room in SCRAP_ROOMS.items()
            if ITEM_TABLE[name].payload not in granted["scrap"] and not mp.startswith(room)
        })
        if mp == "wld":
            self.bridge.set_royal_mask(granted["royal"])

    def _apply_single_item(self, item_code: int, ledger: SaveLedger, resync_only: bool = False) -> bool:
        name = ITEM_ID_TO_NAME.get(item_code)
        if not name:
            return True
        idata = ITEM_TABLE[name]
        kind, payload = idata.kind, idata.payload

        if kind == "royal":
            return self.bridge.give_royal_sticker(payload)
        if kind in ("world_key", "level_key", "comet"):
            return True  # Read from the received items
        if kind == "thing":
            t = THING_BY_BIT[payload]
            if resync_only:
                return self.bridge.set_thing_bit(payload, True)  # the Thing itself may have been used since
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
            while ledger.pack_placed < 3:
                if not self.bridge.give_sticker(0x77):
                    return False
                ledger.pack_placed += 1
            ledger.pack_placed = 0
            return True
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

    def _scan_checks(self, save: bytes, granted_things: Optional[Set[int]]) -> List[int]:
        """Notes and returns newly completed location IDs. Things are skipped while the granted ones aren't known."""
        mp = self.bridge.get_map(save).lower()
        cur_lvl = "_".join(mp.split("_")[:2]) if "_" in mp else ""
        if cur_lvl in ("mac_m", "mac_mb", "mac_mr"):
            cur_lvl = "mac_1"

        if granted_things is not None:
            for bit in list(self.things_lent):  # he left without picking it up
                if not mp.startswith(THING_ROOMS[bit]):
                    if bit in granted_things:
                        self.bridge.set_thing_bit(bit, True)
                    self.things_lent.discard(bit)

        newly_checked: List[int] = []
        wanted = self.seed_locations - self.checked_locations - self.locally_checked_ids

        for loc in LOCATIONS:
            lid = loc["id"]
            if lid not in wanted:
                continue

            trig = loc["trigger"]
            ttype = trig[0]
            hit = False

            if ttype == "gflag":
                hit = any(self.bridge.get_flag(save, b) for b in trig[1])
            elif ttype == "aflag":
                if cur_lvl == trig[1]:
                    hit = any(self.bridge.get_flag(save, b) for b in trig[2])
            elif ttype == "thing_bit" and granted_things is not None:
                bit = trig[1]
                has_bit = self.bridge.get_thing_bit(save, bit)
                if bit not in granted_things:
                    if has_bit:  # Mario just picked it up; it stays the multiworld's to give
                        hit = True
                        self.bridge.set_thing_bit(bit, False)
                elif mp.startswith(loc["room"]):
                    # The game only shows a Thing Mario doesn't own, so his is taken away while he's in its room
                    if bit not in self.things_lent:
                        self.bridge.set_thing_bit(bit, False)
                        self.things_lent.add(bit)
                    elif has_bit:
                        hit = True
                        self.things_lent.discard(bit)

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
            or mp == "mac_1_50"  # the scene before the credits; mac_1_f is only Decalburg's plaza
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

    def _update_save(self, save: bytes) -> List[int]:
        """Takes the connected seed's items and rewards through to the save. Returns newly completed locations."""
        tag = seed_tag(self.seed_key)
        ledger = SaveLedger.read(save, tag)
        if ledger is None:
            ledger = SaveLedger(tag)
            for i, loc in enumerate(HEART_LOCATIONS):  # hearts from before this seed stay
                if any(self.bridge.get_flag(save, b) for b in loc["trigger"][1]):
                    ledger.hearts_taken |= 1 << i
        if max(ledger.cursors) > len(self.items_received):
            return []  # the server hasn't sent the items yet
        before = ledger.pack()

        if not ledger.coins_granted:
            self.bridge.add_coins(int(self.slot_data.get("starting_coins", 0)))
            ledger.coins_granted = True

        if self.force_resync:
            self.things_lent.clear()
            for ni in self.items_received[:ledger.cursors[0]]:
                self._apply_single_item(ni.item, ledger, resync_only=True)
            self.force_resync = False
            save = self.bridge.read_save() or save

        # Checks come before new items, so a Thing just picked up isn't taken for one just received
        new_locs = self._scan_checks(save, self._granted(ledger)["thing"])
        self._take_back_vanilla_rewards(save, ledger)

        for lane in range(3):
            while ledger.cursors[lane] < len(self.items_received):
                code = self.items_received[ledger.cursors[lane]].item
                data = ITEM_TABLE.get(ITEM_ID_TO_NAME.get(code, ""))
                if data and item_lane(data) == lane and not self._apply_single_item(code, ledger):
                    break
                ledger.cursors[lane] += 1
        waiting = sum(
            1 for lane in (1, 2) for ni in self.items_received[ledger.cursors[lane]:]
            if ni.item in ITEM_ID_TO_NAME and item_lane(ITEM_TABLE[ITEM_ID_TO_NAME[ni.item]]) == lane
        )
        if waiting > self.items_waiting:
            logger.info(f"Album is full! {waiting} sticker item(s) wait until you free space or gain an Album Page.")
        self.items_waiting = waiting

        self._apply_world_map_unlocks()
        if ledger.pack() != before:
            self.bridge.write_ledger(ledger)
        return new_locs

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

                if self.seed_key and self.bridge.is_in_gameplay(save):
                    connected = bool(self.server and self.slot is not None)
                    # Without the server the received items aren't known, so only checks are noted
                    new_locs = self._update_save(save) if connected else self._scan_checks(save, None)
                    save = self.bridge.read_save() or save

                    if not self.goal_reached and self._check_goal_completed(save):
                        self.goal_reached = True
                        self._save_local_state()
                        logger.info("GOAL COMPLETED! Congratulations!")
                    if new_locs:
                        self._save_local_state()

                    if connected:
                        if new_locs:
                            await self.send_msgs([{"cmd": "LocationChecks", "locations": new_locs}])
                        if self.goal_reached and not self.finished_game:
                            await self.send_msgs([{"cmd": "StatusUpdate", "status": 30}])  # ClientStatus.CLIENT_GOAL
                            self.finished_game = True

                    hp, _ = self.bridge.get_hp(save)
                    if connected and "DeathLink" in self.tags:
                        if hp == 0 and self.last_hp > 0 and not self.death_sent_for_zero:
                            self.death_sent_for_zero = True
                            await self.send_death(f"{self.player_names.get(self.slot, 'Mario')} crumpled in Sticker Star!")
                        elif hp > 0:
                            self.death_sent_for_zero = False
                    self.last_hp = hp

            except Exception as exc:
                logger.warning(f"Poll error: {exc}", exc_info=True)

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
