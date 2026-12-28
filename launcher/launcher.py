"""Paper Mario: Sticker Star x Archipelago - Launcher & Installer backend.
Give it your own decrypted European Sticker Star ROM (00040000000A5F00) and it does the rest:
  1. Installs the patched Zakuro PC Recomp engine with the built-in Archipelago client into your chosen Game folder.
  2. Recompiles your 3DS ROM into native PC code on first run (auto-downloading portable Zig if no C compiler is present).
  3. Installs `sticker_star.apworld` (1,671 checks) and `Paper Mario Sticker Star.yaml` into Archipelago.
  4. Starts the game and connects directly to your Archipelago server & slot in-game!

Nothing from the copyrighted game is bundled or downloaded.
Run from source:  python launcher/launcher.py
Build the .exe:   python launcher/build_launcher.py
"""
import ctypes
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
from typing import Callable, Dict, Optional, Tuple

VERSION = "0.2.4"
REPO = "https://github.com/Boi-027/SPMSSArchipelago"
RELEASES_API = "https://api.github.com/repos/Boi-027/SPMSSArchipelago/releases"  # /latest leaves out pre-releases
LAUNCHER_ASSET = "SPMSS.AP.Launcher.exe"
SOURCE_NAME = "Sticker Star Remaster 1.1"
TESTED_TITLE_ID = "00040000000A5F00"
NEEDED_GB = 2

BASE = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE_DIR = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else BASE

CONFIG = os.environ.get("SPMSS_AP_LAUNCHER_CONFIG") or os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")), "SPMSS AP Launcher", "config.json"
)

LANGUAGES = {
    "english": "English",
    "french": "Français",
    "german": "Deutsch",
    "spanish": "Español",
    "italian": "Italiano",
}
RESOLUTIONS = {2: "2x (480p)", 3: "3x (720p)", 4: "4x (960p)", 5: "5x (1200p HD)"}
NO_WINDOW = 0x08000000


def resource_path(*parts: str) -> str:
    for root in (BASE, EXE_DIR):
        p = os.path.join(root, *parts)
        if os.path.exists(p):
            return p
    return os.path.join(BASE, *parts)


def default_archipelago() -> str:
    for p in (r"C:\ProgramData\Archipelago", os.path.expandvars(r"%LOCALAPPDATA%\Archipelago")):
        if os.path.exists(os.path.join(p, "ArchipelagoLauncher.exe")) or os.path.isdir(os.path.join(p, "custom_worlds")):
            return p
    return ""


def clean_env(base_env: Optional[dict] = None) -> dict:
    """Strips PyInstaller's _MEIPASS / _PYI environment variables so child executables never load incompatible DLLs."""
    src = base_env if base_env is not None else os.environ
    if getattr(sys, "frozen", False):
        return {k: v for k, v in src.items() if not k.startswith("_PYI") and k != "_MEIPASS2"}
    return dict(src)


def find_local_rom() -> str:
    for root in (EXE_DIR, BASE):
        try:
            entries = sorted(os.listdir(root)) if os.path.isdir(root) else []
        except OSError:
            continue
        for f in entries:
            if f.lower().endswith((".3ds", ".cia", ".cci", ".cxi")):
                cand = os.path.join(root, f)
                if not check_rom(cand):
                    return cand
    return ""


def load_config() -> dict:
    has_local_zak = False
    try:
        has_local_zak = os.path.isfile(os.path.join(EXE_DIR, "zakuro.exe")) and os.access(EXE_DIR, os.W_OK)
    except OSError:
        pass
    default_home = EXE_DIR if has_local_zak else (os.environ.get("SystemDrive", "C:") + "\\SPMSSAP")
    cfg = {
        "rom": find_local_rom(),
        "home": default_home,
        "archipelago": default_archipelago(),
        "language": "english",
        "resolution": 5,
        "skip_intro": True,
    }
    try:
        with open(CONFIG, encoding="utf8") as f:
            saved = json.load(f)
        cfg.update({k: v for k, v in saved.items() if k in cfg and isinstance(v, type(cfg[k]))})
    except (OSError, ValueError, AttributeError):
        pass
    if cfg.get("language") not in LANGUAGES:
        cfg["language"] = "english"
    if cfg.get("resolution") not in RESOLUTIONS:
        cfg["resolution"] = 5
    if not cfg["rom"]:
        cfg["rom"] = find_local_rom()
    return cfg


