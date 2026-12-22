"""Arayuz metinleri ve bicim yardimcilari: Turkce ve Ingilizce.

Pano (sunucu, dosya ve snapshot modu), komut satiri ciktilari ve sunucu gunlugu
cevrilir. Marka adi "Nöbet" her iki dilde aynen durur; ayri bir anahtari yok.

Tek kaynak ``STRINGS``: ``{"tr": {...}, "en": {...}}``. Iki dilin anahtar kumesi
ayni olmak zorunda (testle denetlenir). Anahtar onekleri:

* ``state_``, ``sum_``, ``tab_``, ``col_``, ``h_`` ... pano govdesi
* ``js_``, ``state_``, ``notify_``, ``confirm_`` — sunucu betiklerine (``common.js``, ``board.js``)
  ``window.NOBET_TEXT`` olarak gonderilir (:func:`js_texts`)
* ``rerr_`` — uzak makine hata kodlari (``remote`` uretir, ``render`` cevirir)
* ``api_`` — sunucu API hata iletileri
* ``set_`` — ayarlar sayfasi
* ``ov_`` — masaustu penceresi (``overlay``)
* ``cli_`` — komut satiri ciktilari ve ``--help``; ``log_`` — sunucu gunlugu (stderr)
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
        "sum_calm": "Seni bekleyen yok",
        "sum_blind": "Bekleyen görünmüyor (hook eksik)",
        "sum_head": "{count} oturum seni bekliyor",
        "sum_head_one": "{count} oturum seni bekliyor",
        "sum_longest": "En uzun bekleyen",
        "notice_title": "Hook eksik: bekleyen oturumlar görünmeyebilir",
        "notice_body": "Hook olmadan pano “izin bekliyor”, “seni bekliyor”, “bitirdi” ve “kapandı” durumlarını göremez; yalnız “çalışıyor” ve “boşta” der. Açık oturumlar da hook'u genellikle hemen algılar; algılamazsa bir sonraki açılışta ya da /hooks menüsü açılınca devreye girer.",
        "notice_none": "kurulu değil",
        "notice_partial": "eksik: {events}",
        "notice_partial_hint": "Nöbet güncellendi, yeniden kurulmalı",
        "notice_cmd": "Kurmak için",
        "sum_context": "Toplam bağlam",
        # ---- sayilar (tekil: *_one) ----
        "messages": "mesaj",
        "messages_one": "mesaj",
        "subagents": "alt ajan",
        "subagents_one": "alt ajan",
        "workflows": "workflow",
        "workflows_one": "workflow",
        "bg_tasks": "arka plan işi",
        "bg_tasks_one": "arka plan işi",
        "bg_long": "{count} iş uzun sürüyor · {age}",
        "bg_long_title": "{desc} · {id} · başlangıç {time}",
        "long_note": "{title}: arka plan işi {age} sürüyor",
        # ---- serit, sekmeler, filtre ----
        "tab_all": "Tümü",
        "tab_attn": "Bekleyen",
        "tab_live": "Çalışan",
        "tab_done": "Biten",
        "tab_idle": "Boşta",
        "tab_closed": "Kapanan",
        "filter_label": "Duruma göre süz",
        "views_title": "Oturumlar",
        "host_label": "Makineye göre süz",
        "host_all": "Tüm makineler",
        "machines_manage": "Yönet",
        "rail_hook_none": "hook yok",
        "rail_hook_partial": "hook eksik",
        "axis_now": "şimdi",
        "filter_empty": "Bu süzgeçte oturum yok.",
        # ---- tablo ----
        "col_state": "Durum",
        "col_session": "Oturum",
        "col_project": "Proje",
        "col_activity": "Etkinlik",
        "col_idle": "Sessiz",
        "col_context": "Bağlam",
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
        "h_sessions_auto": "+{count} otomatik",
        "auto_title": "Otomatik oturumlar",
        "auto_hint": "Agent SDK ya da claude -p ile açılan, etkileşime kapalı oturumlar",
        "h_hook": "Hook",
        "h_this": "bu makine",
        "h_connected": "bağlı",
        "h_unreachable": "erişilemedi",
        "h_retry": "{seconds} sn sonra tekrar",
        "h_down": "{name} erişilemedi",
        "h_hook_installed": "kurulu",
        "h_hook_missing": "eksik",
        "h_hook_none": "yok",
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
        "js_stale": "Sunucu yanıt vermiyor. Gördüğün bilgi {time} itibarıyla; yeniden deneniyor.",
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
        "js_hook_pickup": " Açık oturumlar da genellikle hemen algılar.",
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
        "api_invalid_settings": "geçersiz ayar",
        # ---- ayarlar sayfasi ----
        "set_title": "Ayarlar",
        "nav_label": "Ana menü",
        "nav_board": "Pano",
        "nav_settings": "Ayarlar",
        "set_view": "Görünüm",
        "set_auto_label": "Otomatik oturumlar",
        "set_auto_help": "Agent SDK ya da claude -p ile açılan, etkileşime kapalı oturumlar; örneğin commit sonrası güvenlik incelemeleri.",
        "set_auto_section": "Ayrı bölüm",
        "set_auto_main": "Ana listede",
        "set_auto_hidden": "Gizli",
        "set_auto_section_desc": "Tablonun altında kapalı bir bölümde durur; sayılara ve bildirimlere girmez.",
        "set_auto_main_desc": "Senin oturumlarınla birlikte listelenir ve sayılır.",
        "set_auto_hidden_desc": "Hiçbir yerde görünmez.",
        "set_alerts": "Uyarılar",
        "set_long_label": "Uzun süren arka plan işi",
        "set_long_help": "Bu süreyi aşan iş satırında ve üstte uyarı olarak görünür. Nöbet takılmış işi gerçekten uzun süren işten ayıramaz; uyarı bir ipucudur.",
        "set_long_shell": "Kabuk ve alt ajan",
        "set_long_workflow": "Workflow",
        "set_unit_min": "dk",
        "set_unit_hours": "saat",
        "set_notify": "Bildirimler",
        "set_notify_label": "Bildirim gönderen durumlar",
        "set_notify_help": "Masaüstü bildirimini açıp kapatmak panodaki Bildirimler düğmesinden.",
        "set_scan": "Tarama",
        "set_hours_label": "Tarama penceresi",
        "set_hours_help": "Son kaç saatte açılan oturumlar listelensin.",
        "set_startup": "Başlangıç",
        "set_startup_label": "Windows açılışında başlat",
        "set_startup_help": "Masaüstü penceresi açılır, pano arka planda hazır bekler; tarayıcı kendiliğinden açılmaz.",
        "set_locked": "Komut satırından {flag} ile verildi; burada değiştirmek için sunucuyu bu bayrak olmadan başlat.",
        "set_machines_note": "Bu bölümdeki işlemler hemen uygulanır; Kaydet'e bağlı değildir.",
        "set_defaults": "Varsayılana dön",
        "set_unsaved": "Kaydedilmemiş değişiklikler",
        "set_invalid": "Hatalı alanı düzelt",
        "set_notify_unsupported": "Bu tarayıcı masaüstü bildirimini desteklemiyor; seçim yine kaydedilir.",
        "set_discard": "Vazgeç",
        "set_save": "Kaydet",
        "set_saving": "Kaydediliyor…",
        "set_saved": "Kaydedildi",
        "set_save_failed": "Kaydedilemedi: {error}",
        "set_err_range": "{min} ile {max} arasında bir tam sayı gir.",
        "set_err_choice": "Geçersiz seçim.",
        "set_err_type": "Geçersiz değer.",
        # ---- komut satiri ----
        "sessions": "oturum",
        "sessions_one": "oturum",
        "cli_description": "Aynı anda açık Claude Code oturumlarını tek ekranda gösterir.",
        "cli_help_help": "bu yardımı göster ve çık",
        # ---- masaustu penceresi ----
        "ov_permission": "izin bekliyor",
        "ov_waiting": "seni bekliyor",
        "ov_running": "çalışıyor",
        "ov_done": "bitirdi",
        "ov_calm": "Açık oturum yok",
        "ov_loading": "Taranıyor…",
        "ov_error": "Tarama hatası: {error}",
        "ov_more": "+{count} oturum daha",
        "ov_open": "Panoyu aç",
        "ov_quit": "Pencereyi kapat",
        "ov_quit_app": "Nöbet'i kapat",
        "cli_ov_running": "Pencere zaten açık.",
        "cli_ov_no_display": "Pencere açılamadı: {error}",
        "cli_app_windows": "Kurulum yalnızca Windows'ta çalışır.",
        "cli_app_store_python": ("Microsoft Store'dan kurulan Python ile kurulum yapılamıyor. "
                                 "python.org'daki sürümü kurup yeniden dene."),
        "cli_app_installed": "Nöbet kuruldu: {path}",
        "cli_app_startup_on": "Windows açılışında kendiliğinden başlar (Ayarlar'dan kapatılır).",
        "cli_app_startup_off": "Windows açılışında başlamaz (Ayarlar'dan açılır).",
        "cli_app_missing": "Nöbet kurulu değil.",
        "cli_app_confirm": "Nöbet kaldırılsın mı? Ayarların ve oturum kayıtların silinmez.",
        "cli_app_removed": "Nöbet kaldırıldı. Ayarların duruyor.",
        "cli_help_command": ("varsayılan: dash; overlay: her zaman üstte duran küçük pencere; "
                             "setup/remove: programı Windows'a kur / kaldır; "
                             "install/uninstall: hook"),
        "cli_help_out": "panonun yazılacağı dosya",
        "cli_help_hours": "kaç saat geriye bakılsın",
        "cli_help_snapshot": "otomatik yenilemeyi kapat",
        "cli_help_watch": "{seconds} saniyede bir yeniden üret",
        "cli_help_port": "serve: dinlenecek port (yalnızca 127.0.0.1)",
        "cli_help_open": "serve: panoyu tarayıcıda aç",
        "cli_help_verbose": "serve: her taramanın süresini yaz",
        "cli_help_lang": ("arayüz dili, pano ve komut çıktıları için (tr ya da en); "
                          "varsayılan: NOBET_LANG ya da sistem dili"),
        "cli_help_host": "install/uninstall/status: uzak makinenin SSH takma adı",
        "cli_f_installed": "Hook kuruldu",
        "cli_f_script": "Script",
        "cli_f_settings": "Ayar dosyası",
        "cli_f_backup": "Yedek",
        "cli_f_removed": "Kaldırılan girdi",
        "cli_f_machine": "Makine",
        "cli_f_events": "Kurulu olaylar",
        "cli_f_log": "Olay günlüğü",
        "cli_f_state": "Durum",
        "cli_state_ok": "tamam",
        "cli_state_none": "kurulu değil",
        "cli_state_partial": "eksik ({events})",
        "cli_state_fix": "kurmak için: {command}",
        "cli_hook_warn": ("Uyarı: {machines} için hook eksik; bekleyen oturumlar "
                          "panoda görünmeyebilir."),
        "cli_none": "yok",
        "cli_log_exists": "(var)",
        "cli_log_missing": "(henüz yok)",
        "cli_pickup": ("Açık oturumlar da yeni hook'ları genellikle hemen algılar; algılamazsa\n"
                       "bir sonraki açılışta devreye girer."),
        "cli_pickup_local": " /hooks menüsünü bir kez açmak da yeter.",
        "cli_invalid_alias": "geçersiz takma ad: {alias}",
        "cli_watching": "izleniyor; durdurmak için Ctrl+C",
        "cli_watch_tick": "{time}  {sessions} yazıldı",
        "cli_wrote": "{sessions} -> {path}",
        "cli_stopped": "durduruldu",
        "cli_port_busy": ("Port {port} açılamadı ({error}). Nöbet zaten çalışıyor olabilir; "
                          "başka port için --port kullan."),
        "cli_serving": "Nöbet: {url}  (ilk tarama {ms} ms, durdurmak için Ctrl+C)",
        # ---- sunucu gunlugu (stderr) ----
        "log_scan": "tarama {ms} ms",
        "log_scan_error": "tarama hatası: {error}",
        "log_added": "eklendi: {alias} ({python})",
        "log_removed": "kaldırıldı: {alias}",
        "log_settings": "ayarlar kaydedildi",
        "log_hook": "hook kuruldu: {alias} (yedek: {backup})",
        "log_page_error": "sayfa hatası: {error}",
        "log_request_error": "istek hatası: {error}",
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
        "sum_calm": "Nobody is waiting for you",
        "sum_blind": "Can't see waiting sessions (hook missing)",
        "sum_head": "{count} sessions are waiting for you",
        "sum_head_one": "{count} session is waiting for you",
        "sum_longest": "Longest wait",
        "notice_title": "Hook missing: waiting sessions may not show",
        "notice_body": "Without the hook the board can't tell “needs permission”, “waiting for you”, “done” or “closed”; it only sees “running” and “idle”. Open sessions usually pick the hook up right away; if not, it takes effect on their next start or once the /hooks menu is opened.",
        "notice_none": "not installed",
        "notice_partial": "incomplete: {events}",
        "notice_partial_hint": "Nöbet was updated; reinstall it",
        "notice_cmd": "To install",
        "sum_context": "Total context",
        "messages": "messages",
        "messages_one": "message",
        "subagents": "subagents",
        "subagents_one": "subagent",
        "workflows": "workflows",
        "workflows_one": "workflow",
        "bg_tasks": "background tasks",
        "bg_tasks_one": "background task",
        "bg_long": "{count} long-running · {age}",
        "bg_long_title": "{desc} · {id} · started {time}",
        "long_note": "{title}: background task running for {age}",
        "tab_all": "All",
        "tab_attn": "Waiting",
        "tab_live": "Running",
        "tab_done": "Done",
        "tab_idle": "Idle",
        "tab_closed": "Closed",
        "filter_label": "Filter by status",
        "views_title": "Sessions",
        "host_label": "Filter by machine",
        "host_all": "All machines",
        "machines_manage": "Manage",
        "rail_hook_none": "no hook",
        "rail_hook_partial": "hook incomplete",
        "axis_now": "now",
        "filter_empty": "No sessions match this filter.",
        "col_state": "Status",
        "col_session": "Session",
        "col_project": "Project",
        "col_activity": "Activity",
        "col_idle": "Idle",
        "col_context": "Context",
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
        "h_sessions_auto": "+{count} automated",
        "auto_title": "Automated sessions",
        "auto_hint": "Opened by the Agent SDK or claude -p; you can't interact with them",
        "h_hook": "Hook",
        "h_this": "this machine",
        "h_connected": "connected",
        "h_unreachable": "unreachable",
        "h_retry": "retrying in {seconds} s",
        "h_down": "{name} unreachable",
        "h_hook_installed": "installed",
        "h_hook_missing": "missing",
        "h_hook_none": "none",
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
        "js_stale": "The server is not responding. What you see is from {time}; retrying.",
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
        "js_hook_pickup": " Open sessions usually pick it up right away.",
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
        "api_invalid_settings": "invalid settings",
        "set_title": "Settings",
        "nav_label": "Main menu",
        "nav_board": "Board",
        "nav_settings": "Settings",
        "set_view": "Display",
        "set_auto_label": "Automated sessions",
        "set_auto_help": "Sessions opened by the Agent SDK or claude -p that you can't interact with, such as post-commit security reviews.",
        "set_auto_section": "Separate section",
        "set_auto_main": "In the main list",
        "set_auto_hidden": "Hidden",
        "set_auto_section_desc": "Kept in a collapsed section below the table; not counted and never notified.",
        "set_auto_main_desc": "Listed and counted together with your own sessions.",
        "set_auto_hidden_desc": "Not shown anywhere.",
        "set_alerts": "Alerts",
        "set_long_label": "Long-running background task",
        "set_long_help": "A task running longer than this is flagged on its row and at the top. Nöbet can't tell a stuck task from a genuinely long one; the flag is a hint.",
        "set_long_shell": "Shell and subagent",
        "set_long_workflow": "Workflow",
        "set_unit_min": "min",
        "set_unit_hours": "hours",
        "set_notify": "Notifications",
        "set_notify_label": "States that send a notification",
        "set_notify_help": "Turn desktop notifications on or off with the Notifications button on the board.",
        "set_scan": "Scanning",
        "set_hours_label": "Scan window",
        "set_hours_help": "How far back to list sessions.",
        "set_startup": "Startup",
        "set_startup_label": "Start when Windows starts",
        "set_startup_help": "The desktop window opens and the board waits in the background; the browser doesn't open by itself.",
        "set_locked": "Set on the command line with {flag}; restart the server without it to change this here.",
        "set_machines_note": "Actions here apply immediately; they don't wait for Save.",
        "set_defaults": "Restore defaults",
        "set_unsaved": "Unsaved changes",
        "set_invalid": "Fix the invalid field",
        "set_notify_unsupported": "This browser doesn't support desktop notifications; your choice is still saved.",
        "set_discard": "Discard",
        "set_save": "Save",
        "set_saving": "Saving…",
        "set_saved": "Saved",
        "set_save_failed": "Couldn't save: {error}",
        "set_err_range": "Enter a whole number from {min} to {max}.",
        "set_err_choice": "Invalid choice.",
        "set_err_type": "Invalid value.",
        "sessions": "sessions",
        "sessions_one": "session",
        "cli_description": "Shows every open Claude Code session on one screen.",
        "cli_help_help": "show this help message and exit",
        # ---- masaustu penceresi ----
        "ov_permission": "needs permission",
        "ov_waiting": "waiting for you",
        "ov_running": "working",
        "ov_done": "done",
        "ov_calm": "No open sessions",
        "ov_loading": "Scanning…",
        "ov_error": "Scan error: {error}",
        "ov_more": "+{count} more sessions",
        "ov_open": "Open the board",
        "ov_quit": "Close window",
        "ov_quit_app": "Quit Nöbet",
        "cli_ov_running": "The window is already open.",
        "cli_ov_no_display": "Could not open the window: {error}",
        "cli_app_windows": "Setup only works on Windows.",
        "cli_app_store_python": ("Setup doesn't work with Python from the Microsoft Store. "
                                 "Install Python from python.org and try again."),
        "cli_app_installed": "Nöbet installed: {path}",
        "cli_app_startup_on": "Starts when Windows starts (turn it off in Settings).",
        "cli_app_startup_off": "Does not start with Windows (turn it on in Settings).",
        "cli_app_missing": "Nöbet is not installed.",
        "cli_app_confirm": "Remove Nöbet? Your settings and session logs are kept.",
        "cli_app_removed": "Nöbet was removed. Your settings are still there.",
        "cli_help_command": ("default: dash; overlay: small always-on-top window; "
                             "setup/remove: install or remove the Windows program; "
                             "install/uninstall: the hook"),
        "cli_help_out": "file to write the board to",
        "cli_help_hours": "how many hours back to look",
        "cli_help_snapshot": "turn off auto-refresh",
        "cli_help_watch": "regenerate every {seconds} seconds",
        "cli_help_port": "serve: port to listen on (127.0.0.1 only)",
        "cli_help_open": "serve: open the board in the browser",
        "cli_help_verbose": "serve: log how long each scan takes",
        "cli_help_lang": ("interface language for the board and command output (tr or en); "
                          "default: NOBET_LANG or the system language"),
        "cli_help_host": "install/uninstall/status: SSH alias of the remote machine",
        "cli_f_installed": "Hook installed",
        "cli_f_script": "Script",
        "cli_f_settings": "Settings file",
        "cli_f_backup": "Backup",
        "cli_f_removed": "Entries removed",
        "cli_f_machine": "Machine",
        "cli_f_events": "Installed events",
        "cli_f_log": "Event log",
        "cli_f_state": "Status",
        "cli_state_ok": "complete",
        "cli_state_none": "not installed",
        "cli_state_partial": "incomplete ({events})",
        "cli_state_fix": "to install: {command}",
        "cli_hook_warn": ("Warning: hook missing on {machines}; waiting sessions "
                          "may not show on the board."),
        "cli_none": "none",
        "cli_log_exists": "(exists)",
        "cli_log_missing": "(not created yet)",
        "cli_pickup": ("Open sessions usually pick up the new hooks right away; if not, they\n"
                       "take effect on the next start."),
        "cli_pickup_local": " Opening the /hooks menu once also works.",
        "cli_invalid_alias": "invalid alias: {alias}",
        "cli_watching": "watching; press Ctrl+C to stop",
        "cli_watch_tick": "{time}  wrote {sessions}",
        "cli_wrote": "{sessions} -> {path}",
        "cli_stopped": "stopped",
        "cli_port_busy": ("Could not open port {port} ({error}). Nöbet may already be "
                          "running; use --port to pick another port."),
        "cli_serving": "Nöbet: {url}  (first scan {ms} ms, press Ctrl+C to stop)",
        "log_scan": "scan {ms} ms",
        "log_scan_error": "scan error: {error}",
        "log_added": "added: {alias} ({python})",
        "log_removed": "removed: {alias}",
        "log_settings": "settings saved",
        "log_hook": "hook installed: {alias} (backup: {backup})",
        "log_page_error": "page error: {error}",
        "log_request_error": "request error: {error}",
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
