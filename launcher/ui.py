"""The launcher's window, matching the 3D Land Archipelago launcher style: a welcome page, a three-step setup (game file,
options, build), then one page to connect and play directly inside the game. The work itself is in launcher.py."""
import ctypes
from ctypes import wintypes
import math
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from tkinter import filedialog, messagebox

from PIL import Image, ImageDraw, ImageTk

import launcher as L

W, H, M = 960, 600, 64
INK, MUTED, LINE, PANEL = "#F1F2F4", "#A7AAB2", "#33353C", "#23252A"
BLUE, GREEN, LINK, RED = "#4162DC", "#72BE9C", "#B8C8FA", "#F08C82"
TOP, BOTTOM, FIELD = (27, 29, 35), (20, 21, 24), "#282A31"
STYLES = {
    "button": ("#25272D", "#393B43", "#868DA3", INK),
    "primary": (BLUE, "#5673E4", "#A7B9FF", "#FFFFFF"),
    "play": (GREEN, "#8AD1AF", "#D2F5E3", "#0D2119"),
    "chrome": ("#23252B", "#23252B", "#868DA3", "#C6C9D1"),
}
user32 = ctypes.windll.user32
FROZEN = getattr(sys, "frozen", False)

# Proper 64-bit pointer-safe Win32 signatures so HWND > 0x7FFFFFFF never overflows!
_LONG_PTR = ctypes.c_ssize_t
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
_GetWindowLongPtrW = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
_GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
_GetWindowLongPtrW.restype = _LONG_PTR
_SetWindowLongPtrW = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
_SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, _LONG_PTR]
_SetWindowLongPtrW.restype = _LONG_PTR
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = _LONG_PTR
user32.ReleaseCapture.argtypes = []
user32.ReleaseCapture.restype = wintypes.BOOL


def icon() -> Image.Image:
    """Archipelago's six multiworld dots on a Royal Sticker gold seal."""
    im = Image.new("RGBA", (512, 512))
    d = ImageDraw.Draw(im)
    d.regular_polygon((256, 256, 250), 10, 18.0, (206, 134, 14))
    d.regular_polygon((256, 250, 226), 10, 18.0, (255, 206, 58))
    d.ellipse((78, 72, 434, 428), (255, 244, 198))
    # Draw crisp Archipelago 6-circle ring + links
    cx, cy, rad = 256, 250, 96
    pts = [
        (cx + rad * math.cos(math.radians(a)), cy + rad * math.sin(math.radians(a)))
        for a in (-90, -30, 30, 90, 150, 210)
    ]
    for i in range(6):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % 6]
        d.line((x1, y1, x2, y2), fill=(72, 62, 45, 165), width=14)
    cols = [
        (230, 92, 92),
        (244, 172, 66),
        (106, 196, 128),
        (78, 178, 224),
        (134, 114, 232),
        (224, 112, 194),
    ]
    for (px, py), col in zip(pts, cols):
        r = 34
        d.ellipse((px - r - 4, py - r - 4, px + r + 4, py + r + 4), fill=(255, 255, 255, 240))
        d.ellipse((px - r, py - r, px + r, py + r), fill=col)
    # Center gold crown star
    star = []
    for i in range(10):
        rr = 36 if i % 2 == 0 else 16
        ang = math.radians(-90 + i * 36)
        star.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    d.polygon(star, fill=(238, 168, 22), outline=(176, 108, 8))
    return im