def save_config(cfg: dict) -> None:
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w", encoding="utf8") as f:
            json.dump(cfg, f, indent=1)
    except OSError:
        pass


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_rom(path: str) -> str:
    """Returns '' if valid decrypted European Paper Mario: Sticker Star dump, else human-readable reason."""
    if not path or not os.path.isfile(path):
        return "Choose your own dump of the European version, decrypted."
    low = path.lower()
    if low.endswith(".cia"):
        # Validate via zakuro --title-id if available, else size check
        zak = find_zakuro()
        if zak:
            try:
                out = subprocess.run([zak, "--title-id", path], capture_output=True, text=True, timeout=6, creationflags=NO_WINDOW, env=clean_env())
                if out.returncode == 0:
                    tid = out.stdout.strip().upper()
                    if tid != TESTED_TITLE_ID:
                        return f"This is title {tid}. The European version ({TESTED_TITLE_ID}) is needed."
                    return ""
                if "encrypt" in (out.stderr or "").lower():
                    return "This CIA is encrypted. Dump a decrypted copy with GodMode9."
            except Exception:
                pass
        return "" if os.path.getsize(path) > 100_000_000 else "The file is too small to be Paper Mario: Sticker Star."
    try:
        with open(path, "rb") as f:
            head = f.read(0x200)
            at = 0
            if head[0x100:0x104] == b"NCSD":
                at = struct.unpack_from("<I", head, 0x120)[0] * 0x200
                f.seek(at)
                head = f.read(0x200)
            if head[0x100:0x104] != b"NCCH":
                return "This isn't a 3DS game (.3ds, .cia, .cci or .cxi)."
            program_id = struct.unpack_from("<Q", head, 0x118)[0]
            product = head[0x150:0x160].rstrip(b"\0").decode("ascii", "replace")
            if not product.startswith("CTR-P-AG5") and f"{program_id:016X}" != TESTED_TITLE_ID:
                return f"This is another game ({product})."
            if f"{program_id:016X}" != TESTED_TITLE_ID:
                region = {"E": "the American", "J": "the Japanese"}.get(product[-1:], "another region's")
                return f"This is {region} version. The European one (CTR-P-AG5P / {TESTED_TITLE_ID}) is needed."
            ncch_flags7 = head[0x18F]
            f.seek(at + 0x200)
            exh_sig = f.read(8)
            # Decrypted NCCH either has NoCrypto bit (0x04) or readable ASCII process name in ExHeader ("pm4" / "CtrApp")
            if not (ncch_flags7 & 0x04) and not all(b == 0 or 32 <= b < 127 for b in exh_sig):
                return "This ROM is encrypted. A decrypted dump from GodMode9 is needed."
    except (OSError, struct.error):
        return "The file can't be read."
    return ""


def find_zakuro(cfg: Optional[dict] = None) -> str:
    # Always prefer the bundled zakuro.exe first so updates to the Archipelago client take effect immediately!
    candidates = [
        resource_path("zakuro.exe"),
    ]
    if cfg and cfg.get("home"):
        candidates.append(os.path.join(cfg["home"], "zakuro.exe"))
    candidates.append(os.path.join(EXE_DIR, "zakuro.exe"))
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return ""


def find_apworld() -> str:
    for c in (resource_path("sticker_star.apworld"), resource_path("dist", "sticker_star.apworld")):
        if os.path.isfile(c):
            return c
    return ""


def find_yaml() -> str:
    return resource_path("Paper Mario Sticker Star.yaml")


def recompiled_dll_path() -> str:
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    return os.path.join(appdata, "3dsrecomp", f"{TESTED_TITLE_ID}.dll")


def built(cfg: dict) -> bool:
    zak_installed = os.path.isfile(os.path.join(cfg["home"], "zakuro.exe")) or bool(find_zakuro(cfg))
    return zak_installed and os.path.isfile(recompiled_dll_path()) and not check_rom(cfg["rom"])


