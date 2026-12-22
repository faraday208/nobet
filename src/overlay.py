"""Masaustu penceresinin mantigi: hangi oturum, ne zaman, neden gosterilir.

Pencereden (``overlay_window``) ve tkinter'dan habersizdir; ekransiz test edilir.

Panodan iki farki var, ikisi de "aninda" icin:

* :func:`live_state` hook olayinin anini transcript'in son yazimiyla karsilastirir.
  Pano, ``Stop``'tan sonra transcript 45 sn sessiz kalana kadar "calisiyor" der.
* :class:`Feed` sabit aralik yerine hook gunlugunu izler; olay dusunce hemen tarar.

Degisim, durum farkindan degil **yeni hook olayindan** anlasilir: 45 sn'den uzun
suren bir arac cagrisinda pano durumu "bitirdi"ye dusebilir, ama ortada yeni bir
``Stop`` yoktur ve pencere yanlis haber vermez.
"""

import os
import threading
import time

from . import remote
from . import scan
from . import settings as prefs

#: Olaydan bu kadar saniye sonrasina kadarki yazim, olayin kendi kuyrugudur.
SLACK_SECONDS = 2

#: Yeni bir degisimin seritte acik kaldigi sure.
SHOW_SECONDS = 12

#: Hook gunlugu ve izlenen transcript'ler bu aralikla yoklanir (yalnizca stat).
POLL_SECONDS = 0.25

#: Olay gelmese de bu aralikla taranir.
SCAN_SECONDS = 10

#: Haber verilen durumlar. Kapanma ve yeniden baslama kullanicinin kendi isidir.
ANNOUNCE = ("permission", "waiting", "done")

#: Seritte sayilan durumlar, gosterim sirasiyla.
COUNTED = ("permission", "waiting", "running", "done")


def live_state(row):
    """Oturumun gecikmesiz durumu; hesaplanamiyorsa taramanin dedigi."""
    state = row["state"]
    event_at = row.get("event_at") or 0
    if not event_at:
        return state
    event = row.get("event")
    moved_on = (row.get("written_at") or 0) - event_at > SLACK_SECONDS
    if event == "Notification" and moved_on:
        if state == "permission":
            return "running"  # izin beklerken yazilmaz; yazildiysa cevap verildi
        if state == "waiting" and row["idle_seconds"] < scan.LIVE_SECONDS:
            return "running"  # yeni istem girildi
    if event == "Stop" and state == "running" and not moved_on and not row.get("background"):
        return "done"
    return state


def _key(row):
    return row.get("host"), row["sid"]


class Tracker:
    """Taramalari alir, yeni degisimleri ayiklar, gosterilecek satirlari verir."""

    def __init__(self, show_seconds=SHOW_SECONDS):
        self.show_seconds = show_seconds
        self.rows = []
        self._primed = set()     # ilk taramasi alinmis makineler
        self._seen = {}          # oturum -> son gorulen olayin ani
        self._announced = {}     # oturum -> son haber verilen durum
        self._until = {}         # oturum -> seritte kalacagi an
        self._dismissed = {}     # oturum -> kapatildigi olayin ani

    def update(self, rows, hosts, now):
        """``hosts``: bu turda basariyla taranan makineler. Yeni degisimleri dondurur.

        Bir makinenin ilk taramasi sessizce ezberlenir; yoksa pencere acilinca
        saatler onceki olaylar yeni sanilir.
        """
        self.rows = [dict(row, live=live_state(row)) for row in rows]
        changes = []
        for row in self.rows:
            key, at, state = _key(row), row.get("event_at") or 0, row["live"]
            if at <= self._seen.get(key, 0):
                continue
            if state not in ANNOUNCE:
                # Stop'un hemen ardindan yazim geldiyse durum henuz oturmadi:
                # goruldu sayilmaz, oturunca haber verilir. Arka plan isi suren
                # oturum ise bitmis degildir; onun Stop'u sessizce gecilir.
                if row.get("event") != "Stop" or row.get("background"):
                    self._seen[key] = at
                self._until.pop(key, None)
                continue
            self._seen[key] = at
            # Claude Code tur bittikten 60 sn sonra "girdi bekliyor" da yollar;
            # "bitirdi" zaten gosterildiyse ayni haberin tekrari.
            repeat = (state == "waiting" and self._announced.get(key) == "done"
                      and row.get("state_label") == "girdi bekliyor")
            self._announced[key] = state
            if row.get("host") in self._primed and not repeat:
                self._until[key] = now + self.show_seconds
                changes.append(row)
        self._primed.update(hosts)
        return changes

    def counts(self):
        """``[(durum, sayi), ...]``; sifir olanlar yok."""
        states = [row["live"] for row in self.rows]
        return [(s, states.count(s)) for s in COUNTED if s in states]

    def fresh(self, now):
        """Seritte su an yeni bir degisim var mi."""
        return any(self._is_fresh(row, now) for row in self.rows)

    def _is_fresh(self, row, now):
        return row["live"] in ANNOUNCE and self._until.get(_key(row), 0) > now

    def _is_dismissed(self, row):
        return self._dismissed.get(_key(row)) == (row.get("event_at") or 0)

    def visible(self, now, expanded=False):
        """Gosterilecek satirlar: izin bekleyenler + yeni degisimler.

        ``expanded`` (fare ustunde): kapanmamis butun oturumlar.
        """
        if expanded:
            chosen = [r for r in self.rows if r["live"] != "closed"]
        else:
            chosen = [r for r in self.rows if not self._is_dismissed(r)
                      and (r["live"] == "permission" or self._is_fresh(r, now))]
        return sorted(chosen, key=lambda r: (scan.STATE_ORDER.get(r["live"], 9),
                                             r["idle_seconds"]))

    def dismiss(self, row):
        """Satiri, oturumda yeni bir olay olana kadar seritten kaldirir."""
        self._dismissed[_key(row)] = row.get("event_at") or 0
        self._until.pop(_key(row), None)


