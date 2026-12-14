"""What a scheduled tool input reaches: the files it names, the hosts it addresses and the programs and calls it runs.
Words in text a command only writes (a record, a brief, prose inside code) are never a reason to refuse it.
This hook reads explicit inputs. It does not isolate a process: a value composed at run time is not seen."""
import glob
import json
import os
from pathlib import Path
import posixpath
import re
import shlex
from urllib.parse import unquote, urlsplit

from shell_text import ASSIGNMENT, LEADING, Reader, SHELLS, Unreadable

BINDING = Path(__file__).with_name("excluded-sources.json")
# Personal or subscription memory and agent session histories, in any agent home.
AGENT_HOME = re.compile(r"\.(?:codex|claude)[\w.-]*")
HISTORIES = {"sessions", "archived_sessions", "memories", "memory", "projects", "history", "history.jsonl",
             "session_index.jsonl"}
PERSONAL_FILES = {"session_index.jsonl", "history.jsonl", "memory.md", "memory_summary.md",
                  ".bash_history", ".zsh_history", ".python_history"}
# The company's own secret-bearing files: it uses them through rer and the starter and never reads their contents.
# Listing them, reading their size or mode, and sourcing ENV.sh to run a command stay open.
SECRET_NAMES = re.compile(r"(?i)(?:pass\.env|tools\.env|env\.sh|starter\.json)(?:\..+)?")
CODE_SECRET_NAMES = re.compile(r"(?i)(?:pass\.env|tools\.env|env\.sh|starter\.json|store\.env|credentials\.json)(?:\..+)?")
READERS = {"cat", "tac", "head", "tail", "less", "more", "bat", "sed", "awk", "gawk", "grep", "egrep", "fgrep", "zgrep",
           "rg", "ag", "ack", "jq", "yq", "cut", "sort", "uniq", "tr", "nl", "paste", "column", "fold", "od", "xxd",
           "hexdump", "strings", "base64", "diff", "cp", "install", "rsync", "tar", "zip", "gzip", "dd", "split",
           "iconv", "plutil", "open", "pbcopy"}
SEARCHES = {"grep", "egrep", "fgrep", "zgrep", "rg", "ag", "ack"}
FILTERS = {"-g", "--glob", "--iglob", "--include", "--exclude"}
READ_CODE = re.compile(r"\bopen\s*\(|\.read_(?:text|bytes)\b|\bread(?:File|FileSync|TextFile)\b|createReadStream|"
                       r"\bjson\.load\b|\b(?:File|IO)\.read\b|dotenv|\bslurp\b|\bcopy(?:file|2|tree)?\s*\(|\bBun\.file\b")
TOKEN = re.compile(r"""[^\s"'\x60<>|;&=(),\[\]{}]+""")
URL = re.compile(r"""(?i)\b[a-z][a-z0-9+.-]*://[^\s"'\x60<>\\]+""")
CODE = re.compile(r"(?:python[\d.]*|node|ruby|perl|deno|bun)")
WRAPPERS = {"command", "builtin", "exec", "env", "noglob", "nohup", "sudo", "time", "xargs", "nice", "timeout"}
# A string in code that starts with one of these, as a whole word, is a command the code may run: 'mail -s' and
# ['mail', ...] are, 'mailbox_sends', 'mail.sends' and 'mailto:' are names. A shell builtin (history) cannot run from code.
EMBEDDED = re.compile(
    r"""(?<![\w\\])[rbfuRBFU]{0,2}(['"`])\s*((?:[\w./$-]*/)?(?:rer|node|npx|pnpm|wrangler|python[\d.]*|sh|bash|zsh|curl|wget"""
    r"""|git|gh|scp|sftp|kill|pkill|killall|launchctl|crontab|osascript|mailx?|sendmail|[\w.-]+\.(?:py|sh|mjs))"""
    r"""(?![^\s'"`])(?:\s[^'"`\n]*)?)\1?""")
