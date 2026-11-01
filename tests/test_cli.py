"""cli modulunun testleri. Ag kullanmaz: uzak cagrilar ``mock`` ile degistirilir."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from src import cli, install, remote
from tests.test_scan import assistant, write_jsonl


class CliTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home
        self.out = os.path.join(self.home, "pano.html")
        # Varsayilan dil makinenin dilinden gelmesin.
        patcher = mock.patch.dict(os.environ, {"NOBET_LANG": "tr"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _main(self, *argv):
        buffer = io.StringIO()
        # Hook uyarisi stderr'e gider; test ciktisina sizmasin.
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(list(argv))
        return code, buffer.getvalue()

    def test_dash_writesDashboardWithLocalSessions(self):
        write_jsonl(os.path.join(self.home, "projects", "C--Workspace-demo",
                                 "abcdef12-0000.jsonl"),
                    [{"type": "ai-title", "aiTitle": "Yerel oturum"}, assistant()])
        code, output = self._main("--out=" + self.out)
        self.assertEqual(0, code)
        self.assertIn("1 oturum", output)
        with open(self.out, encoding="utf-8") as fh:
            self.assertIn("Yerel oturum", fh.read())

    def test_watch_stopsCleanlyOnCtrlC(self):
        with mock.patch.object(cli.time, "sleep", side_effect=KeyboardInterrupt):
            code, output = self._main("--watch", "--out=" + self.out)
        self.assertEqual(0, code)
        self.assertIn("durduruldu", output)
        self.assertTrue(os.path.exists(self.out))

    @mock.patch("src.install.hook_script_path",
                return_value="/repo/klon/hooks/session-log.ps1")
    def test_localInstallStatusUninstall_roundTrip(self, _script):
        # Hook kimligi komuttaki --nobet-hook etiketinden gelir; klasor adi onemsiz.
        code, output = self._main("install")
        self.assertEqual(0, code)
        self.assertIn("Hook kuruldu", output)

        _, output = self._main("status")
        self.assertIn("Notification", output)

        code, output = self._main("uninstall")
        self.assertEqual(0, code)
        self.assertIn("Kaldırılan girdi: %d" % len(install.MANAGED_EVENTS), output)
        with open(os.path.join(self.home, "settings.json"), encoding="utf-8") as fh:
            self.assertNotIn("hooks", json.load(fh))

    def test_serve_passesPortAndHours(self):
        with mock.patch.object(cli.server, "serve", return_value=0) as serve:
            code, _ = self._main("serve", "--port=9999", "--hours=24", "--open")
        self.assertEqual(0, code)
        serve.assert_called_once_with(9999, 24, open_browser=True, verbose=False,
                                        lang="tr")

    def test_serve_withoutHoursFlag_passesNone(self):
        with mock.patch.object(cli.server, "serve", return_value=0) as serve:
            self._main("serve")
        self.assertIsNone(serve.call_args.args[1])

    def _save_settings(self, **values):
        from src import settings
        saved, errors = settings.save(values)
        self.assertEqual({}, errors)

    def test_dash_windowPriority_flagBeatsFileBeatsDefault(self):
        windows = []
        real = remote.Fleet.scan

        def spy(self_, hours, *args, **kwargs):
            windows.append(hours)
            return real(self_, hours, *args, **kwargs)

        with mock.patch.object(remote.Fleet, "scan", spy):
            self._main("--out=" + self.out)
            self._save_settings(hours=48)
            self._main("--out=" + self.out)
            self._main("--hours=6", "--out=" + self.out)
        self.assertEqual([12, 48, 6], windows)

    def test_dash_windowFromFile_showsInClock(self):
        self._save_settings(hours=48)
        self._main("--lang=en", "--out=" + self.out)
        with open(self.out, encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn("last 48 hours", page)

    def test_dash_fileMode_appliesAutoSessionsMode(self):
        path = os.path.join(self.home, "projects", "C--Workspace-demo", "otomatik-0000.jsonl")
        write_jsonl(path, [{"type": "ai-title", "aiTitle": "Gece incelemesi"},
                           dict(assistant(), entrypoint="sdk-py")])
        self._main("--out=" + self.out)
        with open(self.out, encoding="utf-8") as fh:
            self.assertIn('id="otomatik"', fh.read())
        self._save_settings(auto_sessions="hidden")
        self._main("--out=" + self.out)
        with open(self.out, encoding="utf-8") as fh:
            page = fh.read()
        self.assertNotIn('id="otomatik"', page)
        self.assertNotIn("Gece incelemesi", page)
        self._save_settings(auto_sessions="main")
        self._main("--out=" + self.out)
        with open(self.out, encoding="utf-8") as fh:
            page = fh.read()
        self.assertNotIn('id="otomatik"', page)
        self.assertIn("Gece incelemesi", page)

    def test_dash_passesFileThresholdsToFleet(self):
        self._save_settings(long_shell_min=10, long_workflow_min=300)
        seen = []

        def spy(self_, hours, host_list=None, long_thresholds=None):
            seen.append(long_thresholds)
            return [], [{"alias": "local", "label": "x", "local": True, "ok": True,
                         "count": 0, "hook": True}]

        with mock.patch.object(remote.Fleet, "scan", spy):
            self._main("--out=" + self.out)
        self.assertEqual([{"shell": 600, "agent": 600, "workflow": 18000}], seen)

    def test_watch_rereadsSettingsEachRound(self):
        windows = []
        real = remote.Fleet.scan

        def spy(self_, hours, *args, **kwargs):
            windows.append(hours)
            return real(self_, hours, *args, **kwargs)

        def sleeper(_seconds):
            if len(windows) == 1:
                self._save_settings(hours=72)
            else:
                raise KeyboardInterrupt

        with mock.patch.object(remote.Fleet, "scan", spy), \
                mock.patch.object(cli.time, "sleep", side_effect=sleeper):
            self._main("--watch", "--out=" + self.out)
        self.assertEqual([12, 72], windows)

    def test_dash_langEn_writesEnglishBoard(self):
        code, _ = self._main("--lang=en", "--out=" + self.out)
        self.assertEqual(0, code)
        with open(self.out, encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn('<html lang="en"', page)
        self.assertIn("No sessions opened in the last 12 hours.", page)

    def test_dash_nobetLangEnv_setsDefault(self):
        with mock.patch.dict(os.environ, {"NOBET_LANG": "en"}):
            code, _ = self._main("--out=" + self.out)
        self.assertEqual(0, code)
        with open(self.out, encoding="utf-8") as fh:
            self.assertIn('<html lang="en"', fh.read())

    def test_serve_passesLang(self):
        with mock.patch.object(cli.server, "serve", return_value=0) as serve:
            self._main("serve", "--lang=en")
        self.assertEqual("en", serve.call_args.kwargs["lang"])

    def test_lang_invalid_isRejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.main(["--lang=de"])

    @mock.patch("src.install.hook_script_path",
                return_value="/repo/klon/hooks/session-log.ps1")
    def test_install_langEn_printsEnglish(self, _script):
        code, output = self._main("install", "--lang", "en")
        self.assertEqual(0, code)
        self.assertIn("Hook installed: Notification", output)
        self.assertIn("Settings file", output)
        self.assertIn("Opening the /hooks menu once also works.", output)
        self.assertNotIn("kuruldu", output)

    def test_status_nobetLangEn_printsEnglish(self):
        with mock.patch.dict(os.environ, {"NOBET_LANG": "en"}):
            _, output = self._main("status")
        self.assertIn("Installed events: none", output)
        self.assertIn("(not created yet)", output)

    def test_status_turkish_usesTurkishLetters(self):
        _, output = self._main("status")
        self.assertIn("Ayar dosyası", output)
        self.assertIn("Olay günlüğü", output)
        self.assertIn("(henüz yok)", output)

    def test_status_labelsAreAligned(self):
        for lang in ("tr", "en"):
            _, output = self._main("status", "--lang=" + lang)
            columns = {line.index(": ") for line in output.splitlines() if line}
            self.assertEqual(1, len(columns), output)

    def _status(self, lang, installed):
        info = {"settings": "/s.json", "installed": list(installed),
                "events_file": "/e.jsonl", "events_exists": False}
        with mock.patch.object(install, "status", return_value=info):
            return self._main("status", "--lang=" + lang)[1]

    def test_status_none_showsNotInstalledWithCommand(self):
        self.assertIn("Durum", self._status("tr", []))
        self.assertIn("kurulu değil · kurmak için: python -m src install\n",
                      self._status("tr", []))
        self.assertIn("not installed · to install: python -m src install\n",
                      self._status("en", []))

    def test_status_partial_listsMissingEvents(self):
        events = list(install.MANAGED_EVENTS)
        for lang, word in (("tr", "eksik ("), ("en", "incomplete (")):
            output = self._status(lang, events[:-1])
            self.assertIn(word + events[-1] + ")", output)
            self.assertIn("python -m src install", output)

    def test_status_complete_showsOkWithoutCommand(self):
        output = self._status("tr", install.MANAGED_EVENTS)
        self.assertIn("Durum", output)
        self.assertIn(": tamam\n", output)
        self.assertNotIn("kurmak için", output)
        self.assertIn(": complete\n", self._status("en", install.MANAGED_EVENTS))

    def test_status_labelsAreAlignedInEveryState(self):
        events = list(install.MANAGED_EVENTS)
        for installed in ([], events[:-1], events):
            for lang in ("tr", "en"):
                output = self._status(lang, installed)
                columns = {line.index(": ") for line in output.splitlines() if line}
                self.assertEqual(1, len(columns), output)

    def _dash_stderr(self, statuses, *argv):
        err = io.StringIO()
        fleet = mock.Mock()
        fleet.scan.return_value = ([], statuses)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), \
                mock.patch.object(cli.remote, "Fleet", return_value=fleet):
            cli.main(list(argv) + ["--out=" + self.out])
        return err.getvalue()

    def test_dash_hookMissing_warnsOnStderrWithCommands(self):
        statuses = [
            {"alias": "local", "label": "PC", "local": True, "ok": True, "hook": False},
            {"alias": "devbox", "label": "devbox", "ok": True, "hook": False},
            {"alias": "tam", "label": "tam", "ok": True, "hook": True},
            {"alias": "kapali", "label": "kapali", "ok": False},
        ]
        err = self._dash_stderr(statuses)
        self.assertIn("Uyarı: PC, devbox için hook eksik", err)
        self.assertIn("\n  python -m src install\n", err)
        self.assertIn("\n  python -m src install --host devbox\n", err)
        self.assertNotIn("tam", err)
        self.assertNotIn("kapali", err)

    def test_dash_hookMissing_englishWarning(self):
        statuses = [{"alias": "local", "label": "PC", "local": True, "ok": True,
                     "hook": False}]
        self.assertIn("Warning: hook missing on PC", self._dash_stderr(statuses, "--lang=en"))

    def test_dash_hookComplete_noWarning(self):
        statuses = [{"alias": "local", "label": "PC", "local": True, "ok": True,
                     "hook": True}]
        self.assertEqual("", self._dash_stderr(statuses))

    def test_watch_warnsOnlyOnce(self):
        statuses = [{"alias": "local", "label": "PC", "local": True, "ok": True,
                     "hook": False}]
        err = io.StringIO()
        fleet = mock.Mock()
        fleet.scan.return_value = ([], statuses)
        ticks = [None, None, KeyboardInterrupt]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), \
                mock.patch.object(cli.remote, "Fleet", return_value=fleet), \
                mock.patch.object(cli.time, "sleep", side_effect=ticks):
            cli.main(["--watch", "--out=" + self.out])
        self.assertEqual(3, fleet.scan.call_count)
        self.assertEqual(1, err.getvalue().count("Uyarı:"))

    def test_dash_langEn_countsInEnglish(self):
        _, output = self._main("--lang=en", "--out=" + self.out)
        self.assertIn("0 sessions -> ", output)

    def _help(self, *argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), self.assertRaises(SystemExit) as caught:
            cli.main(list(argv))
        self.assertEqual(0, caught.exception.code)
        return buffer.getvalue()

    def test_help_followsLangFlag(self):
        self.assertIn("show this help message and exit", self._help("--lang", "en", "--help"))
        self.assertIn("file to write the board to", self._help("-h", "--lang=en"))

    def test_help_defaultsToEnvironmentLanguage(self):
        output = self._help("--help")
        self.assertIn("bu yardımı göster ve çık", output)
        self.assertIn("10 saniyede bir yeniden üret", output)


class ArgvLangTests(unittest.TestCase):
    def test_argvLang_readsBothForms(self):
        self.assertEqual("en", cli.argv_lang(["--lang", "en"]))
        self.assertEqual("tr", cli.argv_lang(["status", "--lang=tr"]))

    def test_argvLang_ignoresUnsupportedAndMissing(self):
        self.assertIsNone(cli.argv_lang(["--lang=de"]))
        self.assertIsNone(cli.argv_lang(["--lang"]))
        self.assertIsNone(cli.argv_lang([]))

    def test_argvLang_stopsAtDoubleDash(self):
        self.assertIsNone(cli.argv_lang(["--", "--lang=en"]))


class Utf8OutputTests(unittest.TestCase):
    def test_ansiStream_isSwitchedToUtf8(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252")
        cli.utf8_output([stream])
        stream.write("Ayar dosyası — günlüğü")
        stream.flush()
        self.assertEqual("Ayar dosyası — günlüğü".encode("utf-8"), raw.getvalue())

    def test_utf8Stream_isLeftAlone(self):
        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
        cli.utf8_output([stream])
        self.assertEqual("strict", stream.errors)

    def test_streamWithoutEncoding_isSkipped(self):
        cli.utf8_output([io.StringIO()])  # hata atmamali


class RemoteCliTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"NOBET_LANG": "tr"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _main(self, *argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), \
                mock.patch.object(remote, "python_for", return_value="python3"):
            code = cli.main(list(argv))
        return code, buffer.getvalue()

    def test_installHost_runsRemoteInstallAndShowsBackup(self):
        result = {"events": ["Stop"], "script": "/home/user/.local/share/nobet/session-log.py",
                  "settings": "/home/user/.claude/settings.json",
                  "backup": "/home/user/.claude/settings.json.bak-1"}
        with mock.patch.object(remote, "install_hook", return_value=result) as install:
            code, output = self._main("install", "--host", "devbox")
        self.assertEqual(0, code)
        install.assert_called_once_with("devbox", "python3")
        self.assertIn("settings.json.bak-1", output)

    def test_uninstallHost_runsRemoteUninstall(self):
        result = {"removed": len(install.MANAGED_EVENTS), "backup": "/x.bak"}
        with mock.patch.object(remote, "uninstall_hook", return_value=result):
            code, output = self._main("uninstall", "--host", "devbox")
        self.assertEqual(0, code)
        self.assertIn(str(len(install.MANAGED_EVENTS)), output)

    def test_statusHost_printsRemoteState(self):
        info = {"hostname": "devbox", "settings": "/s.json", "installed": [],
                "events_file": "/e.jsonl", "events_exists": False}
        with mock.patch.object(remote, "hook_status", return_value=info):
            code, output = self._main("status", "--host", "devbox")
        self.assertEqual(0, code)
        self.assertIn("devbox (devbox)", output)
        self.assertIn("yok", output)

    def test_statusHost_missingEvents_showsHostInstallCommand(self):
        info = {"hostname": "devbox", "settings": "/s.json", "installed": ["Stop"],
                "missing": ["Notification"], "complete": False,
                "events_file": "/e.jsonl", "events_exists": False}
        with mock.patch.object(remote, "hook_status", return_value=info):
            _, output = self._main("status", "--host", "devbox", "--lang=en")
        self.assertIn("incomplete (Notification)", output)
        self.assertIn("to install: python -m src install --host devbox", output)

    def test_host_unreachable_returnsErrorCode(self):
        error = remote.ConnectError("Could not resolve hostname yok-boyle")
        with mock.patch.object(remote, "hook_status", side_effect=error):
            code, output = self._main("status", "--host", "yok-boyle")
        self.assertEqual(1, code)
        self.assertIn("Could not resolve", output)

    def test_host_codedError_isTranslated(self):
        error = remote.RemoteError(code="timeout", args={"seconds": 5})
        with mock.patch.object(remote, "hook_status", side_effect=error):
            code, output = self._main("status", "--host", "devbox", "--lang=en")
        self.assertEqual(1, code)
        self.assertIn("devbox: timed out (5 s)", output)

    def test_host_invalidAlias_isRejectedBeforeSsh(self):
        with mock.patch.object(remote, "hook_status") as status:
            code, output = self._main("status", "--host=-oProxyCommand=x", "--lang=tr")
        self.assertEqual(1, code)
        self.assertIn("geçersiz takma ad", output)
        status.assert_not_called()

    def test_installHost_englishShowsScriptAndPickupNote(self):
        result = {"events": ["Stop"], "script": "/s.py", "settings": "/c.json",
                  "backup": None}
        with mock.patch.object(remote, "install_hook", return_value=result):
            _, output = self._main("install", "--host", "devbox", "--lang=en")
        self.assertIn("Hook installed (devbox): Stop", output)
        self.assertIn("Script", output)
        self.assertIn("if not, they\ntake effect on the next start.", output)
        self.assertNotIn("/hooks", output)
        self.assertNotIn("Backup", output)


if __name__ == "__main__":
    unittest.main()