def status(cfg: dict) -> Dict[str, Tuple[str, str]]:
    out: Dict[str, Tuple[str, str]] = {}
    prob = check_rom(cfg["rom"]) if cfg["rom"] else "Choose your own dump of the European version, decrypted."
    out["rom"] = ("ok", "European version (CTR-P-AG5P), decrypted. It stays where it is.") if not prob else ("bad", prob)

    home = cfg["home"]
    if not home or not os.path.isabs(home) or home.startswith("\\\\"):
        out["home"] = ("bad", "Choose a folder on one of this PC's drives, such as C:\\SPMSSAP.")
    else:
        norm_h = os.path.normcase(os.path.abspath(home))
        prog_dirs = [
            os.path.normcase(os.environ.get("ProgramFiles", r"C:\Program Files")),
            os.path.normcase(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
            os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows")),
        ]
        if any(norm_h == pd or norm_h.startswith(pd + os.sep) for pd in prog_dirs if pd):
            out["home"] = ("bad", "Choose a normal folder outside Program Files / Windows, such as C:\\SPMSSAP.")
        else:
            out["home"] = ("ok", f"{SOURCE_NAME} & Archipelago client live here.")

    out["build"] = ("ok", "Installed on this PC") if built(cfg) else ("todo", "Recompiled on this PC from your ROM (once).")

    ap = cfg["archipelago"]
    apw = find_apworld()
    if ap and os.path.isdir(ap) and apw:
        dest = os.path.join(ap, "custom_worlds", "sticker_star.apworld")
        try:
            same = os.path.isfile(dest) and sha256(dest) == sha256(apw)
        except OSError:
            same = False
        out["world"] = ("ok", "sticker_star.apworld (1,671 checks) installed in Archipelago.") if same else ("todo", "Installs sticker_star.apworld into Archipelago's custom_worlds.")
    else:
        out["world"] = ("off", "Choose Archipelago's folder (C:\\ProgramData\\Archipelago) to install sticker_star.apworld.")
    return out


class Runner:
    process: Optional[subprocess.Popen] = None
    stopped: bool = False

    def run(self, args, cwd: str, on_line: Callable[[str], None], env=None) -> int:
        if self.stopped:
            raise RuntimeError("Stopped.")
        self.process = subprocess.Popen(
            args,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf8",
            errors="replace",
            env=env,
            creationflags=NO_WINDOW | 0x00004000,
        )
        assert self.process.stdout is not None
        for text in self.process.stdout:
            on_line(text.rstrip())
        code = self.process.wait()
        self.process = None
        if self.stopped:
            raise RuntimeError("Stopped.")
        return code

    def stop(self) -> None:
        self.stopped = True
        if (p := self.process) and p.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], creationflags=NO_WINDOW, capture_output=True)


def apply_game_settings(cfg: dict) -> None:
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    zdir = os.path.join(appdata, "zakuro")
    os.makedirs(zdir, exist_ok=True)
    spath = os.path.join(zdir, "settings.toml")
    sec = f"[per_game.{TESTED_TITLE_ID}]"
    text = open(spath, encoding="utf8", errors="ignore").read() if os.path.isfile(spath) else ""
    lang = cfg.get("language", "english")
    res = int(cfg.get("resolution", 5))
    if sec not in text:
        if text and not text.endswith("\n"):
            text += "\n"
        text += f"\n{sec}\nresolution = {res}\nlanguage = \"{lang}\"\n"
        with open(spath, "w", encoding="utf8") as f:
            f.write(text)
    else:
        # Update language & resolution in place
        text = re.sub(r'(language\s*=\s*")[^"]+(")', rf'\g<1>{lang}\2', text)
        text = re.sub(r"(resolution\s*=\s*)\d+", rf"\g<1>{res}", text)
        with open(spath, "w", encoding="utf8") as f:
            f.write(text)

    qol_dir = os.path.join(zdir, "qol")
    os.makedirs(qol_dir, exist_ok=True)
    qol_files = [f for f in os.listdir(qol_dir) if f.startswith(TESTED_TITLE_ID) and f.endswith(".toml")]
    target_qol = os.path.join(qol_dir, qol_files[0] if qol_files else f"{TESTED_TITLE_ID}-remaster.toml")
    qtext = open(target_qol, encoding="utf8", errors="ignore").read() if os.path.isfile(target_qol) else ""
    val = "1" if cfg.get("skip_intro", True) else "0"
    if "skip_intro" in qtext:
        qtext = re.sub(r"skip_intro\s*=\s*\d+", f"skip_intro = {val}", qtext)
    else:
        qtext = (qtext.rstrip() + f"\nskip_intro = {val}\n").lstrip()
    with open(target_qol, "w", encoding="utf8") as f:
        f.write(qtext)


