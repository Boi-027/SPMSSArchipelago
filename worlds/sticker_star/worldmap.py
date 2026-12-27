"""World Map unlock state, shared by the logic, the Python client and the generated Rust tables."""
import re
from typing import AbstractSet, Dict, List, Set, Tuple

from .data import LEVELS, WORLD_MAP_FLAGS

MODE_WORLD_KEYS, MODE_LEVEL_KEYS, MODE_OPEN_WORLDS = 0, 1, 2

# Map node -> (level prefix, level name, world). X02 is the open sea between the harbor and Worlds 4-6.
NODES: Dict[str, Tuple[str, str, int]] = {node: (prefix, name, world) for prefix, name, world, node in LEVELS}
SEA_NODE = "X02"

# Every path between two nodes. The single-node flags (gf_wm_b05, gf_wm_d06, ...) mean "cleared": a boss level only
# records its win while its own is still 0, so they must never be set to unlock something.
EDGES: List[Tuple[int, str, str]] = []
for _name, _bit in sorted(WORLD_MAP_FLAGS.items(), key=lambda kv: kv[1]):
    if _m := re.fullmatch(r"gf_wm_([a-fx]\d\d)_([a-fx]\d\d)", _name):
        EDGES.append((_bit, _m[1].upper(), _m[2].upper()))

# Set by the game on entering W4-1 / W5-1; not "cleared" flags.
ARRIVAL_FLAGS: Dict[str, int] = {"D01": WORLD_MAP_FLAGS["gf_wm_d01"], "E01": WORLD_MAP_FLAGS["gf_wm_e01"]}


def open_nodes(mode: int, received: AbstractSet[str], royals: int, required_royals: int) -> Set[str]:
    """The map nodes the received items unlock."""
    nodes = {"X00"}
    for node, (_, name, world) in NODES.items():
        has_level_key = mode != MODE_LEVEL_KEYS or f"Level Unlock: {name}" in received
        if world == 6:
            unlocked = royals >= required_royals and has_level_key
        elif world == 1 or mode == MODE_OPEN_WORLDS:
            unlocked = True
        elif mode == MODE_LEVEL_KEYS:
            unlocked = has_level_key
        else:
            unlocked = ("Surfshine Harbor Unlock" if world == 0 else f"World {world} Unlock") in received
        if unlocked:
            nodes.add(node)
    # Worlds 4-6 are reached across the sea, so any of them opens the way through the harbor
    if any(NODES[n][2] >= 4 for n in nodes):
        nodes.add("X01")
    if "X01" in nodes:
        nodes.add(SEA_NODE)
    return nodes


def map_flags(nodes: AbstractSet[str]) -> Tuple[Set[int], Set[int]]:
    """(flags to set, flags to clear) so that exactly the paths between unlocked nodes are open."""
    on = {bit for bit, a, b in EDGES if a in nodes and b in nodes}
    off = {bit for bit, _, _ in EDGES} - on
    return on | {bit for node, bit in ARRIVAL_FLAGS.items() if node in nodes}, off
