"""Uzak makinelerdeki Claude oturumlarini SSH uzerinden tarar.

Uzak makineye hicbir sey kurulmaz: ``scan`` ve ``install`` modullerinin kaynagi
tek bir betige gomulur ve ``ssh <takma ad> <python> -`` ile stdin'den calistirilir.
Geriye yalnizca kucuk bir JSON doner; ham transcript (uzak makinede 12 saatte onlarca MB)
kablodan hic gecmez. Her zaman yereldeki kod kosar, uzak tarafta surum kaymasi
olmaz. ``idle_seconds`` uzakta hesaplandigi icin makineler arasi saat farki da
sonucu bozmaz.

Uzaktan gelen kayit guvenilmez kabul edilir: ``sanitize`` tipleri zorlar, metni
kirpar; ``render`` zaten her alani HTML olarak kacar.
"""

import concurrent.futures
import json
import os
import re
import socket
import subprocess
import time

from . import hosts as registry
from . import i18n
from . import install as installer
from . import scan

#: Baglanti kurulamazsa ssh bu surede vazgecer.
CONNECT_TIMEOUT = 5

#: Tum islemin ust siniri (baglanti + uzak tarama).
SCAN_TIMEOUT = 30
PROBE_TIMEOUT = 30
INSTALL_TIMEOUT = 45

#: Erisilemeyen makine bu kadar sure tekrar denenmez; kapali bir makine her
#: dongude ConnectTimeout kadar bekletmesin.
RETRY_SECONDS = 60

#: Uzaktan gelen metin alanlarinin ust siniri (panoda zaten 150'de kirpiliyor).
TEXT_LIMIT = 400

#: Ekleme sirasinda denenen Python komutlari. Windows'ta ``python3`` Microsoft
#: Store kisayoluna duser ve hata verir; o yuzden ikisi sirayla denenir.
PROBE_PYTHONS = ("python3", "python")

SSH_OPTIONS = (
    "-o", "BatchMode=yes",              # parola sorulursa asilma, hata don
    "-o", "ConnectTimeout=%d" % CONNECT_TIMEOUT,
    "-o", "ServerAliveInterval=5",
    "-o", "ServerAliveCountMax=2",
)

#: Uzak betigin cevap satiri bu onekle baslar; araya karisan baska cikti atlanir.
MARKER = "NOBET-JSON "

#: Uzaga gonderilen moduller (``install`` -> ``scan`` goreli import'u calismali).
SHIPPED = ("fsutil", "scan", "install")

_HERE = os.path.dirname(os.path.abspath(__file__))
_HOOK_SOURCE = os.path.join(os.path.dirname(_HERE), "hooks", "session-log.py")


class RemoteError(Exception):
    """Uzak islem basarisiz oldu (makineye ulasildi ya da ulasilamadi).

    ``code`` (i18n'de ``rerr_<kod>``) ve ``args`` verilirse arayuz hatayi kendi
    dilinde gosterebilir; ``str(e)`` her durumda Turkce metindir. Kodsuz
    (``RemoteError("metin")``) hata ham metin olarak gosterilir.
    """

    def __init__(self, message=None, code=None, args=None):
        self.code = code
        self.args_map = dict(args or {})
        if message is None:
            message = i18n.text("tr", "rerr_" + code, **self.args_map) if code else ""
        super().__init__(message)

    def translate(self, lang):
        """Kodu varsa ``lang`` dilinde, yoksa ham metin."""
        if self.code and ("rerr_" + self.code) in i18n.STRINGS["tr"]:
            try:
                return i18n.text(lang, "rerr_" + self.code, **self.args_map)
            except (KeyError, IndexError):
                pass
        return str(self)


class ConnectError(RemoteError):
    """Makineye hic ulasilamadi (ssh cikis kodu 255)."""


