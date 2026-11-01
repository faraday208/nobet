"""install modulu ve tasinabilir hook (hooks/session-log.py) testleri."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from src import fsutil, install, scan

HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "hooks", "session-log.py")


class HookCommandTests(unittest.TestCase):
    def test_hookCommand_pythonScript_usesGivenInterpreter(self):
        command = install.hook_command("/home/user/.local/share/nobet/session-log.py",
                                       python="/usr/bin/python3")
        self.assertEqual('"/usr/bin/python3" "/home/user/.local/share/nobet/session-log.py"'
                         ' --nobet-hook', command)

    def test_hookCommand_powershellScript_isUnchanged(self):
        command = install.hook_command("C:\\Users\\user\\nobet\\hooks\\session-log.ps1")
        self.assertTrue(command.startswith("powershell -NoProfile"))
        self.assertIn('-File "C:\\Users\\user\\nobet\\hooks\\session-log.ps1"', command)

    def test_hookCommand_powershell_endsWithTag(self):
        command = install.hook_command("C:\\x\\hooks\\session-log.ps1")
        self.assertTrue(command.endswith(" --nobet-hook"))

    def test_hookCommand_python_endsWithTag(self):
        self.assertTrue(install.hook_command("/x/session-log.py", python="p")
                        .endswith(" " + install.HOOK_TAG))

    def test_isOurs_taggedCommand_isOurs(self):
        command = 'powershell -File "D:\\araclar\\klon\\hooks\\session-log.ps1" --nobet-hook'
        self.assertTrue(install.is_ours({"hooks": [{"command": command}]}))

    def test_isOurs_foreignSessionLogWithoutTagOrLegacyMarker_isNotOurs(self):
        command = 'powershell -File "D:\\baska\\session-log.ps1"'
        self.assertFalse(install.is_ours({"hooks": [{"command": command}]}))

    def test_isOurs_untaggedEntryOfThisCloneInAnyFolder_isOurs(self):
        # Etiketten once "nobet" adi tasimayan bir klonda kurulmus girdi:
        # script yolu bu deponunkiyse yukseltmede yetim kalmamali.
        script = "D:\\araclar\\klon\\hooks\\session-log.ps1"
        command = 'powershell -NoProfile -ExecutionPolicy Bypass -File "%s"' % script
        with mock.patch("src.install.hook_script_path", return_value=script):
            self.assertTrue(install.is_ours({"hooks": [{"command": command}]}))
        self.assertFalse(install.is_ours({"hooks": [{"command": command}]}))

    def test_hookScriptPath_windows_isPowerShell(self):
        self.assertTrue(install.hook_script_path("nt").endswith("session-log.ps1"))

    def test_hookScriptPath_nonWindows_isPortablePythonHook(self):
        # Kod incelemesi bulgusu: Linux'ta yerel kurulum PowerShell komutu
        # yaziyordu; hook sessizce calismaz, status ise "kurulu" derdi.
        script = install.hook_script_path("posix")
        self.assertTrue(script.endswith("session-log.py"))
        self.assertTrue(os.path.exists(script))
        command = install.hook_command(script, python="/usr/bin/python3")
        self.assertTrue(command.startswith('"/usr/bin/python3"'))
        self.assertNotIn("powershell", command)

    def test_isOurs_recognizesEveryInstallLocation(self):
        commands = [
            'powershell -File "C:\\Users\\user\\nobet\\hooks\\session-log.ps1"',
            '"/usr/bin/python3" "/home/user/.local/share/nobet/session-log.py"',
            '"C:\\Python\\python.exe" "C:\\Users\\user\\AppData\\Local\\nobet\\session-log.py"',
            '"python3" "/home/user/Workspace/nobet/hooks/session-log.py"',
        ]
        for command in commands:
            entry = {"hooks": [{"type": "command", "command": command}]}
            self.assertTrue(install.is_ours(entry), command)

    def test_isOurs_foreignHook_isNotOurs(self):
        entry = {"hooks": [{"type": "command",
                            "command": "powershell -File C:\\x\\hooks\\guard-git.ps1"}]}
        self.assertFalse(install.is_ours(entry))


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nobet-test-")
        self.settings = os.path.join(self.dir, "settings.json")
        foreign = {"hooks": {"Stop": [{"hooks": [{"type": "command",
                                                  "command": "baskasinin-hook'u"}]}]},
                   "model": "opus"}
        with open(self.settings, "w", encoding="utf-8") as fh:
            json.dump(foreign, fh)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _load(self):
        with open(self.settings, encoding="utf-8") as fh:
            return json.load(fh)

    def test_install_pythonHook_keepsForeignEntriesAndBacksUp(self):
        result = install.install(self.settings, script="/x/nobet/session-log.py",
                                 python="/usr/bin/python3")
        data = self._load()
        self.assertEqual("opus", data["model"])
        stop = data["hooks"]["Stop"]
        self.assertEqual("baskasinin-hook'u", stop[0]["hooks"][0]["command"])
        self.assertTrue(install.is_ours(stop[1]))
        self.assertTrue(os.path.exists(result["backup"]))

    def test_install_twice_doesNotDuplicate(self):
        install.install(self.settings, script="/x/nobet/session-log.py", python="p")
        install.install(self.settings, script="/x/nobet/session-log.py", python="p")
        self.assertEqual(2, len(self._load()["hooks"]["Stop"]))

    def _write(self, data):
        with open(self.settings, "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def test_installUninstall_folderWithoutNobetName_roundTrips(self):
        # Regresyon: kimlik klasor adina bagliydi; "nobet" icermeyen klonda
        # install cogaliyor, uninstall silmiyordu.
        script = "D:\\araclar\\klon\\hooks\\session-log.ps1"
        install.install(self.settings, script=script)
        install.install(self.settings, script=script)
        data = self._load()
        for event in install.MANAGED_EVENTS:
            ours = [e for e in data["hooks"][event] if install.is_ours(e)]
            self.assertEqual(1, len(ours), event)
        result = install.uninstall(self.settings)
        self.assertEqual(len(install.MANAGED_EVENTS), result["removed"])
        data = self._load()
        self.assertEqual(["Stop"], list(data["hooks"]))
        self.assertEqual(1, len(data["hooks"]["Stop"]))

    def test_install_legacyMarkedEntry_isReplacedByTaggedOne(self):
        data = self._load()
        data["hooks"]["Stop"].append({"hooks": [{
            "type": "command",
            "command": 'powershell -File "C:\\Users\\user\\nobet\\hooks\\session-log.ps1"'}]})
        self._write(data)
        install.install(self.settings, script="/x/klon/session-log.py", python="p")
        stop = self._load()["hooks"]["Stop"]
        self.assertEqual(2, len(stop))
        self.assertIn(install.HOOK_TAG, stop[1]["hooks"][0]["command"])

    def test_uninstall_foreignSessionLogEntry_isKept(self):
        data = self._load()
        data["hooks"]["Stop"].append({"hooks": [{
            "type": "command", "command": "powershell -File D:\\x\\session-log.ps1"}]})
        self._write(data)
        install.install(self.settings, script="/x/klon/session-log.py", python="p")
        install.uninstall(self.settings)
        self.assertEqual(2, len(self._load()["hooks"]["Stop"]))

    def test_install_managedEvents_includePreCompact(self):
        install.install(self.settings, script="/x/klon/session-log.py", python="p")
        self.assertIn("PreCompact", self._load()["hooks"])

    def test_installAndUninstall_writeSettingsAtomically(self):
        with mock.patch("src.install.fsutil.atomic_write_text",
                        wraps=fsutil.atomic_write_text) as write:
            install.install(self.settings, script="/x/klon/session-log.py", python="p")
            install.uninstall(self.settings)
        self.assertEqual([self.settings] * 2, [c.args[0] for c in write.call_args_list])
        self.assertEqual("opus", self._load()["model"])

    def test_install_writeFails_leavesSettingsIntact(self):
        with open(self.settings, encoding="utf-8") as fh:
            before = fh.read()
        with mock.patch("src.fsutil.os.replace", side_effect=OSError("disk dolu")):
            with self.assertRaises(OSError):
                install.install(self.settings, script="/x/klon/session-log.py", python="p")
        with open(self.settings, encoding="utf-8") as fh:
            self.assertEqual(before, fh.read())
        leftovers = [n for n in os.listdir(self.dir) if n.endswith(".tmp")]
        self.assertEqual([], leftovers)

    def test_status_afterInstall_isComplete(self):
        install.install(self.settings, script="/x/klon/session-log.py", python="p")
        self.assertTrue(install.status(self.settings)["complete"])

    def test_status_olderInstallWithoutPreCompact_isNotComplete(self):
        # Eski kurulum dort olay yaziyordu; panonun "Hook kur" butonunu yeniden
        # gostermesi icin eksik olay "kurulu degil" sayilmali.
        install.install(self.settings, script="/x/klon/session-log.py", python="p")
        data = self._load()
        del data["hooks"]["PreCompact"]
        self._write(data)
        status = install.status(self.settings)
        self.assertFalse(status["complete"])
        self.assertEqual(len(install.MANAGED_EVENTS) - 1, len(status["installed"]))
        self.assertEqual(["PreCompact"], status["missing"])

    def test_status_nothingInstalled_missingIsAllEventsInOrder(self):
        status = install.status(self.settings)
        self.assertEqual(list(install.MANAGED_EVENTS), status["missing"])

    def test_status_complete_missingIsEmpty(self):
        install.install(self.settings, script="/x/klon/session-log.py", python="p")
        self.assertEqual([], install.status(self.settings)["missing"])

    def test_uninstall_removesOnlyOurEntries(self):
        install.install(self.settings, script="/x/nobet/session-log.py", python="p")
        result = install.uninstall(self.settings)
        data = self._load()
        self.assertEqual(len(install.MANAGED_EVENTS), result["removed"])
        self.assertEqual(["Stop"], list(data["hooks"]))
        self.assertEqual(1, len(data["hooks"]["Stop"]))


class PortableHookTests(unittest.TestCase):
    """hooks/session-log.py'yi Claude Code'un yapacagi gibi calistirir."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        self.env = dict(os.environ, CLAUDE_HOME=self.home)
        self.log = os.path.join(self.home, "session-events.jsonl")

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def _fire(self, stdin):
        return subprocess.run([sys.executable, HOOK], input=stdin, env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)

    def _lines(self):
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh]

    def test_hook_sessionEnd_appendsRecordWithPs1Fields(self):
        payload = {"hook_event_name": "SessionEnd", "session_id": "abc",
                   "cwd": "/home/user/Workspace/x", "reason": "exit"}
        proc = self._fire(json.dumps(payload).encode())
        self.assertEqual(0, proc.returncode)
        self.assertEqual(b"", proc.stdout)  # hook cikti uretmez

        record = self._lines()[0]
        self.assertEqual(["ts", "event", "sid", "cwd", "msg", "ntype", "src", "reason",
                          "trigger"], list(record))
        self.assertIsNone(record["trigger"])
        self.assertEqual("SessionEnd", record["event"])
        self.assertEqual("abc", record["sid"])
        self.assertEqual("exit", record["reason"])

    def test_hook_preCompact_writesTrigger(self):
        payload = {"hook_event_name": "PreCompact", "session_id": "s", "trigger": "auto"}
        self._fire(json.dumps(payload).encode())
        record = self._lines()[0]
        self.assertEqual("PreCompact", record["event"])
        self.assertEqual("auto", record["trigger"])

    def test_hook_twoEvents_appendTwoLines(self):
        for event in ("SessionStart", "Stop"):
            self._fire(json.dumps({"hook_event_name": event, "session_id": "s"}).encode())
        self.assertEqual(["SessionStart", "Stop"], [r["event"] for r in self._lines()])

    def test_hook_nonAsciiMessage_isKeptAsUtf8(self):
        payload = {"hook_event_name": "Notification", "session_id": "s",
                   "message": "\u0130zin bekliyor: \u015fu komut"}
        self._fire(json.dumps(payload).encode())
        self.assertEqual("\u0130zin bekliyor: \u015fu komut", self._lines()[0]["msg"])

    def test_hook_emptyOrBrokenInput_exitsCleanlyWithoutWriting(self):
        for stdin in (b"", b"{bozuk", b"[1, 2]"):
            proc = self._fire(stdin)
            self.assertEqual(0, proc.returncode)
        self.assertFalse(os.path.exists(self.log))