def install_apworld(cfg: dict) -> None:
    ap = cfg.get("archipelago", "")
    apw = find_apworld()
    yml = find_yaml()
    if not ap or not os.path.isdir(ap) or not apw:
        return
    cworlds = os.path.join(ap, "custom_worlds")
    players = os.path.join(ap, "Players")
    try:
        os.makedirs(cworlds, exist_ok=True)
        shutil.copy2(apw, os.path.join(cworlds, "sticker_star.apworld"))
        if os.path.isfile(yml):
            os.makedirs(players, exist_ok=True)
            dst_yml = os.path.join(players, "Paper Mario Sticker Star.yaml")
            if not os.path.exists(dst_yml):
                shutil.copy2(yml, dst_yml)
    except OSError:
        try:
            ps = f"New-Item -ItemType Directory -Force '{cworlds}' | Out-Null; Copy-Item -Force '{apw}' '{os.path.join(cworlds, 'sticker_star.apworld')}';"
            if os.path.isfile(yml):
                ps += f" New-Item -ItemType Directory -Force '{players}' | Out-Null; Copy-Item -Force '{yml}' '{os.path.join(players, 'Paper Mario Sticker Star.yaml')}';"
            ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", f'-NoProfile -WindowStyle Hidden -Command "{ps}"', None, 0)
        except Exception:
            pass


def copy_yaml(cfg: dict) -> str:
    os.makedirs(cfg["home"], exist_ok=True)
    dst = os.path.join(cfg["home"], "Paper Mario Sticker Star.yaml")
    src = find_yaml()
    if not os.path.exists(dst) and os.path.isfile(src):
        shutil.copy2(src, dst)
    return dst


def setup(cfg: dict, log: Callable[[str], None], step: Callable[[str, float], None] = lambda k, f: None, runner: Optional[Runner] = None) -> None:
    runner = runner or Runner()
    prob = check_rom(cfg["rom"])
    if prob:
        raise RuntimeError(prob)
    if game_running():
        raise RuntimeError("Close the game (zakuro.exe) first.")

    home = cfg["home"]
    os.makedirs(home, exist_ok=True)
    log("Installing Sticker Star PC Recomp engine")
    step("source", 0.4)

    src_zak = find_zakuro(cfg)
    if not src_zak:
        raise RuntimeError("zakuro.exe was not found in the installer bundle.")
    dst_zak = os.path.join(home, "zakuro.exe")
    if os.path.abspath(src_zak) != os.path.abspath(dst_zak):
        if os.path.isfile(dst_zak):
            os.chmod(dst_zak, 0o777)
        shutil.copy2(src_zak, dst_zak)

    for extra in ("LICENSE-zakuro.txt", "LICENSE.txt", "LICENSE"):
        sp = resource_path(extra)
        if os.path.isfile(sp):
            dp = os.path.join(home, os.path.basename(sp))
            if os.path.abspath(sp) != os.path.abspath(dp):
                shutil.copy2(sp, dp)

    apw = find_apworld()
    if apw:
        dp = os.path.join(home, "sticker_star.apworld")
        if os.path.abspath(apw) != os.path.abspath(dp):
            shutil.copy2(apw, dp)

    copy_yaml(cfg)
    if getattr(sys, "frozen", False):
        cur_exe = os.path.abspath(sys.executable)
        dst_exe = os.path.join(home, os.path.basename(cur_exe))
        if cur_exe != os.path.abspath(dst_exe):
            try:
                shutil.copy2(cur_exe, dst_exe)
            except OSError:
                pass

    apply_game_settings(cfg)
    step("source", 1.0)

    if not os.path.isfile(recompiled_dll_path()):
        log("Translating the game's ARM code for PC (takes 3–20 min once)")
        step("build", 0.05)
        env = clean_env()
        msys_bin = r"C:\msys64\ucrt64\bin"
        if os.path.isdir(msys_bin):
            env["PATH"] = msys_bin + ";" + env.get("PATH", "")

        cmd = [dst_zak, "--recompile", cfg["rom"], "--download-compiler"]
        t0 = time.time()
        last_lines = []
        log_path = os.path.join(home, "build.log")
        with open(log_path, "w", encoding="utf8") as lf:
            def on_line(t: str) -> None:
                lf.write(t + "\n")
                lf.flush()
                last_lines.append(t)
                del last_lines[:-40]
                if t.startswith("progress "):
                    parts = t.split(" ", 2)
                    try:
                        frac = float(parts[1])
                        if len(parts) > 2 and parts[2].strip():
                            log(parts[2].strip())
                        step("build", min(0.98, max(0.02, frac)))
                        return
                    except ValueError:
                        pass
                low = t.lower()
                if m := re.search(r"(\d{1,3})\s*%", t):
                    step("build", min(0.96, 0.10 + 0.85 * int(m.group(1)) / 100.0))
                elif "zig" in low or "download" in low:
                    log("Downloading portable Zig compiler")
                    step("build", 0.12)
                elif "lift" in low or "translat" in low:
                    log("Translating 3DS instructions to C")
                    step("build", 0.25)
                elif "compil" in low or "cc" in low:
                    log("Compiling the game")
                    step("build", min(0.93, 0.32 + min(1.0, (time.time() - t0) / 900.0) * 0.60))
                elif "link" in low:
                    log("Linking native PC library")
                    step("build", 0.96)
                else:
                    step("build", min(0.90, 0.15 + min(1.0, (time.time() - t0) / 960.0) * 0.75))

            rc = runner.run(cmd, home, on_line, env)
        if rc != 0 or not os.path.isfile(recompiled_dll_path()):
            why = next((l for l in reversed(last_lines) if l.strip()), "See build.log in the game folder.")
            raise RuntimeError(f"Recompile failed: {why[:160]}")
    step("build", 1.0)

    log("Installing sticker_star.apworld into Archipelago")
    install_apworld(cfg)
    step("world", 1.0)
    log("All set. Press Play!")


