"""
Codeagotchi - Your Code Keeps Me Alive!  🎃
Un compagnon virtuel (sorcier citrouille) qui vit sur ton bureau et dont la survie
dépend de ton activité de programmation.

Lancer :  python codeagotchi.py
Dépendances :  pip install pillow psutil pynput
(tkinter est fourni avec Python sur Windows)
"""

import ctypes
import json
import math
import os
import subprocess
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from PIL import Image, ImageDraw, ImageTk

try:
    import psutil
except ImportError:  # l'appli marche sans, mais avec une détection moins fine
    psutil = None

# --------------------------------------------------------------------------- #
#  Configuration
# --------------------------------------------------------------------------- #
W, H = 960, 540
BASE_DIR = Path(__file__).resolve().parent
ASSETS = BASE_DIR / "assets"
SAVE_FILE = Path.home() / ".codeagotchi.json"

# (nom affiché, nom du processus Windows)
APPS = [
    ("Visual Studio Code", "Code.exe"),
    ("Kiro", "Kiro.exe"),
    ("Visual Studio", "devenv.exe"),
    ("PyCharm", "pycharm64.exe"),
    ("IntelliJ IDEA", "idea64.exe"),
    ("WebStorm", "webstorm64.exe"),
    ("Android Studio", "studio64.exe"),
    ("Sublime Text", "sublime_text.exe"),
    ("Notepad++", "notepad++.exe"),
    ("Cursor", "Cursor.exe"),
]
DEFAULT_APPS = ["Code.exe", "Kiro.exe"]

# Réglages du jeu (valeurs par seconde)
GAIN = 0.15          # énergie gagnée quand tu codes
FEED = 0.25          # faim perdue quand tu codes
HUNGER = 0.04        # faim gagnée quand tu ne codes pas
LOSS = 0.025         # énergie perdue quand tu ne codes pas (x2 si très faim)
REVIVE_AT = 10       # énergie nécessaire pour revenir à la vie

# Détection : tu codes si ton éditeur est la fenêtre active ET que tu as tapé récemment
INPUT_WINDOW = 30    # secondes : « j'ai tapé il y a moins de 30 s »
GRACE = 60           # secondes de tolérance ensuite (réflexion, recherche web...)

# Compagnon de bureau
KEY = "#010101"      # couleur rendue transparente
DESK_W, DESK_H = 300, 380
DESK_PET_H = 250
DESK_BASE = (150, 334)

# Couleurs
ORANGE = "#f7931e"
ORANGE_HOVER = "#ffb347"
PURPLE = "#a78bfa"
DARK = "#140c2c"
TEXT = "#f1eaff"
RED = "#ef4444"
YELLOW = "#ffd54a"
FONT = "Segoe UI"

MESSAGES = {
    "happy": "Je me sens bien ! Continue comme ça 🎃",
    "energetic": "Quelle énergie ! Ma magie brûle de mille feux !",
    "sick": "J'ai faim… je ne me sens pas bien… code vite !",
    "dead": "Je suis mort… reprends le code pour me faire revivre !",
}


# --------------------------------------------------------------------------- #
#  Logique du compagnon (indépendante de l'interface)
# --------------------------------------------------------------------------- #
class Pet:
    def __init__(self, energy=70.0, hunger=20.0, dead=False):
        self.energy = energy
        self.hunger = hunger
        self.dead = dead
        self.coding = False

    def update(self, dt, coding):
        """Fait avancer le temps. Retourne 'died', 'revived' ou None."""
        self.coding = coding
        if coding:
            self.hunger -= FEED * dt
            self.energy += GAIN * dt
        else:
            self.hunger += HUNGER * dt
            self.energy -= LOSS * (2 if self.hunger > 60 else 1) * dt
        self.energy = max(0.0, min(100.0, self.energy))
        self.hunger = max(0.0, min(100.0, self.hunger))

        if not self.dead and self.energy <= 0:
            self.dead = True
            return "died"
        if self.dead and coding and self.energy >= REVIVE_AT:
            self.dead = False
            self.hunger = min(self.hunger, 60.0)
            return "revived"
        return None

    @property
    def state(self):
        if self.dead:
            return "dead"
        if self.coding and self.energy >= 75:
            return "energetic"
        if self.energy < 30 or self.hunger > 70:
            return "sick"
        return "happy"


