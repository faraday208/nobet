"""scan modulunun testleri.

Gercek ``~/.claude`` dizinine dokunmaz: her test kendi gecici CLAUDE_HOME'unu
kurar ve sahte transcript yazar.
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

from src import scan


def write_jsonl(path, entries):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for entry in entries:
            fh.write(json.dumps(entry) + "\n")


def assistant(tool=None, tokens=0, cwd="C:\\Workspace\\demo", branch=None):
    content = [{"type": "tool_use", "name": tool}] if tool else []
    message = {"content": content}
    if tokens:
        message["usage"] = {"input_tokens": tokens}
    entry = {"type": "assistant", "message": message, "cwd": cwd}
    if branch:
        entry["gitBranch"] = branch
    return entry


def user(content, meta=False):
    entry = {"type": "user", "message": {"role": "user", "content": content}}
    if meta:
        entry["isMeta"] = True
    return entry


def started(text):
    return user([{"type": "tool_result", "tool_use_id": "t", "content": text}])


def out_path(task_id):
    """Claude Code'un mesajina ekledigi cikti yolu; kimlik dosya adinda tekrar eder."""
    return "Output is being written to: C:/tmp/claude/p/s/tasks/%s.output" % task_id


def bg_start(task_id="b1"):
    return started("Command running in background with ID: %s. %s"
                   % (task_id, out_path(task_id)))


def notice(task_id="b1", status="completed"):
    return {"type": "queue-operation", "operation": "enqueue",
            "content": "<task-notification>\n<task-id>%s</task-id>\n"
                       "<status>%s</status>\n</task-notification>" % (task_id, status)}


def task_stop(task_id="b1"):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "TaskStop", "input": {"task_id": task_id}}]}}