def ini_path(cfg: dict) -> str:
    return os.path.join(cfg["home"], "archipelago.ini")


def read_ini(cfg: dict) -> Dict[str, str]:
    try:
        with open(ini_path(cfg), encoding="utf8") as f:
            return dict(line.rstrip("\n").split("=", 1) for line in f if "=" in line)
    except OSError:
        return {}


def game_running() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq zakuro.exe", "/NH"], capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
        return "zakuro.exe" in (out.stdout or "").lower()
    except Exception:
        return False


def game_dir(cfg: dict) -> str:
    return cfg["home"]


def sync_bundled_zakuro(cfg: dict) -> str:
    """Ensures cfg['home']/zakuro.exe matches the launcher's bundled Archipelago-enabled zakuro.exe."""
    bundled = resource_path("zakuro.exe")
    home = cfg.get("home", "")
    if home and os.path.isfile(bundled):
        os.makedirs(home, exist_ok=True)
        dst = os.path.join(home, "zakuro.exe")
        if os.path.abspath(bundled) != os.path.abspath(dst):
            need_copy = not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(bundled) or sha256(dst) != sha256(bundled)
            if need_copy:
                try:
                    if os.path.isfile(dst):
                        os.chmod(dst, 0o777)
                    shutil.copy2(bundled, dst)
                except OSError:
                    return bundled
        return dst if os.path.isfile(dst) else bundled
    return find_zakuro(cfg)


def sync_launcher(cfg: dict, exe: str = sys.executable) -> None:
    """Keeps the launcher setup put in the game folder as new as this one: an older one puts its older game back."""
    copy = os.path.join(cfg["home"], LAUNCHER_ASSET)
    try:
        if os.path.isfile(copy) and os.path.getmtime(copy) < os.path.getmtime(exe) and not os.path.samefile(copy, exe):
            shutil.copy2(exe, copy)
    except OSError:
        pass