PS1 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "hooks", "session-log.ps1")


@unittest.skipUnless(shutil.which("powershell"), "powershell yok")
class PowerShellHookTests(unittest.TestCase):
    def test_hook_ps1WithTagArgument_writesRecordToClaudeHome(self):
        home = tempfile.mkdtemp(prefix="nobet-test-")
        try:
            env = dict(os.environ, CLAUDE_HOME=home)
            payload = {"hook_event_name": "PreCompact", "session_id": "s1",
                       "cwd": "C:\\Users\\user\\proje", "trigger": "manual"}
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", PS1,
                 install.HOOK_TAG],
                input=json.dumps(payload).encode(), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual(0, proc.returncode)
            with open(os.path.join(home, "session-events.jsonl"), encoding="utf-8-sig") as fh:
                record = json.loads(fh.readline())
            self.assertEqual("PreCompact", record["event"])
            self.assertEqual("s1", record["sid"])
            self.assertEqual("manual", record["trigger"])
            self.assertEqual("trigger", list(record)[-1])
            # Uctan uca: ps1'in yazdigi ilk satir (BOM'lu olabilir) taramada okunur.
            events = scan.read_events(os.path.join(home, "session-events.jsonl"))
            self.assertEqual("PreCompact", events["s1"]["event"])
        finally:
            shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
