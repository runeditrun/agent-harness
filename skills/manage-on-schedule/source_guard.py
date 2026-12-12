"""Check explicit sources in scheduled tool inputs. This hook does not isolate a process."""
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote

BINDING = Path(__file__).with_name("excluded-sources.json")
PERSONAL = re.compile(
    r"(?i)(?:^|[^\w.-])(?:(?:\.(?:claude|codex)|\$\{?(?:CODEX_HOME|CLAUDE_CONFIG_DIR)\}?)/[^\s'\";|]*?\b(?:memories|memory|sessions|archived_sessions|projects|history)"
    r"|(?:MEMORY|MEMORY_SUMMARY)\.md|\.(?:bash|zsh|python)_history|history\.jsonl)\b"
)
PATH = re.compile(r"""[^\s"'\x60<>|;&=(),\[\]{}]+""")
OWNER = re.compile(
    r"(?i)\b(?:(?:cloudflare|wrangler|provider|rer|business)[. /_-]+(?:connect|login|sign[-_]?in|authorize|approve)"
    r"|connect[. /_-]+cloudflare|tool[._-]switch|cutover\.py\s+(?:apply|switch)"
    r"|recipients?[._-](?:add|invite)|notifications?[._-](?:send|test)|send[-_.]?(?:notification|test)|test[-_.]?notification)\b"
)


def entries(source, key):
    values = source.get(key, [])
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError
    return [v.strip().casefold() for v in values]


class Sources:
    def __init__(self, company, policy):
        self.company = company.resolve()
        try:
            data = json.loads(BINDING.read_text())
        except FileNotFoundError:
            if BINDING.is_symlink():
                raise
            data = {}
        if not isinstance(data, dict) or data.keys() - {"hosts", "paths", "literals"}:
            raise ValueError
        self.hosts = entries(data, "hosts") + entries(policy, "untouched_hosts")
        if any(not re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", h) for h in self.hosts):
            raise ValueError
        self.paths = entries(data, "paths")
        for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
            if os.environ.get(key):
                self.paths.extend(str(Path(os.environ[key]) / name).casefold() for name in
                                  ("sessions", "archived_sessions", "projects", "memories", "history.jsonl"))
        self.literals = entries(data, "literals") + entries(policy, "held_calls")

    def excluded(self, text):
        if PERSONAL.search(text) or any(item in text for item in self.literals):
            return True
        if any(re.search(r"(?<![\w-])" + re.escape(h) + r"(?![\w-])", text) for h in self.hosts):
            return True
        return any(re.search(r"(?<![\w.-])" + re.escape(p.strip("/")) + r"(?![\w.-])", text)
                   for p in self.paths)

    def denied(self, text, cwd):
        text = unquote(text).replace("\\/", "/")
        if self.excluded(text.casefold()):
            return True
        # Check the working directory and resolved local operands too, including aliases.
        for word in [str(cwd), *PATH.findall(text)]:
            word = word.lstrip("@")
            if not word or "://" in word or len(word) > 4096:
                continue
            if "/" not in word and word not in ("..", ".") and (len(word.encode()) > 255 or not (cwd / word).is_symlink()):
                continue
            path = cwd / os.path.expanduser(word)
            target = path.resolve()
            if self.excluded(str(target).casefold()):
                return True
            if target == self.company or self.company in target.parents:
                continue
            if ".." in path.parts or {"companies", "businesses", ".orchestrator"}.intersection(target.parts):
                return True
            if any(part in target.parts for part in ("operations", "record", "passes", "handover.json")):
                return True
        return False