def play(cfg: dict, server: str, slot: str, password: str) -> None:
    """Starts Zakuro with the player's ROM and connects the built-in in-game Archipelago client when slot is given.
    The password is passed in memory via environment variable only, never saved to disk."""
    apply_game_settings(cfg)
    install_apworld(cfg)
    if getattr(sys, "frozen", False):
        sync_launcher(cfg)
    zak = sync_bundled_zakuro(cfg)
    if not zak:
        raise OSError("zakuro.exe not found. Run Build first.")

    env = clean_env()
    env["SPMSS_AP_VERSION"] = VERSION

    if slot:
        os.makedirs(cfg["home"], exist_ok=True)
        with open(ini_path(cfg), "w", encoding="utf8", newline="\n") as f:
            f.write(f"server={server}\nslot={slot}\n")
        env["SPMSS_AP_CONNECT"] = "1"
        env["SPMSS_AP_SERVER"] = server
        env["SPMSS_AP_SLOT"] = slot
        if password:
            env["SPMSS_AP_PASSWORD"] = password

    subprocess.Popen([zak, "--fullscreen", cfg["rom"]], cwd=cfg["home"], env=env)


def newer_release() -> Optional[dict]:
    """The newest release with a launcher that's newer than this one ({version, url, sha256}), None when up to date.
    Raises OSError or ValueError when it can't be told."""
    req = urllib.request.Request(RELEASES_API, headers={"User-Agent": "SPMSS-AP-Launcher"})
    with urllib.request.urlopen(req, timeout=10) as r:
        releases = json.load(r)
    nums = lambda v: [int(n) for n in re.findall(r"\d+", v)]
    found = [
        {"version": rel["tag_name"].lstrip("v"), "url": a["browser_download_url"], "sha256": (a.get("digest") or "").removeprefix("sha256:")}
        for rel in releases if not rel["draft"]
        for a in rel["assets"] if a["name"] == LAUNCHER_ASSET
    ]
    best = max(found, key=lambda f: nums(f["version"]), default=None)
    return best if best and nums(best["version"]) > nums(VERSION) else None


def install_update(update: dict, progress: Callable[[float], None], exe: str = sys.executable) -> None:
    """Downloads the new launcher, checks it and puts it in this one's place. The game and apworld it bundles are
    installed by the next Play."""
    if not update["url"].startswith(REPO + "/releases/download/"):
        raise RuntimeError("The update isn't from the project's releases.")
    new, old = exe + ".new", exe + ".old"
    try:
        req = urllib.request.Request(update["url"], headers={"User-Agent": "SPMSS-AP-Launcher"})
        with urllib.request.urlopen(req, timeout=30) as r, open(new, "wb") as f:
            size, got = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 18):
                f.write(chunk)
                got += len(chunk)
                progress(got / size if size else 0.0)
        if sha256(new) != update["sha256"]:
            raise RuntimeError("The download is damaged. Try again.")
        # Windows can't overwrite a running program, but it can rename it
        os.replace(exe, old)
        try:
            os.replace(new, exe)
        except OSError:
            os.replace(old, exe)
            raise
    finally:
        if os.path.exists(new):
            os.remove(new)


def remove_old_launcher() -> None:
    """Clears what install_update left, once the launcher it replaced has closed."""
    old = sys.executable + ".old"
    for _ in range(20):
        try:
            if os.path.exists(old):
                os.remove(old)
            return
        except OSError:
            time.sleep(0.5)


def crash_log_path() -> str:
    base = os.environ.get("APPDATA", os.path.expanduser("~"))
    return os.path.join(base, "SPMSS AP Launcher", "crash.log")


def write_crash_log(details: str) -> None:
    for p in (crash_log_path(), os.path.join(EXE_DIR, "launcher-crash.log")):
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "a", encoding="utf8") as f:
                f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} (v{VERSION}) ===\n{details}\n")
            return
        except OSError:
            continue


if __name__ == "__main__":
    try:
        if "--setup" in sys.argv:
            setup(load_config(), lambda s: print(s, flush=True))
            sys.exit(0)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from ui import App
        if "--preview-out" in sys.argv:
            from ui import save_preview_screenshots
            out_dir = sys.argv[sys.argv.index("--preview-out") + 1]
            for p in save_preview_screenshots(out_dir):
                print("Saved:", p)
            sys.exit(0)
        App().mainloop()
    except SystemExit:
        raise
    except Exception:
        import traceback
        details = traceback.format_exc()
        write_crash_log(details)
        msg = f"The launcher hit a startup error:\n\n{details[-700:]}\n\nSaved to: {crash_log_path()}"
        try:
            ctypes.windll.user32.MessageBoxW(None, msg, "Sticker Star Archipelago — Crash Report", 0x10)
        except Exception:
            pass
        sys.exit(1)
