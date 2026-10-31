"""Pano metinleri ve bicim yardimcilari: Turkce ve Ingilizce.

Yalnizca pano (sunucu, dosya ve snapshot modu) cevrilir; komut satiri ciktilari
Turkce kalir. Marka adi "Nöbet" her iki dilde aynen durur, bu yuzden sozlukte yok.

Tek kaynak ``STRINGS``: ``{"tr": {...}, "en": {...}}``. Iki dilin anahtar kumesi
ayni olmak zorunda (testle denetlenir). Anahtar onekleri:

* ``state_``, ``sum_``, ``tab_``, ``col_``, ``h_`` ... pano govdesi
* ``js_``, ``state_``, ``notify_``, ``confirm_`` — sunucu betigine (``serve.js``)
  ``window.NOBET_TEXT`` olarak gonderilir (:func:`js_texts`)
* ``rerr_`` — uzak makine hata kodlari (``remote`` uretir, ``render`` cevirir)
* ``api_`` — sunucu API hata iletileri
"""

import locale
import os
import time

#: Desteklenen diller; ilki varsayilandir.
LANGS = ("tr", "en")

#: Cevirisi bulunamayan anahtarin dusecegi dil.
DEFAULT = "tr"

STRINGS = {
    "tr": {
        # ---- durumlar ----
        "state_permission": "İzin bekliyor",
        "state_waiting": "Seni bekliyor",
        "state_running": "Çalışıyor",
        "state_restarted": "Yeniden başladı",
        "state_done": "Bitirdi",
        "state_idle": "Boşta",
        "state_closed": "Kapandı",
        "state_unknown": "Bilinmiyor",
        # ---- ozet satiri ----
        "sum_attn": "seni bekliyor",
        "sum_live": "çalışıyor",
        "sum_done": "bitirdi",
        "sum_idle": "boşta",
        "sum_closed": "kapandı",
        "sum_calm": "Seni bekleyen yok",
        "sum_context": "Toplam bağlam",
        # ---- sayilar (tekil: *_one) ----
        "messages": "mesaj",
        "messages_one": "mesaj",
        "subagents": "alt ajan",
        "subagents_one": "alt ajan",
        "workflows": "workflow",
        "workflows_one": "workflow",
        # ---- serit, sekmeler, filtre ----
        "attn_title": "Seni bekleyenler",
        "tab_all": "Tümü",
        "tab_attn": "Bekleyen",
        "tab_live": "Çalışan",
        "tab_done": "Biten",
        "tab_idle": "Boşta",
        "tab_closed": "Kapanan",
        "filter_label": "Duruma göre süz",
        "host_label": "Makine",
        "host_all": "Makine: Tümü",
        "filter_empty": "Bu süzgeçte oturum yok.",
        # ---- tablo ----
        "col_state": "Durum",
        "col_session": "Oturum",
        "col_host": "Makine",
        "col_project": "Proje",
        "col_idle": "Sessiz",
        "col_context": "Bağlam",
        "col_messages": "Mesaj",
        "untitled": "(başlık yok)",
        "unknown": "bilinmiyor",
        "ctx_title": "{tokens} token / {window} pencere",
        "empty_title": "Son {hours} saatte açılmış bir oturum yok.",
        "empty_title_one": "Son {hours} saatte açılmış bir oturum yok.",
        "empty_hint": "Claude Code'da bir oturum açtığında burada görünür.",
        # ---- makineler ----
        "machines_title": "Makineler",
        "h_machine": "Makine",
        "h_conn": "Bağlantı",
        "h_sessions": "Oturum",
        "h_hook": "Hook",
        "h_this": "bu makine",
        "h_connected": "bağlı",
        "h_unreachable": "erişilemedi",
        "h_retry": "{seconds} sn sonra tekrar",
        "h_down": "{name} erişilemedi",
        "h_hook_installed": "kurulu",
        "h_hook_missing": "eksik",
        "h_hook_none": "hook yok",
        "btn_install_hook": "Hook kur",
        "btn_remove": "Kaldır",
        "confirm_install": "Kurulsun mu?",
        "confirm_remove": "Emin misin?",
        # ---- ust bar, alt bilgi ----
        "clock": "{time} · son {hours} saat",
        "clock_one": "{time} · son {hours} saat",
        "add_machine": "+ PC ekle",
        "file_note": "10 sn'de bir yenilenir",
        "snapshot_note": "anlık görüntü · {stamp}",
        "foot_live": ("Kaynak: ~/.claude/projects/*/*.jsonl + session-events.jsonl · "
                      "Bağlam çubuğu 1M pencereye göre · Sayfa 10 saniyede bir yenilenir"),
        "foot_snapshot": "Bu sayfa bir anlık görüntüdür — üretildiği an dondurulmuştur.",
        # ---- PC ekle diyalogu ----
        "add_title": "PC ekle",
        "add_alias": "SSH takma adı",
        "add_help": "~/.ssh/config içindeki adlardan biri",
        "btn_close": "Kapat",
        "btn_test": "Dene",
        "btn_add": "Ekle",
        # ---- bildirim ----
        "notify_enable": "Bildirimleri aç",
        "notify_on": "Bildirimler açık",
        "notify_blocked": "Bildirimler engelli",
        "notify_blocked_title": ("Tarayıcı bu site için bildirimleri engelledi; "
                                 "site ayarlarından açabilirsin."),
        # ---- sunucu betigi ----
        "js_unreachable": "sunucuya ulaşılamadı",
        "js_alias_first": "Önce bir takma ad yaz.",
        "js_failed": "Olmadı: {error}",
        "js_testing": "{name} deneniyor…",
        "js_testing_add": "{name} deneniyor ve ekleniyor…",
        "js_added": "{name} eklendi — {info}",
        "js_describe": ("{hostname} · Python {version} ({python}) · son 12 saatte "
                        "{sessions} · hook {hook}"),
        "js_session_one": "oturum",
        "js_session_other": "oturum",
        "js_hook_yes": "kurulu",
        "js_hook_no": "yok",
        "js_removing": "Kaldırılıyor…",
        "js_removed": "{name} panodan kaldırıldı.",
        "js_installing": "Kuruluyor…",
        "js_hook_done": "{name}: hook kuruldu",
        "js_backup": " · yedek {backup}",
        "js_hook_pickup": " Açık oturumlar onu bir sonraki başlangıçta görür.",
        "js_error": "Hata",
        # ---- uzak makine hata kodlari ----
        "rerr_no_answer": "uzak makineden geçerli cevap gelmedi",
        "rerr_timeout": "zaman aşımı ({seconds} sn)",
        "rerr_ssh_failed": "ssh çalıştırılamadı: {detail}",
        "rerr_connect_failed": "bağlantı kurulamadı",
        "rerr_exit_code": "çıkış kodu {code}",
        "rerr_no_python": "uzak makinede Python bulunamadı ({detail})",
        "rerr_bad_rows": "uzak makineden geçersiz satır listesi",
        # ---- sunucu API hatalari ----
        "api_invalid_alias": "geçersiz takma ad",
        "api_not_registered": "kayıtlı değil",
        "api_forbidden": "yasak",
        "api_not_found": "bulunamadı",
        "api_json_expected": "JSON bekleniyor",
        "api_body_too_large": "gövde çok büyük",
        "api_bad_json": "bozuk JSON",
        "api_invalid_request": "geçersiz istek",
    },
    "en": {
        "state_permission": "Needs permission",
        "state_waiting": "Waiting for you",
        "state_running": "Running",
        "state_restarted": "Restarted",
        "state_done": "Done",
        "state_idle": "Idle",
        "state_closed": "Closed",
        "state_unknown": "Unknown",
        "sum_attn": "waiting for you",
        "sum_live": "running",
        "sum_done": "done",
        "sum_idle": "idle",
        "sum_closed": "closed",
        "sum_calm": "Nobody is waiting for you",
        "sum_context": "Total context",
        "messages": "messages",
        "messages_one": "message",
        "subagents": "subagents",
        "subagents_one": "subagent",
        "workflows": "workflows",
        "workflows_one": "workflow",
        "attn_title": "Needs your attention",
        "tab_all": "All",
        "tab_attn": "Waiting",
        "tab_live": "Running",
        "tab_done": "Done",
        "tab_idle": "Idle",
        "tab_closed": "Closed",
        "filter_label": "Filter by status",
        "host_label": "Machine",
        "host_all": "Machine: All",
        "filter_empty": "No sessions match this filter.",
        "col_state": "Status",
        "col_session": "Session",
        "col_host": "Machine",
        "col_project": "Project",
        "col_idle": "Idle",
        "col_context": "Context",
        "col_messages": "Messages",
        "untitled": "(untitled)",
        "unknown": "unknown",
        "ctx_title": "{tokens} tokens / {window} window",
        "empty_title": "No sessions opened in the last {hours} hours.",
        "empty_title_one": "No sessions opened in the last hour.",
        "empty_hint": "Sessions appear here as soon as you open one in Claude Code.",
        "machines_title": "Machines",
        "h_machine": "Machine",
        "h_conn": "Connection",
        "h_sessions": "Sessions",
        "h_hook": "Hook",
        "h_this": "this machine",
        "h_connected": "connected",
        "h_unreachable": "unreachable",
        "h_retry": "retrying in {seconds} s",
        "h_down": "{name} unreachable",
        "h_hook_installed": "installed",
        "h_hook_missing": "missing",
        "h_hook_none": "no hook",
        "btn_install_hook": "Install hook",
        "btn_remove": "Remove",
        "confirm_install": "Install?",
        "confirm_remove": "Sure?",
        "clock": "{time} · last {hours} hours",
        "clock_one": "{time} · last hour",
        "add_machine": "+ Add machine",
        "file_note": "Refreshes every 10 s",
        "snapshot_note": "snapshot · {stamp}",
        "foot_live": ("Source: ~/.claude/projects/*/*.jsonl + session-events.jsonl · "
                      "Context bar scaled to a 1M window · Refreshes every 10 seconds"),
        "foot_snapshot": "This page is a snapshot, frozen at the moment it was generated.",
        "add_title": "Add machine",
        "add_alias": "SSH alias",
        "add_help": "One of the Host names in ~/.ssh/config",
        "btn_close": "Close",
        "btn_test": "Test",
        "btn_add": "Add",
        "notify_enable": "Enable notifications",
        "notify_on": "Notifications on",
        "notify_blocked": "Notifications blocked",
        "notify_blocked_title": ("The browser blocked notifications for this site; "
                                 "you can allow them in the site settings."),
        "js_unreachable": "Could not reach the server",
        "js_alias_first": "Type an alias first.",
        "js_failed": "Failed: {error}",
        "js_testing": "Testing {name}…",
        "js_testing_add": "Testing and adding {name}…",
        "js_added": "{name} added — {info}",
        "js_describe": ("{hostname} · Python {version} ({python}) · {sessions} in the "
                        "last 12 hours · hook {hook}"),
        "js_session_one": "session",
        "js_session_other": "sessions",
        "js_hook_yes": "installed",
        "js_hook_no": "none",
        "js_removing": "Removing…",
        "js_removed": "{name} removed from the board.",
        "js_installing": "Installing…",
        "js_hook_done": "{name}: hook installed",
        "js_backup": " · backup {backup}",
        "js_hook_pickup": " Open sessions pick it up on their next start.",
        "js_error": "Error",
        "rerr_no_answer": "no valid answer from the remote machine",
        "rerr_timeout": "timed out ({seconds} s)",
        "rerr_ssh_failed": "could not run ssh: {detail}",
        "rerr_connect_failed": "could not connect",
        "rerr_exit_code": "exit code {code}",
        "rerr_no_python": "Python not found on the remote machine ({detail})",
        "rerr_bad_rows": "invalid row list from the remote machine",
        "api_invalid_alias": "invalid alias",
        "api_not_registered": "not registered",
        "api_forbidden": "forbidden",
        "api_not_found": "not found",
        "api_json_expected": "JSON expected",
        "api_body_too_large": "body too large",
        "api_bad_json": "malformed JSON",
        "api_invalid_request": "invalid request",
    },
}

