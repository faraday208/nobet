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

#: Baglam cubuklarini olceklendirmek icin varsayilan context penceresi.
CONTEXT_WINDOW = 1_000_000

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

_LOGO_PATH = ('<path d="M7.5 17V7l9 10V7" fill="none" stroke="#fff" stroke-width="2" '
              'stroke-linecap="round" stroke-linejoin="round"/>')
_LOGO_RECT = '<rect width="24" height="24" rx="6" fill="#2563EB"/>'
_LOGO_DOT = '<circle cx="19" cy="5" r="4.5" fill="#F59E0B" stroke="#fff" stroke-width="1.5"/>'

#: Satir ici logo (yalnizca isaret; yazi markasi sablonda).
LOGO_SVG = ('<svg class="logo-mark" width="24" height="24" viewBox="0 0 24 24" '
            'aria-hidden="true">%s%s</svg>' % (_LOGO_RECT, _LOGO_PATH))


def favicon_href(attention):
    """Logo isaretinin SVG data URI'si; bekleyen varsa sag ustte amber nokta."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">%s%s%s</svg>'
           % (_LOGO_RECT, _LOGO_PATH, _LOGO_DOT if attention else ""))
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


def format_tokens(count):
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
    return '<span class="badge b-%s">%s</span>' % (tone, esc(_state_label(rec, lang)))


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


def render_row(rec, context_window=CONTEXT_WINDOW, show_host=False, lang="tr"):
    """Oturum tablosunun tek satiri (``<tr>``)."""
    _label, group, tone = _meta(rec)
    host = rec.get("host") or ""

    parts = ['<span class="sid">%s</span>' % esc(rec["short"]),
             # Dar ekranda Proje/Mesaj sutunlari gizlenir; bilgi burada yasar.
             '<span class="m-narrow m-proj">%s</span>' % esc(project_label(rec), 40),
             '<span class="m-narrow">%s</span>'
             % i18n.count(lang, rec["messages"], "messages")]
    if rec.get("background"):
        parts.append('<span class="m-bg">%s</span>'
                     % i18n.count(lang, rec["background"], "bg_tasks"))
    if rec.get("bg_long"):
        parts.append('<span class="m-long" title="%s">%s</span>'
                     % (_long_title(rec, lang), _t(
                         lang, "bg_long", count=rec["bg_long"],
                         age=format_age(rec.get("bg_long_age") or 0, lang))))
    if rec.get("subagents"):
        parts.append("<span>%s</span>" % i18n.count(lang, rec["subagents"], "subagents"))
    if rec.get("workflows"):
        parts.append("<span>%s</span>" % i18n.count(lang, rec["workflows"], "workflows"))
    if rec.get("origin") == "auto" and rec.get("entrypoint"):
        parts.append('<span class="m-origin">%s</span>' % esc(rec["entrypoint"]))
    if rec.get("branch"):
        parts.append("<span>%s</span>" % esc(rec["branch"]))
    if rec.get("mode"):
        parts.append("<span>%s</span>" % esc(rec["mode"]))
    tools = rec.get("tools") or {}
    top = list(tools.items())[:3]
    if top:
        parts.append("<span>%s</span>" % " · ".join(
            "%s %d" % (esc(name), count) for name, count in top))

    pct = min(100, round(rec["tokens"] / context_window * 100))
    return fill(load_template("row.html"), {
        "GROUP": group,
        "SID": esc(rec.get("sid") or rec.get("short")),
        "STATE": esc(rec.get("state")),
        "TONE": tone,
        "HOST_ATTR": esc(host),
        "BADGE": _badge(rec, lang),
        "AGE": format_age(rec["idle_seconds"], lang),
        "TITLE": esc(rec.get("title") or i18n.text(lang, "untitled"), 90),
        "PROMPT": esc(rec.get("last_prompt") or "—", 160),
        "META": "".join(parts),
        "HOSTCELL": ('<td class="c-host">%s</td>' % esc(host, 40) if show_host else ""),
        "PROJECT": esc(project_label(rec), 40),
        "MESSAGES": rec["messages"],
        "TOKENS": format_tokens(rec["tokens"]),
        "CTX_TITLE": html.escape(i18n.text(
            lang, "ctx_title", tokens="{:,}".format(rec["tokens"]),
            window=format_tokens(context_window))),
        "PCT": pct,
        "PCT_LABEL": i18n.percent(pct, lang),
    })


def render_attention_row(rec, lang="tr"):
    """"Seni bekleyenler" seridindeki tek satir."""
    where = " · ".join(x for x in (esc(rec.get("host"), 40),
                                   esc(project_label(rec), 40)) if x)
    title = esc(rec.get("title") or i18n.text(lang, "untitled"), 90)
    task = esc(rec.get("last_prompt"), 160)
    text = "%s · %s" % (title, task) if task else title
    return ('<li class="attn-row" data-sid="%s" data-state="%s" data-title="%s" '
            'data-task="%s" data-host="%s">%s<b class="attn-age">%s</b>'
            '<span class="attn-text">%s</span>'
            '<span class="attn-where">%s</span></li>'
            % (esc(rec.get("sid") or rec.get("short")), esc(rec.get("state")),
               esc(rec.get("title"), 90), esc(rec.get("last_prompt"), 120),
               esc(rec.get("host"), 40),
               _badge(rec, lang), format_age(rec["idle_seconds"], lang), text, where))


def render_attention(rows, lang="tr"):
    """Yalnizca bekleyen oturum varsa serit; yoksa bos metin."""
    waiting = [r for r in rows if _meta(r)[1] == "attn"]
    if not waiting:
        return ""
    # Izin bekleyen once; kendi icinde tarama sirasi korunur (kararli siralama).
    waiting.sort(key=lambda r: 0 if r["state"] == "permission" else 1)
    items = "".join("\n      " + render_attention_row(r, lang) for r in waiting)
    return ('<section class="attn" aria-labelledby="attn-title">'
            '<h2 id="attn-title">%s</h2>'
            '<ul class="attn-list">%s\n    </ul></section>'
            % (_t(lang, "attn_title"), items))


def _group_counts(rows):
    counts = dict.fromkeys(GROUPS, 0)
    for r in rows:
        counts[_meta(r)[1]] += 1
    return counts


def render_summary(rows, lang="tr", hook_gap=False):
    counts = _group_counts(rows)
    parts = []
    if not counts["attn"]:
        if hook_gap:
            # Hook yokken "bekleyen yok" demek yalan olur: pano bekleyeni goremez.
            parts.append('<a class="is-blind" href="#hook-notice">%s</a>'
                         % _t(lang, "sum_blind"))
        else:
            parts.append('<span class="is-calm">%s</span>' % _t(lang, "sum_calm"))
    for group in GROUPS:
        if counts[group]:
            cls = ' class="is-attn"' if group == "attn" else ""
            parts.append("<span%s><b>%d</b> %s</span>"
                         % (cls, counts[group], _t(lang, "sum_" + group)))
    parts.append("<span>%s <b>%s</b></span>"
                 % (_t(lang, "sum_context"),
                    format_tokens(sum(r["tokens"] for r in rows))))
    subs = sum(r["subagents"] for r in rows)
    flows = sum(r["workflows"] for r in rows)
    if subs:
        parts.append("<span><b>%d</b> %s</span>"
                     % (subs, html.escape(i18n.noun(lang, subs, "subagents"))))
    if flows:
        parts.append("<span><b>%d</b> %s</span>"
                     % (flows, html.escape(i18n.noun(lang, flows, "workflows"))))
    return '<p class="summary">%s</p>' % "".join(parts)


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


def render_toolbar(rows, statuses, server, lang="tr"):
    """Filtre cubugu (yalnizca sunucu modu). Dosya modunda yalnizca uyari."""
    notes = _down_notes(statuses, lang) + _long_notes(rows, lang)
    if not server:
        return '<div class="notes">%s</div>' % notes if notes else ""
    counts = _group_counts(rows)
    counts["all"] = len(rows)
    tabs = "".join(
        '<button type="button" class="tab" data-filter="%s" aria-pressed="%s">'
        '%s<i>%d</i></button>'
        % (key, "true" if key == "all" else "false", _t(lang, "tab_" + key),
           counts[key])
        for key in _TAB_KEYS)
    select = ""
    if statuses and len(statuses) > 1:
        options = "".join('<option value="%s">%s</option>' % (
            esc(s.get("label") or s.get("alias")), esc(s.get("label") or s.get("alias")))
            for s in statuses)
        select = ('<select class="host-filter" id="host-filter" aria-label="%s">'
                  '<option value="">%s</option>%s</select>'
                  % (_t(lang, "host_label"), _t(lang, "host_all"), options))
    return ('<div class="toolbar"><div class="tabs" role="group" '
            'aria-label="%s">%s</div>'
            '<div class="tools-right">%s%s</div></div>'
            % (_t(lang, "filter_label"), tabs, notes, select))


def split_rows(rows):
    """Kayitlari ``(user_rows, auto_rows)`` diye ayirir; alani olmayan eski kayit user."""
    user = [r for r in rows if r.get("origin") != "auto"]
    auto = [r for r in rows if r.get("origin") == "auto"]
    return user, auto


def render_table(rows, show_host, window_hours, lang="tr", auto=False):
    if not rows:
        key = "empty_title_one" if window_hours == 1 else "empty_title"
        return ('<div class="empty"><p class="empty-title">%s</p><p>%s</p></div>'
                % (_t(lang, key, hours=window_hours), _t(lang, "empty_hint")))
    host_head = '<th class="c-host">%s</th>' % _t(lang, "col_host") if show_host else ""
    head = ('<tr><th class="c-state">%s</th><th class="c-title">%s</th>%s'
            '<th class="c-proj">%s</th><th class="c-idle num">%s</th>'
            '<th class="c-ctx">%s</th><th class="c-msg num">%s</th></tr>'
            % (_t(lang, "col_state"), _t(lang, "col_session"), host_head,
               _t(lang, "col_project"), _t(lang, "col_idle"),
               _t(lang, "col_context"), _t(lang, "col_messages")))
    body = "".join("\n" + render_row(r, show_host=show_host, lang=lang).rstrip()
                   for r in rows)
    if auto:
        # Otomatik bolum: ayni sutunlar, ama yinelenen id ve sure filtresi notu yok.
        return ('<table class="sessions sessions-auto"><thead>%s</thead>'
                '<tbody>%s\n</tbody></table>' % (head, body))
    return ('<table class="sessions" id="sessions"><thead>%s</thead>'
            '<tbody>%s\n</tbody></table>'
            '<p class="empty filter-empty" id="filter-empty" hidden>%s</p>'
            % (head, body, _t(lang, "filter_empty")))


def render_auto(auto_rows, show_host, lang="tr", open_=False):
    """Etkilesime kapali (Agent SDK / ``claude -p``) oturumlar icin kapali bolum."""
    if not auto_rows:
        return ""
    table = render_table(auto_rows, show_host, 0, lang, auto=True)
    return ('<details class="auto" id="otomatik"%s><summary>%s<i>%d</i>'
            '<span class="auto-hint">%s</span></summary>'
            '<div class="table-wrap">%s</div></details>'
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


def render_hosts(statuses, server=False, lang="tr", rows=None):
    """Makineler bolumu: birden fazla makine, hata ya da sunucu modunda gorunur."""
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
            '<h2 id="machines-title">%s</h2>%s%s</section>'
            % (_t(lang, "machines_title"), table, note))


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
    return ('@media (max-width: 719px) {\n'
            '    .hosts-table .num::before { content: "%s "; color: var(--mute); }\n'
            '    .hosts-table .h-hook::before { content: "%s "; color: var(--mute); }\n'
            '  }' % (i18n.text(lang, "h_sessions"), i18n.text(lang, "h_hook")))


def _script(lang):
    """Sunucu betigi; metinler ayni ``<script>`` icinde ``window.NOBET_TEXT``."""
    data = json.dumps(i18n.js_texts(lang), ensure_ascii=True, sort_keys=True)
    data = data.replace("</", "<\\/")  # metin icinde </script> sayfayi bozmasin
    return "<script>\nwindow.NOBET_TEXT = %s;\n%s</script>" % (
        data, load_template("serve.js"))


def render(rows, snapshot=False, window_hours=12, now=None, hosts=None, server=None,
           lang="tr"):
    """Tam panoyu dondurur.

    ``snapshot=True`` otomatik yenilemeyi kapatir — Artifact olarak yayinlanan
    surum kendini yenileyemez, o yuzden dondurulmus oldugunu soylemek gerekir.

    ``hosts`` makine durumlaridir (``remote.Fleet.scan``); verilmezse pano
    tek makineli haliyle uretilir. ``server`` yerel sunucu modudur
    (``{"token": ...}``): filtre cubugu, "PC ekle" formu, dil secici ve betigi
    yalnizca orada. ``lang`` ``"tr"`` ya da ``"en"``; gecersizse ``"tr"``.
    """
    lang = i18n.normalize(lang) or i18n.DEFAULT
    stamp = time.localtime(now) if now else time.localtime()
    server = None if snapshot else server
    show_host = bool(hosts) and len(hosts) > 1
    all_rows = rows
    rows, auto_rows = split_rows(all_rows)
    attention = _group_counts(rows)["attn"]

    if server:
        right = (_lang_switch(lang) +
                 '<button type="button" class="btn" id="notify-toggle" '
                 'data-action="toggle-notify" hidden>%s<span>%s</span>'
                 '</button>'
                 '<button type="button" class="btn btn-primary" data-action="open-add">'
                 '%s</button>' % (_BELL_ICON, _t(lang, "notify_enable"),
                                  _t(lang, "add_machine")))
    elif snapshot:
        right = '<span class="top-note">%s</span>' % _t(
            lang, "snapshot_note",
            stamp="%s %s" % (i18n.date(stamp, lang), time.strftime("%H:%M", stamp)))
    else:
        right = '<span class="top-note">%s</span>' % _t(lang, "file_note")

    if snapshot or server:
        refresh = ""  # sunucu modunda yenilemeyi betik yapar; form acikken durur
    else:
        refresh = '<meta http-equiv="refresh" content="10">'

    return fill(load_template("dashboard.html"), {
        "LANG": lang,
        "LANG_CSS": _lang_css(lang),
        "TITLE_TAG": "(%d) Nöbet" % attention if attention else "Nöbet",
        "FAVICON": favicon_href(attention),
        "REFRESH": refresh,
        "HEAD": ('<meta name="nobet-token" content="%s">' % esc(server["token"])
                 if server else ""),
        "LOGO": LOGO_SVG,
        "CLOCK": _t(lang, "clock_one" if window_hours == 1 else "clock",
                    time=time.strftime("%H:%M", stamp), hours=window_hours),
        "TOPBAR_RIGHT": right,
        "SUMMARY": render_summary(rows, lang, bool(_hook_gap(hosts))) if rows else "",
        "NOTICE": render_hook_notice(
            hosts, "snapshot" if snapshot else "server" if server else "file", lang),
        "ATTENTION": render_attention(rows, lang),
        "TOOLBAR": render_toolbar(rows, hosts, bool(server), lang),
        "SESSIONS": render_table(rows, show_host, window_hours, lang),
        "AUTO": render_auto(auto_rows, show_host, lang, open_=not server),
        "HOSTS": render_hosts(hosts, bool(server), lang, all_rows),
        "DIALOG": (fill(load_template("hosts.html"), {
            "ADD_TITLE": _t(lang, "add_title"), "ADD_ALIAS": _t(lang, "add_alias"),
            "ADD_HELP": _t(lang, "add_help"), "BTN_CLOSE": _t(lang, "btn_close"),
            "BTN_TEST": _t(lang, "btn_test"), "BTN_ADD": _t(lang, "btn_add"),
        }) if server else ""),
        "SCRIPT": _script(lang) if server else "",
        "FOOTNOTE": _t(lang, "foot_snapshot" if snapshot else "foot_live"),
    })
