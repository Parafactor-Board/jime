"""Control panel for the live narrator (CustomTkinter): volume, speed, what to read, voices per character type.

    python gui.py
"""

import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import customtkinter as ctk

import screens
import tts_backends
from casting import EFFECTS, VOICE_TYPES
from jime_narrator import LOG_HOOKS, SPEAKING_HOOKS, Engine, Follower, set_auto_continue, set_device_volume
from map_view import MapWindow, parse_geometry
from service_store import SHARED
from settings import Settings
from text_clean import message_segments
from tts_backends import BACKENDS
import i18n
from i18n import LANGUAGES, _

# The map window and screens.py work in Tk's DPI-virtualised coordinates (saved window places, monitor rectangles,
# the embedded Godot window); CustomTkinter's own DPI handling would change them.
ctk.deactivate_automatic_dpi_awareness()
APP_ID = "ParaFactor.Jime.Utitars"
APP_ICON = Path(__file__).resolve().parent.parent / "data" / "icon.ico"   # tools/make_icon.py

TYPE_TITLES = {
    "ferfi": _("Férfi"), "idos_ferfi": _("Idős férfi, király"), "torp": _("Törp"), "torp_szellem": _("Törpszellem"),
    "tunde_ferfi": _("Tünde férfi"), "tunde_no": _("Tünde nő"), "hobbit": _("Hobbit"), "ork": _("Ork"),
    "gonosz": _("Alattomos gonosz"), "szellem": _("Szellem"), "fenevad": _("Fenevad"), "no": _("Nő"), "lany": _("Lány"),
}
TYPE_LINES = {
    "ferfi": _("Bocsásson meg, kérem. Az én nevem Dugan. Megtenné, hogy megkeresi az állataimat?"),
    "idos_ferfi": _("Mindketten higgadjatok le, most nincs helye a civakodásnak."),
    "torp": _("Tegnap este összefutottam egy éhes farkassal odakint a vadonban, de egy kézzel elbántam vele."),
    "torp_szellem": _("Majd én mutatom az utat! Lássuk csak, merre is kell menni..."),
    "tunde_ferfi": _("Meg kell állapodnunk a találkozó helyszínét illetően."),
    "tunde_no": _("Apám, Galatir, az utóbbi időben meglehetősen feszült."),
    "hobbit": _("Nem tűnnek úgy, mint akik bármiről is tudnának bármi érdemlegeset."),
    "ork": _("Masírozni és masírozni! Egyik halott városból a másikba!"),
    "gonosz": _("Atarin vagyok! Arnor királyainak jelét viselem! Halljátok hát parancsom!"),
    "szellem": _("Nem állok hát utadba, ha meg akarod keresni, de ne időzz túl soká Annúminasban."),
    "fenevad": _("Megöltétek a barátaimat. A családomat. Gyorsan és brrrutálisan!"),
    "no": _("Egyértelmű volt, hogy előbb-utóbb valaki ránk talál."),
    "lany": _("Én láttam azt az árnyizét a gazdák földjénél. De nem evett az semmit."),
}
TEST_TEXT = (_("[i]Amikor közelebb érsz, a férfi feléd fordul, és megemeli a kalapját. - Bocsásson meg, kérem, - szólal meg. "
             "- Az én nevem Dugan.[/i]\\n\\nHelyezz egy személyjelzőt a jelzett helyre."))
NO_EFFECT = _("(nincs)")
LABEL_W = 170
BACKEND_TITLES = {
    "xtts": _("XTTS (saját szerver)"),
    "piper": _("Piper (helyi, ezen a gépen)"),
    "windows": _("Windows hangjai (helyi)"),
    "openai_compat": _("OpenAI-kompatibilis szerver (saját)"),
    "openai": _("OpenAI (felhő)"),
    "elevenlabs": _("ElevenLabs (felhő)"),
    "azure": _("Azure Speech (felhő)"),
    "google": _("Google Cloud TTS (felhő)"),
}
FIELD_TITLES = {"url": _("Hangszerver címe"), "key": _("Jelszó / API-kulcs"), "model": _("Modell"),
                "voices": _("Hangok (vesszővel)"), "region": _("Régió"), "models_dir": _("Hangmodellek mappája")}
SHARED_NOTE = _("A címet, a kulcsot és a régiót a ParaFactor Board indítójának Szolgáltatások… ablakában adhatod meg, "
                "minden játék ugyanazt használja.")
CLOUD_NOTE = _("Felhős szolgáltatás: a felolvasott játékszövegek a szolgáltatóhoz kerülnek. Csak a lenti hozzájárulás "
               "után olvas fel.")
BACKEND_NOTES = {
    "xtts": _("A saját XTTS szerver (tts-server mappa, docker compose up -d)."),
    "piper": _("Helyben fut, a szöveg nem hagyja el a gépet. A hangmodellek (.onnx és .onnx.json) a megadott mappából "
               "jönnek. Egy modell egy nyelven beszél, más nyelvű felolvasáshoz az adott nyelvű modellt választja."),
    "windows": _("A Windowsba telepített hangok. Helyben fut, a szöveg nem hagyja el a gépet. Egy hang egy nyelven "
                 "beszél, más nyelvű felolvasáshoz az adott nyelvű hangot választja."),
    "openai_compat": _("OpenAI-stílusú /v1/audio/speech szerver (pl. Kokoro, AllTalk, openedai-speech). Üres "
                       "hanglistánál a szerver saját listáját kéri le. Ha a cím nem helyi hálózati, a szöveg kimegy a "
                       "gépről, ehhez hozzájárulás kell."),
    "openai": CLOUD_NOTE, "elevenlabs": CLOUD_NOTE, "azure": CLOUD_NOTE, "google": CLOUD_NOTE,
}
PRON_FILTERS = ["mind", "egyéni", "sablon", "automatikus", "nincs változás"]   # the lexicon's status values
PRON_TESTS = {
    "hu": "Thranduil és Eadris Annúminasban találkozott Saeriddel.",
    "en": "Thranduil and Eadris met Saerid in Annúminas.",
    "de": "Thranduil und Eadris trafen Saerid in Annúminas.",
    "fr": "Thranduil et Eadris ont rencontré Saerid à Annúminas.",
    "es": "Thranduil y Eadris se encontraron con Saerid en Annúminas.",
    "it": "Thranduil ed Eadris hanno incontrato Saerid ad Annúminas.",
    "pl": "Thranduil i Eadris spotkali Saerid w Annúminas.",
}
PHRASE_TESTS = {   # rules sentences of the game in each language
    "hu": "1-gyel nő az ismeret. Szükséges nyomok: 2.",
    "en": "Lore increases by 1. Threat increases by 3.",
    "de": "Euer Wissen steigt um 1. Die Bedrohung erhöht sich um 3.",
    "fr": "La connaissance augmente de 1. La menace augmente de 3.",
    "es": "Aumenta la Erudición en 1. La Amenaza aumenta en 3.",
    "it": "La Sapienza aumenta di 1. La Minaccia aumenta di 3.",
    "pl": "Wiedza tajemna wzrasta o 1. Poziom zagrożenia wzrasta o 3.",
}
PHRASE_STATUSES = {"sablon": _("sablon"), "egyéni": _("egyéni"), "kikapcsolva": _("kikapcsolva")}
LIST_NOTE = _("Nyelvenként külön lista: a „sablon” sorok a programmal jönnek, a saját (egyéni) bejegyzések felülírják "
              "őket, és frissítéskor is megmaradnak.")
