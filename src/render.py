"""Tarama sonucunu HTML panosuna cevirir.

Pano taranmak icin var, okunmak icin degil: once ozet, sonra detay. Durum hem
renkle hem sozle kodlanir — renk tek basina daltonizmde kaybolur.

Sablonlar ``templates/`` altinda ayri dosyalarda durur; boylece CSS'i duzenlemek
icin Python'a dokunmak gerekmez.
"""

import html
import json
import os
import re
import time
from urllib.parse import quote

from . import i18n
from . import install
from . import scan
from . import settings as prefs

#: Baglam cubuklarini olceklendirmek icin varsayilan context penceresi.
CONTEXT_WINDOW = 1_000_000

#: Baglam bu yuzdeyi gecince cubuk uyari rengine doner (budama yaklasiyor).
CONTEXT_HIGH = 80

#: Kayittaki ``state`` -> (Turkce etiket, grup, ton). Gorunen etiket dile gore
#: ``i18n``'den gelir (``state_<durum>``); buradaki Turkce etiket tek kaynaktan
#: turetilir. Turkce buyuk harfle sabit yazilir: ``str.capitalize()`` "izin"i
#: "Izin" yapar.
_STATE_ROLE = {
    "permission": ("attn", "perm"),
    "waiting": ("attn", "wait"),
    "running": ("live", "live"),
    "restarted": ("live", "live"),
    "done": ("done", "done"),
    "idle": ("idle", "idle"),
    # Kapanmis oturum dikkat cekmemeli: paletin en soluk tonu.
    "closed": ("closed", "closed"),
}
STATE_META = {state: (i18n.STRINGS["tr"]["state_" + state], group, tone)
              for state, (group, tone) in _STATE_ROLE.items()}
_UNKNOWN_META = (i18n.STRINGS["tr"]["state_unknown"], "idle", "idle")

#: Ozet satiri ve filtre sekmeleri icin grup sirasi.
GROUPS = ("attn", "live", "done", "idle", "closed")

#: Filtre sekmeleri (sirayla); etiket ``tab_<anahtar>``.
_TAB_KEYS = ("all", "attn", "live", "done", "idle", "closed")

_LOGO_PATH = ('<path d="M7.5 17V7l9 10V7" fill="none" stroke="%s" stroke-width="2.4" '
              'stroke-linecap="round" stroke-linejoin="round"/>')
_LOGO_RECT = '<rect width="24" height="24" rx="7" fill="%s"/>'

#: Satir ici logo (yalnizca isaret; yazi markasi sablonda). Renkler temadan gelir.
LOGO_SVG = ('<svg class="logo-mark" width="26" height="26" viewBox="0 0 24 24" '
            'aria-hidden="true">%s%s</svg>'
            % (_LOGO_RECT % "var(--primary)", _LOGO_PATH % "var(--on-primary)"))


def favicon_href(attention):
    """Logo isaretinin SVG data URI'si; bekleyen varsa isaretin tamami amber yanar."""
    tile, ink = ("#F59E0B", "#1D1400") if attention else ("#26344B", "#FFFFFF")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">%s%s</svg>'
           % (_LOGO_RECT % tile, _LOGO_PATH % ink))
    return "data:image/svg+xml," + quote(svg)


_TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
_cache = {}


def load_template(name):
    """Sablonu diskten okur ve sureç boyunca onbellekte tutar."""
    if name not in _cache:
        path = os.path.join(_TEMPLATE_DIR, name)
        with open(path, encoding="utf-8") as fh:
            _cache[name] = fh.read()
    return _cache[name]


_FIELD_RE = re.compile(r"\{\{([A-Z_]+)\}\}")


def fill(template, values):
    """``{{ANAHTAR}}`` alanlarini tek geciste doldurur.

    Degerlerin icindeki ``{{...}}`` metni tekrar islenmez (kullanici metni
    sablon alani gibi davranmasin); values'ta olmayan alan oldugu gibi kalir.
    """
    def sub(match):
        key = match.group(1)
        if key in values:
            return str(values[key])
        return match.group(0)

    return _FIELD_RE.sub(sub, template)


def format_age(seconds, lang="tr"):
    """Sessizlik suresi (``i18n.age``)."""
    return i18n.age(seconds, lang)


def format_tokens(count, lang="tr"):
    """``840`` / ``250K`` / ``2,4M`` (EN ``2.4M``)."""
    if count >= 1_000_000:
        text = ("%.1f" % (count / 1_000_000)).replace(".0", "")
        return (text if lang == "en" else text.replace(".", ",")) + "M"
    if count >= 1000:
        return "%dK" % round(count / 1000)
    return str(count)


def format_ms(ms, lang="tr"):
    """Baglanti suresi: ``320 ms`` / ``1,7 sn`` (EN ``1.7 s``)."""
    return i18n.ms(ms, lang)


def _t(lang, key, **kw):
    """Cevrilmis metin, HTML'e guvenle gomulebilir (kacilmis)."""
    return html.escape(i18n.text(lang, key, **kw))


def esc(text, limit=None):
    """Bosluklari sadelestirir, kirpar ve HTML olarak kacar."""
    if not text:
        return ""
    text = " ".join(str(text).split())
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return html.escape(text)


def project_label(rec):
    """Gercek calisma dizinini tercih eder; yoksa kodlanmis proje anahtarini.

    Anahtardaki tirelerin ayrac mi yoksa proje adinin parcasi mi oldugu
    (``hello-world``) belirsiz oldugu icin geri donusum denenmez —
    yalnizca surucu oneki atilir.
    """
    cwd = rec.get("cwd")
    if cwd:
        normalized = cwd.replace("\\", "/").rstrip("/")
        return os.path.basename(normalized) or normalized
    return rec.get("project", "").split("--", 1)[-1]




def _meta(rec):
    return STATE_META.get(rec["state"], _UNKNOWN_META)


def _state_label(rec, lang):
    key = "state_" + rec["state"] if rec["state"] in STATE_META else "state_unknown"
    return i18n.text(lang, key)