OWNER = re.compile(
    # `rer signin` gives the manager a session in its own company's deployed tool; that is using the tool, not a provider sign-in.
    r"(?i)\b(?:(?:cloudflare|wrangler|provider|business)[. /_-]+(?:connect|login|sign[-_]?in|authorize|approve)"
    r"|rer[. /_-]+(?:connect|login|authorize|approve)"
    r"|connect[. /_-]+cloudflare|business\s+call\s+['\"]?tool[._-]switch|cutover\.py\s+(?:apply|switch)"
    r"|recipients?[._-](?:add|invite)|notifications?[._-](?:send|test)|send[-_.]?(?:notification|test)|test[-_.]?notification)\b"
)


def entries(source, key):
    values = source.get(key, [])
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError
    return [v.strip().casefold() for v in values]


def relay_options(words):
    for index, word in enumerate(words):
        option, equals, value = word.partition("=")
        if not equals and index + 1 < len(words):
            value = words[index + 1]
        if option in ("--key", "--path"):
            yield option[2:], value
        elif option in ("--args", "--input") and value.lstrip().startswith("{"):
            yield from relay_fields(json.loads(value))


def relay_fields(payload):
    if isinstance(payload, dict):
        for name, value in payload.items():
            if name in ("key", "path") and isinstance(value, str):
                yield name, value
            elif name in ("args", "arguments", "input", "params", "tool_input"):
                if isinstance(value, str) and value.lstrip().startswith("{"):
                    value = json.loads(value)
                yield from relay_fields(value)
    elif isinstance(payload, list):
        for item in payload:
            yield from relay_fields(item)


def inside(path, root):
    return path == root or root in path.parents


def program(words):
    """(name, arguments) past assignments, the shell's keywords and plain wrappers such as env, xargs or timeout."""
    words = list(words)
    while words and (ASSIGNMENT.match(words[0]) or words[0] in LEADING):
        words.pop(0)
    while words and words[0].rsplit("/", 1)[-1] in WRAPPERS:
        wrapper = words.pop(0).rsplit("/", 1)[-1]
        while words and (words[0].startswith("-") or ASSIGNMENT.match(words[0])
                         or wrapper in {"timeout", "nice"} and re.fullmatch(r"[\d.]+[smhd]?", words[0])):
            flag = words.pop(0)
            if wrapper == "xargs" and flag in {"-I", "-n", "-P", "-L", "-d", "-E", "-s"} and words:
                words.pop(0)
    if not words:
        return "", []
    return words[0].rsplit("/", 1)[-1], words[1:]


def script_of(args):
    """The script an interpreter runs, None for code given inline or on standard input."""
    for index, arg in enumerate(args):
        if arg in ("-", "-c", "-e", "--eval", "-p", "--print"):
            return None
        if arg == "-m":
            return args[index + 1] if index + 1 < len(args) else None
        if not arg.startswith("-"):
            return arg
    return None


