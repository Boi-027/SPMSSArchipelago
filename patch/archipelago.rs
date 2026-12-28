//! Built-in Archipelago Multiworld Client, Chat, HUD Feed, and Save Memory Sync for Paper Mario: Sticker Star.
//! Connects directly from inside Zakuro (no external Python client window needed!), reads/writes the live
//! 9,904-byte SaveData block in emulated 3DS RAM, draws colour-coded item/chat toasts in the bottom-left corner,
//! opens an in-game chat box on `T`, and provides a full Archipelago connection & tracker window in the Esc menu & F2.

use std::collections::{BTreeSet, HashMap, VecDeque};
use std::io::Write;
use std::path::PathBuf;
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};

use egui::{Align2, Color32, RichText, Vec2};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tungstenite::Message;
use zakuro_core::System;

use super::ap_data::{
    ApItem, ApItemKind, ApLoc, Trigger, AP_ITEMS, AP_LOCATIONS, ARRIVAL_FLAGS, FLAG_MUSEUM_ALL, FLAG_MUSEUM_BTL, FLAG_MUSEUM_THG,
    FLAG_PARADE_SEEN, HEARTS, KEY_STICKERS, MAP_EDGES, MAP_NODES, ROYAL_GFLAGS, SCRAP_ROOMS, THINGS_INFO,
};
use super::sticker_star::{base as find_save_base, code_recheck, ALBUM, SAVE_SIZE};

const GAME_NAME: &str = "Paper Mario: Sticker Star";

// SaveData offsets inside the 9,904-byte block
const OFF_PLAY_TIME: usize = 0x1C;
const OFF_AREA: usize = 0x48;
const OFF_MAP: usize = 0x58;
const OFF_COINS: usize = 0x148;
const OFF_HP: usize = 0x14C;
const OFF_MAX_HP: usize = 0x150;
const OFF_ROYAL_MASK: usize = 0x180;
const OFF_SCRAPBOOK: usize = 0x6E0;
const OFF_PAGES: usize = 0xD24;
const OFF_THINGS_LIST: usize = 0xD58;
const OFF_THINGS_COUNT: usize = 0xE58;
const OFF_THINGS_MASK: usize = 0xE60;
const OFF_GS_BYTES: usize = 0x1A04;
const OFF_GAME_FLAGS: usize = 0x1B44;
const OFF_AREA_FLAGS: usize = 0x1E04;

/// SaveLedger's place, in global flags 2272..2383: the game names none of 1446..2559
const OFF_LEDGER: usize = 0x1C60;
const LEDGER_SIZE: usize = 14;

/// the Scrap Book comes right after
const MAX_PAGES: u32 = 8;
const PAGE_STRIDE: usize = 0xA0;
const SLOTS_PER_PAGE: usize = 15;
const SLOT_GONE: u16 = 0x3FFF;
const SLOT_USED: u16 = 0x4000;
const PAGE_WIDE: i16 = 250;
const PAGE_HIGH: i16 = 150;

const STICKER_SIZE: [u8; 194] = [
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 2, 2, 2, 2, 2, 2, 3, 4, 3, 4, 2, 2, 2, 3, 4, 2, 3, 4, 2, 2, 2, 3,
    4, 2, 3, 4, 2, 2, 2, 2, 3, 4, 2, 2, 2, 3, 4, 2, 2, 2, 3, 4, 2, 2, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2,
    3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 3, 4, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2,
    3, 3, 2, 2, 2, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 4, 2, 3, 2, 3, 4, 4, 3, 2, 3, 4, 4, 2, 4, 3, 4, 4, 3, 2, 2, 4,
    3, 2, 3, 4, 2, 3, 4, 2, 3, 4, 3, 4, 2, 4, 3, 4, 2, 3, 4, 3, 2, 4, 2, 3, 4, 4, 2, 3, 4, 4, 3, 2, 4, 4, 2, 4, 2, 3,
    4, 2, 4, 3,
];

fn scrap_dims(item_id: u16) -> (i16, i16) {
    match item_id {
        0x111 => (50, 50),
        0x112 | 0x11A | 0x11B | 0x138 => (125, 50),
        0x113 => (125, 75),
        0x11C => (100, 50),
        0x114 | 0x11D | 0x11E | 0x125 | 0x136 => (75, 75),
        0x145 => (125, 125),
        _ => (100, 100),
    }
}

fn sticker_dims(item_id: u16) -> (i16, i16) {
    let idx = usize::from(item_id & 0x3FFF);
    let u = STICKER_SIZE.get(idx).copied().filter(|&n| n > 0).unwrap_or(2);
    let px = i16::from(u) * 25;
    (px, px)
}

#[derive(Clone, Debug)]
pub struct FeedSpan {
    pub text: String,
    pub color: Color32,
}

#[derive(Clone, Debug)]
pub struct FeedLine {
    pub spans: Vec<FeedSpan>,
    pub at: Instant,
}

impl FeedLine {
    fn plain(text: impl Into<String>, color: Color32) -> Self {
        Self { spans: vec![FeedSpan { text: text.into(), color }], at: Instant::now() }
    }
}

#[derive(Clone, Debug)]
struct NetItem {
    item: i64,
    location: i64,
    player: i64,
    flags: u32,
}

enum WsOut {
    Checks(Vec<i64>),
    Say(String),
    Goal,
    Death(String),
    UpdateDeathLink(bool),
    Disconnect,
}

enum WsIn {
    Status(ConnState, String),
    Connected {
        slot: i64,
        seed_key: String,
        slot_data: HashMap<String, i64>,
        checked: Vec<i64>,
        missing: Vec<i64>,
        players: HashMap<i64, String>,
    },
    Items {
        index: usize,
        items: Vec<NetItem>,
    },
    RoomChecked(Vec<i64>),
    Feed(Vec<FeedSpan>),
    DeathLink(String),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ConnState {
    Disconnected,
    Connecting,
    Connected,
}

/// What this seed's checks came to, kept between sessions. What the save was given is in the save (SaveLedger).
#[derive(Default, Serialize, Deserialize)]
#[serde(default)]
struct LocalSlotState {
    locally_checked: Vec<i64>,
    /// not "goal_reached": up to v0.2.3 that was also set in Decalburg's plaza
    #[serde(rename = "goal_done")]
    goal_reached: bool,
}

/// What this save file has been given. It lives in the save itself, so quitting without saving, or starting another
/// file, rolls it back together with the items. Same layout as SaveLedger in worlds/sticker_star/memory_bridge.py.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
struct SaveLedger {
    /// the seed & slot it's for, never 0
    tag: u32,
    /// how far into the received items each lane is (see item_lane); the sticker lanes wait for album space
    /// without holding up lane 0
    cursors: [u16; 3],
    /// stickers already placed from the Secret Door pack lane 1 is at
    pack_placed: u8,
    coins_granted: bool,
    /// bit per HEARTS entry whose vanilla +5 HP was taken back
    hearts_taken: u16,
}

impl SaveLedger {
    /// the save's ledger, none when it was never used w/ this seed
    fn read(save: &[u8], tag: u32) -> Option<Self> {
        let at = |i: usize| u16::from_le_bytes([save[OFF_LEDGER + i], save[OFF_LEDGER + i + 1]]);
        (read_u32(save, OFF_LEDGER) == tag).then(|| Self {
            tag,
            cursors: [at(4), at(6), at(8)],
            pack_placed: save[OFF_LEDGER + 10],
            coins_granted: save[OFF_LEDGER + 11] != 0,
            hearts_taken: at(12),
        })
    }

    fn to_bytes(self) -> [u8; LEDGER_SIZE] {
        let mut raw = [0u8; LEDGER_SIZE];
        raw[0..4].copy_from_slice(&self.tag.to_le_bytes());
        for (i, cursor) in self.cursors.iter().enumerate() {
            raw[4 + i * 2..6 + i * 2].copy_from_slice(&cursor.to_le_bytes());
        }
        raw[10] = self.pack_placed;
        raw[11] = u8::from(self.coins_granted);
        raw[12..14].copy_from_slice(&self.hearts_taken.to_le_bytes());
        raw
    }
}

/// FNV-1a of the seed & slot, never 0 (a save with no ledger)
fn seed_tag(seed_key: &str) -> u32 {
    seed_key.bytes().fold(0x811C_9DC5u32, |h, b| (h ^ u32::from(b)).wrapping_mul(0x0100_0193)).max(1)
}

/// Which SaveLedger cursor an item goes by: 0 needs no album space, 1 key stickers, 2 other stickers
fn item_lane(it: &ApItem) -> usize {
    match it.kind {
        ApItemKind::DoorPack => 1,
        ApItemKind::Sticker if KEY_STICKERS.contains(&(it.payload as u16)) => 1,
        ApItemKind::Sticker => 2,
        _ => 0,
    }
}

#[derive(Default, Serialize, Deserialize)]
struct SavedConnPrefs {
    server: String,
    slot: String,
}

pub struct ApManager {
    pub server: String,
    pub slot_name: String,
    pub password: String,
    pub window_open: bool,
    pub chat_open: bool,
    pub chat_focus_Next: bool,
    pub chat_input: String,
    pub conn_state: ConnState,
    pub status_msg: String,
    /// the server & slot of seed_key, which stays after a disconnect so checks are still noted
    session: (String, String),

    tx: Option<Sender<WsOut>>,
    rx: Option<Receiver<WsIn>>,

    my_slot: i64,
    seed_key: String,
    slot_data: HashMap<String, i64>,
    players: HashMap<i64, String>,
    checked_locations: BTreeSet<i64>,
    missing_locations: BTreeSet<i64>,
    items_received: Vec<NetItem>,

    local: LocalSlotState,
    force_resync: bool,
    goal_sent: bool,
    last_hp: u32,
    death_sent_for_zero: bool,
    /// the received Things taken away while in their room, so the vanilla pickup shows
    things_lent: BTreeSet<u8>,
    /// how many received items need no album space and are in the save, as last seen
    items_in_save: usize,
    items_waiting: usize,

    pub log_lines: VecDeque<FeedLine>,
    frame_counter: u64,
    /// a save file is being played, not the title screen
    in_save: bool,
    stickers: Option<StickerTables>,
    auto_started: bool,
}

impl Default for ApManager {
    fn default() -> Self {
        let prefs = load_prefs();
        let mut server = prefs.server;
        if server.is_empty() {
            server = "archipelago.gg:38281".to_owned();
        }
        let mut slot_name = prefs.slot;
        let mut password = String::new();
        let mut auto_connect = false;

        if let Ok(env_srv) = std::env::var("SPMSS_AP_SERVER") {
            if !env_srv.trim().is_empty() {
                server = env_srv.trim().to_owned();
            }
        }
        if let Ok(env_slot) = std::env::var("SPMSS_AP_SLOT") {
            if !env_slot.trim().is_empty() {
                slot_name = env_slot.trim().to_owned();
                auto_connect = std::env::var("SPMSS_AP_CONNECT").ok().as_deref() == Some("1");
            }
        }
        if let Ok(env_pw) = std::env::var("SPMSS_AP_PASSWORD") {
            password = env_pw;
        }

        let mut mgr = Self {
            server,
            slot_name,
            password,
            window_open: false,
            chat_open: false,
            chat_focus_Next: false,
            chat_input: String::new(),
            conn_state: ConnState::Disconnected,
            status_msg: "Not connected".to_owned(),
            session: Default::default(),
            tx: None,
            rx: None,
            my_slot: 0,
            seed_key: String::new(),
            slot_data: HashMap::new(),
            players: HashMap::new(),
            checked_locations: BTreeSet::new(),
            missing_locations: BTreeSet::new(),
            items_received: Vec::new(),
            local: LocalSlotState::default(),
            force_resync: false,
            goal_sent: false,
            last_hp: 20,
            death_sent_for_zero: false,
            things_lent: BTreeSet::new(),
            items_in_save: 0,
            items_waiting: 0,
            log_lines: VecDeque::new(),
            frame_counter: 0,
            in_save: false,
            stickers: None,
            auto_started: !auto_connect,
        };
        if auto_connect {
            mgr.connect();
        }
        mgr
    }
}

fn state_dir() -> PathBuf {
    let base = std::env::var_os("APPDATA").map_or_else(|| PathBuf::from("."), PathBuf::from);
    let dir = base.join("zakuro").join("archipelago");
    let _ = std::fs::create_dir_all(&dir);
    dir
}

/// adds a line to archipelago.log, which stays between starts (zakuro.log only has the last two)
fn note(line: &str) {
    let path = state_dir().join("archipelago.log");
    if std::fs::metadata(&path).is_ok_and(|file| file.len() > 2_000_000) {
        let _ = std::fs::rename(&path, path.with_extension("old.log"));
    }
    if let Ok(mut file) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(file, "{} {line}", crate::qol::remaster::stamp(std::time::SystemTime::now()));
    }
}

