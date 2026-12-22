"""Nobet komut satiri arayuzu.

    python -m src                 panoyu bir kez uret
    python -m src --watch         her 10 saniyede bir yeniden uret
    python -m src --snapshot      yenilenmeyen surum (paylasmak icin)
    python -m src serve           yerel sunucu: pano + "PC ekle" butonu
    python -m src overlay         her zaman ustte duran kucuk pencere
    python -m src setup           programi Windows'a kur (Baslat menusu, acilis)
    python -m src remove          kurulu programi kaldir
    python -m src install         hook'u Claude Code ayarlarina kur
    python -m src uninstall       hook'u kaldir
    python -m src status          kurulum durumunu goster

``install`` / ``uninstall`` / ``status`` komutlari ``--host <takma ad>`` ile
uzak makinede calisir (SSH; uzak makineye repo kurmak gerekmez).

Ciktilar ve ``--help`` panoyla ayni dilde: ``--lang`` > ``NOBET_LANG`` > sistem dili.
"""

import argparse
import codecs
import os
import sys
import time

from . import hosts as registry
from . import i18n
from . import install as installer
from . import remote
from . import render as renderer
from . import scan as scanner
from . import server
from . import settings

#: Panonun varsayilan yazildigi yer.
DEFAULT_OUT = os.path.join(scanner.claude_home(), "session-dash.html")

#: --watch modunda yeniden uretim araligi (saniye). Sayfanin kendi
#: meta-refresh degeriyle ayni olmali, yoksa bayat icerik gosterir.
WATCH_INTERVAL = 10


def utf8_output(streams=None):
    """Konsol disina (pipe, dosya) giden ciktiyi UTF-8'e cevirir.

    Windows'ta yonlendirilen cikti ANSI kod sayfasiyla (cp1252 gibi) yazilir;
    orada Turkce harfler yok ve ``print`` UnicodeEncodeError atar. Gercek konsol
    Python 3.6'dan beri zaten UTF-8, Linux da cogunlukla oyle; onlara dokunulmaz.
    """
    for stream in (sys.stdout, sys.stderr) if streams is None else streams:
        encoding = getattr(stream, "encoding", None)
        if not encoding or not hasattr(stream, "reconfigure"):
            continue  # StringIO gibi bayt yazmayan akislar
        try:
            if codecs.lookup(encoding).name == "utf-8":
                continue
        except LookupError:
            pass
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (ValueError, OSError):
            pass


def argv_lang(argv):
    """``--lang`` degerini argparse'tan once okur; ``--help`` de o dilde ciksin."""
    for index, arg in enumerate(argv):
        if arg == "--":
            break
        value = None
        if arg == "--lang" and index + 1 < len(argv):
            value = argv[index + 1]
        elif arg.startswith("--lang="):
            value = arg[len("--lang="):]
        if value in i18n.LANGS:
            return value
    return None


def write_dashboard(out, snapshot=False, hours=None, fleet=None, lang=None):
    """Panoyu dosyaya yazar. Pencere: ``--hours`` (``hours``) > ayar dosyasi > varsayilan.

    Ayarlar her cagrida okunur; ``--watch`` dosyadaki degisikligi sonraki turda alir.
    """
    values = settings.effective(settings.load(),
                                {} if hours is None else {"hours": hours})
    rows, statuses = (fleet or remote.Fleet()).scan(
        values["hours"], long_thresholds=settings.thresholds(values))
    markup = renderer.render(rows, snapshot=snapshot, window_hours=values["hours"],
                             hosts=statuses, lang=lang or i18n.detect_default(),
                             auto_mode=values["auto_sessions"])
    directory = os.path.dirname(os.path.abspath(out))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(markup)
    return len(rows), statuses


