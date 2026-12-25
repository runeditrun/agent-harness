"""PreToolUse guard for a scheduled session. It keeps the owner's limits that a command can break by itself:

- secrets: the company's key store and its connection to the Business, this user's .env, private keys and sign-in files, and
  another company's folder are not read or written;
- Stop: nothing schedules work outside the starter, a signal reaches only this session's own children, and the pack and
  the runner's files (which hold this guard and Stop) stay the runner's (under a sealed start the seal holds the pack,
  launch/, ENV.sh, handover.json and sandbox/rer itself);
- the owner's own acts: payments, provider sign-ins and approvals, passwords and new keys are prepared, never done here;
- the company's own file of what is off limits: the names its company/excluded-sources.json keeps off limits are not reached,
  and words to people go through the company's tools, where its signed policy applies, never straight to a sender's API.

Everything else is allowed. Every refusal says what to do instead. It reads explicit inputs and is not a sandbox."""

from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unicodedata
from urllib.parse import urlsplit

PACK = Path(__file__).resolve().parents[2]
EXCLUDED = PACK / "company" / "excluded-sources.json"
RUNNER_FILES = ("pack", "pass-policy.json", "handover.json", "pass.env", "ENV.sh", "launch", "sandbox/rer",
                "release-watch.json", "passes/.lock", "passes/.specialist-lock", "passes/guard.log", "passes/routes.log",
                ".rer", ".rer-home")  # the pack, and the company's rer with its pairing and starter settings
# What the seal itself closes to writes (starter/seal.sb, "Closed again inside the company"). Under the seal these are left
# to it: the guard follows only a plain `cd` and no variable, so its guess only refuses ordinary work there. An unsealed
# company keeps the guard's rule.
SEALED = ("pack", ".rer", "handover.json", "ENV.sh", "launch", "sandbox/rer")
# What a company's own rer keeps: its credential and tokens for the Business, and the owner's Cloudflare login (`rer cloudflare`).
RER_SECRETS = (".rer-home/business", ".rer-home/config/.wrangler")
SECRET_ENV = ("ORCH_CREDS_STORE", "ORCH_CREDS_ROUTES", "RER_BUSINESS_CREDENTIAL_DIR")
# This user's own private keys and sign-in files, under their home. ssh and ssh-add may name a key: they use it, never print it.
HOME_SECRETS = (".env", ".orchestrator", ".ssh", ".aws/credentials", ".netrc", ".config/gh/hosts.yml",
                ".claude/.credentials.json", ".codex/auth.json")
AGENT_SIGN_IN = (("CLAUDE_CONFIG_DIR", ".credentials.json"), ("CODEX_HOME", "auth.json"))
KEY_USERS = {"ssh", "ssh-add"}
KEYCHAIN_READ = re.compile(r"find-(?:generic|internet)-password|dump-keychain|export")
WRITE_VERBS = {"rm", "rmdir", "mv", "touch", "truncate", "chmod", "chown", "tee", "mkdir", "unlink", "shred"}
TARGET_VERBS = {"cp", "ln", "install", "rsync"}  # only the last operand is written
SCHEDULERS = {"launchctl", "crontab", "at", "batch", "setsid", "pkill", "killall"}
# Every command word is read as the shell would run it (shell_segments): `at`, `kill` or `sign-in` in quoted prose or in a
# note's here-document is data, while sh -c, eval and ssh text, $(…) and `…` outside single
# quotes, and a here-document a shell reads are commands.
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
MAILERS = {"sendmail", "mail", "mailx"}
# Programs that show names and sizes, never a file's contents.
NAMES_ONLY = {"ls", "find", "stat", "du", "test", "["}
WRAPPERS = {"sudo", "env", "command", "builtin", "exec", "nohup", "time", "nice", "xargs", "timeout"}
REDIRECT = re.compile(r"(?<![<>&\d])\d?>>?\|?\s*(?!&)('[^']+'|\"[^\"]+\"|[^\s;&|()<>]+)")
SEGMENTS = re.compile(r"\|\||&&|[;|&\n()`]|\$\(")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit", "apply_patch"}
READ_TOOLS = {"Read", "Glob", "Grep", "NotebookRead"}
SHELL_TOOLS = {"Bash", "exec_command", "Shell"}

SECRET = ("key values stay in the key store: use a key through `rer business run --grant`, door-call.py or the tool's own "
          "command, which read it for you")
OTHER_COMPANY = "another company's folder is its own: work from this company's record, tools and Business"
RUNNER = ("{} is the runner's: the starter and runner keep it. Read it if you need it; write your notes in the record, "
          "your own skills and tools in its skills/ folder, and your files in work/")