fn load_prefs() -> SavedConnPrefs {
    std::fs::read_to_string(state_dir().join("connection.json"))
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

fn save_prefs(server: &str, slot: &str) {
    let p = SavedConnPrefs { server: server.to_owned(), slot: slot.to_owned() };
    if let Ok(txt) = serde_json::to_string_pretty(&p) {
        let _ = std::fs::write(state_dir().join("connection.json"), txt);
    }
}

fn item_by_code(code: i64) -> Option<&'static ApItem> {
    AP_ITEMS.binary_search_by_key(&code, |it| it.code).ok().map(|idx| &AP_ITEMS[idx])
}

/// the level a room is part of, as the checks name it
fn level_of(room: &str) -> String {
    let level = room.split('_').take(2).collect::<Vec<_>>().join("_").to_ascii_lowercase();
    if matches!(level.as_str(), "mac_m" | "mac_mb" | "mac_mr") { "mac_1".to_owned() } else { level }
}

/// the checks still open in a room's level, for the mini map
pub fn open_checks(room: &str) -> Vec<&'static ApLoc> {
    let level = level_of(room);
    let ap = global().lock().unwrap_or_else(std::sync::PoisonError::into_inner);
    AP_LOCATIONS.iter().filter(|loc| loc.level == level && ap.missing_locations.contains(&loc.id)).collect()
}