class App(tk.Tk):
    def __init__(self, start_page: str = ""):
        super().__init__()
        self.withdraw()
        self.title("Paper Mario: Sticker Star Archipelago")
        self.k = max(
            1.0,
            min(
                self.winfo_fpixels("1i") / 96,
                self.winfo_screenwidth() / W * 0.92,
                self.winfo_screenheight() / H * 0.86,
            ),
        )
        w, h = self.u(W), self.u(H)
        self.geometry(f"{w}x{h}+{(self.winfo_screenwidth() - w) // 2}+{(self.winfo_screenheight() - h) // 2}")
        self.resizable(False, False)
        self.configure(bg="#1B1D23")
        self.c = tk.Canvas(self, width=w, height=h, highlightthickness=0, bg="#1B1D23")
        self.c.pack()
        self.icon = icon()
        self.photos = {"icon": ImageTk.PhotoImage(self.icon.resize((64, 64), Image.LANCZOS))}
        self.iconphoto(True, self.photos["icon"])
        self.cfg = L.load_config()
        self.status = L.status(self.cfg)
        self.events, self.runner, self.new = queue.Queue(), None, None
        self.updating, self.update_words = False, ""
        self.busy, self.progress, self.step, self.failed = False, 0.0, "Ready to build.", False
        self.note, self.note_bad = "", False
        ini = L.read_ini(self.cfg)
        self.fields = {
            key: tk.StringVar(self, value)
            for key, value in (
                ("server", ini.get("server", "archipelago.gg:38281")),
                ("slot", ini.get("slot", "")),
                ("password", ""),
            )
        }
        self.entries = []
        self.page = start_page or ("ready" if L.built(self.cfg) else "welcome")
        self.draw()
        self.protocol("WM_DELETE_WINDOW", self.leave)
        self.bind("<Escape>", lambda _: self.go("ready") if self.page == "settings" else None)
        self.frameless()
        self.deiconify()
        self.lift()
        self.after(50, self.focus_force)
        self.after(60, self.tick)
        self.check_update()
        if FROZEN:
            threading.Thread(target=L.remove_old_launcher, daemon=True).start()

    def frameless(self):
        """No title bar, but still a window of its own in the taskbar, with Windows 11 round corners."""
        self.hwnd = None
        try:
            self.overrideredirect(True)
            self.update_idletasks()
            parent = user32.GetParent(self.winfo_id())
            self.hwnd = wintypes.HWND(parent or self.winfo_id())
            ex_style = _GetWindowLongPtrW(self.hwnd, -20)
            _SetWindowLongPtrW(self.hwnd, -20, (ex_style & ~0x80) | 0x40000)
            style = _GetWindowLongPtrW(self.hwnd, -16)
            _SetWindowLongPtrW(self.hwnd, -16, style | 0x000A0000)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                self.hwnd, 33, ctypes.byref(ctypes.c_int(2)), ctypes.sizeof(ctypes.c_int)
            )
        except Exception:
            # Fall back to normal OS title bar if custom Win32 framing fails on any Windows setup
            try:
                self.overrideredirect(False)
            except Exception:
                pass

    # ---------------------------------------------------------------- drawing
    def u(self, n):
        return round(n * self.k)

    def font(self, size, weight=""):
        family = "Segoe UI Semibold" if weight == "semi" else "Segoe UI"
        return (family, -self.u(size), "bold") if weight == "bold" else (family, -self.u(size))

    def box(self, x, y, w, h, fill, border, r=10, tags=()):
        key = (round(w, 1), h, fill, border, r)
        if key not in self.photos:
            uw, uh, s = self.u(w), self.u(h), 4
            im = Image.new("RGBA", (uw * s, uh * s))
            ImageDraw.Draw(im).rounded_rectangle(
                (0, 0, uw * s - 1, uh * s - 1), self.u(r) * s, fill, border, max(1, self.u(1)) * s
            )
            self.photos[key] = ImageTk.PhotoImage(im.resize((uw, uh), Image.LANCZOS))
        return self.c.create_image(self.u(x), self.u(y), image=self.photos[key], anchor="nw", tags=("page", *tags))

    def text(self, x, y, s, size=14, colour=INK, weight="", anchor="nw", width=0, tags=(), justify="left"):
        item = self.c.create_text(
            self.u(x),
            self.u(y),
            text=s,
            font=self.font(size, weight),
            fill=colour,
            anchor=anchor,
            width=self.u(width),
            justify=justify,
            tags=("page", *tags),
        )
        bb = self.c.bbox(item)
        return (bb[3] / self.k) if bb else (y + size)

    def button(self, name, x, y, w, h, label, style, action, size=14, enabled=True, icon_font=False, weight="semi"):
        face, border, hover, ink = STYLES[style]
        if not enabled:
            face, border, ink = "#202227", "#2B2D33", "#6C6F78"
        tag = "b_" + name
        normal = self.box(x, y, w, h, face, border, 8, (tag,))
        self.box(x, y, w, h, face, hover, 8)
        self.c.delete(self.c.find_withtag("page")[-1])
        label_item = self.c.create_text(
            self.u(x + w / 2),
            self.u(y + h / 2 - 0.5),
            text=label,
            fill=ink,
            tags=("page", tag),
            font=("Segoe MDL2 Assets", -self.u(size)) if icon_font else self.font(size, weight),
        )
        if enabled:
            self.clickable(
                tag,
                action,
                lambda: self.c.itemconfig(normal, image=self.photos[(round(w, 1), h, face, hover, 8)]),
                lambda: self.c.itemconfig(normal, image=self.photos[(round(w, 1), h, face, border, 8)]),
            )
        return label_item

    def link(self, name, x, y, label, action, anchor="nw", size=14):
        tag = "l_" + name
        item = self.c.create_text(
            self.u(x), self.u(y), text=label, font=self.font(size, "semi"), fill=LINK, anchor=anchor, tags=("page", tag)
        )
        self.clickable(tag, action, lambda: self.c.itemconfig(item, fill="#FFFFFF"), lambda: self.c.itemconfig(item, fill=LINK))
        bb = self.c.bbox(item)
        return (bb[2] / self.k) if bb else x

    def clickable(self, tag, action, enter=lambda: None, leave=lambda: None):
        self.c.tag_bind(tag, "<Button-1>", lambda _: self.after_idle(action))
        self.c.tag_bind(tag, "<Enter>", lambda _: (enter(), self.c.config(cursor="hand2")))
        self.c.tag_bind(tag, "<Leave>", lambda _: (leave(), self.c.config(cursor="")))

    def entry(self, key, x, y, w, secret=False):
        self.box(x, y, w, 34, FIELD, "#41444D", 7)
        e = tk.Entry(
            self.c,
            textvariable=self.fields[key],
            relief="flat",
            bd=0,
            highlightthickness=0,
            bg=FIELD,
            fg=INK,
            insertbackground=INK,
            selectbackground=BLUE,
            font=self.font(14),
            show="•" if secret else "",
        )
        e.bind("<Return>", lambda _: self.play())
        self.c.create_window(
            self.u(x + 11), self.u(y + 5), window=e, anchor="nw", width=self.u(w - 22), height=self.u(24), tags="page"
        )
        self.entries.append(e)

    def check(self, x, y, label, on, action, enabled=True):
        self.box(x, y, 17, 17, BLUE if on else "#202228", "#6684F1" if on else "#696E7A", 4, ("check",))
        if on:
            k = self.k
            self.c.create_line(
                (x + 4) * k,
                (y + 9) * k,
                (x + 7.2) * k,
                (y + 12) * k,
                (x + 13) * k,
                (y + 5.6) * k,
                fill="white",
                width=1.8 * k,
                tags=("page", "check"),
            )
        self.text(x + 27, y - 1.5, label, colour=INK if enabled else MUTED, tags=("check",))
        if enabled:
            self.clickable("check", action)

    @staticmethod
    def short(path, n=52):
        return path if len(path) <= n else path[: n // 3] + "…" + path[-(n - n // 3 - 1) :]

    def draw(self):
        for e in self.entries:
            e.destroy()
        self.entries = []
        self.c.delete("all")
        self.c.config(cursor="")
        if "bg" not in self.photos:
            im = Image.new("RGB", (1, H))
            for y in range(H):
                im.putpixel((0, y), tuple(round(a + (b - a) * y / H) for a, b in zip(TOP, BOTTOM)))
            self.photos["bg"] = ImageTk.PhotoImage(im.resize((self.u(W), self.u(H))))
            self.photos["small"] = ImageTk.PhotoImage(self.icon.resize((self.u(22),) * 2, Image.LANCZOS))
            self.photos["big"] = ImageTk.PhotoImage(self.icon.resize((self.u(108),) * 2, Image.LANCZOS))
        self.c.create_image(0, 0, image=self.photos["bg"], anchor="nw", tags="drag")
        self.c.tag_bind("drag", "<Button-1>", self.drag)
        # title bar
        self.c.create_image(self.u(29), self.u(23), image=self.photos["small"], anchor="nw", tags=("page", "drag"))
        self.text(60, 25, "Sticker Star Archipelago", weight="bold", tags=("drag",))
        title_bb = self.c.bbox(self.c.find_withtag("page")[-1])
        right = (title_bb[2] / self.k) if title_bb else 255
        self.text(right + 8, 28, L.VERSION, 11, MUTED, tags=("drag",))
        if L.built(self.cfg) and not self.busy and self.page in ("ready", "rebuild"):
            self.button("gear", 844, 20, 28, 28, "⚙", "chrome", lambda: self.go("settings"), 14)
        if not self.busy:
            label = f"Update to {self.new['version']}" if self.new else "Check for updates"
            self.update_label = self.button("update", 684, 20, 150, 28, self.update_words or label, "primary" if self.new else "chrome",
                        self.update_launcher if self.new else lambda: self.check_update(True), 12, enabled=not self.updating)
        self.button("min", 877, 20, 28, 28, "—", "chrome", self.minimize, 12)
        self.button("close", 910, 20, 28, 28, "✕", "chrome", self.leave, 12)
        getattr(self, "page_" + self.page)()

    def minimize(self):
        try:
            if getattr(self, "hwnd", None):
                user32.ShowWindow(self.hwnd, 6)
            else:
                self.iconify()
        except Exception:
            pass

    def drag(self, event):
        if event.y < self.u(66) and getattr(self, "hwnd", None):
            try:
                user32.ReleaseCapture()
                user32.SendMessageW(self.hwnd, 0xA1, 2, 0)
            except Exception:
                pass

    # ---------------------------------------------------------------- pages
    def page_welcome(self):
        mid = W / 2
        self.c.create_image(self.u(mid), self.u(172), image=self.photos["big"], tags="page")
        self.text(mid, 248, "Build your game", 29, weight="bold", anchor="n")
        self.text(
            mid,
            294,
            "Turn your own European copy of Paper Mario: Sticker Star into a native PC game with Archipelago built in.",
            colour=MUTED,
            anchor="n",
            width=450,
            justify="center",
        )
        self.button("setup", mid - 95, 356, 190, 49, "Set up the game", "primary", lambda: self.go("rom"), 16, weight="bold")
        self.text(mid, 424, "Your ROM and saves stay on this PC.", 12, MUTED, anchor="n")

    def steps(self, active):
        x, labels = W / 2 - 160, ("1  Game file", "2  Options", "3  Build")
        self.box(x, 17, 320, 36, "#202228", "#30323A", 18)
        for i, label in enumerate(labels):
            if i == active:
                self.box(x + 4 + i * 104, 21, 104, 28, "#2F3C68", "#2F3C68", 14)
            self.text(x + 56 + i * 104, 35, label, anchor="center")

    def heading(self, title, intro):
        self.text(M, 74, title, 29, weight="bold")
        self.text(M, 119, intro, colour=MUTED, width=W - 2 * M)

    def wizard(self, note, back, label, action, enabled=True, bad=False):
        self.text(M, 548, note, 12, RED if bad else MUTED, anchor="w", width=560)
        self.button("next", W - M - 106, 527, 106, 42, label, "primary", action, enabled=enabled, weight="bold")
        if back:
            self.button("back", W - M - 194, 527, 80, 42, "Back", "button", back)

    def page_rom(self):
        self.steps(0)
        self.heading("Your game file", "Select your decrypted European ROM. The file stays on this PC.")
        state, words = self.status["rom"]
        self.box(M, 160, W - 2 * M, 76, PANEL, LINE)
        self.text(
            M + 19,
            177,
            self.short(os.path.basename(self.cfg["rom"]), 70) if self.cfg["rom"] else "No ROM selected",
            weight="semi",
        )
        self.text(
            M + 19,
            200,
            words if self.cfg["rom"] else "Browse your folders to choose it.",
            13,
            RED if state == "bad" and self.cfg["rom"] else MUTED,
        )
        self.button("browse", W - M - 119, 178, 100, 40, "Browse…", "button", self.choose_rom)
        self.text(M + 2, 245, ".3ds, .cia, .cci, .cxi  ·  EUR (CTR-P-AG5P / 00040000000A5F00)", 12, MUTED)
        ok = state == "ok"
        self.wizard("" if ok else "Choose a file to continue.", lambda: self.go("welcome"), "Next", lambda: self.go("options"), ok)

    def options(self, y):
        w = W - 2 * M
        self.box(M, y, w, 56, PANEL, LINE)
        self.text(M + 16, y + 28, "Game language & resolution", weight="semi", anchor="w")
        # Resolution selector
        self.box(W - M - 356, y + 11, 144, 34, FIELD, "#41444D", 7, ("res",))
        self.text(W - M - 345, y + 27.5, L.RESOLUTIONS.get(self.cfg["resolution"], "5x (1200p HD)"), 13, anchor="w", tags=("res",))
        self.text(W - M - 231, y + 28, "▾", 12, MUTED, anchor="w", tags=("res",))
        self.clickable("res", self.choose_resolution)
        # Language selector
        self.box(W - M - 204, y + 11, 188, 34, FIELD, "#41444D", 7, ("lang",))
        self.text(W - M - 193, y + 27.5, L.LANGUAGES.get(self.cfg["language"], "English"), 13, anchor="w", tags=("lang",))
        self.text(W - M - 37, y + 28, "▾", 12, MUTED, anchor="w", tags=("lang",))
        self.clickable("lang", self.choose_language)
        y += 66
        rows = [
            ("Game folder", self.cfg["home"], self.status["home"], self.choose_home, "home"),
            ("Archipelago", self.cfg["archipelago"] or "Not chosen", self.status["world"], self.choose_archipelago, "ap"),
        ]
        for title, path, (state, words), action, name in rows:
            self.box(M, y, w, 72, PANEL, LINE)
            self.text(M + 16, y + 13, title, weight="semi")
            self.text(M + 130, y + 14, self.short(path), 13, MUTED)
            self.text(
                M + 16,
                y + 39,
                words if state == "bad" or name == "ap" else f"About {L.NEEDED_GB} GB. Nothing is installed in Windows itself.",
                12.5,
                RED if state == "bad" else MUTED,
                width=w - 150,
            )
            self.button(
                name,
                W - M - 116,
                y + 17,
                100,
                38,
                "Change…",
                "button",
                action,
                13,
                enabled=not (name == "home" and self.page == "settings"),
            )
            y += 82
        self.box(M, y, w, 72, PANEL, LINE)
        self.check(
            M + 16,
            y + 15,
            "Skip opening intro cutscene & start in Decalburg with starter stickers",
            self.cfg["skip_intro"],
            lambda: self.changed(skip_intro=not self.cfg["skip_intro"]),
        )
        self.text(
            M + 43,
            y + 41,
            "Recommended for multiworld seeds. Press F2 or Esc in-game anytime for Remaster & Archipelago menus.",
            12.5,
            MUTED,
        )

    def page_options(self):
        self.steps(1)
        self.heading("Installation options", "Choose the game language, where it goes and what to add.")
        self.options(156)
        ok = self.status["home"][0] != "bad"
        self.wizard("", lambda: self.go("rom"), "Next", lambda: self.go("build"), ok)

    def page_settings(self):
        self.heading("Settings", "Language, resolution and QoL settings apply on the next launch.")
        self.options(156)
        extra = self.status["world"][0] == "todo"
        self.wizard(
            self.note,
            None,
            "Install" if extra else "Done",
            self.start if extra else lambda: (L.apply_game_settings(self.cfg), self.go("ready")),
            bad=self.note_bad,
        )

    def page_build(self):
        if not L.built(self.cfg) or self.busy:
            self.steps(2)
        self.heading("Build the game", "The first build prepares its own tools and takes 3 to 20 minutes. Keep this window open.")
        w = W - 2 * M
        self.box(M, 160, w, 122, PANEL, LINE)
        self.text(M + 16, 173, "Paper Mario: Sticker Star Archipelago", weight="semi")
        self.text(
            M + 16,
            196,
            f"{L.SOURCE_NAME}  ·  {L.LANGUAGES[self.cfg['language']]}  ·  {self.short(self.cfg['home'], 40)}",
            13,
            MUTED,
        )
        self.c.create_rectangle(self.u(M + 16), self.u(227), self.u(W - M - 16), self.u(233), fill="#393B42", width=0, tags="page")
        self.bar = self.c.create_rectangle(0, 0, 0, 0, fill=GREEN, width=0, tags="page")
        self.words = self.c.create_text(
            self.u(M + 16), self.u(245), anchor="nw", font=self.font(13.5), width=self.u(w - 32), tags="page"
        )
        self.update_progress()
        if os.path.exists(os.path.join(self.cfg["home"], "build.log")):
            self.link(
                "log",
                W - M - 8,
                296,
                "View build log",
                lambda: os.startfile(os.path.join(self.cfg["home"], "build.log")),
                "ne",
                13,
            )
        if self.busy:
            self.wizard("You can keep using your PC while it builds.", None, "Stop", self.stop)
        else:
            back = (lambda: self.go("ready")) if L.built(self.cfg) else lambda: self.go("options")
            self.wizard("", back, "Try again" if self.failed else "Build", self.start)

    def update_progress(self):
        x0 = M + 16
        self.c.coords(self.bar, self.u(x0), self.u(227), self.u(x0 + (W - 2 * M - 32) * self.progress), self.u(233))
        self.c.itemconfig(
            self.words,
            fill=RED if self.failed else MUTED,
            text=self.step + (f"  ·  {self.progress:.0%}" if self.busy else ""),
        )

    def page_ready(self):
        x = 428
        fresh = self.status["build"][0] == "ok"
        self.text(M, 118, "Paper Mario:\nSticker Star", 37, weight="bold")
        self.text(M, 226, "Ready to play" if fresh else "Setup required", 16, weight="semi")
        self.text(M, 250, "Archipelago  ·  Native PC port (1,671 checks)", colour=MUTED)
        # installation status card
        self.box(M, 286, 320, 62, PANEL, LINE)
        self.text(M + 18, 317, "✓" if fresh else "!", 19, GREEN if fresh else "#E9C46A", anchor="w")
        self.text(M + 46, 297, "Paper Mario: Sticker Star", weight="semi")
        self.text(M + 46, 320, "Installed on this PC" if fresh else "Needs initial PC recompile", 12, MUTED)
        self.button("play", M, 368, 132, 48, "▶  Play", "play", self.play, 16, enabled=fresh, weight="bold")
        if fresh:
            self.button("settings", M + 141, 368, 101, 48, "Settings", "button", lambda: self.go("settings"))
        else:
            self.button("rebuild", M + 141, 368, 131, 48, "Build game", "primary", self.start)
        # multiworld connection card
        self.text(x, 122, "MULTIWORLD", 12, MUTED, "semi")
        self.link(
            "github",
            W - M - 8,
            119,
            "What's new  ↗" if self.new else "GitHub  ↗",
            lambda: webbrowser.open(L.REPO + (f"/releases/tag/v{self.new['version']}" if self.new else "")),
            "ne",
        )
        self.box(x, 148, W - M - x, 268, PANEL, LINE)
        y = 164
        for key, label in (("server", "Server"), ("slot", "Slot name"), ("password", "Password")):
            self.text(x + 18, y, label, 13, weight="semi")
            self.entry(key, x + 18, y + 22, W - M - x - 36, key == "password")
            y += 68
        self.text(
            x + 18,
            374,
            "Leave the slot name empty to play without Archipelago.\nThe password is never saved.",
            12,
            MUTED,
        )
        self.link("folder", W - M - 8, 430, "Open game folder  ↗", lambda: os.startfile(L.game_dir(self.cfg)), "ne")
        self.link("yaml", x + 2, 430, "Options file (YAML)  ↗", lambda: os.startfile(os.path.dirname(L.copy_yaml(self.cfg))))
        if self.note:
            self.text(M, 440, self.note, 13, RED if self.note_bad else MUTED, width=340)

    # ---------------------------------------------------------------- actions
    def go(self, page):
        self.page, self.note, self.note_bad = page, "", False
        if page == "build":
            self.progress, self.step, self.failed = 0.0, "Ready to build.", False
        self.status = L.status(self.cfg)
        self.draw()

    def say(self, words, bad=False):
        self.note, self.note_bad = words, bad
        self.draw()

    def changed(self, **values):
        self.cfg.update(values)
        L.save_config(self.cfg)
        self.status = L.status(self.cfg)
        self.draw()

    def choose_rom(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Your European Paper Mario: Sticker Star ROM",
            filetypes=[("3DS games", "*.3ds *.cia *.cci *.cxi"), ("All files", "*.*")],
        )
        if path:
            self.changed(rom=os.path.normpath(path))

    def choose_home(self):
        path = filedialog.askdirectory(parent=self, title="Where to install the game")
        if path:
            path = os.path.normpath(path)
            if os.path.isdir(path) and os.listdir(path) and not os.path.isfile(os.path.join(path, "zakuro.exe")):
                path = os.path.join(path, "SPMSSAP")
            self.changed(home=path)

    def choose_archipelago(self):
        path = filedialog.askdirectory(
            parent=self, title="Archipelago's folder", initialdir=self.cfg["archipelago"] or "C:\\"
        )
        if not path:
            return
        path = os.path.normpath(path)
        if os.path.exists(os.path.join(path, "ArchipelagoLauncher.exe")) or os.path.isdir(os.path.join(path, "custom_worlds")):
            self.changed(archipelago=path)
        else:
            messagebox.showinfo(
                "Archipelago", "That isn't Archipelago's folder: it has ArchipelagoLauncher.exe in it.", parent=self
            )

    def choose_language(self):
        menu = tk.Menu(
            self,
            tearoff=0,
            bg="#25272D",
            fg=INK,
            activebackground="#394773",
            activeforeground="#FFFFFF",
            bd=0,
            font=self.font(13),
        )
        for code, label in L.LANGUAGES.items():
            menu.add_command(label=label, command=lambda c=code: self.set_language(c))
        menu.tk_popup(self.winfo_rootx() + self.u(W - M - 204), self.winfo_rooty() + self.u(202))

    def choose_resolution(self):
        menu = tk.Menu(
            self,
            tearoff=0,
            bg="#25272D",
            fg=INK,
            activebackground="#394773",
            activeforeground="#FFFFFF",
            bd=0,
            font=self.font(13),
        )
        for scale, label in L.RESOLUTIONS.items():
            menu.add_command(label=label, command=lambda s=scale: self.changed(resolution=s))
        menu.tk_popup(self.winfo_rootx() + self.u(W - M - 356), self.winfo_rooty() + self.u(202))

    def set_language(self, code):
        self.changed(language=code)
        try:
            L.apply_game_settings(self.cfg)
        except OSError as e:
            messagebox.showerror("Language", f"The game's settings couldn't be saved: {e}", parent=self)

    def start(self):
        if self.updating:
            return messagebox.showinfo("Update", "Wait for the update to finish first.", parent=self)
        self.go("build")
        self.busy, self.step, self.runner = True, "Getting ready", L.Runner()
        self.draw()

        def work():
            try:
                L.setup(
                    dict(self.cfg),
                    lambda s: self.events.put(("say", s)),
                    lambda k, f: self.events.put(("step", k, f)),
                    self.runner,
                )
                self.events.put(("done", ""))
            except Exception as e:
                self.events.put(("done", str(e) or type(e).__name__))

        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        if (
            messagebox.askyesno(
                "Stop", "Stop the build?\n\nWhat's downloaded is kept, so it goes faster next time.", parent=self
            )
            and self.busy
        ):
            self.runner.stop()

    def play(self):
        server, slot = self.fields["server"].get().strip(), self.fields["slot"].get().strip()
        if slot and not server:
            return self.say("Enter the server's address.", True)
        if L.game_running():
            return self.say("The game is already running.", True)
        try:
            L.play(self.cfg, server, slot, self.fields["password"].get())
        except OSError as e:
            return self.say(f"The game couldn't be started: {e}", True)
        self.say(f"Connecting in-game as {slot}…" if slot else "Starting the game…")

    def check_update(self, asked=False):
        if asked:
            self.updating, self.update_words = True, "Checking…"
            self.draw()

        def work():
            try:
                self.events.put(("new", L.newer_release(), "Up to date" if asked else ""))
            except Exception:
                self.events.put(("new", None, "Couldn't check" if asked else ""))

        threading.Thread(target=work, daemon=True).start()

    def update_launcher(self):
        if not FROZEN:
            return webbrowser.open(f"{L.REPO}/releases/tag/v{self.new['version']}")
        self.updating, self.update_words = True, "Downloading…"
        self.draw()

        def work():
            try:
                L.install_update(self.new, lambda f: self.events.put(("updating", f"Downloading {f:.0%}")))
                self.events.put(("updated", ""))
            except Exception as e:
                self.events.put(("updated", str(e) or type(e).__name__))

        threading.Thread(target=work, daemon=True).start()

    def leave(self):
        if self.busy:
            if not messagebox.askyesno("Quit", "The game is still being built. Stop and quit?", parent=self):
                return
            self.runner.stop()
        self.destroy()

    def report_callback_exception(self, exc, val, tb):
        details = "".join(traceback.format_exception(exc, val, tb))
        L.write_crash_log(details)
        try:
            messagebox.showerror(
                "Sticker Star Archipelago — Error",
                f"An unexpected error occurred:\n\n{val}\n\nDetails were saved to:\n{L.crash_log_path()}",
                parent=self,
            )
        except Exception:
            pass

    def tick(self):
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "say":
                self.step = data[0]
            elif kind == "step":
                start, size = {"source": (0.0, 0.05), "build": (0.05, 0.92), "world": (0.97, 0.03)}.get(
                    data[0], (0.0, 1.0)
                )
                self.progress = max(self.progress, start + size * data[1])
            elif kind == "new":
                self.new, self.updating = data[0], False
                self.update_words = "" if self.new else data[1]
                if self.new or self.update_words:
                    self.draw()
            elif kind == "updating":
                if self.update_words != data[0]:
                    self.update_words = data[0]
                    self.c.itemconfig(self.update_label, text=data[0])
            elif kind == "updated":
                self.updating, self.update_words = False, ""
                if data[0]:
                    self.draw()
                    messagebox.showerror("Update", f"The launcher couldn't be updated: {data[0]}", parent=self)
                else:
                    subprocess.Popen([sys.executable], env=L.clean_env())
                    return self.destroy()
            elif kind == "done":
                self.busy, self.failed = False, bool(data[0])
                if self.failed:
                    self.step = data[0]
                    self.status = L.status(self.cfg)
                    self.draw()
                else:
                    self.go("ready")
        if self.page == "build":
            self.update_progress()
        self.after(60, self.tick)


def save_preview_screenshots(out_dir: str):
    """Renders crisp PNG screenshots of the launcher's Ready & Build screens for documentation."""
    from PIL import ImageGrab

    os.makedirs(out_dir, exist_ok=True)
    saved = []
    app = App(start_page="ready")
    app.cfg["home"] = r"C:\SPMSSAP"
    app.status["build"] = ("ok", "Installed on this PC")
    app.fields["server"].set("archipelago.gg:38281")
    app.fields["slot"].set("PaperMario")
    app.draw()
    app.update()
    app.lift()
    app.focus_force()
    app.update()
    import time

    time.sleep(0.25)
    x0, y0 = app.winfo_rootx(), app.winfo_rooty()
    w, h = app.winfo_width(), app.winfo_height()
    p_ready = os.path.join(out_dir, "launcher.png")
    ImageGrab.grab(bbox=(x0, y0, x0 + w, y0 + h)).save(p_ready)
    saved.append(p_ready)

    app.page = "build"
    app.busy = True
    app.progress = 0.62
    app.step = "Compiling the game"
    app.draw()
    app.update()
    time.sleep(0.2)
    p_build = os.path.join(out_dir, "launcher-build.png")
    ImageGrab.grab(bbox=(x0, y0, x0 + w, y0 + h)).save(p_build)
    saved.append(p_build)
    app.busy = False
    app.destroy()
    return saved


try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except OSError:
    pass
