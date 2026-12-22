"""render modulunun testleri — bicimleme, kacis ve tema butunlugu."""

import re
import time
import unittest

from src import render
from src import scan


def record(**overrides):
    base = {
        "sid": "abcdef12-3456", "short": "abcdef12",
        "project": "C--Workspace-demo", "cwd": "C:\\Workspace\\demo",
        "title": "Ornek oturum", "last_prompt": "ornek gorev",
        "branch": "main", "mode": "auto",
        "messages": 12, "tokens": 250_000, "tools": {"Bash": 8, "Edit": 3},
        "idle_seconds": 90, "subagents": 0, "workflows": 0,
        "state": "idle", "state_label": "bosta",
    }
    base.update(overrides)
    return base


def summary_of(page):
    """Ozet blogu: baslik (cevap) + dokum satiri."""
    return page.split('<div class="summary">')[1].split("</div>")[0]


def rail_of(page):
    """Sol sutun: menu, durumlar, makineler."""
    return page.split('<aside class="rail">')[1].split("</aside>")[0]


def session_rows(page):
    """Ana tablodaki oturum satirlari (``<tr>`` acilisi dahil)."""
    table = page.split('id="sessions"')[1].split("</table>")[0]
    return re.findall(r"<tr id=.*?</tr>", table, re.S)


def board_script():
    """Pano betigi: ortak kod + pano koduna ait kaynak (sayfaya birlikte gomulur)."""
    return render.load_template("common.js") + render.load_template("board.js")


class FormatTests(unittest.TestCase):
    def test_formatTokens_millions_followLanguage(self):
        self.assertEqual("2,4M", render.format_tokens(2_417_000))
        self.assertEqual("2.4M", render.format_tokens(2_417_000, "en"))
        self.assertEqual("1M", render.format_tokens(1_000_000))

    def test_formatAge_underOneMinute_showsSeconds(self):
        self.assertEqual("45 sn", render.format_age(45))

    def test_formatAge_underOneHour_showsMinutes(self):
        self.assertEqual("12 dk", render.format_age(12 * 60 + 30))

    def test_formatAge_overOneHour_showsHoursAndMinutes(self):
        self.assertEqual("2 sa 05 dk", render.format_age(2 * 3600 + 5 * 60))

    def test_formatAge_exactHour_omitsMinutes(self):
        self.assertEqual("3 sa", render.format_age(3 * 3600))

    def test_formatTokens_underThousand_showsRawCount(self):
        self.assertEqual("840", render.format_tokens(840))

    def test_formatTokens_overThousand_showsRoundedThousands(self):
        self.assertEqual("250K", render.format_tokens(250_400))

    def test_esc_longText_isTruncatedWithEllipsis(self):
        out = render.esc("x" * 100, limit=10)
        self.assertEqual(10, len(out))
        self.assertTrue(out.endswith("…"))

    def test_esc_htmlInPrompt_isEscaped(self):
        # Son gorev metni kullanicidan gelir; panoya ham enjekte edilmemeli.
        out = render.esc('<script>alert("x")</script>')
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)

    def test_esc_multilinePrompt_collapsesWhitespace(self):
        self.assertEqual("bir iki", render.esc("bir\n\n   iki"))

    def test_projectLabel_withCwd_usesLeafDirectory(self):
        self.assertEqual("demo", render.project_label(record()))

    def test_projectLabel_withoutCwd_stripsDriverPrefixOnly(self):
        # Tireler korunur: "hello-world" bolunmemeli.
        self.assertEqual("Workspace-demo",
                         render.project_label(record(cwd=None)))

    def test_projectLabel_hyphenatedProjectName_isNotSplit(self):
        rec = record(cwd=None, project="C--Workspace-hello-world")
        self.assertEqual("Workspace-hello-world", render.project_label(rec))


class RenderRowTests(unittest.TestCase):
    def test_renderRow_waitingState_usesAttentionTone(self):
        html = render.render_row(record(state="waiting"))
        self.assertIn('data-group="attn"', html)
        self.assertIn("Seni bekliyor", html)

    def test_renderRow_closedState_usesFadedIdleTone(self):
        html = render.render_row(record(state="closed"))
        self.assertIn('data-group="closed"', html)
        self.assertIn("Kapandı", html)

    def test_renderRow_unknownState_fallsBackToIdleTone(self):
        html = render.render_row(record(state="beklenmedik"))
        self.assertIn('data-group="idle"', html)

    def test_renderRow_tokensBelowWindow_scalesLoadBar(self):
        html = render.render_row(record(tokens=250_000), context_window=1_000_000)
        self.assertIn("width:25%", html)

    def test_renderRow_tokensAboveWindow_clampsLoadBarAtFull(self):
        html = render.render_row(record(tokens=3_000_000), context_window=1_000_000)
        self.assertIn("width:100%", html)

    def test_renderRow_withChildren_showsChips(self):
        html = render.render_row(record(subagents=2, workflows=1))
        self.assertIn("2 alt ajan", html)
        self.assertIn("1 workflow", html)

    def test_renderRow_background_showsCountInBothLanguages(self):
        self.assertIn("1 arka plan işi", render.render_row(record(background=1)))
        self.assertIn("1 background task",
                      render.render_row(record(background=1), lang="en"))
        self.assertNotIn("m-bg", render.render_row(record(background=0)))
        self.assertNotIn("m-bg", render.render_row(record()))

    def test_renderRow_longTask_spanTitleAndRowId(self):
        rec = record(bg_long=2, bg_long_age=3900, bg_long_desc="Derleme <b>",
                     bg_long_id="blvf6", bg_long_started=1_793_528_909)
        tr = render.render_row(rec)
        self.assertIn('<span class="tag m-long" title="Derleme &lt;b&gt; · blvf6 · başlangıç ',
                      tr)
        self.assertIn("2 iş uzun sürüyor · 1 sa 05 dk</span>", tr)
        self.assertIn('id="s-abcdef12-3456"', tr)
        self.assertNotIn("<b>", tr)
        en = render.render_row(rec, lang="en")
        self.assertIn("2 long-running · 1 h 05 min", en)
        self.assertIn("· started ", en)

    def test_renderRow_longTaskWithoutDesc_titleStartsWithId(self):
        rec = record(bg_long=1, bg_long_age=2000, bg_long_id="x1", bg_long_started=0)
        self.assertIn('title="x1 · başlangıç ', render.render_row(rec))

    def test_renderRow_longTaskUnrepresentableStart_fallsBack(self):
        # localtime bu degerde OverflowError/OSError atar; satir yine cizilmeli.
        rec = record(bg_long=1, bg_long_age=2000, bg_long_id="x1", bg_long_started=10 ** 30)
        self.assertIn("başlangıç ?", render.render_row(rec))

    def test_renderRow_noLongTask_noSpan(self):
        self.assertNotIn("m-long", render.render_row(record(bg_long=0)))
        self.assertNotIn("m-long", render.render_row(record()))

    def test_notes_longTask_linksToRowAndEscapesTitle(self):
        rec = record(bg_long=1, bg_long_age=7200, title="<b>x</b>")
        html = render.render_notes([rec], [])
        self.assertIn('<a class="long" href="#s-abcdef12-3456">', html)
        self.assertIn("arka plan işi 2 sa sürüyor", html)
        self.assertNotIn("<b>", html)
        self.assertIn("background task running for 2 h", render.render_notes([rec], [], "en"))
        self.assertEqual("", render.render_notes([record()], []))
        self.assertNotIn('class="long"', render.render([record()]))
        for kwargs in ({}, {"snapshot": True}, {"server": {"token": "t"}}):
            self.assertIn('class="long"', render.render([rec], **kwargs))

    def test_stateLabels_useTurkishCapitals(self):
        labels = {meta[0] for meta in render.STATE_META.values()}
        self.assertEqual({"İzin bekliyor", "Seni bekliyor", "Çalışıyor",
                          "Yeniden başladı", "Bitirdi", "Boşta", "Kapandı"}, labels)

    def test_renderRow_topThreeToolsOnly(self):
        html = render.render_row(record(tools={"Read": 88, "Edit": 42, "Bash": 31,
                                               "Grep": 5}))
        self.assertIn("Read 88 · Edit 42 · Bash 31", html)
        self.assertNotIn("Grep", html)

    def test_renderRow_contextCell_showsPercentAndExactTokensOnHover(self):
        html = render.render_row(record(tokens=412_000))
        self.assertIn('<span class="ctx-num">%41</span>', html)
        self.assertIn('title="412,000 token / 1M pencere"', html)

    def test_renderRow_hostTextOnlyWhenShown(self):
        rec = record(host="devbox")
        self.assertIn('data-host="devbox"', render.render_row(rec))
        self.assertNotIn(">devbox", render.render_row(rec))
        self.assertIn('<span class="two-sub">devbox · main</span>',
                      render.render_row(rec, show_host=True))

    def test_renderRow_narrowScreenItems_carryHiddenColumns(self):
        html = render.render_row(record(messages=12, host="devbox"), show_host=True)
        meta = html.split('class="t-meta"')[1].split("</td>")[0]
        for text in ("demo", "devbox", "main", "12 mesaj"):
            self.assertIn("<span>%s</span>" % text, meta)

    def test_renderRow_activityNote_hasMessagesToolsAndId(self):
        html = render.render_row(record(messages=12))
        self.assertIn('<span class="p-note">12 mesaj · Bash 8 · Edit 3 · abcdef12</span>', html)

    def test_renderRow_onlyWaitingRowsCarryLiveCounter(self):
        self.assertIn('data-wait="420">7 dk</span>',
                      render.render_row(record(state="waiting", idle_seconds=420)))
        self.assertNotIn("data-wait", render.render_row(record(state="running")))

    def test_renderRow_contextNearlyFull_isMarked(self):
        self.assertIn('class="ctx is-high"', render.render_row(record(tokens=800_000)))
        self.assertIn('class="ctx"', render.render_row(record(tokens=790_000)))

    def test_renderRow_narrowProject_isEscaped(self):
        html = render.render_row(record(cwd=None, project="C--<b>x"))
        meta = html.split('class="t-meta"')[1].split("</td>")[0]
        self.assertNotIn("<b>", meta)
        self.assertIn("&lt;b&gt;", meta)

    def test_renderRow_noPlaceholderRemains(self):
        html = render.render_row(record())
        self.assertEqual([], re.findall(r"\{\{[A-Z_]+\}\}", html))


