import os
import sys
import tomllib
import unittest

from helpers import IsolatedTest

from kapsul import config, paths


class EndpointTests(unittest.TestCase):
    def test_normalize_forms(self):
        self.assertEqual(config.normalize_endpoint("gw.example.org"), "gw.example.org:443")
        self.assertEqual(config.normalize_endpoint("gw.example.org:8443"), "gw.example.org:8443")
        self.assertEqual(config.normalize_endpoint("https://gw.example.org/v1/"), "gw.example.org:443")
        self.assertEqual(config.normalize_endpoint("http://gw.example.org:8080"), "gw.example.org:8080")

    def test_rejects_garbage(self):
        for bad in ("gw example", "gw;rm -rf:443", "user@gw:443"):
            with self.assertRaises(config.ConfigError):
                config.normalize_endpoint(bad)

    def test_base_url(self):
        c = config.Config(endpoint="gw.example.org:443")
        self.assertEqual(c.base_url, "https://gw.example.org")
        c.endpoint = "gw.example.org:8443"
        self.assertEqual(c.base_url, "https://gw.example.org:8443")


class LoadTests(IsolatedTest):
    def write(self, text):
        p = paths.config_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_defaults_without_file(self):
        c = config.load()
        self.assertEqual(c.model, config.DEFAULT_MODEL)
        self.assertEqual(c.daily_quota, 15_000_000)
        self.assertEqual(c.max_concurrent, 2)
        self.assertEqual(c.endpoint, "evren-llmapi.ssyz.org.tr:443")
        self.assertEqual(c.base_url, "https://evren-llmapi.ssyz.org.tr")

    def test_file_and_env_precedence(self):
        self.write('[evren]\nendpoint = "a.example.org"\nmodel = "m1"\n[run]\nmax_turns = 10\nprofiles = ["go"]\n')
        c = config.load()
        self.assertEqual((c.endpoint, c.model, c.max_turns, c.profiles), ("a.example.org:443", "m1", 10, ["go"]))
        os.environ["EVREN_MODEL"] = "m2"
        os.environ["EVREN_UC"] = "b.example.org:444"   # legacy name still works
        c = config.load()
        self.assertEqual((c.endpoint, c.model), ("b.example.org:444", "m2"))

    def test_unknown_key_rejected(self):
        self.write("[evren]\ntoken = \"secret\"\n")
        with self.assertRaisesRegex(config.ConfigError, "unknown key"):
            config.load()

    def test_invalid_values(self):
        self.write('[run]\nbackend = "vm"\n')
        with self.assertRaises(config.ConfigError):
            config.load()
        self.write('[evren]\nquota_reset = "25:00"\n')
        with self.assertRaises(config.ConfigError):
            config.load()

    def test_dump_round_trip(self):
        c = config.Config(endpoint="gw.example.org:443", profiles=["go", "make"], quota_threshold=0.9)
        self.write(config.dump(c))
        back = config.load()
        self.assertEqual((back.endpoint, back.profiles, back.quota_threshold), (c.endpoint, c.profiles, 0.9))
        tomllib.loads(config.dump(c))


class TokenTests(IsolatedTest):
    def test_env_wins(self):
        os.environ["EVREN_API_KEY"] = " tok-env "
        self.assertEqual(config.load_token(), "tok-env")

    def test_legacy_env(self):
        os.environ["EVREN_API"] = "tok-legacy"
        self.assertEqual(config.load_token(), "tok-legacy")

    def test_credentials_file(self):
        config.write_private(paths.credentials_file(), "# x\nexport EVREN_API_KEY='tok-file'\n")
        self.assertEqual(config.load_token(), "tok-file")
        if sys.platform != "win32":
            self.assertEqual(os.stat(paths.credentials_file()).st_mode & 0o777, 0o600)

    def test_missing(self):
        self.assertEqual(config.load_token(), "")


if __name__ == "__main__":
    unittest.main()
