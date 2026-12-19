//! Built-in Archipelago Multiworld Client, Chat, HUD Feed, and Save Memory Sync for Paper Mario: Sticker Star.
//! Connects directly from inside Zakuro (no external Python client window needed!), reads/writes the live
//! 9,904-byte SaveData block in emulated 3DS RAM, draws colour-coded item/chat toasts in the bottom-left corner,
//! opens an in-game chat box on `T`, and provides a full Archipelago connection & tracker window in the Esc menu & F2.

use std::collections::{BTreeSet, HashMap, VecDeque};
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
    ApItem, ApItemKind, Trigger, AP_ITEMS, AP_LOCATIONS, FLAG_MUSEUM_ALL, FLAG_MUSEUM_BTL, FLAG_MUSEUM_THG,
    FLAG_PARADE_SEEN, FLAG_W1_START, FLAG_W6_START, LEVEL_UNLOCK_FLAGS, ROYAL_GFLAGS, THINGS_INFO, WORLD_UNLOCK_FLAGS,
};
use super::sticker_star::{base as find_save_base, ALBUM, SAVE_SIZE};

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
const OFF_THINGS_LIST: usize = 0xE98;
const OFF_THINGS_COUNT: usize = 0xF98;
const OFF_THINGS_MASK: usize = 0xFA0;
const OFF_GS_BYTES: usize = 0x1A04;
const OFF_GAME_FLAGS: usize = 0x1B44;
const OFF_AREA_FLAGS: usize = 0x1E04;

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

#[derive(Default, Serialize, Deserialize)]
struct LocalSlotState {
    applied_item_index: usize,
    starting_coins_granted: bool,
    pending_consumables: Vec<i64>,
    locally_checked: Vec<i64>,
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
    cleared_thing_room_bits: BTreeSet<u8>,

    pub log_lines: VecDeque<FeedLine>,
    frame_counter: u64,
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
            cleared_thing_room_bits: BTreeSet::new(),
            log_lines: VecDeque::new(),
            frame_counter: 0,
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

fn loc_name_by_id(id: i64) -> &'static str {
    let idx = (id - 77440001) as usize;
    AP_LOCATIONS.get(idx).filter(|l| l.id == id).map_or("Unknown Location", |l| l.name)
}

