"""overlay modulunun testleri: pencere ve ag gerekmez."""

import json
import os
import shutil
import tempfile
import time
import unittest

from src import overlay, overlay_window, scan
from tests.test_scan import assistant, write_jsonl


def row(sid="a", state="running", event=None, at=0, written=None, **kw):
    base = {"sid": sid, "host": None, "state": state, "event": event, "event_at": at,
            "written_at": at if written is None else written, "idle_seconds": 1,
            "background": 0, "state_label": ""}
    base.update(kw)
    return base


class LiveStateTests(unittest.TestCase):
    def test_stop_isDoneWithoutWaiting45Seconds(self):
        self.assertEqual("done", overlay.live_state(row(event="Stop", at=100, written=101)))

    def test_stop_newTurnStarted_isRunning(self):
        self.assertEqual("running", overlay.live_state(row(event="Stop", at=100, written=130)))

    def test_stop_backgroundWork_isRunning(self):
        self.assertEqual("running", overlay.live_state(
            row(event="Stop", at=100, background=1)))

    def test_permission_untouchedTranscript_staysPermission(self):
        self.assertEqual("permission", overlay.live_state(
            row(state="permission", event="Notification", at=100, written=94)))

    def test_permission_answered_isRunning(self):
        self.assertEqual("running", overlay.live_state(
            row(state="permission", event="Notification", at=100, written=140)))

    def test_waiting_newPrompt_isRunningOnlyWhileFresh(self):
        fresh = row(state="waiting", event="Notification", at=100, written=140)
        self.assertEqual("running", overlay.live_state(fresh))
        self.assertEqual("waiting", overlay.live_state(dict(fresh, idle_seconds=300)))

    def test_noEvent_keepsScannedState(self):
        self.assertEqual("idle", overlay.live_state(row(state="idle")))


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.tracker = overlay.Tracker(show_seconds=10)

    def _update(self, *rows, now=0, hosts=(None,)):
        return [r["sid"] for r in self.tracker.update(list(rows), list(hosts), now)]

    def _visible(self, now, **kw):
        return [r["sid"] for r in self.tracker.visible(now, **kw)]

    def test_firstScan_isSilent(self):
        self.assertEqual([], self._update(row(event="Stop", at=100)))
        self.assertEqual([], self._visible(1))

    def test_stop_showsThenFades(self):
        self._update(row())
        self.assertEqual(["a"], self._update(row(event="Stop", at=100), now=5))
        self.assertEqual(["a"], self._visible(6))
        self.assertEqual([], self._visible(16))

    def test_sameEvent_isAnnouncedOnce(self):
        self._update(row())
        self._update(row(event="Stop", at=100), now=5)
        # Yeni tur, sonra 45 sn'den uzun sessiz arac: pano "done" der, yeni Stop yok.
        self._update(row(event="Stop", at=100, written=130), now=30)
        self.assertEqual([], self._update(
            row(state="done", event="Stop", at=100, written=130), now=90))

    def test_stopWithTrailingWrite_isAnnouncedWhenSettled(self):
        self._update(row())
        self.assertEqual([], self._update(row(event="Stop", at=100, written=105), now=5))
        self.assertEqual(["a"], self._update(
            row(state="done", event="Stop", at=100, written=105), now=50))

    def test_stopWithBackground_isNeverAnnouncedLater(self):
        self._update(row())
        self._update(row(event="Stop", at=100, background=1), now=5)
        self.assertEqual([], self._update(row(state="done", event="Stop", at=100), now=90))

    def test_idlePromptAfterDone_isNotRepeated(self):
        self._update(row())
        self._update(row(event="Stop", at=100), now=5)
        self.assertEqual([], self._update(
            row(state="waiting", event="Notification", at=160, written=100,
                state_label="girdi bekliyor"), now=65))

    def test_permission_staysUntilAnswered(self):
        self._update(row())
        self.assertEqual(["a"], self._update(
            row(state="permission", event="Notification", at=100), now=5))
        self.assertEqual(["a"], self._visible(500))
        self._update(row(state="permission", event="Notification", at=100, written=600), now=505)
        self.assertEqual([], self._visible(505))

    def test_dismiss_hidesUntilNextEvent(self):
        waiting = row(state="permission", event="Notification", at=100)
        self._update(waiting)
        self.tracker.dismiss(waiting)
        self.assertEqual([], self._visible(1))
        self._update(dict(waiting, event_at=200, written_at=200), now=5)
        self.assertEqual(["a"], self._visible(6))

    def test_remoteHost_firstScanIsSilentThenAnnounces(self):
        self._update(row())
        remote = row(sid="r", host="devbox", event="Stop", at=100)
        self.assertEqual([], self._update(row(), remote, hosts=(None, "devbox")))
        self.assertEqual(["r"], self._update(
            row(), dict(remote, event_at=200, written_at=200), hosts=(None, "devbox")))

    def test_expanded_listsAllButClosed_actionFirst(self):
        self._update(row("run"), row("end", state="closed"),
                     row("perm", state="permission", event="Notification", at=100))
        self.assertEqual(["perm", "run"], self._visible(1, expanded=True))
        self.assertEqual([("permission", 1), ("running", 1)], self.tracker.counts())


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home
        self.transcript = os.path.join(self.home, "projects", "C--demo", "abc.jsonl")
        write_jsonl(self.transcript, [assistant()])
        self.feed = overlay.Feed(remote_fleet=mock_fleet())

    def tearDown(self):
        self.feed.stop()
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _event(self, name, **kw):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.1234567+00:00", time.gmtime())
        with open(scan.events_path(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(ts=stamp, event=name, sid="abc", **kw)) + "\n")

    def test_scan_exposesEventTimes(self):
        self._event("Stop")
        found = scan.scan()[0]
        self.assertEqual("Stop", found["event"])
        self.assertAlmostEqual(time.time(), found["event_at"], delta=5)
        self.assertEqual(int(os.path.getmtime(self.transcript)), found["written_at"])

    def test_loop_picksUpEventWithoutWaitingForInterval(self):
        self.feed.start()
        self._until(lambda rows: rows)
        self._event("Notification", msg="Claude needs your permission")
        started = time.monotonic()
        self._until(lambda rows: rows and rows[0]["state"] == "permission")
        self.assertLess(time.monotonic() - started, 3)

    def test_scanError_isReportedNotRaised(self):
        def broken(*_a, **_k):
            raise ValueError("bozuk")
        self.feed.local_scan = broken
        self.feed._guard("local", self.feed.scan_local)
        self.assertIn("bozuk", self.feed.error)

    def _until(self, check, timeout=5):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if check(self.feed.snapshot()[1]):
                return
            time.sleep(0.02)
        self.fail("beklenen durum gelmedi")


def mock_fleet():
    class Fleet:
        def scan(self, *_a, **_k):
            return [], []
    return Fleet()


class WindowHelperTests(unittest.TestCase):
    def test_place_centersAndStaysOnScreen(self):
        area = (0, 0, 1000, 500)
        self.assertEqual((400, 8), overlay_window.place(500, 8, 200, 50, area))
        self.assertEqual((800, 450), overlay_window.place(5000, 900, 200, 50, area))
        self.assertEqual((0, 0), overlay_window.place(-50, -9, 200, 50, area))

    def test_position_roundTripAndBrokenFile(self):
        folder = tempfile.mkdtemp(prefix="nobet-test-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        path = os.path.join(folder, "alt", "overlay.json")
        self.assertIsNone(overlay_window.load_position(path))
        overlay_window.save_position(120, 8, path)
        self.assertEqual((120, 8), overlay_window.load_position(path))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('{"x": "a"}')
        self.assertIsNone(overlay_window.load_position(path))

    def test_shorten_collapsesAndLimits(self):
        self.assertEqual("a b", overlay_window.shorten("a \n b"))
        self.assertEqual(10, len(overlay_window.shorten("x" * 50, 10)))


if __name__ == "__main__":
    unittest.main()
