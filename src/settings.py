"""Kullanici ayarlari: ``~/.claude/nobet-settings.json``.

Tek kaynak burasi: varsayilanlar, gecerli araliklar, dogrulama, okuma ve yazma.
Dosya makineye ozgudur (``scan.claude_home()`` altinda) ve uzak makinelere
gonderilmez; uzakta yalnizca hesaplanmis esikler (``thresholds``) gider.

``load`` asla istisna firlatmaz: dosya yok, bozuk ya da bir deger gecersizse o
anahtar varsayilana duser. ``save`` once dogrular; hatali veri diske yazilmaz.
"""

import json
import os

from . import fsutil
from . import scan

FILE_NAME = "nobet-settings.json"
VERSION = 1

#: Otomatik (SDK) oturumlarin panodaki yeri.
AUTO_CHOICES = ("section", "main", "hidden")

DEFAULTS = {
    "auto_sessions": "section",
    "long_shell_min": 30,
    "long_workflow_min": 120,
    "notify_permission": True,
    "notify_waiting": True,
    "hours": scan.DEFAULT_WINDOW_HOURS,
}

#: Tamsayi ayarlarin ``(en az, en cok)`` degerleri (dahil).
RANGES = {
    "long_shell_min": (5, 1440),
    "long_workflow_min": (5, 1440),
    "hours": (1, 168),
}

CHOICES = {"auto_sessions": AUTO_CHOICES}


def settings_path():
    return os.path.join(scan.claude_home(), FILE_NAME)


def _check(key, value):
    """Tek ayari dogrular: ``None`` (gecerli) ya da hata sozlugu."""
    default = DEFAULTS[key]
    if key in CHOICES:
        if not isinstance(value, str):
            return {"code": "type"}
        if value not in CHOICES[key]:
            return {"code": "choice"}
        return None
    if isinstance(default, bool):
        return None if type(value) is bool else {"code": "type"}
    # int: bool, int'in alt sinifi ama kabul edilmez.
    if type(value) is not int:
        return {"code": "type"}
    low, high = RANGES[key]
    if not low <= value <= high:
        return {"code": "range", "min": low, "max": high}
    return None


def validate(data):
    """``(temiz, hatalar)``. Bilinmeyen anahtar atilir; eksik anahtar yok sayilir."""
    clean, errors = {}, {}
    if not isinstance(data, dict):
        return clean, errors
    for key in DEFAULTS:
        if key not in data:
            continue
        error = _check(key, data[key])
        if error:
            errors[key] = error
        else:
            clean[key] = data[key]
    return clean, errors


def load(path=None):
    """Kayitli ayarlar; eksik/gecersiz her sey varsayilan. Istisna firlatmaz."""
    values = dict(DEFAULTS)
    try:
        with open(path or settings_path(), encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError, RecursionError):
        return values
    values.update(validate(data)[0])
    return values


def save(values, path=None):
    """Dogrular ve atomik yazar: ``(kaydedilen, hatalar)``.

    Hata varsa hicbir sey yazilmaz ve kaydedilen ``None`` olur. Eksik anahtarlar
    varsayilanla tamamlanir. Disk hatasi ``OSError`` olarak yukselir.
    """
    clean, errors = validate(values)
    if errors:
        return None, errors
    merged = dict(DEFAULTS)
    merged.update(clean)
    target = path or settings_path()
    directory = os.path.dirname(os.path.abspath(target))
    os.makedirs(directory, exist_ok=True)
    payload = dict(version=VERSION, **merged)
    fsutil.atomic_write_text(target, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return merged, {}


def thresholds(values):
    """Uzun is esikleri (saniye): ``{"shell", "agent", "workflow"}``."""
    shell = values["long_shell_min"] * 60
    return {"shell": shell, "agent": shell, "workflow": values["long_workflow_min"] * 60}


def effective(values, locked=None):
    """Dosya degerleri uzerine komut satiriyla kilitlenenler (``--hours``)."""
    merged = dict(values)
    merged.update(locked or {})
    return merged