class PulseTests(unittest.TestCase):
    """Hareket seridi: ortak saat ekseni, sag kenar simdi."""

    @staticmethod
    def pulse(*slots):
        return "".join(slots.count(i) and "4" or "0" for i in range(scan.PULSE_SLOTS))

    def test_span_recentActivityOnly_zoomsIn(self):
        last = scan.PULSE_SLOTS - 1
        self.assertEqual(scan.PULSE_SLOTS // 6, render.pulse_span([record(pulse=self.pulse(last))]))
        self.assertEqual(scan.PULSE_SLOTS // 2,
                         render.pulse_span([record(pulse=self.pulse(last)),
                                            record(pulse=self.pulse(last - 50))]))
        self.assertEqual(scan.PULSE_SLOTS, render.pulse_span([record(pulse=self.pulse(0))]))

    def test_span_noActivityData_showsWholeWindow(self):
        for rows in ([], [record()], [record(pulse="")]):
            self.assertEqual(scan.PULSE_SLOTS, render.pulse_span(rows))

    def test_pulse_drawsOneBarPerBusySlot(self):
        last = scan.PULSE_SLOTS - 1
        html = render.render_pulse(record(pulse=self.pulse(last, last - 3)), span=24)
        self.assertEqual(2, html.count("M"))
        self.assertIn("M232 ", html)  # son dilim en sagda

    def test_pulse_missingData_drawsNothing(self):
        self.assertEqual("", render.render_pulse(record()))

    def test_pulse_waiting_drawsTheWaitUpToNow(self):
        html = render.render_pulse(record(state="waiting", idle_seconds=3600), window_hours=12)
        self.assertIn('<i class="p-wait" style="width:8.33%"></i>', html)
        self.assertNotIn("p-wait", render.render_pulse(record(state="done", idle_seconds=3600)))

    def test_axis_ticksAreRoundLocalHoursInsideTheWindow(self):
        now = 1_766_398_500
        ticks = render._axis_ticks(now, 12 * 3600)
        self.assertTrue(2 <= len(ticks) <= 5)
        for at, tick in ticks:
            self.assertTrue(0 < at < 100)
            self.assertEqual((0, 0), time.localtime(tick)[4:6])

    def test_axis_everyWindowSetting_hasFewTicks(self):
        for hours in (1, 2, 6, 24, 72, 168):
            for share in (1 / 6, 1):
                ticks = render._axis_ticks(1_766_398_500, hours * 3600 * share)
                self.assertTrue(1 <= len(ticks) <= 6, (hours, share, len(ticks)))

    def test_table_axisEndsWithNow(self):
        self.assertIn("<b>şimdi</b>", render.render([record()]))
        self.assertIn("<b>now</b>", render.render([record()], lang="en"))


class FillTests(unittest.TestCase):
    def test_fill_valueHoldsPlaceholderText_staysVerbatim(self):
        out = render.fill("{{A}}|{{B}}", {"A": "{{B}}", "B": "x"})
        self.assertEqual("{{B}}|x", out)

    def test_fill_unknownField_isKept(self):
        self.assertEqual("{{YOK}} ok", render.fill("{{YOK}} {{A}}", {"A": "ok"}))

    def test_fill_backslashInValue_isNotInterpreted(self):
        out = render.fill("{{A}}", {"A": r"C:\yeni\1\g<0>"})
        self.assertEqual(r"C:\yeni\1\g<0>", out)

    def test_renderRow_titleLooksLikeField_staysVerbatim(self):
        html = render.render_row(record(title="{{TOKENS_RAW}}", tokens=250_000))
        self.assertIn("{{TOKENS_RAW}}", html)
        self.assertEqual(1, html.count("250,000"))

    def test_renderRow_backslashPaths_areNotMangled(self):
        html = render.render_row(record(
            cwd=r"C:\yeni\1", title=r"C:\yeni\1\g<0>", project="C--yeni-1"))
        self.assertIn(r"C:\yeni\1\g&lt;0&gt;", html)
        self.assertNotIn("\x01", html)


class RenderTests(unittest.TestCase):
    def test_render_noSessions_showsEmptyState(self):
        html = render.render([], window_hours=12)
        self.assertIn("Son 12 saatte açılmış bir oturum yok", html)

    def test_render_mixedStates_countsStateList(self):
        rows = [record(state="waiting"), record(state="running"),
                record(state="idle"), record(state="done")]
        html = render.render(rows)
        self.assertIn("1 oturum seni bekliyor", summary_of(html))
        for label in ("Bekleyen", "Çalışan", "Biten", "Boşta"):
            self.assertIn("%s<i>1</i>" % label, rail_of(html))
        self.assertIn("Tümü<i>4</i>", rail_of(html))

    def test_render_closedAndRestarted_joinExistingGroups(self):
        # Sayilarin toplami satir sayisini tutmali: yeni durumlar da mevcut gruplara girer.
        html = render.render([record(state="restarted"), record(state="closed")])
        self.assertIn("Bekleyen<i>0</i>", rail_of(html))
        self.assertIn("Çalışan<i>1</i>", rail_of(html))
        self.assertIn("Kapanan<i>1</i>", rail_of(html))

    def test_render_default_includesAutoRefresh(self):
        self.assertIn('http-equiv="refresh"', render.render([]))

    def test_render_snapshot_omitsAutoRefresh(self):
        html = render.render([], snapshot=True)
        self.assertNotIn('http-equiv="refresh"', html)
        self.assertIn("anlık görüntüdür", html)

    def test_render_noPlaceholderRemains(self):
        html = render.render([record()])
        self.assertEqual([], re.findall(r"\{\{[A-Z_]+\}\}", html))

    def test_render_summary_isThePageHeading(self):
        html = render.render([record(state="permission"), record(state="running")])
        self.assertIn('<h1 class="sum-head">1 oturum seni bekliyor</h1>', html)
        for page in (html, render.render([]), render.render([record(state="idle")])):
            self.assertEqual(1, page.count("<h1"))

    def test_render_summary_longestWait_isTheOldestWaitingSession(self):
        html = render.render([record(state="permission", idle_seconds=60),
                              record(state="waiting", idle_seconds=420),
                              record(state="idle", idle_seconds=9000)])
        self.assertIn("En uzun bekleyen <b>7 dk</b>", summary_of(html))

    def test_render_summary_nothingWaiting_saysSoWithoutAmber(self):
        html = render.render([record(state="running")])
        summary = summary_of(html)
        self.assertIn("Seni bekleyen yok", summary)
        self.assertTrue(summary.lstrip().startswith(
            '<h1 class="sum-head">Seni bekleyen yok</h1>'))
        self.assertNotIn("s-perm", html.split("</style>")[1])
        self.assertNotIn("s-wait", html.split("</style>")[1])

    def test_render_summary_someoneWaiting_hasNoCalmNote(self):
        html = render.render([record(state="waiting")])
        self.assertNotIn("Seni bekleyen yok", html)

    def test_render_summary_showsContextAndChildren(self):
        html = render.render([record(tokens=500_000, subagents=3, workflows=1),
                              record(tokens=458_000)])
        self.assertIn("Toplam bağlam <b>958K</b>", html)
        self.assertIn("<b>3</b> alt ajan", html)
        self.assertIn("<b>1</b> workflow", html)

    def test_render_waiting_titleAndFaviconCarryCount(self):
        html = render.render([record(state="permission"), record(state="waiting"),
                              record(state="idle")])
        self.assertIn("<title>(2) Nöbet</title>", html)
        self.assertIn("%23F59E0B", html)  # isaretin tamami yanar

    def test_render_nothingWaiting_plainTitleAndFavicon(self):
        html = render.render([record(state="running")])
        self.assertIn("<title>Nöbet</title>", html)
        self.assertNotIn("%23F59E0B", html)

    def test_render_waitingSession_isListedOnceInAmberRow(self):
        html = render.render([record(state="waiting", title="Bekleyen iş")])
        self.assertEqual(1, html.count(">Bekleyen iş</strong>"))
        self.assertIn('class="s-wait"', session_rows(html)[0])
        css = render.load_template("style.css")
        self.assertIn(".s-perm td, .s-wait td { background: var(--lamp-soft);", css)

    def test_render_waitingRows_comeFirst_permissionOnTop(self):
        html = render.render([record(state="running", title="ucuncu"),
                              record(state="waiting", title="ikinci"),
                              record(state="permission", title="birinci")])
        order = [re.search(r">(\w+)</strong>", tr).group(1) for tr in session_rows(html)]
        self.assertEqual(["birinci", "ikinci", "ucuncu"], order)

    def test_render_rowsCarryGroupAndHostAttributes(self):
        html = render.render([record(state="permission", host="devbox"),
                              record(state="closed", host="laptop")])
        self.assertIn('data-group="attn" data-host="devbox"', html)
        self.assertIn('data-group="closed" data-host="laptop"', html)

    def test_render_hostName_onlyWithMoreThanOneMachine(self):
        rows = [record(host="laptop")]
        self.assertNotIn(">laptop", session_rows(render.render(rows, hosts=[LOCAL]))[0])
        self.assertIn(">laptop", session_rows(render.render(rows, hosts=[LOCAL, REMOTE]))[0])

    def test_render_noExternalUrls(self):
        # Snapshot cevrimdisi acilir: harici font/CDN/ag kaynagi olmamali.
        pages = (render.render([record(state="waiting")], hosts=[LOCAL, REMOTE, DOWN],
                               server={"token": "t"}),
                 render.render([record()], snapshot=True))
        for html in pages:
            self.assertNotIn("http://", html)
            self.assertNotIn("https://", html)
            self.assertNotIn("fonts.googleapis", html)

    def test_render_document_startsWithDoctypeAndCharset(self):
        html = render.render([])
        self.assertTrue(html.startswith('<!doctype html>\n<html lang="tr">'))
        self.assertIn('<meta charset="utf-8">', html)
        self.assertIn('name="viewport"', html)

    def test_render_emptyState_hasHint(self):
        html = render.render([])
        self.assertIn("Claude Code&#x27;da bir oturum açtığında", html.replace(
            "Claude Code'da", "Claude Code&#x27;da"))
        self.assertNotIn("<table", html)

    def test_render_fileMode_hasNoFilterBarOrButtons(self):
        html = render.render([record()], hosts=[LOCAL, REMOTE])
        self.assertNotIn("data-filter", html)
        self.assertNotIn("<button", html)

    def test_render_serverMode_hasStateAndMachineFilters(self):
        html = render.render([record(state="waiting", host="laptop"),
                              record(state="idle", host="devbox")],
                             hosts=[LOCAL, REMOTE], server={"token": "t"})
        rail = rail_of(html)
        self.assertRegex(rail, r'<button[^>]*data-filter="all"[^>]*>.*?Tümü<i>2</i></button>')
        self.assertRegex(rail, r'<button[^>]*data-filter="attn"[^>]*>.*?Bekleyen<i>1</i></button>')
        self.assertIn('data-host-filter=""', rail)
        self.assertRegex(rail, r'data-host-filter="devbox"[^>]*>.*?devbox</span>.*?<i>1</i>')

    def test_render_serverMode_singleMachineIsNotAFilter(self):
        html = render.render([record()], hosts=[LOCAL], server={"token": "t"})
        self.assertNotIn("data-host-filter=", rail_of(html))
        self.assertIn("laptop", rail_of(html))

    def test_render_downMachine_warningLinksToMachinesSection(self):
        for server in (None, {"token": "t"}):
            html = render.render([record()], hosts=[LOCAL, DOWN], server=server)
            self.assertIn('<a class="down" href="#makineler">', html)
            self.assertIn("buildbox erişilemedi · 45 sn sonra tekrar", html)
            self.assertIn('id="makineler"', html)

    def test_render_downMachine_scriptInErrorLabelAndTitleIsEscaped(self):
        down = dict(DOWN, label="<script>x()</script>",
                    error="<script>alert(1)</script>")
        html = render.render([record(state="waiting", title="<script>t()</script>")],
                             hosts=[LOCAL, down], server={"token": "t"})
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<script>x()", html)
        self.assertNotIn("<script>t()", html)
        self.assertEqual(1, html.count("<script>"))  # yalnizca sunucu betigi

    def test_render_serverMode_hookButtonLivesInNoticeNotRail(self):
        html = render.render([], hosts=[LOCAL], server={"token": "t"})
        self.assertNotIn("install-hook", rail_of(html))
        self.assertIn('data-action="open-add"', rail_of(html))
        self.assertIn('href="/ayarlar#makineler"', rail_of(html))
        notice = re.search(r'<section class="notice".*?</section>', html, re.S).group(0)
        self.assertIn('data-action="install-hook" data-alias="local"', notice)

    def test_render_snapshot_showsTimestampAndNoButtons(self):
        html = render.render([record()], snapshot=True, now=0, hosts=[LOCAL])
        self.assertIn("anlık görüntü · ", html)
        self.assertNotIn("<button", html)

    def test_render_fileMode_showsRefreshNote(self):
        self.assertIn("sn&#x27;de bir yenilenir", render.render([]).replace(
            "sn'de", "sn&#x27;de"))

    def test_render_everyColorTokenIsDefinedOnBareRoot(self):
        """Yalnizca media/[data-theme] icinde tanimlanan renk, temasiz gorunumde
        uygulanmaz ve sayfa bir temanin metnini digerinin zemininde gosterir."""
        html = render.render([record()])
        bare_root = re.search(r":root \{(.*?)\n  \}", html, re.S).group(1)
        defined = set(re.findall(r"--([a-z-]+):", bare_root))
        used = set(re.findall(r"var\(--([a-z-]+)\)", html))

        # --tone ve --tone-bg satir siniflarindan gelir, kokte tanimli degildir.
        missing = used - defined - {"tone", "tone-bg"}
        self.assertEqual(set(), missing)

    def test_render_bodyPaintsExplicitBackground(self):
        # Saydam body, host'un temasini odunc alir.
        html = render.render([])
        body_rule = re.search(r"\n  body \{(.*?)\n  \}", html, re.S).group(1)
        self.assertIn("background: var(--frame)", body_rule)

    def test_render_tagsAreBalanced(self):
        html = render.render([record(), record(state="waiting")])
        for tag in ("div", "table", "tr", "td", "section", "span", "p", "ul", "li"):
            opened = len(re.findall(r"<%s[ >]" % tag, html))
            closed = len(re.findall(r"</%s>" % tag, html))
            self.assertEqual(opened, closed, "%s dengesiz" % tag)


LOCAL = {"alias": "local", "label": "laptop", "local": True, "ok": True,
         "count": 2, "ms": 40, "hook": False}
REMOTE = {"alias": "devbox", "label": "devbox", "ok": True, "count": 14,
          "ms": 320, "hook": False, "hostname": "devbox"}
DOWN = {"alias": "buildbox", "label": "buildbox", "ok": False,
        "error": "ssh: connect to host buildbox port 22: timed out", "retry_in": 45}


class HostRenderTests(unittest.TestCase):
    def test_formatMs_underSecond_showsMilliseconds(self):
        self.assertEqual("320 ms", render.format_ms(320))

    def test_formatMs_overSecond_usesTurkishDecimalComma(self):
        self.assertEqual("1,7 sn", render.format_ms(1700))

    def test_render_onlyLocalMachine_isUnchangedFromSingleMachineView(self):
        # Uzak makine eklenmemisse pano bugunku haliyle ayni kalmali.
        rows = [record(host="laptop")]
        self.assertEqual(render.render(rows, now=0),
                         render.render(rows, now=0, hosts=[dict(LOCAL, hook=True)]))

    def test_render_multipleMachines_listsThemAndRowHost(self):
        html = render.render([record(host="devbox")], hosts=[LOCAL, REMOTE, DOWN])
        rail = rail_of(html)
        self.assertIn('id="makineler"', rail)
        self.assertRegex(rail, r'laptop</span><span class="v-note">hook yok</span><i>0</i>')
        self.assertRegex(rail, r'buildbox</span><span class="v-note">erişilemedi</span><i>—</i>')
        self.assertIn('<span class="two-sub">devbox · main</span>', html)

    def test_hostsTable_showsConnectionCountAndHook(self):
        html = render.render_hosts([LOCAL, REMOTE, DOWN])
        self.assertIn("bağlı · 320 ms", html)
        self.assertIn("bu makine", html)
        self.assertIn('<td class="num">14</td>', html)
        self.assertIn("erişilemedi · 45 sn sonra tekrar", html)
        self.assertIn(">yok<", html)

    def test_render_downMachine_errorIsEscapedInTitle(self):
        down = dict(DOWN, error='<img src=x onerror="alert(1)">')
        html = render.render([], hosts=[LOCAL, down])
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)

    def test_render_hostLabel_isEscaped(self):
        html = render.render([record(host="<b>x</b>")], hosts=[LOCAL, REMOTE])
        self.assertNotIn("<b>x</b>", html)

    def test_render_fileMode_hasNoButtonsOrScript(self):
        html = render.render([record()], hosts=[LOCAL, REMOTE])
        self.assertNotIn("<script", html)
        self.assertNotIn("data-action", html)
        self.assertIn('http-equiv="refresh"', html)

    def test_hostsTable_serverMode_showsHookState(self):
        partial = dict(REMOTE, hook_missing=["PreCompact"])
        hosts = [dict(LOCAL, hook=True), partial]
        html = render.render_hosts(hosts, server=True)
        self.assertIn(">kurulu<", html)
        self.assertIn(">eksik<", html)
        self.assertNotIn(">yok<", html)
        self.assertIn("hook eksik", rail_of(render.render([], hosts=hosts)))

    def test_hostsTable_missingHook_isNeutralNotAmber(self):
        html = render.render_hosts([LOCAL, REMOTE], server=True)
        self.assertIn('class="h-hook is-missing"', html)
        rule = re.search(r"\.h-hook\.is-missing \{(.*?)\}",
                         render.load_template("style.css")).group(1)
        self.assertNotIn("lamp", rule)
        self.assertIn("var(--mute)", rule)

    def test_render_serverMode_addsTokenDialogAndScript(self):
        html = render.render([record()], hosts=[LOCAL], server={"token": "abc123"})
        self.assertIn('name="nobet-token" content="abc123"', html)
        self.assertIn('data-action="open-add"', html)
        self.assertIn('id="add-host"', html)
        self.assertIn("<script>", html)
        self.assertNotIn('http-equiv="refresh"', html)  # yenilemeyi betik yapar

    def test_hostsTable_serverMode_offersHookInstallAndRemove(self):
        html = render.render_hosts([LOCAL, REMOTE], server=True)
        self.assertIn('data-action="install-hook" data-alias="local"', html)
        self.assertIn('data-action="install-hook" data-alias="devbox"', html)
        self.assertIn('data-action="remove" data-alias="devbox"', html)
        self.assertNotIn('data-action="remove" data-alias="local"', html)

    def test_render_snapshot_ignoresServerMode(self):
        html = render.render([], hosts=[LOCAL, REMOTE], server={"token": "t"},
                             snapshot=True)
        self.assertNotIn("<script", html)
        self.assertNotIn("nobet-token", html)

    def test_render_serverMode_noPlaceholderAndBalancedTags(self):
        html = render.render([record(host="devbox"), record(state="waiting")],
                             hosts=[LOCAL, REMOTE, DOWN], server={"token": "t"})
        self.assertEqual([], re.findall(r"\{\{[A-Z_]+\}\}", html))
        for tag in ("div", "table", "tr", "td", "section", "span", "p", "dialog",
                    "form", "button", "ul", "li", "select"):
            opened = len(re.findall(r"<%s[ >]" % tag, html))
            closed = len(re.findall(r"</%s>" % tag, html))
            self.assertEqual(opened, closed, "%s dengesiz" % tag)

    def test_render_serverMode_colorTokensStillDefinedOnBareRoot(self):
        html = render.render([], hosts=[LOCAL, REMOTE], server={"token": "t"})
        bare_root = re.search(r":root \{(.*?)\n  \}", html, re.S).group(1)
        defined = set(re.findall(r"--([a-z-]+):", bare_root))
        used = set(re.findall(r"var\(--([a-z-]+)\)", html))
        self.assertEqual(set(), used - defined - {"tone", "tone-bg"})


