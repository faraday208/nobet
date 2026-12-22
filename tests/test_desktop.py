"""Kurulum testleri: gercek program klasorune ve kayit defteri anahtarlarina dokunmaz."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from src import desktop, i18n

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOWS = os.name == "nt"


class MessageTests(unittest.TestCase):
    def test_notWindows_setupSaysSoAndFails(self):
        with mock.patch.object(desktop, "winreg", None), mock.patch("builtins.print") as out:
            self.assertEqual(1, desktop.setup("tr"))
            self.assertFalse(desktop.Installation().installed())
        out.assert_called_once_with(i18n.text("tr", "cli_app_windows"))

    def test_storePython_isRefused(self):
        path = "C:\\Users\\x\\AppData\\Local\\Microsoft\\WindowsApps\\python.exe"
        with mock.patch.object(desktop, "winreg", object()), \
                mock.patch.object(desktop.sys, "executable", path):
            self.assertEqual(i18n.text("en", "cli_app_store_python"), desktop._blocked("en"))

    def test_launcher_isValidPython(self):
        compile(desktop.LAUNCHER_CODE, desktop.LAUNCHER, "exec")


@unittest.skipUnless(WINDOWS, "Windows kurulumu")
class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nobet-kur-")
        self.registry = "Software\\NobetTest-%d" % os.getpid()
        self.place = desktop.Installation(
            os.path.join(self.dir, "Program Files", "Nobet"),
            os.path.join(self.dir, "Menü", "Nöbet.lnk"), self.registry)
        self.settings = os.path.join(self.dir, "settings.json")
        for patcher in (mock.patch.object(desktop.installer, "settings_path",
                                          lambda: self.settings),
                        mock.patch.object(desktop.Installation, "running", lambda _self: [])):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self._drop, self.registry)
        self.addCleanup(os.chdir, os.getcwd())

    def _drop(self, key):
        reg = desktop.winreg
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, key) as handle:
                names = [reg.EnumKey(handle, i) for i in range(reg.QueryInfoKey(handle)[0])]
        except FileNotFoundError:
            return
        for name in names:
            self._drop(key + "\\" + name)
        reg.DeleteKey(reg.HKEY_CURRENT_USER, key)

    def _approve(self, first_byte):
        reg = desktop.winreg
        with reg.CreateKey(reg.HKEY_CURRENT_USER, self.place.approved_key) as handle:
            reg.SetValueEx(handle, desktop.VALUE, 0, reg.REG_BINARY, bytes([first_byte]) + b"\0" * 11)

    def test_install_writesProgramShortcutAndEntries(self):
        self.assertFalse(self.place.installed())
        self.assertTrue(self.place.install(ROOT))
        self.assertTrue(self.place.installed())
        for name in ("src/cli.py", "src/templates/board.js", "src/templates/nobet.ico",
                     "hooks/session-log.ps1", "LICENSE"):
            self.assertTrue(os.path.isfile(os.path.join(self.place.target, name)), name)
        self.assertFalse(os.path.exists(os.path.join(self.place.target, "src", "__pycache__")))
        self.assertFalse(os.path.exists(self.place.target + ".new"))
        self.assertTrue(os.path.isfile(self.place.shortcut))
        run = self.place._read(self.place.run_key, desktop.VALUE)
        self.assertEqual('"%s" "%s" --background' % (self.place.python, self.place.launcher), run)
        self.assertEqual("Nöbet", self.place._read(self.place.uninstall_key, "DisplayName"))
        self.assertIn("--uninstall", self.place._read(self.place.uninstall_key, "UninstallString"))
        # Kopya kendi basina yuklenir (calisma dizininden ve depodan bagimsiz).
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from src import desktop, "
                "overlay_window; print(desktop.__file__)")
        out = subprocess.run([sys.executable, "-c", code, self.place.target], cwd=self.dir,
                             stdout=subprocess.PIPE, check=True).stdout.decode()
        self.assertIn(os.path.join("Nobet", "src"), out)

    def test_update_keepsStartupChoiceAndDropsStaleFiles(self):
        with mock.patch.object(desktop.Installation, "_make_shortcut"):
            self.place.install(ROOT)
            self.place.set_startup(False)
            stale = os.path.join(self.place.target, "src", "eski.py")
            open(stale, "w").close()
            self.assertFalse(self.place.install(ROOT))
        self.assertFalse(self.place.startup_enabled())
        self.assertFalse(os.path.exists(stale))

    def test_startup_followsTaskManagerSwitch(self):
        self.assertFalse(self.place.startup_enabled())
        self.place.set_startup(True)
        self.assertTrue(self.place.startup_enabled())
        self._approve(3)  # Gorev Yoneticisi: devre disi
        self.assertFalse(self.place.startup_enabled())
        self.place.set_startup(True)
        self.assertTrue(self.place.startup_enabled())
        self._approve(2)
        self.assertTrue(self.place.startup_enabled())

    def test_uninstall_removesOnlyItsOwnThings(self):
        with mock.patch.object(desktop.Installation, "_make_shortcut"):
            self.place.install(ROOT)
        mine = os.path.join(self.place.target, "notum.txt")
        open(mine, "w").close()
        self.place.uninstall()
        self.assertEqual(["notum.txt"], os.listdir(self.place.target))
        self.assertFalse(self.place.startup_enabled())
        self.assertIsNone(self.place._read(self.place.uninstall_key, "DisplayName"))
        os.remove(mine)
        self.place.uninstall()  # ikinci kez de hatasiz
        self.assertFalse(os.path.exists(self.place.target))

    def test_uninstall_removesHookOnlyWhenItPointsHere(self):
        for script, removed in ((os.path.join(self.place.target, "hooks", "session-log.ps1"), 1),
                                ("C:\\Workspace\\nobet\\hooks\\session-log.ps1", 0)):
            with open(self.settings, "w", encoding="utf-8") as fh:
                json.dump({"hooks": {"Stop": [{"hooks": [{"command": '"%s"' % script}]}]}}, fh)
            with mock.patch.object(desktop.installer, "uninstall") as call:
                self.place.uninstall()
            self.assertEqual(removed, call.call_count, script)


@unittest.skipUnless(WINDOWS, "Windows sureci")
class RunningTests(unittest.TestCase):
    def test_stop_endsOnlyProcessesOfThisInstallation(self):
        folder = tempfile.mkdtemp(prefix="nobet-surec-")
        self.addCleanup(shutil.rmtree, folder, True)
        place = desktop.Installation(os.path.join(folder, "Nobet"))
        os.makedirs(place.target)
        other = os.path.join(folder, "baska.pyw")
        for path in (place.launcher, other):
            with open(path, "w") as fh:
                fh.write("import time; time.sleep(60)")
        ours, theirs = [subprocess.Popen([sys.executable, p]) for p in (place.launcher, other)]
        try:
            place.stop()
            ours.wait(10)
            self.assertIsNone(theirs.poll())
        finally:
            for proc in (ours, theirs):
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    unittest.main()
