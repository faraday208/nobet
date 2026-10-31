#!/usr/bin/env python3
"""session-log.py - session-log.ps1'in tasinabilir esi.

PowerShell'in olmadigi makinede (devbox gibi Linux kutulari) ayni isi yapar:
Claude Code olayini stdin'den JSON olarak alir ve ``~/.claude/session-events.jsonl``
dosyasina tek satir ekler. Kayit bicimi ps1 ile birebir aynidir; ``scan`` iki
kaynagi ayirt etmez.

Yalnizca standart kutuphane kullanir, cunku uzaktan kurulumda tek dosya olarak
kopyalanir. Async calisir; cikti uretmez ve hicbir hatada oturumu bozmaz.
"""

import datetime
import json
import os
import sys
import time

#: Kayittaki alan -> Claude Code hook girdisindeki alan. Sira ps1 ile ayni.
FIELDS = (
    ("event", "hook_event_name"),
    ("sid", "session_id"),
    ("cwd", "cwd"),
    ("msg", "message"),
    ("ntype", "notification_type"),
    ("src", "source"),
    ("reason", "reason"),  # SessionEnd: clear / resume / exit / logout / other
    ("trigger", "trigger"),  # PreCompact: manual / auto
)


def claude_home():
    """``~/.claude`` yolu. Test icin CLAUDE_HOME ile degistirilebilir."""
    override = os.environ.get("CLAUDE_HOME")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".claude")


def build(payload):
    record = {"ts": datetime.datetime.now().astimezone().isoformat()}
    for key, source in FIELDS:
        record[key] = payload.get(source)
    return record


def append(path, line):
    """Satiri tek ``write`` ile ekler.

    Bes oturum ayni dosyaya yazabilir. ``O_APPEND`` ile tek yazim yerel dosya
    sisteminde satirlari birbirine karistirmaz; Windows'ta paylasim cakismasina
    karsi ps1'deki gibi kisa araliklarla tekrar denenir.
    """
    data = (line + "\n").encode("utf-8")
    for _ in range(5):
        try:
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, data)
            finally:
                os.close(fd)
            return True
        except OSError:
            time.sleep(0.04)
    return False


def main():
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        if not raw.strip():
            return 0
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            return 0
        line = json.dumps(build(payload), ensure_ascii=False, separators=(",", ":"))
        append(os.path.join(claude_home(), "session-events.jsonl"), line)
    except Exception:
        pass  # hook hicbir kosulda oturumu bozmamali
    return 0


if __name__ == "__main__":
    sys.exit(main())
