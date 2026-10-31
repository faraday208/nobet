"""hosts modulunun testleri — makine kaydi ve takma ad dogrulamasi.

Gercek ``~/.claude`` ve ``~/.ssh`` dizinlerine dokunmaz.
"""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from src import fsutil, hosts


class ValidAliasTests(unittest.TestCase):
    def test_validAlias_commonNames_areAccepted(self):
        for name in ("devbox", "buildbox", "lab-pc", "lab-pc.local", "a", "lab_1"):
            self.assertTrue(hosts.valid_alias(name), name)

    def test_validAlias_sshOptionInjection_isRejected(self):
        # "-o..." ile baslayan ad ssh'a secenek olarak gecer ve yerelde komut calistirir.
        self.assertFalse(hosts.valid_alias("-oProxyCommand=calc.exe"))

    def test_validAlias_shellMetacharacters_areRejected(self):
        for name in ("a;b", "a b", "a|b", "a&b", "$(x)", "a`b", "a\nb"):
            self.assertFalse(hosts.valid_alias(name), repr(name))

    def test_validAlias_emptyOrNonString_isRejected(self):
        for name in ("", None, 42, " devbox"):
            self.assertFalse(hosts.valid_alias(name), repr(name))

    def test_validAlias_reservedLocalName_isRejected(self):
        self.assertFalse(hosts.valid_alias(hosts.LOCAL))

    def test_validAlias_overlongName_isRejected(self):
        self.assertFalse(hosts.valid_alias("a" * 64))

    def test_validPython_onlyWhitelistedCommands(self):
        self.assertTrue(hosts.valid_python("python3"))
        self.assertFalse(hosts.valid_python("python3; rm -rf ~"))
        self.assertFalse(hosts.valid_python("/usr/bin/python3"))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="nobet-test-")
        os.environ["CLAUDE_HOME"] = self.home

    def tearDown(self):
        os.environ.pop("CLAUDE_HOME", None)
        shutil.rmtree(self.home, ignore_errors=True)

    def test_load_missingFile_returnsEmpty(self):
        self.assertEqual([], hosts.load())

    def test_load_corruptFile_returnsEmpty(self):
        with open(hosts.hosts_path(), "w") as fh:
            fh.write("{bozuk")
        self.assertEqual([], hosts.load())

    def test_add_thenLoad_roundTrips(self):
        hosts.add("devbox", "python3")
        loaded = hosts.load()
        self.assertEqual(["devbox"], [h["alias"] for h in loaded])
        self.assertEqual("python3", loaded[0]["python"])

    def test_add_writesUnderClaudeHome(self):
        hosts.add("devbox", "python3")
        self.assertTrue(os.path.exists(os.path.join(self.home, "nobet-hosts.json")))

    def test_save_writesAtomicallyAndLeavesNoTempFile(self):
        with mock.patch("src.hosts.fsutil.atomic_write_text",
                        wraps=fsutil.atomic_write_text) as write:
            hosts.add("devbox", "python3")
        self.assertEqual(hosts.hosts_path(), write.call_args.args[0])
        self.assertEqual(["nobet-hosts.json"], os.listdir(self.home))

    def test_save_writeFails_keepsPreviousRegistry(self):
        hosts.add("devbox", "python3")
        with mock.patch("src.fsutil.os.replace", side_effect=OSError("disk dolu")):
            with self.assertRaises(OSError):
                hosts.add("buildbox", "python")
        self.assertEqual(["devbox"], [h["alias"] for h in hosts.load()])
        self.assertEqual(["nobet-hosts.json"], os.listdir(self.home))

    def test_add_sameAliasTwice_updatesInPlace(self):
        hosts.add("devbox", "python3")
        hosts.add("buildbox", "python")
        hosts.add("devbox", "python")
        loaded = hosts.load()
        self.assertEqual(["devbox", "buildbox"], [h["alias"] for h in loaded])
        self.assertEqual("python", loaded[0]["python"])

    def test_add_invalidAlias_raisesAndWritesNothing(self):
        with self.assertRaises(ValueError):
            hosts.add("-oProxyCommand=x", "python3")
        self.assertFalse(os.path.exists(hosts.hosts_path()))

    def test_add_invalidPython_raises(self):
        with self.assertRaises(ValueError):
            hosts.add("devbox", "bash -c x")

    def test_remove_registeredHost_returnsTrue(self):
        hosts.add("devbox", "python3")
        self.assertTrue(hosts.remove("devbox"))
        self.assertEqual([], hosts.load())

    def test_remove_unknownHost_returnsFalse(self):
        self.assertFalse(hosts.remove("yok"))

    def test_load_handEditedInvalidEntries_areSkipped(self):
        # Elle bozulan girdi ssh komut satirina hicbir zaman ulasmamali.
        with open(hosts.hosts_path(), "w") as fh:
            json.dump({"hosts": [
                {"alias": "devbox", "python": "python3"},
                {"alias": "-oProxyCommand=x", "python": "python3"},
                {"alias": "lab-pc", "python": "sh -c x"},
                "metin",
            ]}, fh)
        self.assertEqual(["devbox"], [h["alias"] for h in hosts.load()])

    def test_find_returnsRegisteredHostOrNone(self):
        hosts.add("devbox", "python3")
        self.assertEqual("python3", hosts.find("devbox")["python"])
        self.assertIsNone(hosts.find("lab-pc"))


class SshConfigTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nobet-ssh-")
        self.path = os.path.join(self.dir, "config")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, text):
        with open(self.path, "w") as fh:
            fh.write(text)

    def test_sshConfigAliases_skipsWildcardsAndCollectsMultiNames(self):
        self._write(
            "Host *\n"
            "    ServerAliveInterval 30\n"
            "Host devbox\n"
            "    HostName devbox\n"
            "Host lab-pc lab-pc-alt\n"
            "    User user\n"
            "host buildbox laptop # yorum\n"
            "Host *.example !bad -oProxyCommand=x\n"
        )
        self.assertEqual(["devbox", "lab-pc", "lab-pc-alt", "buildbox", "laptop"],
                         hosts.ssh_config_aliases(self.path))

    def test_sshConfigAliases_missingFile_returnsEmpty(self):
        self.assertEqual([], hosts.ssh_config_aliases(self.path))


if __name__ == "__main__":
    unittest.main()
