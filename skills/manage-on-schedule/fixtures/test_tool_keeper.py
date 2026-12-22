import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest


HERE = Path(__file__).resolve().parents[1]
SHELL = HERE / "tool-bash"
KEEPER = HERE / "tool-keeper.py"
SERVICE = ("import os, sys, time\nif os.fork(): sys.exit(0)\nos.setsid()\nprint(os.getpid(), flush=True)\n"
           "null = os.open(os.devnull, os.O_RDWR)\nos.dup2(null, 1)\nos.dup2(null, 2)\ntime.sleep(60)\n")


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def gone_within(pid, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


class ToolKeeper(unittest.TestCase):
    """What a manager's Bash tool shell leaves behind (`cmd &`) ends with the session; a service of its own session runs
    on."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.life = Path(self.directory.name) / "life"
        self.life.mkdir()
        os.mkfifo(self.life / "open")
        (self.life / "keepers").touch()
        self.writer = os.open(self.life / "open", os.O_RDWR)  # the CLI's end, as tool-life gives it
        self.started = []

    def tearDown(self):
        if self.writer is not None:
            os.close(self.writer)
        for pid in self.started:  # only what this test started, by the pid it printed
            if alive(pid):
                os.kill(pid, signal.SIGKILL)
        self.directory.cleanup()

    def tool_call(self, command, detached=True):
        """One Bash tool call as the CLI makes it: the tool shell in a new session and group (detached)."""
        env = dict(os.environ, RER_TOOL_LIFE=str(self.life))
        env.pop("RER_TOOL_KEPT", None)
        result = subprocess.run([str(SHELL), "-c", command], env=env, capture_output=True, text=True, timeout=30,
                                start_new_session=detached, check=True)
        pids = [int(line) for line in result.stdout.split()]
        self.started += pids
        return pids

    def close_session(self):
        os.close(self.writer)
        self.writer = None
        subprocess.run([sys.executable, "-I", "-B", str(KEEPER), "--wait", str(self.life)], timeout=30, check=True)

    def test_leftover_ends_with_the_session_and_a_service_runs_on(self):
        [leftover] = self.tool_call("sleep 60 > /dev/null 2>&1 & echo $!")
        [service] = self.tool_call("python3 -I -c '%s'" % SERVICE)
        time.sleep(1.5)
        self.assertTrue(alive(leftover), "work left running stays available while the session lives")
        self.close_session()
        self.assertTrue(gone_within(leftover, 2), "the leftover ends when the session's CLI has gone")
        self.assertTrue(alive(service), "a service in its own session is never signalled")

    def test_a_shell_not_detached_by_the_cli_is_never_signalled(self):
        [leftover] = self.tool_call("sleep 60 > /dev/null 2>&1 & echo $!", detached=False)
        self.close_session()
        time.sleep(1.5)
        self.assertTrue(alive(leftover), "outside a shell's own session the keeper does not arm")


if __name__ == "__main__":
    unittest.main()