class Runs:
    """Every program a command line runs, with its working directory and the text it carries."""

    def __init__(self, cwd):
        self.cwd = cwd
        self.lines, self.texts = [], []  # lines: "program args"; texts: (directory, text, whole word)
        self.reads = []  # (directory, word): files a reader prints or copies, and what `<` feeds a program

    def shell(self, text, here, depth=0):
        if depth > 8:
            raise Unreadable("nested too deep")
        reader = Reader(text)
        reader.script(0)
        for command in reader.commands:
            words = [word.value for word in command.words]
            name, args = program(words)
            base = here or self.cwd
            if name == "cd" and not command.depth:
                target = args[0] if args else "~"
                here = resolved(base, target) if not re.search(r"[$`*?]", target.replace("$HOME", "")) else None
            self.texts += [(base, word, True) for word in words]
            self.texts += [(base, word.value, True) for _, word in command.redirects]
            self.reads += [(base, word.value) for operator, word in command.redirects if operator in ("<", "<>")]
            if name in READERS:
                # A search's file filter (rg -g '*.sh') is judged inside the folders it searches, not in the cwd.
                filters = {i for i in range(1, len(args)) if name in SEARCHES and args[i - 1] in FILTERS}
                named = [word for i, word in enumerate(args) if not word.startswith("-") and i not in filters]
                self.reads += [(base, word) for word in named]
                folders = [path for path in (resolved(base, w) for w in named if "$" not in w) if path.is_dir()] or [base]
                self.reads += [(folder, args[i]) for i in filters for folder in folders]
            self.run(name, args, base, depth)
            names = {w.rsplit("/", 1)[-1] for w in words}
            for heredoc in command.heredocs:
                body = text[slice(*heredoc["body"])]
                if name in {"cat", "tee"}:  # still here after blanking, so it may be run: read it as commands if it can be
                    try:
                        self.shell(body, base, depth + 1)
                    except (Unreadable, RecursionError, IndexError):
                        self.code(body, base, depth)
                elif name in SHELLS or names & SHELLS and not any(CODE.fullmatch(n) for n in names):
                    self.shell(body, base, depth + 1)
                else:
                    self.code(body, base, depth)

    def run(self, name, args, base, depth):
        if not name:
            return
        script = script_of(args) if CODE.fullmatch(name) else None
        shown = [script.rsplit("/", 1)[-1], *args[args.index(script) + 1:]] if script else [name, *args]
        self.lines.append(" ".join(word if not re.search(r"\s", word) and word else "_" for word in shown))
        for index, word in enumerate(args[:-1]):
            if name in SHELLS and re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", word):
                self.shell(args[index + 1], base, depth + 1)
            elif CODE.fullmatch(name) and word in ("-c", "-e", "--eval", "-p", "--print"):
                self.code(args[index + 1], base, depth)
        if name == "eval":
            self.shell(" ".join(args), base, depth + 1)
        # A wrapper that runs the command after `--`, or a script handed a command (g.sh sh -ec '...').
        rest = args[args.index("--") + 1:] if "--" in args else args if name.endswith(".sh") else []
        if rest:
            inner, more = program(rest)
            self.run(inner, more, base, depth + 1)

    def code(self, text, base, depth):
        """Code is judged by the paths and addresses in it and the commands its strings start, never by its prose."""
        self.texts.append((base, text, False))
        joined = re.sub(r"""(['"])\s*,\s*(['"])""", " ", text)  # ['rer', 'business', 'call', ...] reads as one line
        for match in EMBEDDED.finditer(joined):
            if re.fullmatch(r"[\w-][\w.-]*/\S*", match[2]) and not re.search(r"\.(?:py|sh|mjs)$", match[2]):
                continue  # a relative path alone, such as w/'closed/mail', names a file; it runs nothing
            try:
                self.shell(match[2], base, depth + 1)
            except (Unreadable, RecursionError, IndexError):
                self.lines.append(match[2])


def resolved(base, value):
    value = re.sub(r"^\$\{?HOME\}?(?=/|$)", "~", value)
    return (base / os.path.expanduser(value)).resolve()


