import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import IsolatedTest

from kapsul import config, tasks

MD = """# Backlog

Intro text is ignored.

## Login: boş şifre stack trace veriyor
labels: bug, P1
id: empty-password

Boş şifreyle giriş yapınca 500 dönüyor.

## Add CSV export
labels: feature, p2

Users want CSV.

## Rework the auth layer
labels: architecture, p0

## Typo in footer
"""


class MarkdownTests(unittest.TestCase):
    def test_single_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "tasks.md"
            f.write_text(MD, encoding="utf-8")
            ts = tasks.load_markdown(f)
        self.assertEqual([t.id for t in ts], ["empty-password", "add-csv-export", "rework-the-auth-layer", "typo-in-footer"])
        self.assertEqual(ts[0].labels, ["bug", "p1"])
        self.assertEqual(ts[0].body, "Boş şifreyle giriş yapınca 500 dönüyor.")
        self.assertEqual(ts[0].title, "Login: boş şifre stack trace veriyor")
        self.assertEqual(ts[3].labels, [])

    def test_directory(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "01-fix.md").write_text("# Fix the parser\nlabels: bug\n\nBody here\n", encoding="utf-8")
            (Path(d) / "02-doc.md").write_text("No heading, just text\n", encoding="utf-8")
            ts = tasks.load_markdown(d)
        self.assertEqual([(t.id, t.title, t.labels) for t in ts],
                         [("01-fix", "Fix the parser", ["bug"]), ("02-doc", "02-doc", [])])

    def test_duplicate_ids_and_empty(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t.md"
            f.write_text("## Same\n## Same\n", encoding="utf-8")
            self.assertEqual([t.id for t in tasks.load_markdown(f)], ["same", "same-2"])
            f.write_text("no tasks here\n", encoding="utf-8")
            with self.assertRaises(tasks.TaskError):
                tasks.load_markdown(f)

    def test_slug_turkish(self):
        self.assertEqual(tasks.slug("Çalışma dizini ŞİFRE güncellemesi"), "calisma-dizini-sifre-guncellemesi")


class GithubTests(unittest.TestCase):
    def test_load_github(self):
        out = json.dumps([{"number": 7, "title": "Crash", "body": "b", "labels": [{"name": "Bug"}], "url": "u"}])
        with mock.patch("shutil.which", return_value="gh"), \
             mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=out, stderr="")) as run:
            ts = tasks.load("github:o/r", labels=["bug"], limit=5)
        self.assertEqual((ts[0].id, ts[0].number, ts[0].labels, ts[0].source), ("gh-7", 7, ["bug"], "github"))
        cmd = run.call_args[0][0]
        self.assertIn("--repo", cmd)
        self.assertEqual(cmd[cmd.index("--label") + 1], "bug")


class RoutingTests(IsolatedTest):
    def test_default_routes_and_priority(self):
        cfg = config.Config()
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "tasks.md"
            f.write_text(MD, encoding="utf-8")
            plan = tasks.plan(tasks.load_markdown(f), cfg)
        self.assertEqual([(t.id, m) for t, m, _ in plan], [
            ("rework-the-auth-layer", "claude"), ("empty-password", cfg.model),
            ("add-csv-export", cfg.model), ("typo-in-footer", cfg.model)])

    def test_configured_routes(self):
        p = Path(self.tmp / "config" / "config.toml")
        p.parent.mkdir(parents=True)
        p.write_text('[[routes]]\nlabels = ["bug"]\nmodel = "deepseek"\n\n[[routes]]\nlabels = ["feature"]\n'
                     'model = "glm"\n\n[[routes]]\nmodel = "claude"\n', encoding="utf-8")
        cfg = config.load()
        mk = lambda *labels: tasks.Task(id="x", title="x", labels=list(labels))
        self.assertEqual(tasks.route(mk("bug", "feature"), cfg), "deepseek")   # first match wins
        self.assertEqual(tasks.route(mk("feature"), cfg), "glm")
        self.assertEqual(tasks.route(mk("docs"), cfg), "claude")               # catch-all rule
        back = config.load()
        self.assertEqual(len(back.routes), 3)

    def test_bad_route_rejected(self):
        p = Path(self.tmp / "config" / "config.toml")
        p.parent.mkdir(parents=True)
        p.write_text('[[routes]]\nlabels = ["bug"]\n', encoding="utf-8")
        with self.assertRaises(config.ConfigError):
            config.load()


class PromptTests(unittest.TestCase):
    def test_prompt_parts(self):
        t = tasks.Task(id="gh-7", title="Crash", body="It crashes", source="github", number=7)
        p = tasks.prompt(t)
        self.assertIn("# Task #7: Crash", p)
        self.assertIn('"Fixes #7"', p)
        self.assertIn("SUMMARY:", p)
        p2 = tasks.prompt(t, feedback="Rename the helper", check_output="FAIL test_x")
        self.assertIn("Reviewer feedback", p2)
        self.assertIn("FAIL test_x", p2)


if __name__ == "__main__":
    unittest.main()
