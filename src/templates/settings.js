(function () {
  "use strict";

  // Yalnizca ayarlar sayfasi. Sayfa kendini yenilemez; yazilan deger kaybolmasin.
  var C = window.NobetCommon;
  var T = C.T;
  var DEFAULTS = window.NOBET_DEFAULTS || {};
  var KEYS = ["auto_sessions", "long_shell_min", "long_workflow_min",
              "notify_permission", "notify_waiting", "hours", "startup"];
  var CLOSE_MS = 2000;

  var form = document.getElementById("settings-form");
  var bar = document.getElementById("set-bar");
  var status = document.getElementById("set-status");
  var live = document.getElementById("set-live");
  var notifyHelp = document.getElementById("notify-help");
  var saveBtn = document.getElementById("set-save");
  var discardBtn = document.getElementById("set-discard");
  var defaultsBtn = document.getElementById("set-defaults");
  var autoDesc = document.getElementById("auto-desc");
  var baseline = "";
  var saving = false;
  var closeTimer = 0;
  var serverErrors = {};
  var kind = ""; // durum metni: "", "fail" (sunucu hatasi), "invalid" (gecersiz alan)

  function field(key) {
    return form.elements[key];
  }

  function isRadio(el) {
    return !!el && el.length !== undefined && !!el[0] && el[0].type === "radio";
  }

  function isLocked(el) {
    return isRadio(el) ? !!el[0].disabled : !!el.disabled;
  }

  // Kilitli olmayan alanlarin degerleri; sunucuya giden govde de budur.
  function collect() {
    var body = {};
    KEYS.forEach(function (key) {
      var el = field(key);
      if (!el || isLocked(el)) { return; }
      if (isRadio(el)) {
        for (var i = 0; i < el.length; i += 1) {
          if (el[i].checked) { body[key] = el[i].value; }
        }
      } else if (el.type === "checkbox") {
        body[key] = el.checked;
      } else {
        body[key] = el.value.trim() === "" ? null : Number(el.value);
      }
    });
    return body;
  }

  function fill(values) {
    KEYS.forEach(function (key) {
      var el = field(key);
      if (!el || isLocked(el) || values[key] === undefined) { return; }
      if (isRadio(el)) {
        for (var i = 0; i < el.length; i += 1) { el[i].checked = el[i].value === values[key]; }
      } else if (el.type === "checkbox") {
        el.checked = !!values[key];
      } else {
        el.value = values[key];
      }
    });
  }

  function snapshot() {
    return JSON.stringify(collect());
  }

  function dirty() {
    return snapshot() !== baseline;
  }

  // Sayi alani gecerli mi: bos olmayan tam sayi ve [min, max] icinde.
  function numberError(el) {
    var raw = el.value.trim();
    var low = Number(el.min);
    var high = Number(el.max);
    var n = Number(raw);
    if (raw === "" || !isFinite(n) || Math.floor(n) !== n || n < low || n > high) {
      return T("set_err_range", { min: low, max: high });
    }
    return "";
  }

  function paintError(key, text) {
    var slot = document.getElementById("err-" + key);
    var el = field(key);
    if (slot) {
      slot.textContent = text || "";
      slot.hidden = !text;
    }
    if (el && el.type === "number") {
      if (text) { el.setAttribute("aria-invalid", "true"); }
      else { el.removeAttribute("aria-invalid"); }
    }
  }

  // Istemci dogrulamasi + sunucudan gelen son hatalar (alan degisince silinir).
  // Hata yeri hem sayi hem secim alanlari icin err-<anahtar> kimligini tasir.
  function validate() {
    var bad = false;
    KEYS.forEach(function (key) {
      var el = field(key);
      if (!el || isLocked(el)) { return; }
      var text = (el.type === "number" ? numberError(el) : "") || serverErrors[key] || "";
      paintError(key, text);
      if (text) { bad = true; }
    });
    return !bad;
  }

  function paintDesc() {
    var el = field("auto_sessions");
    if (!autoDesc || !isRadio(el)) { return; }
    for (var i = 0; i < el.length; i += 1) {
      if (el[i].checked) { autoDesc.textContent = T("set_auto_" + el[i].value + "_desc"); }
    }
  }

  function say(text, tone, why) {
    kind = why || "";
    status.textContent = text;
    live.textContent = text;
    status.className = "set-status" + (tone ? " is-" + tone : "");
  }

  function sync() {
    paintDesc();
    var valid = validate();
    var changed = dirty();
    if (changed) {
      clearTimeout(closeTimer);
      if (!saving && kind !== "fail") {
        if (valid) { say(T("set_unsaved"), ""); }
        else if (kind !== "invalid") { say(T("set_invalid"), "bad", "invalid"); }
      }
      bar.hidden = false;
    } else if (!saving && kind !== "fail" && status.className.indexOf("is-ok") < 0) {
      if (kind === "invalid") { say("", ""); }
      bar.hidden = true;
    }
    saveBtn.disabled = saving || !valid || !changed;
    discardBtn.disabled = saving;
  }

  function onEdit(event) {
    var name = event.target && event.target.name;
    if (name) { delete serverErrors[name]; }
    if (kind === "fail") { say("", ""); }
    sync();
  }

  function save() {
    if (saving || saveBtn.disabled) { return; }
    saving = true;
    clearTimeout(closeTimer);
    say(T("set_saving"), "");
    sync();
    C.post("/api/settings", collect()).then(function (data) {
      saving = false;
      if (data.ok) {
        serverErrors = {};
        baseline = snapshot();
        say(T("set_saved"), "ok");
        sync();
        closeTimer = setTimeout(function () {
          if (!dirty() && !saving) { say("", ""); bar.hidden = true; }
        }, CLOSE_MS);
        return;
      }
      serverErrors = data.errors || {};
      say(T("set_save_failed", { error: data.error || "" }), "bad", "fail");
      sync();
    });
  }

  function discard() {
    fill(JSON.parse(baseline));
    serverErrors = {};
    say("", "");
    sync();
  }

  function restoreDefaults() {
    fill(DEFAULTS);
    serverErrors = {};
    sync();
  }

  form.addEventListener("input", onEdit);
  form.addEventListener("change", onEdit);
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    save();
  });
  saveBtn.addEventListener("click", save);
  discardBtn.addEventListener("click", discard);
  defaultsBtn.addEventListener("click", restoreDefaults);

  // Kaydedilmemis degisiklikle sayfadan cikis (baglanti, dil secici, yenileme).
  window.addEventListener("beforeunload", function (event) {
    if (!dirty()) { return; }
    event.preventDefault();
    event.returnValue = "";
  });

  // Bildirim destegi yoksa (board.js ile ayni kosul) yardim metni bunu soyler.
  if (notifyHelp && !("Notification" in window && "serviceWorker" in navigator &&
                      window.isSecureContext)) {
    notifyHelp.textContent = T("set_notify_unsupported");
  }

  baseline = snapshot();
  sync();
})();
