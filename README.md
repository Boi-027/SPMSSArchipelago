<div align="center">

# Paper Mario: Sticker Star &times; Archipelago

**A multiworld randomizer for _Paper Mario: Sticker Star_, running natively on the
[Sticker Star Remaster (Zakuro)](https://github.com/fearkov/zakuro) PC recompilation.**

<img src="docs/images/launcher.png" alt="The launcher: Play on the left, server, slot name and password on the right" width="720">

![Archipelago 0.6.0+](https://img.shields.io/badge/Archipelago-0.6.0%2B-6d8be8)
![Sticker Star Remaster 1.1](https://img.shields.io/badge/Sticker%20Star%20Remaster-1.1-e4372b)
![Game version EUR](https://img.shields.io/badge/SPMSS-European-3f8f5f)
![Checks](https://img.shields.io/badge/checks-up%20to%201%2C671-f2b632)
![Status: early](https://img.shields.io/badge/status-early%20alpha-orange)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

</div>

Every Comet Piece, Boss, Mini-Boss, Thing, HP-Up Heart, Field Scrap, Secret Door, Sticker Museum slot, rescued Toad, Wiggler Segment, Enigmansion Boo, Paperize puzzle, Bowser Tape, `?` Block, peelable field sticker, and field coin/chest is a check — **up to 1,671 checks** across all 6 worlds. Worlds (or individual stages), Royal Stickers, Things, Scrap Book pieces, Album Pages, and Battle Stickers come from the multiworld. The Archipelago client is built directly into the game, and a single launcher sets everything up for you.

---

## Contents
- [Features](#features)
- [What you need](#what-you-need)
- [Install with the launcher](#install-with-the-launcher)
- [Play](#play)
- [Options](#options)
- [Check breakdown (1,671 locations)](#check-breakdown-1671-locations)
- [Building from source](#building-from-source)
- [Notes](#notes)
- [Credits](#credits)

---

## Features

### Built-in client, live feed and chat
The game's window has a built-in **Archipelago Multiworld** client right inside the **Esc** menu and the **F2** Remaster menu: connect, chat, room log, and live check tracker without needing any external client window. Your checks, items you receive, and what your friends find fade in at the bottom left in colour. Press **T** at any time to talk to everyone or type `!hint`.

### 1,671 checks across all 6 worlds
Turn on every sanity option (all enabled by default) to randomize **1,671 locations** extracted directly from the game's placement and flag tables:
- **41** Comet Pieces (every normal and secret exit)
- **18** Bosses, Mini-Bosses & Kamek encounters
- **64** Things scattered across all 6 worlds
- **16** HP-Up Hearts (+5 Max HP each)
- **18** Field Scraps (Scrap Book puzzle pieces)
- **36** Secret Doors (`doorsanity`)
- **37** Rescued Toads, Wiggler Segments & Enigmansion Boos (`toadsanity`)
- **160** Sticker Museum donations — all 96 Battle Stickers + 64 Things (`museumsanity`)
- **95** Paperize puzzles & Bowser Tape peels (`puzzlesanity`: 44 Paperize spots + 51 Bowser Tapes)
- **411** `?` Blocks, Hidden Blocks & Paperize Upgrade Blocks (`blocksanity`)
- **413** Peelable field & town stickers (`stickersanity`)
- **349** Field Coins, Brick Coin Blocks & Treasure Chests (`coinsanity`)
- **8** Sticker Shops & Sling-a-Thing milestones
- **5** Hidden Luigi sightings

### Five goal modes & three world unlock modes
Choose between **Defeat Bowser**, **Royal Sticker Hunt**, **Comet Piece Hunt**, **Sticker Museum Completion**, or **All Bosses + Bowser**, paired with **World Keys** (World 2–5 & Surfshine Harbor unlocks), **Level Keys** (33 individual stage unlocks), or **Open Worlds** (all worlds open from the start).

### Direct Album & Scrap Book delivery
Received Battle Stickers and Thing Stickers are placed directly onto open grid slots in Mario's Sticker Album (waiting, without holding up other items, until your pages have space). Received Scraps go straight into your Scrap Book, Things register in your Thing inventory for Sling-a-Thing and museum donations, and Royal Stickers / HP-Up Hearts / Album Pages apply immediately in memory.

### Traps, filler and DeathLink
Filler grants Coins, Secret Door 3-Packs, and Battle Stickers (from Shiny/Flashy Jumps & Hammers to Megaflash stickers). Optional traps slip Worn-Out stickers or Spike Helmets into your album or pinch coins. With **DeathLink** enabled, crumpling to 0 HP takes out everyone linked — and vice versa.

### Offline resilience & per-slot sync
Checks completed after losing the connection are saved locally per multiworld seed/slot and sent automatically as soon as you reconnect. (Connect once after starting the game first: until then it doesn't know your seed.)

What you've been given is recorded inside the save file itself, so quitting without saving or starting a new file never loses received items: they're given again.

### Progression comes from the multiworld
Boss Royal Stickers, Things, Scraps and HP-Up Hearts you pick up send their check, but the vanilla reward is taken back; only received ones count. The World Map only opens paths your unlock items allow, even if the story would open more. Coins, and stickers from blocks and battles, stay yours. Stickers around the world that are checks wear the Archipelago logo: peeling one sends its check, gives no sticker and needs no album space. Once sent, the spot has its normal sticker again if it grows back.

---

## What you need

| | |
|---|---|
| **Game** | Your own dump of *Paper Mario: Sticker Star*, **European** version (`CTR-P-AG5P` / `00040000000A5F00`), decrypted, as `.3ds`, `.cia`, `.cci` or `.cxi` |
| **PC** | Windows 10 or 11, 64-bit, with about 2 GB free |
| **Archipelago** | **0.6.0** or later, to generate seeds and host |

> [!IMPORTANT]
> This repository and the launcher contain **no Nintendo files** and no copyrighted game assets or ROM code. The native PC code is recompiled locally on your PC from your own decrypted dump.

---

## Install with the launcher

1. Download **SPMSS.AP.Launcher.exe** from [Releases](https://github.com/Boi-027/SPMSSArchipelago/releases/latest) and open it. It isn't signed, so Windows SmartScreen may ask: click **More info**, then **Run anyway**.
2. Press **Set up the game** and select your decrypted European ROM (`CTR-P-AG5P`).
3. Pick your game language, internal 3D resolution (up to 5x / 1200p HD), game folder, and Archipelago folder (`C:\ProgramData\Archipelago`).
4. Press **Build**. On the first build, Zakuro automatically downloads a portable compiler if needed and recompiles your 3DS ROM's ARM binary into native PC code (takes 3 to 20 minutes once).

<img src="docs/images/launcher-build.png" alt="The launcher building the game" width="600">

The launcher installs the Archipelago-enabled Zakuro PC Remaster into your game folder, puts `sticker_star.apworld` into Archipelago's `custom_worlds`, and places a template `Paper Mario Sticker Star.yaml` in your folder. Everything stays self-contained: delete the game folder to uninstall.

**Updating:** the button at the top of the launcher checks for new versions. When it says **Update to …**, click it: the launcher downloads the new version, checks it and restarts. The game and apworld are updated the next time you press **Play**.

---

## Play

1. Click **Options file (YAML)** in the launcher, customize `Paper Mario Sticker Star.yaml`, and generate/host an Archipelago multiworld seed.
2. In the launcher's **MULTIWORLD** panel, enter the server (`archipelago.gg:38281`), your slot name, and password (if any), then press **Play**.
3. The game launches in fullscreen and automatically connects to your Archipelago room in-game. Start or continue your save file and play!

| Key | What it does |
|---|---|
| `T` | Open in-game Archipelago chat (Enter sends, Esc closes, `!hint` supported) |
| `Esc` | Pause menu (includes the **Archipelago** connection, room log & check tracker window) |
| `F2` | Sticker Star Remaster controller/keyboard overlay (QoL options, Archipelago window, mini-map & progress) |
| `M` / `N` | Show or hide the room mini-map (on by default) / its icon legend. Checks still to do in the room wear the Archipelago logo, and the line under the map counts those left in the level |
| `Tab` | Hold to fast-forward |
| `F11` | Toggle fullscreen |

---

## Options

| Option | Default | What it does |
|---|:---:|---|
| `goal` | `defeat_bowser` | `defeat_bowser`: obtain `required_royal_stickers` and defeat Bowser in W6-3; `royal_sticker_hunt`: receive `required_royal_stickers` Royal Stickers; `comet_piece_hunt`: receive `required_comet_pieces` Comet Pieces from the pool; `sticker_museum`: donate all 96 Battle Stickers & 64 Things; `all_bosses`: defeat all 5 World Bosses and Bowser |
| `required_royal_stickers` | `5` | Royal Stickers needed to unlock World 6 / complete `royal_sticker_hunt` (1–5) |
| `required_comet_pieces` | `30` | Comet Pieces needed when `goal` is `comet_piece_hunt` (5–41) |
| `level_unlock_mode` | `world_keys` | `world_keys`: World 1 & Decalburg open, receive Surfshine Harbor + World 2–5 Unlock items; `level_keys`: receive 33 individual stage unlock items (a stage also needs the stages on the map path to it); `open_worlds`: Worlds 1–5 & Surfshine Harbor open immediately |
| `toadsanity` | `true` | Rescued Toads, Wiggler Segments & Enigmansion Boos are checks (37) |
| `doorsanity` | `true` | Opening Secret Doors with Secret Door stickers grants checks (36) |
| `puzzlesanity` | `true` | Paperize scrap cut-out puzzles (44) & peeling Bowser Tapes (51) are checks |
| `museumsanity` | `true` | All 160 Sticker Museum exhibit plaques (96 Battle + 64 Thing) are checks |
| `blocksanity` | `true` | Every `?` Block, Hidden Block & Paperize Upgrade Block is a check (411) |
| `stickersanity` | `true` | Every peelable wall/ground sticker across towns and stages is a check (413) |
| `coinsanity` | `true` | Freestanding field coins, 10-coin bricks & treasure chests are checks (349) |
| `trap_percentage` | `5` | Percentage of filler items replaced with harmless Traps (0–50%) |
| `starting_coins` | `150` | Extra coins granted at the start of your run (0–999) |
| `death_link` | `false` | Sync player deaths with other DeathLink players |

---

## Check breakdown (1,671 locations)

| Category | Count | Controlled By |
|---|---:|---|
| Comet Pieces (Stage & Secret Exits) | 41 | Always on |
| Bosses, Mini-Bosses & Kamek Fights | 18 | Always on |
| Things (3D Real-World Objects) | 64 | Always on |
| HP-Up Hearts | 16 | Always on |
| Field Scraps (Scrap Book Pieces) | 18 | Always on |
| Shops, Sling-a-Thing & Luigi Sightings | 13 | Always on |
| Rescued Toads, Wiggler Segments & Boos | 37 | `toadsanity` |
| Secret Doors | 36 | `doorsanity` |
| Paperize Spots & Bowser Tapes | 95 | `puzzlesanity` |
| Sticker Museum Exhibits (96 Battle + 64 Thing) | 160 | `museumsanity` |
| `?` Blocks, Hidden Blocks & Upgrade Blocks | 411 | `blocksanity` |
| Peelable Field Stickers | 413 | `stickersanity` |
| Field Coins, Coin Bricks & Chests | 349 | `coinsanity` |
| **Total Maximum Checks** | **1,671** | |

---

## Building from source

With Python 3.11+, Rust (`cargo`), and `pip install pillow pyinstaller`:

```sh
# 1. Package worlds/sticker_star into sticker_star.apworld
python tools/package_apworld.py

# 2. Run offline multiworld logic & fill verification across all goal/unlock combinations
python tools/test_apworld.py

# 3. Run the launcher directly from source (or build dist/SPMSS.AP.Launcher.exe)
python launcher/launcher.py
python launcher/build_launcher.py
```

To compile `zakuro.exe` with the built-in Archipelago client from scratch:
1. Clone [Zakuro `v0.2.33`](https://github.com/fearkov/zakuro) and apply the Sticker Star Remaster patch + `patch/zakuro-archipelago.patch`, and copy `ap_data.rs`, `archipelago.rs` and `ap_logo.blz` from `patch` into `crates/zakuro/src/games`, and `map_check.png` into its `map_icons` as `check.png` (or let `patch/build_zakuro.ps1` do all of it).
2. Run `cargo build --release -p zakuro` and place `target/release/zakuro.exe` in the repository root before running `python launcher/build_launcher.py`.

| Folder | What's in it |
|---|---|
| `worlds/sticker_star` | The Archipelago `.apworld` implementation (all 1,671 locations, 238 items, rules & options) |
| `patch` | Rust patch adding the built-in WebSocket Archipelago client, HUD feed, `T` chat & RAM bridge into Zakuro |
| `launcher` | The installer & multiworld launcher GUI (`launcher.py`, `ui.py`, `build_launcher.py`) |
| `tools` | `package_apworld.py`, `gen_rust_ap_data.py`, `test_apworld.py`, and ROM flag/placement analysis utilities |

---

## Notes

- **Early alpha.** All 1,671 flag/bitmask addresses are generated directly from the European (`CTR-P-AG5P`) `kdm_dispos_data.bin`, `kdm_item_data.bin`, `kdm_worldmap_data.bin`, and `SaveData` (`0x26B0`) layout, and verified against Archipelago fill rules across all goal and unlock modes. If you find a check or logic edge case during a run, please attach `%APPDATA%\zakuro\archipelago\archipelago.log` (connections, checks, goal and chat; read it before sharing) and [open an issue](https://github.com/Boi-027/SPMSSArchipelago/issues).
- Only the **European** version (`CTR-P-AG5P` / `00040000000A5F00`) is supported, matching the Sticker Star Remaster memory map.

## Credits

- [Zakuro](https://github.com/fearkov/zakuro) & [3dsrecomp](https://github.com/fearkov/3dsrecomp) by **fearkov** and the Sticker Star Remaster contributors for the native 3DS-to-PC recompilation runtime and QoL toolkit.
- [Archipelago](https://archipelago.gg) for the multiworld randomizer framework.
- Launcher design inspired by [3D Land Recompiled](https://github.com/Okxmir/super-mario-3d-land-recompiled) and [SM3DLArchipelago](https://github.com/Boi-027/SM3DLArchipelago).
- *Paper Mario: Sticker Star* is a trademark and copyright of Nintendo. This project is an unofficial fan randomizer and contains no copyrighted Nintendo code or assets.