/// the check a thing placed in a room is, by its flag; Things and Luigi have none, so by their room and type
pub fn placed_check(open: &[&'static ApLoc], room: &str, sort: &str, flag: i32) -> Option<&'static ApLoc> {
    open.iter().copied().find(|loc| match loc.trigger {
        Trigger::GFlag([_]) if sort == "LUIGI_P" => loc.name.contains("Peel Luigi") && loc.name.contains(&format!("({room})")),
        Trigger::GFlag(bits) | Trigger::AFlag(_, bits) => bits.iter().any(|&bit| i32::from(bit) == flag),
        Trigger::ThingBit(_, at) => {
            let plain = |name: &str| name.to_ascii_lowercase().replace([' ', '_', '-'], "");
            let thing = plain(loc.name.split_once("Thing: ").map_or("", |(_, name)| name));
            let one = AP_LOCATIONS.iter().filter(|other| matches!(other.trigger, Trigger::ThingBit(_, room) if room == at)).count() == 1;
            room.starts_with(at)
                && sort.strip_prefix("REAL_").is_some_and(|kind| one || thing.starts_with(&if kind == "FRIDGE" { "refrigerator".to_owned() } else { plain(kind) }))
        }
    })
}

fn loc_name_by_id(id: i64) -> &'static str {
    let idx = (id - 77440001) as usize;
    AP_LOCATIONS.get(idx).filter(|l| l.id == id).map_or("Unknown Location", |l| l.name)
}

impl ApManager {
    pub fn push_feed(&mut self, line: FeedLine) {
        note(&line.spans.iter().map(|span| span.text.as_str()).collect::<String>());
        if self.log_lines.len() >= 150 {
            self.log_lines.pop_front();
        }
        self.log_lines.push_back(line);
    }

    pub fn connect(&mut self) {
        self.disconnect();
        let srv = self.server.trim().to_owned();
        let slot = self.slot_name.trim().to_owned();
        let pw = self.password.clone();
        if srv.is_empty() || slot.is_empty() {
            self.status_msg = "Enter both Server and Slot name.".to_owned();
            return;
        }
        save_prefs(&srv, &slot);
        if self.session != (srv.clone(), slot.clone()) {
            self.session = (srv.clone(), slot.clone());
            self.seed_key.clear();
        }
        self.conn_state = ConnState::Connecting;
        self.status_msg = format!("Connecting to {srv} as {slot}…");
        self.push_feed(FeedLine::plain(format!("Connecting to {srv} as {slot}…"), Color32::from_rgb(184, 200, 250)));

        let (tx_out, rx_out) = channel::<WsOut>();
        let (tx_in, rx_in) = channel::<WsIn>();
        self.tx = Some(tx_out);
        self.rx = Some(rx_in);

        std::thread::spawn(move || ws_worker(srv, slot, pw, rx_out, tx_in));
    }

    pub fn disconnect(&mut self) {
        if let Some(tx) = self.tx.take() {
            let _ = tx.send(WsOut::Disconnect);
        }
        self.rx = None;
        self.conn_state = ConnState::Disconnected;
        self.status_msg = "Disconnected".to_owned();
    }

    pub fn open_chat(&mut self) {
        self.chat_open = true;
        self.chat_focus_Next = true;
    }

    fn load_local_slot_state(&mut self) {
        if self.seed_key.is_empty() {
            return;
        }
        let path = state_dir().join(format!("slot_{}.json", self.seed_key));
        self.local = std::fs::read_to_string(path).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default();
    }

    fn save_local_slot_state(&self) {
        if self.seed_key.is_empty() {
            return;
        }
        let path = state_dir().join(format!("slot_{}.json", self.seed_key));
        if let Ok(txt) = serde_json::to_string(&self.local) {
            let _ = std::fs::write(path, txt);
        }
    }

    pub fn summary_counts(&self) -> (usize, usize) {
        let done = self.checked_locations.len();
        let total = done + self.missing_locations.len();
        (done, total)
    }

    pub fn level_counts(&self, level_prefix: &str) -> (usize, usize) {
        let mut done = 0usize;
        let mut total = 0usize;
        let has_server_set = !self.checked_locations.is_empty() || !self.missing_locations.is_empty();
        for loc in &AP_LOCATIONS {
            if loc.level != level_prefix {
                continue;
            }
            if has_server_set {
                if self.checked_locations.contains(&loc.id) {
                    done += 1;
                    total += 1;
                } else if self.missing_locations.contains(&loc.id) {
                    total += 1;
                }
            } else {
                total += 1;
            }
        }
        (done, total)
    }

    fn connected_status(&self) -> String {
        if !self.in_save {
            return "Connected · Load a save file or start a new one".to_owned();
        }
        let (done, total) = self.summary_counts();
        format!("Connected · {done}/{total} checks")
    }

    /// Every frame, on the title screen too; the save is only touched while a file is being played (`in_save`)
    pub fn tick_game(&mut self, system: &mut System, in_save: bool) {
        self.frame_counter += 1;
        if self.in_save != in_save {
            self.in_save = in_save;
            if self.conn_state == ConnState::Connected {
                self.status_msg = self.connected_status();
            }
        }
        if !self.auto_started {
            self.auto_started = true;
            self.connect();
        }

        // 1. Drain incoming WebSocket events
        let mut incoming = Vec::new();
        let mut disconnected = false;
        if let Some(rx) = &self.rx {
            while let Ok(ev) = rx.try_recv() {
                incoming.push(ev);
            }
        }
        for ev in incoming {
            match ev {
                WsIn::Status(st, msg) => {
                    self.conn_state = st;
                    self.status_msg = msg.clone();
                    let col = if st == ConnState::Disconnected { Color32::from_rgb(240, 140, 130) } else { Color32::from_rgb(184, 200, 250) };
                    self.push_feed(FeedLine::plain(msg, col));
                    if st == ConnState::Disconnected {
                        disconnected = true;
                    }
                }
                WsIn::Connected { slot, seed_key, slot_data, checked, missing, players } => {
                    self.conn_state = ConnState::Connected;
                    self.my_slot = slot;
                    if self.seed_key != seed_key {
                        self.items_received.clear();
                        self.things_lent.clear();
                    }
                    self.seed_key = seed_key;
                    self.goal_sent = false;
                    self.slot_data = slot_data;
                    self.players = players;
                    self.checked_locations = checked.into_iter().collect();
                    self.missing_locations = missing.into_iter().collect();
                    self.load_local_slot_state();
                    for &lid in &self.local.locally_checked {
                        if self.missing_locations.remove(&lid) {
                            self.checked_locations.insert(lid);
                        }
                    }
                    // Send any offline checks immediately on reconnect!
                    if !self.local.locally_checked.is_empty() {
                        if let Some(tx) = &self.tx {
                            let _ = tx.send(WsOut::Checks(self.local.locally_checked.clone()));
                        }
                    }
                    if self.slot_data.get("death_link").copied().unwrap_or(0) != 0 {
                        if let Some(tx) = &self.tx {
                            let _ = tx.send(WsOut::UpdateDeathLink(true));
                        }
                    }
                    self.force_resync = true;
                    note(&format!("v{}, seed {}, options {:?}", std::env::var("SPMSS_AP_VERSION").unwrap_or_default(), self.seed_key, self.slot_data));
                    let (done, total) = self.summary_counts();
                    self.status_msg = self.connected_status();
                    self.push_feed(FeedLine::plain(
                        format!("Connected to Archipelago! ({done}/{total} checks complete)"),
                        Color32::from_rgb(114, 190, 156),
                    ));
                }
                WsIn::Items { index, items } => {
                    if index == 0 {
                        self.items_received.clear();
                    }
                    if index <= self.items_received.len() {
                        self.items_received.truncate(index);
                        self.items_received.extend(items);
                    }
                }
                WsIn::RoomChecked(locs) => {
                    for lid in locs {
                        if self.missing_locations.remove(&lid) {
                            self.checked_locations.insert(lid);
                        }
                    }
                    if self.conn_state == ConnState::Connected {
                        self.status_msg = self.connected_status();
                    }
                }
                WsIn::Feed(spans) => {
                    self.push_feed(FeedLine { spans, at: Instant::now() });
                }
                WsIn::DeathLink(src) => {
                    self.push_feed(FeedLine::plain(format!("DeathLink from {src}!"), Color32::from_rgb(240, 140, 130)));
                    let base = if in_save { find_save_base(system) } else { 0 };
                    if base != 0 {
                        let mut save = vec![0u8; SAVE_SIZE];
                        system.memory.read_bytes(base, &mut save);
                        if is_in_gameplay(&save) {
                            self.death_sent_for_zero = true;
                            system.memory.write_bytes(base + OFF_HP as u32, &0u32.to_le_bytes());
                        }
                    }
                }
            }
        }
        if disconnected {
            self.tx = None;
            self.rx = None;
        }

        if self.frame_counter % 15 == 0 && !self.seed_key.is_empty() {
            self.show_check_stickers(system, in_save);
        }

        // Poll game memory every 15 frames (~4x per second), also while disconnected from a seed
        if !in_save || self.frame_counter % 15 != 0 || self.seed_key.is_empty() {
            return;
        }

        let base = find_save_base(system);
        if base == 0 {
            return;
        }
        let mut save = vec![0u8; SAVE_SIZE];
        system.memory.read_bytes(base, &mut save);
        if !is_in_gameplay(&save) {
            return;
        }

        // 2. What this save has been given so far
        let tag = seed_tag(&self.seed_key);
        let stored = SaveLedger::read(&save, tag);
        let mut ledger = stored.unwrap_or_else(|| SaveLedger {
            tag,
            // hearts from before this seed stay
            hearts_taken: (0..HEARTS.len()).filter(|&i| heart_got(&save, i)).fold(0, |bits, i| bits | 1 << i),
            ..Default::default()
        });
        if ledger.cursors.iter().any(|&at| usize::from(at) > self.items_received.len()) {
            return; // the server hasn't sent the items yet
        }
        if !ledger.coins_granted {
            let sc = self.slot_data.get("starting_coins").copied().unwrap_or(0) as i32;
            add_coins(system, base, &mut save, sc);
            ledger.coins_granted = true;
        }

        // 3. Resync permanent unlocks on connect
        if self.force_resync {
            self.things_lent.clear();
            for i in 0..usize::from(ledger.cursors[0]) {
                apply_item(system, base, &mut save, self.items_received[i].item, &mut ledger, true);
            }
            self.force_resync = false;
        }

        // 4. Scan all 1,671 check locations, before new items: a Thing just picked up isn't taken for one just received
        let granted = self.granted(&ledger);
        let new_checks = self.scan_locations(system, base, &mut save, &granted);
        self.take_back_vanilla_rewards(system, base, &mut save, &mut ledger, &granted);

        // 5. Apply newly received items, and the stickers there's album space for now
        for lane in 0..ledger.cursors.len() {
            while let Some(ni) = self.items_received.get(usize::from(ledger.cursors[lane])) {
                let code = ni.item;
                if item_by_code(code).is_some_and(|it| item_lane(it) == lane)
                    && !apply_item(system, base, &mut save, code, &mut ledger, false)
                {
                    break;
                }
                ledger.cursors[lane] += 1;
            }
        }
        let waiting = (1..ledger.cursors.len())
            .map(|lane| {
                let left = &self.items_received[usize::from(ledger.cursors[lane])..];
                left.iter().filter(|ni| item_by_code(ni.item).is_some_and(|it| item_lane(it) == lane)).count()
            })
            .sum();
        if waiting > self.items_waiting {
            self.push_feed(FeedLine::plain(
                format!("Album full! {waiting} sticker item(s) wait until space opens."),
                Color32::from_rgb(233, 196, 106),
            ));
        }
        self.items_waiting = waiting;
        self.items_in_save = usize::from(ledger.cursors[0]);

        self.apply_world_map_unlocks(system, base, &mut save);
        if stored != Some(ledger) {
            let raw = ledger.to_bytes();
            save[OFF_LEDGER..OFF_LEDGER + LEDGER_SIZE].copy_from_slice(&raw);
            system.memory.write_bytes(base + OFF_LEDGER as u32, &raw);
        }

        // 6. Note the checks, and send them now or on the next connect
        let connected = self.conn_state == ConnState::Connected;
        if !new_checks.is_empty() {
            for &lid in &new_checks {
                note(&format!("check in {}: {}", read_cstr(&save, OFF_MAP, 16), loc_name_by_id(lid)));
                self.missing_locations.remove(&lid);
                self.checked_locations.insert(lid);
                if !self.local.locally_checked.contains(&lid) {
                    self.local.locally_checked.push(lid);
                }
            }
            self.save_local_slot_state();
            if connected {
                self.status_msg = self.connected_status();
                if let Some(tx) = &self.tx {
                    let _ = tx.send(WsOut::Checks(new_checks));
                }
            }
        }

        // 7. DeathLink check
        let hp = read_u32(&save, OFF_HP);
        if connected && self.slot_data.get("death_link").copied().unwrap_or(0) != 0 {
            if hp == 0 && self.last_hp > 0 && !self.death_sent_for_zero {
                self.death_sent_for_zero = true;
                if let Some(tx) = &self.tx {
                    let me = self.players.get(&self.my_slot).cloned().unwrap_or_else(|| self.slot_name.clone());
                    let _ = tx.send(WsOut::Death(format!("{me} crumpled in Sticker Star!")));
                }
            } else if hp > 0 {
                self.death_sent_for_zero = false;
            }
        }
        self.last_hp = hp;

        // 8. Goal completion check
        if !self.local.goal_reached && self.is_goal_complete(&save) {
            self.local.goal_reached = true;
            self.save_local_slot_state();
            note(&format!(
                "goal {:?} reached in {}, ending seen: {}",
                self.slot_data.get("goal"),
                read_cstr(&save, OFF_MAP, 16),
                get_flag(&save, i32::from(FLAG_PARADE_SEEN))
            ));
            self.push_feed(FeedLine::plain("GOAL COMPLETED!", Color32::from_rgb(114, 190, 156)));
        }
        if self.local.goal_reached && !self.goal_sent && connected {
            if let Some(tx) = &self.tx {
                self.goal_sent = tx.send(WsOut::Goal).is_ok();
            }
        }
    }

    /// (kind, payload) of the items this save has been given (those needing no album space)
    fn granted(&self, ledger: &SaveLedger) -> Vec<(ApItemKind, i32)> {
        let upto = usize::from(ledger.cursors[0]).min(self.items_received.len());
        self.items_received[..upto].iter().filter_map(|ni| item_by_code(ni.item)).map(|it| (it.kind, it.payload)).collect()
    }

    /// whether the location's in this seed
    fn in_seed(&self, id: i64) -> bool {
        self.missing_locations.contains(&id) || self.checked_locations.contains(&id)
    }

    /// What a check's vanilla pickup gave is the multiworld's to give. Things and Scraps go once Mario has left the
    /// pickup's room, and Royal Stickers on the World Map, so no pickup scene is running.
    fn take_back_vanilla_rewards(
        &self,
        system: &mut System,
        base: u32,
        save: &mut [u8],
        ledger: &mut SaveLedger,
        granted: &[(ApItemKind, i32)],
    ) {
        let mp = read_cstr(save, OFF_MAP, 16).to_ascii_lowercase();
        for (i, &(id, _)) in HEARTS.iter().enumerate() {
            if self.in_seed(id) && ledger.hearts_taken & 1 << i == 0 && heart_got(save, i) {
                add_max_hp(system, base, save, -5);
                ledger.hearts_taken |= 1 << i;
            }
        }
        for loc in &AP_LOCATIONS {
            let Trigger::ThingBit(bit, room) = loc.trigger else { continue };
            if self.in_seed(loc.id) && !granted.contains(&(ApItemKind::Thing, i32::from(bit))) && !mp.starts_with(room) {
                set_thing_bit(system, base, save, bit, false);
                remove_thing(system, base, save, bit);
            }
        }
        for (id, room) in SCRAP_ROOMS {
            if !granted.contains(&(ApItemKind::Scrap, i32::from(id))) && !mp.starts_with(room) {
                remove_scrap(system, base, save, id);
            }
        }
        if mp == "wld" {
            let mask = (0..5).filter(|&bit| granted.contains(&(ApItemKind::Royal, bit + 1))).fold(0u32, |mask, bit| mask | 1 << bit);
            set_royal_mask(system, base, save, read_u32(save, OFF_ROYAL_MASK) & !0x1F | mask);
        }
    }

    /// Opens exactly the map paths the received items unlock, and closes any the story opened (open_nodes and
    /// map_flags in worldmap.py)
    fn apply_world_map_unlocks(&self, system: &mut System, base: u32, save: &mut [u8]) {
        let received: BTreeSet<&str> = self.items_received.iter().filter_map(|ni| item_by_code(ni.item)).map(|it| it.name).collect();
        let nodes = open_nodes(
            self.slot_data.get("level_unlock_mode").copied().unwrap_or(0),
            &received,
            self.slot_data.get("required_royal_stickers").copied().unwrap_or(5),
        );
        for (bit, a, b) in MAP_EDGES {
            set_gflag(system, base, save, bit, nodes.contains(a) && nodes.contains(b));
        }
        for (node, bit) in ARRIVAL_FLAGS {
            if nodes.contains(node) {
                set_gflag(system, base, save, bit, true);
            }
        }
    }

    fn scan_locations(&mut self, system: &mut System, base: u32, save: &mut [u8], granted: &[(ApItemKind, i32)]) -> Vec<i64> {
        let mp = read_cstr(save, OFF_MAP, 16).to_ascii_lowercase();
        let cur_lvl = level_of(&mp);

        let is_granted = |bit: u8| granted.contains(&(ApItemKind::Thing, i32::from(bit)));
        for loc in &AP_LOCATIONS {
            let Trigger::ThingBit(bit, room) = loc.trigger else { continue };
            // he left without picking it up
            if !mp.starts_with(room) && self.things_lent.remove(&bit) && is_granted(bit) {
                set_thing_bit(system, base, save, bit, true);
            }
        }
        let mut newly = Vec::new();

        for loc in &AP_LOCATIONS {
            if !self.missing_locations.contains(&loc.id) {
                continue;
            }
            let hit = match loc.trigger {
                Trigger::GFlag(bits) => bits.iter().any(|&b| get_flag(save, i32::from(b))),
                Trigger::AFlag(lvl, bits) => cur_lvl == lvl && bits.iter().any(|&b| get_flag(save, i32::from(b))),
                // just picked up; it stays the multiworld's to give
                Trigger::ThingBit(bit, _) if !is_granted(bit) => {
                    let got = get_thing_bit(save, bit);
                    set_thing_bit(system, base, save, bit, false);
                    got
                }
                // the game only shows a Thing Mario doesn't own, so his is taken away while he's in its room
                Trigger::ThingBit(bit, room) if mp.starts_with(room) => {
                    if self.things_lent.insert(bit) {
                        set_thing_bit(system, base, save, bit, false);
                        false
                    } else {
                        let got = get_thing_bit(save, bit);
                        if got {
                            self.things_lent.remove(&bit);
                        }
                        got
                    }
                }
                Trigger::ThingBit(..) => false,
            };
            if hit {
                newly.push(loc.id);
            }
        }
        newly
    }

    fn is_goal_complete(&self, save: &[u8]) -> bool {
        let goal = self.slot_data.get("goal").copied().unwrap_or(0);
        let mp = read_cstr(save, OFF_MAP, 16).to_ascii_lowercase();
        // mac_1_50 is the scene before the credits; mac_1_f is only Decalburg's plaza
        let bowser_beaten = get_flag(save, i32::from(FLAG_PARADE_SEEN))
            || mp == "mac_1_50"
            || (mp == "w6_bos_04" && save.get(OFF_GS_BYTES + 186).copied() == Some(6));

        match goal {
            0 => bowser_beaten,
            1 => {
                let req = self.slot_data.get("required_royal_stickers").copied().unwrap_or(5);
                let got = self.items_received.iter().filter(|ni| item_by_code(ni.item).is_some_and(|it| it.kind == ApItemKind::Royal)).count() as i64;
                got >= req
            }
            2 => {
                let req = self.slot_data.get("required_comet_pieces").copied().unwrap_or(30);
                let got = self.items_received.iter().filter(|ni| item_by_code(ni.item).is_some_and(|it| it.kind == ApItemKind::Comet)).count() as i64;
                got >= req
            }
            3 => {
                get_flag(save, i32::from(FLAG_MUSEUM_ALL))
                    || (get_flag(save, i32::from(FLAG_MUSEUM_BTL)) && get_flag(save, i32::from(FLAG_MUSEUM_THG)))
                    || ((771..771 + 96).all(|b| get_flag(save, b)) && (891..891 + 64).all(|b| get_flag(save, b)))
            }
            4 => ROYAL_GFLAGS.iter().all(|&b| get_flag(save, i32::from(b))) && bowser_beaten,
            _ => false,
        }
    }

    /// Draws top-left clickable Archipelago HUD button, bottom-left colour-coded message feed, `T` chat box, and the Archipelago window!
    pub fn draw_ui(&mut self, ctx: &egui::Context, in_game: bool, current_map: &str, left_offset: f32) {
        // 0. Always-visible top-left Archipelago Multiworld pill button (right next to FPS, just like SM3DL!)
        if in_game {
            let (dot_col, pill_text) = match self.conn_state {
                ConnState::Connected if !self.in_save => {
                    (Color32::from_rgb(114, 190, 156), "Archipelago · Connected! Load a save file or start a new one".to_owned())
                }
                ConnState::Connected => {
                    let (done, total) = self.summary_counts();
                    (Color32::from_rgb(114, 190, 156), format!("Archipelago · {done}/{total}"))
                }
                ConnState::Connecting => (Color32::from_rgb(233, 196, 106), "Archipelago · Connecting…".to_owned()),
                ConnState::Disconnected => (Color32::from_rgb(184, 200, 250), "Archipelago".to_owned()),
            };
            egui::Area::new(egui::Id::new("ap_top_button"))
                .fixed_pos(egui::pos2(left_offset, 8.0))
                .order(egui::Order::Foreground)
                .show(ctx, |ui| {
                    let btn_bg = if self.window_open {
                        Color32::from_rgba_unmultiplied(47, 60, 104, 235)
                    } else {
                        Color32::from_rgba_unmultiplied(24, 26, 33, 215)
                    };
                    let mut job = egui::text::LayoutJob::default();
                    job.append(
                        "● ",
                        0.0,
                        egui::TextFormat {
                            font_id: egui::FontId::proportional(13.0),
                            color: dot_col,
                            ..Default::default()
                        },
                    );
                    job.append(
                        &pill_text,
                        0.0,
                        egui::TextFormat {
                            font_id: egui::FontId::proportional(13.0),
                            color: Color32::from_rgb(241, 242, 244),
                            ..Default::default()
                        },
                    );
                    if ui
                        .add(egui::Button::new(job).fill(btn_bg).corner_radius(6.0))
                        .on_hover_text("Open Archipelago Multiworld connection, tracker & chat (or press T to chat)")
                        .clicked()
                    {
                        self.window_open = !self.window_open;
                    }
                });
        }

        // 1. Bottom-left live feed (recent lines in the last 9 seconds, or last 10 lines while chat is open)
        if in_game {
            let recent: Vec<(f32, &FeedLine)> = self
                .log_lines
                .iter()
                .rev()
                .take(if self.chat_open { 10 } else { 6 })
                .filter_map(|line| {
                    let age = line.at.elapsed().as_secs_f32();
                    if self.chat_open {
                        Some((1.0, line))
                    } else if age < 8.5 {
                        let alpha = if age > 7.0 { ((8.5 - age) / 1.5).clamp(0.0, 1.0) } else { 1.0 };
                        Some((alpha, line))
                    } else {
                        None
                    }
                })
                .collect();

            if !recent.is_empty() || self.chat_open {
                let y_off = if self.chat_open { -52.0 } else { -14.0 };
                egui::Area::new(egui::Id::new("ap_hud_feed"))
                    .anchor(Align2::LEFT_BOTTOM, Vec2::new(14.0, y_off))
                    .order(egui::Order::Foreground)
                    .interactable(false)
                    .show(ctx, |ui| {
                        for &(alpha, line) in recent.iter().rev() {
                            let bg_a = (185.0 * alpha) as u8;
                            egui::Frame::NONE
                                .fill(Color32::from_rgba_unmultiplied(18, 20, 26, bg_a))
                                .corner_radius(6.0)
                                .inner_margin(egui::Margin::symmetric(9, 4))
                                .show(ui, |ui| {
                                    ui.horizontal_wrapped(|ui| {
                                        ui.spacing_mut().item_spacing.x = 0.0;
                                        for sp in &line.spans {
                                            let [r, g, b, _] = sp.color.to_array();
                                            let col = Color32::from_rgba_unmultiplied(r, g, b, (255.0 * alpha) as u8);
                                            ui.label(RichText::new(&sp.text).color(col).size(13.5));
                                        }
                                    });
                                });
                            ui.add_space(3.0);
                        }
                    });
                if !self.chat_open {
                    ctx.request_repaint_after(Duration::from_millis(80));
                }
            }

            // 2. Quick Chat bar on `T`
            if self.chat_open {
                let mut close_chat = false;
                let mut send_now = false;
                egui::Area::new(egui::Id::new("ap_chat_bar"))
                    .anchor(Align2::LEFT_BOTTOM, Vec2::new(14.0, -12.0))
                    .order(egui::Order::Foreground)
                    .show(ctx, |ui| {
                        egui::Frame::popup(ui.style())
                            .fill(Color32::from_rgba_unmultiplied(24, 26, 33, 240))
                            .corner_radius(7.0)
                            .inner_margin(egui::Margin::symmetric(10, 6))
                            .show(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new("Say:").strong().color(Color32::from_rgb(184, 200, 250)));
                                    let resp = ui.add(
                                        egui::TextEdit::singleline(&mut self.chat_input)
                                            .desired_width(360.0)
                                            .hint_text("Chat or !hint … (Enter sends, Esc closes)"),
                                    );
                                    if self.chat_focus_Next {
                                        resp.request_focus();
                                        self.chat_focus_Next = false;
                                    }
                                    if ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                                        send_now = true;
                                    }
                                    if ui.input(|i| i.key_pressed(egui::Key::Escape)) {
                                        close_chat = true;
                                    }
                                    if ui.button("Send").clicked() {
                                        send_now = true;
                                    }
                                });
                            });
                    });
                if send_now {
                    let msg = self.chat_input.trim().to_owned();
                    self.chat_input.clear();
                    if !msg.is_empty() {
                        if let Some(tx) = &self.tx {
                            let _ = tx.send(WsOut::Say(msg));
                        } else {
                            self.push_feed(FeedLine::plain("Not connected to an Archipelago server.", Color32::from_rgb(240, 140, 130)));
                        }
                    }
                    close_chat = true;
                }
                if close_chat {
                    self.chat_open = false;
                }
            }
        }

        // 3. Full Archipelago Window (Connect, Tracker, & Room Log)
        if !self.window_open {
            return;
        }
        let mut open = self.window_open;
        let mut do_connect = false;
        let mut do_disconnect = false;
        let mut win_say: Option<String> = None;

        egui::Window::new("Archipelago Multiworld")
            .open(&mut open)
            .default_width(440.0)
            .resizable(true)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let (dot_col, label) = match self.conn_state {
                        ConnState::Connected => (Color32::from_rgb(114, 190, 156), &self.status_msg),
                        ConnState::Connecting => (Color32::from_rgb(233, 196, 106), &self.status_msg),
                        ConnState::Disconnected => (Color32::from_rgb(167, 170, 178), &self.status_msg),
                    };
                    ui.label(RichText::new("●").color(dot_col));
                    ui.label(RichText::new(label).strong());
                });
                ui.add_space(4.0);

                egui::Grid::new("ap_conn_grid").num_columns(2).spacing([10.0, 6.0]).show(ui, |ui| {
                    ui.label("Server");
                    ui.add(egui::TextEdit::singleline(&mut self.server).desired_width(290.0).hint_text("archipelago.gg:38281"));
                    ui.end_row();

                    ui.label("Slot name");
                    ui.add(egui::TextEdit::singleline(&mut self.slot_name).desired_width(290.0).hint_text("Mario"));
                    ui.end_row();

                    ui.label("Password");
                    ui.add(egui::TextEdit::singleline(&mut self.password).password(true).desired_width(290.0));
                    ui.end_row();
                });

                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    if self.conn_state == ConnState::Disconnected {
                        if ui.button(RichText::new("  Connect  ").strong()).clicked() {
                            do_connect = true;
                        }
                    } else if ui.button("Disconnect").clicked() {
                        do_disconnect = true;
                    }
                    ui.label(RichText::new("Press T in-game anytime to chat or !hint").weak().small());
                });

                if self.conn_state == ConnState::Connected {
                    ui.separator();
                    let (done, total) = self.summary_counts();
                    let royals = self.items_received.iter().filter(|ni| item_by_code(ni.item).is_some_and(|it| it.kind == ApItemKind::Royal)).count();
                    let things = self.items_received[..self.items_in_save.min(self.items_received.len())]
                        .iter()
                        .filter(|ni| item_by_code(ni.item).is_some_and(|it| it.kind == ApItemKind::Thing))
                        .count();
                    let (ldone, ltot) = self.level_counts(&level_of(current_map));
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new(format!("Total Checks: {done}/{total}")).color(Color32::from_rgb(114, 190, 156)).strong());
                        ui.separator();
                        ui.label(format!("Royal Stickers: {royals}/5"));
                        ui.separator();
                        ui.label(format!("Things: {things}/64"));
                        if ltot > 0 {
                            ui.separator();
                            ui.label(RichText::new(format!("This Level: {ldone}/{ltot}")).color(Color32::from_rgb(184, 200, 250)));
                        }
                    });
                }

                ui.separator();
                egui::ScrollArea::vertical()
                    .max_height(210.0)
                    .stick_to_bottom(true)
                    .show(ui, |ui| {
                        for line in &self.log_lines {
                            ui.horizontal_wrapped(|ui| {
                                ui.spacing_mut().item_spacing.x = 0.0;
                                for sp in &line.spans {
                                    ui.label(RichText::new(&sp.text).color(sp.color));
                                }
                            });
                        }
                    });

                ui.horizontal(|ui| {
                    let r = ui.add(egui::TextEdit::singleline(&mut self.chat_input).desired_width(330.0).hint_text("Say or !hint …"));
                    let enter = r.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
                    if enter || ui.button("Send").clicked() {
                        let m = self.chat_input.trim().to_owned();
                        self.chat_input.clear();
                        if !m.is_empty() {
                            win_say = Some(m);
                        }
                    }
                });
            });

        self.window_open = open;
        if do_connect {
            self.connect();
        }
        if do_disconnect {
            self.disconnect();
        }
        if let Some(m) = win_say {
            if let Some(tx) = &self.tx {
                let _ = tx.send(WsOut::Say(m));
            }
        }
    }
}

