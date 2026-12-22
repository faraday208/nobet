"""Windows'a kurulum ve kurulu programin kendisi.

Kurulum exe degildir: kaynak ``%LOCALAPPDATA%\\Programs\\Nobet`` altina kopyalanir ve
bilgisayardaki ``pythonw`` ile konsolsuz calisir. Yonetici izni gerekmez; yazilan her
sey kullanicinin kendi alanindadir:

* program klasoru (:data:`ENTRIES` ve ``Nobet.pyw``),
* Baslat menusu kisayolu,
* ``HKCU`` altinda "Yuklu uygulamalar" kaydi ve oturum acilisi kaydi.

Kullanici verisi (``~/.claude/nobet-*.json``, ``%LOCALAPPDATA%\\nobet``) baska yerdedir;
kaldirma ona dokunmaz. Kurulu program masaustu penceresiyle sunucuyu tek surecte tutar.
"""

import ctypes
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

try:
    import winreg
except ImportError:  # Windows degil
    winreg = None

from . import __version__
from . import i18n
from . import install as installer
from . import remote
from . import server

TITLE = "Nöbet"
PUBLISHER = "Ahmet Faruk Alaçam"
LAUNCHER = "Nobet.pyw"

#: Program klasorune kopyalananlar; kaldirma da yalnizca bunlari siler.
ENTRIES = ("src", "hooks", "LICENSE")

_CURRENT = r"Software\Microsoft\Windows\CurrentVersion"
VALUE = "Nobet"

#: Port ya da pencere kilidi baska bir Nobet'teyse bu aralikla yeniden denenir.
RETRY_SECONDS = 5

LAUNCHER_CODE = '''"""Nobet'i konsolsuz baslatir (kurulum yazdi)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import desktop  # noqa: E402

sys.exit(desktop.main(sys.argv[1:]))
'''


def _powershell(script, **values):
    """Betigi calistirir; veri ortam degiskeniyle gider, tirnak sorunu cikmaz."""
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference='Stop';" + script],
        env=dict(os.environ, **values), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=60, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout.decode("ascii", "ignore")


def _retry(action, *args):
    """Virus tarayicisi yeni dosyayi kisa sure acik tutabilir."""
    for attempt in range(20):
        try:
            return action(*args)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def _remove(path):
    if os.path.isdir(path):
        _retry(shutil.rmtree, path)
    elif os.path.exists(path):
        _retry(os.remove, path)