IDLE_PROMPT = {"event": "Notification", "ntype": "idle_prompt",
               "msg": "Claude is waiting for your input"}


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home

    def tearDown(self):
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _background(self, entries):
        path = os.path.join(self.home, "projects", "p", "s.jsonl")
        write_jsonl(path, [assistant()] + entries)
        return scan._parse_transcript(path)["background"]

    def test_parse_startedAfterLastPrompt_countsAndIdlePromptRuns(self):
        n = self._background([user("sorgu"), assistant(), bg_start()])
        self.assertEqual(1, n)
        state, label = scan.classify(120, IDLE_PROMPT, n)
        self.assertEqual("running", state)
        self.assertEqual("arka planda 1 is", label)

    def test_parse_completionNotice_clearsAndIdlePromptWaits(self):
        n = self._background([user("sorgu"), bg_start(), notice()])
        self.assertEqual(0, n)
        self.assertEqual("waiting", scan.classify(120, IDLE_PROMPT, n)[0])

    def test_parse_attachmentCompletionNotice_alsoClears(self):
        text = "<task-notification><task-id>b1</task-id><status>failed</status></task-notification>"
        n = self._background([user("sorgu"), bg_start(),
                              {"type": "attachment",
                               "attachment": {"type": "queued_command", "prompt": text}}])
        self.assertEqual(0, n)

    def test_parse_runningStatusNotice_doesNotClear(self):
        self.assertEqual(1, self._background(
            [user("sorgu"), bg_start(), notice(status="running")]))

    def test_parse_newPromptWhileRunning_keepsPending(self):
        # Is surerken "ne durumdayiz?" diye sormak isi bitmis saydirmaz.
        self.assertEqual(1, self._background([bg_start(), user("ne durumdayiz?")]))

    def test_parse_realFormatsAfterPartialOutputAndAgentBlocks_counted(self):
        n = self._background([
            user("s"),
            # Zaman asiminda mesaj kismi ciktinin ARKASINA eklenir.
            started("satir 1\nsatir 2\n" + "x" * 500 + "\nCommand did not complete "
                    "within its 120s timeout and was moved to the background "
                    "(ID: bt1). " + out_path("bt1")),
            # Kismi cikti satir sonu olmadan biterse mesaj ayni satira yapisir.
            started("37 Command did not complete within its 90s timeout and was "
                    "moved to the background (ID: bt3). " + out_path("bt3")),
            # Kullanici mesaji gelince arka plana atilan komut.
            started("Command was moved to the background (ID: bt2) so that a "
                    "message that arrived while it was running could be handled. "
                    + out_path("bt2")),
            # Alt ajan cevabi text blok listesi olarak gelir.
            user([{"type": "tool_result", "tool_use_id": "t", "content": [
                {"type": "text", "text": "Async agent launched successfully. (internal)"
                                         "\nagentId: a1b2c3"}]}]),
        ])
        self.assertEqual(4, n)

    def test_parse_prefixedQuotesAnywhere_notCounted(self):
        # Diff, dosya okumasi ve grep ciktisi: kalip satir basinda degil.
        body = ('+    r"(?:Command running in background with ID: |moved"\n'
                '47\t    return started("Command running in background with ID: %s."\n'
                '144:_BG_AGENT_RE = re.compile(r"Async agent launched.*?agentId: x")\n')
        self.assertEqual(0, self._background([user("s"), started(body)]))

    def test_parse_quotedStartNearTopOfToolOutput_notCounted(self):
        # Teshis betigi ciktisinin ilk satirinda alintilanan baslangic metni.
        quoted = started('10:28:29 user | "content": "Command running in background '
                         'with ID: b9. Output is being written to: x"')
        self.assertEqual(0, self._background([user("s"), quoted]))

    def test_parse_quotedNoticeInToolOutput_doesNotClear(self):
        # Okunan dosya / log icinde gecen bildirim metni gercek kapanis degildir.
        quoted = started("dosya: <task-notification><task-id>b1</task-id>"
                         "<status>completed</status></task-notification>")
        self.assertEqual(1, self._background([user("s"), bg_start(), quoted]))

    def test_parse_taskStop_clears(self):
        self.assertEqual(0, self._background([user("s"), bg_start(), task_stop()]))

    def test_parse_movedToBackgroundAndWorkflowForms_counted(self):
        n = self._background([
            user("s"),
            started("Command did not complete within its 60s timeout and was "
                    "moved to the background (ID: x1). " + out_path("x1")),
            started("Workflow launched in background. Task ID: wt9"),
            started("Async agent launched successfully.\nagentId: ae32a9 (internal)"),
        ])
        self.assertEqual(3, n)

    def test_parse_startTextDeepInsideToolOutput_notCounted(self):
        body = "diff:" + "x" * 400 + ' "moved to the background (ID: x1). Output"'
        n = self._background([user("s"), assistant(), started(body)])
        self.assertEqual(0, n)
        self.assertEqual("done", scan.classify(120, {"event": "Stop"}, n)[0])

    def test_parse_otherTaskNoticeAndMetaRecords_keepPending(self):
        n = self._background([
            user("s"), bg_start("b1"),
            user("<task-notification>\n<task-id>zz</task-id>\n"
                 "<status>completed</status>\n</task-notification>"),
            user([{"type": "text", "text": "meta"}], meta=True),
        ])
        self.assertEqual(1, n)

    def test_classify_permissionWithBackground_staysPermission(self):
        event = {"event": "Notification", "ntype": "permission_prompt",
                 "msg": "Claude needs your permission to use Bash"}
        self.assertEqual("permission", scan.classify(120, event, 2)[0])

    def test_classify_stopWithBackground_running_otherwiseDone(self):
        self.assertEqual("running", scan.classify(120, {"event": "Stop"}, 1)[0])
        self.assertEqual("done", scan.classify(120, {"event": "Stop"}, 0)[0])

    def test_classify_noEventWithBackground_runsUntilLimit(self):
        self.assertEqual("running", scan.classify(3600, None, 1)[0])
        past = scan.BACKGROUND_MAX_SECONDS + 1
        self.assertEqual("idle", scan.classify(past, None, 1)[0])
        self.assertEqual("waiting", scan.classify(past, IDLE_PROMPT, 1)[0])

    def test_classify_twoArgumentCall_unchanged(self):
        self.assertEqual(scan.classify(600, IDLE_PROMPT),
                         scan.classify(600, IDLE_PROMPT, 0))
        self.assertEqual(("waiting", "girdi bekliyor"), scan.classify(600, IDLE_PROMPT))

    def test_scan_recordCarriesBackground(self):
        path = os.path.join(self.home, "projects", "p", "sess-bg.jsonl")
        write_jsonl(path, [assistant(), user("s"), bg_start()])
        old = time.time() - 300
        os.utime(path, (old, old))
        row = scan.scan()[0]
        self.assertEqual(1, row["background"])
        self.assertEqual("running", row["state"])


class OriginTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        patcher = unittest.mock.patch.dict(os.environ, {"CLAUDE_HOME": self.home})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_originOf_mapsEntrypoints(self):
        for value, want in (("cli", "user"), (None, "user"), ("claude-vscode", "user"),
                            ("sdk-py", "auto"), ("sdk-cli", "auto"), ("sdk-ts", "auto"),
                            (5, "user")):
            self.assertEqual(want, scan.origin_of(value), value)

    def test_parse_entrypoint_firstNonEmptyWins_andClipped(self):
        path = os.path.join(self.home, "projects", "p", "e.jsonl")
        write_jsonl(path, [{"type": "user", "entrypoint": ""},
                           dict(assistant(), entrypoint="x" * 80),
                           dict(assistant(), entrypoint="cli")])
        self.assertEqual("x" * 40, scan._parse_transcript(path)["entrypoint"])

    def test_parse_noEntrypoint_isNone(self):
        path = os.path.join(self.home, "projects", "p", "n.jsonl")
        write_jsonl(path, [assistant()])
        self.assertIsNone(scan._parse_transcript(path)["entrypoint"])

    def test_scan_recordCarriesEntrypointAndOrigin(self):
        write_jsonl(os.path.join(self.home, "projects", "p", "a.jsonl"),
                    [dict(assistant(), entrypoint="sdk-py")])
        write_jsonl(os.path.join(self.home, "projects", "p", "b.jsonl"),
                    [dict(assistant(), entrypoint="cli")])
        got = {r["sid"]: (r["entrypoint"], r["origin"]) for r in scan.scan()}
        self.assertEqual({"a": ("sdk-py", "auto"), "b": ("cli", "user")}, got)


def stamped(entry, iso_time):
    entry["timestamp"] = iso_time
    return entry


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(epoch))


def bg_use(use_id, desc):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": use_id, "name": "Bash",
         "input": {"description": desc}}]}}


def result_for(use_id, text, when):
    return stamped(user([{"type": "tool_result", "tool_use_id": use_id,
                          "content": text}]), when)