/// Global singleton so Zakuro's game loop, Esc menu, `T` hotkey, and F2 Remaster menu can all access it cleanly.
pub fn global() -> &'static Mutex<ApManager> {
    static AP: OnceLock<Mutex<ApManager>> = OnceLock::new();
    AP.get_or_init(|| Mutex::new(ApManager::default()))
}

// =============================================================================
// WEBSOCKET BACKGROUND WORKER (ws:// & wss:// auto-fallback)
// =============================================================================

/// what the server calls each game's items and locations
#[derive(Default)]
struct Names {
    /// each slot's game
    games: HashMap<i64, String>,
    items: HashMap<String, HashMap<i64, String>>,
    locations: HashMap<String, HashMap<i64, String>>,
}

impl Names {
    /// keeps a DataPackage packet's names
    fn learn(&mut self, packet: &Value) {
        let Some(games) = packet.pointer("/data/games").and_then(Value::as_object) else { return };
        for (game, data) in games {
            let by_id = |key: &str| {
                let names = data.get(key).and_then(Value::as_object);
                names.into_iter().flatten().filter_map(|(name, id)| Some((id.as_i64()?, name.clone()))).collect()
            };
            self.items.insert(game.clone(), by_id("item_name_to_id"));
            self.locations.insert(game.clone(), by_id("location_name_to_id"));
        }
    }

    /// the same id is something else in another game, so it's looked up in the one that player's in
    fn item(&self, player: i64, id: i64) -> String {
        let game = self.games.get(&player).map_or("", String::as_str);
        let ours = item_by_code(id).filter(|_| game == GAME_NAME).map(|item| item.name.to_owned());
        ours.or_else(|| Self::known(&self.items, game, id)).unwrap_or_else(|| "an item".to_owned())
    }

    fn location(&self, player: i64, id: i64) -> String {
        let game = self.games.get(&player).map_or("", String::as_str);
        if game == GAME_NAME && id > 0 {
            return loc_name_by_id(id).to_owned();
        }
        Self::known(&self.locations, game, id).unwrap_or_else(|| "somewhere".to_owned())
    }

    /// "Archipelago" has the names every game shares ("Cheat Console", "Server")
    fn known(names: &HashMap<String, HashMap<i64, String>>, game: &str, id: i64) -> Option<String> {
        [game, "Archipelago"].iter().find_map(|game| names.get(*game)?.get(&id)).cloned()
    }
}

