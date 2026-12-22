import json
import tempfile
import unittest
from pathlib import Path

from kapsul import claude


class ProfileTests(unittest.TestCase):
    def test_detection(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertEqual(claude.detect_profiles(p), [])
            (p / "go.mod").write_text("module x\n")
            (p / "Makefile").write_text("all:\n")
            self.assertEqual(claude.detect_profiles(p), ["go", "make"])
            self.assertEqual(claude.resolve_profiles(p, ["python"]), ["python"])
            with self.assertRaises(ValueError):
                claude.resolve_profiles(p, ["cobol"])

    def test_go_vendor_flag(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertNotIn("GOFLAGS", claude.profile_env(["go"], p))
            (p / "vendor").mkdir()
            self.assertEqual(claude.profile_env(["go"], p)["GOFLAGS"], "-mod=vendor")
            self.assertEqual(claude.profile_env(["go"], p)["GOPROXY"], "off")


class CommandTests(unittest.TestCase):
    def test_command_shape(self):
        cmd = claude.command(12, ["go"], extra_allowed=["Bash(task:*)"])
        self.assertEqual(cmd[:2], ["claude", "-p"])
        self.assertEqual(cmd[cmd.index("--max-turns") + 1], "12")
        settings = json.loads(cmd[cmd.index("--settings") + 1])
        self.assertIs(settings["sandbox"]["allowUnsandboxedCommands"], False)
        self.assertIs(settings["sandbox"]["autoAllowBashIfSandboxed"], False)
        allowed = cmd[cmd.index("--allowedTools") + 1:cmd.index("--disallowedTools")]
        denied = cmd[cmd.index("--disallowedTools") + 1:]
        self.assertIn("Bash(go test:*)", allowed)
        self.assertIn("Bash(task:*)", allowed)
        for d in ("WebFetch", "Bash(git push:*)", "Bash(curl:*)", "Read(**/.env)"):
            self.assertIn(d, denied)
        self.assertFalse(set(allowed) & set(denied))

    def test_environment_pins_every_model_slot(self):
        env = claude.environment("https://gw.example.org", "m")
        for k in ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
                  "ANTHROPIC_DEFAULT_HAIKU_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL"):
            self.assertEqual(env[k], "m")
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", env)

    def test_parse_result(self):
        self.assertEqual(claude.parse_result('noise\n{"result": "done", "num_turns": 3}\n')["result"], "done")
        self.assertIsNone(claude.parse_result("Error: boom"))


if __name__ == "__main__":
    unittest.main()