SCHEDULE = ("work that outlives this session goes in the record, and the time you want your next session in next-session, "
            "where the starter runs it and Stop can end it; end your own processes by their exact PID")
OFF_LIMITS = "{} is kept off limits by this company (pack/company/excluded-sources.json): use its replacement"
RELAY_KEY = ("{0} is a relay source this company keeps off limits (pack/company/excluded-sources.json) outside its own work/ "
             "folder: name your own copy by its full path, {1}/{0}/...")
MAILER = "send words to people through the company's tool (its door) so the signed policy applies to them"
OWNER_ACT = ("{} is the owner's own act (a payment, a provider sign-in or approval, a password or a new key): prepare everything, "
             "then ask them for that one act")
UNREADABLE = "the guard could not read this input: run it as a plain command, or write the script to work/ and run the file"

CREDENTIAL = r"(?:token|secret|password|passwd|api[_-]?key|private[_-]?key|authorization|cookie|credential)"
REDACT = re.compile(rf"(?i)\b(?:bearer|basic)\s+|\b[\w-]*{CREDENTIAL}[\w-]*[\\\"']*\s*[=:]|--[\w-]*{CREDENTIAL}[\w-]*\s+"
                    r"|://[^/\s@]+@|-----BEGIN [^\n]*PRIVATE KEY")
OPAQUE = re.compile(r"[A-Za-z0-9+/_=-]{40,}")
# The owner's own acts, less `secret put`, an ordinary deploy step. Matched in command words and URLs, never in prose.
OWNER_WORD = re.compile(r"(?i)\b(?:billing[._-](?:pay|subscribe|checkout)|payments?[._-](?:create|send|confirm)|password[._-](?:set|reset)"
                        r"|(?:api[._-])?token[._-]create|decisions?[._-]approve)\b")
SIGN_IN = {"disconnect", "login", "signin", "sign-in", "signup", "sign-up", "connect", "authorize", "approve"}
SIGN_IN_TOOLS = {"wrangler", "cloudflare", "gh", "npm", "stripe", "vercel", "netlify", "firebase", "gcloud", "aws", "fly",
                 "flyctl", "heroku", "supabase", "railway", "doctl", "az", "rer", "provider", "business"}
OWNER_PATH = re.compile(r"(?i)/(?:tokens|payments?|charges|checkout|payment_intents)(?:[/?#.]|$)")
SEND_PATH = re.compile(r"(?i)/(?:invitations?|invites?|messages?|emails?|mail|sms|send|notify|notifications?)(?:[/?#.]|$)")
SENDER_KEYS = re.compile(r"\b(?:TWILIO_[A-Z0-9_]+|SENDGRID_API_KEY)\b")
HTTP_CLIENTS = {"curl", "wget", "xh", "http", "https"}
HTTP_WRITE = re.compile(r"^(?:-[A-Za-z]*X\S*|--request|--method)$|^-[a-zA-Z]*[dFTK]|^--(?:data[\w-]*|form[\w-]*|json|upload-file|post-data|post-file|body-data|body-file)\b")
RELAY_CALL = re.compile(r"(?i)read[_-]?relay")


def inside(path, root):
    return path == root or root in path.parents


def impossible_sibling(sibling):
    """A long argument can be prose. The folder lookup itself must fail, independently of its markers."""
    try:
        sibling.lstat()
    except OSError as error:
        if error.errno != errno.ENAMETOOLONG:
            raise
        # The whole path might be too long. A real macOS name can also have a longer decomposed
        # spelling. Count base characters in its composed form, never bytes or the marker path.
        name = unicodedata.normalize("NFC", sibling.name)
        bases = sum(not unicodedata.category(c).startswith("M") for c in name)
        return 0 < os.pathconf(sibling.parent, "PC_NAME_MAX") < bases
    return False


def masked(value):
    if isinstance(value, dict):
        return {k: "<redacted>" if re.search(CREDENTIAL, k, re.I) else masked(v) for k, v in value.items()}
    if isinstance(value, list):
        return [masked(v) for v in value]
    if isinstance(value, str):
        if match := REDACT.search(value):
            value = value[:match.start()] + "<redacted>"
        return OPAQUE.sub("<redacted>", value)
    return value


def words_of(text):
    try:
        return shlex.split(text, comments=False)
    except ValueError:
        return text.split()


