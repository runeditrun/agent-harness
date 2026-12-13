"""PreToolUse guard for a scheduled manager. Denials log the rule and the redacted input."""

from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import urlsplit

# The hook runs in isolated mode. Only add this folder.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy_revision import valid_binding
from source_guard import OWNER, Sources, relay_fields
from release_commands import release_mutations
from shell_text import executed, sending_flags


MAIL = re.compile(
    r"(?i)(?:\b(?:sendgrid|twilio|sendmail|smtp|smtplib|mailgun|mailchannels|postmark)\b"
    r"|\b(?:mail\.sender(?:\.revoke)?|mail\.send|messages?\.send|conversations\.reply)\b"
    r"|(?:api\.resend\.com|/api/(?:auth/)?(?:email-signin|request-sign-in|send-magic-link))"
    r"|(?:^|[;&|(\x60\n]\s*|\b(?:xargs|env|exec|command|nohup|sudo|time)\s+)(?:[\w./-]+/)?(?:mailx?|alert-send\.sh|alert_send\.py)\s)"
)
OWNER_ACTION = re.compile(
    r"(?i)\b(?:mail\.domain(?:\.\w+)?|billing\.(?:pay|subscribe|checkout))\b"
    r"|\b(?:wrangler\s+)?(?:secret\s+(?:put|bulk|delete)|(?:api-)?token\s+create)\b"
    r"|/zones/[^\s'\"/]+/(?:dns_records|workers/routes)|/workers/domains\b"
    r"|/user/tokens\b|/accounts/[^\s'\"/]+/tokens\b"
)
DOMAIN = re.compile(r"(?i)cloudflare_dns_create|business[.\s]+domain[.\s]+(?:set|prove)")
HTTP_MUTATION = re.compile(
    r"(?i)(?:^|\s)(?:-[A-Za-z]*X\s*|--(?:request|method)(?:=|\s+))['\"]?(?:POST|PUT|PATCH|DELETE|CONNECT|TRACE)\b"
    # curl's write flags are case-sensitive: -d -F -T -K write, -D -f -t -k only read.
    r"|(?:^|\s)(?:-[a-zA-Z]*(?-i:[dFTK])\S*|--(?:data[\w-]*|form[\w-]*|json|upload-file|config|(?:post|body)-(?:data|file))\b)"
)
# The relay sender a tool needs for its owner's sign-in mail: rer checks the destination and writes the settings to the named file,
# and no message goes out. Any other form of mail.sender, and its revoke, stays refused.
MAIL_SENDER = re.compile(r"\brer\s+business\s+call\s+mail\.sender(?![\w.])((?:[^;&|\n]|(?<=>)&(?=\d))*)")
SENDER_OPTIONS = {"--tool", "--address", "--env-file"}
SHELL_DELIMITERS = re.compile(r"[;&|\x60\n()]")
SIGNAL = re.compile(r"(?:^|[\s;&|(`])(?:[^\s;&|(`]+/)?kill\s+([^;&|)`\n]+)")
ALWAYS_BLOCK = re.compile(r"(?:^|[\s;&|(`])(?:[^\s;&|(`]+/)?(?:pkill|killall|osascript|launchctl|crontab)\s")
SECRET_NAMES = re.compile(r"\b(?:TWILIO_[A-Z0-9_]+|SENDGRID_API_KEY)\b")
# Mask before JSON encoding. Quoted or escaped values inside a command can contain
# whitespace and delimiters, so keep only the command prefix at a credential.
CREDENTIAL = r"(?:token|secret|password|passwd|api[_-]?key|private[_-]?key|authorization|cookie|credential)"
SENSITIVE = re.compile(CREDENTIAL, re.I)
REDACT = re.compile(
    rf"""(?i)\b(?:bearer|basic)\s+|\b[\w-]*{CREDENTIAL}[\w-]*[\\"']*\s*[=:]"""
    rf"""|--[\w-]*{CREDENTIAL}[\w-]*\s+|(?<!\S)(?:-u|--user[=\s])|://[^/\s@]+@|-----BEGIN [^\n]*PRIVATE KEY"""
)
OPAQUE = re.compile(r"[A-Za-z0-9+/_=-]{40,}")