READ_SWITCHES = [
    ("read_narration", _("Narráció")), ("read_speech", _("Szereplők beszéde")), ("read_instruction", _("Utasítások")),
    ("read_choices", _("Választási lehetőségek")), ("read_objectives", _("Célok változása")),
    ("cast", _("Külön hang szereplőtípusonként")), ("drop_speech_tags", _("Puszta „mondja az őr.” elhagyása")),
]
APPEARANCES = [("dark", _("sötét")), ("light", _("világos")), ("system", _("rendszer"))]
ROOT = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("KERET_ROOT") or ROOT.parents[1])   # a keretprogram gyökere: közös .venv és .godot-bin
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAP_QUALITIES = [("fast", _("Gyors")), ("balanced", _("Kiegyensúlyozott")), ("high", _("Magas"))]
MAP_ROTATIONS = [("auto", _("Automatikus: 0° vagy 90°, amelyiken nagyobb a térkép")), ("0", _("0° (mint a játékban)")),
                 ("90", "90°"), ("180", "180°"), ("270", "270°")]
DIM_FG = ("gray40", "gray65")
OK_FG = ("#0a7d2c", "#5fd47f")
ERROR_FG = ("#b00020", "#ff6b6b")
BUTTON_W = 120


def section(parent, title, **pack):
    """A titled panel; packed with the given options. -> the inner frame to fill."""
    outer = ctk.CTkFrame(parent, corner_radius=10)
    outer.pack(**({"fill": "x", "pady": (8, 0)} | pack))
    ctk.CTkLabel(outer, text=title, font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=12, pady=(6, 0))
    inner = ctk.CTkFrame(outer, fg_color="transparent")
    inner.pack(fill="both", expand=True, padx=12, pady=(0, 10))
    return inner


def note(parent, text, wrap=680):
    return ctk.CTkLabel(parent, text=text, text_color=DIM_FG, wraplength=wrap, justify="left", anchor="w")


class Choice(ctk.CTkOptionMenu):
    """Read-only drop-down with the index API of ttk.Combobox (current()); on_change() after a pick."""

    def __init__(self, master, values=(), on_change=None, width=200, **kw):
        super().__init__(master, values=list(values) or [""], width=width, dynamic_resizing=False,
                         command=lambda _v: on_change() if on_change else None, **kw)

    def set_values(self, values):
        self.configure(values=list(values) or [""])

    def current(self, index=None):
        values = list(self.cget("values"))
        if index is None:
            return values.index(self.get()) if self.get() in values else -1
        if 0 <= index < len(values):
            self.set(values[index])
        return index


def style_trees(root):
    """ttk.Treeview (word and phrase tables; CustomTkinter has no table) in the colours of the CTk theme."""
    dark = ctk.get_appearance_mode() == "Dark"
    bg, fg, head, sel = ("#2b2b2b", "#dce4ee", "#333333", "#1f6aa5") if dark else \
        ("#ffffff", "#1a1a1a", "#e4e4e4", "#3b8ed0")
    st = ttk.Style(root)
    st.theme_use("default")
    st.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg, rowheight=24, borderwidth=0,
                 font=("Segoe UI", 10))
    st.map("Treeview", background=[("selected", sel)], foreground=[("selected", "#ffffff")])
    st.configure("Treeview.Heading", background=head, foreground=fg, relief="flat", font=("Segoe UI", 10, "bold"))
    st.map("Treeview.Heading", background=[("active", sel)], foreground=[("active", "#ffffff")])


