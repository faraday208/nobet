"""Yerel pano sunucusu: panoyu sunar ve "PC ekle" butonunu calistirir.

Neden sunucu: diske yazilan statik HTML kendi basina hicbir sey kaydedemez;
makine eklemek icin istegi alip ``hosts`` kaydini guncelleyen bir yer gerekir.

Guvenlik — bu sunucu kullanicinin SSH anahtarlariyla uzak komut tetikliyor:
  - yalnizca ``127.0.0.1``'e baglanir; tailnet'ten ya da LAN'dan erisilemez,
  - her POST, acilista uretilen token'i ``X-Nobet-Token`` basliginda tasimak
    zorunda. Ozel baslik baska bir sitenin istegini CORS preflight'a sokar;
    sunucu preflight'a izin vermedigi icin istek hic gonderilmez,
  - ``Host`` basligi ``127.0.0.1:<port>`` ya da ``localhost:<port>`` olmali
    (DNS rebinding: aksi halde baska bir alan adi sayfayi ve token'i okuyabilir),
  - ``Origin`` geldiyse ayni adres olmali,
  - govde ``application/json`` ve kucuk olmali; takma ad dogrulanmadan ssh'a
    hicbir sey gecmez.
"""

import http.cookies
import http.server
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse
import webbrowser

from . import hosts as registry
from . import i18n
from . import install as installer
from . import remote
from . import render as renderer
from . import settings as prefs

DEFAULT_PORT = 8787

#: Sayfanin betikle yenilenme araligi ile ayni.
SCAN_INTERVAL = 10

#: Istege bagli taramada son sayfadan bu kadar sonra durulur. Arka plandaki sekmenin
#: zamanlayicisi dakikada bire dusebilir; pencere ondan genis.
IDLE_SECONDS = 150

MAX_BODY = 4096

#: Dil secimini tasiyan cerez (betik yazar, sunucu okur).
LANG_COOKIE = "nobet-lang"

#: Reddedilen istegin govdesi de bu kadarina kadar okunur. Okunmadan kapanan
#: soket (ozellikle Windows'ta) RST gonderir ve istemci 403'u hic goremez.
DRAIN_LIMIT = 65536


def request_lang(cookie_header, accept_language, default):
    """Istegin dili: cerez > Accept-Language > ``default``."""
    if cookie_header:
        try:
            jar = http.cookies.SimpleCookie()
            jar.load(cookie_header)
            morsel = jar.get(LANG_COOKIE)
            lang = i18n.normalize(morsel.value) if morsel else None
        except http.cookies.CookieError:
            lang = None
        if lang:
            return lang
    return i18n.from_accept_language(accept_language) or default


def _remote_message(exc, lang):
    """Uzak hatayi istegin dilinde metne cevirir."""
    translate = getattr(exc, "translate", None)
    return translate(lang) if translate else str(exc)


def _log(message):
    sys.stderr.write("%s  %s\n" % (time.strftime("%H:%M:%S"), message))
    sys.stderr.flush()