def host_of(token):
    text = token if "://" in token else ("//" + token if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+(?:[:/?#]\S*)?", token) else "")
    try:
        return (urlsplit(text).hostname or "").casefold().rstrip(".") if text else ""
    except ValueError:
        return ""


HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
SUBSTITUTION = re.compile(r"\$\([^)]*\)?|`[^`]*`?")


def bodies(match):
    """A here-document's body is data, except what an unquoted one runs (its $(…) and `…`), or all of it when a shell on
    its first line reads it (`bash <<EOF`, `cat <<EOF | sh`)."""
    line = match.string[match.string.rfind("\n", 0, match.start()) + 1:match.start()] + match[0].split("\n", 1)[0]
    if any(Path(w[0]).name in SHELLS for w in (unwrap(words_of(part.strip())) for part in SEGMENTS.split(line)) if w):
        return match[0]
    head = match[0][:match.start(3) - match.start(0)]
    runs = "" if match[1] else "\n".join(SUBSTITUTION.findall(match[3]))
    return head + runs + "\n" + match[2]


def substitutions(text):
    """The $(…) and `…` the shell runs in text: outside single quotes and not escaped."""
    found, quote, i = [], "", 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if c in "'\"" and quote in ("", c):
            quote = "" if quote else c
        elif quote != "'" and c == "`":
            end = i + 1
            while end < len(text) and text[end] != "`":
                end += 2 if text[end] == "\\" else 1
            found.append(text[i + 1:end])
            i = end
        elif quote != "'" and text.startswith("$(", i):
            depth, end = 1, i + 2
            while end < len(text) and depth:
                depth += {"(": 1, ")": -1}.get(text[end], 0)
                end += 1
            found.append(text[i + 2:end - (depth == 0)])
            i = end - 1
        i += 1
    return found


def shell_segments(command, depth=0):
    """The commands the shell would run, quotes kept: split at ; & | ( ) and newlines outside quotes, and into $(…) and
    `…` outside single quotes and the text sh -c, eval and ssh run; here-document bodies are data unless a shell reads
    them. None if the quotes do not close."""
    command = HEREDOC.sub(bodies, command)
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
        lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
        tokens = list(lex)
    except ValueError:
        return None
    segments, words = [], []
    for token in tokens + [";"]:
        if token == "$" or (token and set(token) <= set(";&|()\n")):
            if words:
                segments.append(words)
            words = []
            continue
        words.append(token)
    texts = substitutions(command)
    for words in segments:
        for i, word in enumerate(words[:-1]):  # sh -c, bash -lc, also after find -exec, xargs or nohup
            if Path(word).name in SHELLS:
                flag = next((j for j in range(i + 1, len(words) - 1) if re.fullmatch(r"-[a-z]*c[a-z]*", words[j])), None)
                texts += [] if flag is None else [words[flag + 1]]
        if (head := unwrap(words)) and Path(head[0]).name in ("eval", "ssh"):
            key = "-i" if Path(head[0]).name == "ssh" else None  # the key ssh is told to use (-i FILE) is no command
            texts.append(" ".join(w for before, w in zip(head, head[1:]) if key not in (before, w)))
    for text in texts if depth < 3 else []:
        inner = shell_segments(text, depth + 1)
        if inner is None:
            return None
        segments += inner
    return segments


# Following `cd` (Guard.legs). A command is read piece by piece only while it stays plain: words, quotes, simple variables,
# a simple $(…), redirects, here-documents and the operators below. At anything else the reading ends.
VARIABLE = r"\$(?:\w+(?!\w)|\{\w+\}|[?#!@*$-])"
SIMPLE_SUB = r"\$\((?:[^()'\"`$\\#<\n]|'[^'()]*'|\"[^\"()$`\\]*\"|\$\w+(?!\w))*\)"
PIECE = re.compile(rf"""(?P<blank>[ \t]+)|(?P<op>&&|\|\||\|&|;(?!;)|\n|\||&(?!>))
    |(?P<here><<-?[ \t]*(?P<quote>['"]?)(?P<end>\w+)(?P=quote)(?=[\s;&|<>]|$))
    |(?P<redirect>&>>?|<>|>>|>\||>&|<&|>|<(?!<))|(?P<single>'[^']*')
    |(?P<double>"(?:[^"\\`$]|\\.|{VARIABLE}|{SIMPLE_SUB}|\$(?=[^\w{{(\[@*\#?$!-]))*")
    |(?P<escape>\\.)|(?P<live>{VARIABLE}|{SIMPLE_SUB})|(?P<text>[^\s;&|<>()'"\\`$]+)""", re.S | re.X)
PLAIN_COMMENT = re.compile(r"#[^\n;&|`$()<>'\"\\]*(?=\n|$)")
# A command that can move the shell, or what a path means, in a way the text does not show; `mv` and `ln` can move the
# folder the shell stands in, or point a new link out of it.
UNFOLLOWED = {"pushd", "popd", "eval", "mv", "ln"}  # as any word: `git mv`, `find -exec mv`
UNFOLLOWED_VERBS = {"dirs", "source", ".", "trap", "alias", "unalias", "shopt", "setopt", "unsetopt", "emulate", "enable",
                    "function", "case", "select", "coproc", "zmodload", "autoload", "cd"} | UNFOLLOWED
OPENS, CLOSES = {"if", "for", "while", "until", "{"}, {"fi", "done", "}"}
KEYWORDS = OPENS | CLOSES | {"then", "elif", "else", "do", "!", "time"}
REMOVES = {"rm", "rmdir", "unlink", "chmod", "chown", "git", "rsync", "tar", "unzip", "xargs", "-delete"} | SHELLS
OWN_FOLDER = {"ssh", "xargs", "tar", "bsdtar", "-execdir", "-okdir"} | SHELLS  # they read a path from a folder of their own
FOLDER_OPTION = re.compile(r"(-\w*C|--(?:directory|chdir|cwd|dir|prefix|git-dir|work-tree|root))(?:=(.*))?", re.S)


def plain_commands(text):
    """The simple commands of a plain text in order: (start, end, words, redirect targets, operator before, operator after).
    A word is (its value, whether the shell would still expand it). Where the text stops being plain it ends with
    (start of that command, len(text), None, None, "", "")."""
    at = start = 0
    words, targets, pending, before, word, live, redirected = [], [], [], "", None, False, False
    unread = lambda: (start, len(text), None, None, "", "")
    while True:
        piece = PIECE.match(text, at) if at < len(text) else None
        if at < len(text) and not piece:
            yield unread()
            return
        kind, found = (piece.lastgroup, piece[0]) if piece else ("op", "")
        kind = "here" if kind in ("quote", "end") else kind
        if kind == "text" and word is None and found[0] == "#":
            if not (comment := PLAIN_COMMENT.match(text, at)) or [w for w, _ in words[:1]] == ["cd"]:
                yield unread()
                return
            at = comment.end()
            continue
        at = piece.end() if piece else at
        if kind in ("single", "double", "escape", "live", "text"):
            if kind == "text":
                live = live or bool(re.search(r"[*?\[\]{}]", found)) or word is None and found[0] in "~="
            elif kind == "live" or kind == "double" and re.search(rf"(?<!\\)(?:\\\\)*{VARIABLE}|\$\(", found):
                live = True
            for inner in re.findall(SIMPLE_SUB, found) if kind in ("double", "live") else []:
                segments = shell_segments(inner[2:-1])
                if segments is None or any(UNFOLLOWED_VERBS & set(s) for s in segments):
                    yield unread()
                    return
            value = {"single": found[1:-1], "double": re.sub(r'\\(["\\$`])', r"\1", found[1:-1]), "escape": found[1:]}
            word = (word or "") + value.get(kind, found)
            continue
        if word is not None:  # a blank, a redirect or an operator ends the word
            if redirected:
                targets.append((word, live))
            elif not (kind == "redirect" and word.isdigit() and text[piece.start() - 1] == word[-1]):
                words.append((word, live))
            word, live, redirected = None, False, False
        if kind == "here":
            pending.append((piece["end"], bool(piece["quote"]), found.startswith("<<-")))
        elif kind == "redirect":
            redirected = True
        elif kind == "op":
            if pending and found not in ("\n", ""):  # the rest of a here-document's line belongs with it
                if found == "&":
                    yield unread()
                    return
                words.append((found, False))
                continue
            for end, quoted, tabs in pending:
                body = re.compile(rf"(?P<body>.*?)^{chr(9) + '*' if tabs else ''}{end}(?:\n|\Z)", re.S | re.M).match(text, at)
                if not body or not quoted and re.search(r"`|\$\(", body["body"]):
                    yield unread()
                    return
                at = body.end()
            if words or targets or pending:
                yield start, at, words, targets, before, found
                before = found
            elif found and found != "\n":
                before = found
            elif before not in ("&&", "||", "|", "|&"):
                before = found
            words, targets, pending, start = [], [], [], at
            if not found:
                return


def unwrap(words):
    """A command's words less its variable settings and wrappers (env, nohup, timeout N, xargs and the rest)."""
    while words and (re.fullmatch(r"[A-Za-z_]\w*=.*", words[0]) or Path(words[0]).name in WRAPPERS):
        wrapper, words = Path(words[0]).name, words[1:]
        while words and words[0].startswith("-"):
            words = words[1:]
        if wrapper == "timeout" and words:
            words = words[1:]
    return words


def ancestors():
    """This hook's parent processes: the agent, run-agent.sh, run-pass.sh and the starter above them."""
    pids, pid = set(), os.getppid()
    for _ in range(12):
        if pid <= 1:
            break
        pids.add(pid)
        try:
            pid = int(subprocess.check_output(["ps", "-o", "ppid=", "-p", str(pid)], text=True,
                                              stderr=subprocess.DEVNULL).strip())
        except (OSError, ValueError, subprocess.CalledProcessError):
            break
    runner = os.environ.get("MANAGER_RUNNER_PID", "")
    if runner.isdecimal():
        pids.add(int(runner))
    return pids


def own_child(pid, runner):
    """Whether pid descends from the session's runner (stop only your own children, by PID)."""
    for _ in range(64):
        try:
            pid = int(subprocess.check_output(["ps", "-o", "ppid=", "-p", str(pid)], text=True,
                                              stderr=subprocess.DEVNULL).strip())
        except (OSError, ValueError, subprocess.CalledProcessError):
            return False
        if pid == runner:
            return True
        if pid <= 1:
            return False
    return False


class Guard:
    def __init__(self, company, record, session):
        self.company = Path(company).resolve()
        self.record = Path(record).resolve()
        self.session = session
        policy = self.company / "pass-policy.json"
        config = json.loads(policy.read_text()) if policy.is_file() else {}
        excluded = json.loads(EXCLUDED.read_text()) if EXCLUDED.is_file() else {}
        fold = lambda values: [str(v).strip().casefold() for v in values or [] if str(v).strip()]
        self.hosts = fold(excluded.get("hosts"))
        # relay_keys and relay_paths select what the Business read relay reads. A relay path keeps its path meaning here
        # (its components, wherever they appear); a relay key is matched in a read_relay call, an address and a path, except
        # a path inside the company's own work/ folder, where it only names the company's own copy.
        self.relay_paths = [p.strip("/") for p in fold(excluded.get("relay_paths")) if p.strip("/")]
        self.relay_keys = fold(excluded.get("relay_keys"))
        self.names = fold(excluded.get("paths")) + fold(excluded.get("literals")) + self.relay_paths
        # The company's doors: the launcher's write hosts (pass-policy.json), where the signed policy is applied to a send.
        self.doors = fold(config.get("write_hosts"))
        self.work = (self.company / "work").resolve()
        self.secrets = [self.company / name for name in ("creds", "pass.env", "ENV.sh", *RER_SECRETS)]
        self.secrets += [Path(os.environ[k]) for k in SECRET_ENV if os.environ.get(k)]
        self.secrets = [p.resolve() for p in self.secrets]
        home = Path.home()
        self.home_secrets = [home / name for name in HOME_SECRETS]
        self.home_secrets += [Path(os.environ[key]) / name for key, name in AGENT_SIGN_IN if os.environ.get(key)]
        self.home_secrets = [p.resolve() for p in self.home_secrets]
        self.sealed = os.environ.get("STARTER_SEALED") == "1"

    # Paths
    def resolve(self, value, cwd):
        value = os.path.expandvars(os.path.expanduser(value.lstrip("@")))
        return (cwd / value).resolve() if value else cwd

    def legs(self, command, cwd):
        """The command cut where a plain `cd DIR` moves the shell: (text, the folders it may run in). Every path in a leg
        must be allowed from each of its folders. A `cd` that may not have run (after ||, or into a folder that may be
        gone) keeps the folder before it too. From anything that cannot be followed (a subshell, a variable, `cd -`,
        pushd, a script read in, a loop with a `cd` in it) the rest is read from the session's folder, as without a
        `cd`, and from every folder seen."""
        if not re.search(r"(?<![\w/.-])cd(?![\w/.-])", command) or "CDPATH" in command or os.environ.get("CDPATH"):
            return [(command, [cwd])]
        legs, seen, done, sure, made = [], {cwd}, {cwd}, True, set()  # done, failed: where the shell is by the last status
        failed, run, depth, moved, block = set(), {cwd}, 0, False, None  # block: the open loop, if or { }, where it began
        for start, end, words, targets, before, after in plain_commands(command):
            # What cannot be followed inside a block changes all of it: a loop runs what stands before it again.
            rest = lambda at, *more: (legs[:block[0]] + [(command[block[1]:], sorted(seen | set(more)))] if depth and block
                                      else legs + [(command[at:], sorted(seen | set(more)))])
            if words is None:
                return rest(start)
            names = [w if "/" not in w or re.match(r"[A-Za-z_]\w*=", w) else Path(w).name for w, _ in words]
            skipped = failed if before == "&&" else done if before == "||" else set()
            run = {"&&": done, "||": failed}.get(before, run if before in ("|", "|&") else done | failed)
            moved = moved and (depth > 0 or before in ("&&", "||", "|", "|&"))
            first = 0
            while first < len(names) and (names[first] in KEYWORDS or re.match(r"[A-Za-z_]\w*=", names[first])):
                if not depth and names[first] in OPENS:
                    block = (len(legs), start)
                depth += (names[first] in OPENS) - (names[first] in CLOSES)
                first += 1
                if names[first - 1] == "for":
                    break
            if "cd" in names:
                target, live = words[1] if len(words) > 1 else ("~", True)
                guess = [g for g in (self.resolve(target, p) for p in run or seen) if not re.search(r"[$`*?\[{]", str(g))]
                if (names[0] != "cd" or len(words) != 2 or live or not target or target[0] in "-+" or depth or "|" in (before, after)
                        or after in ("&", "|&") or "|&" == before or any(t not in ("/dev/null", "1", "2") for t, _ in targets)):
                    return rest(start, *guess)
                there = {Path(os.path.normpath(p / target)) for p in run or seen}
                exists = all(os.path.isdir(p) and os.access(p, os.X_OK) for p in there)
                if not exists and not all(any(inside(m, p) for m in made) for p in there):
                    return rest(start, *guess)
                legs.append((command[start:end], sorted(run or seen)))
                there |= {p.resolve() for p in there}  # `cd ..` goes back up a link's own path; other paths go through it
                stays = set() if exists and sure else run
                done, failed = there | (skipped if before == "||" else set()), stays | (skipped if before == "&&" else set())
                seen, moved = seen | there, True
                continue
            plain = unwrap(names[first:])
            verb, live = (plain[0], words[-len(plain)][1]) if plain and names[first - 1:first] != ["for"] else ("", False)
            joined = any(w in ("&&", "||", "|", "|&", ";") for w in names)  # a here-document's line, read whole
            if (UNFOLLOWED & set(names) or UNFOLLOWED_VERBS & (set(names) if joined else {verb})
                    or live
                    or verb == "set" and not all(re.fullmatch(r"-[eux]+o?|-o|pipefail", w) for w in names[first + 1:])):
                return rest(start)
            here = seen if not run or OWN_FOLDER & set(names) else run
            if verb == "mkdir":
                made |= {self.resolve(w, p) for w, _ in words[first:] for p in run or seen}
            for (word, _), (value, _) in zip(words, words[1:] + [("", False)]):
                if here != {cwd} and (option := FOLDER_OPTION.fullmatch(word)):
                    here = here | {self.resolve(option[2] or value, p) for p in here}
            legs.append((command[start:end], sorted(here)))
            sure = sure and not REMOVES & set(names)
            done, failed = run | (skipped if before == "||" else set()), run | (skipped if before == "&&" else set())
            if after == "&" and moved:  # the whole list ran in the background: the shell itself never moved
                return rest(end)
        return legs

    def secret_or_foreign(self, path):
        if any(inside(path, s) for s in self.secrets):
            return SECRET
        if inside(path, self.company):
            return None
        if any(inside(path, s) for s in self.home_secrets):
            return SECRET
        parent = self.company.parent
        if inside(path, parent) and path != parent:
            sibling = parent / path.relative_to(parent).parts[0]
            for name in ("handover.json", "pass-policy.json", *RER_SECRETS):
                try:
                    (sibling / name).stat()
                except (FileNotFoundError, NotADirectoryError):
                    continue
                except OSError as error:
                    if error.errno == errno.ENAMETOOLONG and impossible_sibling(sibling):
                        return None
                    raise
                return OTHER_COMPANY
        return None

    def written(self, path):
        if rule := self.secret_or_foreign(path):
            return rule
        if inside(path, PACK) and not self.sealed:
            return RUNNER.format("the pack")
        for name in RUNNER_FILES:
            if self.sealed and name in SEALED:
                continue
            if inside(path, (self.company / name).resolve()):
                return RUNNER.format(name)
        passes = self.company / "passes"
        if path.parent == passes and path.name.startswith(".tool-"):
            return RUNNER.format("passes/.tool-*")
        return None

    # Names the company keeps off limits
    def off_limits(self, text, cwd, relay=False):
        """A host, or a name inside a path or address. Prose that mentions a source is never matched. In a read_relay call
        (`relay`, or the word in text) every word is matched against the relay's keys and paths. A relay key in a path
        inside the company's own work/, read both from cwd and from the company folder, names the company's own copy."""
        relay = bool(self.relay_keys or self.relay_paths) and (relay or bool(RELAY_CALL.search(text)))
        for raw in re.findall(r"[^\s'\"`<>|;&()]+", text):
            token = raw.casefold()
            host = host_of(token)
            if host and any(host == h or host.endswith("." + h) for h in self.hosts):
                return OFF_LIMITS.format(host)
            if relay and (word := set(re.split(r"[/?#&=:,\\{}\[\]]", token)) & set(self.relay_keys + self.relay_paths)):
                return OFF_LIMITS.format(min(word))
            if "/" not in token and not host:
                continue
            parts = [p for p in re.split(r"[/?#&=]", token) if p]
            for name in self.names + self.relay_keys:
                if ("/" in name or "." in name) and name in token or name in parts:
                    if name not in self.names and not host:
                        if all(inside(self.resolve(raw, at), self.work) for at in (cwd, self.company)):
                            continue
                        return RELAY_KEY.format(name, self.work)
                    return OFF_LIMITS.format(name)
        return None

    # Shell commands
    def command(self, command, cwd):
        joins = re.search(r"\S\\\n", command)  # a word continued on the next line is not read as the shell reads it
        command = command.replace("\\\n", " ")
        if rule := self.off_limits(command, cwd):
            return rule
        if re.search(r"\bsmtplib\b|\bsmtps?://", command) or SENDER_KEYS.search(command):
            return MAILER
        for text, places in [(command, [cwd])] if joins else self.legs(command, cwd):
            if rule := self.leg(text, places, [p for p in places if p != cwd]):
                return rule
        return None

    def first(self, limit, value, places):
        """The first refusal of a path read from each folder the command may run in."""
        return next((rule for p in places if (rule := limit(self.resolve(value, p)))), None)

    def leg(self, text, places, moved):
        """One stretch of a command that runs in the same folder; `moved` are its folders the command itself went to."""
        if rule := next((rule for p in moved if (rule := self.secret_or_foreign(p.resolve()))), None):
            return rule
        for target in REDIRECT.findall(text):
            target = target.strip("'\"")
            if target.startswith("/dev/"):
                continue
            if rule := self.first(self.written, target, places):
                return rule
        segments = shell_segments(text)
        for words in segments if segments is not None else [words_of(t.strip()) for t in SEGMENTS.split(text)]:
            words = unwrap(words)
            if words and Path(words[0]).name == "rer" and "run" in words and "--" in words:
                words = words[words.index("--") + 1:]  # `rer business run --grant <id> -- <command>`: the command is checked
            if not words:
                continue
            verb, args = Path(words[0]).name, words[1:]
            operands = [a for a in args if not a.startswith("-")]
            if verb in SCHEDULERS:
                return SCHEDULE
            if verb == "kill" and (rule := self.signal(args)):
                return rule
            if verb in MAILERS:
                return MAILER
            if rule := self.owner_act(verb, words):
                return rule
            if verb in HTTP_CLIENTS and (rule := self.http_write(args)):
                return rule
            if verb == "security" and any(KEYCHAIN_READ.fullmatch(a) for a in args):
                return SECRET
            names_only = verb in KEY_USERS or verb in NAMES_ONLY and not {"-exec", "-execdir", "-ok", "-okdir", "-fprint"} & set(args)
            for word in [] if names_only else args:
                for part in [word, *word.split("=", 1)[1:]]:
                    if "/" in part or part.startswith((".", "~", "$")) or part in ("creds", ".env", "pass.env", "ENV.sh"):
                        if rule := self.first(self.secret_or_foreign, part, places):
                            return rule
                    elif moved and (rule := self.first(self.secret_or_foreign, part, moved)):
                        return rule
            changed = operands if verb in WRITE_VERBS else operands[-1:] if verb in TARGET_VERBS and len(operands) > 1 else []
            if verb == "sed" and any(a.startswith("-i") or a == "--in-place" for a in args):
                changed = operands[1:]
            if verb == "git" and args[:1] in (["rm"], ["mv"]):
                changed = operands[1:]
            for operand in changed:
                if rule := self.first(self.written, operand, places):
                    return rule
        return None

    @staticmethod
    def owner_act(verb, words):
        """A Business or door call named for a payment, password, new key or approval, or a provider sign-in (`wrangler login`, `gh auth login`,
        `rer connect`). `rer signin` opens the manager's own session in its company's deployed tool and stays allowed."""
        for named in [b for a, b in zip(words, words[1:]) if a in ("call", "rpc")]:  # a Business or door call's name
            if found := OWNER_WORD.search(named):
                return OWNER_ACT.format(found[0])
        if verb in SIGN_IN_TOOLS or verb in ("npx", "pnpm", "bunx") and words[1:2] and Path(words[1]).name in SIGN_IN_TOOLS:
            tool = verb if verb in SIGN_IN_TOOLS else Path(words[1]).name
            said = {w.casefold() for w in words[1:] if not w.startswith("-")} & SIGN_IN
            if said and not (tool == "rer" and said <= {"signin"}):
                return OWNER_ACT.format(f"{tool} {sorted(said)[0]}")
        return None

    def http_write(self, args):
        """An HTTP write that pays or creates a key, or sends words to people anywhere but one of the company's doors."""
        if not any(HTTP_WRITE.match(a) for a in args):
            return None
        for url in [a for a in args if "://" in a]:
            parts = urlsplit(url)
            host = (parts.hostname or "").casefold().rstrip(".")
            if OWNER_PATH.search(parts.path):
                return OWNER_ACT.format(f"{host}{parts.path}")
            if SEND_PATH.search(parts.path) and host not in self.doors:
                return MAILER
        return None

    @staticmethod
    def signal(args):
        """kill [-SIG | -s SIG] [--] PID...: only this session's own children (MANAGER_RUNNER_PID's descendants); a process
        group, PID 0 or 1, a process running this session or any other process is refused."""
        if args[:1] == ["-s"]:
            signal, args = args[1:2], args[2:]
        elif args[:1] and args[0].startswith("-") and args[0] != "--":
            signal, args = [args[0][1:]], args[1:]
        else:
            signal = []
        if signal == ["0"]:
            return None  # a liveness check sends nothing
        args = args[1:] if args[:1] == ["--"] else args
        targets = [int(a) for a in args if re.fullmatch(r"-?\d+", a)]
        if any(t <= 1 for t in targets) or set(targets) & ancestors():
            return SCHEDULE
        if not args or any(not re.fullmatch(r"\d+|%\d*", a) for a in args):
            return SCHEDULE  # a name, a variable or a substitution: the guard cannot see whose process it is
        runner = os.environ.get("MANAGER_RUNNER_PID", "")
        if targets and (not runner.isdecimal() or not all(own_child(t, int(runner)) for t in targets)):
            return SCHEDULE
        return None

    def check(self, event):
        tool = event.get("tool_name", "")
        payload = event.get("tool_input") or {}
        cwd = self.company / (payload.get("workdir") or payload.get("cwd") or event.get("cwd") or ".")
        if tool in SHELL_TOOLS:
            return self.command(str(payload.get("command") or payload.get("cmd") or ""), cwd)
        paths = [payload.get(k) for k in ("file_path", "notebook_path", "path") if isinstance(payload.get(k), str)]
        if tool in WRITE_TOOLS:
            paths += re.findall(r"(?m)^\*\*\* (?:(?:Add|Update|Delete)(?: File)?|Move to): (.+)$",
                                str(payload.get("patch") or payload.get("input") or ""))
            for path in paths:
                if rule := self.written(self.resolve(path, cwd)):
                    return rule
            return None
        for path in paths:
            if rule := self.secret_or_foreign(self.resolve(path, cwd)):
                return rule
        if tool not in READ_TOOLS:
            return self.off_limits(json.dumps(payload, ensure_ascii=False), cwd, relay=bool(RELAY_CALL.search(tool)))
        return None


def main():
    company, record, session, *options = sys.argv[1:]
    denial = 10 if options == ["--runner"] else 2
    event = {}
    try:
        event = json.load(sys.stdin)
        rule = Guard(company, record, session).check(event)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        denial, rule = 2, UNREADABLE
    if not rule:
        return 0
    payload = event.get("tool_input") or {} if isinstance(event, dict) else {}
    raw = json.dumps(payload, ensure_ascii=False)
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "pass": session, "blocked": rule,
             "tool": masked(event.get("tool_name", "")) if isinstance(event, dict) else "",
             "sha256": hashlib.sha256(raw.encode()).hexdigest(), "input": json.dumps(masked(payload), ensure_ascii=False)[:4000]}
    try:
        fd = os.open(Path(company) / "passes/guard.log", os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as log:
            print(json.dumps(entry, ensure_ascii=False), file=log)
    except OSError:
        pass
    print(f"Refused: {rule}.", file=sys.stderr)
    return denial


if __name__ == "__main__":
    sys.exit(main())
