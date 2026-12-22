"""Task sources (GitHub Issues, local markdown), label routing and the prompt given to the agent.

Local markdown, one file with many tasks:

    ## Empty password shows a stack trace
    labels: bug, p1
    id: empty-password

    Steps to reproduce ...

Every `## ` heading starts a task. Optional `labels:` and `id:` lines may follow the heading; the rest is the body.
A directory of .md files also works: one task per file, title from the first `# ` heading.
"""
import json
import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from kapsul import config as config_mod


class TaskError(Exception):
    pass


@dataclass
class Task:
    id: str
    title: str
    body: str = ""
    labels: list = field(default_factory=list)
    source: str = "local"        # local | github
    ref: str = ""                # issue URL or file path
    number: int = 0              # GitHub issue number
    order: int = 0               # position in the source (tie-breaker)

    def as_dict(self):
        return dict(self.__dict__)


def slug(text, limit=40):
    t = unicodedata.normalize("NFKD", text.translate(str.maketrans("ıİşŞğĞçÇöÖüÜ", "iIsSgGcCoOuU")))
    t = re.sub(r"[^A-Za-z0-9]+", "-", t.encode("ascii", "ignore").decode()).strip("-").lower()
    return (t[:limit].rstrip("-") or "task")


def _unique(tasks):
    seen = {}
    for t in tasks:
        base = t.id
        n = seen.get(base, 0)
        if n:
            t.id = f"{base}-{n + 1}"
        seen[base] = n + 1
    return tasks


META = re.compile(r"^(labels|id)\s*:\s*(.*)$", re.I)


def _parse_block(title, lines, ref, order):
    labels, tid, body_start = [], "", 0
    for i, line in enumerate(lines):
        m = META.match(line.strip())
        if m:
            if m.group(1).lower() == "labels":
                labels = [x.strip().lower() for x in m.group(2).split(",") if x.strip()]
            else:
                tid = m.group(2).strip()
            body_start = i + 1
        elif line.strip() and not m:
            break
    body = "\n".join(lines[body_start:]).strip()
    return Task(id=slug(tid or title), title=title.strip(), body=body, labels=labels, ref=ref, order=order)


def load_markdown(path) -> list:
    p = Path(path)
    if p.is_dir():
        tasks = []
        for i, f in enumerate(sorted(p.glob("*.md"))):
            lines = f.read_text(encoding="utf-8").splitlines()
            title, rest = f.stem, lines
            for j, line in enumerate(lines):
                if line.startswith("# "):
                    title, rest = line[2:], lines[:j] + lines[j + 1:]
                    break
            t = _parse_block(title, rest, str(f), i)
            t.id = slug(f.stem) if t.id == slug(title) else t.id
            tasks.append(t)
        return _unique(tasks)
    if not p.is_file():
        raise TaskError(f"task file not found: {p}")
    tasks, title, block = [], None, []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if title is not None:
                tasks.append(_parse_block(title, block, str(p), len(tasks)))
            title, block = line[3:], []
        elif title is not None:
            block.append(line)
    if title is not None:
        tasks.append(_parse_block(title, block, str(p), len(tasks)))
    if not tasks:
        raise TaskError(f"no tasks in {p}: every task starts with a '## ' heading")
    return _unique(tasks)


def load_github(repo="", labels=(), limit=50, cwd=None) -> list:
    gh = shutil.which("gh")
    if not gh:
        raise TaskError("GitHub CLI (gh) not found: install it and run `gh auth login`")
    cmd = [gh, "issue", "list", "--state", "open", "--limit", str(limit), "--json", "number,title,body,labels,url"]
    if repo:
        cmd += ["--repo", repo]
    for label in labels:
        cmd += ["--label", label]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=cwd)
    if r.returncode != 0:
        raise TaskError(f"gh issue list failed: {r.stderr.strip()}")
    out = []
    for i, it in enumerate(json.loads(r.stdout or "[]")):
        out.append(Task(id=f"gh-{it['number']}", title=it["title"], body=it.get("body") or "",
                        labels=[l["name"].lower() for l in it.get("labels") or []], source="github",
                        ref=it.get("url", ""), number=it["number"], order=i))
    return out


def load(source: str, cwd=None, labels=(), limit=50) -> list:
    """`github`, `github:owner/repo`, or a path to a markdown file/directory."""
    if source == "github" or source.startswith("github:"):
        return load_github(source.partition(":")[2], labels, limit, cwd)
    tasks = load_markdown(source)
    if labels:
        want = {l.lower() for l in labels}
        tasks = [t for t in tasks if want & set(t.labels)]
    return tasks[:limit]


# --- routing -------------------------------------------------------------------------------------------------------

def route(task: Task, cfg) -> str:
    """Model for a task: the first [[routes]] rule whose labels match (a rule without labels matches all),
    otherwise the default model. "claude" means: not delegated."""
    labels = set(task.labels)
    for r in cfg.routes:
        if not r.get("labels") or labels & set(r["labels"]):
            return r["model"]
    return cfg.model


def priority(task: Task, cfg) -> int:
    ranks = [cfg.priority_labels.index(l) for l in task.labels if l in cfg.priority_labels]
    return min(ranks) if ranks else len(cfg.priority_labels)


def plan(tasks, cfg):
    """[(task, model, priority rank)] in work order: highest priority first, then source order."""
    rows = [(t, route(t, cfg), priority(t, cfg)) for t in tasks]
    return sorted(rows, key=lambda r: (r[2], r[0].order))


def priority_name(rank, cfg):
    return cfg.priority_labels[rank] if rank < len(cfg.priority_labels) else "-"


def is_claude(model):
    return model.lower() == config_mod.CLAUDE


# --- prompt --------------------------------------------------------------------------------------------------------

PROMPT = """You are working on one task in this git repository. You run non-interactively: nobody can answer
questions, so decide yourself or stop as described below.

# Task {ref}: {title}

{body}

# How to work
- Make the smallest change that fully resolves the task. Do not refactor unrelated code.
- Follow the existing style. Add or update tests for the behaviour you change.
- Run the project's tests and make sure they pass before you finish.
- Commit your work on the current branch (`git add` + `git commit`) with a clear message{closes}.
- If the task is unclear, too large, or needs decisions that are not yours to make: do not guess.
  Make no changes and explain why.

# Your final answer
End with a short report in exactly this form:
SUMMARY: <one or two sentences: what you changed>
VERIFIED: <the commands you ran to check it and their result>
OPEN: <anything left undone or doubtful, or "none">
"""


def prompt(task: Task, feedback: str = "", check_output: str = "") -> str:
    ref = f"#{task.number}" if task.source == "github" else task.id
    text = PROMPT.format(ref=ref, title=task.title, body=task.body.strip() or "(no description)",
                         closes=f' that ends with "Fixes #{task.number}"' if task.source == "github" else "")
    if check_output:
        text += ("\n# The previous attempt failed the check\nYour earlier commits are on this branch. The project "
                 "check failed with this output (last lines). Fix the cause, run the check yourself, and commit:\n\n"
                 "```\n" + check_output.strip()[-4000:] + "\n```\n")
    if feedback:
        text += ("\n# Reviewer feedback on your previous attempt\nYour earlier commits are on this branch. Address "
                 "every point below, then commit:\n\n" + feedback.strip() + "\n")
    return text
