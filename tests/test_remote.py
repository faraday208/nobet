"""remote modulunun testleri.

Ag gerekmez: uzak betik ``python -`` ile bu makinede gercekten calistirilir
(SSH'nin yaptigi isin aynisi), ssh'in kendisi ise sahte ``runner`` ile taklit
edilir.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

from src import install, remote, render, scan
from tests.test_scan import assistant, write_jsonl


def completed(returncode=0, payload=None, stdout=b"", stderr=b""):
    if payload is not None:
        stdout = (remote.MARKER + json.dumps(payload)).encode("ascii")
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class FakeRunner:
    """ssh yerine gecer; her cagriyi kaydeder, sirayla cevap verir."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response


class BundleTests(unittest.TestCase):
    """Uzak betigi bu makinede calistirir — SSH'siz gercek kosu."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        self.env = dict(os.environ, CLAUDE_HOME=self.home)
        write_jsonl(os.path.join(self.home, "projects", "C--Workspace-demo",
                                 "abcdef12-0000.jsonl"), [
            {"type": "ai-title", "aiTitle": "Uzak çalışma"},
            {"type": "last-prompt", "lastPrompt": "x" * 2000},
            assistant(tool="Bash", tokens=1500),
        ])

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def _execute(self, action, args=None):
        script = remote.build_script(action, args)
        proc = subprocess.run([sys.executable, "-"], input=script.encode("ascii"),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=self.env, timeout=60)
        self.assertEqual(0, proc.returncode, proc.stderr.decode(errors="replace"))
        return proc.stdout, remote.parse_payload(proc.stdout)

    def test_buildScript_isAsciiAndCompiles(self):
        script = remote.build_script("scan", {"hours": 12})
        script.encode("ascii")  # UnicodeEncodeError olmamali
        compile(script, "<bundle>", "exec")

    def test_scanAction_returnsRowsWithoutLocalPaths(self):
        stdout, payload = self._execute("scan", {"hours": 12, "text_limit": 400})
        stdout.decode("ascii")  # cevap da ASCII: Windows pipe kodlamasindan bagimsiz
        self.assertEqual(1, len(payload["rows"]))
        row = payload["rows"][0]
        self.assertEqual("abcdef12-0000", row["sid"])
        self.assertEqual("Uzak çalışma", row["title"])
        self.assertNotIn("path", row)
        self.assertEqual(400, len(row["last_prompt"]))  # uzakta kirpildi

    def test_scanAction_appliesLongThresholds(self):
        path = os.path.join(self.home, "projects", "C--Workspace-demo", "uzun-0000.jsonl")
        write_jsonl(path, [assistant(), {
            "type": "user", "timestamp": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 10 * 60)),
            "message": {"content": [{
                "type": "tool_result", "tool_use_id": "u1",
                "content": "Command running in background with ID: b1. Output is being "
                           "written to: /tmp/b1.output"}]}}])
        _, relaxed = self._execute("scan", {"hours": 12, "long": {
            "shell": 3600, "agent": 3600, "workflow": 7200}})
        _, tight = self._execute("scan", {"hours": 12, "long": {
            "shell": 300, "agent": 300, "workflow": 300}})
        row = lambda payload: [r for r in payload["rows"] if r["sid"] == "uzun-0000"][0]
        self.assertEqual(0, row(relaxed)["bg_long"])
        self.assertEqual(1, row(tight)["bg_long"])

    def test_scanAction_brokenLongDict_fallsBackToDefaults(self):
        for bad in ("x", {"shell": "5", "agent": True, "workflow": -1}, [1], 7):
            _, payload = self._execute("scan", {"hours": 12, "long": bad})
            self.assertEqual(1, len([r for r in payload["rows"]
                                     if r["sid"] == "abcdef12-0000"]), bad)

    def test_probeAction_reportsPythonAndSessions(self):
        _, payload = self._execute("probe", {"hours": 12})
        self.assertEqual(1, payload["sessions"])
        self.assertTrue(payload["claude_home"])
        self.assertFalse(payload["hook"])

    def test_scanAction_reportsMissingHookEvents(self):
        _, payload = self._execute("scan", {"hours": 12, "text_limit": 400})
        self.assertEqual(list(install.MANAGED_EVENTS), payload["hook_missing"])

    def test_installAction_writesHookAndSettings(self):
        hook_dir = os.path.join(self.home, "veri", "nobet")
        _, payload = self._execute("install", {"hook_source": remote.hook_source(),
                                               "hook_dir": hook_dir})
        script = os.path.join(hook_dir, "session-log.py")
        self.assertTrue(os.path.exists(script))
        with open(os.path.join(self.home, "settings.json"), encoding="utf-8") as fh:
            settings = json.load(fh)
        entry = settings["hooks"]["Stop"][0]
        self.assertTrue(install.is_ours(entry))
        self.assertIn(script, entry["hooks"][0]["command"])
        self.assertEqual(list(install.MANAGED_EVENTS), payload["events"])

        _, status = self._execute("status")
        self.assertEqual(list(install.MANAGED_EVENTS), status["installed"])
        self.assertTrue(status["complete"])
        _, probe = self._execute("probe", {"hours": 12})
        self.assertTrue(probe["hook"])  # paneldeki "Hook kur" artik gorunmez

    def test_unknownAction_returnsErrorPayload(self):
        script = remote.build_script("yok")
        proc = subprocess.run([sys.executable, "-"], input=script.encode("ascii"),
                              stdout=subprocess.PIPE, env=self.env, timeout=60)
        with self.assertRaises(remote.RemoteError):
            remote.parse_payload(proc.stdout)


class RunTests(unittest.TestCase):
    def test_sshCommand_usesBatchModeAndStdinScript(self):
        command = remote.ssh_command("devbox", "python3")
        self.assertEqual("ssh", command[0])
        self.assertIn("BatchMode=yes", command)
        self.assertEqual(["devbox", "python3", "-"], command[-3:])

    def test_sshCommand_invalidAlias_raisesBeforeRunning(self):
        runner = FakeRunner(completed(payload={"ok": True}))
        with self.assertRaises(ValueError):
            remote.run("-oProxyCommand=x", "python3", "scan", runner=runner)
        self.assertEqual([], runner.calls)

    def test_sshCommand_invalidPython_raisesBeforeRunning(self):
        runner = FakeRunner(completed(payload={"ok": True}))
        with self.assertRaises(ValueError):
            remote.run("devbox", "python3; rm -rf ~", "scan", runner=runner)
        self.assertEqual([], runner.calls)

    def test_run_sshMissing_raisesConnectError(self):
        runner = FakeRunner(FileNotFoundError("ssh"))
        with self.assertRaises(remote.ConnectError):
            remote.run("devbox", "python3", "scan", runner=runner)

    def test_run_nonDictPayload_raisesRemoteError(self):
        runner = FakeRunner(completed(0, stdout=(remote.MARKER + "[1, 2]").encode()))
        with self.assertRaises(remote.RemoteError):
            remote.run("devbox", "python3", "scan", runner=runner)

    def test_run_brokenPayloadJson_raisesRemoteError(self):
        runner = FakeRunner(completed(0, stdout=(remote.MARKER + "{bozuk").encode()))
        with self.assertRaises(remote.RemoteError):
            remote.run("devbox", "python3", "scan", runner=runner)

    def test_run_exit255_raisesConnectError(self):
        runner = FakeRunner(completed(255, stderr=b"ssh: connect to host x: timed out\r\n"))
        with self.assertRaises(remote.ConnectError) as ctx:
            remote.run("devbox", "python3", "scan", runner=runner)
        self.assertIn("timed out", str(ctx.exception))

    def test_run_remoteCommandFails_raisesRemoteError(self):
        runner = FakeRunner(completed(127, stderr=b"bash: python3: command not found\n"))
        with self.assertRaises(remote.RemoteError) as ctx:
            remote.run("devbox", "python3", "scan", runner=runner)
        self.assertNotIsInstance(ctx.exception, remote.ConnectError)

    def test_run_timeout_raisesRemoteError(self):
        runner = FakeRunner(subprocess.TimeoutExpired(["ssh"], 30))
        with self.assertRaises(remote.RemoteError):
            remote.run("devbox", "python3", "scan", runner=runner)

    def test_run_garbageOutput_raisesRemoteError(self):
        runner = FakeRunner(completed(0, stdout=b"merhaba\n"))
        with self.assertRaises(remote.RemoteError):
            remote.run("devbox", "python3", "scan", runner=runner)

    def test_run_strayOutputBeforePayload_isIgnored(self):
        stdout = b"motd satiri\n" + (remote.MARKER + '{"ok": true, "rows": []}').encode()
        runner = FakeRunner(completed(0, stdout=stdout))
        self.assertEqual([], remote.run("devbox", "python3", "scan", runner=runner)["rows"])


class ErrorCodeTests(unittest.TestCase):
    def _code(self, runner):
        with self.assertRaises(remote.RemoteError) as ctx:
            remote.run("devbox", "python3", "scan", runner=runner)
        return ctx.exception

    def test_plainMessage_keepsWorkingWithoutCode(self):
        exc = remote.RemoteError("metin")
        self.assertEqual("metin", str(exc))
        self.assertIsNone(exc.code)
        self.assertEqual("metin", exc.translate("en"))

    def test_translate_usesLanguageOfCaller(self):
        exc = remote.RemoteError(code="timeout", args={"seconds": 30})
        self.assertEqual("zaman aşımı (30 sn)", str(exc))
        self.assertEqual("timed out (30 s)", exc.translate("en"))

    def test_run_timeout_hasTimeoutCode(self):
        exc = self._code(FakeRunner(subprocess.TimeoutExpired(["ssh"], 30)))
        self.assertEqual("timeout", exc.code)
        self.assertEqual({"seconds": remote.SCAN_TIMEOUT}, exc.args_map)

    def test_run_exit255WithoutStderr_isConnectFailed(self):
        exc = self._code(FakeRunner(completed(255)))
        self.assertIsInstance(exc, remote.ConnectError)
        self.assertEqual("connect_failed", exc.code)
        self.assertEqual("bağlantı kurulamadı", str(exc))

    def test_run_exit255WithStderr_keepsSshMessage(self):
        exc = self._code(FakeRunner(completed(255, stderr=b"ssh: no route\n")))
        self.assertEqual("ssh: no route", str(exc))
        self.assertIsNone(exc.code)

    def test_run_exitCodeWithoutStderr_hasExitCode(self):
        exc = self._code(FakeRunner(completed(3)))
        self.assertEqual("exit_code", exc.code)
        self.assertEqual({"code": 3}, exc.args_map)
        self.assertEqual("exit code 3", exc.translate("en"))

    def test_run_sshMissing_hasSshFailedCode(self):
        exc = self._code(FakeRunner(FileNotFoundError("ssh")))
        self.assertIsInstance(exc, remote.ConnectError)
        self.assertEqual("ssh_failed", exc.code)
        self.assertIn("detail", exc.args_map)

    def test_run_garbageOutput_hasNoAnswerCode(self):
        exc = self._code(FakeRunner(completed(0, stdout=b"merhaba\n")))
        self.assertEqual("no_answer", exc.code)

    def test_run_brokenPayloadJson_hasNoAnswerCode(self):
        exc = self._code(FakeRunner(completed(0, stdout=(remote.MARKER + "{bozuk").encode())))
        self.assertEqual("no_answer", exc.code)

    def test_run_remoteReportedError_staysCodeless(self):
        exc = self._code(FakeRunner(completed(0, payload={"ok": False, "error": "KeyError: x"})))
        self.assertIsNone(exc.code)
        self.assertEqual("KeyError: x", str(exc))


class ProbeTests(unittest.TestCase):
    def test_probe_python3Missing_fallsBackToPython(self):
        # buildbox'de python3 Microsoft Store kisayoluna duser.
        runner = FakeRunner(
            completed(9009, stderr=b"Python was not found; run without arguments\n"),
            completed(payload={"ok": True, "version": "3.13.14", "sessions": 0}),
        )
        info = remote.probe("buildbox", runner=runner)
        self.assertEqual("python", info["python"])
        self.assertEqual(["python3", "python"], [c[-2] for c in runner.calls])

    def test_probe_unreachableHost_doesNotRetryOtherPython(self):
        runner = FakeRunner(completed(255, stderr=b"Could not resolve hostname\n"))
        with self.assertRaises(remote.ConnectError):
            remote.probe("yok-boyle", runner=runner)
        self.assertEqual(1, len(runner.calls))

    def test_pythonFor_registeredHost_skipsProbe(self):
        home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = home
        try:
            from src import hosts
            hosts.add("buildbox", "python")
            runner = FakeRunner(completed(255))
            self.assertEqual("python", remote.python_for("buildbox", runner=runner))
            self.assertEqual([], runner.calls)
        finally:
            os.environ.pop("CLAUDE_HOME", None)
            shutil.rmtree(home, ignore_errors=True)

    def test_probe_noPythonAtAll_raisesRemoteError(self):
        runner = FakeRunner(completed(127, stderr=b"command not found\n"))
        with self.assertRaises(remote.RemoteError) as ctx:
            remote.probe("devbox", runner=runner)
        self.assertIn("Python bulunamadı", str(ctx.exception))
        self.assertEqual("no_python", ctx.exception.code)


class SanitizeTests(unittest.TestCase):
    def test_sanitize_coercesTypesAndTagsHost(self):
        row = remote.sanitize({"sid": "abc", "messages": "12", "tokens": "x",
                               "idle_seconds": -5, "state": "running",
                               "tools": {"Bash": "3"}}, "devbox")
        self.assertEqual(12, row["messages"])
        self.assertEqual(0, row["tokens"])
        self.assertEqual(0, row["idle_seconds"])
        self.assertEqual({"Bash": 3}, row["tools"])
        self.assertEqual("devbox", row["host"])
        self.assertEqual("abc", row["short"])

    def test_sanitize_pulse_onlyExactPatternSurvives(self):
        good = "01234" + "0" * (scan.PULSE_SLOTS - 5)
        self.assertEqual(good, remote.sanitize({"sid": "a", "pulse": good}, "h")["pulse"])
        for raw in (None, 7, "", good[:-1], good + "0", good + "\n", "<" + good[1:], "9" + good[1:]):
            self.assertEqual("", remote.sanitize({"sid": "a", "pulse": raw}, "h")["pulse"])

    def test_sanitize_background_coercedToNonNegativeInt(self):
        for raw, want in (("3", 3), (None, 0), (-1, 0)):
            row = remote.sanitize({"sid": "a", "background": raw}, "h")
            self.assertEqual(want, row["background"])

    def test_sanitize_origin_computedFromEntrypoint(self):
        row = remote.sanitize({"sid": "a", "origin": "user", "entrypoint": "sdk-py"}, "h")
        self.assertEqual(("sdk-py", "auto"), (row["entrypoint"], row["origin"]))
        row = remote.sanitize({"sid": "a", "origin": "auto"}, "h")
        self.assertEqual("user", row["origin"])

    def test_sanitize_longFields_forced(self):
        row = remote.sanitize({"sid": "a", "bg_long": "2", "bg_long_age": -4,
                               "bg_long_started": None, "bg_long_desc": "d" * 900,
                               "bg_long_id": None}, "h")
        self.assertEqual((2, 0, 0), (row["bg_long"], row["bg_long_age"],
                                     row["bg_long_started"]))
        self.assertEqual(remote.TEXT_LIMIT, len(row["bg_long_desc"]))
        self.assertIsNone(row["bg_long_id"])

    def test_sanitize_hugeIntegers_areCapped(self):
        # Bozuk/kotu niyetli makine dev bir epoch yollarsa localtime sayfayi dusurmesin.
        row = remote.sanitize({"sid": "a", "bg_long_started": 10 ** 30,
                               "tokens": "9" * 40}, "h")
        self.assertEqual(remote.INT_MAX, row["bg_long_started"])
        self.assertEqual(remote.INT_MAX, row["tokens"])
        render.render([row], hosts=[{"alias": "local", "ok": True, "local": True,
                                     "hook": True}])  # hata atmamali

    def test_sanitize_unknownState_fallsBackToIdle(self):
        self.assertEqual("idle", remote.sanitize({"sid": "a", "state": "x"}, "h")["state"])

    def test_sanitize_withoutSid_isDropped(self):
        self.assertIsNone(remote.sanitize({"title": "t"}, "h"))
        self.assertIsNone(remote.sanitize("metin", "h"))

    def test_sanitize_longText_isTruncated(self):
        row = remote.sanitize({"sid": "a", "title": "y" * 5000}, "h")
        self.assertEqual(remote.TEXT_LIMIT, len(row["title"]))

    def test_sanitize_nonDictTools_becomeEmpty(self):
        self.assertEqual({}, remote.sanitize({"sid": "a", "tools": [1, 2]}, "h")["tools"])

    def test_sanitize_unhashableState_fallsBackToIdle(self):
        # Kod incelemesi bulgusu: liste tipli state TypeError firlatiyordu.
        self.assertEqual("idle", remote.sanitize({"sid": "a", "state": []}, "h")["state"])

    def test_sanitize_infiniteNumber_becomesZero(self):
        # json.loads "Infinity"yi kabul eder; int(inf) OverflowError verir.
        row = remote.sanitize({"sid": "a", "tokens": float("inf")}, "h")
        self.assertEqual(0, row["tokens"])

    def test_sanitize_missingProject_rendersWithoutCrash(self):
        from src import render
        row = remote.sanitize({"sid": "a", "state": "idle"}, "devbox")
        self.assertEqual("", row["project"])
        self.assertIn("devbox", render.render_row(row, show_host=True))


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FleetTests(unittest.TestCase):
    HOSTS = [{"alias": "devbox", "python": "python3"},
             {"alias": "buildbox", "python": "python"}]

    def _fleet(self, runner, clock=None):
        local = [{"sid": "yerel", "short": "yerel", "state": "idle", "idle_seconds": 50}]
        return remote.Fleet(runner=runner, clock=clock or Clock(),
                            local_scan=lambda hours: [dict(r) for r in local],
                            local_hook=lambda: True)

    @staticmethod
    def _by_alias(runner_ok_payload):
        def runner(command, **kwargs):
            alias = command[-3]
            if alias == "buildbox":
                return completed(255, stderr=b"ssh: connect to host buildbox: timed out\n")
            return completed(payload=runner_ok_payload)
        runner.calls = []
        return runner

    def test_scan_noRemoteHosts_returnsOnlyLocal(self):
        rows, statuses = self._fleet(FakeRunner(completed())).scan(12, host_list=[])
        self.assertEqual(["yerel"], [r["sid"] for r in rows])
        self.assertEqual(1, len(statuses))
        self.assertTrue(statuses[0]["local"])

    def test_scan_mixedHosts_mergesRowsAndReportsDownHost(self):
        payload = {"ok": True, "hook": False, "hostname": "devbox", "rows": [
            {"sid": "uzak", "state": "waiting", "idle_seconds": 300}]}
        rows, statuses = self._fleet(self._by_alias(payload)).scan(12, host_list=self.HOSTS)

        # Bekleyen uzak oturum, bosta yerel oturumun onune gecer.
        self.assertEqual(["uzak", "yerel"], [r["sid"] for r in rows])
        self.assertEqual("devbox", rows[0]["host"])
        by_alias = {s["alias"]: s for s in statuses}
        self.assertTrue(by_alias["devbox"]["ok"])
        self.assertFalse(by_alias["devbox"]["hook"])
        # Eski uzak cevapta hook_missing yoksa hook yokmus gibi sayilir.
        self.assertEqual(list(install.MANAGED_EVENTS), by_alias["devbox"]["hook_missing"])
        self.assertFalse(by_alias["buildbox"]["ok"])
        self.assertIn("timed out", by_alias["buildbox"]["error"])
        self.assertNotIn("hook", by_alias["buildbox"])
        self.assertNotIn("hook_missing", by_alias["buildbox"])

    def _remote_status(self, **payload_extra):
        payload = {"ok": True, "hostname": "devbox", "rows": []}
        payload.update(payload_extra)
        _, statuses = self._fleet(self._by_alias(payload)).scan(
            12, host_list=[self.HOSTS[0]])
        return statuses[1]

    def test_scan_remoteHookMissing_keepsOnlyKnownEventsInManagedOrder(self):
        status = self._remote_status(hook=False,
                                     hook_missing=["PreCompact", "Yabanci", 5, "Stop"])
        self.assertEqual(["Stop", "PreCompact"], status["hook_missing"])

    def test_scan_remoteHookMissing_notAList_fallsBackByHook(self):
        for bad in ("Stop", None, {"Stop": 1}, 3):
            status = self._remote_status(hook=False, hook_missing=bad)
            self.assertEqual(list(install.MANAGED_EVENTS), status["hook_missing"])
            status = self._remote_status(hook=True, hook_missing=bad)
            self.assertEqual([], status["hook_missing"])

    def test_scan_remoteHookTrue_ignoresReportedMissing(self):
        status = self._remote_status(hook=True, hook_missing=["Stop"])
        self.assertEqual([], status["hook_missing"])

    def test_scan_localHook_boolInjection_derivesMissing(self):
        fleet = remote.Fleet(runner=FakeRunner(completed()), local_scan=lambda h: [],
                             local_hook=lambda: False)
        _, statuses = fleet.scan(12, host_list=[])
        self.assertFalse(statuses[0]["hook"])
        self.assertEqual(list(install.MANAGED_EVENTS), statuses[0]["hook_missing"])
        fleet = remote.Fleet(runner=FakeRunner(completed()), local_scan=lambda h: [],
                             local_hook=lambda: True)
        _, statuses = fleet.scan(12, host_list=[])
        self.assertEqual([], statuses[0]["hook_missing"])

    def test_scan_localHook_dictInjection_isUsedAsIs(self):
        fleet = remote.Fleet(runner=FakeRunner(completed()), local_scan=lambda h: [],
                             local_hook=lambda: {"hook": False,
                                                 "hook_missing": ["PreCompact"]})
        _, statuses = fleet.scan(12, host_list=[])
        self.assertFalse(statuses[0]["hook"])
        self.assertEqual(["PreCompact"], statuses[0]["hook_missing"])

    def test_scan_failureWithCode_statusCarriesErrorCode(self):
        def runner(command, **kwargs):
            raise subprocess.TimeoutExpired(command, 30)

        clock = Clock()
        fleet = self._fleet(runner, clock)
        _, statuses = fleet.scan(12, host_list=self.HOSTS)
        down = {s["alias"]: s for s in statuses}["devbox"]
        self.assertEqual("timeout", down["error_code"])
        self.assertEqual({"seconds": remote.SCAN_TIMEOUT}, down["error_args"])
        # Geri cekilme sirasinda da kod kaybolmaz.
        _, statuses = fleet.scan(12, host_list=self.HOSTS)
        again = {s["alias"]: s for s in statuses}["devbox"]
        self.assertEqual("timeout", again["error_code"])

    def test_scan_codelessFailure_hasNoErrorCode(self):
        runner = FakeRunner(completed(255, stderr=b"ssh: no route\n"))
        _, statuses = self._fleet(runner).scan(12, host_list=self.HOSTS[:1])
        down = statuses[1]
        self.assertFalse(down["ok"])
        self.assertNotIn("error_code", down)

    def test_scan_badRows_hasBadRowsCode(self):
        payload = {"ok": True, "rows": "liste degil"}
        _, statuses = self._fleet(self._by_alias(payload)).scan(12, host_list=self.HOSTS[:1])
        self.assertEqual("bad_rows", statuses[1]["error_code"])

    def test_scan_downHost_isSkippedDuringBackoffThenRetried(self):
        clock = Clock()
        calls = []

        def runner(command, **kwargs):
            calls.append(command[-3])
            return completed(255, stderr=b"timed out\n")

        fleet = self._fleet(runner, clock)
        hosts = [self.HOSTS[1]]

        fleet.scan(12, host_list=hosts)
        clock.now += 10
        _, statuses = fleet.scan(12, host_list=hosts)
        self.assertEqual(1, len(calls))  # geri cekilme suresinde denenmedi
        self.assertFalse(statuses[1]["ok"])
        self.assertEqual(remote.RETRY_SECONDS - 10, statuses[1]["retry_in"])

        clock.now += remote.RETRY_SECONDS
        fleet.scan(12, host_list=hosts)
        self.assertEqual(2, len(calls))

    def test_scan_malformedRemotePayload_marksHostDownWithoutCrashing(self):
        # Tek bozuk makine taramanin tamamini dusurmemeli.
        runner = FakeRunner(completed(payload={"ok": True, "rows": 5}))
        rows, statuses = self._fleet(runner).scan(12, host_list=[self.HOSTS[0]])
        self.assertEqual(["yerel"], [r["sid"] for r in rows])
        self.assertFalse(statuses[1]["ok"])

    def test_scan_oneBadRowAmongGood_keepsGoodRows(self):
        payload = {"ok": True, "rows": [
            {"sid": "iyi", "state": "idle", "idle_seconds": 10},
            {"sid": "bozuk", "state": ["x"], "messages": float("inf")},
            "metin",
        ]}
        rows, statuses = self._fleet(FakeRunner(completed(payload=payload))).scan(
            12, host_list=[self.HOSTS[0]])
        self.assertTrue(statuses[1]["ok"])
        self.assertEqual({"iyi", "bozuk", "yerel"}, {r["sid"] for r in rows})

    def test_scan_localScanFails_reportsErrorInsteadOfCrashing(self):
        def broken(hours):
            raise OSError("disk okunamadi")

        fleet = remote.Fleet(runner=FakeRunner(completed()), local_scan=broken,
                             local_hook=lambda: False)
        rows, statuses = fleet.scan(12, host_list=[])
        self.assertEqual([], rows)
        self.assertFalse(statuses[0]["ok"])


class LocalLabelTests(unittest.TestCase):
    def test_localLabel_isLowercaseWithoutUnderscore(self):
        label = remote.local_label()
        self.assertEqual(label, label.lower())
        self.assertNotIn("_", label)


class FleetThresholdTests(unittest.TestCase):
    LONG = {"shell": 600, "agent": 600, "workflow": 7200}

    def test_scan_passesThresholdsToLocalAndRemote(self):
        seen = []

        def local_scan(hours, long_thresholds=None):
            seen.append(("local", hours, long_thresholds))
            return []

        payload = {"ok": True, "rows": [], "hook": True, "hostname": "h"}
        runner = FakeRunner(completed(payload=payload))
        fleet = remote.Fleet(runner=runner, clock=Clock(), local_scan=local_scan,
                             local_hook=lambda: True)
        fleet.scan(6, host_list=[{"alias": "devbox", "python": "python3"}],
                   long_thresholds=self.LONG)
        self.assertEqual([("local", 6, self.LONG)], seen)
        self.assertEqual(1, len(runner.calls))

    def test_scan_remoteArgsCarryLongDict(self):
        captured = {}

        def runner(command, **kwargs):
            captured["script"] = kwargs["input"].decode("ascii")
            return completed(payload={"ok": True, "rows": [], "hook": True})

        fleet = remote.Fleet(runner=runner, clock=Clock(), local_scan=lambda h: [],
                             local_hook=lambda: True)
        fleet.scan(6, host_list=[{"alias": "devbox", "python": "python3"}],
                   long_thresholds=self.LONG)
        self.assertIn("'long': {", captured["script"])
        self.assertIn("'shell': 600", captured["script"])

    def test_scan_withoutThresholds_keepsOldCallShape(self):
        captured = {}

        def runner(command, **kwargs):
            captured["script"] = kwargs["input"].decode("ascii")
            return completed(payload={"ok": True, "rows": [], "hook": True})

        calls = []
        fleet = remote.Fleet(runner=runner, clock=Clock(),
                             local_scan=lambda hours: calls.append(hours) or [],
                             local_hook=lambda: True)
        fleet.scan(6, host_list=[{"alias": "devbox", "python": "python3"}])
        self.assertEqual([6], calls)
        self.assertNotIn("'long'", captured["script"])


class SharedScansTests(unittest.TestCase):
    HOST = [{"alias": "devbox", "python": "python3"}]

    def setUp(self):
        self.calls = 0

        def answer(alias, python, action, args, **kwargs):
            self.calls += 1
            return {"rows": [{"sid": "a", "idle_seconds": self.calls}], "hook": True}

        patcher = unittest.mock.patch.object(remote, "run", answer)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.scans = remote.SharedScans(local_scan=lambda *a, **k: [], local_hook=lambda: True)
        self.scans.reader.local_scan = lambda *a, **k: []

    def test_reader_usesFreshResultWithoutConnecting(self):
        self.scans.writer.scan(12, self.HOST)
        rows, statuses = self.scans.reader.scan(12, self.HOST)
        self.assertEqual((1, ["a"]), (self.calls, [r["sid"] for r in rows]))
        self.assertTrue(statuses[1]["ok"])
        rows[0]["sid"] = "bozuldu"
        self.assertEqual("a", self.scans.reader.scan(12, self.HOST)[0][0]["sid"])
        self.scans.writer.scan(12, self.HOST)  # yazan her zaman baglanir
        self.assertEqual(2, self.calls)

    def test_reader_connectsWhenOldDifferentOrForgotten(self):
        self.scans.writer.scan(12, self.HOST)
        self.scans.reader.scan(24, self.HOST)
        self.assertEqual(2, self.calls)
        self.scans.forget("devbox")
        self.scans.reader.scan(12, self.HOST)
        self.assertEqual(3, self.calls)
        self.scans.writer.scan(12, self.HOST)
        self.scans.max_age = 0
        self.scans.reader.scan(12, self.HOST)
        self.assertEqual(5, self.calls)


if __name__ == "__main__":
    unittest.main()
