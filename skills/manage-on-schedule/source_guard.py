"""Check explicit sources in scheduled tool inputs. This hook does not isolate a process."""
import json
import os
from pathlib import Path
import posixpath
import re
import shlex
from urllib.parse import unquote

from shell_text import ASSIGNMENT, Reader, SHELLS, Unreadable

BINDING = Path(__file__).with_name("excluded-sources.json")
PERSONAL = re.compile(
    r"(?i)(?:^|[^\w.-])(?:(?:\.(?:claude|codex)|\$\{?(?:CODEX_HOME|CLAUDE_CONFIG_DIR)\}?)/[^\s'\";|]*?\b(?:memories|memory|sessions|archived_sessions|projects|history|session_index\.jsonl)"
    r"|(?:MEMORY|MEMORY_SUMMARY)\.md|\.(?:bash|zsh|python)_history|history\.jsonl)\b"
)
PATH = re.compile(r"""[^\s"'\x60<>|;&=(),\[\]{}]+""")
DETACHED = re.compile(r"/(?:operations|record|passes)(?:/[\w.-]+)*")
OWNER = re.compile(
    r"(?i)\b(?:(?:cloudflare|wrangler|provider|rer|business)[. /_-]+(?:connect|login|sign[-_]?in|authorize|approve)"
    r"|connect[. /_-]+cloudflare|business\s+call\s+['\"]?tool[._-]switch|cutover\.py\s+(?:apply|switch)"
    r"|recipients?[._-](?:add|invite)|notifications?[._-](?:send|test)|send[-_.]?(?:notification|test)|test[-_.]?notification)\b"
)