def _stamp(path):
    try:
        info = os.stat(path)
        return info.st_mtime_ns, info.st_size
    except OSError:
        return None


class Feed:
    """Arka planda tarar. Yerel ve uzak ayri donguler: yavas SSH yereli bekletmez."""

    def __init__(self, hours=None, local_scan=None, remote_fleet=None):
        self.hours = hours
        self.local_scan = local_scan or scan.scan
        # Yereli kendimiz tariyoruz; Fleet yalniz uzak makineler icin.
        self.fleet = remote_fleet or remote.Fleet(
            local_scan=lambda *a, **k: [], local_hook=lambda: True)
        self.version = 0
        self._errors = {}
        self._lock = threading.Lock()
        self._local = None
        self._remote = ([], [])
        self._watch = ()
        self._stop = threading.Event()

    def _values(self):
        locked = {} if self.hours is None else {"hours": self.hours}
        return prefs.effective(prefs.load(), locked)

    def signature(self):
        """Degisirse hemen taranacak dosyalarin damgasi.

        Hook gunlugunun yaninda bekleyen oturumlarin transcript'leri de izlenir:
        cevap verildiginde hook olayi dusmez, yalnizca transcript ilerler.
        """
        return tuple(_stamp(p) for p in (scan.events_path(),) + self._watch)

    @staticmethod
    def _select(rows, values):
        if values["auto_sessions"] == "main":
            return rows
        return [r for r in rows if r.get("origin") != "auto"]

    def scan_local(self):
        values = self._values()
        rows = self._select(self.local_scan(
            values["hours"], long_thresholds=prefs.thresholds(values)), values)
        for row in rows:
            row["host"] = None  # bu makine
        self._watch = tuple(r["path"] for r in rows
                            if r["state"] in ("permission", "waiting"))
        with self._lock:
            self._local = rows
            self.version += 1

    def scan_remote(self):
        values = self._values()
        rows, statuses = self.fleet.scan(
            values["hours"], long_thresholds=prefs.thresholds(values))
        hosts = [s["alias"] for s in statuses if s.get("ok") and not s.get("local")]
        with self._lock:
            self._remote = (self._select(rows, values), hosts)
            self.version += 1

    def snapshot(self):
        """``(surum, satirlar, taranan makineler)``; ilk tarama bitmediyse satirlar ``None``."""
        with self._lock:
            if self._local is None:
                return self.version, None, []
            rows, hosts = self._remote
            return self.version, self._local + rows, [None] + hosts

    @property
    def error(self):
        """Son taramanin hatasi (yerel once) ya da ``None``."""
        return self._errors.get("local") or self._errors.get("remote")

    def _guard(self, name, action):
        try:
            action()
            self._errors.pop(name, None)
        except Exception as exc:  # pencere yasamali; hata seritte gorunur
            self._errors[name] = "%s: %s" % (type(exc).__name__, exc)

    def _local_loop(self):
        last, due = None, 0
        while not self._stop.is_set():
            # Damga taramadan once alinir: tarama surerken gelen olay kacmasin.
            current, now = self.signature(), time.monotonic()
            if current != last or now >= due:
                self._guard("local", self.scan_local)
                due = time.monotonic() + SCAN_SECONDS
                # Izlenen dosya kumesi degismis olabilir; onlar yeniden damgalanir.
                last = (current[0],) + tuple(_stamp(p) for p in self._watch)
            self._stop.wait(POLL_SECONDS)

    def _remote_loop(self):
        while not self._stop.is_set():
            self._guard("remote", self.scan_remote)
            self._stop.wait(SCAN_SECONDS)

    def start(self):
        for target in (self._local_loop, self._remote_loop):
            threading.Thread(target=target, daemon=True).start()

    def stop(self):
        self._stop.set()
