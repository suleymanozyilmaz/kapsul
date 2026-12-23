"""Git helpers. Every git command kapsul runs on the host is hardened.

The agent writes the working tree, so after a run the tree is untrusted: a planted `core.fsmonitor`, `core.hooksPath`
or a redirected `.git` file would run code the next time the operator calls git. kapsul therefore runs git with
system config ignored, fsmonitor and hooks disabled, and verifies git metadata before and after each run.
"""
import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

NULL_HOOKS = "/dev/null" if os.name != "nt" else "NUL"


def git(*args, cwd=None, check=True) -> str:
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    cmd = ["git", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={NULL_HOOKS}", *args]
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


class GitError(Exception):
    pass


class NoCommitsError(GitError):
    pass


@dataclass
class Layout:
    worktree: Path       # the agent's working directory (top level)
    gitdir: Path         # this worktree's git dir (.git or <common>/worktrees/<name>)
    common: Path         # shared git dir (objects, refs, hooks, config)
    branch: str
    linked: bool         # True for `git worktree add` worktrees

    @property
    def main_repo(self) -> Path:
        return self.common.parent if self.common.name == ".git" else self.common


def layout(path) -> Layout:
    p = Path(path).resolve()
    if git("rev-parse", "--is-inside-work-tree", cwd=p, check=False) != "true":
        raise GitError(f"not a git working tree: {p}")
    if not git("rev-parse", "--verify", "--quiet", "HEAD", cwd=p, check=False):
        raise NoCommitsError(f"{p} has no commits yet; make a first commit, then run kapsul again")
    top = Path(git("rev-parse", "--show-toplevel", cwd=p)).resolve()
    gitdir = Path(git("rev-parse", "--absolute-git-dir", cwd=top)).resolve()
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=top)).resolve()
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=top)
    return Layout(top, gitdir, common, branch, gitdir != common)


BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")


def add_worktree(repo, path: Path, branch: str, base: str = "HEAD") -> Layout:
    if not BRANCH_RE.fullmatch(branch) or ".." in branch:
        raise GitError(f"invalid branch name: {branch}")
    path.parent.mkdir(parents=True, exist_ok=True)
    git("worktree", "add", "-b", branch, str(path), base, cwd=repo)
    # A loose ref: sandboxes allow writing exactly this branch's ref file (packed refs could not be updated).
    return layout(path)


def refs(common: Path) -> dict:
    out = {}
    for line in git("for-each-ref", "--format=%(refname) %(objectname)", cwd=common).splitlines():
        name, _, sha = line.partition(" ")
        out[name] = sha
    return out


def _digest(p: Path):
    if p.is_symlink():
        return "link:" + os.readlink(p)
    if p.is_file():
        return hashlib.sha256(p.read_bytes()).hexdigest()
    if p.is_dir():
        return "dir:" + ",".join(sorted(x.name + "=" + str(_digest(x)) for x in p.iterdir()))
    return None


def sensitive_paths(lay: Layout):
    """Git metadata that must never change during a run: writing any of these lets the agent run code later,
    outside the sandbox, when the operator uses git (hooks, config, worktree redirections)."""
    items = [lay.common / "hooks", lay.common / "config", lay.common / "config.worktree",
             lay.common / "info" / "attributes", lay.gitdir / "config.worktree"]
    if lay.linked:
        items += [lay.gitdir / "commondir", lay.gitdir / "gitdir", lay.worktree / ".git", lay.gitdir / "hooks",
                  lay.gitdir / "config"]
    return items


def snapshot(lay: Layout) -> dict:
    return {"files": {str(p): _digest(p) for p in sensitive_paths(lay)}, "refs": refs(lay.common)}


def compare(lay: Layout, before: dict, after: dict):
    """Returns (changed metadata paths, foreign refs that moved: {ref: (old, new)})."""
    changed = [p for p, d in before["files"].items() if after["files"].get(p) != d]
    own = f"refs/heads/{lay.branch}"
    moved = {}
    for ref in set(before["refs"]) | set(after["refs"]):
        if ref == own:
            continue
        old, new = before["refs"].get(ref), after["refs"].get(ref)
        if old != new:
            moved[ref] = (old, new)
    return changed, moved


def restore_refs(lay: Layout, moved: dict):
    for ref, (old, _new) in moved.items():
        if old:
            git("update-ref", ref, old, cwd=lay.common)
        else:
            git("update-ref", "-d", ref, cwd=lay.common)