class HookNoticeTests(unittest.TestCase):
    PARTIAL = dict(REMOTE, hook_missing=["SessionEnd", "PreCompact"])
    OK_LOCAL = dict(LOCAL, hook=True)
    SERVER = {"token": "t"}

    @staticmethod
    def notice(html):
        found = re.search(r'<section class="notice".*?</section>', html, re.S)
        return found.group(0) if found else ""

    def test_notice_serverMode_hasButtonAndNoCommand(self):
        notice = self.notice(render.render([], hosts=[LOCAL, REMOTE], server=self.SERVER))
        self.assertIn('id="hook-notice"', notice)
        self.assertIn('aria-labelledby="hook-notice-title"', notice)
        self.assertIn('<h2 class="notice-title" id="hook-notice-title">', notice)
        self.assertIn("Hook eksik: bekleyen oturumlar görünmeyebilir", notice)
        self.assertIn("Hook olmadan pano", notice)
        self.assertIn('data-action="install-hook" data-alias="local"', notice)
        self.assertIn('data-action="install-hook" data-alias="devbox"', notice)
        self.assertNotIn("python -m src", notice)

    def test_notice_fileMode_hasCommandAndNoButton(self):
        notice = self.notice(render.render([], hosts=[LOCAL, REMOTE]))
        self.assertIn("Kurmak için <code>python -m src install</code>", notice)
        self.assertIn("<code>python -m src install --host devbox</code>", notice)
        self.assertNotIn("<button", notice)
        self.assertIn("Hook olmadan pano", notice)

    def test_notice_snapshot_hasNeitherButtonNorCommandNorBody(self):
        notice = self.notice(render.render([], snapshot=True, hosts=[LOCAL, REMOTE],
                                           server=self.SERVER))
        self.assertIn("laptop", notice)
        self.assertNotIn("<button", notice)
        self.assertNotIn("<code>", notice)
        self.assertNotIn("Hook olmadan pano", notice)

    def test_notice_noneAndPartial_showTheirOwnText(self):
        notice = self.notice(render.render([], hosts=[LOCAL, self.PARTIAL]))
        self.assertIn("kurulu değil", notice)
        self.assertIn("eksik: SessionEnd, PreCompact", notice)
        self.assertIn("Nöbet güncellendi, yeniden kurulmalı", notice)

    def test_notice_allComplete_noNoticeAndPageIsUnchanged(self):
        done = [self.OK_LOCAL, dict(REMOTE, hook=True)]
        html = render.render([record()], hosts=done)
        self.assertEqual("", self.notice(html))
        self.assertNotIn("{{NOTICE}}", html)
        self.assertNotIn("hook-notice", html.split("</style>")[1])

    def test_notice_withoutHosts_noNotice(self):
        self.assertEqual("", self.notice(render.render([record()])))

    def test_notice_unreachableMachine_isNotListed(self):
        notice = self.notice(render.render([], hosts=[self.OK_LOCAL, DOWN]))
        self.assertEqual("", notice)
        notice = self.notice(render.render([], hosts=[LOCAL, DOWN]))
        self.assertNotIn("buildbox", notice)

    def test_notice_machineNameIsEscaped(self):
        evil = dict(REMOTE, label="<b>x</b>", alias="dev<i>")
        for server in (None, self.SERVER):
            notice = self.notice(render.render([], hosts=[self.OK_LOCAL, evil],
                                               server=server))
            self.assertNotIn("<b>x</b>", notice)
            self.assertNotIn("dev<i>", notice)
            self.assertIn("&lt;b&gt;x&lt;/b&gt;", notice)

    def test_notice_english_isEnglish(self):
        notice = self.notice(render.render([], hosts=[LOCAL, self.PARTIAL], lang="en"))
        self.assertIn("Hook missing: waiting sessions may not show", notice)
        self.assertIn("incomplete: SessionEnd, PreCompact", notice)
        self.assertIn("To install", notice)
        self.assertNotRegex(notice.replace("Nöbet", ""), "[çğıöşüÇĞİÖŞÜ]")

    def test_summary_noWaitingAndHookGap_saysBlind(self):
        html = render.render([record()], hosts=[LOCAL])
        self.assertIn('<a class="is-blind" href="#hook-notice">'
                      'Bekleyen görünmüyor (hook eksik)</a>', html)
        self.assertNotIn("Seni bekleyen yok", html)

    def test_summary_noWaitingAndHooked_saysCalm(self):
        html = render.render([record()], hosts=[self.OK_LOCAL])
        self.assertIn("Seni bekleyen yok", html)
        self.assertNotIn("Bekleyen görünmüyor", html)

    def test_summary_waitingExists_countStaysEvenWithHookGap(self):
        html = render.render([record(state="waiting")], hosts=[LOCAL])
        self.assertIn("seni bekliyor", html)
        self.assertNotIn("Bekleyen görünmüyor", html)

    def test_summary_englishBlind(self):
        html = render.render([record()], hosts=[LOCAL], lang="en")
        self.assertIn("Can&#x27;t see waiting sessions (hook missing)", html)

    def test_hostsTable_noneAndPartialCells_sameInBothModes(self):
        for server in (False, True):
            html = render.render_hosts([LOCAL, self.PARTIAL], server=server)
            self.assertIn(">yok<", html)
            self.assertIn(">eksik<", html)

    def test_notice_cssHasNoSideStripe(self):
        html = render.render([], hosts=[LOCAL])
        rule = re.search(r"\n  \.notice \{(.*?)\}", html, re.S).group(1)
        self.assertNotIn("border-left", rule)
        # Amber yalniz "seni bekliyor" demek (DESIGN.md); uyari notr zemin + kirmizi.
        self.assertNotIn("lamp", rule)
        self.assertIn("var(--hover)", rule)

    def test_warnings_doNotUseAmber(self):
        html = render.render([], hosts=[LOCAL])
        for selector in (r"\.is-blind", r"\.notice-title", r"\.notice-state",
                         r"\.down, \.long", r"\.tag\.m-long", r"\.stale",
                         r"\.ctx\.is-high \.ctx-bar i"):
            rule = re.search(r"\n  %s \{(.*?)\}" % selector, html, re.S).group(1)
            self.assertNotIn("lamp", rule, selector)