def tree_table(parent, columns, height=12):
    """[(id, title, width)] -> Treeview with a CTk scroll bar, packed to fill the parent."""
    table = ctk.CTkFrame(parent, fg_color="transparent")
    table.pack(fill="both", expand=True, pady=6)
    tree = ttk.Treeview(table, columns=[c[0] for c in columns], show="headings", height=height)
    for col, title, width in columns:
        tree.heading(col, text=title)
        tree.column(col, width=width, anchor="w")
    scroll = ctk.CTkScrollbar(table, command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return tree


class App:
    def __init__(self, root):
        self.root = root
        self.s = Settings.load()
        self.s.paused = False
        self.q = queue.Queue()
        self.save_job = None
        self.voice_list = []
        self.type_widgets = {}
        self.map_win = None
        self.view3d = []   # [map_export, Godot] processes of the 3D view
        self.monitor_list = []

        LOG_HOOKS.append(lambda line: self.q.put(("log", line)))
        SPEAKING_HOOKS.append(lambda *a: self.q.put(("speaking", a)))
        self.engine = Engine(self.s)
        threading.Thread(target=self.engine.run, daemon=True).start()

        ctk.set_appearance_mode(self.s.appearance)
        style_trees(root)
        root.title(_("Útitárs – Utazások Középföldén"))
        root.geometry("860x720")
        root.minsize(720, 560)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.tabs = ctk.CTkTabview(root)
        self.tabs.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        for title, build in [(_("Vezérlés"), self.build_control), (_("Térkép"), self.build_map),
                             (_("Hangok"), self.build_voices), (_("Kiejtés"), self.build_pronounce),
                             (_("Kifejezések"), self.build_phrases), (_("Beállítások"), self.build_settings)]:
            build(self.tabs.add(title))

        set_device_volume(self.s.volume)
        self.refresh_voices()
        if self.s.map_window:
            self.map_on.set(True)
            root.after(500, self.toggle_map)
        root.after(100, self.drain)
        root.after(300, self.health_loop)

    # ---------------- tabs ----------------

    def build_control(self, parent):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True)
        status = ctk.CTkFrame(f, fg_color="transparent")
        status.pack(fill="x")
        self.server_lbl = ctk.CTkLabel(status, text=_("Szerver: ellenőrzés..."))
        self.server_lbl.pack(side="left")
        self.file_lbl = ctk.CTkLabel(status, text=_("Játék: nincs esemény"), text_color=DIM_FG)
        self.file_lbl.pack(side="right")

        now = section(f, _("Most mondja"))
        self.who_lbl = ctk.CTkLabel(now, text="-", font=ctk.CTkFont(weight="bold"), anchor="w")
        self.who_lbl.pack(anchor="w")
        self.text_lbl = ctk.CTkLabel(now, text="", wraplength=760, justify="left", anchor="w")
        self.text_lbl.pack(anchor="w", fill="x")

        buttons = ctk.CTkFrame(f, fg_color="transparent")
        buttons.pack(fill="x", pady=(10, 4))
        self.pause_btn = ctk.CTkButton(buttons, text=_("Szünet"), command=self.toggle_pause, width=BUTTON_W)
        self.pause_btn.pack(side="left", padx=(0, 6))
        for title, command in [(_("Átugrás"), self.engine.player.stop), (_("Ismétlés"), self.engine.narrator.repeat),
                               (_("Teszt"), self.test)]:
            ctk.CTkButton(buttons, text=title, command=command, width=BUTTON_W).pack(side="left", padx=(0, 6))
        self.map_on = tk.BooleanVar(value=False)
        self.dev_on = tk.BooleanVar(value=self.s.dev_mode)
        self.topmost = tk.BooleanVar(value=False)
        checks = ctk.CTkFrame(f, fg_color="transparent")
        checks.pack(fill="x", pady=4)
        ctk.CTkCheckBox(checks, text=_("Mindig felül"), variable=self.topmost,
                        command=lambda: self.root.attributes("-topmost", self.topmost.get())).pack(side="left", padx=(0, 16))
        ctk.CTkCheckBox(checks, text=_("Térkép ablak (teszt)"), variable=self.map_on,
                        command=self.toggle_map).pack(side="left", padx=(0, 16))
        ctk.CTkCheckBox(checks, text=_("Fejlesztés mód"), variable=self.dev_on,
                        command=self.toggle_dev).pack(side="left")

        sliders = ctk.CTkFrame(f, fg_color="transparent")
        sliders.pack(fill="x", pady=6)
        self.volume = tk.DoubleVar(value=self.s.volume * 100)
        self.speed = tk.DoubleVar(value=self.s.speed * 100)
        self.volume_lbl = ctk.CTkLabel(sliders, width=60, anchor="w")
        self.speed_lbl = ctk.CTkLabel(sliders, width=60, anchor="w")
        ctk.CTkLabel(sliders, text=_("Hangerő")).grid(row=0, column=0, sticky="w")
        ctk.CTkSlider(sliders, from_=0, to=150, number_of_steps=150, variable=self.volume,
                      command=self.on_volume).grid(row=0, column=1, sticky="ew", padx=10)
        self.volume_lbl.grid(row=0, column=2, sticky="w")
        ctk.CTkLabel(sliders, text=_("Tempó")).grid(row=1, column=0, sticky="w")
        ctk.CTkSlider(sliders, from_=70, to=130, number_of_steps=12, variable=self.speed,
                      command=self.on_speed).grid(row=1, column=1, sticky="ew", padx=10)
        self.speed_lbl.grid(row=1, column=2, sticky="w")
        sliders.columnconfigure(1, weight=1)
        self.on_volume()
        self.on_speed()

        switches = section(f, _("Mit olvasson fel"))
        self.switch_vars = {}
        for i, (attr, title) in enumerate(READ_SWITCHES):
            var = tk.BooleanVar(value=getattr(self.s, attr))
            self.switch_vars[attr] = var
            ctk.CTkCheckBox(switches, text=title, variable=var,
                            command=lambda a=attr, v=var: self.set_setting(a, v.get())).grid(
                row=i // 3, column=i % 3, sticky="w", padx=(0, 16), pady=3)

        logf = section(f, _("Napló"), fill="both", expand=True)
        self.log = ctk.CTkTextbox(logf, height=180, state="disabled", wrap="word", font=("Consolas", 12))
        self.log.pack(fill="both", expand=True)

    def build_map(self, parent):
        f = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True)
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkCheckBox(top, text=_("Térkép ablak"), variable=self.map_on, command=self.toggle_map).pack(side="left")
        ctk.CTkCheckBox(top, text=_("Fejlesztés mód (rejtett lapkák körvonala)"), variable=self.dev_on,
                        command=self.toggle_dev).pack(side="left", padx=16)
        self.view3d_on = tk.BooleanVar(value=False)   # the Godot view is running

        kind = section(f, _("Térkép típusa"))
        self.style_var = tk.StringVar(value=self.s.map_style)
        for value, title in [("3d", _("Animált 3D térkép (dombormű lapkák, ringó lomb, víz, fáklyák)")),
                             ("2d", _("Sima 2D térkép"))]:
            ctk.CTkRadioButton(kind, text=title, value=value, variable=self.style_var,
                               command=self.on_map_style).pack(anchor="w", pady=2)

        graphics = section(f, _("3D grafika"))
        self.quality_cb = Choice(graphics, [title for _, title in MAP_QUALITIES], on_change=self.on_graphics)
        self.quality_cb.current([key for key, _ in MAP_QUALITIES].index(self.s.map_quality_3d))
        self.quality_cb.pack(side="left", pady=2)
        self.fps_var = tk.BooleanVar(value=self.s.map_fps_3d)
        ctk.CTkCheckBox(graphics, text=_("FPS mutatása"), variable=self.fps_var,
                        command=self.on_graphics).pack(side="left", padx=16)

        look = section(f, _("Kinézet"))
        self.look_vars = {}
        for attr, title in [("map_fog", _("Köd a rejtett lapkák fölött (mint a játékban)")),
                            ("map_tokens_3d", _("Jelzők az animált 3D térképen")),
                            ("map_backdrop", _("Háttérkép (a játék bőr és Középfölde-térkép háttere)")),
                            ("map_battle_3d", _("3D csatatér: a játék 3D táblái és tereptárgyai felülnézetből "
                                              "(kikapcsolva: 2D zsetonok)"))]:
            var = tk.BooleanVar(value=getattr(self.s, attr))
            self.look_vars[attr] = var
            ctk.CTkCheckBox(look, text=title, variable=var, command=self.on_map_look).pack(anchor="w", pady=2)

        view = section(f, _("Nézőpont"))
        self.zoom_var = tk.DoubleVar(value=self.s.map_zoom * 100)
        self.tilt_var = tk.DoubleVar(value=self.s.map_tilt)
        self.spin_var = tk.DoubleVar(value=self.s.map_spin)
        self.zoom_lbl = ctk.CTkLabel(view, width=50, anchor="w")
        self.tilt_lbl = ctk.CTkLabel(view, width=50, anchor="w")
        self.spin_lbl = ctk.CTkLabel(view, width=50, anchor="w")
        for row, (title, var, lo, hi, lbl) in enumerate([
                (_("Nagyítás"), self.zoom_var, 50, 300, self.zoom_lbl),
                (_("Dőlésszög (3D csata)"), self.tilt_var, 0, 70, self.tilt_lbl),
                (_("Forgatás (3D csata)"), self.spin_var, -180, 180, self.spin_lbl)]):
            ctk.CTkLabel(view, text=title).grid(row=row, column=0, sticky="w")
            ctk.CTkSlider(view, from_=lo, to=hi, number_of_steps=hi - lo, variable=var,
                          command=self.on_map_view).grid(row=row, column=1, sticky="ew", padx=10, pady=2)
            lbl.grid(row=row, column=2, sticky="w")
        ctk.CTkButton(view, text=_("Alaphelyzet"), width=BUTTON_W, command=self.reset_map_view).grid(
            row=0, column=3, rowspan=3, padx=(10, 0))
        view.columnconfigure(1, weight=1)
        note(view, _("A nagyítás mindkét térképre hat (a térképablakban egérgörgő, középső gomb: vissza). A dőlésszög és a "
                     "forgatás a Godot 3D nézet csatáira vonatkozik (0° = felülnézet); ott a jobb gombos húzás is forgat, a "
                     "középső gomb visszaállít. A 3D nézet a térképablakban jelenik meg a 2D rajz helyén.")).grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.view_job = None
        self.on_map_view(save=False)

        orient = section(f, _("Tájolás"))
        self.rot_var = tk.StringVar(value=self.s.map_rotation)
        for value, title in MAP_ROTATIONS:
            ctk.CTkRadioButton(orient, text=title, value=value, variable=self.rot_var,
                               command=self.on_map_rotation).pack(anchor="w", pady=2)
        self.rot_now_lbl = ctk.CTkLabel(orient, text="", text_color=DIM_FG)
        self.rot_now_lbl.pack(anchor="w", pady=(4, 0))

        place = section(f, _("Megjelenítés"))
        self.full_var = tk.IntVar(value=int(self.s.map_fullscreen))
        ctk.CTkRadioButton(place, text=_("Ablakban"), value=0, variable=self.full_var,
                           command=self.on_map_place).grid(row=0, column=0, sticky="w")
        ctk.CTkRadioButton(place, text=_("Teljes képernyőn"), value=1, variable=self.full_var,
                           command=self.on_map_place).grid(row=0, column=1, sticky="w", padx=12)
        ctk.CTkLabel(place, text=_("Monitor")).grid(row=1, column=0, sticky="w", pady=6)
        self.monitor_cb = Choice(place, width=340, on_change=self.on_map_place)
        self.monitor_cb.grid(row=1, column=1, sticky="w", padx=12)
        ctk.CTkButton(place, text=_("Monitorok frissítése"), command=self.fill_monitors).grid(row=1, column=2)
        note(f, _("Ablakban a térkép a kiválasztott monitor közepére kerül, ha nem azon van; teljes képernyőn az egész "
                  "monitort kitölti. A térképablakban az F11 vagy a dupla kattintás vált, az Esc kilép a teljes képernyőből. "
                  "Az automatikus tájolás csak akkor fordít, ha így legalább 12%-kal nagyobb a térkép; a lapkák helyét a "
                  "küldetés elején már ismeri, ezért játék közben nem fordul át.")).pack(anchor="w", pady=10)
        self.fill_monitors()

    def build_voices(self, parent):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True)
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(top, text=_("Mesélő hangja")).grid(row=0, column=0, sticky="w")
        self.narrator_cb = Choice(top, on_change=lambda: self.set_setting("narrator_voice", self.narrator_cb.get()))
        self.narrator_cb.grid(row=0, column=1, padx=8, pady=3)
        ctk.CTkButton(top, text=_("Meghallgat"), width=BUTTON_W, command=lambda: self.say_line(
            "mesélő", self.s.narrator_voice, None, _("Közelebb húzódsz, és négy farkassal találod szembe magad."))).grid(row=0, column=2)
        ctk.CTkLabel(top, text=_("Általános szereplőhang")).grid(row=1, column=0, sticky="w")
        self.speech_cb = Choice(top, on_change=lambda: self.set_setting("speech_voice", self.speech_cb.get()))
        self.speech_cb.grid(row=1, column=1, padx=8, pady=3)
        ctk.CTkButton(top, text=_("Hanglista frissítése"), command=self.refresh_voices).grid(row=0, column=3, padx=12)
        ctk.CTkButton(top, text=_("Alapértelmezés"), command=self.reset_types).grid(row=1, column=3, padx=12)

        outer = section(f, _("Szereplőtípusok"), fill="both", expand=True)
        grid = ctk.CTkScrollableFrame(outer, fg_color="transparent")
        grid.pack(fill="both", expand=True)
        for col, title in enumerate([_("Típus"), _("Hang"), _("Effektus"), ""]):
            ctk.CTkLabel(grid, text=title, font=ctk.CTkFont(weight="bold")).grid(row=0, column=col, sticky="w", padx=4)
        for row, vtype in enumerate((t for t in VOICE_TYPES if t != "mesélő"), start=1):
            ctk.CTkLabel(grid, text=TYPE_TITLES.get(vtype, vtype)).grid(row=row, column=0, sticky="w", padx=4, pady=2)
            voice_cb = Choice(grid, width=180, on_change=lambda t=vtype: self.on_type_change(t))
            voice_cb.grid(row=row, column=1, padx=4)
            effect_cb = Choice(grid, width=130, values=[NO_EFFECT] + list(EFFECTS),
                               on_change=lambda t=vtype: self.on_type_change(t))
            effect_cb.grid(row=row, column=2, padx=4)
            ctk.CTkButton(grid, text=_("Meghallgat"), width=BUTTON_W,
                          command=lambda t=vtype: self.test_type(t)).grid(row=row, column=3, padx=4)
            self.type_widgets[vtype] = (voice_cb, effect_cb)

    def build_pronounce(self, parent):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True)
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        self.pron_on = tk.BooleanVar(value=self.s.pronounce)
        ctk.CTkCheckBox(top, text=_("Idegen nevek átírása kiejtés szerint"), variable=self.pron_on,
                        command=lambda: self.set_setting("pronounce", self.pron_on.get())).pack(side="left")
        self.pron_test = tk.StringVar()
        self.pron_lang_cb = self.list_language(top, self.pron_test, PRON_TESTS, self.fill_pronounce)
        self.pron_filter = Choice(top, width=150, values=[_(s) for s in PRON_FILTERS], on_change=self.fill_pronounce)
        self.pron_filter.current(0)
        self.pron_filter.pack(side="right")
        self.pron_search = tk.StringVar()
        self.pron_search.trace_add("write", lambda *_: self.fill_pronounce())
        ctk.CTkEntry(top, textvariable=self.pron_search, width=160).pack(side="right", padx=6)
        ctk.CTkLabel(top, text=_("Keresés")).pack(side="right")

        self.pron_tree = tree_table(f, [("word", _("Írásmód"), 180), ("say", _("Kiejtés (ezt kapja a szerver)"), 220),
                                        ("status", _("Állapot"), 110), ("n", _("Előfordul"), 70)])
        self.pron_tree.bind("<<TreeviewSelect>>", self.on_pron_select)
        note(f, LIST_NOTE, wrap=780).pack(anchor="w")

        edit = section(f, _("Kijelölt vagy új szó"))
        self.pron_word = tk.StringVar()
        self.pron_say = tk.StringVar()
        ctk.CTkLabel(edit, text=_("Írásmód")).grid(row=0, column=0, sticky="w")
        ctk.CTkEntry(edit, textvariable=self.pron_word, width=200).grid(row=0, column=1, padx=6)
        ctk.CTkLabel(edit, text=_("Kiejtés")).grid(row=0, column=2, sticky="w")
        ctk.CTkEntry(edit, textvariable=self.pron_say, width=200).grid(row=0, column=3, padx=6)
        buttons = ctk.CTkFrame(edit, fg_color="transparent")
        buttons.grid(row=1, column=0, columnspan=4, sticky="w", pady=(8, 0))
        for title, command in [(_("Kiejtés mentése"), self.pron_save), (_("Ne írja át"), self.pron_keep),
                               (_("Vissza a sablonra"), self.pron_clear), (_("Meghallgat"), self.pron_listen),
                               (_("Eredeti írásmóddal"), self.pron_listen_original)]:
            ctk.CTkButton(buttons, text=title, width=BUTTON_W, command=command).pack(side="left", padx=(0, 6))

        test = section(f, _("Próba mondat"))
        ctk.CTkEntry(test, textvariable=self.pron_test).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(test, text=_("Felolvas"), width=BUTTON_W, command=self.pron_read_test).pack(side="left", padx=(6, 0))
        self.pron_preview = note(f, "")
        self.pron_preview.pack(anchor="w")
        self.fill_pronounce()

    def build_phrases(self, parent):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True)
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x")
        self.phr_test = tk.StringVar()
        self.phr_lang_cb = self.list_language(top, self.phr_test, PHRASE_TESTS, self.fill_phrases, indent=0)
        note(f, _("Felolvasás előtti átírás. A {n} egy számot jelöl; a felolvasásban {n} = kettő, {n:jelzős} = két, "
                  "{n:vel} = kettővel, {n:szám} = 2. A mondat végi számokat és az „1-gyel” alakot sablon nélkül is "
                  "kiírja szóval."), wrap=780).pack(anchor="w")
        note(f, _("Más nyelveken a {n} helyére a szám kerül, és a hangszerver mondja ki.") + " " + LIST_NOTE,
             wrap=780).pack(anchor="w")
        self.phr_tree = tree_table(f, [("pattern", _("A játék szövege"), 300), ("say", _("Felolvasás"), 300),
                                       ("status", _("Forrás"), 90)])
        self.phr_tree.bind("<<TreeviewSelect>>", self.on_phr_select)

        edit = section(f, _("Kijelölt vagy új kifejezés"))
        self.phr_pattern = tk.StringVar()
        self.phr_say = tk.StringVar()
        ctk.CTkLabel(edit, text=_("A játék szövege")).grid(row=0, column=0, sticky="w")
        ctk.CTkEntry(edit, textvariable=self.phr_pattern).grid(row=0, column=1, padx=6, pady=2, sticky="we")
        ctk.CTkLabel(edit, text=_("Felolvasás")).grid(row=1, column=0, sticky="w")
        ctk.CTkEntry(edit, textvariable=self.phr_say).grid(row=1, column=1, padx=6, pady=2, sticky="we")
        edit.columnconfigure(1, weight=1)
        buttons = ctk.CTkFrame(edit, fg_color="transparent")
        buttons.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        for title, command in [(_("Mentés"), self.phr_save), (_("Törlés"), self.phr_remove),
                               (_("Vissza a sablonra"), self.phr_revert)]:
            ctk.CTkButton(buttons, text=title, width=BUTTON_W, command=command).pack(side="left", padx=(0, 6))

        test = section(f, _("Próba mondat"))
        ctk.CTkEntry(test, textvariable=self.phr_test).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(test, text=_("Felolvas"), width=BUTTON_W, command=self.phr_read_test).pack(side="left", padx=(6, 0))
        self.phr_preview = note(f, "")
        self.phr_preview.pack(anchor="w")
        self.fill_phrases()

    def build_settings(self, parent):
        f = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        f.pack(fill="both", expand=True)
        conn = ctk.CTkFrame(f, fg_color="transparent")
        conn.pack(fill="x")
        names = list(BACKENDS)
        ctk.CTkLabel(conn, text=_("Hangszerver")).grid(row=0, column=0, sticky="w", pady=3)
        self.backend_cb = Choice(conn, width=320, values=[BACKEND_TITLES[n] for n in names],
                                 on_change=lambda: self.on_backend(names[self.backend_cb.current()]))
        self.backend_cb.current(names.index(self.s.tts_backend) if self.s.tts_backend in names else 0)
        self.backend_cb.grid(row=0, column=1, sticky="w", padx=8, pady=3)
        self.backend_box = ctk.CTkFrame(conn, fg_color="transparent")
        self.backend_box.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.dir_var = tk.StringVar(value=self.s.events_dir)
        ctk.CTkLabel(conn, text=_("Játék eseménymappája")).grid(row=2, column=0, sticky="w", pady=3)
        ctk.CTkEntry(conn, textvariable=self.dir_var).grid(row=2, column=1, sticky="ew", padx=8, pady=3)
        conn.columnconfigure(0, minsize=LABEL_W)
        conn.columnconfigure(1, weight=1)
        ctk.CTkButton(conn, text=_("Mentés és újracsatlakozás"), command=self.apply_connection).grid(
            row=3, column=1, sticky="w", padx=8, pady=10)
        self.fill_backend_box()
        note(f, _("A beállítások automatikusan mentődnek a narrator\\settings.json fájlba. "
                  "A hangerő 100% fölött a következő mondattól erősít; 100% alatt azonnal hat. "
                  "A tempó változtatása után a mondatokat a szerver újra legyártja, ezért az első néhány lassabban indul."
                  )).pack(anchor="w")

        langs = section(f, _("Nyelv"))
        codes = list(LANGUAGES)
        ctk.CTkLabel(langs, text=_("Felület nyelve")).grid(row=0, column=0, sticky="w", pady=3)
        self.ui_lang_cb = Choice(langs, width=280, values=[LANGUAGES[c] for c in codes],
                                 on_change=lambda: self.on_ui_language(codes[self.ui_lang_cb.current()]))
        self.ui_lang_cb.current(codes.index(i18n.language()))
        self.ui_lang_cb.grid(row=0, column=1, sticky="w", padx=8)
        ctk.CTkLabel(langs, text=_("Felolvasás nyelve")).grid(row=1, column=0, sticky="w", pady=3)
        narr = ["auto"] + codes
        self.narr_lang_cb = Choice(langs, width=280,
                                   values=[_("Automatikus (a játék szövegéből)")] + [LANGUAGES[c] for c in codes],
                                   on_change=lambda: self.set_setting("narration_language",
                                                                      narr[self.narr_lang_cb.current()]))
        self.narr_lang_cb.current(narr.index(self.s.narration_language) if self.s.narration_language in narr else 0)
        self.narr_lang_cb.grid(row=1, column=1, sticky="w", padx=8)
        self.narr_now_lbl = ctk.CTkLabel(langs, text="", text_color=DIM_FG)
        self.narr_now_lbl.grid(row=1, column=2, sticky="w", padx=8)
        note(langs, _("A felület nyelve újraindítás után vált (a térképablak és a 3D nézet feliratai is). A felolvasás a játék "
                      "nyelvén szól: automatikus módban a játék szövegéből ismeri fel. A kiejtés- és kifejezéslista nyelvenként "
                      "külön van (Kiejtés és Kifejezések fül).")).grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))

        look = section(f, _("Megjelenés"))
        modes = [m for m, _t in APPEARANCES]
        self.look_cb = Choice(look, width=280, values=[t for _m, t in APPEARANCES],
                              on_change=lambda: self.on_appearance(modes[self.look_cb.current()]))
        self.look_cb.current(modes.index(self.s.appearance) if self.s.appearance in modes else 0)
        self.look_cb.pack(anchor="w")

    def on_ui_language(self, code):
        self.set_setting("ui_language", code)
        self.save_map_view()
        self.append_log(_("A felület nyelve: {name} (újraindítás után)", lang=code).format(name=LANGUAGES[code]))

    def on_appearance(self, mode):
        self.set_setting("appearance", mode)
        ctk.set_appearance_mode(mode)
        style_trees(self.root)

    # ---------------- actions ----------------

    def set_setting(self, attr, value):
        setattr(self.s, attr, value)
        self.schedule_save()

    def schedule_save(self):
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(800, self.s.save)

    def on_volume(self, *_):
        v = round(self.volume.get())
        self.volume_lbl.configure(text=f"{v}%")
        self.s.volume = v / 100.0
        set_device_volume(self.s.volume)
        self.schedule_save()

    def on_speed(self, *_):
        v = round(self.speed.get() / 5) * 5
        self.speed_lbl.configure(text=f"{v}%")
        self.s.speed = v / 100.0
        self.schedule_save()

    def toggle_map(self):
        if self.map_on.get() and self.map_win is None:
            self.map_win = MapWindow(self.root, self.s.events_dir, on_close=self._map_closed,
                                     geometry=self.s.map_geometry, on_fullscreen=self._map_fullscreen_changed)
            self.map_win.dev_mode = self.s.dev_mode
            self.map_win.rotation = self.s.map_rotation
            self.map_win.fog_on, self.map_win.backdrop_on = self.s.map_fog, self.s.map_backdrop
            self.map_win.battle_3d = self.s.map_battle_3d
            self.map_win.set_zoom(self.s.map_zoom, notify=False)
            self.map_win.on_zoom = self.on_map_zoom_wheel
            self.root.after(150, self.place_map)
            self.append_log(_("térkép ablak megnyitva"))
            if self.s.map_style == "3d":
                self.view3d_on.set(True)
                self.toggle_3d()
        elif not self.map_on.get() and self.map_win is not None:
            self.map_win.close()
        self.set_setting("map_window", self.map_on.get())
        set_auto_continue(self.s.events_dir, self.map_on.get() or self.view3d_on.get())

    def toggle_3d(self):
        """Godot view (jime3d) fed by map_export.py following the live game; the battle uses the game's 3D boards.
        It is shown inside the map window (opened if needed), in place of the 2D drawing."""
        if self.view3d_on.get() and not self.view3d:
            godot = sorted((BASE / ".godot-bin").glob("Godot_*_win64.exe"))
            if not godot:
                self.append_log(_("3D nézet: nincs Godot itt: {path}").format(path=BASE / ".godot-bin"))
                self.view3d_on.set(False)
                return
            if self.map_win is None:
                self.map_on.set(True)
                self.toggle_map()
            self.save_map_view()
            self.view3d = [
                subprocess.Popen([sys.executable, str(ROOT / "narrator" / "map_export.py")], cwd=ROOT / "narrator",
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW),
                self.start_godot(godot[-1]),
            ]
            self.append_log(_("3D nézet elindítva"))
            self.root.after(1000, self.watch_3d)
        elif not self.view3d_on.get():
            self.stop_3d()
        set_auto_continue(self.s.events_dir, self.map_on.get() or self.view3d_on.get())

    def start_godot(self, exe):
        renderer = "forward_plus" if self.s.map_quality_3d == "high" else "mobile"
        proc = subprocess.Popen([str(exe), "--path", str(ROOT / "jime3d"), "--rendering-method", renderer,
                                 "--", "--follow"], cwd=ROOT / "jime3d", stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.root.after(300, self.embed_3d, proc, 60)
        return proc

    def on_graphics(self):
        was_high = self.s.map_quality_3d == "high"
        self.s.map_quality_3d = MAP_QUALITIES[self.quality_cb.current()][0]
        self.s.map_fps_3d = self.fps_var.get()
        if self.view_job is not None:
            self.root.after_cancel(self.view_job)
        self.save_map_view()
        # Godot chooses the renderer at startup. Keep the live game exporter and map window running.
        if self.view3d and was_high != (self.s.map_quality_3d == "high"):
            old = self.view3d[1]
            self.view3d[1] = self.start_godot(old.args[0])
            self.map_win.unembed()
            old.terminate()

    def on_map_style(self):
        self.set_setting("map_style", self.style_var.get())
        if self.map_win is not None:
            self.view3d_on.set(self.s.map_style == "3d")
            self.toggle_3d()

    def embed_3d(self, proc, tries):
        """Wait for the Godot window, then move it into the map window."""
        if not self.view3d or self.view3d[1] is not proc or self.map_win is None:
            return
        hwnd = screens.process_window(proc.pid)
        if hwnd:
            self.map_win.embed(hwnd)
        elif tries > 0:
            self.root.after(250, self.embed_3d, proc, tries - 1)
        else:
            self.append_log(_("3D nézet: a Godot ablaka nem található, külön ablakban marad"))

    def watch_3d(self):
        if not self.view3d:
            return
        if any(p.poll() is not None for p in self.view3d):
            self.stop_3d()
            self.view3d_on.set(False)
            set_auto_continue(self.s.events_dir, self.map_on.get())
            self.append_log(_("3D nézet bezárva"))
            return
        self.root.after(1000, self.watch_3d)

    def stop_3d(self):
        for p in self.view3d:
            if p.poll() is None:
                p.terminate()
        self.view3d = []
        if self.map_win is not None:
            self.map_win.unembed()

    def toggle_dev(self):
        self.set_setting("dev_mode", self.dev_on.get())
        if self.map_win is not None:
            self.map_win.dev_mode = self.s.dev_mode
        self.save_map_view()
        self.append_log(_("fejlesztés mód be") if self.s.dev_mode else _("fejlesztés mód ki"))

    def fill_monitors(self):
        self.monitor_list = screens.monitors()
        self.monitor_cb.set_values([screens.label(i, m) for i, m in enumerate(self.monitor_list)])
        device = self.s.map_monitor
        if not device:
            geo = parse_geometry(self.map_win.window_geometry() if self.map_win else self.s.map_geometry)
            mon = screens.containing(geo[2] + geo[0] // 2, geo[3] + geo[1] // 2, self.monitor_list) if geo else None
            device = mon["device"] if mon else ""
        if self.monitor_list:
            index = next((i for i, m in enumerate(self.monitor_list) if m["device"] == device), 0)
            self.monitor_cb.current(index)

    def on_map_look(self):
        tokens_changed = self.s.map_tokens_3d != self.look_vars["map_tokens_3d"].get()
        for attr, var in self.look_vars.items():
            self.set_setting(attr, var.get())
        if self.map_win is not None:
            self.map_win.fog_on, self.map_win.backdrop_on = self.s.map_fog, self.s.map_backdrop
            self.map_win.battle_3d = self.s.map_battle_3d
        if tokens_changed:
            if self.view_job is not None:
                self.root.after_cancel(self.view_job)
            self.save_map_view()

    def on_map_view(self, *_, save=True):
        zoom, tilt, spin = round(self.zoom_var.get()) / 100.0, round(self.tilt_var.get()), round(self.spin_var.get())
        self.zoom_lbl.configure(text=f"{zoom * 100:.0f}%")
        self.tilt_lbl.configure(text=f"{tilt}°")
        self.spin_lbl.configure(text=f"{spin}°")
        if not save:
            return
        self.s.map_zoom, self.s.map_tilt, self.s.map_spin = zoom, float(tilt), float(spin)
        if self.map_win is not None:
            self.map_win.set_zoom(zoom, notify=False)
        if self.view_job:
            self.root.after_cancel(self.view_job)
        self.view_job = self.root.after(300, self.save_map_view)

    def save_map_view(self):
        """Into the narrator's settings and the Godot view's jime3d/settings.json (it reloads it while running)."""
        self.view_job = None
        self.s.save()
        path = ROOT / "jime3d" / "settings.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        view = {"battle_zoom": self.s.map_zoom, "battle_tilt_deg": self.s.map_tilt,
                "battle_view_rotation_deg": self.s.map_spin, "map_rotation": self.s.map_rotation,
                "map_tokens_3d": self.s.map_tokens_3d,
                "map_quality_3d": self.s.map_quality_3d, "map_fps_3d": self.s.map_fps_3d,
                "dev_mode": self.s.dev_mode, "ui_language": self.s.ui_language or i18n.language()}
        if all(data.get(k) == v for k, v in view.items()):
            return
        data.update(view)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    def reset_map_view(self):
        self.zoom_var.set(100)
        self.tilt_var.set(35)
        self.spin_var.set(0)
        self.on_map_view()

    def on_map_zoom_wheel(self, zoom):
        self.zoom_var.set(zoom * 100)
        self.on_map_view()

    def on_map_rotation(self):
        self.set_setting("map_rotation", self.rot_var.get())
        if self.map_win is not None:
            self.map_win.rotation = self.s.map_rotation
        self.save_map_view()

    def on_map_place(self, *_):
        index = self.monitor_cb.current()
        if 0 <= index < len(self.monitor_list):
            self.s.map_monitor = self.monitor_list[index]["device"]
        self.set_setting("map_fullscreen", bool(self.full_var.get()))
        self.place_map()

    def place_map(self):
        if self.map_win is not None and self.map_win.alive:
            self.map_win.place(screens.find(self.s.map_monitor), self.s.map_fullscreen)

    def _map_fullscreen_changed(self, on):
        self.full_var.set(int(on))
        self.set_setting("map_fullscreen", on)

    def _map_closed(self, geometry):
        self.map_win = None
        self.map_on.set(False)
        if self.view3d:
            self.stop_3d()
            self.view3d_on.set(False)
            self.append_log(_("3D nézet bezárva (a térképablakkal együtt)"))
        if not geometry.startswith("1x1"):
            self.s.map_geometry = geometry
        self.set_setting("map_window", False)
        set_auto_continue(self.s.events_dir, False)

    def toggle_pause(self):
        self.s.paused = not self.s.paused
        if self.s.paused:
            self.engine.player.stop()
        self.pause_btn.configure(text=_("Folytatás") if self.s.paused else _("Szünet"))
        self.append_log(_("szünet") if self.s.paused else _("folytatás"))

    def test(self):
        self.engine.narrator.last_segments = message_segments(TEST_TEXT)
        self.engine.narrator.repeat()

    def say_line(self, label, voice, effect, text):
        temperature = VOICE_TYPES.get(label, (None, None, 0.7))[2]
        self.engine.player.say([(f"teszt>{label}", voice, temperature, text, effect)])

    def test_type(self, vtype):
        voice, effect, _temperature = self.engine.voices.resolve(vtype)
        self.say_line(vtype, voice, effect, TYPE_LINES.get(vtype, _("Üdvözöllek, vándor.")))

    def on_type_change(self, vtype):
        voice_cb, effect_cb = self.type_widgets[vtype]
        effect = effect_cb.get()
        self.s.types[vtype] = {"voice": voice_cb.get(), "effect": None if effect == NO_EFFECT else effect}
        self.schedule_save()

    def reset_types(self):
        self.s.types = {}
        self.schedule_save()
        self.fill_voice_widgets()

    def list_language(self, parent, test_var, tests, refill, indent=16):
        """Language picker of the Kiejtés / Kifejezések lists; it also swaps the untouched test sentence."""
        codes = list(LANGUAGES)

        def changed():
            old, cb.lang = cb.lang, codes[cb.current()]
            if test_var.get().strip() in ("", tests.get(old, "")):
                test_var.set(tests.get(cb.lang, ""))
            refill()
        ctk.CTkLabel(parent, text=_("Nyelv")).pack(side="left", padx=(indent, 4))
        cb = Choice(parent, width=130, values=[LANGUAGES[c] for c in codes], on_change=changed)
        cb.lang = self.engine.narrator.lang
        cb.current(codes.index(cb.lang))
        test_var.set(tests.get(cb.lang, ""))
        cb.pack(side="left")
        return cb

    @property
    def lexicon(self):
        return self.engine.lexicons.get(self.pron_lang_cb.lang)

    @property
    def phrase_table(self):
        return self.engine.phrases.get(self.phr_lang_cb.lang)

    def fill_pronounce(self):
        lx = self.lexicon
        needle = self.pron_search.get().strip().lower()
        wanted = PRON_FILTERS[max(0, self.pron_filter.current())]
        self.pron_tree.delete(*self.pron_tree.get_children())
        for word in lx.words():
            status, say = lx.status(word)
            if needle and needle not in word.lower() and needle not in say.lower():
                continue
            if wanted != "mind" and status != wanted:
                continue
            self.pron_tree.insert("", "end", iid=word, values=(word, say, _(status), lx.candidates.get(word, "")))

    def on_pron_select(self, _event):
        sel = self.pron_tree.selection()
        if sel:
            self.pron_word.set(sel[0])
            self.pron_say.set(self.lexicon.status(sel[0])[1])

    def _pron_changed(self, word):
        self.fill_pronounce()
        if self.pron_tree.exists(word):
            self.pron_tree.selection_set(word)
            self.pron_tree.see(word)

    def pron_save(self):
        word, say = self.pron_word.get().strip(), self.pron_say.get().strip()
        if word and say:
            self.lexicon.set(word, say)
            self.append_log(_("kiejtés: {word} -> {say}").format(word=word, say=say))
            self._pron_changed(word)

    def pron_keep(self):
        word = self.pron_word.get().strip()
        if word:
            self.lexicon.set(word, None)
            self.pron_say.set(word)
            self.append_log(_("kiejtés: {word} marad").format(word=word))
            self._pron_changed(word)

    def pron_clear(self):
        word = self.pron_word.get().strip()
        if word:
            self.lexicon.clear(word)
            self.pron_say.set(self.lexicon.status(word)[1])
            self._pron_changed(word)

    def _say_raw(self, text, lang):
        self.engine.player.say([("kiejtés", self.s.narrator_voice, 0.65, text, None)], raw=True, lang=lang)

    def pron_listen(self):
        say = self.pron_say.get().strip()
        if say:
            self._say_raw(say + ".", self.pron_lang_cb.lang)

    def pron_listen_original(self):
        word = self.pron_word.get().strip()
        if word:
            self._say_raw(word + ".", self.pron_lang_cb.lang)

    def _server_text(self, text, lang):
        text = self.engine.phrases.get(lang).apply(text)
        return self.engine.lexicons.get(lang).apply(text) if self.s.pronounce else text

    def _read_test(self, var, preview, lang):
        text = var.get().strip()
        if text:
            converted = self._server_text(text, lang)
            preview.configure(text=_("A szerver ezt kapja: {text}").format(text=converted))
            self._say_raw(converted, lang)

    def pron_read_test(self):
        self._read_test(self.pron_test, self.pron_preview, self.pron_lang_cb.lang)

    def fill_phrases(self, select=None):
        self.phr_tree.delete(*self.phr_tree.get_children())
        for pattern, say, status in self.phrase_table.rows():
            self.phr_tree.insert("", "end", iid=pattern, values=(pattern, say, PHRASE_STATUSES[status]))
        if select and self.phr_tree.exists(select):
            self.phr_tree.selection_set(select)
            self.phr_tree.see(select)

    def on_phr_select(self, _event):
        sel = self.phr_tree.selection()
        if sel:
            self.phr_pattern.set(sel[0])
            self.phr_say.set(self.phr_tree.set(sel[0], "say"))

    def phr_save(self):
        pattern, say = self.phr_pattern.get().strip(), self.phr_say.get().strip()
        if pattern and say:
            self.phrase_table.set(pattern, say)
            self.append_log(_("kifejezés: {pattern} -> {say}").format(pattern=pattern, say=say))
            self.fill_phrases(pattern)

    def phr_remove(self):
        pattern = self.phr_pattern.get().strip()
        if pattern:
            self.phrase_table.remove(pattern)
            self.fill_phrases(pattern)

    def phr_revert(self):
        pattern = self.phr_pattern.get().strip()
        if pattern:
            self.phrase_table.revert(pattern)
            self.fill_phrases(pattern)
            if self.phr_tree.exists(pattern):
                self.phr_say.set(self.phr_tree.set(pattern, "say"))

    def phr_read_test(self):
        self._read_test(self.phr_test, self.phr_preview, self.phr_lang_cb.lang)

    def refresh_voices(self):
        def work():
            voices = self.engine.refresh_voices()
            self.q.put(("voices", voices))
        threading.Thread(target=work, daemon=True).start()

    def fill_voice_widgets(self):
        usable = self.engine.voices.usable
        values = self.voice_list or [self.s.narrator_voice, self.s.speech_voice]
        self.narrator_cb.set_values(values)
        self.speech_cb.set_values(values)
        self.narrator_cb.set(usable(self.s.narrator_voice))
        self.speech_cb.set(usable(self.s.speech_voice))
        for vtype, (voice_cb, effect_cb) in self.type_widgets.items():
            voice, effect, _temperature = self.engine.voices.resolve(vtype)
            voice_cb.set_values(values)
            voice_cb.set(voice)
            effect_cb.set(effect or NO_EFFECT)

    def fill_backend_box(self):
        """The fields of the chosen voice server, its note and, for the cloud ones, the consent switch."""
        for child in self.backend_box.winfo_children():
            child.destroy()
        name, cfg = tts_backends.config(self.s)
        cls = BACKENDS[name]
        self.backend_vars = {}
        row = 0
        shared = False
        for key, secret, _default in cls.fields:
            ctk.CTkLabel(self.backend_box, text=FIELD_TITLES[key]).grid(row=row, column=0, sticky="w", pady=3)
            if key in SHARED:   # the launcher's: shown, not edited here, and a key is never shown
                shared = True
                value = cfg.get(key, "")
                if secret:
                    value = _("megadva") if value else _("nincs megadva")
                ctk.CTkLabel(self.backend_box, text=value, anchor="w").grid(
                    row=row, column=1, sticky="ew", padx=8, pady=3)
            else:
                var = tk.StringVar(value=cfg.get(key, ""))
                self.backend_vars[key] = var
                ctk.CTkEntry(self.backend_box, textvariable=var).grid(row=row, column=1, sticky="ew", padx=8, pady=3)
            row += 1
        text = BACKEND_NOTES[name] + (" " + SHARED_NOTE if shared else "")
        note(self.backend_box, text, wrap=580).grid(row=row, column=1, sticky="w", padx=8, pady=(0, 4))
        row += 1
        if cls.cloud or name == "openai_compat":
            self.consent_var = tk.BooleanVar(value=tts_backends.create(name, cfg).consented())
            ctk.CTkCheckBox(self.backend_box, variable=self.consent_var, command=self.on_consent,
                            text=_("Hozzájárulok, hogy a felolvasandó játékszövegek ehhez a szolgáltatáshoz kerüljenek.")
                            ).grid(row=row, column=1, sticky="w", padx=8, pady=3)
        self.backend_box.columnconfigure(0, minsize=LABEL_W)
        self.backend_box.columnconfigure(1, weight=1)

    def on_backend(self, name):
        self.s.switch_backend(name)
        self.s.save()
        self.fill_backend_box()
        self._reconnect()
        self.append_log(_("hangszerver: {name}").format(name=BACKEND_TITLES[name]))

    def on_consent(self):
        own = self.s.tts.setdefault(self.s.tts_backend, {})
        own["consent"] = bool(self.consent_var.get())
        if self.s.tts_backend == "openai_compat":   # the consent is for the server named in the launcher right now
            name, cfg = tts_backends.config(self.s)
            own["endpoint"] = tts_backends.create(name, cfg)._base() if own["consent"] else ""
            self.fill_backend_box()   # show the address the consent was just given for
        self.s.save()
        self.health_check()

    def _reconnect(self):
        self.engine.voices.available = set()
        self.refresh_voices()
        self.health_check()

    def apply_connection(self):
        values = {key: var.get().strip() for key, var in self.backend_vars.items()}
        if values:
            self.s.tts.setdefault(self.s.tts_backend, {}).update(values)
        if self.dir_var.get().strip() != self.s.events_dir:
            self.s.events_dir = self.dir_var.get().strip()
            self.engine.follower = Follower(self.s.events_dir)
        self.s.save()
        self.fill_backend_box()   # the address and key may have changed in the launcher meanwhile
        self._reconnect()
        self.append_log(_("beállítások mentve"))

    def health_check(self):
        def work():
            try:
                h = self.engine.tts.health()
                self.q.put(("health", True, _("{device}, {n} hang").format(device=h.get("device", "?"), n=len(h.get("voices", [])))))
            except tts_backends.ConsentRequired:
                self.q.put(("health", False, _("hozzájárulás kell (Beállítások)")))
            except Exception as e:
                self.q.put(("health", False, str(e)[:60]))
        threading.Thread(target=work, daemon=True).start()

    def health_loop(self):
        self.health_check()
        self.root.after(10000, self.health_loop)

    # ---------------- queue from engine threads ----------------

    def drain(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "log":
                    self.append_log(msg[1], stamp=False)
                elif msg[0] == "speaking":
                    label, voice, effect, text = msg[1]
                    if text is None:
                        self.who_lbl.configure(text="-" if not self.s.paused else _("szünet"))
                        self.text_lbl.configure(text="")
                    else:
                        self.who_lbl.configure(text=f"{label}  ({voice}{' + ' + effect if effect else ''})")
                        self.text_lbl.configure(text=text)
                elif msg[0] == "health":
                    ok, info = msg[1], msg[2]
                    self.server_lbl.configure(text=(_("Szerver: rendben, ") if ok else _("Szerver: NEM ELÉRHETŐ - ")) + info,
                                              text_color=OK_FG if ok else ERROR_FG)
                elif msg[0] == "voices":
                    self.voice_list = msg[1]
                    self.fill_voice_widgets()
        except queue.Empty:
            pass
        follower = self.engine.follower
        if follower and follower.path:
            self.file_lbl.configure(text=_("Játék: {name}").format(name=follower.path.name))
        self.rot_now_lbl.configure(text=_("Most: {deg}°").format(deg=self.map_win.view_rot) if self.map_win is not None
                                   else _("Most: a térkép ablak zárva"))
        self.narr_now_lbl.configure(text=_("Most: {name}").format(name=LANGUAGES[self.engine.narrator.lang]))
        self.root.after(100, self.drain)

    def append_log(self, line, stamp=True):
        if stamp:
            line = f"{time.strftime('%H:%M:%S')} {line}"
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 500:
            self.log.delete("1.0", "100.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def on_close(self):
        if self.map_win is not None:
            self.s.map_geometry = self.map_win.window_geometry()
            self.map_win.alive = False
        self.stop_3d()
        set_auto_continue(self.s.events_dir, False)
        self.s.save()
        self.engine.stop()
        self.root.destroy()


def main():
    if sys.platform == "win32":   # own taskbar group and icon instead of pythonw.exe's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    root = ctk.CTk()
    if APP_ICON.is_file():
        root.iconbitmap(default=str(APP_ICON))   # also the map window's
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
