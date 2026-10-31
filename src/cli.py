"""Nobet komut satiri arayuzu.

    python -m src                 panoyu bir kez uret
    python -m src --watch         her 10 saniyede bir yeniden uret
    python -m src --snapshot      yenilenmeyen surum (paylasmak icin)
    python -m src serve           yerel sunucu: pano + "PC ekle" butonu
    python -m src install         hook'u Claude Code ayarlarina kur
    python -m src uninstall       hook'u kaldir
    python -m src status          kurulum durumunu goster

``install`` / ``uninstall`` / ``status`` komutlari ``--host <takma ad>`` ile
uzak makinede calisir (SSH; uzak makineye repo kurmak gerekmez).
"""

import argparse
import os
import sys
import time

from . import i18n
from . import install as installer
from . import remote
from . import render as renderer
from . import scan as scanner
from . import server

#: Panonun varsayilan yazildigi yer.
DEFAULT_OUT = os.path.join(scanner.claude_home(), "session-dash.html")

#: --watch modunda yeniden uretim araligi (saniye). Sayfanin kendi
#: meta-refresh degeriyle ayni olmali, yoksa bayat icerik gosterir.
WATCH_INTERVAL = 10


def write_dashboard(out, snapshot=False, hours=scanner.DEFAULT_WINDOW_HOURS,
                    fleet=None, lang=None):
    rows, statuses = (fleet or remote.Fleet()).scan(hours)
    markup = renderer.render(rows, snapshot=snapshot, window_hours=hours,
                             hosts=statuses, lang=lang or i18n.detect_default())
    directory = os.path.dirname(os.path.abspath(out))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(markup)
    return len(rows)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="nobet",
        description="Ayni anda acik Claude Code oturumlarini tek ekranda gosterir.",
    )
    parser.add_argument("command", nargs="?", default="dash",
                        choices=["dash", "serve", "install", "uninstall", "status"],
                        help="varsayilan: dash")
    parser.add_argument("--out", default=DEFAULT_OUT,
                        help="panonun yazilacagi dosya")
    parser.add_argument("--hours", type=int, default=scanner.DEFAULT_WINDOW_HOURS,
                        help="kac saat geriye bakilsin")
    parser.add_argument("--snapshot", action="store_true",
                        help="otomatik yenilemeyi kapat")
    parser.add_argument("--watch", action="store_true",
                        help="%d saniyede bir yeniden uret" % WATCH_INTERVAL)
    parser.add_argument("--port", type=int, default=server.DEFAULT_PORT,
                        help="serve: dinlenecek port (yalnizca 127.0.0.1)")
    parser.add_argument("--open", action="store_true",
                        help="serve: panoyu tarayicida ac")
    parser.add_argument("--verbose", action="store_true",
                        help="serve: her taramanin suresini yaz")
    parser.add_argument("--lang", choices=i18n.LANGS, default=None,
                        help="pano dili (tr veya en); varsayilan: NOBET_LANG ya da "
                             "sistem dili")
    parser.add_argument("--host",
                        help="install/uninstall/status: uzak makinenin SSH takma adi")
    return parser


def remote_command(args):
    """``install`` / ``uninstall`` / ``status`` komutunu uzak makinede calistirir."""
    try:
        python = remote.python_for(args.host)
        if args.command == "install":
            result = remote.install_hook(args.host, python)
            print("Hook kuruldu (%s):" % args.host, ", ".join(result["events"]))
            print("Script      :", result["script"])
            print("Ayar dosyasi:", result["settings"])
            if result.get("backup"):
                print("Yedek       :", result["backup"])
            print()
            print("Acik oturumlar ayarlari baslarken okudu; yeni hook'lar bir sonraki")
            print("oturumdan itibaren calisir.")
        elif args.command == "uninstall":
            result = remote.uninstall_hook(args.host, python)
            print("Kaldirilan girdi (%s):" % args.host, result["removed"])
            if result.get("backup"):
                print("Yedek           :", result["backup"])
        else:
            info = remote.hook_status(args.host, python)
            installed = info["installed"]
            print("Makine       :", "%s (%s)" % (args.host, info.get("hostname", "?")))
            print("Ayar dosyasi :", info["settings"])
            print("Kurulu olaylar:", ", ".join(installed) if installed else "yok")
            print("Olay gunlugu :", info["events_file"],
                  "(var)" if info["events_exists"] else "(henuz yok)")
    except (remote.RemoteError, ValueError) as exc:
        print("%s: %s" % (args.host, exc))
        return 1
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)

    if args.host and args.command in ("install", "uninstall", "status"):
        return remote_command(args)

    lang = args.lang or i18n.detect_default()

    if args.command == "serve":
        return server.serve(args.port, args.hours, open_browser=args.open,
                            verbose=args.verbose, lang=lang)

    if args.command == "install":
        result = installer.install()
        print("Hook kuruldu:", ", ".join(result["events"]))
        print("Ayar dosyasi:", result["settings"])
        if result["backup"]:
            print("Yedek       :", result["backup"])
        print()
        print("Acik oturumlar ayarlari baslarken okudu; yeni hook'lar bir sonraki")
        print("oturumdan itibaren calisir. /hooks menusunu bir kez acmak da yeter.")
        return 0

    if args.command == "uninstall":
        result = installer.uninstall()
        print("Kaldirilan girdi:", result["removed"])
        if result["backup"]:
            print("Yedek           :", result["backup"])
        return 0

    if args.command == "status":
        info = installer.status()
        installed = info["installed"]
        print("Ayar dosyasi :", info["settings"])
        print("Kurulu olaylar:", ", ".join(installed) if installed else "yok")
        print("Olay gunlugu :", info["events_file"],
              "(var)" if info["events_exists"] else "(henuz yok)")
        return 0

    if args.watch:
        print("izleniyor - durdurmak icin Ctrl+C")
        fleet = remote.Fleet()  # erisilemeyen makinenin geri cekilmesi dongu boyunca surer
        try:
            while True:
                count = write_dashboard(args.out, args.snapshot, args.hours, fleet, lang)
                sys.stdout.write("\r%s  %d oturum yazildi " %
                                 (time.strftime("%H:%M:%S"), count))
                sys.stdout.flush()
                time.sleep(WATCH_INTERVAL)
        except KeyboardInterrupt:
            print("\ndurduruldu")
        return 0

    count = write_dashboard(args.out, args.snapshot, args.hours, lang=lang)
    print("%d oturum -> %s" % (count, args.out))
    return 0