class NotifyRenderTests(unittest.TestCase):
    EVIL = '"><img src=x onerror=1>'

    def test_serverMode_hasHiddenNotifyToggle(self):
        html = render.render([record()], server={"token": "t"})
        self.assertRegex(html, r'<button[^>]*id="notify-toggle"[^>]*\bhidden\b')
        self.assertIn('data-action="toggle-notify"', html)

    def test_fileAndSnapshotMode_haveNoNotifyToggleOrScript(self):
        for kwargs in ({}, {"snapshot": True}):
            html = render.render([record(state="waiting")], **kwargs)
            self.assertNotIn("notify-toggle", html)
            self.assertNotIn("showNotification", html)

    def test_waitingRow_carriesEverythingTheNotificationNeeds(self):
        html = render.render([record(state="permission", title="Baslik", last_prompt="gorev"),
                              record(state="running")], server={"token": "t"})
        first, second = session_rows(html)
        self.assertIn('data-sid="abcdef12-3456" data-state="permission" '
                      'data-title="Baslik" data-task="gorev"', first)
        self.assertIn('data-group="attn"', first)
        self.assertNotIn("data-title", second)
        self.assertIn('#sessions tr[data-group="attn"]', board_script())

    def test_waitingRow_escapesAttributeValues(self):
        html = render.render([record(state="waiting", title=self.EVIL,
                                     last_prompt=self.EVIL, host=self.EVIL)])
        row = session_rows(html)[0]
        self.assertNotIn('"><img', row)
        self.assertIn('data-title="&quot;&gt;&lt;img src=x onerror=1&gt;"', row)

    def test_attentionRow_taskLimitedTo120(self):
        html = render.render([record(state="waiting", last_prompt="a" * 300)])
        value = re.search(r'data-task="([^"]*)"', html).group(1)
        self.assertLessEqual(len(value), 120)

    def test_serveScript_containsNotificationLogic(self):
        script = board_script()
        self.assertIn("showNotification", script)
        self.assertIn("nobet-notified", script)