# Uzak tarafta calisan kod. Yalnizca ASCII; kaynaklar ``ascii()`` ile gomulur,
# boylece uzak Python'un stdin kodlamasi ne olursa olsun betik ayni okunur.
_PRELUDE = r'''
import json, os, platform, socket, sys, types


def _load(pkg, sources):
    package = types.ModuleType(pkg)
    package.__path__ = []
    sys.modules[pkg] = package
    for name, source in sources:
        module = types.ModuleType(pkg + "." + name)
        module.__package__ = pkg
        sys.modules[module.__name__] = module
        exec(compile(source, "<nobet:%s>" % name, "exec"), module.__dict__)
        setattr(package, name, module)
    return package


def _hook_installed(pkg):
    try:
        return bool(pkg.install.status()["complete"])
    except Exception:
        return False


def _hook_missing(pkg):
    try:
        return list(pkg.install.status()["missing"])
    except Exception:
        return list(pkg.install.MANAGED_EVENTS)


def _probe(pkg, args):
    home = pkg.scan.claude_home()
    sessions = len(pkg.scan.scan(args.get("hours", 12))) if os.path.isdir(home) else 0
    return {"hostname": socket.gethostname(), "os": platform.system(),
            "version": platform.python_version(), "claude_home": os.path.isdir(home),
            "sessions": sessions, "hook": _hook_installed(pkg)}


def _scan(pkg, args):
    limit = args.get("text_limit", 400)
    rows = pkg.scan.scan(args["hours"], long_thresholds=args.get("long"))
    for row in rows:
        row.pop("path", None)
        for key, value in list(row.items()):
            if isinstance(value, str) and len(value) > limit:
                row[key] = value[:limit]
    return {"hostname": socket.gethostname(), "rows": rows, "hook": _hook_installed(pkg),
            "hook_missing": _hook_missing(pkg)}


def _hook_dir(args):
    if args.get("hook_dir"):
        return args["hook_dir"]
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(
            os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "nobet")


def _install(pkg, args):
    directory = _hook_dir(args)
    os.makedirs(directory, exist_ok=True)
    script = os.path.join(directory, "session-log.py")
    # Her olayda calisan script yarim yazilmis kalmasin.
    pkg.fsutil.atomic_write_text(script, args["hook_source"])
    result = pkg.install.install(script=script, python=sys.executable)
    result.update(hostname=socket.gethostname(), script=script)
    return result


def _uninstall(pkg, args):
    result = pkg.install.uninstall()
    result["hostname"] = socket.gethostname()
    return result


def _status(pkg, args):
    result = pkg.install.status()
    result["hostname"] = socket.gethostname()
    return result


_ACTIONS = {"probe": _probe, "scan": _scan, "install": _install,
            "uninstall": _uninstall, "status": _status}


def _run(action, args, sources):
    try:
        payload = _ACTIONS[action](_load("nobet_remote", sources), args)
        payload["ok"] = True
    except Exception as exc:
        payload = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    sys.stdout.write("NOBET-JSON " + json.dumps(payload, ensure_ascii=True) + "\n")
    sys.stdout.flush()
'''


def module_source(name):
    with open(os.path.join(_HERE, name + ".py"), encoding="utf-8") as fh:
        return fh.read()


def hook_source():
    with open(_HOOK_SOURCE, encoding="utf-8") as fh:
        return fh.read()


def build_script(action, args=None):
    """Uzakta calisacak, kendi kendine yeten ASCII betik."""
    sources = [(name, module_source(name)) for name in SHIPPED]
    call = "\n_run(%s, %s, %s)\n" % (ascii(action), ascii(args or {}), ascii(sources))
    return _PRELUDE + call


def ssh_command(alias, python):
    """``ssh`` komut satiri. Ad ve Python komutu once dogrulanir."""
    if not registry.valid_alias(alias):
        raise ValueError("gecersiz takma ad: %r" % (alias,))
    if not registry.valid_python(python):
        raise ValueError("gecersiz Python komutu: %r" % (python,))
    return ["ssh"] + list(SSH_OPTIONS) + [alias, python, "-"]


def _spawn_flags():
    # Konsolsuz calisirken Windows her ssh icin pencere acmasin.
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def _last_line(data):
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else (data or "")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:200] if lines else ""


def parse_payload(stdout):
    """Uzak betigin cevabini cozer; ``ok: false`` ise ``RemoteError``."""
    text = stdout.decode("utf-8", "replace") if isinstance(stdout, bytes) else stdout
    for line in reversed((text or "").splitlines()):
        if line.startswith(MARKER):
            try:
                payload = json.loads(line[len(MARKER):])
            except ValueError:
                break
            if not isinstance(payload, dict):
                break
            if not payload.get("ok"):
                raise RemoteError(str(payload.get("error") or "uzak hata")[:200])
            return payload
    raise RemoteError(code="no_answer")


