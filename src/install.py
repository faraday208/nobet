"""Hook'u Claude Code'un global ayarlarina kurar ve kaldirir.

Nobet iki kaynaktan beslenir; transcript'ler kendiliginden yazilir ama "izin
bekliyor" gibi anlik durumu yalnizca hook gorur. Bu modul o hook'u
``~/.claude/settings.json`` icine ekler.

Kurulan olaylar bilerek seyrek olanlar: ``Notification``, ``Stop``,
``SessionStart``, ``SessionEnd``, ``PreCompact``. ``PreToolUse`` KURULMAZ — her
tool cagrisinda process baslatmak paralel oturumlarda fark edilir gecikme
yaratir, ustelik hangi tool'un calistigi zaten transcript'ten okunuyor.
"""

import json
import os
import shutil
import sys
import time

from . import fsutil
from . import scan

#: settings.json icinde bu modulun yonettigi olaylar.
MANAGED_EVENTS = ("Notification", "Stop", "SessionStart", "SessionEnd", "PreCompact")

#: Hook komutunun sonuna eklenen etiket; script'ler yok sayar. Kimlik klasor
#: adindan degil bu etiketten gelir (depo baska adla klonlanabilir).
HOOK_TAG = "--nobet-hook"

#: Etiketten onceki kurulumlarin imzalari; yalnizca eski girdiler yukseltilebilsin
#: (re-install tazeler, uninstall siler) diye taninir. Yeni kurulum yazmaz.
LEGACY_MARKERS = (
    "nobet/hooks/session-log.ps1",
    "nobet/hooks/session-log.py",
    "nobet/session-log.py",
)


def settings_path():
    return os.path.join(scan.claude_home(), "settings.json")


def hook_script_path(platform=None):
    """Depodaki hook script'inin mutlak yolu.

    Windows'ta PowerShell script'i; diger platformlarda PowerShell olmayabilir,
    orada ayni kaydi yazan Python esi kullanilir.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    name = "session-log.ps1" if (platform or os.name) == "nt" else "session-log.py"
    return os.path.join(root, "hooks", name)


def hook_command(script=None, python=None):
    """Hook girdisinin komutu: ``.py`` script Python ile, digeri PowerShell ile."""
    script = script or hook_script_path()
    if script.endswith(".py"):
        return '"%s" "%s" %s' % (python or sys.executable, script, HOOK_TAG)
    return ('powershell -NoProfile -ExecutionPolicy Bypass -File "%s" %s'
            % (script, HOOK_TAG))


def _load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _save(path, data):
    # Atomik: yarida kalan yazim Claude Code'un global ayarini bozmasin.
    fsutil.atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def backup(path):
    """Ayar dosyasinin zaman damgali kopyasini birakir."""
    if not os.path.exists(path):
        return None
    target = "%s.bak-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, target)
    return target


def _own_scripts():
    """Bu deponun hook script'leri; etiketsiz eski girdi baska adli bir klonda
    kurulmus olabilir, script yolu degismediyse yine bizimdir."""
    if "__file__" not in globals():  # uzak betikte modul dosyasiz yuklenir
        return ()
    return tuple(hook_script_path(p).replace("\\", "/") for p in ("nt", "posix"))


def is_ours(entry):
    """Verilen hook girdisi bu proje tarafindan mi kurulmus?"""
    markers = LEGACY_MARKERS + _own_scripts()
    for hook in entry.get("hooks", []):
        command = hook.get("command", "").replace("\\", "/")
        if HOOK_TAG in command or any(m in command for m in markers):
            return True
    return False


def install(path=None, script=None, python=None):
    """Hook'u kurar. Mevcut ayarlar korunur; yalnizca ``hooks`` genisletilir."""
    path = path or settings_path()
    saved = backup(path)
    data = _load(path)

    entry = {"hooks": [{
        "type": "command",
        "command": hook_command(script, python),
        "async": True,       # oturumu bloklamasin
        "timeout": 10,
    }]}

    hooks = data.setdefault("hooks", {})
    for event in MANAGED_EVENTS:
        # Baskasinin ayni olaya kurdugu hook'lari koru, kendi girdimizi tazele.
        others = [e for e in hooks.get(event, []) if not is_ours(e)]
        hooks[event] = others + [dict(entry)]

    _save(path, data)
    return {"settings": path, "backup": saved, "events": list(MANAGED_EVENTS)}


def uninstall(path=None):
    """Yalnizca bu projenin kurdugu girdileri kaldirir."""
    path = path or settings_path()
    if not os.path.exists(path):
        return {"settings": path, "backup": None, "removed": 0}

    saved = backup(path)
    data = _load(path)
    hooks = data.get("hooks", {})
    removed = 0

    for event in MANAGED_EVENTS:
        entries = hooks.get(event, [])
        kept = [e for e in entries if not is_ours(e)]
        removed += len(entries) - len(kept)
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event, None)

    if not hooks:
        data.pop("hooks", None)

    _save(path, data)
    return {"settings": path, "backup": saved, "removed": removed}


def status(path=None):
    """Hook kurulu mu, hangi olaylarda?

    ``complete`` yalnizca butun ``MANAGED_EVENTS`` kuruluysa dogrudur; eski bir
    kurulumda yeni eklenen olay (or. ``PreCompact``) eksikse yeniden kurulmali.
    """
    path = path or settings_path()
    data = _load(path)
    hooks = data.get("hooks", {})
    installed = [e for e in MANAGED_EVENTS
                 if any(is_ours(x) for x in hooks.get(e, []))]
    return {
        "settings": path,
        "installed": installed,
        "complete": len(installed) == len(MANAGED_EVENTS),
        "missing": [e for e in MANAGED_EVENTS if e not in installed],
        "events_file": scan.events_path(),
        "events_exists": os.path.exists(scan.events_path()),
    }