# --------------------------------------------------------------------------- #
#  Détection de l'activité de programmation
# --------------------------------------------------------------------------- #
def _foreground_exe():
    """Nom du processus de la fenêtre active (Windows). None si inconnu."""
    if os.name != "nt" or psutil is None:
        return None
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return psutil.Process(pid.value).name().lower()
    except Exception:
        return None


def _system_idle_seconds():
    """Secondes depuis la dernière saisie clavier/souris (Windows)."""
    if os.name != "nt":
        return 0.0

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    try:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(lii)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii))
        millis = (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF
        return millis / 1000.0
    except Exception:
        return 0.0


class ActivityMonitor:
    """
    Tu « codes » quand :
      - l'une des applications choisies est la fenêtre active, ET
      - tu as tapé au clavier récemment.
    Avec pynput, seul le clavier compte ; sans pynput, on utilise l'activité clavier/souris de Windows.
    Seuls des horodatages sont gardés : jamais les touches tapées.
    """

    def __init__(self, exes):
        self.set_apps(exes)
        self.last_active = time.time()
        self.last_key = 0.0
        self.listener = None
        self.has_keyboard = False

    def set_apps(self, exes):
        self.exes = {e.lower() for e in exes}

    # -- clavier --------------------------------------------------------- #
    def start_keyboard(self):
        if self.listener is not None:
            return
        try:
            from pynput import keyboard

            self.listener = keyboard.Listener(on_press=self._on_key)
            self.listener.daemon = True
            self.listener.start()
            self.has_keyboard = True
        except Exception:
            self.has_keyboard = False

    def stop(self):
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:
                pass

    def _on_key(self, _key):
        self.last_key = time.time()  # on ne garde que l'heure, jamais la touche

    def _input_idle(self):
        if self.has_keyboard:
            return time.time() - self.last_key
        return _system_idle_seconds()

    # -- éditeur --------------------------------------------------------- #
    def _any_running(self):
        if not self.exes:
            return False
        try:
            if psutil is not None:
                for p in psutil.process_iter(["name"]):
                    if (p.info.get("name") or "").lower() in self.exes:
                        return True
                return False
            if os.name == "nt":
                out = subprocess.run(
                    ["tasklist", "/FO", "CSV", "/NH"],
                    capture_output=True, text=True,
                    creationflags=0x08000000,  # pas de fenêtre console
                ).stdout.lower()
                return any(f'"{e}"' in out for e in self.exes)
        except Exception:
            pass
        return False

    def poll(self):
        now = time.time()
        fg = _foreground_exe()
        if fg is None:                      # fenêtre active introuvable : éditeur ouvert ?
            editor_front = self._any_running()
        else:
            editor_front = fg in self.exes
        if editor_front and self._input_idle() <= INPUT_WINDOW:
            self.last_active = now
        return (now - self.last_active) <= (INPUT_WINDOW + GRACE)

    def seconds_idle(self):
        return time.time() - self.last_active


# --------------------------------------------------------------------------- #
#  Outils
# --------------------------------------------------------------------------- #
def fmt_time(sec):
    sec = int(max(0, sec))
    if sec >= 3600:
        return f"{sec // 3600}h{(sec % 3600) // 60:02d}"
    return f"{sec // 60:02d}:{sec % 60:02d}"


def round_rect(canvas, x0, y0, x1, y1, r=14, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return canvas.create_polygon(pts, smooth=True, **kw)


# --------------------------------------------------------------------------- #
#  Le compagnon sur le bureau (fenêtre sans bordure, transparente, toujours visible)
# --------------------------------------------------------------------------- #
class DesktopPet:
    def __init__(self, app, pos=None):
        self.app = app
        self.pos = pos
        self.top = tk.Toplevel(app.root)
        self.top.withdraw()
        self.top.title("Codeagotchi")
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        try:
            self.top.attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass

        c = self.canvas = tk.Canvas(self.top, width=DESK_W, height=DESK_H, bg=KEY,
                                    highlightthickness=0, bd=0)
        c.pack()

        self.imgs = {n: self._make_img(n) for n in app.pet_pil}
        self.item = c.create_image(*DESK_BASE, image=self.imgs["happy"], anchor="s")

        # petites barres sous le compagnon : énergie (haut) et faim (bas)
        for y in (348, 362):
            round_rect(c, 68, y, 232, y + 10, r=4, fill=DARK, outline=PURPLE, width=1)
        self.bar_energy = c.create_rectangle(70, 350, 70, 356, fill=ORANGE, outline="")
        self.bar_hunger = c.create_rectangle(70, 364, 70, 370, fill=PURPLE, outline="")

        self.hover = False
        self.msg = ("", 0.0)
        self.shown_text = None
        self.shown_state = None

        self.menu = tk.Menu(self.top, tearoff=0)
        self.menu.add_command(label="Changer d'éditeurs", command=app.open_settings)
        self.menu.add_separator()
        self.menu.add_command(label="Quitter Codeagotchi", command=app.on_close)

        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._drag)
        c.bind("<ButtonRelease-1>", lambda e: app.save())
        c.bind("<Button-3>", lambda e: self.menu.tk_popup(e.x_root, e.y_root))
        c.bind("<Enter>", lambda e: setattr(self, "hover", True))
        c.bind("<Leave>", lambda e: setattr(self, "hover", False))

    def _make_img(self, name):
        im = self.app.pet_pil[name]
        r = DESK_PET_H / im.height
        im = im.resize((max(1, int(im.width * r)), DESK_PET_H), Image.LANCZOS)
        # pas de demi-transparence : sinon un liseré sombre apparaît sur le bureau
        im.putalpha(im.getchannel("A").point(lambda v: 255 if v >= 110 else 0))
        return ImageTk.PhotoImage(im)

    # -- fenêtre --------------------------------------------------------- #
    def show(self):
        if self.pos is None:
            sw, sh = self.top.winfo_screenwidth(), self.top.winfo_screenheight()
            self.pos = (sw - DESK_W - 30, sh - DESK_H - 70)
        x, y = self.pos
        self.top.geometry(f"{DESK_W}x{DESK_H}+{int(x)}+{int(y)}")
        self.top.deiconify()
        self.top.lift()
        self.top.attributes("-topmost", True)
        self.shown_state = None   # réaffiche le message
        self.shown_text = None

    def hide(self):
        self.top.withdraw()

    def position(self):
        try:
            if self.top.state() != "withdrawn":
                self.pos = (self.top.winfo_x(), self.top.winfo_y())
        except Exception:
            pass
        return self.pos

    def _press(self, e):
        self._dx, self._dy = e.x, e.y

    def _drag(self, e):
        x = self.top.winfo_x() + e.x - self._dx
        y = self.top.winfo_y() + e.y - self._dy
        self.top.geometry(f"+{x}+{y}")

    # -- affichage ------------------------------------------------------- #
    def say(self, text, seconds=6):
        self.msg = (text, time.time() + seconds)

    def _draw_bubble(self, text):
        c = self.canvas
        c.delete("bubble")
        self.shown_text = text
        if not text:
            return
        round_rect(c, 10, 6, 290, 68, r=16, fill="#160a30", outline=PURPLE, width=2, tags=("bubble",))
        c.create_polygon(138, 67, 162, 67, 150, 80, fill="#160a30", outline=PURPLE, width=2, tags=("bubble",))
        c.create_rectangle(140, 65, 160, 68, fill="#160a30", outline="#160a30", tags=("bubble",))
        c.create_text(150, 37, text=text, width=262, justify="center", fill=TEXT,
                      font=(FONT, 10, "bold"), tags=("bubble",))

    def update(self, now):
        pet, c = self.app.pet, self.canvas
        state = pet.state
        if state != self.shown_state:
            self.shown_state = state
            c.itemconfig(self.item, image=self.imgs[state])
            if now >= self.msg[1]:
                self.say(MESSAGES[state])

        e, h = pet.energy, pet.hunger
        c.coords(self.bar_energy, 70, 350, 70 + 160 * e / 100, 356)
        c.itemconfig(self.bar_energy, fill=RED if e < 30 else YELLOW if e < 60 else ORANGE)
        c.coords(self.bar_hunger, 70, 364, 70 + 160 * h / 100, 370)
        c.itemconfig(self.bar_hunger, fill=RED if h > 70 else PURPLE)

        if self.hover:
            line2 = ("Tu codes ✨" if pet.coding
                     else f"Sans coder depuis {fmt_time(self.app.monitor.seconds_idle())}")
            text = f"Énergie {int(e)} %  ·  Faim {int(h)} %\n{line2}"
        elif now < self.msg[1]:
            text = self.msg[0]
        else:
            text = ""
        if text != self.shown_text:
            self._draw_bubble(text)

    def animate(self, now):
        amp, spd, shake = {
            "happy": (5, 2.2, 0),
            "energetic": (7, 3.6, 0),
            "sick": (2, 1.3, 1.5),
            "dead": (9, 1.5, 0),
        }[self.app.pet.state]
        x, y = DESK_BASE
        self.canvas.coords(self.item, x + shake * math.sin(now * 17), y + amp * math.sin(now * spd))


# --------------------------------------------------------------------------- #
#  Application (fenêtre de lancement + boucle de vie)
# --------------------------------------------------------------------------- #
class App:
    PET_H = {"home": 290, "select": 340}

    def __init__(self, root):
        self.root = root
        root.title("Codeagotchi – Your Code Keeps Me Alive!")
        root.resizable(False, False)
        sx, sy = (root.winfo_screenwidth() - W) // 2, (root.winfo_screenheight() - H) // 2
        root.geometry(f"{W}x{H}+{max(sx, 0)}+{max(sy, 30)}")

        self.canvas = tk.Canvas(root, width=W, height=H, highlightthickness=0, bd=0, bg="#1a0b3a")
        self.canvas.pack()

        self.bg_pil = Image.open(ASSETS / "background.png").convert("RGB").resize((W, H), Image.LANCZOS)
        self.bg_photo = ImageTk.PhotoImage(self.bg_pil)
        self.pet_pil = {n: Image.open(ASSETS / f"{n}.png").convert("RGBA")
                        for n in ("happy", "energetic", "sick", "dead")}

        # Sauvegarde
        data = self._load()
        saved_apps = data.get("apps", DEFAULT_APPS)
        self.selected = {exe for _, exe in APPS if exe in saved_apps}
        self.pet = Pet(data.get("energy", 70.0), data.get("hunger", 20.0), data.get("dead", False))

        self.monitor = ActivityMonitor(self.selected)
        self.desk = DesktopPet(self, data.get("pos"))
        self.started = False
        self.coding_real = False
        self.last_poll = 0.0
        self.last_save = time.time()
        self.last_tick = time.time()
        self.refs = []
        self.btn_id = 0
        self._btn_fill = {}
        self.page = None

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.show_home()
        self.tick()

    # ------------------------------------------------------------------ #
    #  Sauvegarde / sortie
    # ------------------------------------------------------------------ #
    def _load(self):
        try:
            return json.loads(SAVE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save(self):
        try:
            data = {
                "apps": sorted(self.selected),
                "energy": round(self.pet.energy, 2),
                "hunger": round(self.pet.hunger, 2),
                "dead": self.pet.dead,
            }
            pos = self.desk.position()
            if pos:
                data["pos"] = [int(pos[0]), int(pos[1])]
            SAVE_FILE.write_text(json.dumps(data), encoding="utf-8")
        except Exception:
            pass

    def on_close(self):
        self.save()
        self.monitor.stop()
        self.root.destroy()

    # ------------------------------------------------------------------ #
    #  Outils de dessin
    # ------------------------------------------------------------------ #
    def new_page(self, name):
        self.page = name
        self.canvas.delete("all")
        self.canvas.config(cursor="")
        self.refs = []
        self.canvas.create_image(0, 0, image=self.bg_photo, anchor="nw")

    def photo(self, pil):
        ph = ImageTk.PhotoImage(pil)
        self.refs.append(ph)
        return ph

    def pet_image(self, name, height):
        im = self.pet_pil[name]
        r = height / im.height
        return ImageTk.PhotoImage(im.resize((max(1, int(im.width * r)), height), Image.LANCZOS))

    def panel(self, x0, y0, x1, y1, radius=22, alpha=205):
        """Panneau sombre semi-transparent."""
        w, h = x1 - x0, y1 - y0
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        d.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=(22, 10, 48, alpha),
                            outline=(130, 90, 230, 235), width=2)
        region = self.bg_pil.crop((x0, y0, x1, y1)).convert("RGBA")
        region.alpha_composite(ov)
        ph = self.photo(region)
        return self.canvas.create_image(x0, y0, image=ph, anchor="nw")

    def round_rect(self, x0, y0, x1, y1, r=14, **kw):
        return round_rect(self.canvas, x0, y0, x1, y1, r, **kw)

    def button(self, cx, cy, w, h, text, command, size=15, fill=ORANGE, hover=ORANGE_HOVER,
               fg=DARK, outline="#ffd9a0"):
        self.btn_id += 1
        tag = f"btn{self.btn_id}"
        rect = self.round_rect(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, r=min(18, h // 2),
                               fill=fill, outline=outline, width=2, tags=(tag,))
        self.canvas.create_text(cx, cy, text=text, fill=fg, font=(FONT, size, "bold"), tags=(tag,))
        c = self.canvas
        self._btn_fill[rect] = fill
        c.tag_bind(tag, "<Enter>", lambda e: (c.itemconfig(rect, fill=hover), c.config(cursor="hand2")))
        c.tag_bind(tag, "<Leave>", lambda e: (c.itemconfig(rect, fill=self._btn_fill.get(rect, fill)),
                                              c.config(cursor="")))
        c.tag_bind(tag, "<Button-1>", lambda e: command())
        return rect

    def title_text(self, x, y, text, size, color=ORANGE):
        for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (3, 3), (-3, -3), (3, -3), (-3, 3)):
            self.canvas.create_text(x + dx, y + dy, text=text, font=(FONT, size, "bold"), fill="#2a0a4a")
        self.canvas.create_text(x, y, text=text, font=(FONT, size, "bold"), fill=color)

    # ------------------------------------------------------------------ #
    #  Page 1 : accueil
    # ------------------------------------------------------------------ #
    def show_home(self):
        self.new_page("home")
        self.panel(190, 28, 770, 168, alpha=190)
        self.title_text(W // 2, 78, "Codeagotchi", 46)
        self.canvas.create_text(W // 2, 134, text="Your Code Keeps Me Alive!  🎃",
                                font=(FONT, 19, "italic"), fill="#e4d6ff")

        self.pet_base = (W // 2, 428)
        self.pet_ph = self.pet_image("happy", self.PET_H["home"])
        self.pet_item = self.canvas.create_image(*self.pet_base, image=self.pet_ph, anchor="s")
        self.button(W // 2, 482, 230, 58, "▶   PLAY", self.show_select, size=22)

    # ------------------------------------------------------------------ #
    #  Page 2 : choix des applications
    # ------------------------------------------------------------------ #
    def show_select(self):
        self.new_page("select")
        self.panel(25, 35, 675, 440)
        self.canvas.create_text(55, 78, text="Applications surveillées", anchor="w",
                                font=(FONT, 20, "bold"), fill="#ffb347")
        self.canvas.create_text(55, 108, text="Coche les éditeurs que tu utilises pour coder.",
                                anchor="w", font=(FONT, 11), fill="#cdbdf5")

        self.boxes = {}
        c = self.canvas
        for i, (name, exe) in enumerate(APPS):
            col, row = divmod(i, 5)
            x = 55 + col * 320
            y = 150 + row * 56
            tag = f"app{i}"
            box = self.round_rect(x, y, x + 36, y + 36, r=8, fill=DARK, outline=PURPLE, width=3, tags=(tag,))
            mark = c.create_text(x + 18, y + 18, text="", font=(FONT, 16, "bold"), fill=DARK, tags=(tag,))
            c.create_text(x + 52, y + 18, text=f"{name} ({exe})", anchor="w",
                          font=(FONT, 12), fill=TEXT, tags=(tag,))
            c.tag_bind(tag, "<Button-1>", lambda e, ex=exe: self.toggle_app(ex))
            c.tag_bind(tag, "<Enter>", lambda e: c.config(cursor="hand2"))
            c.tag_bind(tag, "<Leave>", lambda e: c.config(cursor=""))
            self.boxes[exe] = (box, mark)
        self.refresh_checks()

        self.warn = c.create_text(350, 462, text="", font=(FONT, 12, "bold"), fill="#ff8080")
        self.button(215, 500, 170, 44, "← Retour", self.show_home, size=13,
                    fill=DARK, hover="#2a1a55", fg=TEXT, outline=PURPLE)
        self.button(475, 500, 220, 44, "Commencer ✓", self.start, size=14)

        self.pet_base = (815, 470)
        self.pet_ph = self.pet_image("happy", self.PET_H["select"])
        self.pet_item = c.create_image(*self.pet_base, image=self.pet_ph, anchor="s")

    def toggle_app(self, exe):
        if exe in self.selected:
            self.selected.discard(exe)
        else:
            self.selected.add(exe)
        self.refresh_checks()

    def refresh_checks(self):
        for exe, (box, mark) in self.boxes.items():
            on = exe in self.selected
            self.canvas.itemconfig(box, fill=ORANGE if on else DARK, outline="#ffb347" if on else PURPLE)
            self.canvas.itemconfig(mark, text="✓" if on else "")

    # ------------------------------------------------------------------ #
    #  Passage au bureau
    # ------------------------------------------------------------------ #
    def start(self):
        if not self.selected:
            self.canvas.itemconfig(self.warn, text="Choisis au moins une application !")
            self.root.after(2500, lambda: self.page == "select" and self.canvas.itemconfig(self.warn, text=""))
            return
        self.monitor.set_apps(self.selected)
        self.monitor.start_keyboard()
        self.started = True
        self.last_tick = time.time()
        self.page = "desk"
        self.root.withdraw()          # la fenêtre de lancement disparaît…
        self.desk.show()              # …le compagnon apparaît sur le bureau
        self.save()

    def open_settings(self):
        self.desk.hide()
        self.root.deiconify()
        self.show_select()

    # ------------------------------------------------------------------ #
    #  Boucle principale
    # ------------------------------------------------------------------ #
    def tick(self):
        now = time.time()
        dt = min(now - self.last_tick, 5.0)
        self.last_tick = now

        if self.started:
            if now - self.last_poll >= 1.0:
                self.coding_real = self.monitor.poll()
                self.last_poll = now
            ev = self.pet.update(dt, self.coding_real)
            if ev == "died":
                self.desk.say("Oh non… je suis mort ! Reprends le code pour me ressusciter !", 8)
            elif ev == "revived":
                self.desk.say("IL REVIT ! La magie du code a opéré ! 🎃", 8)
            if now - self.last_save > 10:
                self.save()
                self.last_save = now

        if self.page == "desk":
            self.desk.update(now)
            self.desk.animate(now)
        elif self.page in ("home", "select"):
            self.animate_launcher(now)
        self.root.after(33, self.tick)

    def animate_launcher(self, now):
        x, y = self.pet_base
        self.canvas.coords(self.pet_item, x, y + 6 * math.sin(now * 2.2))


def main():
    missing = [n for n in ("background", "happy", "energetic", "sick", "dead")
               if not (ASSETS / f"{n}.png").exists()]
    root = tk.Tk()
    if missing:
        messagebox.showerror("Codeagotchi", "Images manquantes dans le dossier 'assets' :\n"
                             + "\n".join(f"{n}.png" for n in missing))
        return
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