class Installation:
    """Bu kullanicinin kurulumu. Yollar testte degistirilebilir."""

    def __init__(self, target=None, shortcut=None, registry=_CURRENT, python=None):
        self.target = target or os.path.join(
            os.environ.get("LOCALAPPDATA", ""), "Programs", "Nobet")
        self.shortcut = shortcut or os.path.join(
            os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu",
            "Programs", TITLE + ".lnk")
        self.run_key = registry + r"\Run"
        self.approved_key = registry + r"\Explorer\StartupApproved\Run"
        self.uninstall_key = registry + r"\Uninstall\Nobet"
        self.python = python or os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        self.launcher = os.path.join(self.target, LAUNCHER)
        self.icon = os.path.join(self.target, "src", "templates", "nobet.ico")

    def installed(self):
        return winreg is not None and os.path.isfile(self.launcher)

    def command(self, *flags):
        return " ".join(['"%s" "%s"' % (self.python, self.launcher)] + list(flags))

    # ---- kayit defteri ----
    def _read(self, key, name):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                return winreg.QueryValueEx(handle, name)[0]
        except OSError:
            return None

    def _delete_value(self, key, name):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0,
                                winreg.KEY_SET_VALUE) as handle:
                winreg.DeleteValue(handle, name)
        except FileNotFoundError:
            pass

    def startup_enabled(self):
        """Oturum acilisinda baslar mi; Gorev Yoneticisi'nden kapatilmissa hayir."""
        if winreg is None or not self._read(self.run_key, VALUE):
            return False
        approved = self._read(self.approved_key, VALUE)
        return not (isinstance(approved, bytes) and approved and approved[0] & 1)

    def set_startup(self, enabled):
        # Gorev Yoneticisi'ndeki "devre disi" isareti kalirsa Run kaydi ise yaramaz.
        self._delete_value(self.approved_key, VALUE)
        if not enabled:
            return self._delete_value(self.run_key, VALUE)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.run_key) as handle:
            winreg.SetValueEx(handle, VALUE, 0, winreg.REG_SZ, self.command("--background"))

    def _register(self):
        size = sum(os.path.getsize(os.path.join(folder, name))
                   for folder, _, names in os.walk(self.target) for name in names)
        values = {
            "DisplayName": TITLE, "DisplayVersion": __version__, "Publisher": PUBLISHER,
            "InstallLocation": self.target, "DisplayIcon": self.icon,
            "UninstallString": self.command("--uninstall"),
            "QuietUninstallString": self.command("--uninstall", "--quiet"),
            "NoModify": 1, "NoRepair": 1, "EstimatedSize": size // 1024,
        }
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.uninstall_key) as handle:
            for name, value in values.items():
                kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
                winreg.SetValueEx(handle, name, 0, kind, value)

    # ---- dosyalar ----
    def _copy(self, source):
        """Once yana kopyalar, sonra yerine koyar: yarida kalan kopya eskisini bozmaz."""
        stage = self.target + ".new"
        _remove(stage)
        os.makedirs(stage)
        for name in ENTRIES:
            origin = os.path.join(source, name)
            if os.path.isdir(origin):
                shutil.copytree(origin, os.path.join(stage, name),
                                ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy2(origin, stage)
        with open(os.path.join(stage, LAUNCHER), "w", encoding="utf-8") as fh:
            fh.write(LAUNCHER_CODE)
        os.makedirs(self.target, exist_ok=True)
        for name in ENTRIES + (LAUNCHER,):
            _remove(os.path.join(self.target, name))
            _retry(os.replace, os.path.join(stage, name), os.path.join(self.target, name))
        os.rmdir(stage)

    def _make_shortcut(self):
        os.makedirs(os.path.dirname(self.shortcut), exist_ok=True)
        # WScript.Shell dosya adini ANSI'ye cevirir; "ö" icin once duz adla yazilir.
        plain = os.path.join(tempfile.gettempdir(), "nobet-%d.lnk" % os.getpid())
        _powershell(
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:NOBET_LNK);"
            "$s.TargetPath=$env:NOBET_PY;$s.Arguments='\"'+$env:NOBET_APP+'\"';"
            "$s.WorkingDirectory=$env:NOBET_DIR;$s.IconLocation=$env:NOBET_ICO;$s.Save()",
            NOBET_LNK=plain, NOBET_PY=self.python, NOBET_APP=self.launcher,
            NOBET_DIR=os.path.expanduser("~"), NOBET_ICO=self.icon)
        shutil.move(plain, self.shortcut)

    # ---- surec ----
    def running(self):
        """Yalnizca kurulu kopyadan calisan surecler; klondan acilanlara dokunulmaz."""
        out = _powershell(
            "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object "
            "{$_.CommandLine -and $_.CommandLine.ToLower().Contains("
            "$env:NOBET_APP.ToLower())} | ForEach-Object {$_.ProcessId}",
            NOBET_APP=self.launcher)
        return [int(pid) for pid in out.split() if int(pid) != os.getpid()]

    def stop(self):
        for pid in self.running():
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass  # bu arada kapandi

    def start(self, *flags):
        # Calisma dizini program klasoru olsaydi acikken klasor silinemezdi.
        subprocess.Popen([self.python, self.launcher] + list(flags),
                         cwd=os.path.expanduser("~"), close_fds=True)

    # ---- kur / kaldir ----
    def install(self, source=None):
        """Kurar ya da gunceller. Guncellemede acilis secimi korunur."""
        source = source or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        startup = self.startup_enabled() if self.installed() else True
        self.stop()
        if os.path.normcase(source) != os.path.normcase(self.target):
            self._copy(source)
        self._make_shortcut()
        self._register()
        self.set_startup(startup)
        return startup

    def owns_hook(self):
        """Claude Code hook'u kurulu kopyanin betigini mi cagiriyor?"""
        try:
            with open(installer.settings_path(), encoding="utf-8-sig") as fh:
                text = json.dumps(json.load(fh), ensure_ascii=False)
        except (OSError, ValueError):
            return False
        own = json.dumps(os.path.join(self.target, "hooks"), ensure_ascii=False)[1:-1]
        return own.lower() in text.lower()

    def uninstall(self):
        """Kurulumun yazdiklarini siler; ayarlara ve kayitlara dokunmaz."""
        self.stop()
        if self.owns_hook():  # betigi silinen hook her olayda hata verirdi
            installer.uninstall()
        self.set_startup(False)
        _remove(self.shortcut)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.uninstall_key)
        except FileNotFoundError:
            pass
        os.chdir(tempfile.gettempdir())
        for name in ENTRIES + (LAUNCHER,):
            _remove(os.path.join(self.target, name))
        try:
            _retry(os.rmdir, self.target)
        except OSError:
            pass  # yok ya da icinde bize ait olmayan bir sey var


