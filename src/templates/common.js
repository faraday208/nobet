// Pano ve ayarlar sayfasinin ortak kodu: metin (T), post + token, say, iki adimli
// butonlar, makine islemleri ve PC ekle diyalogu. Sayfaya board.js ya da
// settings.js'ten once gomulur; onlar window.NobetCommon uzerinden kullanir.
window.NobetCommon = (function () {
  "use strict";

  // Yalnizca yerel sunucu modunda yuklenir. Her POST, sunucunun sayfaya gomdugu
  // token'i ozel baslikta tasir; baska bir sitenin bu sunucuya istek atmasini
  // engelleyen sey bu baslik.
  var meta = document.querySelector('meta[name="nobet-token"]');
  var TOKEN = meta ? meta.getAttribute("content") : "";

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

  // Sayfa kendini yenileyebilir mi: diyalog aciksa, istek surerken, bir sonuc
  // gosterilirken ya da bir buton onay beklerken yenileme yazilani siler.
  function settled() {
    return !(dialog && dialog.open) && inFlight === 0 && Date.now() >= holdUntil &&
      !document.querySelector("[data-armed]");
  }

  return { T: T, post: post, say: say, actions: actions, settled: settled };
})();