fn ws_worker(server: String, slot: String, password: String, rx_out: Receiver<WsOut>, tx_in: Sender<WsIn>) {
    let clean = server
        .trim()
        .trim_start_matches("wss://")
        .trim_start_matches("ws://")
        .trim_end_matches('/')
        .to_owned();

    let urls = if server.starts_with("ws://") {
        vec![format!("ws://{clean}")]
    } else if server.starts_with("wss://") {
        vec![format!("wss://{clean}")]
    } else if clean.starts_with("localhost") || clean.starts_with("127.0.0.1") {
        vec![format!("ws://{clean}"), format!("wss://{clean}")]
    } else {
        vec![format!("wss://{clean}"), format!("ws://{clean}")]
    };

    let mut socket_opt = None;
    let mut last_err = String::new();
    for url in urls {
        match tungstenite::connect(&url) {
            Ok((mut sock, _)) => {
                // Put underlying TCP stream into non-blocking / short read timeout so we can both read & write!
                match sock.get_mut() {
                    tungstenite::stream::MaybeTlsStream::Plain(tcp) => {
                        let _ = tcp.set_read_timeout(Some(Duration::from_millis(40)));
                    }
                    tungstenite::stream::MaybeTlsStream::NativeTls(tls) => {
                        let _ = tls.get_ref().set_read_timeout(Some(Duration::from_millis(40)));
                    }
                    _ => {}
                }
                socket_opt = Some(sock);
                break;
            }
            Err(e) => last_err = e.to_string(),
        }
    }

    let Some(mut ws) = socket_opt else {
        let _ = tx_in.send(WsIn::Status(ConnState::Disconnected, format!("Could not connect to {clean}: {last_err}")));
        return;
    };

    let mut players: HashMap<i64, String> = HashMap::new();
    let mut names = Names::default();
    let mut seed_name = String::new();
    let mut my_slot = 0i64;
    let mut death_link_on = false;

    loop {
        // Outgoing messages from game thread
        while let Ok(cmd) = rx_out.try_recv() {
            let payload = match cmd {
                WsOut::Disconnect => {
                    let _ = ws.close(None);
                    return;
                }
                WsOut::Checks(locs) => json!([{ "cmd": "LocationChecks", "locations": locs }]),
                WsOut::Say(text) => json!([{ "cmd": "Say", "text": text }]),
                WsOut::Goal => json!([{ "cmd": "StatusUpdate", "status": 30 }]),
                WsOut::UpdateDeathLink(on) => {
                    death_link_on = on;
                    let tags = if on { vec!["DeathLink"] } else { Vec::<&str>::new() };
                    json!([{ "cmd": "ConnectUpdate", "tags": tags }])
                }
                WsOut::Death(cause) => {
                    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0.0, |d| d.as_secs_f64());
                    let src = players.get(&my_slot).cloned().unwrap_or_else(|| slot.clone());
                    json!([{ "cmd": "Bounce", "tags": ["DeathLink"], "data": { "time": now, "source": src, "cause": cause } }])
                }
            };
            if ws.send(Message::Text(payload.to_string().into())).is_err() {
                let _ = tx_in.send(WsIn::Status(ConnState::Disconnected, "Connection lost.".to_owned()));
                return;
            }
        }

        // Incoming WebSocket packets
        match ws.read() {
            Ok(Message::Text(txt)) => {
                let Ok(arr) = serde_json::from_str::<Vec<Value>>(&txt) else { continue };
                for pkt in arr {
                    let Some(cmd) = pkt.get("cmd").and_then(Value::as_str) else { continue };
                    match cmd {
                        "RoomInfo" => {
                            seed_name = pkt.get("seed_name").and_then(Value::as_str).unwrap_or("seed").to_owned();
                            let connect_pkt = json!([{
                                "cmd": "Connect",
                                "game": GAME_NAME,
                                "name": slot,
                                "password": password,
                                "uuid": format!("zakuro-spmss-{}", slot),
                                "version": { "major": 0, "minor": 6, "build": 0, "class": "Version" },
                                "items_handling": 7,
                                "tags": [],
                                "slot_data": true
                            }]);
                            let _ = ws.send(Message::Text(connect_pkt.to_string().into()));
                        }
                        "Connected" => {
                            my_slot = pkt.get("slot").and_then(Value::as_i64).unwrap_or(0);
                            players.clear();
                            if let Some(plist) = pkt.get("players").and_then(Value::as_array) {
                                for p in plist {
                                    if let (Some(id), Some(alias)) = (p.get("slot").and_then(Value::as_i64), p.get("alias").and_then(Value::as_str)) {
                                        players.insert(id, alias.to_owned());
                                    }
                                }
                            }
                            names.games = pkt
                                .get("slot_info")
                                .and_then(Value::as_object)
                                .into_iter()
                                .flatten()
                                .filter_map(|(id, info)| Some((id.parse().ok()?, info.get("game")?.as_str()?.to_owned())))
                                .collect();
                            // one game at a time: all of a big room's in one message can be too long
                            let games: BTreeSet<&str> = names.games.values().map(String::as_str).chain(["Archipelago"]).collect();
                            for game in games.into_iter().filter(|&game| game != GAME_NAME) {
                                let ask = json!([{ "cmd": "GetDataPackage", "games": [game] }]);
                                let _ = ws.send(Message::Text(ask.to_string().into()));
                            }
                            let mut slot_data = HashMap::new();
                            if let Some(sd) = pkt.get("slot_data").and_then(Value::as_object) {
                                for (k, v) in sd {
                                    if let Some(n) = v.as_i64() {
                                        slot_data.insert(k.clone(), n);
                                    } else if let Some(b) = v.as_bool() {
                                        slot_data.insert(k.clone(), i64::from(b));
                                    }
                                }
                            }
                            let checked = pkt
                                .get("checked_locations")
                                .and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_i64).collect())
                                .unwrap_or_default();
                            let missing = pkt
                                .get("missing_locations")
                                .and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_i64).collect())
                                .unwrap_or_default();
                            let seed_key = format!("{}_{}", seed_name, my_slot);
                            let _ = tx_in.send(WsIn::Connected {
                                slot: my_slot,
                                seed_key,
                                slot_data,
                                checked,
                                missing,
                                players: players.clone(),
                            });
                        }
                        "ConnectionRefused" => {
                            let errs = pkt
                                .get("errors")
                                .and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_str).collect::<Vec<_>>().join(", "))
                                .unwrap_or_else(|| "Refused".to_owned());
                            let _ = tx_in.send(WsIn::Status(ConnState::Disconnected, format!("Refused: {errs}")));
                            return;
                        }
                        "ReceivedItems" => {
                            let index = pkt.get("index").and_then(Value::as_u64).unwrap_or(0) as usize;
                            let items = pkt
                                .get("items")
                                .and_then(Value::as_array)
                                .map(|a| {
                                    a.iter()
                                        .map(|o| NetItem {
                                            item: o.get("item").and_then(Value::as_i64).unwrap_or(0),
                                            location: o.get("location").and_then(Value::as_i64).unwrap_or(0),
                                            player: o.get("player").and_then(Value::as_i64).unwrap_or(0),
                                            flags: o.get("flags").and_then(Value::as_u64).unwrap_or(0) as u32,
                                        })
                                        .collect()
                                })
                                .unwrap_or_default();
                            let _ = tx_in.send(WsIn::Items { index, items });
                        }
                        "RoomUpdate" => {
                            if let Some(plist) = pkt.get("players").and_then(Value::as_array) {
                                for p in plist {
                                    if let (Some(id), Some(alias)) = (p.get("slot").and_then(Value::as_i64), p.get("alias").and_then(Value::as_str)) {
                                        players.insert(id, alias.to_owned());
                                    }
                                }
                            }
                            if let Some(checked) = pkt.get("checked_locations").and_then(Value::as_array) {
                                let ids: Vec<i64> = checked.iter().filter_map(Value::as_i64).collect();
                                if !ids.is_empty() {
                                    let _ = tx_in.send(WsIn::RoomChecked(ids));
                                }
                            }
                        }
                        "DataPackage" => names.learn(&pkt),
                        "PrintJSON" => {
                            if let Some(data) = pkt.get("data").and_then(Value::as_array) {
                                let spans = format_print_json(data, my_slot, &players, &names);
                                if !spans.is_empty() {
                                    let _ = tx_in.send(WsIn::Feed(spans));
                                }
                            }
                        }
                        "Bounced" => {
                            let is_dl = pkt
                                .get("tags")
                                .and_then(Value::as_array)
                                .is_some_and(|t| t.iter().any(|v| v.as_str() == Some("DeathLink")));
                            if is_dl && death_link_on {
                                let src = pkt
                                    .get("data")
                                    .and_then(|d| d.get("source"))
                                    .and_then(Value::as_str)
                                    .unwrap_or("Someone")
                                    .to_owned();
                                let me = players.get(&my_slot).map(String::as_str).unwrap_or(slot.as_str());
                                if src != me {
                                    let _ = tx_in.send(WsIn::DeathLink(src));
                                }
                            }
                        }
                        _ => {}
                    }
                }
            }
            Ok(Message::Ping(p)) => {
                let _ = ws.send(Message::Pong(p));
            }
            Ok(Message::Close(_)) => {
                let _ = tx_in.send(WsIn::Status(ConnState::Disconnected, "Server closed connection.".to_owned()));
                return;
            }
            Ok(_) => {}
            Err(tungstenite::Error::Io(ref e))
                if matches!(e.kind(), std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut) => {}
            Err(e) => {
                let _ = tx_in.send(WsIn::Status(ConnState::Disconnected, format!("Disconnected: {e}")));
                return;
            }
        }
    }
}

fn format_print_json(parts: &[Value], my_slot: i64, players: &HashMap<i64, String>, names: &Names) -> Vec<FeedSpan> {
    let mut out = Vec::new();
    for part in parts {
        let ptype = part.get("type").and_then(Value::as_str).unwrap_or("text");
        let raw_text = part.get("text").and_then(Value::as_str).unwrap_or("");
        let (text, color) = match ptype {
            "player_id" => {
                let pid = raw_text.parse::<i64>().unwrap_or(0);
                let name = players.get(&pid).cloned().unwrap_or_else(|| format!("Player {pid}"));
                let col = if pid == my_slot {
                    Color32::from_rgb(238, 175, 245) // Magenta/pink for local player
                } else {
                    Color32::from_rgb(245, 222, 130) // Soft yellow for friends
                };
                (name, col)
            }
            "item_id" => {
                let code = raw_text.parse::<i64>().unwrap_or(0);
                let flags = part.get("flags").and_then(Value::as_u64).unwrap_or(0);
                let name = names.item(part.get("player").and_then(Value::as_i64).unwrap_or(0), code);
                let col = if flags & 1 != 0 {
                    Color32::from_rgb(190, 155, 255) // Progression plum
                } else if flags & 2 != 0 {
                    Color32::from_rgb(120, 185, 255) // Useful slate blue
                } else if flags & 4 != 0 {
                    Color32::from_rgb(245, 130, 120) // Trap salmon
                } else {
                    Color32::from_rgb(130, 230, 225) // Filler cyan
                };
                (name, col)
            }
            "location_id" => {
                let lid = raw_text.parse::<i64>().unwrap_or(0);
                let p = part.get("player").and_then(Value::as_i64).unwrap_or(0);
                (names.location(p, lid), Color32::from_rgb(114, 210, 156)) // Location green
            }
            _ => (raw_text.to_owned(), Color32::from_rgb(235, 237, 242)),
        };
        if !text.is_empty() {
            out.push(FeedSpan { text, color });
        }
    }
    out
}

// =============================================================================
// DIRECT EMULATED 3DS RAM HELPERS
// =============================================================================

fn read_u32(save: &[u8], off: usize) -> u32 {
    save.get(off..off + 4).map_or(0, |b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
}

fn read_u64(save: &[u8], off: usize) -> u64 {
    save.get(off..off + 8).map_or(0, |b| u64::from_le_bytes([b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]]))
}

fn read_cstr(save: &[u8], off: usize, max_len: usize) -> String {
    let slice = save.get(off..(off + max_len).min(save.len())).unwrap_or(&[]);
    let end = slice.iter().position(|&b| b == 0).unwrap_or(slice.len());
    String::from_utf8_lossy(&slice[..end]).into_owned()
}

