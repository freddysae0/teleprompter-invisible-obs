"""
Teleprompter invisible para OBS.

La ventana se marca con SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE):
tú la ves en tu monitor, pero OBS (captura de pantalla, de ventana o de juego),
las capturas de pantalla y las videollamadas no la ven.

Lanzar:  doble clic en "Teleprompter.bat" (o: pyw teleprompter.pyw [ruta\\guion.md])
Teclas:  pulsa H dentro de la ventana para ver la ayuda.
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(HERE, "settings.json")

user32 = ctypes.windll.user32
WDA_NONE = 0x0
WDA_MONITOR = 0x1
WDA_EXCLUDEFROMCAPTURE = 0x11

DEFAULTS = {
    "geometry": "760x900+60+60",
    "font_size": 30,
    "speed": 40,          # píxeles por segundo
    "alpha": 0.88,
    "marker": 0.30,       # altura de la línea de lectura (fracción de la ventana)
    "last_file": "",
    "width_chars": 0,     # 0 = ancho de la ventana
    # Carpeta donde buscar guiones. Vacío = la carpeta que contiene a la del teleprompter.
    "scripts_dir": "",
    "script_name": "guion.md",
}

HELP = """TECLAS (con la ventana enfocada)
  Espacio           play / pausa del auto-scroll
  ↑ / ↓  (o rueda)  MOVER el texto arriba / abajo
  ← / →             VELOCIDAD más lenta / más rápida
  PgUp / PgDn       sección anterior / siguiente
  Inicio            volver al principio
  + / −             letra más grande / más pequeña
  [ / ]             más / menos transparente
  M                 subir/bajar la línea de lectura
  L                 elegir guion
  R                 recargar el guion
  H                 mostrar / ocultar esta ayuda
  Esc               cerrar ayuda o lista · Ctrl+Q salir

TECLAS GLOBALES (funcionan aunque estés en OBS u otra app)
  Ctrl+Alt+P        play / pausa
  Ctrl+Alt+↑ / ↓    mover el texto
  Ctrl+Alt+← / →    velocidad
  Ctrl+Alt+PgUp/Dn  sección anterior / siguiente
  Ctrl+Alt+Inicio   volver al principio

