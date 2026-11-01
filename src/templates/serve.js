(function () {
  "use strict";

  // Yalnizca yerel sunucu modunda yuklenir. Her POST, sunucunun sayfaya gomdugu
  // token'i ozel baslikta tasir; baska bir sitenin bu sunucuya istek atmasini
  // engelleyen sey bu baslik.
  var meta = document.querySelector('meta[name="nobet-token"]');
  var TOKEN = meta ? meta.getAttribute("content") : "";
  var REFRESH_MS = 10000;

  // Metinler sunucunun sayfaya gomdugu sozlukten gelir (window.NOBET_TEXT);
  // {ad} yer tutuculari params ile doldurulur. Anahtar yoksa anahtarin kendisi.
  var TEXT = window.NOBET_TEXT || {};
  function T(key, params) {
    var out = Object.prototype.hasOwnProperty.call(TEXT, key) ? String(TEXT[key]) : key;
    return out.replace(/\{(\w+)\}/g, function (all, name) {
      return params && params[name] !== undefined ? params[name] : all;
    });
  }
  var ARM_MS = 4000;

  var dialog = document.getElementById("add-host");
  var form = document.getElementById("add-form");
  var input = document.getElementById("add-alias");
  var result = document.getElementById("add-result");
  var note = document.getElementById("host-note");
  var inFlight = 0;
  var holdUntil = 0;

  function post(path, body) {
    inFlight += 1;
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Nobet-Token": TOKEN },
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.json().catch(function () {
        return { ok: false, error: "HTTP " + res.status };
      });
    }, function () {
      return { ok: false, error: T("js_unreachable") };
    }).then(function (data) {
      inFlight -= 1;
      return data;
    });
  }

  function say(target, text, tone) {
    if (!target) { return; }
    target.textContent = text;
    target.className = target.className.replace(/\s*is-(ok|warn)/g, "") +
      (tone ? " is-" + tone : "");
  }

  function describe(d) {
    return T("js_describe", {
      hostname: d.hostname, version: d.version, python: d.python,
      sessions: d.sessions + " " + T(d.sessions === 1 ? "js_session_one" : "js_session_other"),
      hook: T(d.hook ? "js_hook_yes" : "js_hook_no")
    });
  }

  function alias() {
    return input.value.trim();
  }

  function busy(on) {
    var buttons = form.querySelectorAll("button");
    for (var i = 0; i < buttons.length; i += 1) { buttons[i].disabled = on; }
  }

  function loadAliases() {
    fetch("/api/ssh-aliases").then(function (res) { return res.json(); }).then(function (data) {
      var list = document.getElementById("ssh-aliases");
      while (list.firstChild) { list.removeChild(list.firstChild); }
      (data.aliases || []).forEach(function (name) {
        var option = document.createElement("option");
        option.value = name;
        list.appendChild(option);
      });
    }).catch(function () { /* oneri listesi olmadan da yazilabilir */ });
  }

  function tryHost(add) {
    var name = alias();
    if (!name) {
      say(result, T("js_alias_first"), "warn");
      input.focus();
      return;
    }
    busy(true);
    say(result, T(add ? "js_testing_add" : "js_testing", { name: name }), "");
    post(add ? "/api/hosts" : "/api/hosts/test", { alias: name }).then(function (d) {
      busy(false);
      if (!d.ok) {
        say(result, T("js_failed", { error: d.error }), "warn");
        return;
      }
      if (add) {
        say(result, T("js_added", { name: name, info: describe(d) }), "ok");
        setTimeout(function () { location.reload(); }, 1500);
      } else {
        say(result, describe(d), "ok");
      }
    });
  }

  // Iki adimli butonlar: ilk tik "emin misin?" sorar, ikinci tik calistirir.
  // Tarayici diyalogu (confirm) kullanilmaz.
  function armed(button) {
    if (button.getAttribute("data-armed") === "1") { return true; }
    var original = button.textContent;
    button.setAttribute("data-armed", "1");
    button.classList.add("is-armed");
    button.textContent = button.getAttribute("data-confirm") || T("confirm_remove");
    setTimeout(function () {
      if (button.getAttribute("data-armed") !== "1") { return; }
      button.removeAttribute("data-armed");
      button.classList.remove("is-armed");
      button.textContent = original;
    }, ARM_MS);
    return false;
  }

  // Sonuc butonun oldugu yerde gorunmeli: uyari kutusu sayfanin ustunde,
  // Makineler notu ise en altta (uyaridan tiklayan onu gormez).
  function noteFor(button) {
    var row = button.closest(".notice-row");
    return (row && row.querySelector(".notice-state")) || note;
  }

  function hostAction(button, path, working, done) {
    if (!armed(button)) { return; }
    var name = button.getAttribute("data-alias");
    var target = noteFor(button);
    button.removeAttribute("data-armed");
    button.classList.remove("is-armed");
    button.disabled = true;
    button.textContent = working;
    post("/api/hosts/" + encodeURIComponent(name) + path).then(function (d) {
      if (!d.ok) {
        button.disabled = false;
        button.textContent = T("js_error");
        say(target, name + ": " + d.error, "warn");
        holdUntil = Date.now() + 15000;
        return;
      }
      say(target, done(name, d), "ok");
      holdUntil = Date.now() + 8000;
      setTimeout(function () { location.reload(); }, 8000);
    });
  }

  var actions = {
    "open-add": function () {
      input.value = "";
      say(result, "", "");
      busy(false);
      loadAliases();
      dialog.showModal();
      input.focus();
    },
    "close": function () { dialog.close(); },
    // Dil secimi cerezde yasar; sunucu bir sonraki istekte okur.
    "set-lang": function (button) {
      var code = button.getAttribute("data-lang");
      if (code !== "tr" && code !== "en") { return; }
      document.cookie = "nobet-lang=" + code + "; Path=/; Max-Age=31536000; SameSite=Strict";
      location.reload();
    },
    "test": function () { tryHost(false); },
    "remove": function (button) {
      hostAction(button, "/remove", T("js_removing"), function (name) {
        return T("js_removed", { name: name });
      });
    },
    "install-hook": function (button) {
      hostAction(button, "/install-hook", T("js_installing"), function (name, d) {
        return T("js_hook_done", { name: name }) +
          (d.backup ? T("js_backup", { backup: d.backup }) : "") + "." +
          T("js_hook_pickup");
      });
    }
  };

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-action]");
    if (!button) { return; }
    var run = actions[button.getAttribute("data-action")];
    if (run) {
      event.preventDefault();
      run(button);
    }
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    tryHost(true);
  });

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

  function waiting() {
    var out = [];
    var items = document.querySelectorAll(".attn-row[data-sid]");
    for (var i = 0; i < items.length; i += 1) {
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

  // Meta-refresh yerine: form acikken, istek surerken ya da bir buton onay
  // beklerken sayfa yenilenmez, yoksa yazilan deger ve mesaj kaybolur.
  setInterval(function () {
    if (dialog.open || inFlight > 0 || Date.now() < holdUntil ||
        document.querySelector("[data-armed]")) {
      return;
    }
    location.reload();
  }, REFRESH_MS);
})();