fn is_in_gameplay(save: &[u8]) -> bool {
    let area = read_cstr(save, OFF_AREA, 16);
    let mp = read_cstr(save, OFF_MAP, 16);
    let story_started = save[0x1B50..0x1B58].iter().any(|&b| b != 0) || read_u32(save, OFF_PLAY_TIME) > 0;
    if mp.is_empty() || !story_started {
        return false;
    }
    mp == "wld" || !area.is_empty()
}

fn get_flag(save: &[u8], flag: i32) -> bool {
    if flag < 0 {
        return false;
    }
    let (from, bit) = if flag >= 10000 {
        (OFF_AREA_FLAGS, (flag - 10000) as usize)
    } else {
        (OFF_GAME_FLAGS, flag as usize)
    };
    save.get(from + (bit >> 3)).is_some_and(|&b| ((b >> (bit & 7)) & 1) != 0)
}

fn heart_got(save: &[u8], heart: usize) -> bool {
    HEARTS[heart].1.iter().any(|&bit| get_flag(save, i32::from(bit)))
}

fn set_gflag(system: &mut System, base: u32, save: &mut [u8], bit: u16, val: bool) {
    let at = OFF_GAME_FLAGS + usize::from(bit >> 3);
    let mask = 1u8 << (bit & 7);
    let next = if val { save[at] | mask } else { save[at] & !mask };
    if next != save[at] {
        save[at] = next;
        system.memory.write_bytes(base + at as u32, &[next]);
    }
}

/// The map nodes the received items unlock (open_nodes in worldmap.py)
fn open_nodes(mode: i64, received: &BTreeSet<&str>, required_royals: i64) -> BTreeSet<&'static str> {
    let royals = (1..=5).filter(|w| received.contains(format!("Royal Sticker {w}").as_str())).count() as i64;
    let mut nodes = BTreeSet::from(["X00"]);
    for (node, world, level_key) in MAP_NODES {
        let has_level_key = mode != 1 || received.contains(level_key);
        let unlocked = match world {
            6 => royals >= required_royals && has_level_key,
            1 => true,
            _ if mode == 2 => true,
            _ if mode == 1 => has_level_key,
            0 => received.contains("Surfshine Harbor Unlock"),
            _ => received.contains(format!("World {world} Unlock").as_str()),
        };
        if unlocked {
            nodes.insert(node);
        }
    }
    // Worlds 4-6 are reached across the sea, so any of them opens the way through the harbor
    if MAP_NODES.iter().any(|&(node, world, _)| world >= 4 && nodes.contains(node)) {
        nodes.insert("X01");
    }
    if nodes.contains("X01") {
        nodes.insert("X02");
    }
    nodes
}

fn get_thing_bit(save: &[u8], bit: u8) -> bool {
    bit < 64 && ((read_u64(save, OFF_THINGS_MASK) >> bit) & 1) != 0
}

fn set_thing_bit(system: &mut System, base: u32, save: &mut [u8], bit: u8, val: bool) {
    if bit >= 64 {
        return;
    }
    let cur = read_u64(save, OFF_THINGS_MASK);
    let next = if val { cur | (1u64 << bit) } else { cur & !(1u64 << bit) };
    if next != cur {
        let bytes = next.to_le_bytes();
        save[OFF_THINGS_MASK..OFF_THINGS_MASK + 8].copy_from_slice(&bytes);
        system.memory.write_bytes(base + OFF_THINGS_MASK as u32, &bytes);
    }
}

fn add_coins(system: &mut System, base: u32, save: &mut [u8], delta: i32) {
    let cur = read_u32(save, OFF_COINS) as i32;
    let next = (cur + delta).clamp(0, 9999) as u32;
    let bytes = next.to_le_bytes();
    save[OFF_COINS..OFF_COINS + 4].copy_from_slice(&bytes);
    system.memory.write_bytes(base + OFF_COINS as u32, &bytes);
}

fn add_max_hp(system: &mut System, base: u32, save: &mut [u8], delta: i32) {
    let hp = read_u32(save, OFF_HP);
    let max_hp = read_u32(save, OFF_MAX_HP);
    let new_max = max_hp.saturating_add_signed(delta).clamp(5, 175);
    let new_hp = hp.saturating_add_signed(delta.max(0)).min(new_max);
    save[OFF_HP..OFF_HP + 4].copy_from_slice(&new_hp.to_le_bytes());
    save[OFF_MAX_HP..OFF_MAX_HP + 4].copy_from_slice(&new_max.to_le_bytes());
    system.memory.write_bytes(base + OFF_HP as u32, &save[OFF_HP..OFF_HP + 8]);
}

fn add_album_page(system: &mut System, base: u32, save: &mut [u8], delta: u32) {
    let pages = read_u32(save, OFF_PAGES).clamp(2, MAX_PAGES);
    let next = (pages + delta).clamp(2, MAX_PAGES);
    save[OFF_PAGES..OFF_PAGES + 4].copy_from_slice(&next.to_le_bytes());
    system.memory.write_bytes(base + OFF_PAGES as u32, &next.to_le_bytes());
}

/// Sets the Royal Sticker's bit in the pouch. Not its gf_evt_*_royal_seal flag: that one says its boss was beaten,
/// which the boss checks, the all_bosses goal and World 3's rooms go by.
fn give_royal_sticker(system: &mut System, base: u32, save: &mut [u8], world_num: u8) {
    if !(1..=5).contains(&world_num) {
        return;
    }
    set_royal_mask(system, base, save, read_u32(save, OFF_ROYAL_MASK) | (1u32 << (world_num - 1)));
}

fn set_royal_mask(system: &mut System, base: u32, save: &mut [u8], mask: u32) {
    if mask != read_u32(save, OFF_ROYAL_MASK) {
        save[OFF_ROYAL_MASK..OFF_ROYAL_MASK + 4].copy_from_slice(&mask.to_le_bytes());
        system.memory.write_bytes(base + OFF_ROYAL_MASK as u32, &mask.to_le_bytes());
    }
}

/// takes an unearned Thing out of the pouch list
fn remove_thing(system: &mut System, base: u32, save: &mut [u8], bit: u8) {
    let Some(info) = THINGS_INFO.get(usize::from(bit)) else { return };
    let cnt = (read_u32(save, OFF_THINGS_COUNT) as usize).min(64);
    let held: Vec<u32> = (0..cnt).map(|i| read_u32(save, OFF_THINGS_LIST + i * 4)).collect();
    let mut kept: Vec<u32> = held.iter().copied().filter(|&id| id != u32::from(info.real_id)).collect();
    if kept.len() == cnt {
        return;
    }
    let count = kept.len() as u32;
    kept.resize(cnt, 0);
    let raw: Vec<u8> = kept.iter().flat_map(|id| id.to_le_bytes()).collect();
    save[OFF_THINGS_LIST..OFF_THINGS_LIST + raw.len()].copy_from_slice(&raw);
    system.memory.write_bytes(base + OFF_THINGS_LIST as u32, &raw);
    save[OFF_THINGS_COUNT..OFF_THINGS_COUNT + 4].copy_from_slice(&count.to_le_bytes());
    system.memory.write_bytes(base + OFF_THINGS_COUNT as u32, &count.to_le_bytes());
}

/// takes an unearned Scrap out of the Scrap Book
fn remove_scrap(system: &mut System, base: u32, save: &mut [u8], id: u16) {
    for slot in (0..9 * SLOTS_PER_PAGE).map(|k| OFF_SCRAPBOOK + k / SLOTS_PER_PAGE * PAGE_STRIDE + k % SLOTS_PER_PAGE * 10) {
        let mark = u16::from_le_bytes([save[slot + 4], save[slot + 5]]);
        if u16::from_le_bytes([save[slot], save[slot + 1]]) == id && mark != SLOT_GONE {
            let empty = [0, 0, 0, 0, 0xFF, 0x3F, 0, 0, 0, 0];
            save[slot..slot + 10].copy_from_slice(&empty);
            system.memory.write_bytes(base + slot as u32, &empty);
        }
    }
}

fn place_in_pages(
    system: &mut System,
    base: u32,
    save: &mut [u8],
    start_off: usize,
    page_count: usize,
    item_id: u16,
    dims_fn: fn(u16) -> (i16, i16),
    dedup: bool,
) -> bool {
    if dedup {
        for p in 0..page_count {
            let poff = start_off + p * PAGE_STRIDE;
            for k in 0..SLOTS_PER_PAGE {
                let soff = poff + k * 10;
                let sid = u16::from_le_bytes([save[soff], save[soff + 1]]);
                let mark = u16::from_le_bytes([save[soff + 4], save[soff + 5]]);
                if sid == item_id && mark != SLOT_GONE && (sid & SLOT_USED) == 0 {
                    return true;
                }
            }
        }
    }

    let (w, h) = dims_fn(item_id);
    for p in 0..page_count {
        let poff = start_off + p * PAGE_STRIDE;
        let mut free_off = None;
        let mut taken: Vec<(i16, i16, i16, i16)> = Vec::new();
        for k in 0..SLOTS_PER_PAGE {
            let soff = poff + k * 10;
            let sid = u16::from_le_bytes([save[soff], save[soff + 1]]);
            let mark = u16::from_le_bytes([save[soff + 4], save[soff + 5]]);
            let sx = i16::from_le_bytes([save[soff + 6], save[soff + 7]]);
            let sy = i16::from_le_bytes([save[soff + 8], save[soff + 9]]);
            let there = sid != 0 && mark != SLOT_GONE && (sid & SLOT_USED) == 0;
            if there {
                let (ow, oh) = dims_fn(sid);
                taken.push((sx, sy, ow, oh));
            } else if free_off.is_none() {
                free_off = Some(soff);
            }
        }
        let Some(soff) = free_off else { continue };
        let max_cx = ((PAGE_WIDE - w).max(0)) / 25;
        let max_cy = ((PAGE_HIGH - h).max(0)) / 25;
        for cx in 0..=max_cx {
            let x = cx * 25;
            for cy in 0..=max_cy {
                let y = cy * 25;
                if taken.iter().all(|&(ox, oy, ow, oh)| x + w <= ox || ox + ow <= x || y + h <= oy || oy + oh <= y) {
                    let mut raw = [0u8; 10];
                    raw[0..2].copy_from_slice(&item_id.to_le_bytes());
                    raw[6..8].copy_from_slice(&x.to_le_bytes());
                    raw[8..10].copy_from_slice(&y.to_le_bytes());
                    save[soff..soff + 10].copy_from_slice(&raw);
                    system.memory.write_bytes(base + soff as u32, &raw);
                    return true;
                }
            }
        }
    }
    false
}

fn give_album_sticker(system: &mut System, base: u32, save: &mut [u8], sticker_id: u16) -> bool {
    let pages = (read_u32(save, OFF_PAGES).clamp(1, MAX_PAGES)) as usize;
    place_in_pages(system, base, save, ALBUM as usize, pages, sticker_id, sticker_dims, false)
}

fn give_scrap(system: &mut System, base: u32, save: &mut [u8], scrap_id: u16) -> bool {
    set_gflag(system, base, save, 109, true);
    place_in_pages(system, base, save, OFF_SCRAPBOOK, 9, scrap_id, scrap_dims, true)
}

fn give_thing(system: &mut System, base: u32, save: &mut [u8], bit: u8) -> bool {
    let Some(info) = THINGS_INFO.get(usize::from(bit)) else { return true };
    set_thing_bit(system, base, save, bit, true);

    let cnt = (read_u32(save, OFF_THINGS_COUNT) as usize).min(64);
    let rid = u32::from(info.real_id);
    let present = (0..cnt).any(|i| read_u32(save, OFF_THINGS_LIST + i * 4) == rid);
    if !present && cnt < 64 {
        let off = OFF_THINGS_LIST + cnt * 4;
        save[off..off + 4].copy_from_slice(&rid.to_le_bytes());
        system.memory.write_bytes(base + off as u32, &rid.to_le_bytes());
        let new_cnt = (cnt + 1) as u32;
        save[OFF_THINGS_COUNT..OFF_THINGS_COUNT + 4].copy_from_slice(&new_cnt.to_le_bytes());
        system.memory.write_bytes(base + OFF_THINGS_COUNT as u32, &new_cnt.to_le_bytes());
    }
    set_gflag(system, base, save, 109, true);
    set_gflag(system, base, save, 110, true);
    let _ = give_album_sticker(system, base, save, info.sticker_id);
    true
}