class AutoSessionTests(unittest.TestCase):
    HOSTS = [{"alias": "local", "label": "pc1", "ok": True, "local": True, "count": 17,
              "hook": True},
             {"alias": "x", "label": "pc2", "ok": True, "count": 1, "hook": True}]

    def rows(self):
        return [record(sid="user1", short="user1", host="pc1", origin="user",
                       entrypoint="cli", state="waiting", tokens=1000),
                record(sid="auto1", short="auto1", host="pc1", origin="auto",
                       entrypoint="sdk-py", state="waiting", tokens=7000,
                       title="Otomatik baslik", bg_long=1, bg_long_age=9999,
                       background=1, subagents=3)]

    def test_autoRow_excludedFromUserSurfaces(self):
        page = render.render(self.rows(), server={"token": "t"})
        self.assertEqual(1, page.count('id="sessions"'))
        main = page.split('id="sessions"')[1].split('id="otomatik"')[0]
        self.assertIn("user1", main)
        self.assertNotIn("auto1", main)
        self.assertEqual(1, sum('data-group=\"attn\"' in tr for tr in session_rows(page)))
        self.assertIn("<title>(1) Nöbet</title>", page)
        summary = summary_of(page)
        self.assertIn("1 oturum seni bekliyor", summary)
        self.assertIn("<b>1K</b>", summary)
        self.assertNotIn("<b>3</b>", summary)
        self.assertNotIn('class="long"', page)
        self.assertNotIn("Otomatik baslik</strong></td>", main)
        self.assertIn("Tümü<i>1</i>", rail_of(page))
        self.assertIn('id="otomatik"', page)
        self.assertIn("auto1", page.split('id="otomatik"')[1])

    def test_noAuto_noSection(self):
        page = render.render([self.rows()[0]])
        self.assertNotIn('id="otomatik"', page)
        self.assertNotIn('class="auto"', page)

    def test_openState_byMode(self):
        rows = self.rows()
        self.assertNotRegex(render.render(rows, server={"token": "t"}),
                            r'<details class="auto" id="otomatik" open')
        self.assertIn('id="otomatik" open', render.render(rows))
        self.assertIn('id="otomatik" open', render.render(rows, snapshot=True))

    def test_onlyAuto_mainTableEmpty(self):
        page = render.render([self.rows()[1]])
        self.assertIn('class="empty"', page)
        self.assertIn('id="otomatik"', page)

    def test_originSpan_escaped(self):
        row = self.rows()[1]
        row["entrypoint"] = "sdk<b>"
        self.assertIn('<span class="tag m-origin">sdk&lt;b&gt;</span>', render.render([row]))

    def test_hostsCell_showsAutoCount(self):
        rows = [record(sid="u%d" % i, host="pc1", origin="user") for i in range(7)]
        rows += [record(sid="a%d" % i, host="pc1", origin="auto") for i in range(10)]
        tr = render.render_hosts(self.HOSTS, True, "tr", rows)
        self.assertIn("7 · +10 otomatik", tr)
        en = render.render_hosts(self.HOSTS, True, "en", rows)
        self.assertIn("7 · +10 automated", en)
        self.assertIn('<td class="num">1</td>', tr)
        self.assertIn('<td class="num">17</td>', render.render_hosts(self.HOSTS, True))

    def test_serveScript_scopesFilterAndRemembersAuto(self):
        script = board_script()
        self.assertIn('querySelectorAll("#sessions tr[data-group]")', script)
        self.assertIn("nobet-auto-open", script)

    def test_english_page_hasNoTurkish(self):
        page = render.render(self.rows(), server={"token": "t"}, lang="en")
        self.assertIn("Automated sessions", page)
        self.assertNotIn("Otomatik oturumlar", page)


class AutoModeTests(unittest.TestCase):
    HOSTS = AutoSessionTests.HOSTS

    def rows(self):
        return AutoSessionTests.rows(self)

    def test_main_autoRowsBehaveLikeUserRows(self):
        page = render.render(self.rows(), server={"token": "t"}, auto_mode="main",
                             hosts=self.HOSTS)
        self.assertNotIn('id="otomatik"', page)
        table = page.split('id="sessions"')[1]
        self.assertIn("auto1", table)
        self.assertEqual(2, sum('data-group=\"attn\"' in tr for tr in session_rows(page)))
        self.assertIn("<title>(2) Nöbet</title>", page)
        summary = summary_of(page)
        self.assertIn("2 oturum seni bekliyor", summary)
        self.assertIn("<b>8K</b>", summary)
        self.assertIn('class="long"', page)
        self.assertIn("Tümü<i>2</i>", rail_of(page))
        self.assertIn('<span class="tag m-origin">sdk-py</span>', page)
        self.assertNotRegex(page, r"\+\d+ otomatik")  # Makineler hucresinde "+N" yok

    def test_hidden_autoRowsNowhere(self):
        page = render.render(self.rows(), server={"token": "t"}, auto_mode="hidden")
        self.assertNotIn("auto1", page)
        self.assertNotIn("Otomatik baslik", page)
        self.assertNotIn('id="otomatik"', page)
        self.assertEqual(1, sum('data-group=\"attn\"' in tr for tr in session_rows(page)))
        self.assertIn("<title>(1) Nöbet</title>", page)
        summary = summary_of(page)
        self.assertIn("<b>1K</b>", summary)
        self.assertNotIn('class="long"', page)
        self.assertIn("Tümü<i>1</i>", rail_of(page))

    def test_hidden_hostsCellDropsAutoCountAndPlusN(self):
        rows = [record(sid="u%d" % i, host="pc1", origin="user") for i in range(7)]
        rows += [record(sid="a%d" % i, host="pc1", origin="auto") for i in range(10)]
        hosts = [dict(self.HOSTS[0], count=17), self.HOSTS[1]]
        page = render.render(rows, server={"token": "t"}, hosts=hosts, auto_mode="hidden")
        self.assertRegex(rail_of(page), r"pc1</span>(<span[^>]*>[^<]*</span>)?<i>7</i>")
        self.assertNotRegex(page, r"\+\d+ otomatik")
        self.assertNotIn('id="otomatik"', page)
        for mode, cell in (("hidden", '<td class="num">7</td>'), ("section", "7 · +10 otomatik")):
            table = render.render_settings({"auto_sessions": mode}, {}, hosts, {"token": "t"},
                                           rows=rows)
            self.assertIn(cell, table)

    def test_section_isTheDefault(self):
        rows = self.rows()
        self.assertEqual(render.render(rows), render.render(rows, auto_mode="section"))
        self.assertEqual(render.render(rows), render.render(rows, auto_mode="yok"))

    def test_modes_applyToFileAndSnapshotToo(self):
        for kwargs in ({}, {"snapshot": True}):
            hidden = render.render(self.rows(), auto_mode="hidden", **kwargs)
            self.assertNotIn("auto1", hidden)
            main = render.render(self.rows(), auto_mode="main", **kwargs)
            self.assertNotIn('id="otomatik"', main)
            self.assertIn("auto1", main)