def run(alias, python, action, args=None, timeout=SCAN_TIMEOUT, runner=None):
    """Eylemi uzak makinede calistirir, cozulmus cevabi dondurur."""
    command = ssh_command(alias, python)
    script = build_script(action, args).encode("ascii")
    runner = runner or subprocess.run
    try:
        proc = runner(command, input=script, stdout=subprocess.PIPE,
                      stderr=subprocess.PIPE, timeout=timeout, **_spawn_flags())
    except subprocess.TimeoutExpired:
        raise RemoteError(code="timeout", args={"seconds": int(timeout)})
    except OSError as exc:
        raise ConnectError(code="ssh_failed", args={"detail": str(exc)})
    if proc.returncode == 255:
        # ssh'in kendi mesaji varsa ham metin daha bilgilendirici; yoksa kod.
        detail = _last_line(proc.stderr)
        if detail:
            raise ConnectError(detail)
        raise ConnectError(code="connect_failed")
    if proc.returncode != 0:
        detail = _last_line(proc.stderr)
        if detail:
            raise RemoteError(detail)
        raise RemoteError(code="exit_code", args={"code": proc.returncode})
    return parse_payload(proc.stdout)


def probe(alias, hours=scan.DEFAULT_WINDOW_HOURS, runner=None):
    """Baglantiyi dener ve calisan Python komutunu bulur.

    Makineye hic ulasilamazsa ikinci Python'u denemek anlamsiz; hemen vazgecer.
    """
    if not registry.valid_alias(alias):
        raise ValueError("gecersiz takma ad: %r" % (alias,))
    failure = None
    for python in PROBE_PYTHONS:
        try:
            info = run(alias, python, "probe", {"hours": hours},
                       timeout=PROBE_TIMEOUT, runner=runner)
        except ConnectError:
            raise
        except RemoteError as exc:
            failure = exc
            continue
        info["python"] = python
        return info
    raise RemoteError(code="no_python", args={
        "detail": "%s: %s" % (" / ".join(PROBE_PYTHONS), failure)})


def python_for(alias, runner=None):
    """Kayitli makinenin Python komutu; kayitli degilse denenerek bulunur."""
    host = registry.find(alias)
    if host:
        return host["python"]
    return probe(alias, runner=runner)["python"]


def install_hook(alias, python, runner=None, hook_dir=None):
    """Python hook'unu uzak makineye kurar; ``settings.json`` once yedeklenir."""
    args = {"hook_source": hook_source()}
    if hook_dir:
        args["hook_dir"] = hook_dir
    return run(alias, python, "install", args, timeout=INSTALL_TIMEOUT, runner=runner)


def uninstall_hook(alias, python, runner=None):
    return run(alias, python, "uninstall", timeout=INSTALL_TIMEOUT, runner=runner)


def hook_status(alias, python, runner=None):
    return run(alias, python, "status", timeout=PROBE_TIMEOUT, runner=runner)


_INT_FIELDS = ("messages", "tokens", "idle_seconds", "subagents", "workflows",
               "background", "bg_long", "bg_long_age", "bg_long_started",
               "event_at", "written_at")
_TEXT_FIELDS = ("sid", "short", "project", "cwd", "title", "last_prompt",
                "branch", "mode", "last_tool", "state_label", "bg_long_desc",
                "bg_long_id", "entrypoint", "event")

_PULSE_RE = re.compile(r"[0-4]{%d}\Z" % scan.PULSE_SLOTS)


#: Uzaktan gelen tamsayilarin ust siniri. Epoch olarak 2286 yili; Windows'ta
#: ``time.localtime`` 3000 yilindan sonrasinda OSError atar, sayfa cizilemez.
INT_MAX = 10 ** 10


def _to_int(value):
    try:
        return min(INT_MAX, max(0, int(value or 0)))
    except (TypeError, ValueError, OverflowError):  # OverflowError: Infinity
        return 0


