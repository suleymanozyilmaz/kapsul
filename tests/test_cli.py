import io
import os
import sys
import unittest
from unittest import mock

from helpers import IsolatedTest, git

from kapsul import cli, config, paths


class CliTests(IsolatedTest):
    def test_init_non_interactive(self):
        with mock.patch.object(sys, "stdin", io.StringIO("tok-123\n")):
            self.assertEqual(cli.main(["init", "--endpoint", "https://gw.example.org/", "--token-stdin"]), 0)
        cfg = config.load()
        self.assertEqual(cfg.endpoint, "gw.example.org:443")
        self.assertEqual(config.load_token(), "tok-123")
        self.assertNotIn("tok-123", paths.config_file().read_text(encoding="utf-8"))

    def test_init_defaults_endpoint_and_saves_env_token(self):
        os.environ["EVREN_API_KEY"] = "tok-env"
        self.assertEqual(cli.main(["init"]), 0)
        self.assertEqual(config.load().endpoint, "evren-llmapi.ssyz.org.tr:443")
        del os.environ["EVREN_API_KEY"]
        self.assertEqual(config.load_token(), "tok-env")   # stored, survives a new shell

    def test_init_keeps_stored_token(self):
        config.write_private(paths.credentials_file(), "EVREN_API_KEY=old\n")
        os.environ["EVREN_API_KEY"] = "new"
        self.assertEqual(cli.main(["init"]), 0)
        del os.environ["EVREN_API_KEY"]
        self.assertEqual(config.load_token(), "old")

    def test_run_without_task_is_usage_error(self):
        self.assertEqual(cli.main(["run"]), 2)

    def test_run_outside_repo(self):
        os.environ["EVREN_API_KEY"] = "t"
        os.environ["EVREN_ENDPOINT"] = "gw.example.org"
        with mock.patch("kapsul.runner.choose"):
            self.assertEqual(cli.main(["run", "-m", "x", "--repo", str(self.tmp)]), 2)

    def test_repo_without_commits(self):
        os.environ["EVREN_API_KEY"] = "t"
        os.environ["EVREN_ENDPOINT"] = "gw.example.org"
        repo = self.tmp / "empty"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        (repo / "tasks.md").write_text("## A task\n", encoding="utf-8")
        for argv in (["run", "-m", "x", "--repo", str(repo)],
                     ["tasks", str(repo / "tasks.md"), "--repo", str(repo)]):
            with self.subTest(argv[0]), mock.patch("kapsul.runner.choose"), \
                    mock.patch("kapsul.cli._out") as out:
                self.assertEqual(cli.main(argv), 2)
                message = out.call_args.args[0]
                self.assertIn("has no commits yet", message)
                self.assertNotIn("not a git repository", message)

    def test_usage_empty(self):
        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            self.assertEqual(cli.main(["usage"]), 0)
        self.assertIn("0 tokens counted", out.getvalue())
        self.assertIn("daily limit not set", out.getvalue())
        os.environ["EVREN_DAILY_QUOTA"] = "25000000"
        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            cli.main(["usage"])
        self.assertIn("0 / 25,000,000", out.getvalue())

    def test_no_command_prints_help(self):
        with mock.patch.object(sys, "stdout", io.StringIO()):
            self.assertEqual(cli.main([]), 2)


if __name__ == "__main__":
    unittest.main()