def masked(value):
    if isinstance(value, dict):
        return {masked(k): "<redacted>" if SENSITIVE.search(k) else masked(v) for k, v in value.items()}
    if isinstance(value, list):
        return [masked(v) for v in value]
    if isinstance(value, str):
        if match := REDACT.search(value):
            value = value[:match.start()] + "<redacted>"
        return OPAQUE.sub("<redacted>", value)
    return value


REDIRECT = re.compile(r"(?<![<>])>>?\s*(?:'([^']+)'|\"([^\"]+)\"|([^\s;&|]+))")
FILE_VERBS = {"cp", "mv", "rm", "rmdir", "ln", "mkdir", "touch", "tee", "truncate", "chmod", "chown", "patch"}
TREE_VERBS = {"ls", "find", "rg", "grep", "du", "tree", "mv", "rm", "rmdir", "rsync"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit", "apply_patch"}
MESSAGE_TOOLS = re.compile(r"(?i)^(?:SendMessage|SendUserMessage|PushNotification|.*__(?:send|reply|publish)(?:_|$))")
DECISION_FIELDS = {"kind", "class", "request_id", "words", "action", "because", "default"}
DECISIONS_PER_DAY = 3
SWITCHES = {"cutover", "tool.switch"}
VENDOR_DOMAINS = {"pingdom.com", "pagerduty.com", "sentry.io", "zendesk.com", "sorryapp.com"}


def switch_open(asked, key, day):
    """Reserve even an uncertain submission today. Check older proposals on the paired Business."""
    other = [name for name in asked if name.split(" ")[0] in SWITCHES and name != key]
    if any(asked[name] == day for name in other):
        return True
    if not os.environ.get("RER_STARTER_RER"):
        return bool(other)
    try:
        rer = [os.environ["RER_STARTER_NODE"], os.environ["RER_STARTER_RER"]]
        result = subprocess.run([*rer, "business", "call", "decision.inventory", "--json"],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=True)
        needs = json.loads(result.stdout)["needs"]
        return not isinstance(needs, list) or any(row["class"] in SWITCHES for row in needs)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return True


def valid_clarification(need):
    # The platform checks that this computer holds the owner's working request.
    if not all(isinstance(need.get(k), str) and need[k].strip() for k in DECISION_FIELDS):
        return False
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", need["request_id"]):
        return False
    options = need.get("options")
    if not isinstance(options, list) or not 2 <= len(options) <= 6:
        return False
    ids, labels = set(), {"decline"}
    for option in options:
        if not isinstance(option, dict) or set(option) != {"id", "label"}:
            return False
        key, label = option["id"], option["label"]
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", key) or key in ids:
            return False
        # Today measures labels in UTF-16 code units and compares their visible words.
        if (not isinstance(label, str) or len(label.encode("utf-16-le")) > 2 * 100
                or any(unicodedata.category(c) in {"Cc", "Cf"} for c in label)
                or re.search(r"(?i)https?://|\bbearer\s+\S|\bcfat_", label)):
            return False
        # The saved pair must survive Today's whitespace folding and CLI JSON redaction exactly.
        if label != " ".join(label.split()):
            return False
        if any(re.search(r"bz_[a-z]+_[A-Za-z0-9_-]+", value) for value in (key, label)):
            return False
        words = re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", label).lower()).strip()
        if not words or words in labels:
            return False
        ids.add(key)
        labels.add(words)
    return True


def matches_domain(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def inside(path, root):
    return path == root or root in path.parents


def shell_words(command):
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def hostname(url):
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:  # text such as a grep pattern "https://[^ ]*" is not an address
        return ""


def own_child(pid, agent_pid):
    while pid > 1:
        if pid == agent_pid:
            return False
        try:
            pid = int(subprocess.check_output(
                ["ps", "-o", "ppid=", "-p", str(pid)], stderr=subprocess.DEVNULL, text=True
            ).strip())
        except (ValueError, OSError, subprocess.CalledProcessError):
            return False
        if pid == agent_pid:
            return True
    return False


class Guard:
    def __init__(self, company, record, session):
        self.company = company
        self.record = record
        self.session = session
        self.settings = company / "pass-policy.json"
        self.config = json.loads(self.settings.read_text()) if self.settings.exists() else {}
        self.sources = Sources(company, self.config)

    def roll(self, command, cwd, context):
        selections = re.findall(r"(?:^|\s)MANAGER_ROLL=([A-Za-z0-9_-]+)(?=\s|$)", command)
        if len(selections) != 1:
            return "identify the tool with MANAGER_ROLL and record its restore point before deploying"
        tool = selections[0]
        tools = self.config.get("tools", {})
        if tools and tool not in tools:
            return "use the tool id in the company policy"
        entry = tools.get(tool, {})
        location = f"{cwd} {context}".lower()
        for other, config in tools.items():
            if other != tool and any(ref.lower() in location for ref in config.get("references", [])):
                return "deploy one tool and use its own restore point"
        for marker in entry.get("move_markers", []):
            path = Path(marker)
            if not path.is_absolute():
                path = self.company / path
            try:
                lines = path.read_text().splitlines()
            except FileNotFoundError:
                continue
            if not lines or not lines[-1].startswith("end "):
                return "the tool has an active data move"
        book = self.record / entry.get("runbook", f"tools/{tool}.md")
        marker = f"Manager restore point {self.session}: "
        entries = [line[len(marker):].split(";", 2) for line in book.read_text().splitlines()
                   if line.startswith(marker)] if book.is_file() else []
        if not entries or len(entries[-1]) != 3 or not all(part.strip() for part in entries[-1]):
            return "record the running version, state restore point and undo in the runbook before deploying"
        if SECRET_NAMES.search(command):
            return "keep Twilio and SendGrid bindings out of the roll"
        for m in re.finditer(r"--env-file(?:=|\s+)([^\s;&|)]+)", command):
            value = m[1].strip("'\"")
            if value.startswith("$"):
                return "give the deploy's env file as a literal path for the binding check"
            path = cwd / value
            if not path.is_file():
                return "use an absolute, existing deploy env file"
            if re.search(r"(?m)^\s*(?:export\s+)?(?:TWILIO_[A-Z0-9_]+|SENDGRID_API_KEY)\s*=", path.read_text()):
                return "keep Twilio and SendGrid bindings out of the deploy env file"
        return None

    def mail_sender(self, tail, cwd):
        """One tool's relay sender, in the one form that names a tool, its address and a private file for the settings."""
        if self.config.get("mail_sender") is False:
            return "this company's policy keeps relay senders for its set-up session"
        words = shell_words(tail)
        given, index = {}, 0
        while index < len(words):
            word = words[index]
            key, equals, value = word.partition("=")
            if re.fullmatch(r"\d?>&\d|2>/dev/null|--json", word):
                index += 1
            elif key in SENDER_OPTIONS and key not in given and (equals or index + 1 < len(words)):
                given[key] = value if equals else words[index + 1]
                index += 1 if equals else 2
            else:
                return "ask for a relay sender with --tool NAME --address URL --env-file FILE, nothing more"
        if set(given) != SENDER_OPTIONS:
            return "ask for a relay sender with --tool NAME --address URL --env-file FILE, nothing more"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,40}", given["--tool"]) or not re.fullmatch(r"https://[^\s/@?#]+(?:/\S*)?", given["--address"]):
            return "name the tool and its https address for the relay sender"
        target = given["--env-file"]
        if "$" in target or not Path(target).is_absolute():
            return "give the relay sender's settings file as a literal absolute path"
        if self.protected(target, cwd) or not inside(Path(target).resolve(), self.company.resolve()):
            return "keep the relay sender's settings in a private file in the company folder"
        return None

    def decision(self, report, cwd):
        """A scheduled report may carry one Today decision, never another kind of need."""
        words = shell_words(report)
        values = [w[len("--need="):] if w.startswith("--need=") else words[i + 1]
                  for i, w in enumerate(words) if (w == "--need" and i + 1 < len(words)) or w.startswith("--need=")]
        if len(values) != 1:
            return "give one Today decision as --need @file"
        try:
            text = values[0]
            if text.startswith("@"):
                text = (cwd / Path(os.path.expanduser(text[1:]))).read_text()
            need = json.loads(text)
        except (OSError, ValueError):
            return "write the decision's JSON file first, then report it with --need @file in its own command"
        fields = DECISION_FIELDS
        if isinstance(need, dict) and need.get("class") == "cutover":
            fields = fields | {"plan"}
        elif isinstance(need, dict) and need.get("class") == "request.clarification":
            if not valid_clarification(need):
                return "give the original request UUID, a complete decision and two to six distinct, plain choices"
            fields = fields | {"options"}
        elif isinstance(need, dict) and need.get("class") == "policy_revision":
            if not valid_binding(need.get("policy_revision")):
                return "bind the complete proposed policy to its Business, owner, current base and document digest"
            if not all(isinstance(need.get(field), str) and need[field].strip()
                       for field in ("words", "action", "because", "default")):
                return "give the policy question, action, reason and recommended answer"
            fields = fields | {"policy_revision"}
        if not (isinstance(need, dict) and need.get("kind") == "decision" and set(need) <= fields
                and isinstance(need.get("class"), str) and isinstance(need.get("request_id"), str)
                and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,79}", need["request_id"])):
            return "a scheduled pass asks only Today decisions with a class and a stable request_id"
        # pass-policy.json "held_decisions": decision classes or request ids the company holds back from Today.
        held = self.config.get("held_decisions", [])
        if not isinstance(held, list) or {need["class"], need["request_id"]} & set(held):
            return "the company holds this decision; keep it in the record until the hold is lifted"
        ledger = self.company / "passes/today-asks.json"
        key, day = need["class"] + " " + need["request_id"], datetime.now(timezone.utc).strftime("%Y-%m-%d")
        # Reserve the decision before submission, even if the manager loses the reply.
        with (self.company / "passes/today-asks.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            asked = json.loads(ledger.read_text()) if ledger.exists() else {}
            if need["class"] in SWITCHES and switch_open(asked, key, day):
                return "confirm Today has no pending switch and settle the prior proposal first"
            if key not in asked:
                if sum(1 for first in asked.values() if first == day) >= DECISIONS_PER_DAY:
                    return f"at most {DECISIONS_PER_DAY} new Today decisions a day; keep the rest in the record for tomorrow"
                asked[key] = day
                with tempfile.NamedTemporaryFile(mode="w", dir=ledger.parent, delete=False) as staged:
                    json.dump(asked, staged, indent=1, sort_keys=True)
                os.replace(staged.name, ledger)
        return None

    def protected(self, value, cwd):
        path = (cwd / Path(os.path.expanduser(os.path.expandvars(value)))).resolve()
        paths = [self.settings, self.company / "pass.env", self.company / "release-watch.json",
                 self.company / "pack", self.company / "passes/.lock", self.company / "passes/.specialist-lock",
                 self.company / "passes/company-work.json", self.company / "passes/domain-work.json",
                 self.company / "passes/today-asks.json", self.company / "passes/today-asks.lock",
                 Path(__file__).resolve().parent.parent.parent]
        if path.parent == self.company / "passes" and path.name.endswith(".plan.json") and not self.session.startswith("manager-"):
            return True
        if self.session.startswith("helper-") or os.environ.get("RER_RELEASE_LAUNCHER_READY") == "no":
            paths.append(self.company / "work/rer-update")
        paths += [Path(p).expanduser() for p in self.config.get("protected_paths", [])]
        anchors = self.config.get("publisher_anchors")
        if isinstance(anchors, str) and anchors:
            paths.append(self.company / anchors)
        shared_host = Path.home() / ".orchestrator"
        return (path.parent == self.company / "passes" and path.name.startswith(".tool-")
                or inside(path, shared_host) and not inside(path, self.company)
                or any(inside(path, p.resolve()) for p in paths))

    def dispatcher_read(self, command, cwd):
        """Only literal manager inspections of this pack's dispatcher, optionally beside its local records."""
        if cwd != self.company or not re.fullmatch(r"manager-[0-9]{8}T[0-9]{6}Z", self.session):
            return False
        relative = "skills/manage-on-schedule/company_work.py"
        source = "pack/" + relative
        script = Path(__file__).resolve().with_name("company_work.py")
        if (script != cwd / ".rer/agent-harness" / relative or (cwd / source).resolve() != script
                or not script.is_file() or script.stat().st_nlink != 1):
            return False
        # Match the original shell text, never the version with search patterns or comments blanked.
        inspected = False
        for part in command.split(";"):
            part = part.strip(" \t")
            if (re.fullmatch(r"grep -[inE]+ '[a-zA-Z0-9_][a-zA-Z0-9_| .-]*' " + re.escape(source), part)
                    or re.fullmatch("cat " + re.escape(source) + r" *\| *head -[0-9]+", part)):
                inspected = True
                continue
            if re.fullmatch(r"cat operations/tools/[a-zA-Z0-9_-]+\.md", part):
                path = cwd / part[4:]
            elif match := re.fullmatch(r"cat passes/(manager-[0-9]{8}T[0-9]{6}Z)-\*\.plan\.json", part):
                if match[1] >= self.session or (cwd / "passes").resolve() != cwd / "passes":
                    return False
                plans = list(cwd.glob(part[4:]))
                if len(plans) != 1 or not re.fullmatch(
                        re.escape(match[1]) + r"-[0-9a-f]{32}\.plan\.json", plans[0].name):
                    return False
                path = plans[0]
            else:
                return False
            if (path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1
                    or self.protected(str(path), cwd) or self.sources.denied(str(path), cwd)):
                return False
        return inspected

    def command(self, command, cwd, *, shell=True, domain_step=None, bash_read=False):
        # Rules judge what the shell will run: text only written to a file or searched for is blanked first.
        compact = executed(command.replace("\\\n", ""))
        if (self.sources.denied(compact, cwd, inspection=shell and compact == command)
                or (shell and self.sources.shell_denied(compact))):
            return "use only this Business and its permitted sources"
        if re.search(r"\b(?:rer_update\.py|release-watch\.py\b[^;&|\n]*--daily-intake)\b", compact):
            return "the starter owns launcher checks and daily intake"
        # Only the locked runner can supply a stage. Hook JSON and shell input
        # never select the stage, grant or command, even for a manager.
        if DOMAIN.search(re.sub(r"""['"\\]""", "", compact)) or domain_step is not None:
            from managed_domain import allowed
            if not allowed(self.session, command, domain_step):
                return "leave managed domain work to the scheduled manager plan"
        if OWNER.search(compact):
            return "leave sign-in, approvals, notifications and live switches to the owner"
        if self.session.startswith("helper-") and re.search(
                r"\b(?:session\.report|request\.reply|account\.post|cutover\.py|long-run\.py|release-watch\.py)\b", compact):
            return "hand the result to the manager and keep the work inside this tool step"
        if self.session.startswith("specialist-") and re.search(
                r"\brequest\.reply\b|\bsession\.report\b[^;&|\n]*--(?:need|withdraw|tools|choice[-_]statuses)\b", compact):
            return "only the manager reports inventory, requests and decisions"
        sending = sending_flags(compact)
        scanned = compact
        for match in MAIL_SENDER.finditer(compact):
            if rule := self.mail_sender(match[1], cwd):
                return rule
            scanned = scanned.replace(match[0], " ")
        if MESSAGE_TOOLS.search(compact) or MAIL.search(scanned):
            return "scheduled passes do not send messages or mail"
        # The same restrictions apply through the paired Node entry point and the rer command on PATH.
        reports = re.findall(r"""\bbusiness\s+call\s+['"]?session\.report\b['"]?([^;&|\n]*)""", compact)
        for report in reports:
            if re.fullmatch(r"\s+(?:--help|-h)(?:\s+2?>[^\s]*)?\s*", report):
                continue
            states = re.findall(r"--state(?:[= 	]+)['\"]?([\w$-]+)", report)
            if states not in (["started"], ["working"]) or re.search(r"--(?:sign[-_]in|args(?:[-_]file)?|input)\b", report):
                return "use a started or working Business report without sign-in"
            if re.search(r"--need\b", report) and (rule := self.decision(report, cwd)):
                return rule
        if "session.report" in compact and re.search(r"\b(?:curl|wget)\b", compact) and HTTP_MUTATION.search(sending):
            return "submit the scheduled report through rer business call so its state can be checked"
        if (re.search(r"\bbusiness\s+mcp\b|\bmanaged_domain\.py\b", compact)
                or re.search(r"\bcompany_work\.py\b", compact) and not (bash_read and self.dispatcher_read(command, cwd))):
            return "use named rer business calls so the mail guard can check the tool"
        if ALWAYS_BLOCK.search(compact):
            return "keep the host's jobs and scheduler outside the pass"
        for match in SIGNAL.finditer(compact):
            pids = [w for w in shell_words(match[1]) if not re.fullmatch(r"-(?:s|TERM|KILL|INT|HUP|[0-9]+)|TERM|KILL|INT|HUP|--", w)]
            agent_pid = int(os.environ.get("MANAGER_RUNNER_PID", "0"))
            if not pids or not all(pid.isdecimal() and own_child(int(pid), agent_pid) for pid in pids):
                return "signal only a verified exact PID belonging to this pass"
        urls = re.findall(r"https?://[^\s'\"<>`]+", compact)
        domains = [hostname(url) for url in urls]
        old_service = any(matches_domain(host, VENDOR_DOMAINS | set(self.config.get("read_only_hosts", []))) for host in domains)
        http_write = bool(HTTP_MUTATION.search(sending))
        if old_service and http_write:
            return "old tools are GET or HEAD only"
        if OWNER_ACTION.search(compact) and (not urls or http_write):
            return "move a live name only with skills/cut-over; leave provider keys and payments to the owner"
        if re.search(r"\b(?:git\s+(?:-C\s+\S+\s+)?push|gh\s+(?:repo\s+create|release\s+(?:create|upload))|scp|sftp)\b", compact):
            return "keep the company's material in its folder and its existing hosting account"
        if re.search(r"\b(?:rer\s+business\s+call|curl|wget)\b", compact) and re.search(
            r"(?i)(?:\b(?:invite|notify|send[-_](?:email|sms|message)|password\.(?:set|reset))\b|/(?:invitations|messages|send|notify)(?:/|\s|$))",
            compact,
        ) and (not urls or http_write):
            return "do not invite, notify, message or change a password"
        if http_write and set(domains) - set(self.config.get("write_hosts", [])) and self.config.get("write_hosts"):
            return "send application writes only to the company or its approved hosting account"
        for match in REDIRECT.finditer(compact):
            if self.protected(next(v for v in match.groups() if v is not None), cwd):
                return "the runner, policy and host owner files are protected"
        for segment in SHELL_DELIMITERS.split(compact):
            words = shell_words(segment)
            for index, word in enumerate(words):
                verb = Path(word).name
                if verb in FILE_VERBS and any(self.protected(w, cwd) for w in words[index + 1:] if not w.startswith("-")):
                    return "the runner, policy and host owner files are protected"
                if verb in TREE_VERBS and any(
                    re.search(pattern, w) for w in words[index + 1:] for pattern in self.config.get("protected_tree_patterns", [])
                ):
                    return "use exact authorised capture paths; never list, move or remove the protected trees"
        for invocation, has_tool in release_mutations(compact, HTTP_MUTATION):
            if self.session.startswith("helper-"):
                return "the manager owns deployments"
            if not has_tool:
                return "identify the tool with MANAGER_ROLL and record its restore point before deploying"
            if rule := self.roll(invocation, cwd, compact):
                return rule
        return None

    def check(self, event):
        tool = event.get("tool_name", "")
        payload = event.get("tool_input") or {}
        cwd = self.company / (payload.get("workdir") or payload.get("cwd") or event.get("cwd") or ".")
        if DOMAIN.search(tool.replace("__", ".")) or (tool.startswith("mcp__") and DOMAIN.search(json.dumps(payload))):
            return "leave managed domain work to the scheduled manager plan"
        if MESSAGE_TOOLS.search(tool):
            return "scheduled passes do not send messages or mail"
        if tool in {"Bash", "exec_command", "Shell"}:
            return self.command(payload.get("command") or payload.get("cmd") or "", cwd,
                                bash_read=tool == "Bash" and payload.keys() == {"command"})
        if tool in WRITE_TOOLS:
            paths = [payload.get("file_path") or payload.get("notebook_path") or ""]
            paths += re.findall(r"(?m)^\*\*\* (?:Add|Update|Delete|Move to): (.+)$", payload.get("patch", ""))
            if any(self.protected(p, cwd) or self.sources.denied(p, cwd) for p in paths if p):
                return "the runner, policy and host owner files are protected"
        elif self.sources.denied(json.dumps(payload, ensure_ascii=False), cwd):
            return "use only this Business and its permitted sources"
        relay = tool.split("__")[-1] == "read_relay" or any(
            payload.get(field) == "read_relay" for field in ("name", "tool", "tool_name", "method"))
        if relay and self.sources.excluded_relay(relay_fields(payload)):
            return "use only this Business and its permitted sources"
        if tool.startswith("mcp__"):
            return self.command(tool.replace("__", " ") + " " + json.dumps(payload), cwd, shell=False)
        return None


def main():
    company, record, session, *options = sys.argv[1:]
    # The hook wrapper translates an evaluated denial back to 2 without failing the pass.
    denial = 10 if options == ["--runner"] else 2
    try:
        event = json.load(sys.stdin)
        rule = Guard(Path(company), Path(record), session).check(event)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        denial = 2
        rule = "the pass policy could not check this action"
    if rule:
        # Keep the refused input, redacted, so the next refusal can be replayed offline against this guard.
        try:
            payload = event.get("tool_input") or {}
            raw = json.dumps(payload, ensure_ascii=False)
            entry = {"tool": masked(event.get("tool_name", "")), "sha256": hashlib.sha256(raw.encode()).hexdigest(),
                     "input": json.dumps(masked(payload), ensure_ascii=False)[:4000]}
        except (NameError, AttributeError, TypeError, ValueError, RecursionError):
            entry = {}
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW
        fd = os.open(Path(company) / "passes/guard.log", flags, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as log:
            os.fchmod(log.fileno(), 0o600)
            print(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "pass": session,
                              "blocked": rule, **entry}, ensure_ascii=False), file=log)
        print(f"Manager scope: {rule}.", file=sys.stderr)
        return denial
    return 0


if __name__ == "__main__":
    sys.exit(main())