def sanitize(row, host):
    """Uzaktan gelen kaydi ``render``'in bekledigi bicime zorlar; olmazsa ``None``."""
    if not isinstance(row, dict):
        return None
    out = {}
    for key in _TEXT_FIELDS:
        value = row.get(key)
        out[key] = None if value is None else str(value)[:TEXT_LIMIT]
    if not out["sid"]:
        return None
    for key in _INT_FIELDS:
        out[key] = _to_int(row.get(key))
    state = row.get("state")
    out["state"] = state if isinstance(state, str) and state in scan.STATE_ORDER else "idle"
    out["short"] = out["short"] or out["sid"][:8]
    out["project"] = out["project"] or ""  # render bunu metin olarak boler
    tools = row.get("tools") if isinstance(row.get("tools"), dict) else {}
    out["tools"] = {str(name)[:40]: _to_int(count)
                    for name, count in list(tools.items())[:6]}
    pulse = row.get("pulse")
    out["pulse"] = pulse if isinstance(pulse, str) and _PULSE_RE.match(pulse) else ""
    out["origin"] = scan.origin_of(out["entrypoint"])  # uzaktan gelene guvenilmez
    out["host"] = host
    return out


def local_label():
    """Bu makinenin panodaki adi: ``LAB_PC`` -> ``lab-pc``."""
    return socket.gethostname().lower().replace("_", "-")


def sort_key(row):
    return (scan.STATE_ORDER.get(row["state"], 9), row["idle_seconds"])


def _local_hook_state():
    """Yerel hook durumu: ``{"hook": bool, "hook_missing": [olaylar]}``."""
    try:
        info = installer.status()
        return {"hook": bool(info["complete"]),
                "hook_missing": clean_missing(info.get("missing"), info["complete"])}
    except Exception:
        return {"hook": False, "hook_missing": list(installer.MANAGED_EVENTS)}


def clean_missing(value, hook):
    """Eksik olay listesini temizler (uzaktan gelen deger guvenilmez).

    Hook tam ise bos; liste degilse hook yokmus gibi tum olaylar; liste ise
    yalnizca bilinen olaylar, ``MANAGED_EVENTS`` sirasinda.
    """
    if hook:
        return []
    if not isinstance(value, list):
        return list(installer.MANAGED_EVENTS)
    return [e for e in installer.MANAGED_EVENTS if e in value]


def _error_extra(exc):
    """Hatanin kodu varsa makine durumuna eklenecek ``error_code``/``error_args``."""
    code = getattr(exc, "code", None)
    if not code:
        return {}
    return {"error_code": code, "error_args": dict(exc.args_map)}


