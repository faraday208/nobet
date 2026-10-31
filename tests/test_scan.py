"""scan modulunun testleri.

Gercek ``~/.claude`` dizinine dokunmaz: her test kendi gecici CLAUDE_HOME'unu
kurar ve sahte transcript yazar.
"""

import json
import os
import shutil
import tempfile
import time
import unittest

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


if __name__ == "__main__":
    unittest.main()