class SettingsLinkAndConfigTests(unittest.TestCase):
    def test_serverMode_hasMainNavWithBoardCurrent(self):
        page = render.render([record()], server={"token": "t"})
        self.assertIn('<nav class="mainnav" aria-label="Ana menü">'
                      '<a href="/" aria-current="page">Pano</a>'
                      '<a href="/ayarlar">Ayarlar</a></nav>', page)
        self.assertNotIn("btn-icon", page)
        en = render.render([record()], server={"token": "t"}, lang="en")
        self.assertIn('aria-label="Main menu"><a href="/" aria-current="page">Board</a>'
                      '<a href="/ayarlar">Settings</a>', en)

    def test_serverMode_clockRefreshesWithContentLangSwitchStays(self):
        page = render.render([record()], server={"token": "t"})
        main = page[page.index('<main data-live="main">'):page.index("</main>")]
        self.assertIn('class="clock"', main)
        views = page[page.index('data-live="views"'):page.index('class="rail-foot"')]
        for kept in ("notify-toggle", 'class="lang"'):  # yenilemede silinmemeli
            self.assertNotIn(kept, main + views)
            self.assertIn(kept, rail_of(page))
        self.assertIn('querySelectorAll("[data-live]")', board_script())

    def test_fileAndSnapshot_haveNoNavButKeepClock(self):
        for kwargs in ({}, {"snapshot": True}, {"snapshot": True, "server": {"token": "t"}}):
            page = render.render([record()], **kwargs)
            self.assertNotIn("/ayarlar", page)
            self.assertNotIn("mainnav", page.split("</style>")[1])
            self.assertIn('class="clock"', page)

    def test_css_railFoldsToTopBarOnNarrowScreens(self):
        css = render.load_template("style.css")
        self.assertRegex(css, r"@media \(max-width: 1099px\) \{[^@]*?body \{ display: block; \}")
        self.assertRegex(css, r"@media \(max-width: 1099px\) \{[^@]*?\.mainnav \{ flex-direction: row; \}")
        # Telefonda dokunma hedefi en az 44px.
        self.assertRegex(css, r"@media \(max-width: 859px\) \{\s*\.mainnav a, \.view \{ min-height: 44px; \}")

    def test_nobetConfig_embeddedAfterTextAndOnlyInServerMode(self):
        for kwargs in ({}, {"snapshot": True}):
            self.assertNotIn("NOBET_CONFIG", render.render([record()], **kwargs))
        page = render.render([record()], server={"token": "t"})
        self.assertIn('window.NOBET_CONFIG = {"notify": {"permission": true, "waiting": true}};',
                      page)
        self.assertLess(page.index("window.NOBET_TEXT"), page.index("window.NOBET_CONFIG"))
        off = render.render([record()], server={
            "token": "t", "notify": {"permission": False, "waiting": False}})
        self.assertIn('{"notify": {"permission": false, "waiting": false}}', off)
        self.assertEqual(1, off.count("<script>"))

    def test_nobetConfig_badValuesDefaultToOn_andNoScriptBreakout(self):
        page = render.render([record()], server={"token": "t", "notify": "x</script>"})
        self.assertIn('{"notify": {"permission": true, "waiting": true}}', page)
        self.assertEqual(1, page.count("</script>"))
        self.assertEqual(1, render._js_json({"a": "</script>"}).count("<\\/script>"))

    def test_serveScript_filtersNotificationsByConfig(self):
        script = board_script()
        self.assertIn("window.NOBET_CONFIG", script)
        self.assertIn("notifyAllowed", script)
        body = script.split("function waiting()")[1].split("function notifyOn()")[0]
        self.assertIn("notifyAllowed(", body)