impl ApManager {
    pub fn push_feed(&mut self, line: FeedLine) {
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

    pub fn tick_game(&mut self, system: &mut System) {
        self.frame_counter += 1;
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
                    self.seed_key = seed_key;
                    self.slot_data = slot_data;
                    self.players = players;
                    self.checked_locations = checked.into_iter().collect();
                    self.missing_locations = missing.into_iter().collect();
                    self.items_received.clear();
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
                    let (done, total) = self.summary_counts();
                    self.status_msg = format!("Connected · {done}/{total} checks");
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
                    let (done, total) = self.summary_counts();
                    if self.conn_state == ConnState::Connected {
                        self.status_msg = format!("Connected · {done}/{total} checks");
                    }
                }
                WsIn::Feed(spans) => {
                    self.push_feed(FeedLine { spans, at: Instant::now() });
                }
                WsIn::DeathLink(src) => {
                    self.push_feed(FeedLine::plain(format!("DeathLink from {src}!"), Color32::from_rgb(240, 140, 130)));
                    let base = find_save_base(system);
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

        // Poll game memory every 15 frames (~4x per second)
        if self.frame_counter % 15 != 0 || self.conn_state != ConnState::Connected {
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

        // 2. Grant starting coins once
        if !self.local.starting_coins_granted {
            let sc = self.slot_data.get("starting_coins").copied().unwrap_or(0) as i32;
            if sc > 0 {
                add_coins(system, base, &mut save, sc);
            }
            self.local.starting_coins_granted = true;
            self.save_local_slot_state();
        }

        // 3. Resync permanent unlocks on load / connect
        if self.force_resync {
            let upto = self.local.applied_item_index.min(self.items_received.len());
            let codes: Vec<i64> = self.items_received[..upto].iter().map(|ni| ni.item).collect();
            for code in codes {
                apply_item(system, base, &mut save, code, true);
            }
            self.apply_world_map_unlocks(system, base, &mut save);
            self.force_resync = false;
        }

        // 4. Retry queued consumables when album has room
        if !self.local.pending_consumables.is_empty() {
            let pending = std::mem::take(&mut self.local.pending_consumables);
            let mut still = Vec::new();
            for code in pending {
                if !apply_item(system, base, &mut save, code, false) {
                    still.push(code);
                }
            }
            let changed = still.len();
            self.local.pending_consumables = still;
            if changed == 0 {
                self.save_local_slot_state();
            }
        }

        // 5. Apply newly received items from Archipelago server
        let mut dirty = false;
        while self.local.applied_item_index < self.items_received.len() {
            let code = self.items_received[self.local.applied_item_index].item;
            let ok = apply_item(system, base, &mut save, code, false);
            if !ok {
                self.local.pending_consumables.push(code);
                if let Some(it) = item_by_code(code) {
                    self.push_feed(FeedLine::plain(
                        format!("Album full! Queued '{}' until space opens.", it.name),
                        Color32::from_rgb(233, 196, 106),
                    ));
                }
            }
            self.local.applied_item_index += 1;
            dirty = true;
        }
        if dirty {
            self.apply_world_map_unlocks(system, base, &mut save);
            self.save_local_slot_state();
        }

        // 6. Scan all 1,671 check locations!
        system.memory.read_bytes(base, &mut save);
        let new_checks = self.scan_locations(system, base, &mut save);
        if !new_checks.is_empty() {
            for &lid in &new_checks {
                self.missing_locations.remove(&lid);
                self.checked_locations.insert(lid);
                if !self.local.locally_checked.contains(&lid) {
                    self.local.locally_checked.push(lid);
                }
            }
            self.save_local_slot_state();
            let (done, total) = self.summary_counts();
            self.status_msg = format!("Connected · {done}/{total} checks");
            if let Some(tx) = &self.tx {
                let _ = tx.send(WsOut::Checks(new_checks));
            }
        }

        // 7. DeathLink check
        let hp = read_u32(&save, OFF_HP);
        if self.slot_data.get("death_link").copied().unwrap_or(0) != 0 {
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
        if !self.goal_sent && self.is_goal_complete(&save) {
            self.goal_sent = true;
            if let Some(tx) = &self.tx {
                let _ = tx.send(WsOut::Goal);
            }
            self.push_feed(FeedLine::plain("GOAL COMPLETED! Victory sent to Archipelago!", Color32::from_rgb(114, 190, 156)));
        }
    }

    fn ap_granted_thing_bits(&self) -> BTreeSet<u8> {
        let upto = self.local.applied_item_index.min(self.items_received.len());
        let mut bits = BTreeSet::new();
        for ni in &self.items_received[..upto] {
            if let Some(it) = item_by_code(ni.item) {
                if it.kind == ApItemKind::Thing {
                    bits.insert(it.payload as u8);
                }
            }
        }
        bits
    }

    fn apply_world_map_unlocks(&self, system: &mut System, base: u32, save: &mut [u8]) {
        let mode = self.slot_data.get("level_unlock_mode").copied().unwrap_or(0);
        let req_royals = self.slot_data.get("required_royal_stickers").copied().unwrap_or(5);
        let mut bits: Vec<u16> = vec![FLAG_W1_START];

        let mut received_names = BTreeSet::new();
        let mut royal_count = 0i64;
        for ni in &self.items_received {
            if let Some(it) = item_by_code(ni.item) {
                received_names.insert(it.name);
                if it.kind == ApItemKind::Royal {
                    royal_count += 1;
                }
            }
        }

        if mode == 2 {
            for w in 0..=5 {
                bits.extend_from_slice(WORLD_UNLOCK_FLAGS[w]);
            }
        } else if mode == 0 {
            bits.extend_from_slice(WORLD_UNLOCK_FLAGS[1]);
            if received_names.contains("Surfshine Harbor Unlock") {
                bits.extend_from_slice(WORLD_UNLOCK_FLAGS[0]);
            }
            for w in 2..=5 {
                let key = format!("World {w} Unlock");
                if received_names.contains(key.as_str()) {
                    bits.extend_from_slice(WORLD_UNLOCK_FLAGS[w]);
                }
            }
        } else if mode == 1 {
            bits.extend_from_slice(WORLD_UNLOCK_FLAGS[1]);
            for &(kname, kbits) in &LEVEL_UNLOCK_FLAGS {
                if received_names.contains(kname) {
                    bits.extend_from_slice(kbits);
                }
            }
        }

        if royal_count >= req_royals {
            if mode != 1 {
                bits.extend_from_slice(WORLD_UNLOCK_FLAGS[6]);
            } else {
                bits.push(FLAG_W6_START);
            }
        }
        set_gflags_batch(system, base, save, &bits);
    }

    fn scan_locations(&mut self, system: &mut System, base: u32, save: &mut [u8]) -> Vec<i64> {
        let mp = read_cstr(save, OFF_MAP, 16).to_ascii_lowercase();
        let raw_lvl = mp.split('_').take(2).collect::<Vec<_>>().join("_");
        let cur_lvl = match raw_lvl.as_str() {
            "mac_m" | "mac_mb" | "mac_mr" => "mac_1",
            other => other,
        };

        let granted_things = self.ap_granted_thing_bits();
        let filter_by_missing = !self.missing_locations.is_empty() || !self.checked_locations.is_empty();
        let mut newly = Vec::new();

        for loc in &AP_LOCATIONS {
            if self.checked_locations.contains(&loc.id) || (filter_by_missing && !self.missing_locations.contains(&loc.id)) {
                continue;
            }
            let hit = match loc.trigger {
                Trigger::GFlag(bits) => bits.iter().any(|&b| get_flag(save, i32::from(b))),
                Trigger::AFlag(lvl, bits) => cur_lvl == lvl && bits.iter().any(|&b| get_flag(save, i32::from(b))),
                Trigger::ThingBit(bit, room_prefix) => {
                    if !granted_things.contains(&bit) {
                        if get_thing_bit(save, bit) {
                            set_thing_bit(system, base, save, bit, false);
                            true
                        } else {
                            false
                        }
                    } else {
                        let in_room = !room_prefix.is_empty() && mp.starts_with(room_prefix);
                        if in_room {
                            if !self.cleared_thing_room_bits.contains(&bit) {
                                set_thing_bit(system, base, save, bit, false);
                                self.cleared_thing_room_bits.insert(bit);
                                false
                            } else if get_thing_bit(save, bit) {
                                self.cleared_thing_room_bits.remove(&bit);
                                true
                            } else {
                                false
                            }
                        } else {
                            if self.cleared_thing_room_bits.remove(&bit) {
                                set_thing_bit(system, base, save, bit, true);
                            }
                            false
                        }
                    }
                }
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
        let bowser_beaten = get_flag(save, i32::from(FLAG_PARADE_SEEN))
            || mp.starts_with("mac_1_50")
            || mp.starts_with("mac_1_f")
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
                    let things = self.ap_granted_thing_bits().len();
                    let lvl_prefix = current_map.split('_').take(2).collect::<Vec<_>>().join("_").to_ascii_lowercase();
                    let (ldone, ltot) = self.level_counts(match lvl_prefix.as_str() {
                        "mac_m" | "mac_mb" | "mac_mr" => "mac_1",
                        s => s,
                    });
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
                        "PrintJSON" => {
                            if let Some(data) = pkt.get("data").and_then(Value::as_array) {
                                let spans = format_print_json(data, my_slot, &players);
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

fn format_print_json(parts: &[Value], my_slot: i64, players: &HashMap<i64, String>) -> Vec<FeedSpan> {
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
                let name = item_by_code(code).map_or_else(|| raw_text.to_owned(), |it| it.name.to_owned());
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
                let name = if p == my_slot { loc_name_by_id(lid).to_owned() } else { raw_text.to_owned() };
                (name, Color32::from_rgb(114, 210, 156)) // Location green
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

fn set_gflags_batch(system: &mut System, base: u32, save: &mut [u8], bits: &[u16]) {
    let mut changed = false;
    for &b in bits {
        let bit = usize::from(b);
        if bit < 4096 {
            let idx = OFF_GAME_FLAGS + (bit >> 3);
            let mask = 1u8 << (bit & 7);
            if save[idx] & mask == 0 {
                save[idx] |= mask;
                changed = true;
            }
        }
    }
    if changed {
        system.memory.write_bytes(base + OFF_GAME_FLAGS as u32, &save[OFF_GAME_FLAGS..OFF_GAME_FLAGS + 512]);
    }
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

fn add_max_hp(system: &mut System, base: u32, save: &mut [u8], delta: u32) {
    let hp = read_u32(save, OFF_HP);
    let max_hp = read_u32(save, OFF_MAX_HP);
    let new_max = (max_hp + delta).min(175);
    let new_hp = (hp + delta).min(new_max);
    save[OFF_HP..OFF_HP + 4].copy_from_slice(&new_hp.to_le_bytes());
    save[OFF_MAX_HP..OFF_MAX_HP + 4].copy_from_slice(&new_max.to_le_bytes());
    system.memory.write_bytes(base + OFF_HP as u32, &save[OFF_HP..OFF_HP + 8]);
}

fn add_album_page(system: &mut System, base: u32, save: &mut [u8], delta: u32) {
    let pages = read_u32(save, OFF_PAGES).clamp(2, 18);
    let next = (pages + delta).clamp(2, 18);
    save[OFF_PAGES..OFF_PAGES + 4].copy_from_slice(&next.to_le_bytes());
    system.memory.write_bytes(base + OFF_PAGES as u32, &next.to_le_bytes());
}

fn give_royal_sticker(system: &mut System, base: u32, save: &mut [u8], world_num: u8) {
    if !(1..=5).contains(&world_num) {
        return;
    }
    let mask = read_u32(save, OFF_ROYAL_MASK) | (1u32 << (world_num - 1));
    save[OFF_ROYAL_MASK..OFF_ROYAL_MASK + 4].copy_from_slice(&mask.to_le_bytes());
    system.memory.write_bytes(base + OFF_ROYAL_MASK as u32, &mask.to_le_bytes());
    set_gflags_batch(system, base, save, &[ROYAL_GFLAGS[usize::from(world_num - 1)]]);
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
    let pages = (read_u32(save, OFF_PAGES).clamp(1, 18)) as usize;
    place_in_pages(system, base, save, ALBUM as usize, pages, sticker_id, sticker_dims, false)
}

fn give_scrap(system: &mut System, base: u32, save: &mut [u8], scrap_id: u16) -> bool {
    set_gflags_batch(system, base, save, &[109]);
    place_in_pages(system, base, save, OFF_SCRAPBOOK, 9, scrap_id, scrap_dims, true)
}

fn give_thing(system: &mut System, base: u32, save: &mut [u8], bit: u8, resync_only: bool) -> bool {
    let Some(info) = THINGS_INFO.get(usize::from(bit)) else { return true };
    let already_had = get_thing_bit(save, bit);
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
    set_gflags_batch(system, base, save, &[109, 110]);
    if !resync_only || !already_had {
        let _ = give_album_sticker(system, base, save, info.sticker_id);
    }
    true
}

fn apply_item(system: &mut System, base: u32, save: &mut [u8], code: i64, resync_only: bool) -> bool {
    let Some(it) = item_by_code(code) else { return true };
    match it.kind {
        ApItemKind::Royal => {
            give_royal_sticker(system, base, save, it.payload as u8);
            true
        }
        ApItemKind::WorldKey | ApItemKind::LevelKey | ApItemKind::Comet => true,
        ApItemKind::Thing => give_thing(system, base, save, it.payload as u8, resync_only),
        ApItemKind::Scrap => give_scrap(system, base, save, it.payload as u16),
        _ if resync_only => true,
        ApItemKind::Heart => {
            add_max_hp(system, base, save, it.payload as u32);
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
            let mut placed = 0;
            for _ in 0..3 {
                if give_album_sticker(system, base, save, 0x77) {
                    placed += 1;
                }
            }
            placed > 0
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
    mgr.local.applied_item_index = mgr.items_received.len();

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