def build_parser(lang=None):
    lang = lang or i18n.detect_default()

    def t(key, **kw):
        return i18n.text(lang, key, **kw)

    parser = argparse.ArgumentParser(prog="nobet", description=t("cli_description"),
                                     add_help=False)
    parser.add_argument("-h", "--help", action="help", help=t("cli_help_help"))
    parser.add_argument("command", nargs="?", default="dash",
                        choices=["dash", "serve", "overlay", "setup", "remove", "install",
                                 "uninstall", "status"],
                        help=t("cli_help_command"))
    parser.add_argument("--out", default=DEFAULT_OUT, help=t("cli_help_out"))
    parser.add_argument("--hours", type=int, default=None, help=t("cli_help_hours"))
    parser.add_argument("--snapshot", action="store_true", help=t("cli_help_snapshot"))
    parser.add_argument("--watch", action="store_true",
                        help=t("cli_help_watch", seconds=WATCH_INTERVAL))
    parser.add_argument("--port", type=int, default=server.DEFAULT_PORT,
                        help=t("cli_help_port"))
    parser.add_argument("--open", action="store_true", help=t("cli_help_open"))
    parser.add_argument("--verbose", action="store_true", help=t("cli_help_verbose"))
    parser.add_argument("--lang", choices=i18n.LANGS, default=None, help=t("cli_help_lang"))
    parser.add_argument("--host", help=t("cli_help_host"))
    return parser


def _fields(pairs):
    """``Etiket : deger`` satirlari; iki nokta ust uste ayni sutunda durur."""
    width = max(len(label) for label, _ in pairs)
    for label, value in pairs:
        print("%s: %s" % (label.ljust(width), value))


def _label(lang, key, host=None):
    label = i18n.text(lang, key)
    return "%s (%s)" % (label, host) if host else label


def print_install(lang, result, host=None):
    pairs = [(_label(lang, "cli_f_installed", host), ", ".join(result["events"]))]
    if result.get("script"):
        pairs.append((i18n.text(lang, "cli_f_script"), result["script"]))
    pairs.append((i18n.text(lang, "cli_f_settings"), result["settings"]))
    if result.get("backup"):
        pairs.append((i18n.text(lang, "cli_f_backup"), result["backup"]))
    _fields(pairs)
    print()
    note = i18n.text(lang, "cli_pickup")
    print(note if host else note + i18n.text(lang, "cli_pickup_local"))


def print_uninstall(lang, result, host=None):
    pairs = [(_label(lang, "cli_f_removed", host), result["removed"])]
    if result.get("backup"):
        pairs.append((i18n.text(lang, "cli_f_backup"), result["backup"]))
    _fields(pairs)


def install_command(host=None):
    """Hook'u kuracak komut; yerelde ``--host`` yok."""
    return "python -m src install" + (" --host %s" % host if host else "")


def _state_text(lang, info, host=None):
    """Kurulum durumu: tamam / kurulu degil / eksik, gerekiyorsa duzeltme komutuyla."""
    installed = info["installed"]
    missing = info.get("missing")
    if missing is None:  # savunma: alan yoksa kurulu olaylardan hesapla
        missing = [e for e in installer.MANAGED_EVENTS if e not in installed]
    if not missing:
        return i18n.text(lang, "cli_state_ok")
    if installed:
        state = i18n.text(lang, "cli_state_partial", events=", ".join(missing))
    else:
        state = i18n.text(lang, "cli_state_none")
    fix = i18n.text(lang, "cli_state_fix", command=install_command(host))
    return "%s · %s" % (state, fix)


def warn_hook_gap(lang, statuses):
    """Hook'u eksik makineler icin stderr'e uyari; bekleyen oturumlar gorunmez."""
    gaps = [s for s in statuses if s.get("ok") and not s.get("hook")]
    if not gaps:
        return
    print(i18n.text(lang, "cli_hook_warn",
                    machines=", ".join(str(s.get("label") or s.get("alias")) for s in gaps)),
          file=sys.stderr)
    for status in gaps:
        alias = status.get("alias")
        print("  " + install_command(None if status.get("local") or alias == registry.LOCAL
                                     else alias), file=sys.stderr)


