(function () {
  "use strict";

  // Yalnizca pano sayfasi: filtre, otomatik bolum, bildirim, otomatik yenileme.
  var C = window.NobetCommon;
  var T = C.T;
  var actions = C.actions;
  var REFRESH_MS = 10000;

  // Filtre: sol sutundaki durum ve makine dugmeleri. Secim sessionStorage'da tutulur,
  // sayfa her yenilendiginde geri uygulanir.
  var FILTER_KEY = "nobet-filter";
  var tabs, hosts, rows, emptyNote; // icerik her yenilendiginde yeniden bulunur
  var filter = { group: "all", host: "" };

  function loadFilter() {
    try {
      var saved = JSON.parse(sessionStorage.getItem(FILTER_KEY) || "null");
      if (saved && typeof saved === "object") {
        filter.group = String(saved.group || "all");
        filter.host = String(saved.host || "");
      }
    } catch (e) { /* depolama yok: varsayilan filtre */ }
  }

  function saveFilter() {
    try { sessionStorage.setItem(FILTER_KEY, JSON.stringify(filter)); } catch (e) { /* onemsiz */ }
  }

  function applyFilter() {
    var shown = 0;
    for (var i = 0; i < rows.length; i += 1) {
      var row = rows[i];
      var ok = (filter.group === "all" || row.getAttribute("data-group") === filter.group) &&
        (!filter.host || row.getAttribute("data-host") === filter.host);
      row.hidden = !ok;
      if (ok) { shown += 1; }
    }
    press(tabs, "data-filter", filter.group);
    press(hosts, "data-host-filter", filter.host);
    if (emptyNote) { emptyNote.hidden = shown > 0 || rows.length === 0; }
  }

  function values(buttons, name) {
    return Array.prototype.map.call(buttons, function (b) { return b.getAttribute(name); });
  }

  function press(buttons, name, value) {
    Array.prototype.forEach.call(buttons, function (b) {
      b.setAttribute("aria-pressed", b.getAttribute(name) === value ? "true" : "false");
    });
  }

  function onPick(buttons, name, key) {
    Array.prototype.forEach.call(buttons, function (b) {
      b.addEventListener("click", function () {
        filter[key] = b.getAttribute(name);
        saveFilter();
        applyFilter();
      });
    });
  }

  function setupFilter() {
    tabs = document.querySelectorAll("[data-filter]");
    hosts = document.querySelectorAll("[data-host-filter]");
    rows = document.querySelectorAll("#sessions tr[data-group]");
    emptyNote = document.getElementById("filter-empty");
    if (!tabs.length) { return; }
    loadFilter();
    if (values(tabs, "data-filter").indexOf(filter.group) < 0) { filter.group = "all"; }
    if (values(hosts, "data-host-filter").indexOf(filter.host) < 0) { filter.host = ""; }
    onPick(tabs, "data-filter", "group");
    onPick(hosts, "data-host-filter", "host");
    applyFilter();
  }

  // ---- bekleme sayaci ----
  // Bekleyen seritteki sure saniye saniye ilerler (betik yoksa "7 dk" kalir).
  var waits = [];
  var waitBase = 0;

  function two(n) { return ("0" + n).slice(-2); }

  function tick() {
    var gone = Math.floor((performance.now() - waitBase) / 1000);
    waits.forEach(function (w) {
      var s = w.from + gone;
      var h = Math.floor(s / 3600);
      var m = Math.floor(s / 60) % 60;
      w.el.textContent = (h ? h + ":" + two(m) : m) + ":" + two(s % 60);
    });
  }

  function setupWaits() {
    waitBase = performance.now();
    waits = Array.prototype.map.call(document.querySelectorAll("[data-wait]"), function (el) {
      return { el: el, from: Number(el.getAttribute("data-wait")) || 0 };
    });
    tick();
  }

  // ---- otomatik oturumlar bolumu ----
  // Icerik her yenilendiginde <details> varsayilana doner; acik/kapali durumu
  // sessionStorage'da tutulur.
  var AUTO_KEY = "nobet-auto-open";

  function setupAuto() {
    var autoBox = document.getElementById("otomatik");
    if (!autoBox) { return; }
    try {
      var savedAuto = sessionStorage.getItem(AUTO_KEY);
      if (savedAuto === "1") { autoBox.open = true; }
      else if (savedAuto === "0") { autoBox.open = false; }
    } catch (e) { /* depolama yok: varsayilan */ }
    autoBox.addEventListener("toggle", function () {
      try { sessionStorage.setItem(AUTO_KEY, autoBox.open ? "1" : "0"); } catch (e) { /* onemsiz */ }
    });
  }

  // ---- masaustu bildirimi ----
  // "Ne bildirildi" bilgisi localStorage'da yasar: arka plandaki sekme sayfayi
  // bastan yukler (bkz. refresh). Bildirim sayfaya degil service worker'a bagli gosterilir.
  var NOTIFY_FLAG = "nobet-notify";
  var NOTIFIED_KEY = "nobet-notified";
  var notifyBtn = document.getElementById("notify-toggle");
  var notifyReady = false;
  var notifyLabel = notifyBtn ? notifyBtn.querySelector("span") : null;

  function store(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* depolama yok */ }
  }

  function load(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }

  function notified() {
    try {
      var list = JSON.parse(load(NOTIFIED_KEY) || "[]");
      return Array.isArray(list) ? list.map(String) : [];
    } catch (e) { return []; }
  }

  // Hangi durumlarin bildirim gonderecegi ayarlardan gelir (window.NOBET_CONFIG).
  var NOTIFY_STATES = (window.NOBET_CONFIG && window.NOBET_CONFIG.notify) || {};

  function notifyAllowed(state) {
    return NOTIFY_STATES[state === "permission" ? "permission" : "waiting"] !== false;
  }

  function waiting() {
    var out = [];
    var items = document.querySelectorAll('#sessions tr[data-group="attn"]');
    for (var i = 0; i < items.length; i += 1) {
      if (!notifyAllowed(items[i].getAttribute("data-state"))) { continue; }
      out.push({
        key: items[i].getAttribute("data-sid") + ":" + items[i].getAttribute("data-state"),
        sid: items[i].getAttribute("data-sid"),
        state: items[i].getAttribute("data-state"),
        title: items[i].getAttribute("data-title") || "",
        task: items[i].getAttribute("data-task") || "",
        host: items[i].getAttribute("data-host") || ""
      });
    }
    return out;
  }

  function notifyOn() {
    return load(NOTIFY_FLAG) === "on" && Notification.permission === "granted";
  }

  function paintNotify() {
    var blocked = Notification.permission === "denied";
    var on = !blocked && notifyOn();
    notifyBtn.disabled = blocked;
    notifyBtn.setAttribute("aria-pressed", on ? "true" : "false");
    if (blocked) { notifyBtn.title = T("notify_blocked_title"); } else { notifyBtn.removeAttribute("title"); }
    if (notifyLabel) {
      notifyLabel.textContent = blocked ? T("notify_blocked") :
        (on ? T("notify_on") : T("notify_enable"));
    }
  }

  function show(item) {
    var title = T(item.state === "permission" ? "state_permission" : "state_waiting") +
      (item.host ? " · " + item.host : "");
    var body = [item.title, item.task].filter(Boolean).join(" — ");
    var fav = document.getElementById("favicon");
    navigator.serviceWorker.ready.then(function (reg) {
      return reg.showNotification(title, {
        body: body, tag: "nobet-" + item.sid, icon: fav ? fav.href : undefined,
        renotify: false, silent: false
      });
    }).catch(function () { /* bildirim gosterilemedi: sessiz */ });
  }

  function detect() {
    var items = waiting();
    var seen = notified();
    var watching = document.visibilityState === "visible" && document.hasFocus();
    items.forEach(function (it) {
      if (seen.indexOf(it.key) < 0 && !watching) { show(it); }
    });
    // Artik beklemeyenler listeden duser; tekrar beklemeye dusunce yeniden bildirilir.
    store(NOTIFIED_KEY, JSON.stringify(items.map(function (it) { return it.key; })));
  }

  if (notifyBtn && "Notification" in window && "serviceWorker" in navigator &&
      window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").then(function () {
      notifyBtn.hidden = false;
      notifyReady = true;
      paintNotify();
      if (notifyOn()) { detect(); }
    }).catch(function () { /* ozellik kapali kalir */ });

    actions["toggle-notify"] = function () {
      if (notifyOn()) {
        store(NOTIFY_FLAG, "off");
        paintNotify();
        return;
      }
      Notification.requestPermission().then(function (permission) {
        if (permission === "granted") {
          store(NOTIFY_FLAG, "on");
          // Acar acmaz eski bekleyenler icin yagmur olmasin.
          store(NOTIFIED_KEY, JSON.stringify(waiting().map(function (it) { return it.key; })));
        }
        paintNotify();
      });
    };
  }

  // ---- yenileme ----
  // Sayfa bastan yuklenmez: yeni surum arka planda alinir, yalnizca [data-live] bolgeleri degisir.
  // Kaydirma, odak ve filtre yerinde kalir; ekran titremez.
  var FETCH_MS = 8000;
  var stale = document.getElementById("stale");
  var loading = false;
  var lastGood = new Date();

  function clockText(date) {
    return two(date.getHours()) + ":" + two(date.getMinutes());
  }

  function states() {
    var out = {};
    Array.prototype.forEach.call(rows || [], function (row) {
      out[row.getAttribute("data-sid")] = row.getAttribute("data-state");
    });
    return out;
  }

  // Kullanici metin seciyorsa icerik altindan cekilmez.
  function reading() {
    if (!document.hasFocus()) { return false; }
    var selection = window.getSelection();
    return selection && !selection.isCollapsed;
  }

  // Odaktaki ogenin yeni icerikteki karsiligini bulan secici.
  function focusKey() {
    var el = document.activeElement;
    if (!el || !el.closest("[data-live]")) { return ""; }
    if (el.id) { return "#" + el.id; }
    if (el.hasAttribute("data-filter")) { return '[data-filter="' + el.getAttribute("data-filter") + '"]'; }
    if (el.hasAttribute("data-host-filter")) {
      return '[data-host-filter="' + CSS.escape(el.getAttribute("data-host-filter")) + '"]';
    }
    if (el.hasAttribute("data-alias")) {
      return '[data-action="' + el.getAttribute("data-action") + '"][data-alias="' +
        el.getAttribute("data-alias") + '"]';
    }
    if (el.hasAttribute("data-action")) { return '[data-action="' + el.getAttribute("data-action") + '"]'; }
    return el.tagName === "SUMMARY" ? "#otomatik > summary" : "";
  }

  // Durum degisince seritler yeni yerlerine kayar; yalniz o an ad verilir.
  function nameRows(on) {
    Array.prototype.forEach.call(rows || [], function (row, i) {
      row.style.viewTransitionName = on ? "row-" + CSS.escape(row.getAttribute("data-sid") || i) : "";
    });
  }

  function moves(next, before) {
    var after = next.querySelectorAll("#sessions tr[data-group]");
    return Array.prototype.some.call(after, function (row) {
      return before[row.getAttribute("data-sid")] !== row.getAttribute("data-state");
    }) || after.length !== Object.keys(before).length;
  }

  function swap(markup) {
    var next = new DOMParser().parseFromString(markup, "text/html");
    var token = next.querySelector('meta[name="nobet-token"]');
    var main = next.querySelector("main");
    // Sunucu yeniden baslamis: eski token gecersiz, betik de eskimis olabilir.
    // Gizli sekme: tarayici zamanlayicilari seyrekletir, bastan yuklemek bunu sifirlar.
    if (!main || !token || token.getAttribute("content") !== C.token || document.hidden) {
      location.reload();
      return;
    }
    var before = states();
    var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (document.startViewTransition && !still && moves(next, before)) {
      nameRows(true);
      document.startViewTransition(function () { paint(next, before); nameRows(true); })
        .finished.then(function () { nameRows(false); }, function () { nameRows(false); });
    } else {
      paint(next, before);
    }
  }

  function paint(next, before) {
    var focus = focusKey();
    Array.prototype.forEach.call(document.querySelectorAll("[data-live]"), function (area) {
      var fresh = next.querySelector('[data-live="' + area.getAttribute("data-live") + '"]');
      if (fresh) { area.innerHTML = fresh.innerHTML; }
    });
    document.title = next.title;
    document.getElementById("favicon").href = next.getElementById("favicon").href;
    setupFilter();
    setupAuto();
    setupWaits();
    Array.prototype.forEach.call(rows, function (row) {
      if (before[row.getAttribute("data-sid")] !== row.getAttribute("data-state")) {
        row.classList.add("is-new");
      }
    });
    var target = focus && document.querySelector(focus);
    if (target) { target.focus({ preventScroll: true }); }
    if (notifyReady && notifyOn()) { detect(); }
  }

  function refresh() {
    if (loading || !C.settled() || reading()) { return; }
    loading = true;
    var abort = new AbortController();
    var timer = setTimeout(function () { abort.abort(); }, FETCH_MS);
    fetch(location.pathname, { cache: "no-store", signal: abort.signal }).then(function (res) {
      if (!res.ok) { throw new Error("HTTP " + res.status); }
      return res.text();
    }).then(function (markup) {
      lastGood = new Date();
      stale.hidden = true;
      if (C.settled() && !reading()) { swap(markup); }
    }).catch(function () {
      if (stale.hidden) {
        stale.textContent = T("js_stale", { time: clockText(lastGood) });
        stale.hidden = false;
      }
    }).then(function () {
      clearTimeout(timer);
      loading = false;
    });
  }

  setupFilter();
  setupAuto();
  setupWaits();
  setInterval(tick, 1000);
  setInterval(refresh, REFRESH_MS);
  // Sekmeye gecildigi an guncel cevap gorunsun.
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) { refresh(); }
  });
})();
