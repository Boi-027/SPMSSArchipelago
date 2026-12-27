"""
Windows PC Memory Bridge for Paper Mario: Sticker Star running in Zakuro (zakuro.exe).
Attaches to zakuro.exe via Win32 ReadProcessMemory / WriteProcessMemory, locates the live 9,904-byte
SaveData block by its 16-byte SAVE_HEADER signature, reads global/area flags & Thing bitmasks,
and writes received Archipelago items (Stickers, Things, Scraps, Royal Stickers, World Map unlocks,
HP-Up Hearts, Album Pages, Coins, and Traps) directly into live memory.
"""
import ctypes
import ctypes.wintypes as wt
import struct
from dataclasses import dataclass, field
from typing import AbstractSet, Iterable, List, Optional, Tuple

# Win32 constants
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_ACCESS = PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_QUERY_INFORMATION

TH32CS_SNAPPROCESS = 0x00000002
MEM_COMMIT = 0x1000
PAGE_READWRITE = 0x04

# SaveData offsets (verified from Zakuro patch + EU 00040000000A5F00 code.bin disassembly)
SAVE_SIZE = 9904  # 0x26B0
SAVE_HEADER = bytes([0xF6, 0x04, 0x33, 0x01, 0x14, 0x07, 0, 0, 0, 0, 0, 0, 0x70, 0, 0x72, 0])


def is_save_header(head: bytes) -> bool:
    """SAVE_HEADER, with any of the three files' numbers (0 to 2) in byte 8."""
    return len(head) == 16 and head[8] < 3 and head[:8] + b"\0" + head[9:] == SAVE_HEADER


OFF_PLAY_TIME = 0x1C       # u32 (0 during intro / title screen)
OFF_AREA = 0x48            # char[16] ("MAC_1", "HEI_5", ...)
OFF_MAP = 0x58             # char[16] ("mac_1_00", "wld", ...)
OFF_COINS = 0x148          # u32 (max 9999)
OFF_HP = 0x14C             # u32
OFF_MAX_HP = 0x150         # u32
OFF_ROYAL_MASK = 0x180     # u32 bitmask (bit 0..4 = Royal Stickers 1..5, bit 5 = Gold)
OFF_ALBUM = 0x1E0          # 8 pages * 0xA0 bytes (each page = 15 slots * 10 bytes + 10 byte tail)
OFF_SCRAPBOOK = 0x6E0      # 9 pages * 0xA0 bytes (Scrap Book slots!)
OFF_PAGES = 0xD24          # u32 album page count (2..8)
OFF_THINGS_LIST = 0xD58    # u32[64] acquired Thing item IDs
OFF_THINGS_COUNT = 0xE58   # u32 acquired Thing count
OFF_THINGS_MASK = 0xE60    # u64 bitmask of acquired Things (bits 0..63)
OFF_GS_BYTES = 0x1A04      # u8[256] gsSwitchTable bytes
OFF_GAME_FLAGS = 0x1B44    # bit array gfSwitchTable (0..4095)
OFF_AREA_FLAGS = 0x1E04    # bit array afSwitchTable (10000+ -> bit - 10000)
OFF_LEDGER = 0x1C60        # SaveLedger, in global flags 2272..2383: the game names none of 1446..2559

MAX_PAGES = 8              # the Scrap Book comes right after
PAGE_STRIDE = 0xA0
SLOTS_PER_PAGE = 15
SLOT_GONE = 0x3FFF
SLOT_USED = 0x4000
EMPTY_SLOT = struct.pack("<HhHhh", 0, 0, SLOT_GONE, 0, 0)
PAGE_WIDE = 250
PAGE_HIGH = 150

