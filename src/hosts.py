"""Uzak makine kaydi: panoya eklenen SSH baglantilari.

Kayit makineye ozgudur (``~/.claude/nobet-hosts.json``): her makine kendi bakis
acisindan baska makinelere baglanir. ``~/.claude`` ozel bir config reposu ile senkronize
edildigi icin dosya orada git disinda tutulur.

Kimlik bilgisi saklanmaz. Kullanici adi, anahtar ve gercek adres ``~/.ssh/config``
icinde kalir; burada yalnizca SSH takma adi ve uzak taraftaki Python komutu durur.
"""

import json
import os
import re
import threading
import time

from . import fsutil
from . import scan

#: SSH takma adi. ``-`` ile baslayamaz: ``-oProxyCommand=...`` gibi bir ad ssh'a
#: secenek olarak gecer ve yerelde komut calistirir.
ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")

#: Uzak makinede calistirilmasina izin verilen Python komutlari.
PYTHONS = ("python3", "python", "py")

#: Bu makinenin API'deki adi; uzak takma ad olarak kullanilamaz.
LOCAL = "local"

_lock = threading.Lock()


def hosts_path():
    return os.path.join(scan.claude_home(), "nobet-hosts.json")


def ssh_config_path():
    return os.path.join(os.path.expanduser("~"), ".ssh", "config")


def valid_alias(alias):
    return (isinstance(alias, str) and alias != LOCAL
            and bool(ALIAS_RE.match(alias)))


def valid_python(command):
    return command in PYTHONS


def load(path=None):
    """Kayitli makineler. Dosya yoksa ya da bozuksa bos liste.

    Elle duzenlenmis dosyadaki gecersiz girdi sessizce atlanir; dogrulanmamis bir
    ad hicbir zaman ssh komut satirina ulasmaz.
    """
    path = path or hosts_path()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    entries = data.get("hosts") if isinstance(data, dict) else None
    hosts = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        if valid_alias(entry.get("alias")) and valid_python(entry.get("python")):
            hosts.append({"alias": entry["alias"], "python": entry["python"],
                          "added": str(entry.get("added") or "")})
    return hosts


def save(hosts, path=None):
    """Kaydi yazar. Atomik yazilir; yarim kalan yazim dosyayi bozmaz."""
    path = path or hosts_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = json.dumps({"version": 1, "hosts": hosts}, indent=2, ensure_ascii=False)
    fsutil.atomic_write_text(path, text + "\n")


def find(alias, path=None):
    for host in load(path):
        if host["alias"] == alias:
            return host
    return None


def add(alias, python, path=None):
    """Makineyi ekler; ayni ad varsa Python komutunu yerinde gunceller."""
    if not valid_alias(alias):
        raise ValueError("gecersiz takma ad: %r" % (alias,))
    if not valid_python(python):
        raise ValueError("gecersiz Python komutu: %r" % (python,))
    with _lock:
        hosts = load(path)
        entry = {"alias": alias, "python": python,
                 "added": time.strftime("%Y-%m-%dT%H:%M:%S")}
        for index, host in enumerate(hosts):
            if host["alias"] == alias:
                hosts[index] = entry
                break
        else:
            hosts.append(entry)
        save(hosts, path)
    return entry


def remove(alias, path=None):
    """Makineyi kayittan cikarir. Kayitli degilse ``False``."""
    with _lock:
        hosts = load(path)
        kept = [h for h in hosts if h["alias"] != alias]
        if len(kept) == len(hosts):
            return False
        save(kept, path)
    return True


def ssh_config_aliases(path=None):
    """``~/.ssh/config`` icindeki somut ``Host`` adlari — formdaki oneri listesi.

    ``*`` / ``?`` / ``!`` iceren desenler atlanir; ``Include`` takip edilmez.
    """
    path = path or ssh_config_path()
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return []
    names = []
    for line in lines:
        parts = line.strip().split()
        if len(parts) < 2 or parts[0].lower() != "host":
            continue
        for name in parts[1:]:
            if name.startswith("#"):
                break
            if any(ch in name for ch in "*?!"):
                continue
            if valid_alias(name) and name not in names:
                names.append(name)
    return names