#: Sunucu betigine gonderilen anahtar onekleri.
_JS_PREFIXES = ("js_", "state_", "notify_", "confirm_")


def normalize(value):
    """Dil kodunu ``"tr"``/``"en"`` yapar; bos ya da desteklenmeyen ise ``None``.

    ``"en-US"``, ``"EN"``, ``"tr_TR"`` kabul edilir.
    """
    if not isinstance(value, str):
        return None
    primary = value.strip().lower().replace("_", "-").split("-", 1)[0]
    return primary if primary in LANGS else None


def from_accept_language(header):
    """``Accept-Language`` basligindan en tercih edilen desteklenen dili secer.

    ``q`` degerine gore siralar (esitlikte basliktaki sira); ``q=0`` ve
    desteklenmeyen diller atlanir. Hicbiri uymazsa ``None``.
    """
    if not isinstance(header, str):
        return None
    ranked = []
    for index, part in enumerate(header.split(",")):
        pieces = part.strip().split(";")
        tag = pieces[0].strip()
        if not tag:
            continue
        quality = 1.0
        for param in pieces[1:]:
            name, _, val = param.strip().partition("=")
            if name.strip().lower() == "q":
                try:
                    quality = float(val)
                except ValueError:
                    quality = 0.0
        if quality > 0:
            ranked.append((-quality, index, tag))
    for _neg, _index, tag in sorted(ranked):
        lang = normalize(tag)
        if lang:
            return lang
    return None