class Fleet:
    """Yerel makine + kayitli uzak makineler; her dongude paralel taranir.

    Durum tutar: erisilemeyen makineyi ``RETRY_SECONDS`` boyunca atlar. Bu yuzden
    ``--watch`` ve sunucu ayni ornegi dongu boyunca kullanir.
    """

    def __init__(self, runner=None, clock=None, local_scan=None,
                 local_hook=None, retry_after=RETRY_SECONDS):
        self.runner = runner
        self.clock = clock or time.time
        self.local_scan = local_scan or scan.scan
        self.local_hook = local_hook or _local_hook_state
        self.retry_after = retry_after
        self._down = {}  # takma ad -> (basarisiz oldugu an, hata)

    def _local_hook(self):
        """Enjekte edilen cagri bool (eski) ya da dict dondurebilir."""
        state = self.local_hook()
        if isinstance(state, dict):
            return state
        hook = bool(state)
        return {"hook": hook, "hook_missing": [] if hook else list(installer.MANAGED_EVENTS)}

    def _scan_local(self, hours, long_thresholds=None):
        label = local_label()
        started = time.time()
        try:
            if long_thresholds is None:
                rows = self.local_scan(hours)
            else:
                rows = self.local_scan(hours, long_thresholds=long_thresholds)
        except Exception as exc:  # tarama hatasi panoyu dusurmesin
            return [], {"alias": registry.LOCAL, "label": label, "local": True,
                        "ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
        for row in rows:
            row["host"] = label
        return rows, {"alias": registry.LOCAL, "label": label, "local": True,
                      "ok": True, "count": len(rows),
                      "ms": int((time.time() - started) * 1000),
                      **self._local_hook()}

    def _scan_host(self, host, hours, long_thresholds=None):
        alias = host["alias"]
        started = time.time()
        args = {"hours": hours, "text_limit": TEXT_LIMIT}
        if long_thresholds is not None:
            args["long"] = long_thresholds
        try:
            payload = run(alias, host["python"], "scan", args,
                          timeout=SCAN_TIMEOUT, runner=self.runner)
            raw = payload.get("rows")
            if not isinstance(raw, list):
                raise RemoteError(code="bad_rows")
            # Cevabin islenmesi de bu blokta: tek bozuk makine taramanin tamamini
            # dusurmemeli.
            rows = [r for r in (sanitize(x, alias) for x in raw) if r]
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            extra = _error_extra(exc)
            self._down[alias] = (self.clock(), message, extra)
            status = {"alias": alias, "label": alias, "ok": False,
                      "error": message, "retry_in": self.retry_after}
            status.update(extra)
            return [], status
        self._down.pop(alias, None)
        hook = bool(payload.get("hook"))
        return rows, {"alias": alias, "label": alias, "ok": True, "count": len(rows),
                      "ms": int((time.time() - started) * 1000),
                      "hook": hook,
                      "hook_missing": clean_missing(payload.get("hook_missing"), hook),
                      "hostname": str(payload.get("hostname") or "")[:64]}

    def _skipped(self, alias, now):
        """Geri cekilme suresi dolmamissa onceki hatayi dondurur."""
        failed = self._down.get(alias)
        if failed and now - failed[0] < self.retry_after:
            status = {"alias": alias, "label": alias, "ok": False, "error": failed[1],
                      "retry_in": int(self.retry_after - (now - failed[0]))}
            status.update(failed[2])
            return status
        return None

    def scan(self, hours=scan.DEFAULT_WINDOW_HOURS, host_list=None, long_thresholds=None):
        """``(satirlar, makine durumlari)``. Ilk durum her zaman bu makinedir.

        ``long_thresholds`` (saniye) yerelde ve uzakta uzun is esigi olur.
        """
        host_list = registry.load() if host_list is None else host_list
        now = self.clock()
        skipped = {h["alias"]: self._skipped(h["alias"], now) for h in host_list}
        due = [h for h in host_list if not skipped[h["alias"]]]

        with concurrent.futures.ThreadPoolExecutor(max_workers=1 + len(due)) as pool:
            local = pool.submit(self._scan_local, hours, long_thresholds)
            remote = {h["alias"]: pool.submit(self._scan_host, h, hours, long_thresholds) for h in due}
            rows, local_status = local.result()
            statuses = [local_status]
            for host in host_list:
                alias = host["alias"]
                if alias in remote:
                    host_rows, status = remote[alias].result()
                    rows.extend(host_rows)
                else:
                    status = skipped[alias]
                statuses.append(status)

        rows.sort(key=sort_key)
        return rows, statuses


class SharedScans:
    """Ayni surecteki iki tarayicinin uzak sonuclari paylasmasi.

    :attr:`writer` her seferinde baglanir ve sonucu birakir; :attr:`reader` yeterince
    yeni sonuc varsa onu kullanir, SSH beklemez. Yerel taramayi etkilemez.
    """

    def __init__(self, max_age=30, **writer_args):
        self.max_age = max_age
        self._kept = {}  # takma ad -> (an, istek, satirlar, durum)
        shared = self

        class Writer(Fleet):
            def _scan_host(self, host, hours, long_thresholds=None):
                rows, status = super()._scan_host(host, hours, long_thresholds)
                shared._kept[host["alias"]] = (time.monotonic(), (hours, long_thresholds),
                                               [dict(r) for r in rows], dict(status))
                return rows, status

        class Reader(Fleet):
            def _scan_host(self, host, hours, long_thresholds=None):
                kept = shared._kept.get(host["alias"])
                if (kept and kept[1] == (hours, long_thresholds)
                        and time.monotonic() - kept[0] < shared.max_age):
                    return [dict(r) for r in kept[2]], dict(kept[3])
                return super()._scan_host(host, hours, long_thresholds)

        self.writer, self.reader = Writer(**writer_args), Reader()
        self.reader._down = self.writer._down  # erisilemeyen makineyi ikisi de atlasin

    def forget(self, alias):
        """Makinenin durumu degisti (hook kuruldu); eldeki sonuc bayat."""
        self._kept.pop(alias, None)
