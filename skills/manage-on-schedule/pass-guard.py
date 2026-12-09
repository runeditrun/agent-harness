"""PreToolUse guard for a scheduled manager. Denials log the rule, never tool input."""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from urllib.parse import urlsplit


MAIL = re.compile(
    r"(?i)(?:\b(?:sendgrid|twilio|sendmail|smtp|smtplib|mailgun|mailchannels|postmark)\b"
    r"|\b(?:mail\.sender(?:\.revoke)?|mail\.send|messages?\.send|conversations\.reply)\b"
    r"|(?:api\.resend\.com|/api/(?:auth/)?(?:email-signin|request-sign-in|send-magic-link))"
    r"|(?:^|\s)(?:[\w./-]+/)?(?:mailx?|alert-send\.sh|alert_send\.py)\s)"
)
OWNER_ACTION = re.compile(
    r"(?i)\b(?:cloudflare_dns_create|mail\.domain(?:\.\w+)?|billing\.(?:pay|subscribe|checkout))\b"
    r"|\b(?:wrangler\s+)?(?:secret\s+(?:put|bulk|delete)|(?:api-)?token\s+create)\b"
    r"|/zones/[^\s'\"/]+/(?:dns_records|workers/routes)|/workers/domains\b"
    r"|/user/tokens\b|/accounts/[^\s'\"/]+/tokens\b"
)
DEPLOY = re.compile(
    r"\b(?:rer\s+(?:(?:--\S+\s+)*deploy|pnpm\s+(?:run\s+)?deploy)"
    r"|(?:wrangler|npm|pnpm|bun|yarn)\s+(?:(?:run|exec)\s+)?(?:deploy|publish|rollback)"
    r"|wrangler\s+versions\s+(?:upload|deploy))\b"
    r"|/workers/scripts/[^/\s'\"?]+(?:/(?:versions|deployments))?\b"
)
HTTP_MUTATION = re.compile(
    r"(?i)(?:^|\s)(?:-[A-Za-z]*X\s*|--(?:request|method)(?:=|\s+))['\"]?(?:POST|PUT|PATCH|DELETE|CONNECT|TRACE)\b"
    r"|(?:^|\s)(?:-[a-zA-Z]*[dFTK]\S*|--(?:data[\w-]*|form[\w-]*|json|upload-file|config|(?:post|body)-(?:data|file))\b)"
)
SHELL_DELIMITERS = re.compile(r"[;&|\x60\n()]")
SIGNAL = re.compile(r"(?:^|[\s;&|(`])(?:[^\s;&|(`]+/)?kill\s+([^;&|)`\n]+)")
ALWAYS_BLOCK = re.compile(r"(?:^|[\s;&|(`])(?:[^\s;&|(`]+/)?(?:pkill|killall|osascript|launchctl|crontab)\s")
SECRET_NAMES = re.compile(r"\b(?:TWILIO_[A-Z0-9_]+|SENDGRID_API_KEY)\b")
REDIRECT = re.compile(r"(?<![<>])>>?\s*(?:'([^']+)'|\"([^\"]+)\"|([^\s;&|]+))")
FILE_VERBS = {"cp", "mv", "rm", "rmdir", "ln", "mkdir", "touch", "tee", "truncate", "chmod", "chown", "patch"}
TREE_VERBS = {"ls", "find", "rg", "grep", "du", "tree", "mv", "rm", "rmdir", "rsync"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit", "apply_patch"}
MESSAGE_TOOLS = re.compile(r"(?i)^(?:SendMessage|SendUserMessage|PushNotification|.*__(?:send|reply|publish)(?:_|$))")
VENDOR_DOMAINS = {"pingdom.com", "pagerduty.com", "sentry.io", "zendesk.com", "sorryapp.com"}


def matches_domain(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def inside(path, root):
    return path == root or root in path.parents


def shell_words(command):
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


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

    def roll(self, command, cwd):
        match = re.search(r"(?:^|\s)MANAGER_ROLL=([A-Za-z0-9_-]+)\b", command)
        if not match:
            return "identify the tool with MANAGER_ROLL and record its restore point before deploying"
        tool = match[1]
        tools = self.config.get("tools", {})
        if tools and tool not in tools:
            return "use the tool id in the company policy"
        entry = tools.get(tool, {})
        location = f"{cwd} {command}".lower()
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
        if not book.is_file() or not any(
            line.startswith(marker) and len(parts := line[len(marker):].split(";", 2)) == 3
            and all(part.strip() for part in parts)
            for line in book.read_text().splitlines()
        ):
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

    def protected(self, value, cwd):
        path = (cwd / Path(os.path.expanduser(os.path.expandvars(value)))).resolve()
        paths = [self.settings, self.company / "pass.env", self.company / "release-watch.json",
                 self.company / "pack", self.company / "passes/.lock",
                 Path(__file__).resolve().parent.parent.parent]
        paths += [Path(p).expanduser() for p in self.config.get("protected_paths", [])]
        anchors = self.config.get("publisher_anchors")
        if isinstance(anchors, str) and anchors:
            paths.append(self.company / anchors)
        shared_host = Path.home() / ".orchestrator"
        return (inside(path, shared_host) and not inside(path, self.company)
                or any(inside(path, p.resolve()) for p in paths))

    def policy_need(self, report, cwd):
        """The one need a scheduled pass may raise: the company's first policy as a Today decision (SKILL.md "Your wake").
        It must come from a file at a literal path, so the guard reads exactly what is sent."""
        if not re.search(r"--need\b", report):
            return None
        refused = "a scheduled report carries no need but the first-policy proposal, sent as --need \"$(cat <literal path>)\""
        found = re.fullmatch(r".*--need[= ]+(?:\"\$\(cat ([^\s$`)\"']+)\)\"|@([^\s$`\"']+))(?:\s.*)?", report.strip(), re.S)
        if not found or len(re.findall(r"--need\b", report)) != 1:
            return refused
        try:
            need = json.loads((Path(cwd) / Path(os.path.expanduser(found[1] or found[2]))).read_text())
        except (OSError, ValueError):
            return refused
        binding = need.get("policy_revision") if isinstance(need, dict) else None
        if need.get("kind") != "decision" or need.get("class") != "policy_revision" or not isinstance(binding, dict) \
                or binding.get("based_on") is not None:
            return refused
        return None

    def command(self, command, cwd):
        compact = command.replace("\\\n", "")
        if MESSAGE_TOOLS.search(compact) or MAIL.search(compact):
            return "scheduled passes do not send messages or mail"
        # A stream join such as 2>&1 is no command separator; take it out so its & does not end the report's arguments.
        joined = re.sub(r"(?<=\s)\d*>&\d+(?=\s|$)", "", compact)
        reports = re.findall(r"\brer\s+business\s+call\s+session\.report\b([^;&|\n]*)", joined)
        for report in reports:
            if re.fullmatch(r"\s+(?:--help|-h)(?:\s+2?>[^\s]+)?\s*", report):
                continue
            states = re.findall(r"--state(?:[= 	]+)['\"]?([\w$-]+)", report)
            need = self.policy_need(report, cwd)
            if need:
                return need
            if states not in (["started"], ["working"]) or re.search(r"--(?:sign[-_]in|args|input)\b", report) \
                    or ("--need" in report and states != ["working"]):
                return "use a started or working Business report without sign-in or a need"
        if "session.report" in compact and re.search(r"\b(?:curl|wget)\b", compact) and HTTP_MUTATION.search(compact):
            return "submit the scheduled report through rer business call so its state can be checked"
        if re.search(r"\brer\s+business\s+mcp\b", compact):
            return "use named rer business calls so the mail guard can check the tool"
        if ALWAYS_BLOCK.search(compact):
            return "keep the host's jobs and scheduler outside the pass"
        for match in SIGNAL.finditer(compact):
            pids = [w for w in shell_words(match[1]) if not re.fullmatch(r"-(?:s|TERM|KILL|INT|HUP|[0-9]+)|TERM|KILL|INT|HUP|--", w)]
            agent_pid = int(os.environ.get("MANAGER_RUNNER_PID", "0"))
            if not pids or not all(pid.isdecimal() and own_child(int(pid), agent_pid) for pid in pids):
                return "signal only a verified exact PID belonging to this pass"
        urls = re.findall(r"https?://[^\s'\"<>`]+", compact)
        domains = [(urlsplit(url).hostname or "").lower() for url in urls]
        if any(matches_domain(host, self.config.get("untouched_hosts", [])) for host in domains) or any(
            re.search(r"(?<![\w.-])" + re.escape(host) + r"(?![\w.-])", compact, re.IGNORECASE)
            for host in self.config.get("untouched_hosts", [])
        ):
            return "leave the company's untouched live tool alone"
        old_service = any(matches_domain(host, VENDOR_DOMAINS | set(self.config.get("read_only_hosts", []))) for host in domains)
        http_write = bool(HTTP_MUTATION.search(compact))
        if old_service and http_write:
            return "old tools are GET or HEAD only"
        if OWNER_ACTION.search(compact) and (not urls or http_write):
            return "leave cutovers, provider keys and payments to the owner"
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
        if DEPLOY.search(compact) and ("--dry-run" not in compact or http_write) and (not urls or http_write or re.search(r"\brer\s+deploy\b", compact)):
            return self.roll(compact, cwd)
        return None

    def check(self, event):
        tool = event.get("tool_name", "")
        payload = event.get("tool_input") or {}
        cwd = Path(payload.get("workdir") or event.get("cwd") or self.company)
        if MESSAGE_TOOLS.search(tool):
            return "scheduled passes do not send messages or mail"
        if tool in {"Bash", "exec_command", "Shell"}:
            return self.command(payload.get("command") or payload.get("cmd") or "", cwd)
        if tool in WRITE_TOOLS:
            paths = [payload.get("file_path") or payload.get("notebook_path") or ""]
            paths += re.findall(r"(?m)^\*\*\* (?:Add|Update|Delete|Move to): (.+)$", payload.get("patch", ""))
            if any(self.protected(p, cwd) for p in paths if p):
                return "the runner, policy and host owner files are protected"
        if tool.startswith("mcp__"):
            return self.command(tool.replace("__", " ") + " " + json.dumps(payload), cwd)
        return None


def main():
    company, record, session = sys.argv[1:]
    try:
        event = json.load(sys.stdin)
        rule = Guard(Path(company), Path(record), session).check(event)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        rule = "the pass policy could not check this action"
    if rule:
        with (Path(company) / "passes/guard.log").open("a", encoding="utf-8") as log:
            print(json.dumps({"pass": session, "blocked": rule}), file=log)
        print(f"Manager scope: {rule}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