class Sources:
    def __init__(self, company, policy):
        self.company = company.resolve()
        try:
            data = json.loads(BINDING.read_text())
        except FileNotFoundError:
            if BINDING.is_symlink():
                raise
            data = {}
        if not isinstance(data, dict) or data.keys() - {"hosts", "paths", "literals", "relay_keys", "relay_paths"}:
            raise ValueError
        self.hosts = entries(data, "hosts")
        literals = entries(data, "literals") + entries(policy, "held_calls")
        # Installed policies can also exclude a literal host/path fragment.
        for item in entries(policy, "untouched_hosts"):
            (literals if "/" in item else self.hosts).append(item)
        if any(not re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", h) for h in self.hosts):
            raise ValueError
        # Each excluded name is matched whole: a path or address component (or a run of them), a command word,
        # or, for a number, an addressed record. Prose that names a source never matches.
        self.ids = [item for item in literals if item.isdigit()]
        self.phrases = [item for item in literals if re.search(r"\s", item)]
        self.parts = [tuple(p for p in item.split("/") if p) for item in entries(data, "paths") + literals
                      if not item.isdigit() and not re.search(r"\s", item)]
        self.words = {item for item in literals if not item.isdigit() and not re.search(r"[\s/]", item)}
        self.homes = [Path(os.environ[key]).expanduser() for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME") if os.environ.get(key)]
        self.relay_keys = set(entries(data, "relay_keys"))
        self.relay_paths = set(entries(data, "relay_paths"))
        # Older packs bound an entire command fragment. Retain its literal check too.
        for literal in literals:
            if match := re.search(r"\bread_relay\s+(.+)", literal):
                try:
                    fields = list(relay_options(shlex.split(match[1])))
                except ValueError:
                    continue
                for name, value in fields:
                    if value:
                        (self.relay_keys if name == "key" else self.relay_paths).add(value)

    def excluded_relay(self, fields):
        for name, value in fields:
            value = unquote(value).casefold()
            if name == "key" and value in self.relay_keys:
                return True
            if name == "path":
                path = posixpath.normpath("/" + re.split(r"[?#]", value)[0]).strip("/")
                if any("/" + item.strip("/") + "/" in "/" + path + "/" for item in self.relay_paths):
                    return True
        return False

    def components(self, parts):
        parts = [part.casefold() for part in parts]
        return any(tuple(parts[i:i + len(item)]) == item for item in self.parts if item for i in range(len(parts)))

    def barred_path(self, path):
        """Another company's folder, the host's .env, the fleet's store, agent memory and histories, an excluded path."""
        home = Path.home()
        if self.components(path.parts):
            return True
        if path.name.casefold() in PERSONAL_FILES or any(inside(path, h / n) for h in self.homes for n in HISTORIES):
            return True
        names = [part.casefold() for part in path.parts]
        if any(AGENT_HOME.fullmatch(part) and set(names[i + 1:]) & HISTORIES for i, part in enumerate(names)):
            return True
        if inside(path, self.company):
            return False
        siblings = self.company.parent != home.resolve() and inside(path, self.company.parent)
        if siblings and path != self.company.parent and not os.path.lexists(
                self.company.parent / path.relative_to(self.company.parent).parts[0]):
            return False  # a name beside the companies, such as a record's ../incidents/ link, that is no company's folder
        return path == (home / ".env").resolve() or siblings or inside(path, (home / ".orchestrator").resolve())

    def secret(self, path):
        """The company's own creds folder, pass.env, tools.env, ENV.sh or a starter.json, wherever in its folder."""
        if not inside(path, self.company) or path == self.company:
            return False
        parts = path.relative_to(self.company).parts
        return parts[0].casefold() == "creds" or any(SECRET_NAMES.fullmatch(part) for part in parts)

    def reads_secret(self, base, value):
        """Whether reading this value (a path as the command or tool names it) reads a secret-bearing file."""
        if not value or value.startswith("-"):
            return False
        value = re.sub(r"^\$\{?PWD\}?(?=/|$)", str(base), value)
        if "$" in value.replace("$HOME", "").replace("${HOME}", ""):
            # An unknown prefix: judge the names it carries.
            parts = Path(re.sub(r"\$\{?\w+\}?", "", value)).parts
            return any(part.casefold() == "creds" or SECRET_NAMES.fullmatch(part) for part in parts)
        try:
            path = resolved(base, value)
            if re.search(r"[*?\[]", value):
                return any(self.secret(Path(p).resolve()) for p in glob.glob(str(path))[:500]) or self.secret(path)
            return self.secret(path)
        except (OSError, RuntimeError, ValueError):
            return False

    def code_reads_secret(self, base, text):
        """Code that reads a file and names a secret-bearing file in a string of its own ('tools.env', 'creds/x')."""
        if not READ_CODE.search(text):
            return False
        for match in re.finditer(r"""(['"])([^'"\s]+)\1""", text):
            value = match[2]
            if CODE_SECRET_NAMES.fullmatch(value.rsplit("/", 1)[-1]) or "/" in value and self.reads_secret(base, value):
                return True
        return False

    def barred_text(self, base, text, word):
        """Judge one shell word (whole) or one block of code or payload by the paths and addresses in it."""
        text = unquote(text).replace("\\/", "/")
        if word and text and not text.startswith("-") and len(text) <= 4096:
            whole = text.lstrip("@")
            if self.barred_host(whole):
                return True
            if "://" not in whole and not re.search(r"\s", whole) and self.barred_value(base, whole):
                return True
        for match in TOKEN.finditer(text):
            token = match[0].lstrip("@")
            if "/" not in token or "://" in token or len(token) > 4096:
                continue
            token = re.sub(r"(?<![/.])[.,:;!?]+$", "", token)
            # A suffix glued to an expansion or a concatenation (f'{root}/passes', cwd+'/..') continues the directory.
            before = text[max(0, match.start() - 2):match.start()]
            if token.startswith("/") and before.endswith(("}", ")", "+'", '+"')):
                token = "." + token
            if self.barred_value(base, token):
                return True
        for match in URL.finditer(text):
            if self.barred_url(match[0]):
                return True
        return any(re.search(r"(?:/|[?&][\w.\[\]%-]*=(?:[^&#\s'\"]*,)?)" + item + r"(?!\w)", text) for item in self.ids)

    def barred_value(self, base, value):
        if "$" in value.replace("$HOME", "").replace("${HOME}", ""):
            # An unknown prefix: judge the named components only.
            return self.components(Path(re.sub(r"\$\{?\w+\}?", "", value)).parts) or bool(
                {part.casefold() for part in Path(value).parts} & PERSONAL_FILES)
        try:
            return self.barred_path(resolved(base, value))
        except (OSError, RuntimeError, ValueError):
            return True

    def barred_host(self, value):
        value = value.casefold()
        if "://" not in value:
            if not re.fullmatch(r"[\w-]+(?:\.[\w-]+)+(?:[:/?#]\S*)?", value):
                return False
            value = "//" + value
        try:
            parts = urlsplit(value)
            host = (parts.hostname or "").rstrip(".")
        except ValueError:
            return False
        if any(host == h or host.endswith("." + h) for h in self.hosts):
            return True
        segments = [host, *[s for s in parts.path.split("/") if s]]
        return self.components(segments)

    def barred_url(self, url):
        return self.barred_host(re.sub(r"[.,:;!?]+$", "", url))

    def barred_words(self, lines):
        """Excluded names used whole as a command word, an option value or a run of command words."""
        for line in lines:
            words = [w.casefold() for w in line.split()]
            values = {w.partition("=")[2] if w.startswith("-") else w for w in words}
            if values & self.words:
                return True
            joined = " " + " ".join(words) + " "
            if any(" " + phrase + " " in joined for phrase in self.phrases):
                return True
            name, args = program(line.split())
            if (name == "read_relay" or "read_relay" in args) and self.excluded_relay(relay_options(args)):
                return True
        return False

    def runs(self, text, cwd):
        """The programs a shell line runs ("name args" lines) and whether it reaches an excluded source."""
        runs = Runs(cwd)
        try:
            runs.shell(text, cwd)
        except (Unreadable, RecursionError, IndexError):
            # Unreadable: every line is judged as a command, and the whole text by its paths and addresses.
            runs = Runs(cwd)
            runs.lines = text.splitlines()
            runs.texts = [(cwd, text, False)]
        barred = (self.barred_words(runs.lines) or any(re.match(r"(?:history|fc)\b", line) for line in runs.lines)
                  or any(self.barred_text(base, value, word) for base, value, word in runs.texts))
        secret = (any(self.reads_secret(base, word) for base, word in runs.reads)
                  or any(self.code_reads_secret(base, value) for base, value, word in runs.texts if not word))
        return "\n".join(runs.lines), barred, secret

    def denied(self, text, cwd):
        """A path, address or structured payload outside a shell (Read, Write, WebFetch, MCP arguments)."""
        return self.barred_text(cwd, text, True) or self.barred_text(cwd, text, False)