class RenderSettingsTests(unittest.TestCase):
    VALUES = {"auto_sessions": "main", "long_shell_min": 45, "long_workflow_min": 200,
              "notify_permission": True, "notify_waiting": False, "hours": 24}

    def page(self, locked=None, lang="tr", values=None, **kwargs):
        return render.render_settings(values or self.VALUES, locked or {}, [],
                                      {"token": "tok" * 8}, lang)

    def test_reflectsValues(self):
        page = self.page()
        self.assertRegex(page, r'name="auto_sessions" value="main" checked')
        self.assertNotRegex(page, r'value="section" checked')
        self.assertRegex(page, r'name="long_shell_min"[^>]*value="45"')
        self.assertRegex(page, r'name="long_workflow_min"[^>]*value="200"')
        self.assertRegex(page, r'name="hours"[^>]*value="24"')
        self.assertRegex(page, r'name="notify_permission" checked')
        self.assertNotRegex(page, r'name="notify_waiting" checked')
        self.assertIn("Senin oturumlarınla birlikte listelenir ve sayılır.", page)
        self.assertIn('min="5" max="1440"', page)
        self.assertIn('min="1" max="168"', page)

    def test_hasTokenTitleBackLinkAndLangSwitch(self):
        page = self.page()
        self.assertIn('<meta name="nobet-token" content="%s">' % ("tok" * 8), page)
        self.assertIn("<title>Ayarlar · Nöbet</title>", page)
        self.assertIn('<a href="/ayarlar" aria-current="page">Ayarlar</a>', page)
        self.assertIn('<a href="/">Pano</a>', page)
        self.assertNotIn("← Pano", page)
        self.assertTrue(rail_of(page).rstrip().endswith("EN</button></div></div>"))
        self.assertIn('data-lang="tr" aria-pressed="true"', page)
        self.assertNotIn("http-equiv", page)  # ayarlar sayfasi kendini yenilemez
        self.assertNotIn("setInterval", page)

    def test_english(self):
        page = self.page(lang="en")
        self.assertIn("<title>Settings · Nöbet</title>", page)
        self.assertIn('<a href="/">Board</a>', page)
        self.assertNotIn("← Board", page)
        self.assertIn("Automated sessions", page)
        self.assertIn("Long-running background task", page)
        self.assertNotIn("Otomatik", page)
        self.assertNotIn("Kaydet", page)
        self.assertEqual([], re.findall(r"\{\{[A-Z_]+\}\}", page))

    def test_lockedField_disabledWithFlagNote(self):
        page = self.page(locked={"hours": 24})
        self.assertRegex(page, r'<input[^>]*name="hours"[^>]*disabled')
        self.assertIn("Komut satırından --hours ile verildi", page)
        self.assertNotRegex(page, r'<input[^>]*name="long_shell_min"[^>]*disabled')
        free = self.page()
        self.assertNotRegex(free, r'<input[^>]*name="hours"[^>]*disabled')
        self.assertNotIn("--hours", free)
        en = self.page(locked={"hours": 24}, lang="en")
        self.assertIn("Set on the command line with --hours", en)

    def test_lockedChoice_disablesRadios(self):
        page = self.page(locked={"auto_sessions": "hidden"})
        self.assertEqual(3, len(re.findall(r'name="auto_sessions"[^>]*disabled', page)))

    def test_invalidValueFallsBackAndIsEscaped(self):
        page = render.render_settings({"auto_sessions": '"><img src=x>'}, {}, [], {"token": 't"x'})
        self.assertNotIn("<img", page)
        self.assertNotRegex(page, r'content="t"x"')
        self.assertRegex(page, r'value="section" checked')

    def test_scriptEmbedsTextsEscaped_andDefaults(self):
        page = self.page(lang="en")
        data = page.split("window.NOBET_TEXT = ")[1].split(";\n")[0]
        self.assertNotIn("</", data)
        self.assertIn("Saving", data.replace("\\u2026", ""))
        self.assertIn("window.NOBET_DEFAULTS = ", page)
        self.assertEqual(1, page.count("<script>"))
        self.assertEqual(1, page.count("</script>"))

    def test_balancedTags(self):
        for lang in ("tr", "en"):
            page = self.page(lang=lang)
            for tag in ("div", "section", "fieldset", "p", "label", "button", "span"):
                self.assertEqual(len(re.findall(r"<%s[ >]" % tag, page)),
                                 len(re.findall(r"</%s>" % tag, page)), lang + tag)

    HOSTS = [{"alias": "local", "label": "pc1", "ok": True, "local": True, "count": 3,
              "hook": True},
             {"alias": "devbox", "label": "devbox", "ok": True, "count": 1, "hook": False}]

    def full(self, lang="tr"):
        return render.render_settings(self.VALUES, {}, self.HOSTS, {"token": "t"}, lang)

    @staticmethod
    def style_of(page):
        return page.split("<style>\n")[1].split("</style>")[0]

    def test_style_isSameSourceOnBothPages(self):
        board = render.render([record()], server={"token": "t"})
        self.assertEqual(self.style_of(board), self.style_of(self.full()))
        self.assertIn(".set-seg", self.style_of(board))
        self.assertNotIn("<link rel=\"stylesheet\"", self.full())

    def test_machinesCount_followsAutoSessionMode(self):
        rows = [record(), dict(record(), origin="auto")]
        hosts = [{"alias": "local", "label": "pc1", "ok": True, "local": True,
                  "count": 2, "hook": True}]
        for rec in rows:
            rec["host"] = "pc1"
        hidden = render.render_settings(dict(self.VALUES, auto_sessions="hidden"), {},
                                        hosts, {"token": "t"}, "en", rows=rows)
        self.assertIn('<td class="num">1</td>', hidden)
        section = render.render_settings(dict(self.VALUES, auto_sessions="section"), {},
                                         hosts, {"token": "t"}, "en", rows=rows)
        self.assertIn("1 · +1 automated", section)

    def test_machinesSection_hasTableButtonAndDialog(self):
        page = self.full()
        self.assertIn('id="makineler"', page)
        self.assertIn("Bu bölümdeki işlemler hemen uygulanır; Kaydet&#x27;e bağlı değildir.", page)
        self.assertIn('data-action="open-add">+ PC ekle</button>', page)
        self.assertIn('data-action="install-hook" data-alias="devbox"', page)
        self.assertIn('id="add-host"', page)
        # Makineler formun disinda: Kaydet'e bagli degil.
        form = page.split('id="settings-form"')[1].split("</form>")[0]
        self.assertNotIn("makineler", form)
        self.assertLess(page.index("</form>"), page.index('id="makineler"'))

    def test_saveBar_isHiddenUntilEdited_andOutsideForm(self):
        page = self.full()
        self.assertRegex(page, r'<div class="set-bar" id="set-bar" hidden>')
        self.assertIn('id="set-status" aria-hidden="true"', page)
        self.assertIn(">Vazgeç</button>", page)
        self.assertIn(">Kaydet</button>", page)
        self.assertIn(">Varsayılana dön</button>", page)
        self.assertNotIn("set-bar", page.split('id="settings-form"')[1].split("</form>")[0])

    def test_a11y_liveRegion_outsideHiddenBar_andNoRoleAlert(self):
        page = self.full()
        self.assertIn('class="sr-only" id="set-live" role="status" aria-live="polite"', page)
        self.assertLess(page.index('id="set-live"'), page.index('id="set-bar"'))
        self.assertNotIn("role=\"alert\"", page.split('id="settings-form"')[1].split("</form>")[0])
        self.assertIn('id="err-hours" aria-live="polite"', page)
        self.assertRegex(self.style_of(page), r"\.sr-only \{[^}]*clip: rect\(0 0 0 0\)")

    def test_a11y_describedby_listsExistingIds(self):
        page = self.full()
        self.assertRegex(page, r'id="hours"[^>]*aria-describedby="help-hours unit-hours err-hours"')
        self.assertIn('id="help-hours"', page)
        self.assertIn('id="unit-hours"', page)
        self.assertRegex(page, r'id="long_shell_min"[^>]*aria-describedby="unit-long_shell_min err-long_shell_min"')
        self.assertNotIn("help-long_shell_min", page)

    def test_style_headingAndInputRules(self):
        css = self.style_of(self.full())
        for selector in (r"\.set-section h2", r"\.machines h2"):
            self.assertRegex(css, selector + r" \{[^}]*font: 600 18px/24px var\(--display\)")
        self.assertRegex(css, r"\.add-input, \.set-num \{[^}]*border: 1px solid var\(--mute\)")
        self.assertRegex(css, r":focus-visible \{ outline: 2px solid var\(--ink\); outline-offset: 2px; \}")

    def test_i18n_invalidAndUnsupportedKeys_inJsDictionary(self):
        for lang in ("tr", "en"):
            page = self.full(lang)
            self.assertIn('"set_invalid"', page)
            self.assertIn('"set_notify_unsupported"', page)
        self.assertIn(r"Hatal\u0131 alan\u0131 d\u00fczelt", self.full("tr"))
        self.assertIn("Fix the invalid field", self.full("en"))
        self.assertIn('id="notify-help"', self.full())

    def test_hookNone_noDuplicateWithMobilePrefix(self):
        for lang in ("tr", "en"):
            page = self.full(lang)
            self.assertNotIn("Hook hook", page)
            self.assertNotIn("Hook no hook", page)

    def test_controls_areNativeElements(self):
        page = self.full()
        self.assertEqual(3, len(re.findall(r'<input type="radio" name="auto_sessions"', page)))
        self.assertEqual(2, len(re.findall(r'<input type="checkbox"', page)))
        self.assertEqual(3, len(re.findall(r'<input class="set-num" type="number" '
                                           r'inputmode="numeric"', page)))
        self.assertNotIn('role="radiogroup"', page)
        self.assertNotIn("amber", self.page_without_style(page))

    def test_startupChoice_onlyWhenInstalled(self):
        self.assertNotIn('name="startup"', self.full())
        for enabled in (True, False):
            page = render.render_settings(self.VALUES, {}, self.HOSTS, {"token": "t"}, "tr",
                                          startup=enabled)
            box = re.search(r'<input type="checkbox" name="startup"[^>]*>', page).group(0)
            self.assertEqual(enabled, " checked" in box)
            self.assertIn("Windows açılışında başlat", page)
        self.assertIn('"startup"', render.load_template("settings.js"))

    @staticmethod
    def page_without_style(page):
        return re.sub(r"<style>.*?</style>", "", page, flags=re.S)

    def test_script_hasCommonAndSettingsOnly(self):
        page = self.full()
        self.assertEqual(1, page.count("window.NobetCommon = "))
        self.assertIn("beforeunload", page)
        self.assertNotIn("NOBET_CONFIG", page)
        for board_only in ("nobet-filter", "showNotification", "nobet-auto-open"):
            self.assertNotIn(board_only, page)
        data = page.split("window.NOBET_TEXT = ")[1].split(";\n")[0]
        import json
        table = json.loads(data)
        for key in ("set_err_range", "set_auto_hidden_desc", "set_unsaved", "js_unreachable",
                    "confirm_remove", "js_hook_done"):
            self.assertIn(key, table)
        self.assertNotIn("set_long_help", table)

    def test_english_settingsPage_hasNoTurkishText(self):
        page = self.page_without_style(self.full("en"))
        page = re.sub(r"<script>.*?</script>", "", page, flags=re.S)
        for word in ("Ayarlar", "Kaydet", "Vazgeç", "Varsayılana", "Makineler", "Gizli",
                     "oturum", "Bağlantı", "Hook kur"):
            self.assertNotIn(word, page)
        self.assertIn("+ Add machine", page)


class SharedScriptTests(unittest.TestCase):
    def test_commonCode_livesOnlyInCommonJs(self):
        common = render.load_template("common.js")
        board = render.load_template("board.js")
        settings = render.load_template("settings.js")
        for name in ("function armed(", "function hostAction(", "function post(",
                     "function T(", "X-Nobet-Token"):
            self.assertIn(name, common)
            self.assertNotIn(name, board)
            self.assertNotIn(name, settings)

    def test_settingsScript_doesNotRefresh(self):
        for name in ("common.js", "settings.js"):
            self.assertNotIn("setInterval", render.load_template(name))
        self.assertNotIn("location.reload", render.load_template("settings.js"))
        self.assertIn("beforeunload", render.load_template("settings.js"))

    def test_boardScript_refreshesOnlyWhenSettled(self):
        board = render.load_template("board.js")
        self.assertIn("C.settled()", board)
        self.assertIn("setInterval", board)
        self.assertIn("function settled()", render.load_template("common.js"))

    def test_boardPage_carriesCommonBeforeBoard(self):
        page = render.render([record()], server={"token": "t"})
        self.assertEqual(1, page.count("window.NobetCommon = "))
        self.assertLess(page.index("window.NobetCommon = "), page.index("nobet-filter"))


TURKISH_ONLY = ("bekliyor", "Çalışıyor", "Makineler", "oturum", "Bildirim",
                "erişilemedi", "Tümü", "sn sonra", "Seni", "Bağlam", "Mesaj<",
                "Kapandı", "Bitirdi", "Boşta", "anlık", "yenilenir", "Kaynak:")