class LongTaskTests(unittest.TestCase):
    NOW = 1_800_000_000

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home

    def tearDown(self):
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _path(self, entries, mtime_ago=300):
        path = os.path.join(self.home, "projects", "p", "sess-long.jsonl")
        write_jsonl(path, [assistant()] + entries)
        os.utime(path, (self.NOW - mtime_ago, self.NOW - mtime_ago))
        return path

    def _row(self, entries, mtime_ago=300):
        self._path(entries, mtime_ago)
        return scan.scan(now=self.NOW)[0]

    def _shell(self, minutes, task="b1", desc="derleme"):
        when = iso(self.NOW - minutes * 60)
        return [bg_use("u" + task, desc),
                result_for("u" + task, "Command running in background with ID: %s. %s"
                           % (task, out_path(task)), when)]

    def test_parse_kinds_detected(self):
        path = self._path([
            started("Command running in background with ID: s1. " + out_path("s1")),
            started("Workflow launched in background. Task ID: w1"),
            started("Async agent launched successfully.\nagentId: a1"),
        ])
        bg = {t["id"]: t["kind"] for t in scan._parse_transcript(path)["_bg"]}
        self.assertEqual({"s1": "shell", "w1": "workflow", "a1": "agent"}, bg)

    def test_parse_zTimestamp_parsedAndBadOneIsNone(self):
        self.assertEqual(1_793_528_909, scan._epoch("2026-11-01T10:28:29.484Z"))
        for bad in ("bozuk", "", None, 5):
            self.assertIsNone(scan._epoch(bad))

    def test_scan_badTimestamp_noWarning(self):
        row = self._row([result_for("u", "Command running in background with ID: b1. "
                                    + out_path("b1"), "bozuk")])
        self.assertEqual(1, row["background"])
        self.assertEqual(0, row["bg_long"])

    def test_scan_descFromToolUse_andWorkflowSummary(self):
        row = self._row(self._shell(40, desc="x" * 300))
        self.assertEqual(120, len(row["bg_long_desc"]))
        when = iso(self.NOW - 130 * 60)
        row = self._row([result_for("w", "Workflow launched in background. Task ID: w1\n"
                                    "Summary: Gece testi", when)])
        self.assertEqual("Gece testi", row["bg_long_desc"])
        self.assertEqual("w1", row["bg_long_id"])

    def test_scan_shellThreshold_29Under_31Over(self):
        self.assertEqual(0, self._row(self._shell(29))["bg_long"])
        row = self._row(self._shell(31))
        self.assertEqual(1, row["bg_long"])
        self.assertEqual(31 * 60, row["bg_long_age"])
        self.assertEqual(self.NOW - 31 * 60, row["bg_long_started"])

    def test_scan_workflowThreshold_119Under_121Over(self):
        def wf(minutes):
            return [result_for("w", "Workflow launched in background. Task ID: w1",
                               iso(self.NOW - minutes * 60))]
        self.assertEqual(0, self._row(wf(119))["bg_long"])
        self.assertEqual(1, self._row(wf(121))["bg_long"])

    def test_scan_multipleLong_countsAndPicksOldest(self):
        row = self._row(self._shell(40, "b1", "yeni") + self._shell(90, "b2", "eski")
                        + self._shell(5, "b3", "kisa"))
        self.assertEqual(2, row["bg_long"])
        self.assertEqual("b2", row["bg_long_id"])
        self.assertEqual("eski", row["bg_long_desc"])

    def test_scan_customThresholds_replaceDefaults(self):
        self._path(self._shell(10))
        row = scan.scan(now=self.NOW, long_thresholds={"shell": 5 * 60, "agent": 300,
                                                       "workflow": 7200})[0]
        self.assertEqual(1, row["bg_long"])
        self._path(self._shell(40))
        row = scan.scan(now=self.NOW, long_thresholds={"shell": 3600, "agent": 3600,
                                                       "workflow": 7200})[0]
        self.assertEqual(0, row["bg_long"])

    def test_cleanThresholds_badValuesFallBackPerKind(self):
        default = scan.LONG_TASK_SECONDS
        self.assertEqual(default, scan.clean_thresholds(None))
        self.assertEqual(default, scan.clean_thresholds("x"))
        bad = {"shell": True, "agent": -5, "workflow": "7200", "yok": 1}
        self.assertEqual(default, scan.clean_thresholds(bad))
        mixed = scan.clean_thresholds({"shell": 60, "agent": 0, "workflow": 120})
        self.assertEqual({"shell": 60, "agent": default["agent"], "workflow": 120}, mixed)

    def test_scan_internalBgNotInRecord(self):
        self.assertNotIn("_bg", self._row(self._shell(40)))

    def test_scan_idleBeyondLimit_noLong(self):
        row = self._row(self._shell(40), mtime_ago=scan.BACKGROUND_MAX_SECONDS + 10)
        self.assertEqual(0, row["bg_long"])
        self.assertIsNone(row["bg_long_id"])

    def test_scan_closedTask_notLong(self):
        row = self._row(self._shell(40) + [notice("b1")])
        self.assertEqual(0, row["bg_long"])
        self.assertEqual(0, row["background"])


