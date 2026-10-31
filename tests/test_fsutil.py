"""fsutil.atomic_write_text testleri."""

import os
import shutil
import tempfile
import unittest
from unittest import mock

from src import fsutil


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nobet-test-")
        self.path = os.path.join(self.dir, "ayar.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _read(self, path=None):
        with open(path or self.path, encoding="utf-8", newline="") as fh:
            return fh.read()

    def test_write_newFile_createsIt(self):
        fsutil.atomic_write_text(self.path, "a\nb\n")
        self.assertEqual("a\nb\n", self._read())
        self.assertEqual(["ayar.json"], os.listdir(self.dir))

    def test_write_existingFile_replacesContent(self):
        fsutil.atomic_write_text(self.path, "eski")
        fsutil.atomic_write_text(self.path, "yeni ş")
        self.assertEqual("yeni ş", self._read())

    def test_write_permissionErrorTwice_thenSucceeds(self):
        real = os.replace
        calls = []

        def flaky(src, dst):
            calls.append(src)
            if len(calls) <= 2:
                raise PermissionError("kilitli")
            return real(src, dst)

        with mock.patch.object(fsutil.os, "replace", side_effect=flaky), \
                mock.patch.object(fsutil.time, "sleep"):
            fsutil.atomic_write_text(self.path, "tamam")
        self.assertEqual(3, len(calls))
        self.assertEqual("tamam", self._read())

    def test_write_alwaysFails_raisesAndLeavesNoTempFile(self):
        fsutil.atomic_write_text(self.path, "eski")
        with mock.patch.object(fsutil.os, "replace", side_effect=PermissionError("kilitli")), \
                mock.patch.object(fsutil.time, "sleep"):
            with self.assertRaises(PermissionError):
                fsutil.atomic_write_text(self.path, "yeni")
        self.assertEqual(["ayar.json"], os.listdir(self.dir))
        self.assertEqual("eski", self._read())

    @unittest.skipIf(os.name == "nt", "izin bitleri POSIX'te anlamli")
    def test_write_existingFile_keepsPermissionBits(self):
        fsutil.atomic_write_text(self.path, "x")
        os.chmod(self.path, 0o640)
        fsutil.atomic_write_text(self.path, "y")
        self.assertEqual(0o640, os.stat(self.path).st_mode & 0o777)

    def test_write_symlink_isKeptAndTargetUpdated(self):
        target = os.path.join(self.dir, "gercek.json")
        link = os.path.join(self.dir, "baglanti.json")
        fsutil.atomic_write_text(target, "eski")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("sembolik baglanti olusturulamadi")
        fsutil.atomic_write_text(link, "yeni")
        self.assertTrue(os.path.islink(link))
        self.assertEqual("yeni", self._read(target))


if __name__ == "__main__":
    unittest.main()