fn apply_item(system: &mut System, base: u32, save: &mut [u8], code: i64, ledger: &mut SaveLedger, resync_only: bool) -> bool {
    let Some(it) = item_by_code(code) else { return true };
    match it.kind {
        ApItemKind::Royal => {
            give_royal_sticker(system, base, save, it.payload as u8);
            true
        }
        ApItemKind::WorldKey | ApItemKind::LevelKey | ApItemKind::Comet => true,
        // the Thing itself may have been used since
        ApItemKind::Thing if resync_only => {
            set_thing_bit(system, base, save, it.payload as u8, true);
            true
        }
        ApItemKind::Thing => give_thing(system, base, save, it.payload as u8),
        ApItemKind::Scrap => give_scrap(system, base, save, it.payload as u16),
        _ if resync_only => true,
        ApItemKind::Heart => {
            add_max_hp(system, base, save, it.payload);
            true
        }
        ApItemKind::Page => {
            add_album_page(system, base, save, it.payload as u32);
            true
        }
        ApItemKind::Coins => {
            add_coins(system, base, save, it.payload);
            true
        }
        ApItemKind::DoorPack => {
            while ledger.pack_placed < 3 {
                if !give_album_sticker(system, base, save, 0x77) {
                    return false;
                }
                ledger.pack_placed += 1;
            }
            ledger.pack_placed = 0;
            true
        }
        ApItemKind::Sticker => give_album_sticker(system, base, save, it.payload as u16),
        ApItemKind::Trap => {
            match it.payload {
                1 => {
                    let _ = give_album_sticker(system, base, save, 0x74);
                }
                2 => add_coins(system, base, save, -35),
                _ => {
                    let _ = give_album_sticker(system, base, save, 0x0F);
                    let _ = give_album_sticker(system, base, save, 0x2A);
                }
            }
            true
        }
    }
}

/// Headless showcase screenshot generator when `SPMSS_AP_DEMO_DIR` and `SPMSS_AP_BACKDROP` are set.
pub fn render_demo_pictures(backdrop: &std::path::Path, out_dir: &std::path::Path) {
    let _ = std::fs::create_dir_all(out_dir);
    let mut mgr = ApManager::default();
    mgr.server = "archipelago.gg:38281".to_owned();
    mgr.slot_name = "PaperMario".to_owned();
    mgr.conn_state = ConnState::Connected;
    mgr.my_slot = 1;
    mgr.players.insert(1, "PaperMario".to_owned());
    mgr.players.insert(2, "3DLandMario".to_owned());
    mgr.players.insert(3, "Link".to_owned());

    for loc in AP_LOCATIONS.iter().take(184) {
        mgr.checked_locations.insert(loc.id);
    }
    for loc in AP_LOCATIONS.iter().skip(184) {
        mgr.missing_locations.insert(loc.id);
    }
    mgr.status_msg = "Connected · 184/1671 checks".to_owned();
    // 2 Royal Stickers + 11 Things received
    mgr.items_received.push(NetItem { item: 77440001, location: 1, player: 2, flags: 1 });
    mgr.items_received.push(NetItem { item: 77440002, location: 2, player: 3, flags: 1 });
    for code in 77440100..77440111 {
        mgr.items_received.push(NetItem { item: code, location: 3, player: 2, flags: 1 });
    }
    mgr.items_in_save = mgr.items_received.len();

    let span = |t: &str, c: Color32| FeedSpan { text: t.to_owned(), color: c };
    let me = Color32::from_rgb(238, 175, 245);
    let pal = Color32::from_rgb(245, 222, 130);
    let prog = Color32::from_rgb(190, 155, 255);
    let usef = Color32::from_rgb(120, 185, 255);
    let loc_c = Color32::from_rgb(114, 210, 156);
    let txt = Color32::from_rgb(235, 237, 242);

    mgr.log_lines.clear();
    mgr.push_feed(FeedLine::plain("Connected to Archipelago! (184/1671 checks complete)", Color32::from_rgb(114, 190, 156)));
    mgr.push_feed(FeedLine {
        spans: vec![
            span("3DLandMario", pal),
            span(" sent ", txt),
            span("Scissors (Thing)", prog),
            span(" to ", txt),
            span("PaperMario", me),
            span(" (W2-3 Star Medal 2)", loc_c),
        ],
        at: Instant::now(),
    });
    mgr.push_feed(FeedLine {
        spans: vec![
            span("PaperMario", me),
            span(" sent ", txt),
            span("Progressive Hookshot", prog),
            span(" to ", txt),
            span("Link", pal),
            span(" (", txt),
            span("W1-1 Warm Fuzzy Plains - Secret Door", loc_c),
            span(")", txt),
        ],
        at: Instant::now(),
    });
    mgr.push_feed(FeedLine {
        spans: vec![
            span("Link", pal),
            span(" sent ", txt),
            span("World 3 Unlock", prog),
            span(" to ", txt),
            span("PaperMario", me),
            span(" (Forest Temple Map Chest)", loc_c),
        ],
        at: Instant::now(),
    });
    mgr.push_feed(FeedLine {
        spans: vec![
            span("PaperMario", me),
            span(" found their ", txt),
            span("HP-Up Heart (+5 Max HP)", usef),
            span(" (", txt),
            span("W1-2 Bouquet Gardens - ? Block #3", loc_c),
            span(")", txt),
        ],
        at: Instant::now(),
    });

    // 1. Live in-game HUD feed + T chat bar
    mgr.window_open = false;
    mgr.chat_open = true;
    mgr.chat_input = "!hint Fan (Thing)".to_owned();
    crate::menus::picture_over((1280, 720), Some(backdrop), &out_dir.join("chat-feed.png"), |ctx| {
        mgr.draw_ui(ctx, true, "hei_5_00", 8.0);
    });

    // 2. Full Archipelago Multiworld window + live HUD feed
    mgr.chat_open = false;
    mgr.chat_input.clear();
    mgr.window_open = true;
    crate::menus::picture_over((1280, 720), Some(backdrop), &out_dir.join("archipelago-menu.png"), |ctx| {
        mgr.draw_ui(ctx, true, "hei_5_00", 8.0);
    });
}

// =============================================================================
// OVERWORLD STICKERS THAT ARE CHECKS
// A check's sticker is switched, in the game's loaded tables, to SL_SH3, a test sticker nothing in the game uses:
// it wears the Archipelago logo, always fits, and gives nothing.
// =============================================================================

/// where the 3DS keeps the loaded tables and pictures
const LINEAR: std::ops::Range<u32> = 0x1400_0000..0x1C00_0000;
/// the loaded kdm_dispos_data.bin is about 652 KB, looked for this far around one of its names
const DISPOS_REACH: usize = 0xB_0000;
const DISPOS_ITEM: usize = 40;
const SPARE: &str = "SL_SH3";
/// the picture it gets instead of its own, which the game doesn't have; nothing else in the game uses it
const LOGO_PICTURE: &[u8] = b"sl_rock\0";
/// the logo as the game packs a sticker's picture, exactly as long as the sl_rock it goes over
const LOGO: &[u8] = include_bytes!("ap_logo.blz");
/// where sl_rock is in each language's pictures
const LOGO_AT: [(&str, u32); 5] = [("de", 2_352_920), ("en", 2_352_924), ("es", 2_352_924), ("fr", 2_352_916), ("it", 2_352_916)];
/// a bit no item has set, in an item's flags (+0x40)
const GIVES_NOTHING: u32 = 0x8000_0000;

/// (where, the game's word, the cave it's sent to, the cave): is there room for an item (r1), and give it
const ITEM_PATCHES: [(u32, u32, u32, [u32; 9]); 2] = [
    (
        0x0035_2A24,
        0xE1A0_3002, // mov r3, r2
        0x003D_6E00,
        [
            0xE591_C040, // ldr ip, [r1, #0x40]
            0xE31C_0102, // tst ip, #0x80000000
            0x13A0_0000, // movne r0, #0
            0x1582_0000, // strne r0, [r2], page 0
            0x13A0_0001, // movne r0, #1
            0x112F_FF1E, // bxne lr
            0xE1A0_3002, // mov r3, r2
            branch(0x003D_6E1C, 0x0035_2A28),
            0,
        ],
    ),
    (
        0x0035_2DDC,
        0xE92D_41F0, // push {r4-r8, lr}
        0x003D_6E40,
        [
            0xE591_C040, // ldr ip, [r1, #0x40]
            0xE31C_0102, // tst ip, #0x80000000
            0x13A0_0001, // movne r0, #1
            0x112F_FF1E, // bxne lr
            0xE92D_41F0, // push {r4-r8, lr}
            branch(0x003D_6E54, 0x0035_2DE0),
            0,
            0,
            0,
        ],
    ),
];

const fn branch(from: u32, to: u32) -> u32 {
    0xEA00_0000 | ((to.wrapping_sub(from + 8) >> 2) & 0x00FF_FFFF)
}

/// where things are in the game's memory
struct StickerTables {
    spare_name: u32,
    /// the spare's flags, and its picture's name
    spare_flags: u32,
    spare_picture: u32,
    /// its size's number and entry, and the entry of the game's small stickers, the first of the sizes
    spare_size: u32,
    small: u32,
    /// the label of a name that's empty, for "Jump sticker!" to say "sticker!"
    no_name: u32,
    /// where each check's sticker type is, the game's own type, the check
    spots: Vec<(u32, u32, i64)>,
}

struct Loaded {
    from: u32,
    bytes: Vec<u8>,
}

