"""server modulunun testleri — guvenlik kapilari ve API.

Gercek bir HTTP sunucusu rastgele portta acilir; SSH yerine sahte fonksiyonlar
verilir. Kayit dosyasi gecici CLAUDE_HOME altina yazilir.
"""

import contextlib
import http.client
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from src import hosts, remote, server

TOKEN = "t" * 32


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home
        self.probed = []
        self.installed = []
        self.probe_error = None

        def probe(alias):
            self.probed.append(alias)
            if self.probe_error:
                raise self.probe_error
            return {"python": "python3", "version": "3.11.2", "sessions": 4,
                    "hook": False, "hostname": alias}

        def remote_install(alias, python):
            self.installed.append((alias, python))
            return {"backup": "/home/user/.claude/settings.json.bak-x", "events": []}

        def local_install():
            self.installed.append(("local", None))
            return {"backup": None, "events": []}

        local = {"alias": "local", "label": "laptop", "local": True, "ok": True,
                 "count": 0, "hook": False}
        self.scans = []
        self.scan_args = []

        def scan_fn(hours, long_thresholds=None):
            self.scans.append([h["alias"] for h in hosts.load()])
            self.scan_args.append((hours, long_thresholds))
            return [], [local]

        self.app = server.App(
            scan_fn=scan_fn,
            probe_fn=probe, remote_install_fn=remote_install,
            local_install_fn=local_install, token=TOKEN, lang="tr")
        self.app.refresh()
        self._log, server._log = server._log, lambda message: None
        self.httpd = server.make_server(self.app, port=0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        server._log = self._log
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _request(self, method, path, body=None, token=TOKEN, host=None,
                 origin=None, content_type="application/json", extra=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host or "127.0.0.1:%d" % self.port}
        if token is not None:
            headers["X-Nobet-Token"] = token
        if origin is not None:
            headers["Origin"] = origin
        headers.update(extra or {})
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            headers["Content-Type"] = content_type
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        raw = res.read().decode("utf-8")
        conn.close()
        return res.status, raw

    def _get_page(self, cookie=None, accept=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": "127.0.0.1:%d" % self.port}
        if cookie is not None:
            headers["Cookie"] = cookie
        if accept is not None:
            headers["Accept-Language"] = accept
        conn.request("GET", "/", headers=headers)
        res = conn.getresponse()
        raw = res.read().decode("utf-8")
        conn.close()
        return res.status, raw

    def _post(self, path, body=None, **kwargs):
        status, raw = self._request("POST", path, body if body is not None else {}, **kwargs)
        return status, json.loads(raw)

    # ---- guvenlik ----
    def test_get_page_embedsTokenAndAddButton(self):
        status, html = self._request("GET", "/", token=None)
        self.assertEqual(200, status)
        self.assertIn('name="nobet-token" content="%s"' % TOKEN, html)
        self.assertIn("+ PC ekle", html)

    def test_get_page_langCookieEn_rendersEnglish(self):
        status, page = self._get_page(cookie="nobet-lang=en")
        self.assertEqual(200, status)
        self.assertIn('<html lang="en"', page)
        self.assertIn("+ Add machine", page)
        self.assertNotIn("+ PC ekle", page)

    def test_get_page_invalidCookie_fallsBackToDefault(self):
        _, page = self._get_page(cookie="nobet-lang=de")
        self.assertIn('<html lang="tr"', page)
        _, page = self._get_page(cookie="bozuk cerez ;;; =")
        self.assertIn('<html lang="tr"', page)

    def test_get_page_acceptLanguage_usedWithoutCookie(self):
        _, page = self._get_page(accept="en-US,en;q=0.9")
        self.assertIn('<html lang="en"', page)
        _, page = self._get_page(accept="tr-TR")
        self.assertIn('<html lang="tr"', page)

    def test_get_page_cookieBeatsAcceptLanguage(self):
        _, page = self._get_page(cookie="nobet-lang=tr", accept="en-US")
        self.assertIn('<html lang="tr"', page)

    def test_app_langParam_setsDefault(self):
        self.assertEqual("en", server.App(
            scan_fn=lambda h, long_thresholds=None: ([], []), probe_fn=None, remote_install_fn=None,
            local_install_fn=None, lang="en").lang)
        self.assertIn('<html lang="en"', server.App(
            scan_fn=lambda h, long_thresholds=None: ([], []), probe_fn=None, remote_install_fn=None,
            local_install_fn=None, lang="en").page())

    def test_api_error_followsLangCookie(self):
        status, payload = self._post("/api/hosts/test", {"alias": "-bad"},
                                     extra={"Cookie": "nobet-lang=en"})
        self.assertEqual(400, status)
        self.assertEqual("invalid alias", payload["error"])
        status, payload = self._post("/api/hosts/test", {"alias": "-bad"})
        self.assertEqual("geçersiz takma ad", payload["error"])

    def test_api_remoteErrorWithCode_isTranslated(self):
        self.probe_error = remote.RemoteError(code="timeout", args={"seconds": 30})
        _, payload = self._post("/api/hosts/test", {"alias": "devbox"},
                                extra={"Cookie": "nobet-lang=en"})
        self.assertEqual("timed out (30 s)", payload["error"])
        _, payload = self._post("/api/hosts/test", {"alias": "devbox"})
        self.assertEqual("zaman aşımı (30 sn)", payload["error"])

    def test_get_swJs_servesWorkerWithoutToken(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/sw.js", headers={"Host": "127.0.0.1:%d" % self.port})
        res = conn.getresponse()
        body = res.read().decode("utf-8")
        ctype = res.getheader("Content-Type")
        conn.close()
        self.assertEqual(200, res.status)
        self.assertIn("javascript", ctype)
        self.assertIn("notificationclick", body)
        self.assertNotIn(TOKEN, body)

    def test_get_swJs_foreignHost_isForbidden(self):
        status, body = self._request("GET", "/sw.js", token=None,
                                     host="evil.example:%d" % self.port)
        self.assertEqual(403, status)
        self.assertNotIn("notificationclick", body)

    def test_get_foreignHostHeader_isForbiddenAndLeaksNoToken(self):
        # DNS rebinding: baska alan adi 127.0.0.1'e cozulse bile sayfayi okuyamamali.
        status, body = self._request("GET", "/", token=None, host="evil.example:%d" % self.port)
        self.assertEqual(403, status)
        self.assertNotIn(TOKEN, body)

    def test_post_withoutToken_isForbidden(self):
        status, _ = self._post("/api/hosts/test", {"alias": "devbox"}, token=None)
        self.assertEqual(403, status)
        self.assertEqual([], self.probed)

    def test_post_wrongToken_isForbidden(self):
        status, _ = self._post("/api/hosts/test", {"alias": "devbox"}, token="yanlis")
        self.assertEqual(403, status)

    def test_post_foreignOrigin_isForbidden(self):
        status, _ = self._post("/api/hosts/test", {"alias": "devbox"},
                               origin="http://evil.example")
        self.assertEqual(403, status)
        self.assertEqual([], self.probed)

    def test_post_sameOrigin_isAllowed(self):
        status, _ = self._post("/api/hosts/test", {"alias": "devbox"},
                               origin="http://127.0.0.1:%d" % self.port)
        self.assertEqual(200, status)

    def test_post_nonJsonContentType_isRejected(self):
        status, _ = self._post("/api/hosts/test", b"alias=devbox",
                               content_type="application/x-www-form-urlencoded")
        self.assertEqual(400, status)
        self.assertEqual([], self.probed)

    def test_post_oversizedBody_isRejected(self):
        status, _ = self._post("/api/hosts/test", {"alias": "a" * 5000})
        self.assertEqual(413, status)

    def test_post_injectionAlias_isRejectedBeforeSsh(self):
        status, _ = self._post("/api/hosts", {"alias": "-oProxyCommand=calc.exe"})
        self.assertEqual(400, status)
        self.assertEqual([], self.probed)
        self.assertEqual([], hosts.load())

    def test_post_injectionAliasInPath_isRejected(self):
        for path in ("/api/hosts/-oProxyCommand=x/install-hook",
                     "/api/hosts/a%3Bb/remove", "/api/hosts/devbox/bilinmeyen"):
            status, _ = self._post(path)
            self.assertEqual(400, status, path)
        self.assertEqual([], self.installed)

    def test_post_brokenJson_isRejected(self):
        status, payload = self._post("/api/hosts/test", b"{bozuk")
        self.assertEqual(400, status)
        self.assertIn("JSON", payload["error"])

    def test_post_jsonArrayBody_isRejected(self):
        status, _ = self._post("/api/hosts/test", b'["devbox"]')
        self.assertEqual(400, status)
        self.assertEqual([], self.probed)

    def test_post_nonNumericContentLength_isRejected(self):
        import socket
        request = ("POST /api/hosts/test HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
                   "X-Nobet-Token: %s\r\nContent-Type: application/json\r\n"
                   "Content-Length: abc\r\nConnection: close\r\n\r\n" % (self.port, TOKEN))
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as sock:
            sock.sendall(request.encode())
            reply = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                reply += chunk
        self.assertTrue(reply.startswith(b"HTTP/1.0 413") or reply.startswith(b"HTTP/1.1 413"),
                        reply[:40])
        self.assertEqual([], self.probed)

    def test_get_sshAliases_returnsList(self):
        status, raw = self._request("GET", "/api/ssh-aliases", token=None)
        self.assertEqual(200, status)
        self.assertIsInstance(json.loads(raw)["aliases"], list)

    def test_get_unknownPath_returns404(self):
        status, _ = self._request("GET", "/yok", token=None)
        self.assertEqual(404, status)

    def test_post_handlerCrash_returns500AndServerSurvives(self):
        self.probe_error = RuntimeError("beklenmedik")
        status, payload = self._post("/api/hosts/test", {"alias": "devbox"})
        self.assertEqual(500, status)
        self.assertIn("beklenmedik", payload["error"])
        status, _ = self._request("GET", "/", token=None)
        self.assertEqual(200, status)

    # ---- API ----
    def test_test_validAlias_returnsProbeWithoutSaving(self):
        status, payload = self._post("/api/hosts/test", {"alias": "devbox"})
        self.assertEqual(200, status)
        self.assertEqual(4, payload["sessions"])
        self.assertEqual([], hosts.load())

    def test_add_validAlias_savesDetectedPython(self):
        status, payload = self._post("/api/hosts", {"alias": "devbox"})
        self.assertEqual(200, status)
        self.assertTrue(payload["ok"])
        self.assertEqual([{"alias": "devbox", "python": "python3"}],
                         [{k: h[k] for k in ("alias", "python")} for h in hosts.load()])

    def test_add_rescansBeforeResponding(self):
        # Sayfa cevaptan hemen sonra yenilenir; tarama bitmemisse yeni makine
        # bir sonraki donguye kadar gorunmezdi.
        self._post("/api/hosts", {"alias": "devbox"})
        self.assertEqual(["devbox"], self.scans[-1])

    def test_remove_rescansBeforeResponding(self):
        hosts.add("devbox", "python3")
        self._post("/api/hosts/devbox/remove")
        self.assertEqual([], self.scans[-1])

    def test_add_unreachableHost_returns502AndSavesNothing(self):
        self.probe_error = remote.ConnectError("Could not resolve hostname yok-boyle")
        status, payload = self._post("/api/hosts", {"alias": "yok-boyle"})
        self.assertEqual(502, status)
        self.assertIn("Could not resolve", payload["error"])
        self.assertEqual([], hosts.load())

    def test_remove_registeredHost_removesIt(self):
        hosts.add("devbox", "python3")
        status, _ = self._post("/api/hosts/devbox/remove")
        self.assertEqual(200, status)
        self.assertEqual([], hosts.load())

    def test_remove_unknownHost_returns404(self):
        status, _ = self._post("/api/hosts/lab-pc/remove")
        self.assertEqual(404, status)

    def test_installHook_registeredHost_usesSavedPython(self):
        hosts.add("buildbox", "python")
        status, payload = self._post("/api/hosts/buildbox/install-hook")
        self.assertEqual(200, status)
        self.assertEqual([("buildbox", "python")], self.installed)
        self.assertIn("bak", payload["backup"])

    def test_installHook_unregisteredHost_returns404(self):
        status, _ = self._post("/api/hosts/devbox/install-hook")
        self.assertEqual(404, status)
        self.assertEqual([], self.installed)

    def test_installHook_local_runsLocalInstall(self):
        status, _ = self._post("/api/hosts/local/install-hook")
        self.assertEqual(200, status)
        self.assertEqual([("local", None)], self.installed)

    # ---- ayarlar ----
    def _settings_file(self):
        return os.path.join(self.home, "nobet-settings.json")

    def _get(self, path, host=None, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host or "127.0.0.1:%d" % self.port}
        if cookie:
            headers["Cookie"] = cookie
        conn.request("GET", path, headers=headers)
        res = conn.getresponse()
        raw = res.read().decode("utf-8")
        conn.close()
        return res.status, raw, res

    def test_getSettingsPage_servesPageInRequestLanguage(self):
        status, page, res = self._get("/ayarlar")
        self.assertEqual(200, status)
        self.assertIn("<title>Ayarlar · Nöbet</title>", page)
        self.assertIn('content="%s"' % TOKEN, page)
        self.assertEqual("no-store", res.getheader("Cache-Control"))
        self.assertEqual("nosniff", res.getheader("X-Content-Type-Options"))
        self.assertEqual("no-referrer", res.getheader("Referrer-Policy"))
        _, page, _ = self._get("/ayarlar", cookie="nobet-lang=en")
        self.assertIn("<title>Settings · Nöbet</title>", page)
        self.assertIn('<html lang="en"', page)

    def test_getSettingsPage_wrongHost_isForbidden(self):
        status, raw, _ = self._get("/ayarlar", host="evil.example:%d" % self.port)
        self.assertEqual(403, status)
        self.assertNotIn(TOKEN, raw)

    def test_postSettings_withoutToken_isForbidden(self):
        status, _ = self._request("POST", "/api/settings", {"hours": 24}, token=None)
        self.assertEqual(403, status)
        status, _ = self._request("POST", "/api/settings", {"hours": 24}, token="x" * 32)
        self.assertEqual(403, status)
        self.assertFalse(os.path.exists(self._settings_file()))

    def test_postSettings_wrongHostOrOrigin_isForbidden(self):
        status, _ = self._request("POST", "/api/settings", {"hours": 24},
                                  host="evil.example:%d" % self.port)
        self.assertEqual(403, status)
        status, _ = self._request("POST", "/api/settings", {"hours": 24},
                                  origin="http://evil.example")
        self.assertEqual(403, status)

    def test_postSettings_notJson_isRejected(self):
        status, _ = self._request("POST", "/api/settings", b"hours=24",
                                  content_type="text/plain")
        self.assertEqual(400, status)

    def test_postSettings_invalid_returns400WithFieldErrorsInRequestLanguage(self):
        status, body = self._post("/api/settings", {"hours": 0, "auto_sessions": "yok"})
        self.assertEqual(400, status)
        self.assertFalse(body["ok"])
        self.assertEqual("1 ile 168 arasında bir tam sayı gir.", body["errors"]["hours"])
        self.assertEqual("Geçersiz seçim.", body["errors"]["auto_sessions"])
        status, body = self._post("/api/settings", {"hours": "x"},
                                  extra={"Cookie": "nobet-lang=en"})
        self.assertEqual("Invalid value.", body["errors"]["hours"])
        self.assertFalse(os.path.exists(self._settings_file()))
        self.assertEqual(12, self.app.hours)

    def test_postSettings_valid_writesFileUpdatesAppAndRescans(self):
        before = len(self.scan_args)
        status, body = self._post("/api/settings", {
            "hours": 24, "long_shell_min": 10, "long_workflow_min": 60,
            "auto_sessions": "hidden", "notify_waiting": False})
        self.assertEqual(200, status)
        self.assertTrue(body["ok"])
        self.assertEqual(24, body["settings"]["hours"])
        with open(self._settings_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(24, data["hours"])
        self.assertEqual("hidden", data["auto_sessions"])
        self.assertFalse(data["notify_waiting"])
        self.assertEqual(24, self.app.settings["hours"])
        self.assertEqual(before + 1, len(self.scan_args))  # hemen yeniden tarandi
        self.assertEqual((24, {"shell": 600, "agent": 600, "workflow": 3600}),
                         self.scan_args[-1])
        _, page = self._get_page()
        self.assertIn("son 24 saat", page)

    def test_postSettings_missingKeysKeepCurrentValues(self):
        self._post("/api/settings", {"hours": 24, "long_shell_min": 10})
        status, body = self._post("/api/settings", {"auto_sessions": "main"})
        self.assertEqual(200, status)
        self.assertEqual(24, body["settings"]["hours"])
        self.assertEqual(10, body["settings"]["long_shell_min"])
        self.assertEqual("main", body["settings"]["auto_sessions"])

    def test_postSettings_unknownKeysIgnored(self):
        status, body = self._post("/api/settings", {"hours": 24, "yok": 1, "version": 9})
        self.assertEqual(200, status)
        with open(self._settings_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertNotIn("yok", data)
        self.assertEqual(1, data["version"])

    def test_postSettings_writeFails_returns500AndKeepsSettings(self):
        with mock.patch.object(server.prefs.fsutil, "atomic_write_text",
                               side_effect=OSError("disk dolu")):
            status, body = self._post("/api/settings", {"hours": 24})
        self.assertEqual(500, status)
        self.assertFalse(body["ok"])
        self.assertIn("disk dolu", body["error"])
        self.assertEqual(12, self.app.hours)

    def test_postSettings_lockedKeyIsIgnored(self):
        self.app.locked["hours"] = 36
        status, body = self._post("/api/settings", {"hours": 24, "long_shell_min": 15})
        self.assertEqual(200, status)
        self.assertEqual(15, body["settings"]["long_shell_min"])
        self.assertEqual(12, body["settings"]["hours"])  # dosyadaki deger degismedi
        with open(self._settings_file(), encoding="utf-8") as fh:
            self.assertEqual(12, json.load(fh)["hours"])
        self.assertEqual(36, self.app.hours)
        self.assertEqual(36, self.scan_args[-1][0])

    def test_pageEmbedsNotifyConfigFromSettings(self):
        self._post("/api/settings", {"notify_permission": False})
        _, page = self._get_page()
        self.assertIn('window.NOBET_CONFIG = {"notify": {"permission": false, "waiting": true}}',
                      page)

    def test_unknownRoute_returns404(self):
        status, _ = self._post("/api/yok")
        self.assertEqual(404, status)


def bare_app(scan_fn=None):
    return server.App(scan_fn=scan_fn or (lambda h, long_thresholds=None: ([], [])), probe_fn=None,
                      remote_install_fn=None, local_install_fn=None, lang="tr")


class FakeDesktop:
    def __init__(self, installed=True, enabled=True):
        self.is_installed, self.enabled, self.calls = installed, enabled, []

    def installed(self):
        return self.is_installed

    def startup_enabled(self):
        return self.enabled

    def set_startup(self, value):
        self.calls.append(value)
        self.enabled = value


class StartupChoiceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.app = bare_app()
        self.app.settings_path = os.path.join(self.dir, "s.json")

    def test_installed_changesOnlyWhenDifferentAndNotInFile(self):
        self.app.desktop = fake = FakeDesktop()
        for value in (True, False, False, "evet"):
            self.assertEqual(200, self.app.api_settings({"startup": value})[0])
        self.assertEqual([False], fake.calls)
        with open(self.app.settings_path, encoding="utf-8") as fh:
            self.assertNotIn("startup", fh.read())
        self.assertIn('name="startup"', self.app.settings_page())

    def test_notInstalled_isIgnored(self):
        self.app.desktop = fake = FakeDesktop(installed=False)
        self.assertEqual(200, self.app.api_settings({"startup": False})[0])
        self.assertEqual([], fake.calls)
        self.assertNotIn('name="startup"', self.app.settings_page())

    def test_registryError_isReported(self):
        self.app.desktop = fake = FakeDesktop()
        fake.set_startup = mock.Mock(side_effect=PermissionError("izin yok"))
        code, body = self.app.api_settings({"startup": False})
        self.assertEqual((500, False), (code, body["ok"]))


class OnDemandTests(unittest.TestCase):
    def test_page_scansFirstWhenStaleOnly(self):
        calls = []
        app = bare_app(lambda h, long_thresholds=None: (calls.append(1), ([], []))[1])
        app.on_demand = True
        app.page()
        app.page()
        self.assertEqual(1, len(calls))
        app._scanned -= 4 * server.SCAN_INTERVAL
        app.page()
        self.assertEqual(2, len(calls))

    def test_loop_restsWhileNobodyLooks(self):
        app = bare_app()
        app.on_demand = True
        app.refresh = mock.Mock(side_effect=app.stop, return_value=1)
        worker = threading.Thread(target=app.loop, args=(0.01,), daemon=True)
        worker.start()
        time.sleep(0.15)
        self.assertEqual(0, app.refresh.call_count)
        app._seen = time.monotonic()
        worker.join(5)
        self.assertEqual(1, app.refresh.call_count)


class BindTests(unittest.TestCase):
    def test_makeServer_bindsLoopbackOnly(self):
        httpd = server.make_server(bare_app(), port=0)
        try:
            self.assertEqual("127.0.0.1", httpd.server_address[0])
        finally:
            httpd.server_close()

    def test_makeServer_portInUse_isRefused(self):
        # Windows'ta SO_REUSEADDR ikinci sunucuyu ayni porta baglardi.
        first = server.make_server(bare_app(), port=0)
        try:
            with self.assertRaises(OSError):
                server.make_server(bare_app(), port=first.server_address[1])
        finally:
            first.server_close()

    def test_serve_portInUse_returnsErrorCode(self):
        first = server.make_server(bare_app(), port=0)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = server.serve(port=first.server_address[1])
        finally:
            first.server_close()
        self.assertEqual(1, code)
        self.assertIn("--port", out.getvalue())


class AppSettingsTests(unittest.TestCase):
    def test_scanLoop_usesCurrentHoursAndThresholdsEachRound(self):
        seen = []

        def scan_fn(hours, long_thresholds=None):
            seen.append((hours, long_thresholds))
            return [], []

        app = bare_app(scan_fn)
        app.refresh()
        app.settings = dict(app.settings, hours=48, long_shell_min=15)
        app.refresh()
        self.assertEqual(12, seen[0][0])
        self.assertEqual({"shell": 1800, "agent": 1800, "workflow": 7200}, seen[0][1])
        self.assertEqual(48, seen[1][0])
        self.assertEqual({"shell": 900, "agent": 900, "workflow": 7200}, seen[1][1])

    def test_hoursArgument_locksHours(self):
        app = server.App(scan_fn=None, probe_fn=None, remote_install_fn=None,
                         local_install_fn=None, hours=24, lang="tr",
                         settings={"hours": 6})
        self.assertEqual(24, app.hours)
        self.assertEqual({"hours": 24}, app.locked)
        self.assertEqual(6, app.settings["hours"])

    def test_noHours_usesSettingsThenDefault(self):
        app = server.App(scan_fn=None, probe_fn=None, remote_install_fn=None,
                         local_install_fn=None, lang="tr", settings={"hours": 6})
        self.assertEqual(6, app.hours)
        self.assertEqual({}, app.locked)
        self.assertEqual(12, bare_app().hours)

    def test_invalidInitialSettings_fallBackToDefaults(self):
        app = server.App(scan_fn=None, probe_fn=None, remote_install_fn=None,
                         local_install_fn=None, lang="tr",
                         settings={"hours": 0, "auto_sessions": "yok"})
        self.assertEqual(server.prefs.DEFAULTS, app.settings)

    def test_settingsPage_showsLockedHoursDisabledWithFlag(self):
        app = server.App(scan_fn=lambda h, long_thresholds=None: ([], []), probe_fn=None,
                         remote_install_fn=None, local_install_fn=None, hours=36, lang="tr")
        page = app.settings_page()
        self.assertRegex(page, r'<input[^>]*name="hours"[^>]*value="36"[^>]*disabled')
        self.assertIn("--hours", page)

    def test_serve_hoursFlagLocksAndNoFlagReadsFile(self):
        with mock.patch.object(server, "default_app", side_effect=RuntimeError("dur")) as made:
            for hours in (None, 24):
                with self.assertRaises(RuntimeError):
                    server.serve(port=0, hours=hours)
            self.assertIsNone(made.call_args_list[0].args[0])
            self.assertEqual(24, made.call_args_list[1].args[0])


class AppTests(unittest.TestCase):
    def test_loop_refreshesUntilStopped(self):
        calls = []

        def scan_fn(hours, long_thresholds=None):
            calls.append(hours)
            if len(calls) >= 3:
                app.stop()
            return [], []

        app = bare_app(scan_fn)
        thread = threading.Thread(target=app.loop, args=(0.01,), daemon=True)
        thread.start()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertGreaterEqual(len(calls), 3)

    def test_loop_scanError_doesNotKillLoop(self):
        calls = []

        def scan_fn(hours, long_thresholds=None):
            calls.append(hours)
            if len(calls) == 1:
                raise RuntimeError("gecici")
            app.stop()
            return [], []

        app = bare_app(scan_fn)
        log, server._log = server._log, lambda message: None
        try:
            thread = threading.Thread(target=app.loop, args=(0.01,), daemon=True)
            thread.start()
            thread.join(5)
        finally:
            server._log = log
        self.assertEqual(2, len(calls))

    def test_page_rendersLatestScan(self):
        row = {"sid": "abc", "short": "abc", "state": "waiting", "idle_seconds": 5,
               "messages": 1, "tokens": 0, "subagents": 0, "workflows": 0,
               "title": "Son tarama", "host": "devbox"}
        app = bare_app(lambda h, long_thresholds=None: ([row], [{"alias": "local", "ok": True, "local": True}]))
        app.refresh()
        self.assertIn("Son tarama", app.page())
        self.assertIsNotNone(app.last_cycle_ms)

    def test_get_pageRenderFails_returns500AndServerSurvives(self):
        # Kod incelemesi bulgusu: render hatasi GET'i korumasiz dusuruyordu.
        app = bare_app(lambda h, long_thresholds=None: ([{"bozuk": True}], []))
        app.refresh()
        log, server._log = server._log, lambda message: None
        httpd = server.make_server(app, port=0)
        thread = threading.Thread(target=httpd.serve_forever,
                                  kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            port = httpd.server_address[1]
            for _ in range(2):  # ikinci istek de cevap almali
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                conn.request("GET", "/", headers={"Host": "127.0.0.1:%d" % port})
                res = conn.getresponse()
                res.read()
                conn.close()
                self.assertEqual(500, res.status)
        finally:
            httpd.shutdown()
            httpd.server_close()
            server._log = log

    def test_sshAliases_excludesAlreadyRegistered(self):
        home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = home
        try:
            hosts.add("devbox", "python3")
            with mock.patch.object(hosts, "ssh_config_aliases",
                                   return_value=["devbox", "lab-pc"]):
                self.assertEqual(["lab-pc"], bare_app().ssh_aliases())
        finally:
            os.environ.pop("CLAUDE_HOME", None)
            shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