class ClassifyTests(unittest.TestCase):
    def test_classify_notificationWaitingForInput_returnsWaiting(self):
        event = {"event": "Notification", "msg": "Claude is waiting for your input"}
        state, label = scan.classify(600, event)
        self.assertEqual("waiting", state)
        self.assertEqual("girdi bekliyor", label)

    def test_classify_notificationPermission_returnsPermission(self):
        event = {"event": "Notification", "msg": "Needs your permission to run Bash"}
        state, _ = scan.classify(600, event)
        self.assertEqual("permission", state)

    def test_classify_recentWriteWithoutEvent_returnsRunning(self):
        state, _ = scan.classify(scan.LIVE_SECONDS - 1, None)
        self.assertEqual("running", state)

    def test_classify_stopEventAfterIdleWindow_returnsDone(self):
        state, _ = scan.classify(600, {"event": "Stop"})
        self.assertEqual("done", state)

    def test_classify_noEventAndStaleFile_returnsIdle(self):
        state, _ = scan.classify(9999, None)
        self.assertEqual("idle", state)

    def test_classify_waitingBeatsRunning_whenBothApply(self):
        # Oturum az once yazmis olsa bile "seni bekliyor" oncelikli olmali:
        # aksiyon gerektiren tek durum bu.
        event = {"event": "Notification", "msg": "Claude is waiting for your input"}
        state, _ = scan.classify(1, event)
        self.assertEqual("waiting", state)

    def test_classify_sessionEndWithExitReason_returnsClosed(self):
        event = {"event": "SessionEnd", "reason": "exit"}
        state, label = scan.classify(600, event)
        self.assertEqual("closed", state)
        self.assertEqual("kapandi (exit)", label)

    def test_classify_sessionEndWithClearReason_returnsRestarted(self):
        # /clear terminali kapatmaz; oturum ayni pencerede devam ediyor.
        state, _ = scan.classify(600, {"event": "SessionEnd", "reason": "clear"})
        self.assertEqual("restarted", state)

    def test_classify_sessionEndWithResumeReason_returnsRestarted(self):
        state, _ = scan.classify(600, {"event": "SessionEnd", "reason": "resume"})
        self.assertEqual("restarted", state)

    def test_classify_sessionEndWithoutReason_returnsClosed(self):
        state, label = scan.classify(600, {"event": "SessionEnd"})
        self.assertEqual("closed", state)
        self.assertEqual("kapandi (?)", label)

    def test_classify_closedBeatsRunning_whenBothApply(self):
        # Kapanan terminalin transcript'i saniyeler once yazilmis olur;
        # kapali oturum panoda "calisiyor" gorunmemeli.
        state, _ = scan.classify(1, {"event": "SessionEnd", "reason": "exit"})
        self.assertEqual("closed", state)

    def test_classify_preCompactWhileRecent_returnsRunning(self):
        # Compact transcript'e satir yazmaz; normal canlilik esigi (45 sn)
        # asilsa bile oturum calisiyor sayilmali, yoksa panoda "bosta" gorunur.
        state, label = scan.classify(200, {"event": "PreCompact"})
        self.assertEqual("running", state)
        self.assertEqual("baglam budaniyor", label)

    def test_classify_preCompactLongPast_fallsBackToIdle(self):
        # COMPACT_SECONDS asildiktan sonra PreCompact artik canlilik kaniti degil.
        state, _ = scan.classify(scan.COMPACT_SECONDS + 60, {"event": "PreCompact"})
        self.assertEqual("idle", state)


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home
        self.projects = os.path.join(self.home, "projects")

    def tearDown(self):
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _session(self, project, sid, entries, age_seconds=0):
        path = os.path.join(self.projects, project, sid + ".jsonl")
        write_jsonl(path, entries)
        if age_seconds:
            old = time.time() - age_seconds
            os.utime(path, (old, old))
        return path

    def test_scan_sessionWithMessages_returnsRecord(self):
        self._session("C--Workspace-demo", "abcdef12-0000", [
            {"type": "ai-title", "aiTitle": "Ornek oturum"},
            {"type": "last-prompt", "lastPrompt": "ornek gorev"},
            {"type": "permission-mode", "permissionMode": "auto"},
            assistant(tool="Bash", tokens=1500, branch="main"),
            assistant(tool="Bash"),
            assistant(tool="Edit"),
        ])

        rows = scan.scan()

        self.assertEqual(1, len(rows))
        row = rows[0]
        self.assertEqual("Ornek oturum", row["title"])
        self.assertEqual("ornek gorev", row["last_prompt"])
        self.assertEqual("auto", row["mode"])
        self.assertEqual("main", row["branch"])
        self.assertEqual(3, row["messages"])
        self.assertEqual(1500, row["tokens"])
        self.assertEqual({"Bash": 2, "Edit": 1}, row["tools"])
        self.assertEqual("abcdef12", row["short"])

    def test_scan_sessionOlderThanWindow_isExcluded(self):
        self._session("C--Workspace-demo", "old-session", [assistant(tool="Read")],
                      age_seconds=20 * 3600)

        self.assertEqual([], scan.scan(window_hours=12))

    def test_scan_transcriptWithoutAssistantMessages_isExcluded(self):
        # Acilip hic konusulmamis oturum panoyu kirletmemeli.
        self._session("C--Workspace-demo", "empty-session", [
            {"type": "ai-title", "aiTitle": "bos"},
        ])

        self.assertEqual([], scan.scan())

    def test_scan_multipleSessions_ordersAttentionFirst(self):
        self._session("C--Workspace-demo", "idle-one", [assistant()], age_seconds=3600)
        self._session("C--Workspace-demo", "waiting-one", [assistant()], age_seconds=3600)

        with open(scan.events_path(), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "sid": "waiting-one",
                "event": "Notification",
                "msg": "Claude is waiting for your input",
            }) + "\n")

        rows = scan.scan()

        self.assertEqual(["waiting-one", "idle-one"], [r["sid"] for r in rows])

    def test_scan_closedSession_sortsLast(self):
        # Kapali oturum az once yazmis olsa bile listenin dibine inmeli.
        self._session("C--Workspace-demo", "closed-one", [assistant()])
        self._session("C--Workspace-demo", "idle-one", [assistant()], age_seconds=3600)

        with open(scan.events_path(), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "sid": "closed-one",
                "event": "SessionEnd",
                "reason": "exit",
            }) + "\n")

        rows = scan.scan()

        self.assertEqual(["idle-one", "closed-one"], [r["sid"] for r in rows])

    def test_scan_sessionWithSubagents_countsChildren(self):
        path = self._session("C--Workspace-demo", "parent-session", [assistant()])
        side = path[:-6]
        os.makedirs(os.path.join(side, "subagents", "workflows", "wf_1"))
        write_jsonl(os.path.join(side, "subagents", "agent-a.jsonl"), [assistant()])

        row = scan.scan()[0]

        self.assertEqual(1, row["subagents"])
        self.assertEqual(1, row["workflows"])

    def test_scan_corruptEventLine_isSkipped(self):
        # Bes oturum ayni gunluge yazar; yarim kalmis satir panoyu dusurmemeli.
        self._session("C--Workspace-demo", "sess-1", [assistant()])
        with open(scan.events_path(), "w", encoding="utf-8") as fh:
            fh.write("{bozuk satir\n")
            fh.write(json.dumps({"sid": "sess-1", "event": "Stop"}) + "\n")

        rows = scan.scan()

        self.assertEqual(1, len(rows))

    def test_readEvents_fileStartingWithBom_keepsFirstEvent(self):
        # Windows PowerShell 5.1 yeni gunlugun basina BOM yazar; ilk olay
        # (cogunlukla ilk oturumun SessionStart'i) kaybolmamali.
        with open(scan.events_path(), "w", encoding="utf-8-sig") as fh:
            fh.write(json.dumps({"sid": "ilk", "event": "SessionStart"}) + "\n")
            fh.write(json.dumps({"sid": "ikinci", "event": "Stop"}) + "\n")

        events = scan.read_events()

        self.assertEqual(["ikinci", "ilk"], sorted(events))


