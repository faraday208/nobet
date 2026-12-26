"""Claude Code oturumlarini tarar ve tek bir durum tablosu uretir.

Iki kaynagi birlestirir:

  1. ``~/.claude/projects/<proje>/<session>.jsonl`` — gecmis, baslik, son gorev,
     tool dagilimi, token kullanimi. Claude Code bunlari zaten yaziyor.
  2. ``~/.claude/session-events.jsonl`` — anlik durum (izin bekliyor mu, durdu
     mu, kapandi mi). Yalnizca hook'un gordugu bilgi; bkz.
     ``hooks/session-log.ps1``.

Kapanis olayi yazilmadan kapanan oturum icin ``~/.claude/sessions/`` (Claude Code'un
acik oturum listesi) da okunur; bkz. :func:`open_sessions`.

Salt okunur: hicbir oturuma, transcript'e veya ayara dokunmaz.
"""

import collections
import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

#: Bu pencerenin disindaki oturumlar "kapanmis" sayilir ve listelenmez.
DEFAULT_WINDOW_HOURS = 12

#: Arka plan isi bekleyen oturum bu sureden uzun sessizse is kayip sayilir.
# Kapanis kaydi yazilmayan is oturumu sonsuza dek "calisiyor" gostermesin;
# arka plan isi bitince Claude yeniden cagrilir ve transcript'e yazilir, yani
# 6 saat sessizlik buyuk ihtimalle kayip istir.
BACKGROUND_MAX_SECONDS = 6 * 3600

#: Bir arka plan isi bu sureyi asarsa "uzun suruyor" uyarisi verilir (tur basina).
# Olcum (biten 43 is): kabuk en uzun 27,5 dk, alt ajan 3,2 dk, workflow 99,7 dk;
# %95'i 26 dk altinda. Kabuk/alt ajan icin 30 dk normalin uzerinde, workflow icin
# 2 saat. Bu bir ipucudur: takilmis is ile gercekten uzun is ayirt edilemez.
LONG_TASK_SECONDS = {"shell": 30 * 60, "agent": 30 * 60, "workflow": 2 * 3600}

#: Uzun is aciklamasinin ust siniri (karakter).
DESC_LIMIT = 120

#: Transcript'e bu sureden daha yeni yazildiysa oturum aktif calisiyor demektir.
LIVE_SECONDS = 45
# Compact islemi transcript'e satir yazmadan dakikalarca surebilir; PreCompact
# gorulen oturumu bu sure boyunca calisiyor say.
COMPACT_SECONDS = 300

#: Cok buyuk transcript'lerde (onlarca MB olabilir) bastaki satirlar ilgisiz.
TAIL_LINES = 1200

#: Hook gunlugunden okunacak son olay sayisi.
EVENT_TAIL_LINES = 4000


def claude_home():
    """``~/.claude`` yolu. Test icin CLAUDE_HOME ile degistirilebilir."""
    override = os.environ.get("CLAUDE_HOME")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".claude")


def projects_dir():
    return os.path.join(claude_home(), "projects")


def events_path():
    return os.path.join(claude_home(), "session-events.jsonl")


def sessions_dir():
    return os.path.join(claude_home(), "sessions")