def _badge(rec, lang="tr"):
    tone = _meta(rec)[2]
    return ('<span class="state"><span class="mk mk-%s"></span>%s</span>'
            % (tone, esc(_state_label(rec, lang))))


def _long_title(rec, lang):
    """Uzun is rozetinin ``title`` metni (kacilmis): aciklama, kimlik, yerel saat."""
    try:
        stamp = time.strftime("%H:%M", time.localtime(rec.get("bg_long_started") or 0))
    except (OverflowError, OSError, ValueError, TypeError):
        stamp = "?"  # bozuk zaman damgasi tum sayfayi dusurmesin
    desc = " ".join(str(rec.get("bg_long_desc") or "").split())
    text = i18n.text(lang, "bg_long_title", desc=desc,
                     id=rec.get("bg_long_id") or "", time=stamp)
    if not desc:
        text = text[len(" · "):] if text.startswith(" · ") else text
    return html.escape(text)


def _tags(rec, lang):
    """Gorevin altindaki etiketler: yalnizca olagan disi olan (alt is, uzun is)."""
    tags = []
    if rec.get("bg_long"):
        tags.append('<span class="tag m-long" title="%s">%s</span>'
                    % (_long_title(rec, lang), _t(
                        lang, "bg_long", count=rec["bg_long"],
                        age=format_age(rec.get("bg_long_age") or 0, lang))))
    for field, key in (("background", "bg_tasks"), ("subagents", "subagents"),
                       ("workflows", "workflows")):
        if rec.get(field):
            tags.append('<span class="tag">%s</span>' % i18n.count(lang, rec[field], key))
    if rec.get("origin") == "auto" and rec.get("entrypoint"):
        tags.append('<span class="tag m-origin">%s</span>' % esc(rec["entrypoint"]))
    return '<span class="tags">%s</span>' % "".join(tags) if tags else ""


#: Eksen pencerenin bu paylarindan en dar yeteni kadardir (hareket sondaysa bosluk cizilmez).
_SPANS = (1 / 6, 1 / 4, 1 / 2, 1)

#: Serit en cok bu kadar cubukla cizilir; daha genis eksende dilimler birlestirilir.
_PULSE_BARS = 48

#: Seviye -> cubuk yuksekligi (24 birimlik seritte).
_PULSE_HEIGHT = {1: 5, 2: 11, 3: 17, 4: 24}


def pulse_span(rows):
    """Tum satirlarin hareketini gosteren en dar eksen, dilim sayisi olarak."""
    longest = max([len((r.get("pulse") or "").lstrip("0")) for r in rows] or [0])
    if not longest:
        return scan.PULSE_SLOTS
    return next(int(scan.PULSE_SLOTS * share) for share in _SPANS
                if longest <= int(scan.PULSE_SLOTS * share))


