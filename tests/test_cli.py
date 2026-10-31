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
        with contextlib.redirect_stdout(buffer):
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
        self.assertIn("Kaldirilan girdi: %d" % len(install.MANAGED_EVENTS), output)
        with open(os.path.join(self.home, "settings.json"), encoding="utf-8") as fh:
            self.assertNotIn("hooks", json.load(fh))

    def test_serve_passesPortAndHours(self):
        with mock.patch.object(cli.server, "serve", return_value=0) as serve:
            code, _ = self._main("serve", "--port=9999", "--hours=24", "--open")
        self.assertEqual(0, code)
        serve.assert_called_once_with(9999, 24, open_browser=True, verbose=False,
                                        lang="tr")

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


class RemoteCliTests(unittest.TestCase):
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

    def test_host_unreachable_returnsErrorCode(self):
        error = remote.ConnectError("Could not resolve hostname yok-boyle")
        with mock.patch.object(remote, "hook_status", side_effect=error):
            code, output = self._main("status", "--host", "yok-boyle")
        self.assertEqual(1, code)
        self.assertIn("Could not resolve", output)


if __name__ == "__main__":
    unittest.main()