El guion se recarga solo si cambias el archivo."""


# ---------------------------------------------------------------- utilidades
def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8-sig") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save_settings(s):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def scripts_dir(s):
    return s.get("scripts_dir") or os.path.dirname(HERE)


def find_scripts(s):
    """Subcarpetas con guion.md y archivos .md sueltos de scripts_dir, de Z a A
    (con carpetas tipo "12 - título" el vídeo más reciente queda arriba)."""
    root = scripts_dir(s)
    name_md = s.get("script_name") or "guion.md"
    out = []
    try:
        for name in os.listdir(root):
            full = os.path.join(root, name)
            if os.path.isdir(full):
                guion = os.path.join(full, name_md)
                if os.path.isfile(guion):
                    out.append((name, guion))
            elif name.lower().endswith(".md") and name.lower() != "readme.md":
                out.append((name, full))
    except Exception:
        pass
    out.sort(key=lambda t: t[0].lower(), reverse=True)
    return out


# ------------------------------------------------------------ teclas globales
class GlobalHotkeys(threading.Thread):
    MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
    KEYS = {
        1: (0x50, "toggle"),    # P  (Ctrl+Alt+Espacio suele estar ocupado)
        2: (0x26, "up"),        # Up
        3: (0x28, "down"),      # Down
        4: (0x25, "slower"),    # Left
        5: (0x27, "faster"),    # Right
        6: (0x21, "prev"),      # PgUp
        7: (0x22, "next"),      # PgDn
        8: (0x24, "home"),      # Home
    }

    def __init__(self, q):
        super().__init__(daemon=True)
        self.q = q
        self.failed = []

    def run(self):
        mods = self.MOD_ALT | self.MOD_CONTROL
        for hid, (vk, action) in self.KEYS.items():
            if not user32.RegisterHotKey(None, hid, mods, vk):
                self.failed.append(action)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:  # WM_HOTKEY
                act = self.KEYS.get(msg.wParam)
                if act:
                    self.q.put(act[1])


# ------------------------------------------------------------------ markdown
INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*\s][^*]*\*|_[^_\s][^_]*_)")


def render_markdown(text_widget, md):
    """Pinta el markdown en el Text con tags. Devuelve los índices de cada sección."""
    t = text_widget
    t.configure(state="normal")
    t.delete("1.0", "end")
    sections = []
    in_code = False
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            t.insert("end", line + "\n", ("code",))
            continue
        if not line.strip():
            t.insert("end", "\n", ("gap",))
            continue
        if re.match(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$", line):
            t.insert("end", "· · ·\n", ("rule",))
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = min(len(m.group(1)), 3)
            sections.append(t.index("end-1c"))
            insert_inline(t, m.group(2), (f"h{level}",))
            t.insert("end", "\n", (f"h{level}",))
            continue

        base = ()
        m = re.match(r"^\s*>\s?(.*)$", line)
        if m:
            base = ("quote",)
            line = m.group(1)

        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
        if m:
            depth = min(len(m.group(1).replace("\t", "  ")) // 2, 3)
            bullet = "•" if not m.group(2)[0].isdigit() else m.group(2)
            t.insert("end", bullet + "  ", base + (f"li{depth}", "bullet"))
            insert_inline(t, m.group(3), base + (f"li{depth}",))
            t.insert("end", "\n", base + (f"li{depth}",))
            continue

        insert_inline(t, line, base + ("p",))
        t.insert("end", "\n", base + ("p",))
    t.insert("end", "\n" * 40)  # espacio para que el final pase por la línea de lectura
    t.configure(state="disabled")
    return sections


def insert_inline(t, s, base):
    for part in INLINE_RE.split(s):
        if not part:
            continue
        if (part.startswith("**") and part.endswith("**")) or (part.startswith("__") and part.endswith("__")):
            t.insert("end", part[2:-2], base + ("bold",))
        elif part.startswith("`") and part.endswith("`"):
            t.insert("end", part[1:-1], base + ("icode",))
        elif len(part) > 2 and part[0] in "*_" and part[-1] == part[0]:
            t.insert("end", part[1:-1], base + ("italic",))
        else:
            t.insert("end", part, base)


# ----------------------------------------------------------------------- app
class Teleprompter:
    BG = "#111111"
    FG = "#f2f2f2"

    def __init__(self, path=None):
        self.s = load_settings()
        self.path = path or self.s.get("last_file") or ""
        if not os.path.isfile(self.path):
            scripts = find_scripts(self.s)
            self.path = scripts[0][1] if scripts else ""
        self.mtime = 0
        self.playing = False
        self.acc = 0.0
        self.last_tick = time.perf_counter()
        self.sections = []
        self.q = queue.Queue()
        self.capture_ok = False

        r = self.root = tk.Tk()
        r.title("Teleprompter")
        r.geometry(self.s["geometry"])
        r.configure(bg=self.BG)
        r.attributes("-topmost", True)
        r.attributes("-alpha", self.s["alpha"])
        r.minsize(300, 200)

        self.text = tk.Text(
            r, bg=self.BG, fg=self.FG, wrap="word", bd=0, highlightthickness=0,
            padx=36, pady=0, cursor="arrow", insertwidth=0, spacing2=4,
            selectbackground=self.BG, inactiveselectbackground=self.BG,
        )
        self.text.pack(fill="both", expand=True)

        self.marker = tk.Frame(r, bg="#ff4d4d", height=4)
        self.arrow = tk.Label(r, text="▶", fg="#ff4d4d", bg=self.BG, font=("Segoe UI", 14, "bold"), bd=0)

        self.status = tk.Label(r, bg="#1d1d1d", fg="#9a9a9a", anchor="w", font=("Segoe UI", 9), padx=10)
        self.status.pack(fill="x", side="bottom", before=self.text)
        self.build_toolbar()

        self.help = tk.Label(r, text=HELP, justify="left", bg="#1f1f1f", fg="#e8e8e8",
                             font=("Consolas", 12), padx=20, pady=16, bd=0)
        self.picker = None

        self.apply_fonts()
        self.bind_keys()
        r.bind("<Configure>", lambda e: self.place_marker())
        r.protocol("WM_DELETE_WINDOW", self.quit)

        r.update_idletasks()
        self.hide_from_capture()

        self.hotkeys = GlobalHotkeys(self.q)
        self.hotkeys.start()
        r.after(500, self.update_status)

        self.load()
        if not self.path:
            self.show_picker()
        self.place_marker()
        r.after(16, self.tick)
        r.after(700, self.watch_file)
        r.after(100, self.poll_hotkeys)

    # --------------------------------------------------- invisibilidad
    def hwnd(self):
        h = user32.GetParent(self.root.winfo_id())
        return h or self.root.winfo_id()

    def hide_from_capture(self):
        h = self.hwnd()
        user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
        if os.environ.get("TELEPROMPTER_VISIBLE") == "1":  # solo para depurar
            self.affinity = 0
            return
        ok = user32.SetWindowDisplayAffinity(h, WDA_EXCLUDEFROMCAPTURE)
        if not ok:  # Windows antiguo: al menos sale en negro
            user32.SetWindowDisplayAffinity(h, WDA_MONITOR)
        aff = wt.DWORD()
        user32.GetWindowDisplayAffinity(h, ctypes.byref(aff))
        self.capture_ok = aff.value == WDA_EXCLUDEFROMCAPTURE
        self.affinity = aff.value

    # --------------------------------------------------- aspecto
    def apply_fonts(self):
        fs = self.s["font_size"]
        fam = "Segoe UI"
        t = self.text
        t.configure(font=(fam, fs))
        t.tag_configure("p", font=(fam, fs))
        t.tag_configure("h1", font=(fam, int(fs * 1.25), "bold"), foreground="#ffd166", spacing1=fs, spacing3=fs // 2)
        t.tag_configure("h2", font=(fam, int(fs * 1.15), "bold"), foreground="#ffd166", spacing1=fs, spacing3=fs // 3)
        t.tag_configure("h3", font=(fam, int(fs * 1.05), "bold"), foreground="#7cc4ff", spacing1=int(fs * 1.4), spacing3=fs // 3)
        for d in range(4):
            ind = 10 + d * int(fs * 1.4)
            t.tag_configure(f"li{d}", font=(fam, fs), lmargin1=ind, lmargin2=ind + int(fs * 1.1), spacing1=fs // 4)
        t.tag_configure("bullet", foreground="#ff8c8c")
        t.tag_configure("bold", font=(fam, fs, "bold"), foreground="#ffffff")
        t.tag_configure("italic", font=(fam, fs, "italic"), foreground="#c9f2c7")
        t.tag_configure("icode", font=("Consolas", int(fs * 0.9)), foreground="#f7a6ff")
        t.tag_configure("code", font=("Consolas", int(fs * 0.75)), foreground="#bbbbbb", lmargin1=30, lmargin2=30)
        t.tag_configure("quote", foreground="#bfbfbf", lmargin1=30, lmargin2=30, font=(fam, int(fs * 0.9), "italic"))
        t.tag_configure("rule", foreground="#555555", justify="center")
        t.tag_configure("gap", font=(fam, max(6, fs // 3)))
        self.update_status()

    def place_marker(self):
        h = max(self.text.winfo_height(), 1)
        y = self.text.winfo_y() + int(h * self.s["marker"])
        self.marker.place(x=0, y=y, width=8)
        self.arrow.place(x=10, y=y - 12)
        self.marker.lift()
        self.arrow.lift()

    # --------------------------------------------------- botones
    def build_toolbar(self):
        BAR = "#1d1d1d"
        bar = tk.Frame(self.root, bg=BAR, pady=6)
        bar.pack(fill="x", side="bottom", before=self.status)

        def btn(parent, text, cmd, repeat=False, w=None, fg="#eeeeee", bg="#333333"):
            b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground="#555555",
                          activeforeground="#ffffff", relief="flat", bd=0, padx=10, pady=4,
                          font=("Segoe UI", 11, "bold"), takefocus=0, cursor="hand2")
            if w:
                b.configure(width=w)
            if repeat:
                b.configure(repeatdelay=300, repeatinterval=60)
            b.pack(side="left", padx=2)
            return b

        def group(title):
            g = tk.Frame(bar, bg=BAR)
            g.pack(side="left", padx=(10, 6))
            tk.Label(g, text=title, bg=BAR, fg="#8a8a8a", font=("Segoe UI", 9)).pack(side="top", anchor="w")
            row = tk.Frame(g, bg=BAR)
            row.pack(side="top")
            return row

        g = group("Reproducir")
        self.play_btn = btn(g, "▶  Play", self.toggle, w=8, bg="#2e7d32")

        g = group("Mover texto  (↑ ↓)")
        btn(g, "⤒", lambda: self.text.yview_moveto(0))
        btn(g, "▲ Subir", lambda: self.nudge(-1), repeat=True)
        btn(g, "▼ Bajar", lambda: self.nudge(+1), repeat=True)

        g = group("Velocidad  (← →)")
        btn(g, "−", lambda: self.speed(-5), repeat=True, w=2)
        self.speed_lbl = tk.Label(g, bg=BAR, fg="#ffd166", font=("Segoe UI", 13, "bold"), width=4)
        self.speed_lbl.pack(side="left")
        btn(g, "+", lambda: self.speed(+5), repeat=True, w=2)

        g = group("Letra  (+ −)")
        btn(g, "A−", lambda: self.font(-2))
        btn(g, "A+", lambda: self.font(+2))

        g = group("")
        btn(g, "Guion…", self.show_picker)
        btn(g, "?", self.toggle_help, w=2)

    def nudge(self, d):
        # mueve el texto ~1,5 líneas; si está en play no lo para
        step = int(self.s["font_size"] * 1.6)
        self.text.yview_scroll(d * step, "pixels")

    def update_status(self, extra=""):
        name = self.display_name() if self.path else "(sin guion: pulsa L)"
        state = "▶ PLAY" if self.playing else "❚❚ pausa"
        if hasattr(self, "play_btn"):
            self.play_btn.configure(text="❚❚  Pausa" if self.playing else "▶  Play",
                                    bg="#b23b3b" if self.playing else "#2e7d32")
            self.speed_lbl.configure(text=str(self.s["speed"]))
        demo = os.environ.get("TELEPROMPTER_VISIBLE") == "1"
        cap = "oculto a OBS ✔" if self.capture_ok else "modo demo: visible en capturas" if demo else f"¡OJO! OBS puede verlo (afinidad={getattr(self, 'affinity', '?')})"
        txt = f"{state}   ·   {cap}   ·   {name}   ·   H = todas las teclas"
        failed = getattr(getattr(self, "hotkeys", None), "failed", [])
        if failed:
            txt += "   ·   teclas globales ocupadas por otra app: " + ", ".join(failed)
        if extra:
            txt = extra + "   ·   " + txt
        self.status.configure(text=txt, fg="#9a9a9a" if (self.capture_ok or demo) else "#ff6b6b")

    # --------------------------------------------------- guion
    def load(self, keep_pos=False):
        if not self.path or not os.path.isfile(self.path):
            return
        pos = self.text.yview()[0] if keep_pos else 0.0
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                md = f.read()
            self.mtime = os.path.getmtime(self.path)
        except Exception as e:
            self.update_status(f"No pude leer el guion: {e}")
            return
        self.sections = render_markdown(self.text, md)
        self.text.yview_moveto(pos)
        self.s["last_file"] = self.path
        self.root.title(f"Teleprompter · {self.display_name()}")
        self.update_status("recargado" if keep_pos else "")

    def display_name(self):
        base = os.path.basename(self.path)
        if base == (self.s.get("script_name") or "guion.md"):
            return os.path.basename(os.path.dirname(self.path))
        return base

    def watch_file(self):
        try:
            if self.path and os.path.getmtime(self.path) != self.mtime:
                self.load(keep_pos=True)
        except Exception:
            pass
        self.root.after(700, self.watch_file)

    # --------------------------------------------------- selector de guion
    def show_picker(self):
        if self.picker:
            self.hide_picker()
            return
        self.playing = False
        scripts = find_scripts(self.s)
        f = self.picker = tk.Frame(self.root, bg="#1a1a1a")
        tk.Label(f, text="Elige guion  (↑↓ + Intro, Esc para cancelar)", bg="#1a1a1a", fg="#ffd166",
                 font=("Segoe UI", 13, "bold"), anchor="w", padx=14, pady=10).pack(fill="x")
        lb = tk.Listbox(f, bg="#1a1a1a", fg="#eeeeee", font=("Segoe UI", 14), bd=0, highlightthickness=0,
                        selectbackground="#ff4d4d", activestyle="none")
        lb.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        for name, _ in scripts:
            lb.insert("end", name)
        sel = next((i for i, (_, p) in enumerate(scripts) if p == self.path), 0)
        if scripts:
            lb.selection_set(sel)
            lb.see(sel)
        f.place(relx=0, rely=0, relwidth=1, relheight=1)
        lb.focus_set()

        def choose(_=None):
            cur = lb.curselection()
            if cur:
                self.path = scripts[cur[0]][1]
                self.hide_picker()
                self.load()
            return "break"

        lb.bind("<Return>", choose)
        lb.bind("<Double-Button-1>", choose)
        lb.bind("<Escape>", lambda e: (self.hide_picker(), "break")[1])

    def hide_picker(self):
        if self.picker:
            self.picker.destroy()
            self.picker = None
        self.root.focus_set()

    # --------------------------------------------------- scroll
    def tick(self):
        now = time.perf_counter()
        dt = min(now - self.last_tick, 0.1)
        self.last_tick = now
        if self.playing and not self.picker:
            self.acc += self.s["speed"] * dt
            n = int(self.acc)
            if n:
                self.acc -= n
                self.text.yview_scroll(n, "pixels")
        self.root.after(16, self.tick)

    def toggle(self):
        self.playing = not self.playing
        self.acc = 0
        self.update_status()

    def speed(self, d):
        self.s["speed"] = max(5, min(400, self.s["speed"] + d))
        self.update_status()

    def page(self, d):
        h = self.text.winfo_height()
        self.text.yview_scroll(int(d * h * 0.8), "pixels")

    def marker_line_index(self):
        y = int(self.text.winfo_height() * self.s["marker"])
        return self.text.index(f"@0,{y}")

    def jump_section(self, d):
        if not self.sections:
            return
        cur = self.text.index(f"@0,{int(self.text.winfo_height() * self.s['marker']) + 2}")
        curl = int(cur.split(".")[0])
        lines = [int(i.split(".")[0]) for i in self.sections]
        if d > 0:
            target = next((l for l in lines if l > curl), None)
        else:
            prev = [l for l in lines if l < curl - 1]
            target = prev[-1] if prev else lines[0]
        if target is None:
            return
        self.scroll_line_to_marker(target)

    def scroll_line_to_marker(self, line):
        # coloca la línea indicada justo bajo la línea de lectura
        self.text.see(f"{line}.0")
        self.text.update_idletasks()
        info = self.text.dlineinfo(f"{line}.0")
        if info:
            want = int(self.text.winfo_height() * self.s["marker"]) - 6
            self.text.yview_scroll(info[1] - want, "pixels")

    def font(self, d):
        top = self.text.index("@0,0")
        self.s["font_size"] = max(12, min(96, self.s["font_size"] + d))
        self.apply_fonts()
        self.text.see(top)

    def alpha(self, d):
        self.s["alpha"] = round(max(0.3, min(1.0, self.s["alpha"] + d)), 2)
        self.root.attributes("-alpha", self.s["alpha"])
        self.update_status(f"opacidad {int(self.s['alpha'] * 100)}%")

    def cycle_marker(self):
        opts = [0.2, 0.3, 0.4, 0.5]
        cur = self.s["marker"]
        self.s["marker"] = opts[(opts.index(cur) + 1) % len(opts)] if cur in opts else 0.3
        self.place_marker()

    def toggle_help(self):
        if self.help.winfo_ismapped():
            self.help.place_forget()
        else:
            self.help.place(relx=0.5, rely=0.5, anchor="center")
            self.help.lift()

    # --------------------------------------------------- teclas
    def bind_keys(self):
        r = self.root

        def k(seq, fn):
            r.bind(seq, lambda e: None if self.picker else (fn(), "break")[1])

        k("<space>", self.toggle)
        k("<Up>", lambda: self.nudge(-1))
        k("<Down>", lambda: self.nudge(+1))
        k("<Left>", lambda: self.speed(-5))
        k("<Right>", lambda: self.speed(+5))
        k("<Prior>", lambda: self.jump_section(-1))
        k("<Next>", lambda: self.jump_section(+1))
        k("<Home>", lambda: self.text.yview_moveto(0))
        for s in ("<plus>", "<equal>", "<KP_Add>"):
            k(s, lambda: self.font(+2))
        for s in ("<minus>", "<KP_Subtract>"):
            k(s, lambda: self.font(-2))
        k("<bracketleft>", lambda: self.alpha(+0.05))
        k("<bracketright>", lambda: self.alpha(-0.05))
        for c in "mM":
            k(f"<Key-{c}>", self.cycle_marker)
        for c in "hH":
            k(f"<Key-{c}>", self.toggle_help)
        for c in "rR":
            k(f"<Key-{c}>", lambda: self.load(keep_pos=True))
        for c in "lL":
            r.bind(f"<Key-{c}>", lambda e: None if self.picker else (self.show_picker(), "break")[1])
        r.bind("<Escape>", lambda e: self.help.place_forget())
        r.bind("<Control-q>", lambda e: self.quit())
        self.text.bind("<MouseWheel>", lambda e: (self.text.yview_scroll(-int(e.delta / 120 * 60), "pixels"), "break")[1])
        self.text.bind("<Control-MouseWheel>", lambda e: (self.font(2 if e.delta > 0 else -2), "break")[1])

    def poll_hotkeys(self):
        acts = {
            "toggle": self.toggle, "faster": lambda: self.speed(+5), "slower": lambda: self.speed(-5),
            "prev": lambda: self.jump_section(-1), "next": lambda: self.jump_section(+1),
            "up": lambda: self.nudge(-1), "down": lambda: self.nudge(+1),
            "home": lambda: self.text.yview_moveto(0),
        }
        try:
            while True:
                a = self.q.get_nowait()
                if a in acts and not self.picker:
                    acts[a]()
        except queue.Empty:
            pass
        self.root.after(50, self.poll_hotkeys)

    def quit(self):
        try:
            self.s["geometry"] = self.root.geometry()
        except Exception:
            pass
        save_settings(self.s)
        self.root.destroy()

    def run(self):
        self.root.focus_force()
        self.root.mainloop()


if __name__ == "__main__":
    # Nitidez en pantallas con escalado
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    Teleprompter(sys.argv[1] if len(sys.argv) > 1 else None).run()