class App:
    """Sunucunun durumu ve islemleri. HTTP'den bagimsiz; testte dogrudan kurulur."""

    def __init__(self, scan_fn, probe_fn, remote_install_fn, local_install_fn,
                 hours=None, token=None, lang=None, settings=None, locked=None,
                 settings_path=None, desktop=None):
        """``settings``: dosyadan okunan ayarlar (verilmezse varsayilanlar).

        ``locked``: komut satiriyla kilitlenen ayarlar (``{"hours": 24}``);
        dosyadaki degeri ezer ve sayfadan degistirilemez. ``hours`` verilirse
        ``locked["hours"]`` demektir. ``desktop``: Windows kurulumu; kuruluysa
        ayarlar sayfasinda acilista baslatma secimi cikar.
        """
        self.scan_fn = scan_fn
        self.probe_fn = probe_fn
        self.remote_install_fn = remote_install_fn
        self.local_install_fn = local_install_fn
        self.settings = dict(prefs.DEFAULTS)
        self.settings.update(prefs.validate(settings)[0])
        self.locked = dict(locked or {})
        if hours is not None:
            self.locked["hours"] = hours
        self.settings_path = settings_path
        self.desktop = desktop
        #: Surekli acik kurulu programda sayfa acik degilken taranmaz.
        self.on_demand = False
        self._seen = self._scanned = float("-inf")
        self._settings_lock = threading.Lock()  # es zamanli kaydetmeler sirayla
        self.lang = i18n.normalize(lang) or i18n.detect_default()
        self.token = token or secrets.token_hex(16)
        self.last_cycle_ms = None
        self._lock = threading.Lock()
        self._scan_lock = threading.Lock()  # dongu ve istek ayni anda taramasin
        self._rows = []
        self._statuses = []
        self._wake = threading.Event()
        self._stop = threading.Event()

    @property
    def hours(self):
        """Gecerli tarama penceresi: komut satiri > dosya > varsayilan."""
        return prefs.effective(self.settings, self.locked)["hours"]

    def values(self):
        """Gecerli ayarlar (kilitliler komut satirindaki degerle)."""
        return prefs.effective(self.settings, self.locked)

    # ---- tarama ----
    def refresh(self):
        with self._scan_lock:
            started = time.time()
            current = self.values()  # tur ortasinda kayit olsa da tutarli
            rows, statuses = self.scan_fn(
                current["hours"], long_thresholds=prefs.thresholds(current))
            with self._lock:
                self._rows, self._statuses = rows, statuses
                self.last_cycle_ms = int((time.time() - started) * 1000)
                self._scanned = time.monotonic()
            return self.last_cycle_ms

    def loop(self, interval=SCAN_INTERVAL, verbose=False):
        while not self._stop.is_set():
            self._wake.wait(interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            if self.on_demand and time.monotonic() - self._seen > IDLE_SECONDS:
                continue
            try:
                ms = self.refresh()
                if verbose:
                    _log(i18n.text(self.lang, "log_scan", ms=ms))
            except Exception as exc:  # dongu olmemeli
                _log(i18n.text(self.lang, "log_scan_error", error=exc))

    def changed(self):
        """Makine eklenince/kaldirilinca taramayi hemen kos ve bitmesini bekle.

        Cevap donmeden tarama bitmezse sayfa yenilendiginde yeni makine bir
        sonraki donguye (10 sn) kadar gorunmez.
        """
        try:
            self.refresh()
        except Exception as exc:
            _log(i18n.text(self.lang, "log_scan_error", error=exc))

    def stop(self):
        self._stop.set()
        self._wake.set()

    def _touch(self):
        """Sayfa istendi: istege bagli modda bayat bilgi gosterilmeden taranir."""
        self._seen = time.monotonic()
        if self.on_demand and self._seen - self._scanned > 3 * SCAN_INTERVAL:
            self.changed()

    def startup(self):
        """Acilista baslatma secimi; program kurulu degilse ``None``."""
        if self.desktop is None or not self.desktop.installed():
            return None
        return self.desktop.startup_enabled()

    def page(self, lang=None):
        self._touch()
        with self._lock:
            rows, statuses = list(self._rows), list(self._statuses)
        current = self.values()
        notify = {"permission": current["notify_permission"],
                  "waiting": current["notify_waiting"]}
        return renderer.render(rows, window_hours=current["hours"], hosts=statuses,
                               server={"token": self.token, "notify": notify},
                               lang=i18n.normalize(lang) or self.lang,
                               auto_mode=current["auto_sessions"])

    def settings_page(self, lang=None):
        self._touch()
        with self._lock:
            rows, statuses = list(self._rows), list(self._statuses)
        return renderer.render_settings(
            self.values(), dict(self.locked), statuses, {"token": self.token},
            i18n.normalize(lang) or self.lang, rows=rows, startup=self.startup())

    # ---- islemler: (HTTP durum kodu, govde) dondurur ----
    def ssh_aliases(self):
        taken = {h["alias"] for h in registry.load()}
        return [a for a in registry.ssh_config_aliases() if a not in taken]

    def _err(self, lang, key):
        return {"ok": False, "error": i18n.text(lang or self.lang, key)}

    def api_test(self, alias, lang=None):
        lang = lang or self.lang
        if not registry.valid_alias(alias):
            return 400, self._err(lang, "api_invalid_alias")
        try:
            info = self.probe_fn(alias)
        except remote.RemoteError as exc:
            return 502, {"ok": False, "error": _remote_message(exc, lang)}
        info["ok"] = True
        return 200, info

    def api_add(self, alias, lang=None):
        code, info = self.api_test(alias, lang)
        if code != 200:
            return code, info
        registry.add(alias, info["python"])
        _log(i18n.text(self.lang, "log_added", alias=alias, python=info["python"]))
        self.changed()
        return 200, info

    def api_remove(self, alias, lang=None):
        if not registry.remove(alias):
            return 404, self._err(lang, "api_not_registered")
        _log(i18n.text(self.lang, "log_removed", alias=alias))
        self.changed()
        return 200, {"ok": True}

    def api_settings(self, body, lang=None):
        """Ayarlari dogrulayip kaydeder; kilitli ve bilinmeyen anahtarlar yok sayilir."""
        lang = lang or self.lang
        incoming = {k: v for k, v in body.items()
                    if k in prefs.DEFAULTS and k not in self.locked}
        with self._settings_lock:
            candidate = dict(self.settings)
            candidate.update(incoming)
            try:
                saved, errors = prefs.save(candidate, self.settings_path)
            except OSError as exc:
                return 500, {"ok": False, "error": str(exc)[:200]}
            if errors:
                return 400, {
                    "ok": False,
                    "error": i18n.text(lang, "api_invalid_settings"),
                    "errors": {key: i18n.text(lang, "set_err_" + err["code"],
                                              min=err.get("min"), max=err.get("max"))
                               for key, err in errors.items()}}
            self.settings = saved
            wanted = body.get("startup")
            if type(wanted) is bool and self.startup() not in (None, wanted):
                try:
                    self.desktop.set_startup(wanted)
                except OSError as exc:
                    return 500, {"ok": False, "error": str(exc)[:200]}
        _log(i18n.text(self.lang, "log_settings"))
        self.changed()
        return 200, {"ok": True, "settings": dict(saved)}

    def api_install_hook(self, alias, lang=None):
        lang = lang or self.lang
        if alias == registry.LOCAL:
            result = self.local_install_fn()
        else:
            host = registry.find(alias)
            if not host:
                return 404, self._err(lang, "api_not_registered")
            try:
                result = self.remote_install_fn(alias, host["python"])
            except remote.RemoteError as exc:
                return 502, {"ok": False, "error": _remote_message(exc, lang)}
        _log(i18n.text(self.lang, "log_hook", alias=alias,
                           backup=result.get("backup")))
        self.changed()
        result["ok"] = True
        return 200, result


def make_handler(app):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "nobet"
        sys_version = ""
        # Yarim birakilan baglanti bir isci thread'ini sonsuza dek tutmasin.
        # Soket okuma/yazma basina; uzun suren islem (hook kurulumu) etkilenmez.
        timeout = 15

        def log_message(self, fmt, *args):
            pass  # her istegi loglama; olaylar App icinde loglaniyor

        # ---- guvenlik ----
        def _origins(self):
            port = self.server.server_address[1]
            return ("127.0.0.1:%d" % port, "localhost:%d" % port)

        def _host_ok(self):
            return self.headers.get("Host", "") in self._origins()

        def _origin_ok(self):
            origin = self.headers.get("Origin")
            if origin is None:
                return True
            return origin in ["http://" + o for o in self._origins()]

        def _token_ok(self):
            sent = self.headers.get("X-Nobet-Token", "")
            return secrets.compare_digest(sent.encode(), app.token.encode())

        # ---- cevap ----
        def _send(self, code, body, content_type):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def _lang(self):
            return request_lang(self.headers.get("Cookie"),
                                self.headers.get("Accept-Language"), app.lang)

        def _fail(self, code, key):
            self._json(code, app._err(self._lang(), key))

        def _json(self, code, payload):
            self._send(code, json.dumps(payload, ensure_ascii=False),
                       "application/json; charset=utf-8")

        # ---- istekler ----
        def do_GET(self):
            if not self._host_ok():
                return self._fail(403, "api_forbidden")
            path = urllib.parse.urlparse(self.path).path
            if path in ("/", "/ayarlar"):
                try:
                    build = app.page if path == "/" else app.settings_page
                    page = build(self._lang())
                except Exception as exc:  # sunucu olmesin; hata gorunur olsun
                    _log(i18n.text(app.lang, "log_page_error", error=exc))
                    return self._json(500, {"ok": False, "error": str(exc)[:200]})
                return self._send(200, page, "text/html; charset=utf-8")
            if path == "/sw.js":
                return self._send(200, renderer.load_template("nobet-sw.js"),
                                  "text/javascript; charset=utf-8")
            if path == "/api/ssh-aliases":
                return self._json(200, {"ok": True, "aliases": app.ssh_aliases()})
            return self._fail(404, "api_not_found")

        def _drain(self):
            """Govdeyi sinirli okur: ``(veri, kabul edilebilir mi)``."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return b"", False
            if length < 0:
                return b"", False
            data = self.rfile.read(min(length, DRAIN_LIMIT)) if length else b""
            return data, length <= MAX_BODY

        def do_POST(self):
            raw, size_ok = self._drain()
            if not (self._host_ok() and self._origin_ok() and self._token_ok()):
                return self._fail(403, "api_forbidden")
            lang = self._lang()
            content_type = self.headers.get("Content-Type", "").split(";")[0].strip()
            if content_type != "application/json":
                return self._fail(400, "api_json_expected")
            if not size_ok:
                return self._fail(413, "api_body_too_large")
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                return self._fail(400, "api_bad_json")
            if not isinstance(body, dict):
                return self._fail(400, "api_bad_json")

            parts = [urllib.parse.unquote(p) for p in
                     urllib.parse.urlparse(self.path).path.strip("/").split("/")]
            try:
                if parts == ["api", "settings"]:
                    code, payload = app.api_settings(body, lang)
                elif parts == ["api", "hosts", "test"]:
                    code, payload = app.api_test(body.get("alias"), lang)
                elif parts == ["api", "hosts"]:
                    code, payload = app.api_add(body.get("alias"), lang)
                elif len(parts) == 4 and parts[:2] == ["api", "hosts"]:
                    alias, action = parts[2], parts[3]
                    if action == "install-hook" and (
                            alias == registry.LOCAL or registry.valid_alias(alias)):
                        code, payload = app.api_install_hook(alias, lang)
                    elif action == "remove" and registry.valid_alias(alias):
                        code, payload = app.api_remove(alias, lang)
                    else:
                        code, payload = 400, app._err(lang, "api_invalid_request")
                else:
                    code, payload = 404, app._err(lang, "api_not_found")
            except Exception as exc:  # sunucu olmesin, hata sayfada gorunsun
                _log(i18n.text(app.lang, "log_request_error", error=exc))
                code, payload = 500, {"ok": False, "error": str(exc)[:200]}
            return self._json(code, payload)

    return Handler


def default_app(hours=None, lang=None, settings=None, fleet=None):
    """``hours``: ``--hours`` ile verildiyse kilitli pencere (``None`` ise ayar)."""
    from . import desktop  # o da bu modulu kullanir
    fleet = fleet or remote.Fleet()
    app = App(
        scan_fn=fleet.scan,
        probe_fn=lambda alias: remote.probe(alias, hours=app.hours),
        remote_install_fn=remote.install_hook,
        local_install_fn=installer.install,
        hours=hours,
        lang=lang,
        settings=settings,
        desktop=desktop.Installation(),
    )
    return app


class _Server(http.server.ThreadingHTTPServer):
    # Windows'ta SO_REUSEADDR ayni portu ikinci bir surece de actirir (olculdu):
    # iki Nobet ayni portta sessizce yarisir ve "port kullanimda" uyarisi hic
    # cikmaz. Orada kapali; Linux'ta dinlenen porta zaten ikinci baglanti olmaz.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


def make_server(app, port=DEFAULT_PORT):
    return _Server(("127.0.0.1", port), make_handler(app))


def serve(port=DEFAULT_PORT, hours=None, open_browser=False, verbose=False, lang=None):
    app = default_app(hours, lang, prefs.load())
    try:
        httpd = make_server(app, port)
    except OSError as exc:
        print(i18n.text(app.lang, "cli_port_busy", port=port, error=exc))
        return 1

    url = "http://127.0.0.1:%d/" % httpd.server_address[1]
    ms = app.refresh()  # ilk sayfa bos gelmesin
    print(i18n.text(app.lang, "cli_serving", url=url, ms=ms))
    threading.Thread(target=app.loop, args=(SCAN_INTERVAL, verbose),
                     daemon=True).start()
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n" + i18n.text(app.lang, "cli_stopped"))
    finally:
        app.stop()
        httpd.server_close()
    return 0