def render_pulse(rec, span=scan.PULSE_SLOTS, window_hours=12):
    """Oturumun hareket seridi: sag kenar simdi, cubuk yuksekligi mesaj yogunlugu.

    Bekleyen oturumda son hareketten simdiye kadar olan sure ayri cizilir.
    """
    levels = [int(c) for c in (rec.get("pulse") or "")[-span:]]
    group = max(1, -(-span // _PULSE_BARS))
    bars = [max(levels[i:i + group]) for i in range(0, len(levels), group)]
    marks = ["M%d %gh6v%dh-6z" % (i * 10 + 2, (24 - _PULSE_HEIGHT[n]) / 2, _PULSE_HEIGHT[n])
             for i, n in enumerate(bars) if n]
    out = ""
    if marks:
        out = ('<svg viewBox="0 0 %d 24" preserveAspectRatio="none" aria-hidden="true">'
               '<path d="%s"/></svg>' % (len(bars) * 10, "".join(marks)))
    if _meta(rec)[1] == "attn":
        seconds = window_hours * 3600 * span / scan.PULSE_SLOTS
        out += ('<i class="p-wait" style="width:%.2f%%"></i>'
                % min(100, rec["idle_seconds"] / seconds * 100))
    return out


def _axis_ticks(now, seconds):
    """Eksendeki yuvarlak saatler: ``[(yuzde, epoch)]``, en cok bes tane."""
    steps = (600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800)
    step = next((s for s in steps if seconds / s <= 5), steps[-1])
    offset = time.localtime(now).tm_gmtoff or 0  # yuvarlak yerel saat
    tick = ((now - seconds + offset) // step + 1) * step - offset
    out = []
    while tick < now:
        out.append(((tick - now + seconds) / seconds * 100, tick))
        tick += step
    return out


def render_row(rec, context_window=CONTEXT_WINDOW, show_host=False, lang="tr",
               span=scan.PULSE_SLOTS, window_hours=12):
    """Oturum cizelgesinin tek seridi (``<tr>``).

    Dar ekranda gizlenen sutunlarin bilgisi ``t-meta`` satirinda yasar.
    """
    _label, group, tone = _meta(rec)
    host = rec.get("host") or ""
    project = esc(project_label(rec), 40)
    messages = i18n.count(lang, rec["messages"], "messages")
    where = [esc(x, 40) for x in (host if show_host else "", rec.get("branch")) if x]
    top = list((rec.get("tools") or {}).items())[:3]
    tools = " · ".join("%s %d" % (esc(name), count) for name, count in top)

    parts = ["<span>%s</span>" % text for text in [project] + where + [messages] if text]

    notify = wait = ""
    if group == "attn":  # bildirim betigi basligi ve gorevi buradan okur
        notify = ' data-title="%s" data-task="%s"' % (
            esc(rec.get("title"), 90), esc(rec.get("last_prompt"), 120))
        wait = ' data-wait="%d"' % rec["idle_seconds"]  # betik saniye saniye ilerletir

    pct = min(100, round(rec["tokens"] / context_window * 100))
    return fill(load_template("row.html"), {
        "GROUP": group,
        "SID": esc(rec.get("sid") or rec.get("short")),
        "STATE": esc(rec.get("state")),
        "TONE": tone,
        "HOST_ATTR": esc(host),
        "NOTIFY": notify,
        "WAIT": wait,
        "BADGE": _badge(rec, lang),
        "AGE": format_age(rec["idle_seconds"], lang),
        "TITLE": esc(rec.get("title") or i18n.text(lang, "untitled"), 90),
        "TAGS": _tags(rec, lang),
        "PROMPT": esc(rec.get("last_prompt") or "—", 160),
        "META": "".join(parts),
        "PROJECT": project,
        "WHERE": " · ".join(where),
        "PULSE": render_pulse(rec, span, window_hours),
        "ACTIVITY": " · ".join(x for x in (messages, tools, esc(rec["short"])) if x),
        "CTX_CLASS": " is-high" if pct >= CONTEXT_HIGH else "",
        "CTX_TITLE": html.escape(i18n.text(
            lang, "ctx_title", tokens="{:,}".format(rec["tokens"]),
            window=format_tokens(context_window, lang))),
        "PCT": pct,
        "PCT_LABEL": i18n.percent(pct, lang),
    })


def _group_counts(rows):
    counts = dict.fromkeys(GROUPS, 0)
    for r in rows:
        counts[_meta(r)[1]] += 1
    return counts


def render_summary(rows, lang="tr", hook_gap=False):
    """Panonun cevabi: ustte kim bekliyor, altinda tek satir dokum.

    Durum sayilari burada degil, soldaki listededir (:func:`render_views`).
    """
    waiting = [r for r in rows if _meta(r)[1] == "attn"]
    if waiting:
        key = "sum_head_one" if len(waiting) == 1 else "sum_head"
        head = _t(lang, key, count=len(waiting))
    elif hook_gap:
        # Hook yokken "bekleyen yok" demek yalan olur: pano bekleyeni goremez.
        head = '<a class="is-blind" href="#hook-notice">%s</a>' % _t(lang, "sum_blind")
    else:
        head = _t(lang, "sum_calm")

    parts = []
    if waiting:
        longest = format_age(max(r["idle_seconds"] for r in waiting), lang)
        parts.append("<span>%s <b>%s</b></span>" % (_t(lang, "sum_longest"), longest))
    parts.append("<span>%s <b>%s</b></span>"
                 % (_t(lang, "sum_context"),
                    format_tokens(sum(r["tokens"] for r in rows), lang)))
    for field in ("subagents", "workflows"):
        total = sum(r[field] for r in rows)
        if total:
            parts.append("<span><b>%d</b> %s</span>"
                         % (total, html.escape(i18n.noun(lang, total, field))))
    return ('<div class="summary"><h1 class="sum-head">%s</h1><p class="sum-line">%s</p></div>'
            % (head, "".join(parts)))


_BELL_ICON = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" '
              'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
              'stroke-linejoin="round" aria-hidden="true">'
              '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/>'
              '<path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/></svg>')

_WARN_ICON = ('<svg width="14" height="14" viewBox="0 0 24 24" fill="none" '
              'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
              'stroke-linejoin="round" aria-hidden="true">'
              '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9'
              'a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg>')


def _down_notes(statuses, lang="tr"):
    notes = []
    for s in statuses or []:
        if s.get("ok"):
            continue
        text = i18n.text(lang, "h_down", name=s.get("label") or s.get("alias") or "")
        if s.get("retry_in"):
            text += " · " + i18n.text(lang, "h_retry", seconds=s["retry_in"])
        notes.append('<a class="down" href="#makineler">%s%s</a>'
                     % (_WARN_ICON, esc(text)))
    return "".join(notes)


def _long_notes(rows, lang="tr"):
    """Uzun suren arka plan isi olan her oturum icin satira giden not."""
    notes = []
    for r in rows or []:
        if not r.get("bg_long"):
            continue
        title = " ".join(str(r.get("title") or i18n.text(lang, "untitled")).split())
        if len(title) > 40:
            title = title[:39].rstrip() + "…"
        text = html.escape(i18n.text(
            lang, "long_note", title=title, age=format_age(r.get("bg_long_age") or 0, lang)))
        notes.append('<a class="long" href="#s-%s">%s%s</a>'
                     % (esc(r.get("sid") or r.get("short")), _WARN_ICON, text))
    return "".join(notes)


def _hook_gap(statuses):
    """Hook'u tam olmayan, erisilebilir makineler (erisilemeyenin durumu bilinmez)."""
    return [s for s in statuses or [] if s.get("ok") and not s.get("hook")]


def _install_command(alias):
    if alias == "local":
        return "python -m src install"
    return "python -m src install --host %s" % alias


def render_hook_notice(statuses, mode, lang="tr"):
    """Hook eksik makineler icin uyari kutusu; eksik yoksa bos metin.

    ``mode``: ``"server"`` (Hook kur butonu), ``"file"`` (kurulum komutu),
    ``"snapshot"`` (yalnizca bilgi).
    """
    gap = _hook_gap(statuses)
    if not gap:
        return ""
    rows = []
    for s in gap:
        alias = s.get("alias") or ""
        missing = s.get("hook_missing")
        partial = (isinstance(missing, list)
                   and 0 < len(missing) < len(install.MANAGED_EVENTS))
        if partial:
            state = (i18n.text(lang, "notice_partial", events=", ".join(missing))
                     + " · " + i18n.text(lang, "notice_partial_hint"))
        else:
            state = i18n.text(lang, "notice_none")
        row = ('<li class="notice-row"><b class="notice-host">%s</b>'
               '<span class="notice-state">%s</span>'
               % (esc(s.get("label") or alias), esc(state)))
        if mode == "server":
            row += _button("install-hook", alias, i18n.text(lang, "btn_install_hook"),
                           i18n.text(lang, "confirm_install"))
        elif mode == "file":
            row += ('<span class="notice-cmd">%s <code>%s</code></span>'
                    % (_t(lang, "notice_cmd"), esc(_install_command(alias))))
        rows.append(row + "</li>")
    body = ("" if mode == "snapshot"
            else '<p class="notice-body">%s</p>' % _t(lang, "notice_body"))
    return ('<section class="notice" id="hook-notice" aria-labelledby="hook-notice-title">'
            '<h2 class="notice-title" id="hook-notice-title">%s%s</h2>%s'
            '<ul class="notice-list">%s</ul></section>'
            % (_WARN_ICON, _t(lang, "notice_title"), body,
               "".join("\n      " + r for r in rows)))


def render_notes(rows, statuses, lang="tr"):
    """Erisilemeyen makine ve uzun suren is notlari; yoksa bos metin."""
    notes = _down_notes(statuses, lang) + _long_notes(rows, lang)
    return '<div class="notes">%s</div>' % notes if notes else ""


def _view(content, attrs, server, title="", cls="view"):
    """Soldaki listenin tek satiri: sunucu modunda suzgec dugmesi, digerlerinde metin."""
    title = ' title="%s"' % esc(title) if title else ""
    if not server:
        return '<span class="%s"%s>%s</span>' % (cls, title, content)
    return ('<button type="button" class="%s"%s aria-pressed="false"%s>%s</button>'
            % (cls, attrs, title, content))


def _machine_view(status, count, server, lang):
    """Listede tek makine: ad, oturum sayisi, varsa sorunu (erisim, hook)."""
    name = esc(status.get("label") or status.get("alias"))
    note, title, mark = "", status.get("hostname") or "", "mk-host"
    if not status.get("ok"):
        mark, count, note = "mk-down", "—", i18n.text(lang, "h_unreachable")
        title = _remote_error(status, lang)
    elif not status.get("hook"):
        missing = status.get("hook_missing")
        partial = (isinstance(missing, list)
                   and 0 < len(missing) < len(install.MANAGED_EVENTS))
        note = i18n.text(lang, "rail_hook_partial" if partial else "rail_hook_none")
    note = '<span class="v-note">%s</span>' % esc(note) if note else ""
    return _view('<span class="mk %s"></span><span class="v-name">%s</span>%s<i>%s</i>'
                 % (mark, name, note, count),
                 ' data-host-filter="%s"' % name, server, title)


def render_views(rows, statuses, server, lang="tr"):
    """Sol sutun: durumlar ve makineler, sayilariyla. Sunucu modunda ikisi de suzgectir."""
    out = ""
    if rows:
        counts = _group_counts(rows)
        counts["all"] = len(rows)
        views = "".join(
            _view('<span class="mk mk-%s"></span>%s<i>%d</i>'
                  % (key, _t(lang, "tab_" + key), counts[key]),
                  ' data-filter="%s"' % key, server, cls="view is-any" if key == "all" else "view")
            for key in _TAB_KEYS)
        out = ('<section class="v-group"><h2>%s</h2><div class="v-list" role="group" '
               'aria-label="%s">%s</div></section>'
               % (_t(lang, "views_title"), _t(lang, "filter_label"), views))
    statuses = statuses or []
    if not server and len(statuses) < 2 and all(s.get("ok") for s in statuses):
        return out  # tek makine: anlatacak bir sey yok
    many = len(statuses) > 1
    hosts = "".join(
        _machine_view(s, sum(1 for r in rows if r.get("host") == s.get("label")),
                      server and many, lang) for s in statuses)
    if server and many:
        hosts = _view('<span class="mk mk-all"></span>%s' % _t(lang, "host_all"),
                      ' data-host-filter=""', server, cls="view is-any") + hosts
    manage = add = ""
    if server:
        manage = ('<a class="v-manage" href="/ayarlar#makineler">%s</a>'
                  % _t(lang, "machines_manage"))
        add = ('<button type="button" class="view v-add" data-action="open-add">%s</button>'
               % _t(lang, "add_machine"))
    return out + ('<section class="v-group" id="makineler"><h2>%s</h2>%s'
                  '<div class="v-list" role="group" aria-label="%s">%s%s</div></section>'
                  % (_t(lang, "machines_title"), manage, _t(lang, "host_label"), hosts, add))


def split_rows(rows):
    """Kayitlari ``(user_rows, auto_rows)`` diye ayirir; alani olmayan eski kayit user."""
    user = [r for r in rows if r.get("origin") != "auto"]
    auto = [r for r in rows if r.get("origin") == "auto"]
    return user, auto


def render_table(rows, show_host, window_hours, lang="tr", auto=False, now=None, span=None):
    """Nobet cizelgesi: her oturum bir serit, hepsi ayni saat ekseninde."""
    if not rows:
        key = "empty_title_one" if window_hours == 1 else "empty_title"
        return ('<div class="empty"><h1 class="empty-title">%s</h1><p>%s</p></div>'
                % (_t(lang, key, hours=window_hours), _t(lang, "empty_hint")))
    now = now or time.time()
    span = span or pulse_span(rows)
    seconds = window_hours * 3600 * span / scan.PULSE_SLOTS
    ticks = _axis_ticks(now, seconds)
    form = "%d.%m" if seconds > 2 * 86400 else "%H:%M"
    labels = "".join('<span style="left:%.2f%%">%s</span>'
                     % (at, time.strftime(form, time.localtime(tick)))
                     for at, tick in ticks if at < 84)  # "simdi" ile carpismasin
    lines = ",".join("linear-gradient(currentColor,currentColor) %.2f%% 0/1px 100%% no-repeat"
                     % at for at, _tick in ticks) or "none"
    head = ('<tr><th class="c-state">%s</th><th class="c-title">%s</th>'
            '<th class="c-proj">%s</th><th class="c-pulse"><span class="sr-only">%s</span>'
            '<div class="axis" aria-hidden="true">%s<b>%s</b></div></th>'
            '<th class="c-ctx">%s</th><th class="c-idle num">%s</th></tr>'
            % (_t(lang, "col_state"), _t(lang, "col_session"), _t(lang, "col_project"),
               _t(lang, "col_activity"), labels, _t(lang, "axis_now"),
               _t(lang, "col_context"), _t(lang, "col_idle")))
    body = "".join("\n" + render_row(r, show_host=show_host, lang=lang, span=span,
                                     window_hours=window_hours).rstrip() for r in rows)
    if auto:
        # Otomatik bolum: ayni sutunlar, ama yinelenen id ve sure filtresi notu yok.
        return ('<table class="sessions sessions-auto" style="--ticks:%s"><thead>%s</thead>'
                '<tbody>%s\n</tbody></table>' % (lines, head, body))
    return ('<table class="sessions" id="sessions" style="--ticks:%s"><thead>%s</thead>'
            '<tbody>%s\n</tbody></table>'
            '<p class="empty filter-empty" id="filter-empty" hidden>%s</p>'
            % (lines, head, body, _t(lang, "filter_empty")))


def render_auto(auto_rows, show_host, lang="tr", open_=False, window_hours=12, now=None,
                span=None):
    """Etkilesime kapali (Agent SDK / ``claude -p``) oturumlar icin kapali bolum."""
    if not auto_rows:
        return ""
    table = render_table(auto_rows, show_host, window_hours, lang, True, now, span)
    return ('<details class="auto" id="otomatik"%s><summary>%s<i>%d</i>'
            '<span class="auto-hint">%s</span></summary>'
            '%s</details>'
            % (" open" if open_ else "", _t(lang, "auto_title"), len(auto_rows),
               _t(lang, "auto_hint"), table))


def _button(action, alias, text, confirm, cls="btn btn-small"):
    return ('<button type="button" class="%s" data-action="%s" data-alias="%s" '
            'data-confirm="%s">%s</button>'
            % (cls, action, esc(alias), esc(confirm), esc(text)))


def _remote_error(status, lang):
    """Hata kodu varsa cevirisi, yoksa ham ``error`` metni."""
    code = status.get("error_code")
    if code and ("rerr_" + str(code)) in i18n.STRINGS[i18n.DEFAULT]:
        try:
            text = i18n.text(lang, "rerr_" + code, **(status.get("error_args") or {}))
        except (KeyError, IndexError, ValueError):
            text = "{"
        if "{" not in text:  # eksik parametre: ham metne dus
            return text
    return status.get("error") or ""


def render_host(status, server=False, lang="tr", rows=None):
    """Makineler tablosunda tek satir."""
    alias = status.get("alias") or ""
    name = esc(status.get("label") or alias)
    ok = status.get("ok")
    hook_missing = False
    if ok:
        title = esc(status.get("hostname") or "")
        if status.get("local"):
            conn = i18n.text(lang, "h_this")
        else:
            conn = i18n.text(lang, "h_connected")
            if status.get("ms") is not None:
                conn += " · " + format_ms(status["ms"], lang)
        conn_cls = "is-ok"
        count = "%d" % status.get("count", 0)
        if rows is not None:
            mine = [r for r in rows if r.get("host") == status.get("label")]
            n_auto = sum(1 for r in mine if r.get("origin") == "auto")
            if n_auto:
                count = "%d · %s" % (len(mine) - n_auto, i18n.text(
                    lang, "h_sessions_auto", count=n_auto))
        if status.get("hook"):
            hook = i18n.text(lang, "h_hook_installed")
        else:
            hook_missing = True
            missing = status.get("hook_missing")
            partial = (isinstance(missing, list)
                       and 0 < len(missing) < len(install.MANAGED_EVENTS))
            hook = i18n.text(lang, "h_hook_missing" if partial else "h_hook_none")
    else:
        title = esc(_remote_error(status, lang))
        conn = i18n.text(lang, "h_unreachable")
        if status.get("retry_in"):
            conn += " · " + i18n.text(lang, "h_retry", seconds=status["retry_in"])
        conn_cls = "is-down"
        count = "—"
        hook = "—"

    cells = ['<td class="h-name">%s</td>' % name,
             '<td class="h-conn %s" title="%s"><span class="dot"></span>%s</td>'
             % (conn_cls, title, esc(conn)),
             '<td class="num">%s</td>' % count,
             '<td class="h-hook%s">%s</td>'
             % (" is-missing" if hook_missing else "", esc(hook))]
    if server:
        actions = []
        if ok and not status.get("hook"):
            actions.append(_button("install-hook", alias,
                                   i18n.text(lang, "btn_install_hook"),
                                   i18n.text(lang, "confirm_install")))
        if not status.get("local"):
            actions.append(_button("remove", alias, i18n.text(lang, "btn_remove"),
                                   i18n.text(lang, "confirm_remove")))
        cells.append('<td class="h-actions">%s</td>' % "".join(actions))
    return "<tr>%s</tr>" % "".join(cells)


def render_hosts(statuses, server=False, lang="tr", rows=None, intro=""):
    """Makineler bolumu: birden fazla makine, hata ya da sunucu modunda gorunur.

    ``intro`` basligin altina konan hazir HTML (ayarlar sayfasinda aciklama + buton).
    """
    statuses = statuses or []
    wanted = server or len(statuses) > 1 or any(not s.get("ok") for s in statuses)
    if not wanted:
        return ""
    table = ""
    if statuses:
        head = ('<tr><th>%s</th><th>%s</th><th class="num">%s</th>'
                '<th>%s</th>%s</tr>'
                % (_t(lang, "h_machine"), _t(lang, "h_conn"), _t(lang, "h_sessions"),
                   _t(lang, "h_hook"), "<th></th>" if server else ""))
        table = ('<div class="table-wrap"><table class="hosts-table"><thead>%s</thead>'
                 '<tbody>%s</tbody></table></div>'
                 % (head, "".join("\n" + render_host(s, server, lang, rows) for s in statuses)))
    note = ('<p class="host-note" id="host-note" role="status" aria-live="polite"></p>'
            if server else "")
    return ('<section class="machines" id="makineler" aria-labelledby="machines-title">'
            '<h2 id="machines-title">%s</h2>%s%s%s</section>'
            % (_t(lang, "machines_title"), intro, table, note))


def _lang_switch(lang):
    """Dil secici (yalnizca sunucu modu): kucuk iki dugmeli segment."""
    buttons = "".join(
        '<button type="button" data-action="set-lang" data-lang="%s" '
        'aria-pressed="%s" aria-label="%s">%s</button>'
        % (code, "true" if code == lang else "false", label, code.upper())
        for code, label in (("tr", "Türkçe"), ("en", "English")))
    return '<div class="lang" role="group" aria-label="Dil / Language">%s</div>' % buttons


def _lang_css(lang):
    """Telefonda makine hucrelerinin onune gelen etiketler (CSS ``content``)."""
    return ('@media (max-width: 859px) {\n'
            '    .hosts-table .num::before { content: "%s "; color: var(--mute); }\n'
            '    .hosts-table .h-hook::before { content: "%s "; color: var(--mute); }\n'
            '  }' % (i18n.text(lang, "h_sessions"), i18n.text(lang, "h_hook")))


def _js_json(value):
    """Betige gomulen JSON; ``</script>`` sayfayi bozmasin."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True).replace("</", "<\\/")


def _notify_config(server):
    """Sunucu modunda hangi durumlar bildirim gonderir (ayarlardan)."""
    given = (server or {}).get("notify")
    given = given if isinstance(given, dict) else {}
    return {"permission": given.get("permission", True) is not False,
            "waiting": given.get("waiting", True) is not False}


def _script(lang, server=None):
    """Pano betigi; metinler ``window.NOBET_TEXT``, ayarlar ``window.NOBET_CONFIG``."""
    return "<script>\nwindow.NOBET_TEXT = %s;\nwindow.NOBET_CONFIG = %s;\n%s%s</script>" % (
        _js_json(i18n.js_texts(lang)),
        _js_json({"notify": _notify_config(server)}),
        load_template("common.js"), load_template("board.js"))


def _style(lang):
    """Iki sayfanin ortak stili (``style.css``); sayfaya satir ici gomulur."""
    css = "\n".join(("  " + line) if line else line
                    for line in load_template("style.css").rstrip("\n").split("\n"))
    return fill(css, {"LANG_CSS": _lang_css(lang)})


def _dialog(lang):
    """"PC ekle" diyalogu (pano ve ayarlar sayfasi)."""
    return fill(load_template("hosts.html"), {
        "ADD_TITLE": _t(lang, "add_title"), "ADD_ALIAS": _t(lang, "add_alias"),
        "ADD_HELP": _t(lang, "add_help"), "BTN_CLOSE": _t(lang, "btn_close"),
        "BTN_TEST": _t(lang, "btn_test"), "BTN_ADD": _t(lang, "btn_add"),
    })


def _main_nav(lang, current):
    """Pano | Ayarlar ust menusu (yalnizca sunucu modu); ``current``: "board" ya da "settings"."""
    def link(key, href, label_key):
        mark = ' aria-current="page"' if key == current else ""
        return '<a href="%s"%s>%s</a>' % (href, mark, _t(lang, label_key))
    return ('<nav class="mainnav" aria-label="%s">%s%s</nav>'
            % (_t(lang, "nav_label"), link("board", "/", "nav_board"),
               link("settings", "/ayarlar", "nav_settings")))


def _split_by_mode(rows, auto_mode):
    """``(gorunen_satirlar, otomatik_satirlar)`` — ``auto_mode``'a gore.

    ``section``: otomatikler ayri bolumde; ``main``: kullanici satiri gibi
    (bolum yok, her yerde sayilir); ``hidden``: hicbir yerde yok.
    """
    if auto_mode == "main":
        return rows, []
    user, auto = split_rows(rows)
    return user, (auto if auto_mode != "hidden" else [])


def _hosts_without_auto(hosts, all_rows):
    """``hidden`` modunda makine sayilarindan otomatik oturumlari dusurur."""
    autos = {}
    for r in all_rows:
        if r.get("origin") == "auto":
            autos[r.get("host")] = autos.get(r.get("host"), 0) + 1
    out = []
    for s in hosts or []:
        n = autos.get(s.get("label")) if s.get("ok") else 0
        out.append(dict(s, count=max(0, s.get("count", 0) - n)) if n else s)
    return out


def _hosts_for_mode(hosts, all_rows, auto_mode):
    """Makineler tablosu icin ``(hosts, host_rows)``; pano ve ayarlar ayni yolu izler."""
    if auto_mode == "hidden":
        return _hosts_without_auto(hosts, all_rows), None
    return hosts, (all_rows if auto_mode == "section" else None)


def render(rows, snapshot=False, window_hours=12, now=None, hosts=None, server=None,
           lang="tr", auto_mode="section"):
    """Tam panoyu dondurur.

    ``snapshot=True`` otomatik yenilemeyi kapatir — Artifact olarak yayinlanan
    surum kendini yenileyemez, o yuzden dondurulmus oldugunu soylemek gerekir.

    ``hosts`` makine durumlaridir (``remote.Fleet.scan``); verilmezse pano
    tek makineli haliyle uretilir. ``server`` yerel sunucu modudur
    (``{"token": ...}``): filtre cubugu, "PC ekle" formu, dil secici ve betigi
    yalnizca orada; ``server["notify"]`` (``{"permission": bool, "waiting": bool}``)
    betige ``NOBET_CONFIG`` olarak gider. ``lang`` ``"tr"`` ya da ``"en"``;
    gecersizse ``"tr"``. ``auto_mode``: otomatik (SDK) oturumlar ``"section"``
    (ayri bolum), ``"main"`` (ana listede) ya da ``"hidden"`` (gizli).
    """
    lang = i18n.normalize(lang) or i18n.DEFAULT
    now = time.time() if now is None else now
    stamp = time.localtime(now)
    server = None if snapshot else server
    show_host = bool(hosts) and len(hosts) > 1
    if auto_mode not in prefs.AUTO_CHOICES:
        auto_mode = "section"
    all_rows = rows
    rows, auto_rows = _split_by_mode(all_rows, auto_mode)
    # Bekleyen her seyin onunde, izin bekleyen en ustte; gerisi tarama sirasinda.
    rows = sorted(rows, key=lambda r: {"permission": 0, "waiting": 1}.get(r["state"], 2))
    attention = _group_counts(rows)["attn"]

    clock = _t(lang, "clock_one" if window_hours == 1 else "clock",
               time=time.strftime("%H:%M", stamp), hours=window_hours)
    nav = ""
    if server:
        foot = ('<button type="button" class="btn bell" id="notify-toggle" '
                'data-action="toggle-notify" hidden>%s<span>%s</span></button>%s'
                % (_BELL_ICON, _t(lang, "notify_enable"), _lang_switch(lang)))
        nav = _main_nav(lang, "board")
    elif snapshot:
        foot = '<span class="top-note">%s</span>' % _t(
            lang, "snapshot_note",
            stamp="%s %s" % (i18n.date(stamp, lang), time.strftime("%H:%M", stamp)))
    else:
        foot = '<span class="top-note">%s</span>' % _t(lang, "file_note")

    notice = render_hook_notice(
        hosts, "snapshot" if snapshot else "server" if server else "file", lang)
    span = pulse_span(rows + auto_rows)

    if snapshot or server:
        refresh = ""  # sunucu modunda yenilemeyi betik yapar; form acikken durur
    else:
        refresh = '<meta http-equiv="refresh" content="10">'

    return fill(load_template("dashboard.html"), {
        "LANG": lang,
        "STYLE": _style(lang),
        "TITLE_TAG": "(%d) Nöbet" % attention if attention else "Nöbet",
        "FAVICON": favicon_href(attention),
        "REFRESH": refresh,
        "HEAD": ('<meta name="nobet-token" content="%s">' % esc(server["token"])
                 if server else ""),
        "LOGO": LOGO_SVG,
        "NAV": nav,
        "VIEWS": render_views(rows, hosts, bool(server), lang),
        "RAIL_FOOT": foot,
        "CLOCK": clock,
        "SUMMARY": render_summary(rows, lang, bool(_hook_gap(hosts))) if rows else "",
        "NOTES": render_notes(rows, hosts, lang),
        "NOTICE": notice,
        "SESSIONS": render_table(rows, show_host, window_hours, lang, now=now, span=span),
        "AUTO": render_auto(auto_rows, show_host, lang, not server, window_hours, now, span),
        "DIALOG": _dialog(lang) if server else "",
        "SCRIPT": _script(lang, server) if server else "",
        "FOOTNOTE": _t(lang, "foot_snapshot" if snapshot else "foot_live"),
    })


#: Komut satirindan verilebilen ayarlar -> bayrak (ayarlar sayfasindaki kilit notu).
_SETTING_FLAGS = {"hours": "--hours"}

#: Ayarlar sayfasi betiginin ``pano`` metinlerine ek olarak ihtiyac duydugu anahtarlar.
_SETTINGS_JS_KEYS = (
    "set_saving", "set_saved", "set_save_failed", "set_unsaved", "set_invalid",
    "set_notify_unsupported",
    "set_err_range", "set_err_choice", "set_err_type",
    "set_auto_section_desc", "set_auto_main_desc", "set_auto_hidden_desc",
)


def _set_row(lang, key, label_key, help_key, control, unit="", note=""):
    """Tek sayi satiri: ad (ve aciklama) ustte, altinda kontrol + birim; hata ve not en altta."""
    help_ = ('<p class="set-help" id="help-%s">%s</p>' % (key, _t(lang, help_key))
             if help_key else "")
    unit_ = ('<span class="set-unit" id="unit-%s">%s</span>' % (key, _t(lang, unit))
             if unit else "")
    return ('<div class="set-row"><div class="set-row-text">'
            '<label class="set-name" for="%s">%s</label>%s</div>'
            '<div class="set-row-ctl">%s%s</div>'
            '<p class="set-err" id="err-%s" aria-live="polite" hidden></p>%s</div>'
            % (key, _t(lang, label_key), help_, control, unit_, key, note))


def _set_number(values, locked, key, has_help=False, has_unit=True):
    low, high = prefs.RANGES[key]
    ids = (["help-" + key] if has_help else []) + (["unit-" + key] if has_unit else [])
    ids.append("err-" + key)
    return ('<input class="set-num" type="number" inputmode="numeric" id="%s" name="%s" '
            'min="%d" max="%d" step="1" value="%d" aria-describedby="%s"%s>'
            % (key, key, low, high, values[key], " ".join(ids),
               " disabled" if key in locked else ""))


def _set_locked_note(lang, locked, key):
    if key not in locked:
        return ""
    flag = _SETTING_FLAGS.get(key, "")
    return '<p class="set-note">%s</p>' % _t(lang, "set_locked", flag=flag)


def _settings_sections(values, locked, lang, startup=None):
    """Form bolumleri: Gorunum, Uyarilar, Bildirimler, Tarama ve (kuruluysa) Baslangic."""
    # ---- Gorunum ----
    chosen = values["auto_sessions"]
    if chosen not in prefs.AUTO_CHOICES:
        chosen = prefs.DEFAULTS["auto_sessions"]
    options = "".join(
        '<label><input type="radio" name="auto_sessions" value="%s"%s%s>'
        '<span>%s</span></label>'
        % (choice, " checked" if chosen == choice else "",
           " disabled" if "auto_sessions" in locked else "",
           _t(lang, "set_auto_" + choice))
        for choice in prefs.AUTO_CHOICES)
    view = ('<section class="set-section" aria-labelledby="set-view">'
            '<h2 id="set-view">%s</h2>'
            '<fieldset class="set-group"><legend class="set-name">%s</legend>'
            '<p class="set-help">%s</p><div class="set-seg">%s</div>'
            '<p class="set-help set-desc" id="auto-desc" aria-live="polite">%s</p>'
            '<p class="set-err" id="err-auto_sessions" aria-live="polite" hidden></p>'
            '</fieldset></section>'
            % (_t(lang, "set_view"), _t(lang, "set_auto_label"), _t(lang, "set_auto_help"),
               options, _t(lang, "set_auto_%s_desc" % chosen)))

    # ---- Uyarilar ----
    alerts = ('<section class="set-section" aria-labelledby="set-alerts">'
              '<h2 id="set-alerts">%s</h2>'
              '<fieldset class="set-group"><legend class="set-name">%s</legend>'
              '<p class="set-help">%s</p>%s%s</fieldset></section>'
              % (_t(lang, "set_alerts"), _t(lang, "set_long_label"), _t(lang, "set_long_help"),
                 _set_row(lang, "long_shell_min", "set_long_shell", None,
                          _set_number(values, locked, "long_shell_min"), "set_unit_min"),
                 _set_row(lang, "long_workflow_min", "set_long_workflow", None,
                          _set_number(values, locked, "long_workflow_min"), "set_unit_min")))

    # ---- Bildirimler ----
    boxes = "".join(
        '<label class="set-check"><input type="checkbox" name="%s"%s%s><span>%s</span></label>'
        % (key, " checked" if values[key] else "", " disabled" if key in locked else "",
           _t(lang, state))
        for key, state in (("notify_permission", "state_permission"),
                           ("notify_waiting", "state_waiting")))
    notify = ('<section class="set-section" aria-labelledby="set-notify">'
              '<h2 id="set-notify">%s</h2>'
              '<fieldset class="set-group"><legend class="set-name">%s</legend>'
              '<div class="set-checks">%s</div>'
              '<p class="set-help set-desc" id="notify-help">%s</p></fieldset></section>'
              % (_t(lang, "set_notify"), _t(lang, "set_notify_label"), boxes,
                 _t(lang, "set_notify_help")))

    # ---- Tarama ----
    scan_row = _set_row(lang, "hours", "set_hours_label", "set_hours_help",
                        _set_number(values, locked, "hours", has_help=True), "set_unit_hours",
                        _set_locked_note(lang, locked, "hours"))
    scanning = ('<section class="set-section" aria-labelledby="set-scan">'
                '<h2 id="set-scan">%s</h2>%s</section>' % (_t(lang, "set_scan"), scan_row))

    # ---- Baslangic: secim ayar dosyasinda degil Windows'ta durur ----
    starting = "" if startup is None else (
        '<section class="set-section" aria-labelledby="set-startup">'
        '<h2 id="set-startup">%s</h2><div class="set-group">'
        '<div class="set-checks"><label class="set-check"><input type="checkbox" name="startup"'
        ' aria-describedby="help-startup"%s><span>%s</span></label></div>'
        '<p class="set-help set-desc" id="help-startup">%s</p></div></section>'
        % (_t(lang, "set_startup"), " checked" if startup else "",
           _t(lang, "set_startup_label"), _t(lang, "set_startup_help")))
    return view + alerts + notify + scanning + starting


def render_settings(values, locked, hosts, server, lang="tr", rows=None, startup=None):
    """Ayarlar sayfasi (yalnizca sunucu modu).

    ``values``: gecerli ayarlar (kilitliler komut satiri degeriyle), ``locked``:
    komut satiriyla verilmis anahtarlar (``{"hours": 24}``), ``hosts``: Makineler
    bolumu icin makine durumlari, ``server``: ``{"token": ...}``, ``rows``: panodaki
    oturum satirlari (makine sayilari otomatik oturum moduna gore panoyla ayni olur),
    ``startup``: Windows acilisinda baslar mi (``None``: program kurulu degil).
    """
    lang = i18n.normalize(lang) or i18n.DEFAULT
    locked = locked or {}
    values = dict(prefs.DEFAULTS, **(values or {}))
    mode = values["auto_sessions"]
    if mode not in prefs.AUTO_CHOICES:
        mode = prefs.DEFAULTS["auto_sessions"]
    hosts, host_rows = _hosts_for_mode(hosts, rows or [], mode)

    intro = ('<div class="machines-intro"><p class="set-help">%s</p>'
             '<button type="button" class="btn btn-primary" data-action="open-add">%s</button>'
             '</div>' % (_t(lang, "set_machines_note"), _t(lang, "add_machine")))

    texts = i18n.js_texts(lang)
    texts.update({k: i18n.text(lang, k) for k in _SETTINGS_JS_KEYS})
    script = ("<script>\nwindow.NOBET_TEXT = %s;\nwindow.NOBET_DEFAULTS = %s;\n%s%s</script>"
              % (_js_json(texts), _js_json(prefs.DEFAULTS),
                 load_template("common.js"), load_template("settings.js")))

    token = (server or {}).get("token", "")
    title = "%s · Nöbet" % i18n.text(lang, "set_title")
    return fill(load_template("settings.html"), {
        "LANG": lang,
        "TITLE_TAG": html.escape(title),
        "FAVICON": favicon_href(False),
        "HEAD": '<meta name="nobet-token" content="%s">' % esc(token),
        "STYLE": _style(lang),
        "LOGO": LOGO_SVG,
        "NAV": _main_nav(lang, "settings"),
        "LANG_SWITCH": _lang_switch(lang),
        "PAGE_TITLE": _t(lang, "set_title"),
        "SECTIONS": _settings_sections(values, locked, lang, startup),
        "BTN_DEFAULTS": _t(lang, "set_defaults"),
        "MACHINES": render_hosts(hosts, True, lang, host_rows, intro),
        "BTN_DISCARD": _t(lang, "set_discard"),
        "BTN_SAVE": _t(lang, "set_save"),
        "DIALOG": _dialog(lang),
        "SCRIPT": script,
    })
