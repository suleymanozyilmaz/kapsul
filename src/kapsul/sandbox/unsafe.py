"""No sandbox: runs Claude Code directly on the host. Only with an explicit --unsafe-no-sandbox flag.

The tool allow/deny lists still apply, but they are not a security boundary: allowed commands (make, npm run,
test runners) run project code with your full user rights, network and credentials included.
"""
import os
import shutil

from kapsul.sandbox import Result, RunSpec, process


class NoSandbox:
    name = "none"

    def run(self, spec: RunSpec, log=print) -> Result:
        env = dict(os.environ)
        for k in list(env):
            if k.startswith(("ANTHROPIC_", "CLAUDE_")) or k in ("EVREN_API", "EVREN_API_KEY"):
                del env[k]
        env.update(spec.env)
        env.update(spec.secret_env)
        if spec.ca_file:
            env["NODE_EXTRA_CA_CERTS"] = str(spec.ca_file)
        argv = list(spec.command)
        argv[0] = shutil.which(argv[0]) or argv[0]   # claude.cmd on Windows
        code, out, err = process.run(argv, spec.task, env=env, cwd=spec.layout.worktree,
                                     new_session=True)
        return Result(code, out, err)