# Sticker sizes in 25px units (2=50x50, 3=75x75, 4=100x100) from Zakuro's kdm_item_data table
STICKER_SIZE = [
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    2, 2, 2, 2, 2, 2, 2, 3, 4, 3, 4, 2, 2, 2, 3, 4, 2, 3, 4, 2, 2, 2, 3, 4, 2, 3, 4,
    2, 2, 2, 2, 3, 4, 2, 2, 2, 3, 4, 2, 2, 2, 3, 4, 2, 2, 2, 3, 4, 2, 3, 4, 2, 3, 4,
    2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 2, 2, 2, 2, 2,
    2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 3, 2, 2, 2, 3, 2, 2, 2,
    2, 2, 2, 2, 2, 2, 2, 3, 4, 2, 3, 2, 3, 4, 4, 3, 2, 3, 4, 4, 2, 4, 3, 4, 4, 3, 2,
    2, 4, 3, 2, 3, 4, 2, 3, 4, 2, 3, 4, 3, 4, 2, 4, 3, 4, 2, 3, 4, 3, 2, 4, 2, 3, 4,
    4, 2, 3, 4, 4, 3, 2, 4, 4, 2, 4, 2, 3, 4, 2, 4, 3,
]

# Scrap Book item dimensions (width, height in album page units 250x150)
SCRAP_DIMS = {
    0x111: (50, 50),    # PK_HEI_4_DOKAN_1
    0x112: (125, 50),   # PK_HEI_5_BRIDGE
    0x113: (125, 75),   # PK_IWA_4_DOOR
    0x114: (75, 75),    # PK_HEI_2_GOAL_STAR
    0x11A: (125, 50),   # PK_TOW_ENTRANCE_3
    0x11B: (125, 50),   # PK_TRE_STUMP_R
    0x11C: (100, 50),   # PK_TRE_STUMP_L
    0x11D: (75, 75),    # PK_SAR_WOOD_DOOR
    0x11E: (75, 75),    # PK_BIG_KOOPA_TAPE
    0x125: (75, 75),    # PK_MAC_2_RUDDER
    0x128: (100, 100),  # PK_TOW_04_DOOR
    0x12D: (100, 100),  # PK_W4_YUK_PORTRAIT_DOOR
    0x130: (100, 100),  # PK_W4_YAK_VAULT
    0x131: (100, 100),  # PK_W4_LIF_LIFT
    0x132: (100, 100),  # PK_W4_YUK_DOKAN
    0x136: (75, 75),    # PK_W4_RAIL_EXIT
    0x138: (125, 50),   # PK_W5_JUN_BRIDGE_2
    0x140: (100, 100),  # PK_W5_WAN_PIT
    0x145: (125, 125),  # PK_W5_MAG_FLOOR
}


LEDGER_FORMAT = "<I3HBBH"
LEDGER_SIZE = struct.calcsize(LEDGER_FORMAT)


def seed_tag(seed_key: str) -> int:
    """FNV-1a of the seed & slot, never 0 (a save with no ledger)."""
    h = 0x811C9DC5
    for b in seed_key.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h or 1


@dataclass
class SaveLedger:
    """What this save file has been given. It lives in the save itself, so quitting without saving, or starting
    another file, rolls it back together with the items. Same layout as SaveLedger in patch/archipelago.rs."""
    tag: int
    # how far into the received items each lane is: 0 applied at once, 1 key stickers, 2 other stickers;
    # the sticker lanes wait for album space without holding up lane 0
    cursors: List[int] = field(default_factory=lambda: [0, 0, 0])
    pack_placed: int = 0        # stickers already placed from the Secret Door pack lane 1 is at
    coins_granted: bool = False
    hearts_taken: int = 0       # bit per HEART_LOCATIONS entry whose vanilla +5 HP was taken back

    @classmethod
    def read(cls, save: bytes, tag: int) -> Optional["SaveLedger"]:
        got, c0, c1, c2, placed, coins, hearts = struct.unpack_from(LEDGER_FORMAT, save, OFF_LEDGER)
        return cls(tag, [c0, c1, c2], placed, bool(coins), hearts) if got == tag else None

    def pack(self) -> bytes:
        return struct.pack(LEDGER_FORMAT, self.tag, *self.cursors, self.pack_placed, int(self.coins_granted), self.hearts_taken)


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", ctypes.c_char * 260),
    ]


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wt.DWORD),
        ("PartitionId", wt.WORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
    ]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION), ctypes.c_size_t]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
