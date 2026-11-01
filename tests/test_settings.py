"""settings modulunun testleri — dogrulama, okuma, yazma, esikler."""

import json
import os
import shutil
import tempfile
import unittest

from src import scan, settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home
        self.path = os.path.join(self.home, "nobet-settings.json")

    def tearDown(self):
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def _write(self, text):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_load_deeplyNestedJson_returnsDefaults(self):
        self._write("[" * 200000)
        self.assertEqual(settings.DEFAULTS, settings.load(self.path))

    def test_defaults_matchTable_andScanConstants(self):
        self.assertEqual({"auto_sessions": "section", "long_shell_min": 30,
                          "long_workflow_min": 120, "notify_permission": True,
                          "notify_waiting": True, "hours": 12}, settings.DEFAULTS)
        self.assertEqual(scan.LONG_TASK_SECONDS, settings.thresholds(settings.DEFAULTS))
        self.assertEqual(scan.DEFAULT_WINDOW_HOURS, settings.DEFAULTS["hours"])

    def test_path_isUnderClaudeHome(self):
        self.assertEqual(self.path, settings.settings_path())

    def test_load_missingFile_isDefaults(self):
        self.assertEqual(settings.DEFAULTS, settings.load())

    def test_load_brokenJsonOrWrongShape_isDefaults(self):
        for text in ("{bozuk", "[1, 2]", "5", "", "null"):
            self._write(text)
            self.assertEqual(settings.DEFAULTS, settings.load(), text)

    def test_load_invalidValuesFallBackPerKey_unknownDropped(self):
        self._write(json.dumps({
            "version": 1, "auto_sessions": "hidden", "long_shell_min": 2,
            "long_workflow_min": "200", "notify_permission": 1, "notify_waiting": False,
            "hours": 24.0, "bilinmeyen": 5}))
        values = settings.load()
        self.assertEqual("hidden", values["auto_sessions"])
        self.assertEqual(30, values["long_shell_min"])      # aralik disi
        self.assertEqual(120, values["long_workflow_min"])  # tur yanlis
        self.assertTrue(values["notify_permission"])        # 1 bool degil
        self.assertFalse(values["notify_waiting"])
        self.assertEqual(12, values["hours"])               # float kabul edilmez
        self.assertNotIn("bilinmeyen", values)
        self.assertNotIn("version", values)

    def test_load_explicitPath(self):
        other = os.path.join(self.home, "baska.json")
        with open(other, "w", encoding="utf-8") as fh:
            fh.write('{"hours": 48}')
        self.assertEqual(48, settings.load(other)["hours"])

    def test_validate_boundsAreInclusive(self):
        for key, (low, high) in settings.RANGES.items():
            self.assertEqual(({key: low}, {}), settings.validate({key: low}))
            self.assertEqual(({key: high}, {}), settings.validate({key: high}))
            _, errors = settings.validate({key: low - 1})
            self.assertEqual({"code": "range", "min": low, "max": high}, errors[key])
            _, errors = settings.validate({key: high + 1})
            self.assertEqual("range", errors[key]["code"])

    def test_validate_boolIsNotInt_andIntIsNotBool(self):
        _, errors = settings.validate({"hours": True, "notify_waiting": 1})
        self.assertEqual({"code": "type"}, errors["hours"])
        self.assertEqual({"code": "type"}, errors["notify_waiting"])
        clean, errors = settings.validate({"notify_waiting": False, "hours": 1})
        self.assertEqual({"notify_waiting": False, "hours": 1}, clean)
        self.assertEqual({}, errors)

    def test_validate_choiceAndType(self):
        self.assertEqual({"code": "choice"},
                         settings.validate({"auto_sessions": "yok"})[1]["auto_sessions"])
        self.assertEqual({"code": "type"},
                         settings.validate({"auto_sessions": 3})[1]["auto_sessions"])
        for value in ("5", 5.0, None, [5]):
            self.assertEqual({"code": "type"},
                             settings.validate({"long_shell_min": value})[1]["long_shell_min"])

    def test_validate_unknownKeysAndMissingKeysIgnored(self):
        self.assertEqual(({}, {}), settings.validate({"yok": 1}))
        self.assertEqual(({}, {}), settings.validate({}))
        self.assertEqual(({}, {}), settings.validate("x"))

    def test_save_writesAtomicFileWithVersionAndRoundTrips(self):
        saved, errors = settings.save({"hours": 24, "auto_sessions": "main"})
        self.assertEqual({}, errors)
        self.assertEqual(24, saved["hours"])
        self.assertEqual(settings.DEFAULTS["long_shell_min"], saved["long_shell_min"])
        with open(self.path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(1, data["version"])
        self.assertEqual("main", data["auto_sessions"])
        self.assertEqual(saved, settings.load())
        self.assertEqual([os.path.basename(self.path)], os.listdir(self.home))

    def test_save_invalid_writesNothing(self):
        saved, errors = settings.save({"hours": 0})
        self.assertIsNone(saved)
        self.assertIn("hours", errors)
        self.assertFalse(os.path.exists(self.path))
        settings.save({"hours": 24})
        settings.save({"hours": 999})
        self.assertEqual(24, settings.load()["hours"])

    def test_save_createsMissingDirectory(self):
        target = os.path.join(self.home, "yeni", "dizin", "s.json")
        saved, errors = settings.save({"hours": 5}, target)
        self.assertEqual({}, errors)
        self.assertEqual(5, settings.load(target)["hours"])

    def test_thresholds_areSeconds(self):
        values = dict(settings.DEFAULTS, long_shell_min=10, long_workflow_min=300)
        self.assertEqual({"shell": 600, "agent": 600, "workflow": 18000},
                         settings.thresholds(values))

    def test_effective_lockedOverridesFile(self):
        self.assertEqual(24, settings.effective({"hours": 6, "x": 1}, {"hours": 24})["hours"])
        self.assertEqual(6, settings.effective({"hours": 6}, {})["hours"])
        self.assertEqual(6, settings.effective({"hours": 6})["hours"])


if __name__ == "__main__":
    unittest.main()