def print_status(lang, info, host=None):
    pairs = []
    if host:
        pairs.append((i18n.text(lang, "cli_f_machine"),
                      "%s (%s)" % (host, info.get("hostname", "?"))))
    installed = info["installed"]
    log_state = "cli_log_exists" if info["events_exists"] else "cli_log_missing"
    pairs += [
        (i18n.text(lang, "cli_f_settings"), info["settings"]),
        (i18n.text(lang, "cli_f_events"),
         ", ".join(installed) if installed else i18n.text(lang, "cli_none")),
        (i18n.text(lang, "cli_f_log"),
         "%s %s" % (info["events_file"], i18n.text(lang, log_state))),
        (i18n.text(lang, "cli_f_state"), _state_text(lang, info, host)),
    ]
    _fields(pairs)


def remote_command(args, lang):
    """``install`` / ``uninstall`` / ``status`` komutunu uzak makinede calistirir."""
    if not registry.valid_alias(args.host):
        print(i18n.text(lang, "cli_invalid_alias", alias=args.host))
        return 1
    try:
        python = remote.python_for(args.host)
        if args.command == "install":
            print_install(lang, remote.install_hook(args.host, python), args.host)
        elif args.command == "uninstall":
            print_uninstall(lang, remote.uninstall_hook(args.host, python), args.host)
        else:
            print_status(lang, remote.hook_status(args.host, python), args.host)
    except remote.RemoteError as exc:
        print("%s: %s" % (args.host, exc.translate(lang)))
        return 1
    except ValueError as exc:
        print("%s: %s" % (args.host, exc))
        return 1
    return 0


def main(argv=None):
    utf8_output()
    argv = sys.argv[1:] if argv is None else list(argv)
    lang = argv_lang(argv) or i18n.detect_default()
    args = build_parser(lang).parse_args(argv)
    lang = args.lang or lang

    if args.host and args.command in ("install", "uninstall", "status"):
        return remote_command(args, lang)

    if args.command == "serve":
        return server.serve(args.port, args.hours, open_browser=args.open,
                            verbose=args.verbose, lang=lang)

    if args.command == "overlay":
        from . import overlay_window  # tkinter yalniz burada gerekir
        return overlay_window.run(args.hours, port=args.port, lang=lang)

    if args.command in ("setup", "remove"):
        from . import desktop
        return desktop.setup(lang) if args.command == "setup" else desktop.remove_app(lang)

    if args.command == "install":
        print_install(lang, installer.install())
        return 0

    if args.command == "uninstall":
        print_uninstall(lang, installer.uninstall())
        return 0

    if args.command == "status":
        print_status(lang, installer.status())
        return 0

    if args.watch:
        print(i18n.text(lang, "cli_watching"))
        fleet = remote.Fleet()  # erisilemeyen makinenin geri cekilmesi dongu boyunca surer
        warned = False
        try:
            while True:
                count, statuses = write_dashboard(args.out, args.snapshot, args.hours,
                                                  fleet, lang)
                if not warned:  # uyari yalniz ilk taramadan sonra, bir kez
                    warned = True
                    warn_hook_gap(lang, statuses)
                sys.stdout.write("\r%s " % i18n.text(
                    lang, "cli_watch_tick", time=time.strftime("%H:%M:%S"),
                    sessions=i18n.count(lang, count, "sessions")))
                sys.stdout.flush()
                time.sleep(WATCH_INTERVAL)
        except KeyboardInterrupt:
            print("\n" + i18n.text(lang, "cli_stopped"))
        return 0

    count, statuses = write_dashboard(args.out, args.snapshot, args.hours, lang=lang)
    print(i18n.text(lang, "cli_wrote", sessions=i18n.count(lang, count, "sessions"),
                    path=args.out))
    warn_hook_gap(lang, statuses)
    return 0