# ---- komut satiri ----
def _blocked(lang):
    if winreg is None:
        return i18n.text(lang, "cli_app_windows")
    if "\\windowsapps\\" in sys.executable.lower():
        # Store Python'u AppData ve kayit defteri yazimlarini kendi kutusuna yonlendirir.
        return i18n.text(lang, "cli_app_store_python")
    return None


def setup(lang):
    problem = _blocked(lang)
    if problem:
        print(problem)
        return 1
    place = Installation()
    startup = place.install()
    place.start()
    print(i18n.text(lang, "cli_app_installed", path=place.target))
    print(i18n.text(lang, "cli_app_startup_on" if startup else "cli_app_startup_off"))
    return 0


def remove_app(lang):
    place = Installation()
    if not place.installed():
        print(i18n.text(lang, "cli_app_missing"))
        return 1
    place.uninstall()
    print(i18n.text(lang, "cli_app_removed"))
    return 0


# ---- kurulu program ----
def _message(text, flags):
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags | 0x10000)  # one gel


def _uninstall_dialog(lang, quiet):
    if not quiet and _message(i18n.text(lang, "cli_app_confirm"), 0x24) != 6:  # Evet/Hayir
        return 1
    Installation().uninstall()
    if not quiet:
        _message(i18n.text(lang, "cli_app_removed"), 0x40)
    return 0


def _open_board(port, seconds=15):
    import socket
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            break
        except OSError:
            time.sleep(0.2)
    webbrowser.open("http://127.0.0.1:%d/" % port)


def _serve(port, lang, scans):
    """Sunucuyu acar; port baska bir Nobet'teyse bosalmasini bekler."""
    while True:
        app = server.default_app(None, lang, server.prefs.load(), scans.reader)
        app.on_demand = True

        def install_hook(alias, python):
            scans.forget(alias)
            return remote.install_hook(alias, python)

        app.remote_install_fn = install_hook
        try:
            httpd = server.make_server(app, port)
            break
        except OSError:
            time.sleep(RETRY_SECONDS)
    threading.Thread(target=app.loop, daemon=True).start()
    httpd.serve_forever()


def _log_to_file():
    """pythonw'da stdout/stderr yoktur; hatalar kaybolmasin."""
    from . import overlay_window
    path = os.path.join(os.path.dirname(overlay_window.state_path()), "nobet.log")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sys.stdout = sys.stderr = open(path, "w", encoding="utf-8", buffering=1)


def main(argv, port=server.DEFAULT_PORT):
    from . import overlay_window
    lang = i18n.detect_default()
    if "--uninstall" in argv:
        return _uninstall_dialog(lang, "--quiet" in argv)
    background = "--background" in argv
    lock = overlay_window.single_instance("Local\\nobet-app")
    if lock is None:  # zaten acik: kisayol yalnizca panoyu gosterir
        if not background:
            _open_board(port)
        return 0
    _log_to_file()
    # Pencere uzak makineleri zaten 10 sn'de bir tarar; pano o sonucu kullanir.
    scans = remote.SharedScans(local_scan=lambda *a, **k: [], local_hook=lambda: True)
    threading.Thread(target=_serve, args=(port, lang, scans), daemon=True).start()
    if not background:
        threading.Thread(target=_open_board, args=(port,), daemon=True).start()
    return overlay_window.run(port=port, lang=lang, wait=RETRY_SECONDS,
                              quit_key="ov_quit_app", fleet=scans.writer)
