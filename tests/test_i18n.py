"""i18n modulunun testleri — dil secimi, cogul, bicim yardimcilari, anahtar esitligi."""

import time
import unittest

from src import i18n


class NormalizeTests(unittest.TestCase):
    def test_normalize_supportedCodes_areAccepted(self):
        for value, expected in (("tr", "tr"), ("en", "en"), ("EN", "en"),
                                ("en-US", "en"), ("tr_TR", "tr"), (" tr ", "tr")):
            self.assertEqual(expected, i18n.normalize(value), value)

    def test_normalize_emptyOrUnsupported_isNone(self):
        for value in ("", None, "de", "xx-YY", 5, "  "):
            self.assertIsNone(i18n.normalize(value), repr(value))


class AcceptLanguageTests(unittest.TestCase):
    def test_fromAcceptLanguage_picksFirstSupported(self):
        self.assertEqual("tr", i18n.from_accept_language("tr-TR,tr;q=0.9,en;q=0.8"))

    def test_fromAcceptLanguage_sortsByQuality(self):
        self.assertEqual("en", i18n.from_accept_language("tr;q=0.4, en;q=0.9"))
        self.assertEqual("tr", i18n.from_accept_language("de, en;q=0.5, tr;q=0.7"))

    def test_fromAcceptLanguage_skipsUnsupportedAndZeroQuality(self):
        self.assertEqual("en", i18n.from_accept_language("de, fr;q=0.9, en-GB;q=0.1"))
        self.assertIsNone(i18n.from_accept_language("tr;q=0, de"))

    def test_fromAcceptLanguage_emptyOrWildcard_isNone(self):
        for header in ("", None, "*", "de-DE,fr"):
            self.assertIsNone(i18n.from_accept_language(header), repr(header))

    def test_fromAcceptLanguage_badQuality_isIgnored(self):
        self.assertEqual("en", i18n.from_accept_language("tr;q=abc, en;q=0.2"))


class DetectDefaultTests(unittest.TestCase):
    def test_detectDefault_nobetLangWinsOverEverything(self):
        env = {"NOBET_LANG": "en", "LC_ALL": "tr_TR.UTF-8", "LANG": "tr_TR.UTF-8"}
        self.assertEqual("en", i18n.detect_default(env))
        env = {"NOBET_LANG": "tr", "LC_ALL": "en_US.UTF-8"}
        self.assertEqual("tr", i18n.detect_default(env))

    def test_detectDefault_firstNonEmptyVariableDecides(self):
        env = {"LC_ALL": "", "LC_MESSAGES": "en_US.UTF-8", "LANG": "tr_TR.UTF-8"}
        self.assertEqual("en", i18n.detect_default(env))
        env = {"LC_ALL": "tr_TR.UTF-8", "LC_MESSAGES": "en_US.UTF-8"}
        self.assertEqual("tr", i18n.detect_default(env))

    def test_detectDefault_turkishLocaleNames_areTurkish(self):
        for value in ("Turkish_Türkiye", "tr_TR.UTF-8", "turkish", "tr"):
            self.assertEqual("tr", i18n.detect_default({"LANG": value}), value)

    def test_detectDefault_otherLocales_areEnglish(self):
        for value in ("en_US", "en_US.UTF-8", "de_DE", "C", "POSIX"):
            self.assertEqual("en", i18n.detect_default({"LANG": value}), value)

    def test_detectDefault_emptyEnvironment_fallsBackWithoutWarning(self):
        # locale.getdefaultlocale kullanilmaz: -W error ile calisan testte patlamamali.
        self.assertIn(i18n.detect_default({}), i18n.LANGS)


class CountTests(unittest.TestCase):
    def test_count_english_singularAndPlural(self):
        self.assertEqual("1 message", i18n.count("en", 1, "messages"))
        self.assertEqual("3 messages", i18n.count("en", 3, "messages"))
        self.assertEqual("0 messages", i18n.count("en", 0, "messages"))
        self.assertEqual("1 subagent", i18n.count("en", 1, "subagents"))
        self.assertEqual("2 workflows", i18n.count("en", 2, "workflows"))

    def test_count_turkish_hasNoPluralSuffix(self):
        self.assertEqual("1 mesaj", i18n.count("tr", 1, "messages"))
        self.assertEqual("3 mesaj", i18n.count("tr", 3, "messages"))
        self.assertEqual("2 alt ajan", i18n.count("tr", 2, "subagents"))

    def test_noun_hasNoNumber(self):
        self.assertEqual("subagents", i18n.noun("en", 3, "subagents"))