def _process_start(pid):
    """Surecin baslangici, Claude Code'un ``procStart`` alaniyla ayni bicimde.

    ``""``: surec yok. ``None``: bilinmiyor (yetki yok ya da platform vermiyor).
    """
    if os.name == "nt":
        # os.kill(pid, 0) Windows'ta yoklamaz, sinyal gonderir.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, wintypes.LPDWORD)
        kernel.GetProcessTimes.argtypes = (
            (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return "" if ctypes.get_last_error() == 87 else None  # 87: boyle surec yok
        try:
            code = wintypes.DWORD()
            if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != 259:
                return ""  # cikmis, ama tanitici tutan var (259: hala calisiyor)
            times = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            return str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
        finally:
            kernel.CloseHandle(handle)
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as fh:
                # Surec adi bosluk ve parantez icerebilir; alanlar son ")" ardindan.
                return fh.read().rsplit(")", 1)[1].split()[19]
        except (FileNotFoundError, ProcessLookupError):
            return ""
        except (OSError, IndexError):
            return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return ""
    except OSError:
        pass
    return None


def _same_domain(domain):
    """Kaydin pid'i bu surecten gorulebilir mi? Konteyner ve WSL'inki gorulemez."""
    if not isinstance(domain, str) or not domain:
        return True
    if not domain.startswith(sys.platform + ":"):
        return False
    if ":pid:[" not in domain:
        return True
    try:
        return domain.endswith(":" + os.readlink("/proc/self/ns/pid"))
    except OSError:
        return False


def _is_running(entry):
    """Kaydin sureci yasiyor mu? Emin olunamazsa ``True``: acik oturum gizlenmesin."""
    if not _same_domain(entry.get("pidDomain")):
        return True
    started = _process_start(entry["pid"])
    if started is None:
        return True
    expected = entry.get("procStart")
    # Farkliysa pid baska bir surece gecmis; asil surec olmus.
    return bool(started) and (not expected or str(expected) == started)


def _busy_since(entry):
    """Oturum calisiyorsa ne zamandan beri (epoch saniye), degilse ``0``."""
    since = entry.get("statusUpdatedAt")
    if entry.get("status") != "busy" or type(since) not in (int, float):
        return 0
    return since / 1000


def open_sessions():
    """Acik terminal oturumlari: ``kimlik -> _busy_since``; bilinemiyorsa ``None``.

    Claude Code acik her oturumu ``sessions/<pid>.json`` dosyasinda tutar: ``/clear``
    kimligi yeniler, duzgun kapanis dosyayi siler, oldurulen surecinki geride kalir
    (2.1.358 ile olculdu). Bicim belgeli degil; klasor yoksa ya da bir kayit
    okunamiyorsa tahmin yurutulmez. ``status`` izin istenince "waiting", cevaptan
    sonra "busy", tur bitince "idle" olur.
    """
    try:
        names = [n for n in os.listdir(sessions_dir()) if n.endswith(".json")]
    except OSError:
        return None
    found = {}
    for name in names:
        try:
            with open(os.path.join(sessions_dir(), name), encoding="utf-8") as fh:
                entry = json.load(fh)
        except FileNotFoundError:
            continue  # listelemeyle okuma arasinda kapandi
        except (OSError, ValueError):
            return None
        if not (isinstance(entry, dict) and isinstance(entry.get("sessionId"), str)
                and type(entry.get("pid")) is int and 0 < entry["pid"] < 2 ** 31):
            return None
        if _is_running(entry):
            found[entry["sessionId"]] = _busy_since(entry)
    return found


def _tail(path, limit):
    """Dosyanin son ``limit`` satiri (``None``: hepsi). Okunamayan dosya bos liste doner.

    ``utf-8-sig``: Windows PowerShell 5.1'in ``Add-Content -Encoding utf8``'i yeni
    dosyanin basina BOM yazar; duz ``utf-8`` ile ilk satir JSON olarak okunamaz.
    """
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return []
    return lines[-limit:] if limit and len(lines) > limit else lines


def read_events(path=None):
    """Hook olaylarini ``session_id -> son olay`` seklinde toplar."""
    path = path or events_path()
    latest = {}
    if not os.path.exists(path):
        return latest
    for line in _tail(path, EVENT_TAIL_LINES):
        try:
            event = json.loads(line)
        except ValueError:
            continue  # eszamanli yazimda bozulan satiri atla
        sid = event.get("sid")
        if sid:
            latest[sid] = event
    return latest


def event_epoch(event):
    """Hook olayinin ani (epoch saniye, tamsayi); okunamazsa ``0``.

    PowerShell 7 haneli kesir yazar; Python 3.9 en cok 6 hane okur.
    """
    stamp = (event or {}).get("ts")
    if not isinstance(stamp, str):
        return 0
    return _epoch(re.sub(r"(\.\d{6})\d+", r"\1", stamp)) or 0


def classify(idle_seconds, event, background=0):
    """Oturumun su anki durumu -> ``(state, aciklama)``.

    Sira onemli: once "beni bekliyor" (aksiyon gerektiren tek durum), sonra
    oturumun kapanip kapanmadigi, sonra canli calisma, sonra durmus/bosta.
    ``background``: baslatilip kapanis kaydi gelmemis arka plan isi sayisi.
    """
    event = event or {}
    name = event.get("event")
    message = event.get("msg") or ""
    bg_running = background > 0 and idle_seconds < BACKGROUND_MAX_SECONDS

    if name == "Notification":
        low = message.lower()
        if "permission" in low or "approve" in low:
            return "permission", "izin bekliyor"
        idle_prompt = "waiting for your input" in low or event.get("ntype") == "idle_prompt"
        if idle_prompt and bg_running:
            # Claude Code tur bitince 60 sn sonra bunu arka plan isi surerken de yollar.
            return "running", "arka planda %d is" % background
        if "waiting for your input" in low:
            return "waiting", "girdi bekliyor"
        return "waiting", message[:60] or "dikkat istiyor"

    if name == "SessionEnd":
        # Canlilik kontrolunden ONCE: kapanan terminalin transcript'i saniyeler
        # once yazilmis olur, yoksa kapali oturum bir sure "calisiyor" gorunur.
        reason = event.get("reason") or ""
        if reason in ("clear", "resume"):
            # Oturum kapanmadi; ayni terminalde gecmisi sifirlayip devam ediyor.
            return "restarted", "yeniden basladi"
        return "closed", "kapandi (%s)" % (reason or "?")

    if name == "PreCompact" and idle_seconds < COMPACT_SECONDS:
        # Compact dakikalarca surebilir ve o sirada transcript'e satir yazilmaz;
        # normal canlilik esigi kullanilirsa calisan oturum "bosta" gorunur.
        return "running", "baglam budaniyor"

    if idle_seconds < LIVE_SECONDS:
        return "running", "calisiyor"

    if bg_running:
        return "running", "arka planda %d is" % background

    if name == "Stop":
        return "done", "isini bitirdi"

    return "idle", "bosta"


# Arka plan isi baslangici (tool_result metni) ve tamamlanma bildirimi bicimleri.
# Arac ciktisinda alintilanan ayni metin (diff, dosya okumasi, grep, teshis
# betigi) yeni is sayilmasin diye:
# * Kabuk isi: mesaj kismi ciktinin arkasina, satir sonu olmadan da eklenebilir
#   (gercek kayitlarda 594. karaktere kadar). Ayirt edici: kimlik hemen ardindan
#   cikti dosyasinin adinda tekrar gecer ("... (ID: x). Output is being written
#   to: ...\tasks\x.output"); gercek kayitlarin hepsinde var, alintilarda yok.
# * Workflow ve alt ajan: Claude Code mesaji satir basinda verir; alintilar onekli.
_BG_SHELL_RE = re.compile(
    r"(?:Command running in background with ID: |moved to the background \(ID: )"
    r"([A-Za-z0-9_-]+)[\s\S]{0,500}?\1\.output")
_BG_WORKFLOW_RE = re.compile(
    r"^[ \t]*Workflow launched in background\. Task ID: ([A-Za-z0-9_-]+)", re.M)
_BG_AGENT_RE = re.compile(
    r"^[ \t]*Async agent launched[^\n]*[\s\S]{0,600}?agentId: ([A-Za-z0-9_-]+)", re.M)
_NOTIFICATION_RE = re.compile(r"<task-notification>.*?</task-notification>", re.S)
_TASK_ID_RE = re.compile(r"<task-id>\s*([^<\s]+)\s*</task-id>")
_STATUS_RE = re.compile(r"<status>\s*([^<\s]+)\s*</status>")


def _flatten_text(value):
    """Kaydin icindeki tum metinleri tek string'e birlestirir."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(_flatten_text(v) for v in value.values())
    if isinstance(value, list):
        return "\n".join(_flatten_text(v) for v in value)
    return ""


def _result_text(value):
    """tool_result icerigi: duz metin ya da ``text`` bloklarinin listesi."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(b.get("text") or "" for b in value
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _tool_results(entry):
    """Kayittaki her tool_result blogu: ``[(tool_use_id, metin), ...]``."""
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return []
    return [(b.get("tool_use_id"), _result_text(b.get("content")))
            for b in content
            if isinstance(b, dict) and b.get("type") == "tool_result"]


_SUMMARY_RE = re.compile(r"^[ 	]*Summary:[ 	]*(.+)$", re.M)


def _background_starts(text):
    """Bir arac cevabinin baslattigi arka plan isleri: ``[(kimlik, tur), ...]``."""
    if "background" not in text and "Async agent" not in text:
        return []  # buyuk ciktilarda kaliplari hic calistirma
    return ([(i, "shell") for i in _BG_SHELL_RE.findall(text)]
            + [(i, "workflow") for i in _BG_WORKFLOW_RE.findall(text)]
            + [(i, "agent") for i in _BG_AGENT_RE.findall(text)])


def _epoch(stamp):
    """ISO zaman damgasi (``...Z`` sonlu) -> epoch saniye; olmazsa ``None``.

    Python 3.9 ``fromisoformat`` "Z" kabul etmez, o yuzden "+00:00" yapilir.
    """
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _clip(text):
    return " ".join(str(text).split())[:DESC_LIMIT]


#: Hareket seridi: tarama penceresi bu kadar esit dilime bolunur.
PULSE_SLOTS = 144

#: Dilimdeki kayit sayisi -> seviye esikleri (0 bos, 4 en yogun).
_PULSE_STEPS = (1, 3, 8, 20)

#: Ayristirilmayan eski satirlardan yalniz mesaj saatini okumak icin.
_STAMP_RE = re.compile(r'"timestamp":\s*"([^"]{10,40})"')
_MESSAGE_RE = re.compile(r'"type":\s*"(?:user|assistant)"')


def _pulse(stamps, start, now):
    """Zaman damgalari -> dilim basina ``0``-``4`` seviye, orn. ``"0012…"``.

    Metin olarak tasinir: uzaktan gelen kayitta tek desenle dogrulanir.
    """
    counts = [0] * PULSE_SLOTS
    width = max(1.0, now - start) / PULSE_SLOTS
    for stamp in stamps:
        at = _epoch(stamp)
        if at is None or at < start or at > now + 60:
            continue
        counts[min(PULSE_SLOTS - 1, int((at - start) / width))] += 1
    return "".join(str(sum(n >= step for step in _PULSE_STEPS)) for n in counts)


def _parse_transcript(path):
    """Bir transcript dosyasindan ilgilendigimiz alanlari toplar."""
    out = {
        "title": None,
        "last_prompt": None,
        "cwd": None,
        "branch": None,
        "mode": None,
        "messages": 0,
        "tools": collections.Counter(),
        "last_tool": None,
        "tokens": 0,
        "background": 0,
        "entrypoint": None,
    }
    # Baslatilip kapanis kaydi (bildirim / TaskStop) gelmemis arka plan isleri.
    # Yeni istem sifirlamaz: kullanici is surerken "ne durumdayiz?" diye sorabilir.
    # kimlik -> {"kind", "started" (epoch|None), "desc"}
    pending = {}
    # tool_use kimligi -> description (arka plan isinin ne oldugunu soylemek icin).
    descriptions = {}
    lines = _tail(path, None)
    stamps = []  # hareket seridi icin mesaj saatleri
    # Kuyruk disinda kalan satirlar ayristirilmaz ama saatleri sayilir; yoksa uzun
    # oturumun seridi basta bos gorunurdu.
    for line in lines[:-TAIL_LINES]:
        found = _STAMP_RE.search(line)
        if found and _MESSAGE_RE.search(line):
            stamps.append(found.group(1))

    for line in lines[-TAIL_LINES:]:
        try:
            entry = json.loads(line)
        except ValueError:
            continue

        if out["entrypoint"] is None:
            ep = entry.get("entrypoint")
            if isinstance(ep, str) and ep:
                out["entrypoint"] = ep[:40]

        kind = entry.get("type")
        if kind in ("user", "assistant"):
            stamps.append(entry.get("timestamp"))
        if kind in ("user", "attachment", "queue-operation"):
            results = _tool_results(entry) if kind == "user" else []
            if results:
                # Arac cevabi: yalniz baslangic mesajina bakilir. Icinde alintilanmis
                # bir bildirim (okunan dosya, log) isi bitmis saydirmaz.
                for use_id, text in results:
                    for task_id, task_kind in _background_starts(text):
                        desc = descriptions.get(use_id)
                        if not desc and task_kind == "workflow":
                            found = _SUMMARY_RE.search(text)
                            desc = found.group(1) if found else ""
                        pending[task_id] = {
                            "kind": task_kind,
                            "started": _epoch(entry.get("timestamp")),
                            "desc": _clip(desc or ""),
                        }
            else:
                text = _flatten_text(entry)
                if "<task-notification>" in text:
                    for block in _NOTIFICATION_RE.findall(text):
                        done = _TASK_ID_RE.search(block)
                        status = _STATUS_RE.search(block)
                        if done and status and status.group(1) != "running":
                            pending.pop(done.group(1), None)
        if kind == "ai-title":
            out["title"] = entry.get("aiTitle")
        elif kind == "last-prompt":
            out["last_prompt"] = entry.get("lastPrompt")
        elif kind == "permission-mode":
            out["mode"] = entry.get("permissionMode")
        elif kind == "assistant":
            out["messages"] += 1
            out["cwd"] = entry.get("cwd") or out["cwd"]
            out["branch"] = entry.get("gitBranch") or out["branch"]

            message = entry.get("message") or {}
            usage = message.get("usage") or {}
            if usage:
                # Context doluluk gostergesi: son istegin tasidigi girdi.
                out["tokens"] = (
                    usage.get("input_tokens", 0)
                    + usage.get("cache_read_input_tokens", 0)
                    + usage.get("cache_creation_input_tokens", 0)
                )

            content = message.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        name = block.get("name")
                        out["tools"][name] += 1
                        out["last_tool"] = name
                        args = block.get("input")
                        args = args if isinstance(args, dict) else {}
                        if isinstance(block.get("id"), str) and isinstance(
                                args.get("description"), str):
                            descriptions[block["id"]] = args["description"]
                        if name == "TaskStop":
                            pending.pop(args.get("task_id") or args.get("shell_id"), None)

    out["background"] = len(pending)
    out["_stamps"] = stamps
    out["_bg"] = [dict(v, id=k) for k, v in pending.items()]
    return out


def origin_of(entrypoint):
    """Oturumun kaynagi: ``sdk`` ile baslayan giris noktasi (Agent SDK,
    ``claude -p``) etkilesime kapali ``"auto"``; gerisi (cli, VS Code,
    masaustu, alan yok) ``"user"``."""
    if isinstance(entrypoint, str) and entrypoint.startswith("sdk"):
        return "auto"
    return "user"


def _count_children(transcript_path):
    """Oturumun yanindaki alt ajan ve workflow transcript'lerini sayar.

    Claude Code bunlari ``<session-id>/subagents/`` altinda tutuyor.
    """
    side = transcript_path[:-6]  # .jsonl uzantisini at
    if not os.path.isdir(side):
        return 0, 0
    subagents = len(glob.glob(os.path.join(side, "subagents", "*.jsonl")))
    workflows = len(glob.glob(os.path.join(side, "subagents", "workflows", "*")))
    return subagents, workflows


#: Panoda gorunecek sira: aksiyon gerektiren once, kapanmis oturum en sonda.
STATE_ORDER = {"permission": 0, "waiting": 1, "running": 2, "restarted": 3,
               "done": 4, "idle": 5, "closed": 6}


def clean_thresholds(value):
    """Uzun is esikleri: bilinen turler ve pozitif tamsayi disindaki her sey varsayilan.

    Uzaktan gelen sozluk da buradan gecer; bozuk girdi taramayi dusurmez.
    """
    value = value if isinstance(value, dict) else {}
    out = {}
    for kind, default in LONG_TASK_SECONDS.items():
        given = value.get(kind)
        ok = type(given) is int and given > 0
        out[kind] = given if ok else default
    return out


def _long_tasks(bg, now, limits=None):
    """Uzun suren isler -> ``bg_long`` alanlari (en yaslisinin ayrintisiyla)."""
    limits = limits or LONG_TASK_SECONDS
    long_ones = []
    for task in bg:
        started = task.get("started")
        limit = limits.get(task.get("kind"))
        if started is None or limit is None:
            continue
        age = int(now - started)
        if age > limit:
            long_ones.append((age, task))
    if not long_ones:
        return {"bg_long": 0, "bg_long_age": 0, "bg_long_desc": None,
                "bg_long_id": None, "bg_long_started": 0}
    age, oldest = max(long_ones, key=lambda x: x[0])
    return {"bg_long": len(long_ones), "bg_long_age": age,
            "bg_long_desc": oldest.get("desc") or "", "bg_long_id": oldest["id"],
            "bg_long_started": int(oldest["started"])}


def scan(window_hours=DEFAULT_WINDOW_HOURS, now=None, long_thresholds=None):
    """Pencere icindeki tum oturumlari tarar, siralanmis kayit listesi doner.

    ``long_thresholds``: ``{"shell", "agent", "workflow"}`` saniye; ``None``
    ``LONG_TASK_SECONDS`` demektir.
    """
    now = now or time.time()
    limits = clean_thresholds(long_thresholds)
    cutoff = now - window_hours * 3600
    events = read_events()
    opened = open_sessions()
    rows = []

    for path in glob.glob(os.path.join(projects_dir(), "*", "*.jsonl")):
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if mtime < cutoff:
            continue

        parsed = _parse_transcript(path)
        if parsed["messages"] == 0:
            continue  # hic konusulmamis oturum kaydi

        sid = os.path.basename(path)[:-6]
        idle_seconds = int(now - mtime)
        subagents, workflows = _count_children(path)
        event = events.get(sid)
        state, label = classify(idle_seconds, event, parsed["background"])
        # SessionEnd her zaman yazilmaz; o zaman son olay ("seni bekliyor") kapanan
        # oturumda takili kalir. Yalniz "cli": otekilerin listeye girdigi dogrulanmadi.
        if (opened is not None and sid not in opened and parsed["entrypoint"] == "cli"
                and state not in ("closed", "restarted")):
            state, label = "closed", "kapandi (kayit yok)"
        # Cevap ya da onay verilince hook olayi olusmaz; tur bitene kadar son olay
        # istek olarak kalir. Istekten sonra "busy" olan oturum cevabini almistir.
        elif (state in ("permission", "waiting") and opened
                and opened.get(sid, 0) > event_epoch(event)):
            state, label = "running", "calisiyor"

        rec = dict(parsed)
        bg = rec.pop("_bg", [])  # uzaga/render'a gitmez
        rec["pulse"] = _pulse(rec.pop("_stamps", []), cutoff, now)
        if rec["background"] and idle_seconds < BACKGROUND_MAX_SECONDS:
            rec.update(_long_tasks(bg, now, limits))
        else:
            rec.update(_long_tasks([], now))
        rec["tools"] = dict(parsed["tools"].most_common(6))
        rec.update(
            sid=sid,
            short=sid[:8],
            path=path,
            project=os.path.basename(os.path.dirname(path)),
            idle_seconds=idle_seconds,
            subagents=subagents,
            workflows=workflows,
            state=state,
            state_label=label,
            origin=origin_of(parsed["entrypoint"]),
            event=(event or {}).get("event"),
            event_at=event_epoch(event),
            written_at=int(mtime),
        )
        rows.append(rec)

    rows.sort(key=lambda r: (STATE_ORDER.get(r["state"], 9), r["idle_seconds"]))
    return rows