def inspection_operands(text, cwd):
    """Overrides by PATH offset, only in simple, literal inspection chains."""
    if not any(marker in text for marker in ("..", "${PWD}/", "$(pwd)/")):
        return {}
    reader = Reader(text)
    try:
        reader.script(0)
    except (Unreadable, RecursionError, IndexError):
        return {}
    operands, end = {}, 0
    for command in reader.commands:
        if command.depth:  # The enclosing word must account for the entire substitution.
            continue
        if not command.words or command.words[0].value not in {"cat", "head", "tail", "ls", "jq", "curl"}:
            return {}
        program = command.words[0].value
        filter_next = program == "jq"
        for index, word in enumerate(command.words):
            # Require complete words and plain separators. No assignments, groups,
            # redirects, concatenation, other expansions or changes of directory.
            if not re.fullmatch(r"[ \t\n;&|]*", text[end:word.start]):
                return {}
            quote = text[word.start] if text[word.start] in "'\"" else ""
            raw = quote + word.value + quote
            if len(word.value) > 4096 or not text.startswith(raw, word.start):
                return {}
            start, end = word.start + len(quote), word.start + len(raw)
            if program == "jq" and word.value.startswith("-"):
                if not filter_next or not re.fullmatch(r"-[rce]+", word.value):
                    return {}
                continue
            if index and filter_next:
                filter_next = False
                if quote and re.fullmatch(r"\.\.(?:[ \t]*\|[ \t]*objects)?", word.value):
                    operands[start] = ""
                    continue
            record = re.fullmatch(r"(\$\{PWD\}|\$\(pwd\))(/(?:operations|record|passes)(?:/[\w.-]+)*)", word.value)
            if record and quote != "'" and program != "curl" and ".." not in Path(record[2]).parts:
                if not quote and not re.fullmatch(r"[\w./-]+", str(cwd)):
                    return {}
                operands[start + record.end(1)] = "." + record[2]
            elif program == "curl" and re.fullmatch(r"https://[\w./-]+(?:\?[\w=,&-]+)?", word.value):
                continue
            elif not re.fullmatch(r"[\w./+-]+", word.value):
                return {}
    return operands if re.fullmatch(r"[ \t\n;&|]*", text[end:]) else {}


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
        self.literals = entries(data, "literals") + entries(policy, "held_calls")
        # Installed policies can also exclude a literal host/path fragment.
        for item in entries(policy, "untouched_hosts"):
            if "/" in item:
                self.literals.append(item)
            else:
                self.hosts.append(item)
        if any(not re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", h) for h in self.hosts):
            raise ValueError
        self.paths = entries(data, "paths")
        for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
            if os.environ.get(key):
                self.paths.extend(str(Path(os.environ[key]).expanduser() / name).casefold() for name in
                                  ("sessions", "archived_sessions", "projects", "memories", "history.jsonl",
                                   "session_index.jsonl"))
        self.relay_keys = set(entries(data, "relay_keys"))
        self.relay_paths = set(entries(data, "relay_paths"))
        # Older packs bound an entire command fragment. Retain its literal check too.
        for literal in self.literals:
            if match := re.search(r"\bread_relay\s+(.+)", literal):
                try:
                    fields = list(relay_options(shlex.split(match[1])))
                except ValueError:
                    continue  # A partial literal still matches verbatim.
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

    def shell_denied(self, text):
        """Inspect command positions in the guard's already filtered shell text."""
        reader = Reader(text)
        try:
            reader.script(0)
        except (Unreadable, RecursionError, IndexError):
            return bool(re.search(r"(?<![\w./-])(?:history|fc|read_relay)(?![\w.-])", text))
        for command in reader.commands:
            name, args = command.program()
            words = [arg.value for arg in args]
            while name in {"command", "builtin", "exec", "env", "noglob"} and words:
                word = words.pop(0)
                if not (word.startswith("-") or ASSIGNMENT.match(word)):
                    name = word.rsplit("/", 1)[-1]
            if name in {"history", "fc"}:
                return True
            if name in SHELLS:
                for index, word in enumerate(words[:-1]):
                    if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", word) and self.shell_denied(words[index + 1]):
                        return True
                for heredoc in command.heredocs:
                    if self.shell_denied(text[slice(*heredoc["body"])]):
                        return True
            if name == "eval" and self.shell_denied(" ".join(words)):
                return True
            if (name == "read_relay" or "read_relay" in words) and self.excluded_relay(relay_options(words)):
                return True
        return False

    def excluded(self, text):
        # A bare record ID is excluded where it is addressed (a path segment or query value), not where a filter names it
        # to drop it: the limits order that filter, and a text check cannot see an ID read at run time anyway.
        if PERSONAL.search(text) or any(item in text for item in self.literals if not item.isdigit()):
            return True
        if any(re.search(r"(?:/|[?&][\w.\[\]%-]*=(?:[^&#\s'\"]*,)?)" + item + r"(?![\w])", text)
               for item in self.literals if item.isdigit()):
            return True
        if any(re.search(r"(?<![\w-])" + re.escape(h) + r"(?![\w-])", text) for h in self.hosts):
            return True
        return any(re.search(r"(?<![\w.-])" + re.escape(p.strip("/")) + r"(?![\w.-])", text)
                   for p in self.paths)

    def denied(self, text, cwd, *, inspection=False):
        original = text
        text = unquote(text).replace("\\/", "/")
        if self.excluded(text.casefold()):
            return True
        local = inspection_operands(text, cwd) if inspection and text == original and cwd == self.company else {}
        # Check the working directory and resolved local operands too, including aliases.
        # A record suffix glued to an expansion or a concatenation (`${PWD}/operations`, f'{root}/passes', cwd+'/record')
        # has an unknown prefix, not the root. Judge it as the company's own; `..` and every other check still apply.
        words = (local.get(m.start(), "." + m[0] if m.start() not in local and DETACHED.fullmatch(m[0])
                           and text[max(0, m.start() - 2):m.start()].endswith(("}", ")", "+'", '+"')) else m[0])
                 for m in PATH.finditer(text))
        for word in [str(cwd), *words]:
            word = word.lstrip("@")
            if not word or "://" in word or len(word) > 4096:
                continue
            if ("/" not in word and word not in ("..", ".", "session_index.jsonl")
                    and (len(word.encode()) > 255 or not (cwd / word).is_symlink())):
                continue
            path = cwd / os.path.expanduser(word)
            target = path.resolve()
            if self.excluded(str(target).casefold()):
                return True
            if target == self.company or self.company in target.parents:
                continue
            # An inspection exception requires all local paths to stay in this company.
            if local or ".." in path.parts or {"companies", "businesses", ".orchestrator"}.intersection(target.parts):
                return True
            if any(part in target.parts for part in ("operations", "record", "passes", "handover.json")):
                return True
        return False
