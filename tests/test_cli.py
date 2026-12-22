import io
import os
import sys
import unittest
from unittest import mock

from helpers import IsolatedTest

from kapsul import cli, config, paths


class CliTests(IsolatedTest):
    def test_init_non_interactive(self):
        with mock.patch.object(sys, "stdin", io.StringIO("tok-123\n")):
            self.assertEqual(cli.main(["init", "--endpoint", "https://gw.example.org/", "--token-stdin"]), 0)
        cfg = config.load()
        self.assertEqual(cfg.endpoint, "gw.example.org:443")
        self.assertEqual(config.load_token(), "tok-123")
        self.assertNotIn("tok-123", paths.config_file().read_text(encoding="utf-8"))

    def test_run_without_task_is_usage_error(self):
        self.assertEqual(cli.main(["run"]), 2)

    def test_run_outside_repo(self):
        os.environ["EVREN_API_KEY"] = "t"
        os.environ["EVREN_ENDPOINT"] = "gw.example.org"
        with mock.patch("kapsul.runner.choose"):
            self.assertEqual(cli.main(["run", "-m", "x", "--repo", str(self.tmp)]), 2)

    def test_usage_empty(self):
        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            self.assertEqual(cli.main(["usage"]), 0)
        self.assertIn("0 / 15,000,000", out.getvalue())

    def test_no_command_prints_help(self):
        with mock.patch.object(sys, "stdout", io.StringIO()):
            self.assertEqual(cli.main([]), 2)


if __name__ == "__main__":
    unittest.main()
