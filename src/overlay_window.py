"""Her zaman ustte duran yari saydam pencere (tkinter).

Yalnizca cizer ve fareyi dinler; neyin gosterilecegine ``overlay`` karar verir.
Klavye odagini almaz: terminalde yazarken degisim gelirse yazi bolunmez.

Windows'a ozgu ayarlar (odak, yuvarlak kose, DPI, tek kopya) ``os.name`` ile
ayrilir; baska sistemde duz bir ust pencere olarak calisir.
"""

import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import webbrowser

from . import fsutil
from . import i18n
from . import overlay
from . import render
from . import server

WINDOWS = os.name == "nt"

TICK_MS = 150

#: Dururken arkasi secilsin, yeni degisimde ve fare ustundeyken net okunsun.
ALPHA_CALM = 0.80
ALPHA_ACTIVE = 0.96

#: Fare bu kadar tur ust uste icerideyse/disaridaysa acilir/kapanir (titremesin).
HOVER_TICKS = 2

MAX_ROWS = 8
TITLE_LIMIT = 52

BG, INK, MUTE, LINE = "#0F172A", "#E2E8F0", "#94A3B8", "#263449"
COLORS = {"permission": "#F59E0B", "waiting": "#FCD34D", "running": "#60A5FA",
          "done": "#4ADE80"}
FONT = "Segoe UI" if WINDOWS else "TkDefaultFont"


def state_path():
    """Pencere konumu. ``~/.claude`` baska makinelere esitlenebildigi icin orada degil."""
    base = (os.environ.get("LOCALAPPDATA") if WINDOWS else os.environ.get("XDG_DATA_HOME"))
    base = base or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "nobet", "overlay.json")


