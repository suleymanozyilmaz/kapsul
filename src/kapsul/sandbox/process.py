"""Running the sandboxed process: stdin task in, stdout/stderr captured, signals turned into an orderly stop."""
import contextlib
import signal
import subprocess
import sys


class Interrupted(Exception):
    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum

    @property
    def exit_code(self):
        return 128 + self.signum


@contextlib.contextmanager
def signals_raise():
    """SIGTERM/SIGHUP (and SIGINT) raise Interrupted, so `finally` blocks clean up containers and temp dirs."""
    names = ["SIGINT", "SIGTERM"] + ([] if sys.platform == "win32" else ["SIGHUP"])
    old = {}

    def handler(signum, _frame):
        raise Interrupted(signum)

    for n in names:
        s = getattr(signal, n)
        try:
            old[s] = signal.signal(s, handler)
        except (ValueError, OSError):   # not the main thread
            pass
    try:
        yield
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def run(argv, task: bytes, env=None, cwd=None, stop=None, grace=10.0, new_session=False):
    """Runs argv, feeding `task` on stdin. On a signal, calls stop(proc) (default: terminate), waits up to `grace`
    seconds, then kills. Re-raises Interrupted after the process is gone. Returns (code, stdout, stderr)."""
    kwargs = {"start_new_session": True} if new_session and sys.platform != "win32" else {}
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env, cwd=cwd, **kwargs)
    try:
        with signals_raise():
            out, err = proc.communicate(task)
    except (Interrupted, KeyboardInterrupt) as e:
        intr = e if isinstance(e, Interrupted) else Interrupted(signal.SIGINT)
        try:
            (stop or (lambda p: p.terminate()))(proc)
            try:
                proc.communicate(timeout=grace)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
        finally:
            raise intr from None
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