def detect_default(environ=None):
    """Ortamdan varsayilan dili bulur.

    Sira: ``NOBET_LANG`` > ``LC_ALL`` > ``LC_MESSAGES`` > ``LANG`` (ilk dolu
    olan), sonra ``locale.getlocale()``. ``tr`` ya da ``turkish`` ile
    baslayan deger Turkce, gerisi Ingilizce sayilir.
    """
    env = os.environ if environ is None else environ
    value = ""
    for name in ("NOBET_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        candidate = (env.get(name) or "").strip()
        if candidate:
            value = candidate
            break
    if not value:
        try:
            value = locale.getlocale()[0] or ""
        except (ValueError, TypeError):
            value = ""
    return "tr" if value.lower().startswith(("tr", "turkish")) else "en"


def _table(lang):
    return STRINGS[lang if lang in STRINGS else DEFAULT]


def text(lang, key, **kw):
    """``key`` metnini dilde dondurur; ``kw`` ``str.format`` parametreleridir.

    Anahtar o dilde yoksa Turkceye, orada da yoksa anahtarin kendisine duser.
    """
    value = _table(lang).get(key)
    if value is None:
        value = STRINGS[DEFAULT].get(key, key)
    return value.format(**kw) if kw else value


def noun(lang, n, key):
    """Sayisiz isim: ``noun("en", 1, "messages")`` -> ``"message"``."""
    if n == 1:
        one = _table(lang).get(key + "_one")
        if one is not None:
            return one
    return text(lang, key)


def count(lang, n, key):
    """Sayili isim: ``"1 message"`` / ``"3 messages"``; Turkcede cogul eki yok."""
    return "%d %s" % (n, noun(lang, n, key))


def js_texts(lang):
    """Sunucu betiginin (``window.NOBET_TEXT``) ihtiyac duydugu metinler."""
    table = dict(STRINGS[DEFAULT])
    table.update(_table(lang))
    return {k: v for k, v in table.items() if k.startswith(_JS_PREFIXES)}


def age(seconds, lang="tr"):
    """Sessizlik suresi: TR ``4 sn``/``3 dk``/``1 sa 06 dk``, EN ``4 s``/``3 min``/``1 h 06 min``."""
    s, m, h = (("s", "min", "h") if lang == "en" else ("sn", "dk", "sa"))
    if seconds < 60:
        return "%d %s" % (seconds, s)
    if seconds < 3600:
        return "%d %s" % (seconds // 60, m)
    hours, minutes = divmod(seconds // 60, 60)
    if minutes:
        return "%d %s %02d %s" % (hours, h, minutes, m)
    return "%d %s" % (hours, h)


def percent(n, lang="tr"):
    """Yuzde: TR ``%41``, EN ``41%``."""
    return "%d%%" % n if lang == "en" else "%%%d" % n


def ms(value, lang="tr"):
    """Baglanti suresi: ``320 ms``; saniye ustu TR ``1,7 sn``, EN ``1.7 s``."""
    if value is None:
        return ""
    if value < 1000:
        return "%d ms" % value
    seconds = "%.1f" % (value / 1000)
    if lang == "en":
        return seconds + " s"
    return seconds.replace(".", ",") + " sn"


def date(stamp, lang="tr"):
    """Tarih: TR ``01.11.2026``, EN ``2026-11-01`` (``time.struct_time`` alir)."""
    return time.strftime("%Y-%m-%d" if lang == "en" else "%d.%m.%Y", stamp)