class TextTests(unittest.TestCase):
    def test_text_formatsParameters(self):
        self.assertEqual("timed out (30 s)", i18n.text("en", "rerr_timeout", seconds=30))
        self.assertEqual("zaman aşımı (30 sn)", i18n.text("tr", "rerr_timeout", seconds=30))

    def test_text_unknownKey_returnsKey(self):
        self.assertEqual("yok_anahtar", i18n.text("en", "yok_anahtar"))

    def test_text_unknownLanguage_fallsBackToTurkish(self):
        self.assertEqual("Boşta", i18n.text("de", "state_idle"))

    def test_jsTexts_hasStatesAndNoBodyStrings(self):
        table = i18n.js_texts("en")
        self.assertEqual("Needs permission", table["state_permission"])
        self.assertIn("js_unreachable", table)
        self.assertNotIn("attn_title", table)


class FormatTests(unittest.TestCase):
    def test_age_turkish(self):
        self.assertEqual(
            ["4 sn", "3 dk", "2 sa", "1 sa 06 dk"],
            [i18n.age(s, "tr") for s in (4, 190, 7200, 3960)])

    def test_age_english(self):
        self.assertEqual(
            ["4 s", "3 min", "2 h", "1 h 06 min"],
            [i18n.age(s, "en") for s in (4, 190, 7200, 3960)])

    def test_percent_placementDiffersByLanguage(self):
        self.assertEqual("%41", i18n.percent(41, "tr"))
        self.assertEqual("41%", i18n.percent(41, "en"))

    def test_ms_decimalSeparatorDiffersByLanguage(self):
        self.assertEqual("320 ms", i18n.ms(320, "tr"))
        self.assertEqual("320 ms", i18n.ms(320, "en"))
        self.assertEqual("1,7 sn", i18n.ms(1700, "tr"))
        self.assertEqual("1.7 s", i18n.ms(1700, "en"))
        self.assertEqual("", i18n.ms(None, "en"))

    def test_date_formatDiffersByLanguage(self):
        stamp = time.struct_time((2026, 11, 1, 14, 32, 0, 6, 305, -1))
        self.assertEqual("01.11.2026", i18n.date(stamp, "tr"))
        self.assertEqual("2026-11-01", i18n.date(stamp, "en"))


class StringsTests(unittest.TestCase):
    def test_strings_bothLanguagesHaveSameKeys(self):
        tr, en = set(i18n.STRINGS["tr"]), set(i18n.STRINGS["en"])
        self.assertEqual(set(), tr - en, "EN'de eksik")
        self.assertEqual(set(), en - tr, "TR'de eksik")

    def test_strings_placeholdersMatchBetweenLanguages(self):
        import string
        fmt = string.Formatter()
        for key, tr_value in i18n.STRINGS["tr"].items():
            names = lambda text: {f[1] for f in fmt.parse(text) if f[1]}
            # EN, TR parametre kumesinin alt kumesi olabilir ("last hour" saat almaz).
            self.assertTrue(names(i18n.STRINGS["en"][key]) <= names(tr_value), key)

    def test_strings_remoteErrorCodesAreTranslated(self):
        for code in ("no_answer", "timeout", "ssh_failed", "connect_failed",
                     "exit_code", "no_python", "bad_rows"):
            self.assertIn("rerr_" + code, i18n.STRINGS["tr"])

    def test_strings_englishHasNoTurkishSpecificLetters(self):
        for key, value in i18n.STRINGS["en"].items():
            # Marka adi iki dilde ayni yazilir; harf denetiminin disinda.
            value = value.replace("Nöbet", "")
            self.assertFalse(set(value) & set("çğıöşüÇĞİÖŞÜ"), key)

    def test_strings_cliHelp_hasNoPercentSign(self):
        # argparse yardim metnini % ile bicimler; tek % yardimi patlatir.
        for lang in i18n.LANGS:
            for key, value in i18n.STRINGS[lang].items():
                if key.startswith("cli_help_"):
                    self.assertNotIn("%", value, key)


if __name__ == "__main__":
    unittest.main()