def load_position(path=None):
    """Kayitli ``(ust kenarin orta noktasi x, y)``; yoksa ya da bozuksa ``None``."""
    try:
        with open(path or state_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        x, y = data["x"], data["y"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return (x, y) if type(x) is int and type(y) is int else None


def save_position(x, y, path=None):
    path = path or state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fsutil.atomic_write_text(path, json.dumps({"x": x, "y": y}) + "\n")
    except OSError:
        pass  # konum hatirlanmasa da pencere calisir


def place(center_x, top, width, height, area):
    """Pencerenin sol ust kosesi; ``area`` = ``(x, y, en, boy)`` disina tasmaz."""
    left, upper, wide, high = area
    x = max(left, min(center_x - width // 2, left + wide - width))
    y = max(upper, min(top, upper + high - height))
    return x, y


def shorten(text, limit=TITLE_LIMIT):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def single_instance(name="Local\\nobet-overlay"):
    """Ikinci kopyayi engelleyen adli kilit; zaten aciksa ``None``."""
    if not WINDOWS:
        return True
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, False, name)
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        return handle
    kernel.CloseHandle(handle)  # acik kalirsa kilit, sahibi kapansa da yasar
    return None


def open_board(port, sid=None):
    """Panoyu acar; sunucu kapaliysa kendi (kucultulmus) konsolunda baslatir."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
    except OSError:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # pythonw ile acildiysak sunucu konsollu python'la baslasin; Ctrl+C ile kapanir.
        python = os.path.join(os.path.dirname(sys.executable), "python.exe")
        extra = {}
        if WINDOWS:
            info = subprocess.STARTUPINFO()
            info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            info.wShowWindow = 7  # SW_SHOWMINNOACTIVE
            extra = {"creationflags": subprocess.CREATE_NEW_CONSOLE, "startupinfo": info}
        subprocess.Popen([python if WINDOWS else sys.executable, "-m", "src", "serve",
                          "--open", "--port", str(port)], cwd=root, **extra)
        return
    webbrowser.open("http://127.0.0.1:%d/%s" % (port, "#s-" + sid if sid else ""))


class Window:
    def __init__(self, tk, feed, lang, port, quit_key="ov_quit"):
        self.quit_key = quit_key
        self.tk, self.feed, self.lang, self.port = tk, feed, lang, port
        self.tracker = overlay.Tracker()
        self.version = None
        self.loaded = False
        self.expanded = False
        self._hover = 0
        self._drag = None
        self._drawn = None

        self.root = root = tk.Tk()
        root.withdraw()
        root.title("Nöbet")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", ALPHA_CALM)
        root.configure(bg=BG)
        self.unit = root.winfo_fpixels("1i") / 96.0
        self.body = tk.Frame(root, bg=BG, padx=self.px(12), pady=self.px(6))
        self.body.pack()
        self.area = self._screen()
        self.anchor = load_position() or (root.winfo_screenwidth() // 2, self.px(8))

        self.draw()
        root.update_idletasks()
        self._native()
        root.deiconify()
        self.tick()

    def px(self, value):
        return int(round(value * self.unit))

    def t(self, key, **kw):
        return i18n.text(self.lang, key, **kw)

    # ---- Windows ----
    def _screen(self):
        """Butun ekranlari kapsayan alan."""
        if WINDOWS:
            metric = ctypes.windll.user32.GetSystemMetrics
            return tuple(metric(i) for i in (76, 77, 78, 79))
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _native(self):
        if not WINDOWS:
            return
        user = ctypes.WinDLL("user32")
        user.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        handle = int(self.root.wm_frame(), 16)
        # Odak alma (NOACTIVATE), gorev cubugunda ve Alt+Tab'da gorunme (TOOLWINDOW).
        style = user.GetWindowLongPtrW(handle, -20) | 0x08000000 | 0x00000080
        user.SetWindowLongPtrW(handle, -20, style)
        try:  # yuvarlak kose: Windows 11; eskisinde sessizce koseli kalir
            corner = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(handle), 33, ctypes.byref(corner), 4)
        except (OSError, AttributeError):
            pass

    # ---- dongu ----
    def tick(self):
        now = time.monotonic()
        version, rows, hosts = self.feed.snapshot()
        if rows is not None and version != self.version:
            self.version, self.loaded = version, True
            if self.tracker.update(rows, hosts, now):
                self.root.attributes("-topmost", True)
                self.root.lift()
        self._track_hover()
        self.draw(now)
        self.root.after(TICK_MS, self.tick)

    def _track_hover(self):
        if self._drag:
            return
        x, y = self.root.winfo_pointerxy()
        left, top = self.root.winfo_rootx(), self.root.winfo_rooty()
        inside = (left <= x < left + self.root.winfo_width()
                  and top <= y < top + self.root.winfo_height())
        self._hover = self._hover + 1 if inside != self.expanded else 0
        if self._hover >= HOVER_TICKS:
            self.expanded, self._hover = inside, 0

    # ---- cizim ----
    def content(self, now):
        """Cizilecek her sey duz veri olarak; degismediyse yeniden cizilmez."""
        if self.feed.error:
            header = [(self.t("ov_error", error=shorten(self.feed.error, 70)), COLORS["permission"])]
        elif not self.loaded:
            header = [(self.t("ov_loading"), MUTE)]
        else:
            header = [("%d %s" % (n, self.t("ov_" + state)), COLORS[state])
                      for state, n in self.tracker.counts()] or [(self.t("ov_calm"), MUTE)]
        rows = self.tracker.visible(now, self.expanded)
        lines = []
        for row in rows[:MAX_ROWS]:
            where = render.project_label(row)
            if row.get("host"):
                where += " @ " + row["host"]
            if self.expanded:
                where += " · " + i18n.age(row["idle_seconds"], self.lang)
            lines.append((row["host"], row["sid"], row["event_at"], row["live"],
                          self.t("state_" + row["live"]),
                          shorten(row.get("title") or row.get("last_prompt")
                                  or self.t("untitled")), where))
        return header, lines, max(0, len(rows) - MAX_ROWS), self.expanded

    def draw(self, now=None):
        now = time.monotonic() if now is None else now
        content = self.content(now)
        active = self.expanded or self.tracker.fresh(now)
        if (content, active) == self._drawn:
            return
        if self._drag:
            return  # suruklerken altindaki parcayi yok etme
        self._drawn = (content, active)
        header, lines, hidden, expanded = content
        for child in self.body.winfo_children():
            child.destroy()

        bar = self._frame(self.body)
        bar.pack()
        for index, (text, color) in enumerate(header):
            if index:
                self._label(bar, "·", LINE).pack(side="left", padx=self.px(6))
            self._label(bar, "●", color, 7).pack(side="left", padx=(0, self.px(5)))
            self._label(bar, text, INK).pack(side="left")

        rows = {(r["host"], r["sid"]): r for r in self.tracker.rows}
        if lines:
            table = self._frame(self.body)
            table.pack(fill="x", pady=(self.px(5), 0))
            table.columnconfigure(1, weight=1)
        for index, (host, sid, _at, state, label, title, where) in enumerate(lines):
            row = rows[(host, sid)]
            cells = [self._label(table, label, COLORS.get(state, MUTE), 9, True),
                     self._label(table, title, INK),
                     self._label(table, where, MUTE, 8)]
            for column, cell in enumerate(cells):
                cell.grid(row=index, column=column, sticky="w", pady=self.px(1),
                          padx=(0, self.px(12)))
                self._click(cell, lambda _e, s=sid: open_board(self.port, s))
            if not expanded:
                close = self._label(table, "✕", MUTE, 8)
                close.grid(row=index, column=3, sticky="e")
                self._click(close, lambda _e, r=row: self.tracker.dismiss(r))
        if hidden:
            self._label(self.body, self.t("ov_more", count=hidden), MUTE, 8).pack(anchor="w")
        if expanded:
            foot = self._frame(self.body)
            foot.pack(fill="x", pady=(self.px(6), 0))
            board = self._label(foot, self.t("ov_open"), COLORS["running"], 9)
            board.pack(side="left")
            self._click(board, lambda _e: open_board(self.port))
            leave = self._label(foot, self.t(self.quit_key), MUTE, 9)
            leave.pack(side="right")
            self._click(leave, lambda _e: self.root.destroy())

        self._draggable(self.body)
        self.root.attributes("-alpha", ALPHA_ACTIVE if active else ALPHA_CALM)
        self.root.update_idletasks()
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        x, y = place(self.anchor[0], self.anchor[1], width, height, self.area)
        self.root.geometry("%dx%d+%d+%d" % (width, height, x, y))

    def _frame(self, parent):
        return self.tk.Frame(parent, bg=BG)

    def _label(self, parent, text, color, size=10, bold=False):
        return self.tk.Label(parent, text=text, fg=color, bg=BG, bd=0, padx=0, pady=0,
                             font=(FONT, size, "bold" if bold else "normal"))

    def _click(self, widget, action):
        widget.configure(cursor="hand2")
        widget.bind("<ButtonRelease-1>", action)

    # ---- surukleme ----
    def _draggable(self, widget):
        """Tiklanabilir parcalar disinda her yerden tasinir."""
        if not widget.bind("<ButtonRelease-1>"):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)
        for child in widget.winfo_children():
            self._draggable(child)

    def _drag_start(self, event):
        self._drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            self.root.geometry("+%d+%d" % (event.x_root - self._drag[0],
                                           event.y_root - self._drag[1]))

    def _drag_end(self, _event):
        if not self._drag:
            return
        self._drag = None
        self.anchor = (self.root.winfo_x() + self.root.winfo_width() // 2,
                       self.root.winfo_y())
        save_position(*self.anchor)


def run(hours=None, port=server.DEFAULT_PORT, lang=None, wait=0, quit_key="ov_quit",
        fleet=None):
    """``wait``: baska bir pencere aciksa cikmak yerine bu aralikla (sn) sirasini bekler."""
    lang = i18n.normalize(lang) or i18n.detect_default()
    lock = single_instance()
    while lock is None and wait:
        time.sleep(wait)
        lock = single_instance()
    if lock is None:
        print(i18n.text(lang, "cli_ov_running"))
        return 1
    if WINDOWS:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # yoksa yazi bulanik
        except (OSError, AttributeError):
            pass
    feed = overlay.Feed(hours, remote_fleet=fleet)
    try:
        import tkinter  # sunucusuz/ekransiz Linux'ta kurulu olmayabilir
        window = Window(tkinter, feed, lang, port, quit_key)
    except (ImportError, RuntimeError) as exc:
        print(i18n.text(lang, "cli_ov_no_display", error=exc))
        return 1
    except tkinter.TclError as exc:
        print(i18n.text(lang, "cli_ov_no_display", error=exc))
        return 1
    feed.start()
    try:
        window.root.mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        feed.stop()
    return 0