kernel32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.ReadProcessMemory.restype = wt.BOOL
kernel32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.WriteProcessMemory.restype = wt.BOOL
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL


def find_zakuro_pid() -> Optional[int]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == wt.HANDLE(-1).value or not snap:
        return None
    try:
        pe = PROCESSENTRY32()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32)
        if not kernel32.Process32First(snap, ctypes.byref(pe)):
            return None
        while True:
            exe = pe.szExeFile.decode("utf-8", "ignore").lower()
            if exe in ("zakuro.exe", "play sticker star.exe") and exe == "zakuro.exe":
                return pe.th32ProcessID
            if not kernel32.Process32Next(snap, ctypes.byref(pe)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return None


class ZakuroBridge:
    def __init__(self) -> None:
        self.pid: Optional[int] = None
        self.handle: Optional[int] = None
        self.fcram_region_base: int = 0
        self.fcram_region_size: int = 0
        self.save_addr: int = 0
        self._scan_tick: int = 0

    def close(self) -> None:
        if self.handle:
            kernel32.CloseHandle(self.handle)
        self.handle = None
        self.pid = None
        self.fcram_region_base = 0
        self.save_addr = 0

    def attach(self) -> bool:
        if self.handle:
            # Verify process is still alive
            code = wt.DWORD(0)
            if kernel32.GetExitCodeProcess(self.handle, ctypes.byref(code)) and code.value == 259:
                return True
            self.close()

        pid = find_zakuro_pid()
        if not pid:
            return False
        h = kernel32.OpenProcess(PROCESS_ACCESS, False, pid)
        if not h:
            return False
        self.pid = pid
        self.handle = h
        self.save_addr = 0
        self.fcram_region_base = 0
        return True

    def read_mem(self, addr: int, size: int) -> Optional[bytes]:
        if not self.handle or addr == 0:
            return None
        buf = ctypes.create_string_buffer(size)
        read = ctypes.c_size_t(0)
        if not kernel32.ReadProcessMemory(self.handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(read)):
            return None
        if read.value != size:
            return None
        return buf.raw

    def write_mem(self, addr: int, data: bytes) -> bool:
        if not self.handle or addr == 0:
            return False
        written = ctypes.c_size_t(0)
        return bool(kernel32.WriteProcessMemory(self.handle, ctypes.c_void_p(addr), data, len(data), ctypes.byref(written)) and written.value == len(data))

    def _is_live_save(self, candidate: bytes) -> bool:
        if len(candidate) < SAVE_SIZE or not is_save_header(candidate[:16]):
            return False
        max_hp = struct.unpack_from("<I", candidate, OFF_MAX_HP)[0]
        hp = struct.unpack_from("<I", candidate, OFF_HP)[0]
        coins = struct.unpack_from("<I", candidate, OFF_COINS)[0]
        area = candidate[OFF_AREA:OFF_AREA + 16].split(b"\0", 1)[0]
        mp = candidate[OFF_MAP:OFF_MAP + 16].split(b"\0", 1)[0]
        if not (5 <= max_hp <= 999 and hp <= 999 and coins <= 99999):
            return False
        if not mp or not all(32 <= b < 127 for b in mp):
            return False
        if area and not all(32 <= b < 127 for b in area):
            return False
        return True

    def locate_save(self) -> int:
        """
        Finds the first live SaveData block in Zakuro's process memory (matching Zakuro's own `first_save()`).
        Re-checks within the cached region every ~15 polls so transitions from file-select to live save are caught cleanly.
        """
        if not self.attach():
            return 0

        self._scan_tick += 1
        if self.save_addr and self._scan_tick % 15 != 0:
            head = self.read_mem(self.save_addr, 16)
            if head and is_save_header(head):
                return self.save_addr

        # First try cached FCRAM region if we already found it
        if self.fcram_region_base and self.fcram_region_size:
            found = self._scan_region(self.fcram_region_base, self.fcram_region_size)
            if found:
                self.save_addr = found
                return found

        # Walk committed RW regions in process virtual address space
        addr = 0x10000
        max_addr = 0x7FFFFFFFFFFF
        mbi = MEMORY_BASIC_INFORMATION()
        mbi_size = ctypes.sizeof(mbi)
        while addr < max_addr:
            res = kernel32.VirtualQueryEx(self.handle, ctypes.c_void_p(addr), ctypes.byref(mbi), mbi_size)
            if not res:
                break
            base = mbi.BaseAddress or 0
            rsize = mbi.RegionSize or 0
            if mbi.State == MEM_COMMIT and (mbi.Protect & 0xFF) == PAGE_READWRITE and 0x40000 <= rsize <= 0x40000000:
                found = self._scan_region(base, rsize)
                if found:
                    self.fcram_region_base = base
                    self.fcram_region_size = rsize
                    self.save_addr = found
                    return found
            next_addr = base + rsize
            if next_addr <= addr:
                break
            addr = next_addr

        self.save_addr = 0
        return 0

    def _scan_region(self, base: int, rsize: int) -> int:
        chunk_size = 0x400000  # 4 MB chunks
        overlap = SAVE_SIZE
        offset = 0
        while offset < rsize:
            to_read = min(chunk_size + overlap, rsize - offset)
            if to_read < SAVE_SIZE:
                break
            buf = self.read_mem(base + offset, to_read)
            if buf:
                pos = 0
                while True:
                    idx = buf.find(SAVE_HEADER[:8], pos)
                    if idx < 0 or idx + SAVE_SIZE > len(buf):
                        break
                    if idx % 4 == 0 and self._is_live_save(buf[idx:idx + SAVE_SIZE]):
                        return base + offset + idx
                    pos = idx + 4
            offset += chunk_size
        return 0

    def read_save(self) -> Optional[bytes]:
        addr = self.locate_save()
        if not addr:
            return None
        save = self.read_mem(addr, SAVE_SIZE)
        if not save or not self._is_live_save(save):
            self.save_addr = 0
            return None
        return save

    # --- Helpers on a 9904-byte save snapshot ---

    @staticmethod
    def is_in_gameplay(save: bytes) -> bool:
        """True when loaded into an active save file (past title screen and intro)."""
        area = ZakuroBridge.get_area(save)
        mp = ZakuroBridge.get_map(save)
        # During the opening intro before waking up, global story flags at +0x1B50..+0x1B58 are all 0
        story_started = any(b != 0 for b in save[0x1B50:0x1B58]) or struct.unpack_from("<I", save, OFF_PLAY_TIME)[0] > 0
        if not mp:
            return False
        if mp == "wld":
            return story_started
        return bool(area) and story_started

    @staticmethod
    def get_area(save: bytes) -> str:
        return save[OFF_AREA:OFF_AREA + 16].split(b"\0", 1)[0].decode("ascii", "ignore")

    @staticmethod
    def get_map(save: bytes) -> str:
        return save[OFF_MAP:OFF_MAP + 16].split(b"\0", 1)[0].decode("ascii", "ignore")

    @staticmethod
    def get_flag(save: bytes, flag: int) -> bool:
        if flag < 0:
            return False
        if flag >= 10000:
            bit = flag - 10000
            base = OFF_AREA_FLAGS
        else:
            bit = flag
            base = OFF_GAME_FLAGS
        byte_off = base + (bit >> 3)
        if byte_off >= len(save):
            return False
        return bool((save[byte_off] >> (bit & 7)) & 1)

    @staticmethod
    def get_thing_bit(save: bytes, bit: int) -> bool:
        mask = struct.unpack_from("<Q", save, OFF_THINGS_MASK)[0]
        return bool((mask >> bit) & 1)

    @staticmethod
    def get_gs_byte(save: bytes, idx: int) -> int:
        if 0 <= idx < 256:
            return save[OFF_GS_BYTES + idx]
        return 0

    @staticmethod
    def get_hp(save: bytes) -> Tuple[int, int]:
        return struct.unpack_from("<II", save, OFF_HP)

    @staticmethod
    def get_coins(save: bytes) -> int:
        return struct.unpack_from("<I", save, OFF_COINS)[0]

    # --- Live memory writers ---

    def write_flags(self, on: Iterable[int], off: Iterable[int] = ()) -> bool:
        """Sets and clears global flags, writing only the bytes that change: the game runs meanwhile."""
        if not self.save_addr:
            return False
        raw = self.read_mem(self.save_addr + OFF_GAME_FLAGS, 512)
        if not raw:
            return False
        arr = bytearray(raw)
        for bit in off:
            arr[bit >> 3] &= ~(1 << (bit & 7)) & 0xFF
        for bit in on:
            arr[bit >> 3] |= 1 << (bit & 7)
        return all([self.write_mem(self.save_addr + OFF_GAME_FLAGS + i, arr[i:i + 1]) for i in range(512) if arr[i] != raw[i]])

    def write_ledger(self, ledger: SaveLedger) -> bool:
        return bool(self.save_addr) and self.write_mem(self.save_addr + OFF_LEDGER, ledger.pack())

    def remove_things(self, real_ids: AbstractSet[int]) -> bool:
        """Takes unearned Things out of the pouch list."""
        save = self.read_save()
        if not save:
            return False
        cnt = min(64, struct.unpack_from("<I", save, OFF_THINGS_COUNT)[0])
        held = list(struct.unpack_from(f"<{cnt}I", save, OFF_THINGS_LIST))
        kept = [rid for rid in held if rid not in real_ids]
        if len(kept) == cnt:
            return True
        return (
            self.write_mem(self.save_addr + OFF_THINGS_LIST, struct.pack(f"<{cnt}I", *kept, *[0] * (cnt - len(kept))))
            and self.write_mem(self.save_addr + OFF_THINGS_COUNT, struct.pack("<I", len(kept)))
        )

    def remove_scraps(self, scrap_ids: AbstractSet[int]) -> bool:
        """Takes unearned Scraps out of the Scrap Book."""
        save = self.read_save()
        if not save:
            return False
        ok = True
        for page in range(9):
            for k in range(SLOTS_PER_PAGE):
                soff = OFF_SCRAPBOOK + page * PAGE_STRIDE + k * 10
                sid, _, mark = struct.unpack_from("<HhH", save, soff)
                if sid in scrap_ids and mark != SLOT_GONE:
                    ok = self.write_mem(self.save_addr + soff, EMPTY_SLOT) and ok
        return ok

    def set_royal_mask(self, worlds: Iterable[int]) -> bool:
        """Keeps only the given worlds' Royal Stickers (the Gold one, bit 5, isn't touched)."""
        raw = self.read_mem(self.save_addr + OFF_ROYAL_MASK, 4) if self.save_addr else None
        if not raw:
            return False
        cur = struct.unpack("<I", raw)[0]
        new = (cur & ~0x1F) | sum(1 << (w - 1) for w in set(worlds))
        return new == cur or self.write_mem(self.save_addr + OFF_ROYAL_MASK, struct.pack("<I", new))

    def set_thing_bit(self, bit: int, value: bool) -> bool:
        raw = self.read_mem(self.save_addr + OFF_THINGS_MASK, 8) if self.save_addr else None
        if not raw:
            return False
        mask = struct.unpack("<Q", raw)[0]
        mask = mask | 1 << bit if value else mask & ~(1 << bit)
        return self.write_mem(self.save_addr + OFF_THINGS_MASK, struct.pack("<Q", mask))

    def add_coins(self, delta: int) -> bool:
        if not self.save_addr:
            return False
        raw = self.read_mem(self.save_addr + OFF_COINS, 4)
        if not raw:
            return False
        cur = struct.unpack("<I", raw)[0]
        new_val = max(0, min(9999, cur + delta))
        return self.write_mem(self.save_addr + OFF_COINS, struct.pack("<I", new_val))

    def add_max_hp(self, delta: int = 5) -> bool:
        if not self.save_addr:
            return False
        raw = self.read_mem(self.save_addr + OFF_HP, 8)
        if not raw:
            return False
        hp, max_hp = struct.unpack("<II", raw)
        new_max = max(5, min(175, max_hp + delta))
        new_hp = min(new_max, hp + max(0, delta))
        return self.write_mem(self.save_addr + OFF_HP, struct.pack("<II", new_hp, new_max))

    def set_hp(self, new_hp: int) -> bool:
        if not self.save_addr:
            return False
        return self.write_mem(self.save_addr + OFF_HP, struct.pack("<I", max(0, new_hp)))

    def add_album_page(self, count: int = 1) -> bool:
        if not self.save_addr:
            return False
        raw = self.read_mem(self.save_addr + OFF_PAGES, 4)
        if not raw:
            return False
        pages = struct.unpack("<I", raw)[0]
        new_pages = max(2, min(MAX_PAGES, pages + count))
        return self.write_mem(self.save_addr + OFF_PAGES, struct.pack("<I", new_pages))

    def give_royal_sticker(self, world_num: int) -> bool:
        """Sets the Royal Sticker's bit in the pouch (+0x180). Not its gf_evt_*_royal_seal flag: that one says its boss
        was beaten, which the boss checks, the all_bosses goal and World 3's rooms go by."""
        if not self.save_addr or not (1 <= world_num <= 5):
            return False
        raw = self.read_mem(self.save_addr + OFF_ROYAL_MASK, 4)
        if not raw:
            return False
        mask = struct.unpack("<I", raw)[0] | (1 << (world_num - 1))
        return self.write_mem(self.save_addr + OFF_ROYAL_MASK, struct.pack("<I", mask))

    @staticmethod
    def _sticker_dims(item_id: int) -> Tuple[int, int]:
        idx = item_id & 0x3FFF
        if idx < len(STICKER_SIZE) and STICKER_SIZE[idx] > 0:
            s = STICKER_SIZE[idx] * 25
            return (s, s)
        return (50, 50)

    def give_sticker(self, sticker_id: int) -> bool:
        """Places a Battle or Thing Sticker into the first free non-overlapping spot in the Album."""
        save = self.read_save()
        if not save:
            return False
        pages = max(1, min(MAX_PAGES, struct.unpack_from("<I", save, OFF_PAGES)[0]))
        w, h = self._sticker_dims(sticker_id)

        for page in range(pages):
            page_off = OFF_ALBUM + page * PAGE_STRIDE
            free_slot_off = None
            taken: List[Tuple[int, int, int, int]] = []
            for k in range(SLOTS_PER_PAGE):
                soff = page_off + k * 10
                sid, tilt, mark, sx, sy = struct.unpack_from("<HhHhh", save, soff)
                there = (sid != 0) and (mark != SLOT_GONE) and ((sid & SLOT_USED) == 0)
                if there:
                    ow, oh = self._sticker_dims(sid)
                    taken.append((sx, sy, ow, oh))
                elif free_slot_off is None:
                    free_slot_off = soff

            if free_slot_off is None:
                continue

            for cx in range(0, (PAGE_WIDE - w) // 25 + 1):
                x = cx * 25
                for cy in range(0, (PAGE_HIGH - h) // 25 + 1):
                    y = cy * 25
                    if all(x + w <= ox or ox + ow <= x or y + h <= oy or oy + oh <= y for ox, oy, ow, oh in taken):
                        slot_bytes = struct.pack("<HhHhh", sticker_id, 0, 0, x, y)
                        return self.write_mem(self.save_addr + free_slot_off, slot_bytes)
        return False

    def give_thing(self, thing_bit: int, real_item_id: int, sticker_id: int) -> bool:
        """
        Grants a Thing:
          1. Sets its bit in OFF_THINGS_MASK (+0xE60) so Sling-a-Thing and Shady Toad Thing Shop unlock it permanently.
          2. Appends real_item_id to OFF_THINGS_LIST (+0xD58) / OFF_THINGS_COUNT (+0xE58) if not already in the pouch.
          3. Sets gf_pouch_get_monoart (110) & gf_pouch_get_mappiece (109) so Sling-a-Thing & Scrap Book UI are enabled.
          4. Also places one ready-to-use Thing Sticker directly into the player's Album (if space permits)!
        """
        save = self.read_save()
        if not save or not (0 <= thing_bit < 64):
            return False

        mask = struct.unpack_from("<Q", save, OFF_THINGS_MASK)[0]
        new_mask = mask | (1 << thing_bit)
        ok = self.write_mem(self.save_addr + OFF_THINGS_MASK, struct.pack("<Q", new_mask))

        # Add to Thing pouch list if space (< 64) and not already present
        cnt = min(64, struct.unpack_from("<I", save, OFF_THINGS_COUNT)[0])
        existing = list(struct.unpack_from(f"<{cnt}I", save, OFF_THINGS_LIST)) if cnt > 0 else []
        if real_item_id not in existing and cnt < 64:
            self.write_mem(self.save_addr + OFF_THINGS_LIST + cnt * 4, struct.pack("<I", real_item_id))
            self.write_mem(self.save_addr + OFF_THINGS_COUNT, struct.pack("<I", cnt + 1))

        self.write_flags([109, 110])
        # Best-effort place a copy of its sticker into the album too (if album full, player can fling/buy it anytime!)
        self.give_sticker(sticker_id)
        return ok

    def give_scrap(self, scrap_item_id: int) -> bool:
        """Places a Scrap into the 9-page Scrap Book at +0x6E0 and enables the Scrap Book pouch flag (bit 109)."""
        save = self.read_save()
        if not save:
            return False
        self.write_flags([109])  # gf_pouch_get_mappiece

        # Check if already present in Scrap Book
        for page in range(9):
            page_off = OFF_SCRAPBOOK + page * PAGE_STRIDE
            for k in range(SLOTS_PER_PAGE):
                soff = page_off + k * 10
                sid, _, mark, _, _ = struct.unpack_from("<HhHhh", save, soff)
                if sid == scrap_item_id and mark != SLOT_GONE and (sid & SLOT_USED) == 0:
                    return True

        w, h = SCRAP_DIMS.get(scrap_item_id, (100, 100))
        for page in range(9):
            page_off = OFF_SCRAPBOOK + page * PAGE_STRIDE
            free_slot_off = None
            taken: List[Tuple[int, int, int, int]] = []
            for k in range(SLOTS_PER_PAGE):
                soff = page_off + k * 10
                sid, _, mark, sx, sy = struct.unpack_from("<HhHhh", save, soff)
                there = (sid != 0) and (mark != SLOT_GONE) and ((sid & SLOT_USED) == 0)
                if there:
                    ow, oh = SCRAP_DIMS.get(sid, (100, 100))
                    taken.append((sx, sy, ow, oh))
                elif free_slot_off is None:
                    free_slot_off = soff

            if free_slot_off is None:
                continue

            for cx in range(0, max(0, (PAGE_WIDE - w) // 25) + 1):
                x = cx * 25
                for cy in range(0, max(0, (PAGE_HIGH - h) // 25) + 1):
                    y = cy * 25
                    if all(x + w <= ox or ox + ow <= x or y + h <= oy or oy + oh <= y for ox, oy, ow, oh in taken):
                        slot_bytes = struct.pack("<HhHhh", scrap_item_id, 0, 0, x, y)
                        return self.write_mem(self.save_addr + free_slot_off, slot_bytes)
        return False