class RegistryTests(unittest.TestCase):
    """Kapanis olayi yazilmayan oturum: Claude Code'un acik oturum listesine bakilir."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home
        self.sessions = os.path.join(self.home, "sessions")

    def tearDown(self):
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _session(self, sid, event=IDLE_PROMPT, entrypoint="cli"):
        path = os.path.join(self.home, "projects", "p", sid + ".jsonl")
        entry = assistant()
        if entrypoint:
            entry["entrypoint"] = entrypoint
        write_jsonl(path, [entry])
        old = time.time() - 3600
        os.utime(path, (old, old))
        if event:
            with open(scan.events_path(), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(dict(event, sid=sid)) + "\n")

    def _register(self, sid, pid, **fields):
        os.makedirs(self.sessions, exist_ok=True)
        with open(os.path.join(self.sessions, "%s.json" % pid), "w", encoding="utf-8") as fh:
            json.dump(dict(fields, pid=pid, sessionId=sid), fh)

    def _states(self):
        return {r["sid"]: r["state"] for r in scan.scan()}

    def _dead_pid(self):
        proc = subprocess.Popen([sys.executable, "-c", ""])
        proc.wait()
        return proc.pid

    def test_scan_waitingButNotRegistered_isClosed(self):
        # Hatanin kendisi: kapanan sohbet "seni bekliyor" diye kaliyordu.
        self._session("kapali")
        self._session("acik")
        self._register("acik", os.getpid())

        self.assertEqual({"acik": "waiting", "kapali": "closed"}, self._states())

    def test_scan_emptyRegistry_everyOpenLookingStateIsClosed(self):
        os.makedirs(self.sessions)
        self._session("izin", {"event": "Notification", "msg": "Claude needs your permission"})
        self._session("bitti", {"event": "Stop"})
        self._session("olaysiz", None)

        self.assertEqual({"closed"}, set(self._states().values()))
        self.assertEqual("kapandi (kayit yok)", scan.scan()[0]["state_label"])

    def test_scan_noRegistryDirectory_keepsEventState(self):
        # Listeyi tutmayan Claude Code surumu: bilgi yok, kapandi denemez.
        self._session("s")

        self.assertEqual({"s": "waiting"}, self._states())

    def test_scan_unreadableRegistryEntry_keepsEventState(self):
        # Yarim yazilmis kayit bu oturumun olabilir.
        self._session("s")
        os.makedirs(self.sessions)
        for broken in ("{yarim", "[]", '{"pid": 1}', '{"sessionId": "x", "pid": "1"}'):
            with open(os.path.join(self.sessions, "1.json"), "w", encoding="utf-8") as fh:
                fh.write(broken)
            self.assertEqual({"s": "waiting"}, self._states(), broken)

    def test_scan_otherEntrypoints_keepEventState(self):
        # Masaustu, SDK ve bilinmeyen kaynagin listeye yazildigi dogrulanmadi.
        os.makedirs(self.sessions)
        self._session("masaustu", entrypoint="claude-desktop")
        self._session("sdk", entrypoint="sdk-py")
        self._session("bilinmeyen", entrypoint=None)

        self.assertEqual({"waiting"}, set(self._states().values()))

    def test_scan_restartedSession_staysRestarted(self):
        # /clear listeyi yeni kimlige gecirir; eski kimlik "yeniden basladi" kalir.
        os.makedirs(self.sessions)
        self._session("eski", {"event": "SessionEnd", "reason": "clear"})

        self.assertEqual({"eski": "restarted"}, self._states())

    def test_scan_registeredButProcessDead_isClosed(self):
        # Zorla oldurulen surec kaydini silemez.
        self._session("s")
        self._register("s", self._dead_pid())

        self.assertEqual({"s": "closed"}, self._states())

    @unittest.skipUnless(os.name == "nt" or sys.platform.startswith("linux"),
                         "surec baslangici yalniz Windows ve Linux'ta okunur")
    def test_scan_pidReusedByAnotherProcess_isClosed(self):
        self._session("s")
        self._register("s", os.getpid(), procStart="1")
        self.assertEqual({"s": "closed"}, self._states())

        self._register("s", os.getpid(), procStart=scan._process_start(os.getpid()))
        self.assertEqual({"s": "waiting"}, self._states())

    def test_scan_answeredAfterNotification_isRunning(self):
        # Cevap ya da onay hook'a olay dusurmez; liste "busy" yazar.
        asked = {"ts": "2026-12-26T12:00:00.1234567+00:00"}
        at = scan.event_epoch(asked) * 1000
        self._session("cevap", dict(IDLE_PROMPT, **asked))
        self._session("onay", dict(asked, event="Notification",
                                   msg="Claude needs your permission"))
        for sid in ("cevap", "onay"):
            os.makedirs(self.sessions, exist_ok=True)
            with open(os.path.join(self.sessions, sid + ".json"), "w", encoding="utf-8") as fh:
                json.dump({"pid": os.getpid(), "sessionId": sid, "status": "busy",
                           "statusUpdatedAt": at + 5000}, fh)

        self.assertEqual({"cevap": "running", "onay": "running"}, self._states())

    def test_scan_notAnsweredYet_keepsAsking(self):
        asked = {"ts": "2026-12-26T12:00:00.1234567+00:00"}
        at = scan.event_epoch(asked) * 1000
        self._session("s", dict(asked, event="Notification",
                                msg="Claude needs your permission"))
        for fields in ({"status": "waiting", "statusUpdatedAt": at + 5000},
                       {"status": "idle", "statusUpdatedAt": at + 5000},
                       # Istek "busy"den sonra geldi: durum guncellenmemis olabilir.
                       {"status": "busy", "statusUpdatedAt": at - 5000},
                       {"status": "busy", "statusUpdatedAt": "bozuk"},
                       {"status": "busy"}):
            self._register("s", os.getpid(), **fields)
            self.assertEqual({"s": "permission"}, self._states(), fields)

    def test_scan_busyWithoutNotification_keepsEventState(self):
        self._session("s", {"event": "Stop"})
        self._register("s", os.getpid(), status="busy", statusUpdatedAt=4102444800000)

        self.assertEqual({"s": "done"}, self._states())

    def test_scan_processOfAnotherDomain_countsAsOpen(self):
        # ~/.claude'u paylasan konteynerin ya da WSL'in pid'i buradan gorulemez.
        self._session("s")
        self._register("s", self._dead_pid(), pidDomain="baska:makine:pid:[1]")

        self.assertEqual({"s": "waiting"}, self._states())


class PulseTests(unittest.TestCase):
    START = 1_766_340_000  # 2025-12-21T18:00:00Z

    @staticmethod
    def stamp(epoch):
        return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(epoch))

    def pulse(self, *offsets, span=14400):
        return scan._pulse([self.stamp(self.START + x) for x in offsets],
                           self.START, self.START + span)

    def test_pulse_hasFixedLengthAndPutsNowLast(self):
        pulse = self.pulse(0, 14400)
        self.assertEqual(scan.PULSE_SLOTS, len(pulse))
        self.assertEqual("1", pulse[0])
        self.assertEqual("1", pulse[-1])
        self.assertEqual("0" * (scan.PULSE_SLOTS - 2), pulse[1:-1])

    def test_pulse_busierSlotIsHigher(self):
        self.assertEqual(["1", "2", "3", "4"],
                         [self.pulse(*[5] * n)[0] for n in (1, 3, 8, 20)])

    def test_pulse_ignoresOutsideWindowAndBrokenStamps(self):
        stamps = [None, 5, "bozuk", self.stamp(self.START - 60), self.stamp(self.START + 99999)]
        self.assertEqual("0" * scan.PULSE_SLOTS,
                         scan._pulse(stamps, self.START, self.START + 14400))

    def test_scan_longTranscript_keepsActivityBeforeTheTail(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        now = time.time()
        early = dict(assistant(), timestamp=self.stamp(now - 11 * 3600))
        late = dict(assistant(), timestamp=self.stamp(now - 60))
        write_jsonl(os.path.join(home, "projects", "p", "s1.jsonl"),
                    [early] + [late] * scan.TAIL_LINES)
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_HOME": home}):
            row = scan.scan(window_hours=12, now=now)[0]
        self.assertEqual("1", row["pulse"].strip("0")[0])
        self.assertLess(row["pulse"].index("1"), scan.PULSE_SLOTS // 6)
        self.assertNotIn("_stamps", row)


if __name__ == "__main__":
    unittest.main()