impl Loaded {
    fn word(&self, at: u32) -> u32 {
        let at = at.wrapping_sub(self.from) as usize;
        self.bytes.get(at..at.saturating_add(4)).map_or(0, |b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn text(&self, at: u32) -> Option<&str> {
        let rest = self.bytes.get(at.wrapping_sub(self.from) as usize..)?;
        let end = rest.iter().take(48).position(|&b| b == 0)?;
        let text = std::str::from_utf8(&rest[..end]).ok()?;
        (!text.is_empty() && text.bytes().all(|b| b.is_ascii_graphic())).then_some(text)
    }

    fn find(&self, what: &[u8]) -> Option<u32> {
        self.bytes.windows(what.len()).position(|w| w == what).map(|at| self.from + at as u32)
    }
}

/// "(room spot)" at the end of a peeled sticker's check, in lower case
fn peel_spots() -> HashMap<(&'static str, &'static str), i64> {
    AP_LOCATIONS
        .iter()
        .filter(|loc| loc.name.contains(" - Peel "))
        .filter_map(|loc| Some((loc.name.strip_suffix(')')?.rsplit_once('(')?.1.split_once(' ')?, loc.id)))
        .collect()
}

/// the check of a spot; a room w/ several versions (mac_1_f0 to f5, w5_mag_10_before and _after) is one in the checks
fn spot_check(checks: &HashMap<(&'static str, &'static str), i64>, room: &str, spot: &str) -> Option<i64> {
    let (room, spot) = (room.to_ascii_lowercase(), spot.to_ascii_lowercase());
    let one = room.trim_end_matches("_before").trim_end_matches("_after");
    let one = if one.starts_with("mac_1_f") { "mac_1_f" } else { one };
    checks.get(&(room.as_str(), spot.as_str())).or_else(|| checks.get(&(one, spot.as_str()))).copied()
}

fn sticker_tables(loaded: &Loaded) -> Option<StickerTables> {
    let spare_name = loaded.find(format!("\0{SPARE}\0").as_bytes())? + 1;
    let spare_flags = loaded.bytes.chunks_exact(4).enumerate().find_map(|(i, word)| {
        let at = loaded.from + i as u32 * 4;
        (word == spare_name.to_le_bytes() && loaded.text(loaded.word(at + 0x28)) == Some("SEQ_MOBJ_SEAL_GET")).then_some(at + 0x40)
    })?;
    let spare_size = loaded.word(spare_flags - 0x40 + 0x18) + 0x10;
    let small = (0..16).map(|i| loaded.word(spare_size + 4).wrapping_sub(i * 0x1C)).find(|&size| loaded.text(loaded.word(size)) == Some("SMALL"))?;
    let no_name = loaded.find(b"\0SL_PAGE\0")? + 1;
    // already the logo's when a save state was made with it
    let spare_picture = loaded.find(b"\0sl_test_sh2\0")? + 13;

    let checks = peel_spots();
    let middle = (loaded.find(b"\0SLN_KINOPIO\0")? - loaded.from) as usize & !3;
    let mut spots: Vec<(u32, u32, i64)> = Vec::new();
    for header in (middle.saturating_sub(DISPOS_REACH)..middle + DISPOS_REACH).step_by(4).map(|at| loaded.from + at as u32) {
        let (items, count) = (loaded.word(header + 4), loaded.word(header + 8));
        if !(1..=64).contains(&count) || items % 4 != 0 || !LINEAR.contains(&items) {
            continue;
        }
        let Some(room) = loaded.text(loaded.word(header)).filter(|room| room.contains('_')) else { continue };
        for at in (0..count).map(|i| items + i * DISPOS_ITEM as u32) {
            let kind = loaded.word(at + 4);
            // the Secret Door sticker stays, the story uses it
            if !loaded.text(kind).is_some_and(|kind| kind.starts_with("SL_") && kind != "SL_DOOR" && kind != SPARE) {
                continue;
            }
            let Some(check) = loaded.text(loaded.word(at)).and_then(|spot| spot_check(&checks, room, spot)) else { continue };
            if !spots.iter().any(|spot| spot.0 == at + 4) {
                spots.push((at + 4, kind, check));
            }
        }
    }
    (!spots.is_empty()).then_some(StickerTables { spare_name, spare_flags, spare_picture, spare_size, small, no_name, spots })
}

/// puts the logo in the game's pictures, as patches the game is loaded with
pub fn write_logo(mods: &std::path::Path) {
    let dir = mods.join("romfs_ext").join("NWTexture");
    let written = std::fs::create_dir_all(&dir).and_then(|()| {
        LOGO_AT.iter().try_for_each(|(language, at)| {
            let patch = [&b"PATCH"[..], &at.to_be_bytes()[1..], &(LOGO.len() as u16).to_be_bytes(), LOGO, b"EOF"].concat();
            let file = dir.join(format!("EUR_{language}.bin.ips"));
            // someone's own patch of these pictures stays
            if file.exists() { Ok(()) } else { std::fs::write(file, patch) }
        })
    });
    if let Err(error) = written {
        log::warn!("archipelago: the checks' stickers won't have the logo: {error}");
    }
}

fn mem_word(system: &mut System, at: u32) -> u32 {
    let mut b = [0u8; 4];
    system.memory.read_bytes(at, &mut b);
    u32::from_le_bytes(b)
}

/// has the game make room for the spare sticker and give nothing for it; false when its code isn't the one known
fn patch_item_code(system: &mut System) -> bool {
    let mut new = false;
    for (at, was, cave, code) in ITEM_PATCHES {
        let now = mem_word(system, at);
        if now == branch(at, cave) {
            continue;
        }
        if now != was || !system.memory.is_executable(cave) || (0..code.len() as u32).any(|i| mem_word(system, cave + i * 4) != 0) {
            return false;
        }
        for (i, &word) in code.iter().enumerate() {
            system.memory.write32_privileged(cave + i as u32 * 4, word);
        }
        system.memory.write32_privileged(at, branch(at, cave));
        new = true;
    }
    if new {
        code_recheck(system, "the checks' stickers");
    }
    true
}

impl ApManager {
    /// Switches the stickers of this slot's checks, a few times a second: a save state or a restart brings the game's back
    fn show_check_stickers(&mut self, system: &mut System, in_save: bool) {
        if self.stickers.is_none() {
            // not loaded yet at the start, and a look takes a moment
            if self.frame_counter % 120 != 0 {
                return;
            }
            let ranges: Vec<(u32, u32)> =
                system.memory.mappings().filter(|m| LINEAR.contains(&m.base)).map(|m| (m.base, m.size)).collect();
            let Some(end) = ranges.iter().map(|(start, size)| start + size).max() else { return };
            let mut loaded = Loaded { from: LINEAR.start, bytes: vec![0; (end - LINEAR.start) as usize] };
            for (start, size) in ranges {
                let at = (start - LINEAR.start) as usize;
                system.memory.read_bytes(start, &mut loaded.bytes[at..at + size as usize]);
            }
            self.stickers = sticker_tables(&loaded);
            if let Some(tables) = &self.stickers {
                log::info!("archipelago: {} stickers in the world are checks", tables.spots.len());
            }
        }
        let Some(tables) = &self.stickers else { return };
        let known = tables.spots.iter().all(|&(at, kind, _)| {
            let now = mem_word(system, at);
            now == kind || now == tables.spare_name
        });
        if !known {
            self.stickers = None;
            return;
        }
        if !patch_item_code(system) {
            return;
        }
        let flags = mem_word(system, tables.spare_flags);
        if flags & GIVES_NOTHING == 0 {
            system.memory.write_bytes(tables.spare_picture, LOGO_PICTURE);
            // the test sticker is three times as wide
            system.memory.write_bytes(tables.spare_size, &0u32.to_le_bytes());
            system.memory.write_bytes(tables.spare_size + 4, &tables.small.to_le_bytes());
            let label = tables.no_name.to_le_bytes();
            system.memory.write_bytes(tables.spare_flags - 0x40 + 4, &[label, label].concat());
            system.memory.write_bytes(tables.spare_flags, &(flags | GIVES_NOTHING).to_le_bytes());
        }
        // the intro teaches peeling w/ a real Jump
        let in_intro = in_save && {
            let base = find_save_base(system);
            base != 0 && mem_word(system, base + OFF_GAME_FLAGS as u32 + 12) & 1 << 12 == 0
        };
        for &(at, kind, check) in &tables.spots {
            // a sticker that grows back after its check is the game's again
            let ours = !in_intro && self.missing_locations.contains(&check) && !self.checked_locations.contains(&check);
            let want = if ours { tables.spare_name } else { kind };
            if mem_word(system, at) != want {
                system.memory.write_bytes(at, &want.to_le_bytes());
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ledger_is_kept_in_the_save_for_its_seed_only() {
        let ledger = SaveLedger { tag: seed_tag("SEED_1"), cursors: [300, 2, 1], pack_placed: 2, coins_granted: true, hearts_taken: 0x8001 };
        let mut save = vec![0u8; SAVE_SIZE];
        assert_eq!(SaveLedger::read(&save, ledger.tag), None);
        save[OFF_LEDGER..OFF_LEDGER + LEDGER_SIZE].copy_from_slice(&ledger.to_bytes());
        assert_eq!(SaveLedger::read(&save, ledger.tag), Some(ledger));
        assert_eq!(SaveLedger::read(&save, seed_tag("SEED_2")), None);
        // the same bytes as memory_bridge.py's, see test_client_items in tools/test_apworld.py
        assert_eq!(ledger.to_bytes(), [0xE8, 0x89, 0xB2, 0x1E, 44, 1, 2, 0, 1, 0, 2, 1, 1, 128]);
    }

    #[test]
    fn peeled_stickers_are_known_by_room_and_spot() {
        let checks = peel_spots();
        for (room, spot) in [("mac_1_31", "SLN_04"), ("HEI_2_00", "SLN_01"), ("mac_1_f0", "SLN_F0_01"), ("w5_mag_10_after", "SLN_01")] {
            assert!(spot_check(&checks, room, spot).is_some(), "{room} {spot}");
        }
        assert_eq!(spot_check(&checks, "tst_71", "item_01"), None);
    }

    #[test]
    fn chat_names_items_by_their_players_game() {
        let mut names = Names::default();
        names.games = HashMap::from([(1, GAME_NAME.to_owned()), (2, "Other".to_owned())]);
        // the other game uses one of our ids for something else
        let game = json!({ "item_name_to_id": { "Hookshot": 77450006 }, "location_name_to_id": { "Well": 5 } });
        names.learn(&json!({ "cmd": "DataPackage", "data": { "games": { "Other": game } } }));
        let said = |parts: Value| format_print_json(parts.as_array().unwrap(), 1, &HashMap::new(), &names).into_iter().map(|span| span.text).collect::<String>();
        let line = json!([{ "text": "sent " }, { "type": "item_id", "text": "77450006", "player": 2 }, { "text": " at " }, { "type": "location_id", "text": "5", "player": 2 }]);
        assert_eq!(said(line), "sent Hookshot at Well");
        assert_eq!(said(json!([{ "type": "item_id", "text": "77450006", "player": 1 }])), "Comet Piece");
        assert_eq!(said(json!([{ "type": "item_id", "text": "99", "player": 2 }])), "an item");
    }

    #[test]
    fn placed_things_are_known_as_checks() {
        let check = |room: &str, sort: &str, flag: i32| {
            let level = level_of(room);
            let open: Vec<&ApLoc> = AP_LOCATIONS.iter().filter(|loc| loc.level == level).collect();
            placed_check(&open, room, sort, flag).map(|loc| loc.name)
        };
        assert_eq!(check("w2_sab_05", "SL_HAMMER", 10357), Some("W2-1 Drybake Desert - Peel Hammer (w2_sab_05 sln_01)"));
        for (sort, name) in [("REAL_FRIDGE", "Refrigerator"), ("REAL_OVEN", "Oven"), ("REAL_CAKE", "Cake")] {
            assert!(check("w4_yak_05_after", sort, -1).is_some_and(|check| check.ends_with(name)), "{sort}");
        }
        assert!(check("w3_tre_01", "REAL_BOOM_BOX", -1).is_some_and(|check| check.ends_with("Boombox")));
        assert!(check("iwa_2_08", "LUIGI_P", -1).is_some_and(|check| check.contains("Peel Luigi")));
        assert_eq!(check("w2_sab_05", "KURIBOO", -1), None);
    }

    #[test]
    fn decalburgs_plaza_is_not_the_ending() {
        let ap = ApManager::default();
        let done = |room: &str| {
            let mut save = vec![0u8; SAVE_SIZE];
            save[OFF_MAP..OFF_MAP + room.len()].copy_from_slice(room.as_bytes());
            ap.is_goal_complete(&save)
        };
        assert!(!done("mac_1_F") && !done("mac_1_f0") && !done("mac_1_00") && !done("w6_bos_04"));
        assert!(done("mac_1_50"));
        // a goal the old check got wrong isn't sent again
        let old: LocalSlotState = serde_json::from_str(r#"{"locally_checked":[5],"goal_reached":true}"#).unwrap();
        assert!(!old.goal_reached && old.locally_checked == [5]);
    }

    #[test]
    fn title_screen_asks_for_a_save_file() {
        let mut ap = ApManager::default();
        assert!(ap.connected_status().contains("Load a save file"));
        ap.in_save = true;
        assert_eq!(ap.connected_status(), "Connected · 0/0 checks");
    }

    #[test]
    fn map_opens_what_was_received() {
        let world_3 = BTreeSet::from(["World 3 Unlock"]);
        let nodes = open_nodes(0, &world_3, 5);
        assert!(nodes.contains("A06") && nodes.contains("C12") && !nodes.contains("B01") && !nodes.contains("X01"));
        let level = BTreeSet::from(["Level Unlock: W4-1 Snow Rise"]);
        let nodes = open_nodes(1, &level, 5);
        assert!(nodes.contains("D01") && nodes.contains("X02") && !nodes.contains("D02") && !nodes.contains("F01"));
        let royals = BTreeSet::from(["Royal Sticker 1", "Royal Sticker 4"]);
        assert!(open_nodes(2, &royals, 2).contains("F03") && !open_nodes(2, &royals, 3).contains("F01"));
    }
}