class EnglishRenderTests(unittest.TestCase):
    def pages(self):
        rows = [dict(r, title="Sample session", last_prompt="sample task") for r in (
            record(state="permission", host="devbox", subagents=1, workflows=2),
            record(state="waiting"), record(state="running"),
            record(state="done"), record(state="idle"), record(state="closed"))]
        hosts = [LOCAL, REMOTE, DOWN]
        return {
            "server": render.render(rows, hosts=hosts, server={"token": "t"}, lang="en"),
            "file": render.render(rows, hosts=hosts, lang="en"),
            "snapshot": render.render(rows, snapshot=True, now=0, hosts=hosts, lang="en"),
            "empty": render.render([], server={"token": "t"}, lang="en"),
        }

    def visible_text(self, html):
        """Betik ve stil disindaki metin (CSS yorumlari Turkce kalabilir)."""
        html = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
        return re.sub(r"<script>.*?</script>", "", html, flags=re.S)

    def test_english_noTurkishWordsInVisibleMarkup(self):
        for name, html in self.pages().items():
            text = self.visible_text(html)
            for word in TURKISH_ONLY:
                self.assertNotIn(word, text, "%s: %r" % (name, word))

    def test_english_scriptAndCssHaveNoTurkishPhrases(self):
        html = self.pages()["server"]
        script = html.split("window.NOBET_TEXT = ")[1].split(";\n")[0]
        for word in ("Bildirim", "Kaldırılıyor", "Kuruluyor", "deneniyor", "Olmadı"):
            self.assertNotIn(word, script)
        self.assertNotIn('content: "Oturum', html)
        self.assertIn('content: "Sessions "', html)

    def test_english_htmlLangAndTitleKeepBrand(self):
        html = render.render([record(state="permission"), record(state="waiting")],
                             lang="en")
        self.assertTrue(html.startswith('<!doctype html>\n<html lang="en">'))
        self.assertIn("<title>(2) Nöbet</title>", html)
        self.assertRegex(html, r'<div class="brand">.*Nöbet</div>')

    def test_english_labelsFollowTheGlossary(self):
        html = self.pages()["server"]
        for text in ("Needs permission", "Waiting for you", "Running", "Done", "Idle",
                     "Closed", "sessions are waiting for you", "Machines", "Manage",
                     "All machines", "no hook",
                     "buildbox unreachable · retrying in 45 s", "Install hook",
                     "+ Add machine", "Enable notifications",
                     "last 12 hours"):
            self.assertIn(text, html)
        for tab in ("All", "Waiting", "Running", "Done", "Idle", "Closed"):
            self.assertRegex(rail_of(html), r"</span>%s<i>\d" % tab)
        self.assertIn('data-confirm="Install?"', html)
        hosts = render.render_hosts([LOCAL, REMOTE, DOWN], server=True, lang="en")
        for text in ("Connection", "this machine", "connected · 320 ms", ">Remove<",
                     'data-confirm="Sure?"'):
            self.assertIn(text, hosts)

    def test_english_summaryAndMeta(self):
        rows = [record(state="permission", subagents=1, workflows=2, messages=1),
                record(state="running", subagents=2), record(state="idle")]
        html = render.render(rows, lang="en")
        summary = summary_of(html)
        self.assertIn("1 session is waiting for you", summary)
        self.assertIn("<b>3</b> subagents", summary)
        self.assertIn("<b>2</b> workflows", summary)
        self.assertIn("Total context", summary)
        self.assertIn("1 message<", html)
        self.assertIn("12 messages ·", html)
        self.assertIn("1 subagent<", html)
        self.assertIn("2 workflows<", html)

    def test_english_nobodyWaiting(self):
        html = render.render([record(state="running")], lang="en")
        self.assertIn("Nobody is waiting for you", html)

    def test_english_formatsAgePercentAndContext(self):
        html = render.render([record(tokens=412_000, idle_seconds=3960)], lang="en")
        self.assertIn(">41%<", html)
        self.assertIn("1 h 06 min", html)
        self.assertIn("412,000 tokens / 1M window", html)

    def test_english_emptyStateAndFooter(self):
        html = render.render([], lang="en", window_hours=12)
        self.assertIn("No sessions opened in the last 12 hours.", html)
        self.assertIn("Sessions appear here as soon as you open one in Claude Code.", html)
        self.assertIn("Context bar scaled to a 1M window", html)
        self.assertIn("Refreshes every 10 s", html)

    def test_english_snapshotNoteUsesIsoDate(self):
        html = render.render([], snapshot=True, now=0, lang="en")
        self.assertRegex(html, r"snapshot · \d{4}-\d{2}-\d{2} \d{2}:\d{2}")
        self.assertIn("This page is a snapshot, frozen at the moment it was generated.", html)

    def test_english_untitledSession(self):
        html = render.render([record(title="")], lang="en")
        self.assertIn("(untitled)", html)

    def test_english_dialogIsTranslated(self):
        html = render.render([], server={"token": "t"}, lang="en")
        for text in ("Add machine", "SSH alias", "One of the Host names in ~/.ssh/config",
                     ">Close<", ">Test<", ">Add<"):
            self.assertIn(text, html)

    def test_unknownLang_fallsBackToTurkish(self):
        self.assertIn('<html lang="tr">', render.render([], lang="xx"))

    def test_langSwitch_onlyInServerMode(self):
        server = render.render([record()], server={"token": "t"}, lang="en")
        self.assertIn('role="group" aria-label="Dil / Language"', server)
        self.assertIn('data-action="set-lang" data-lang="en" aria-pressed="true" '
                      'aria-label="English">EN</button>', server)
        self.assertIn('data-lang="tr" aria-pressed="false" aria-label="Türkçe">TR', server)
        self.assertGreater(server.index('class="lang"'), server.index('id="notify-toggle"'))
        for kwargs in ({}, {"snapshot": True}, {"snapshot": True, "server": {"token": "t"}}):
            self.assertNotIn("set-lang", render.render([record()], **kwargs))

    def test_langSwitch_pressedFollowsLanguage(self):
        html = render.render([], server={"token": "t"})
        self.assertIn('data-lang="tr" aria-pressed="true"', html)
        self.assertIn('data-lang="en" aria-pressed="false"', html)

    def test_nobetText_onlyInServerModeAndEscaped(self):
        for kwargs in ({}, {"snapshot": True}):
            self.assertNotIn("NOBET_TEXT", render.render([record()], lang="en", **kwargs))
        html = render.render([record()], server={"token": "t"}, lang="en")
        data = html.split("window.NOBET_TEXT = ")[1].split(";\n")[0]
        self.assertNotIn("</", data)
        self.assertTrue(data.isascii())
        self.assertIn("Could not reach the server", data)
        self.assertIn("Needs permission", data)
        self.assertEqual(1, html.count("<script>"))

    def test_nobetText_isValidJsonWithTurkishEscapes(self):
        import json
        html = render.render([record()], server={"token": "t"})
        data = html.split("window.NOBET_TEXT = ")[1].split(";\n")[0]
        table = json.loads(data)
        self.assertEqual("İzin bekliyor", table["state_permission"])

    def test_nobetText_scriptCloseInTextIsEscaped(self):
        from src import i18n
        original = i18n.STRINGS["en"]["js_unreachable"]
        i18n.STRINGS["en"]["js_unreachable"] = "x</script><b>"
        try:
            html = render.render([], server={"token": "t"}, lang="en")
        finally:
            i18n.STRINGS["en"]["js_unreachable"] = original
        self.assertEqual(1, html.count("</script>"))

    def test_errorCode_isTranslatedPerLanguage(self):
        down = dict(DOWN, error="ham metin", error_code="timeout",
                    error_args={"seconds": 30})
        en = render.render([], hosts=[LOCAL, down], lang="en")
        tr = render.render([], hosts=[LOCAL, down])
        self.assertIn('title="timed out (30 s)"', en)
        self.assertIn('title="zaman aşımı (30 sn)"', tr)
        self.assertNotIn("ham metin", en)

    def test_errorCode_unknownCodeOrMissingArgs_showsRawError(self):
        for extra in ({"error_code": "yok_boyle_kod"},
                      {"error_code": "timeout", "error_args": {}}):
            down = dict(DOWN, error="ham metin", **extra)
            self.assertIn('title="ham metin"',
                          render.render([], hosts=[LOCAL, down], lang="en"))

    def test_remoteError_withoutCode_staysRaw(self):
        down = dict(DOWN, error="remote said no")
        html = render.render([], hosts=[LOCAL, down], lang="en")
        self.assertIn('title="remote said no"', html)

    def test_english_noPlaceholderAndBalancedTags(self):
        for name, html in self.pages().items():
            self.assertEqual([], re.findall(r"\{\{[A-Z_]+\}\}", html), name)
            for tag in ("div", "table", "tr", "td", "span", "button", "select"):
                self.assertEqual(len(re.findall(r"<%s[ >]" % tag, html)),
                                 len(re.findall(r"</%s>" % tag, html)), name + tag)

    def test_serveScript_readsTextsThroughT(self):
        script = board_script()
        self.assertIn("window.NOBET_TEXT", script)
        self.assertIn('"set-lang"', script)
        self.assertIn("nobet-lang=", script)
        for word in ("Kaldırılıyor", "Kuruluyor", "ulaşılamadı", "Bildirimleri aç"):
            self.assertNotIn(word, script)


if __name__ == "__main__":
    unittest.main()
