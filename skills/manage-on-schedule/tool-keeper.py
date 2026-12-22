"""Ends what a manager's Bash tool shell leaves behind (`cmd &`, nohup) once the session's CLI has gone.

tool-bash starts one keeper per tool shell: `tool-keeper.py LIFE SHELL_PID`. The CLI starts each tool shell as a new
session and process group (pid = pgid = sid), and the keeper stays in that group. It signals nothing but its own group,
through kill(0, ...): no recorded number, no pid file and no scan decides what it reaches. Every member of that group is
in the shell's session, so it descends from the shell by fork; nothing else can join. A process that started its own
session (a deliberate service) is in another group and never reached.

It arms only when its group is the session that SHELL_PID leads, i.e. under a tool shell the CLI detached. It then waits
until every writer of LIFE/open has closed: tool-life hands the only writer to the CLI, so that is the moment the CLI
ended, by a normal close, Stop or a crash. Then: TERM to its own group, up to GRACE seconds, SIGKILL to its own group.
It exits without signalling as soon as nothing else is left in its group. Each keeper holds a shared lock on
LIFE/keepers while it lives; `tool-keeper.py --wait LIFE` (tool-life, after the CLI) waits for every keeper to end.
"""
import fcntl
import os
import select
import signal
import stat
import sys
import time

GRACE = 5.0
WAIT = 2 * GRACE
LIBC = None


def others():
    """Whether a process other than this one is in this process group; None when the system will not say."""
    me, group = os.getpid(), os.getpgrp()
    if sys.platform == "darwin":
        import ctypes, ctypes.util
        global LIBC
        LIBC = LIBC or ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        buf = (ctypes.c_int * 4096)()
        n = LIBC.proc_listpgrppids(group, buf, ctypes.sizeof(buf))
        pids = [buf[i] for i in range(max(n, 0)) if buf[i] > 0]
    else:
        pids = []
        try:
            for name in os.listdir("/proc"):
                if name.isdigit():
                    try:
                        with open("/proc/%s/stat" % name, "rb") as f:
                            fields = f.read().rsplit(b")", 1)[1].split()
                    except OSError:
                        continue
                    if int(fields[2]) == group:
                        pids.append(int(name))
        except OSError:
            return None
    if me not in pids:  # a listing without this process is no answer
        return None
    return len(pids) > 1


def log(life, **row):
    """One line beside the session's LIFE folder (passes/tool-keeper.log): each group ended, each lifeline refused."""
    row.update(at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), pgid=os.getpgrp())
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(life)), "tool-keeper.log")
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(" ".join("%s=%s" % kv for kv in row.items()) + "\n")
    except OSError:
        pass


def end_group(life):
    """TERM, then SIGKILL, to this process's own group: the shell's leftovers and this keeper."""
    if others() is False:
        return
    os.kill(0, signal.SIGTERM)
    deadline = time.monotonic() + GRACE
    while time.monotonic() < deadline:
        if others() is False:
            log(life, ended="TERM")
            return
        time.sleep(0.05)
    log(life, ended="SIGKILL")
    os.kill(0, signal.SIGKILL)


def keep(life, shell):
    group = os.getpgrp()
    if not (shell == group == os.getsid(0) and group != os.getpid()):
        return 0  # not under a shell the CLI detached (its own startup shells stay in the session's group)
    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(number, signal.SIG_IGN)
    try:
        held = os.open(os.path.join(life, "keepers"), os.O_RDONLY | os.O_NOFOLLOW)
        fcntl.flock(held, fcntl.LOCK_SH)
        line = os.open(os.path.join(life, "open"), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        if not stat.S_ISFIFO(os.fstat(line).st_mode):
            raise OSError("LIFE/open is not a FIFO")
    except OSError as error:
        log(life, armed="no", error=type(error).__name__)
        return 0
    while True:
        # select can miss a FIFO's end when several keepers wait on it (seen on macOS), so each second the
        # keeper also reads: a read of nothing means every writer has closed, i.e. the CLI has ended.
        select.select([line], [], [], 1.0)
        try:
            if not os.read(line, 512):
                break
        except BlockingIOError:
            if others() is False:
                return 0
    end_group(life)
    return 0


def wait(life):
    """Waits, up to WAIT seconds, until no keeper of this session holds LIFE/keepers."""
    try:
        held = os.open(os.path.join(life, "keepers"), os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return 0
    deadline = time.monotonic() + WAIT
    while True:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return 0
        except BlockingIOError:
            if time.monotonic() > deadline:
                log(life, wait="deadline")
                return 0
            time.sleep(0.05)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--wait"]:
        sys.exit(wait(sys.argv[2]))
    sys.exit(keep(sys.argv[1], int(sys.argv[2])))
