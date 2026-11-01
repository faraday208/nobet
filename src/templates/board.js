(function () {
  "use strict";

  // Yalnizca pano sayfasi: filtre, otomatik bolum, bildirim, otomatik yenileme.
  var C = window.NobetCommon;
  var T = C.T;
  var actions = C.actions;
  var REFRESH_MS = 10000;

  // Filtre: durum sekmeleri + makine secici. Secim sessionStorage'da tutulur,
  // sayfa her yenilendiginde geri uygulanir.
  var FILTER_KEY = "nobet-filter";
  var tabs = document.querySelectorAll("[data-filter]");
  var hostSelect = document.getElementById("host-filter");
  var rows = document.querySelectorAll("#sessions tr[data-group]");
  var emptyNote = document.getElementById("filter-empty");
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
    for (var j = 0; j < tabs.length; j += 1) {
      tabs[j].setAttribute("aria-pressed",
        tabs[j].getAttribute("data-filter") === filter.group ? "true" : "false");
    }
    if (emptyNote) { emptyNote.hidden = shown > 0 || rows.length === 0; }
  }

  if (tabs.length) {
    loadFilter();
    var groups = Array.prototype.map.call(tabs, function (t) { return t.getAttribute("data-filter"); });
    if (groups.indexOf(filter.group) < 0) { filter.group = "all"; }
    if (hostSelect) {
      var known = Array.prototype.map.call(hostSelect.options, function (o) { return o.value; });
      if (known.indexOf(filter.host) < 0) { filter.host = ""; }
      hostSelect.value = filter.host;
      hostSelect.addEventListener("change", function () {
        filter.host = hostSelect.value;
        saveFilter();
        applyFilter();
      });
    } else {
      filter.host = "";
    }
    for (var t = 0; t < tabs.length; t += 1) {
      tabs[t].addEventListener("click", function (event) {
        filter.group = event.currentTarget.getAttribute("data-filter");
        saveFilter();
        applyFilter();
      });
    }
    applyFilter();
  }

  // ---- otomatik oturumlar bolumu ----
  // Sayfa her yenilendiginde <details> varsayilana doner; acik/kapali durumu
  // sessionStorage'da tutulur.
  var AUTO_KEY = "nobet-auto-open";
  var autoBox = document.getElementById("otomatik");
  if (autoBox) {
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
  // Sayfa 10 sn'de bir yenilendigi icin "ne bildirildi" bilgisi yalnizca
  // localStorage'da yasar. Bildirim sayfaya degil service worker'a bagli gosterilir.
  var NOTIFY_FLAG = "nobet-notify";
  var NOTIFIED_KEY = "nobet-notified";
  var notifyBtn = document.getElementById("notify-toggle");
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
    var items = document.querySelectorAll(".attn-row[data-sid]");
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

  // Meta-refresh yerine: sayfa yalnizca bos bir anda yenilenir (C.settled).
  setInterval(function () {
    if (C.settled()) { location.reload(); }
  }, REFRESH_MS);
})();
