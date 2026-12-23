"""Recognize terminal subscription refusals and determine whether replay is safe."""

import json
import math
import re
from datetime import datetime, timedelta
from itertools import chain
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


UNKNOWN_RESET_SECONDS = 15 * 60
LIMIT_MESSAGE = re.compile(
    r"^(?:you(?:'ve| have) (?:hit|reached|exceeded) your (?:(?:weekly|session|usage|plan|5-hour) )*limit\b"
    r"|(?:the )?usage limit (?:has been )?(?:reached|exceeded)\b"
    r"|(?:weekly|session|usage) limit reached\b"
    r"|you(?:'re| are) out of (?:extra |weekly |session )?usage\b)", re.I)
RESET_PREFIX = r"\b(?:resets?|try again|retry)\s+(?:(?:at|on)\s+)?"
DURATION_UNIT = r"(?:days?|hours?|hrs?|minutes?|mins?|seconds?|secs?|[dhms])"
DURATION = re.compile(r"(\d+)\s*(" + DURATION_UNIT + r")", re.I)


def _number(value):
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            number = float(value)
            if math.isfinite(number) and number > 0:
                return number
        except (ValueError, OverflowError):
            pass
    return None


def _instant(value):
    number = _number(value)
    if number:
        # Provider timestamps may use Unix seconds or milliseconds.
        return number / 1000 if number >= 100_000_000_000 else number
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return None


def _text_reset(message, now):
    relative = re.search(RESET_PREFIX + r"in\s+((?:\d+\s*" + DURATION_UNIT
                         + r"(?![a-z])[,\s]*(?:and\s+)?)+)", message, re.I)
    if relative:
        units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
        return now + sum(float(n) * units[u[0].lower()] for n, u in DURATION.findall(relative[1]))

    iso = re.search(RESET_PREFIX + r"(\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?)", message, re.I)
    if iso:
        return _instant(iso[1])

    clock = re.search(RESET_PREFIX
                      + r"(?:([a-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?[, ]+(?:at\s+)?)?"
                      + r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b(?:\s*\(([\w/+_-]+)\))?", message, re.I)
    if not clock:
        return None
    month_name, day, year, hour, minute, meridiem, zone_name = clock.groups()
    if not minute and not meridiem:
        return None
    try:
        zone = ZoneInfo(zone_name) if zone_name else None
        local_now = datetime.fromtimestamp(now, zone)
        hour = int(hour)
        if meridiem:
            if not 1 <= hour <= 12:
                return None
            hour = hour % 12 + (12 if meridiem.lower() == "pm" else 0)
        deadline = local_now.replace(hour=hour, minute=int(minute or 0), second=0, microsecond=0)
        if month_name:
            month = datetime.strptime(month_name[:3].title(), "%b").month
            deadline = deadline.replace(year=int(year or local_now.year), month=month, day=int(day))
            if not year and deadline < local_now:
                deadline = deadline.replace(year=deadline.year + 1)
        elif deadline < local_now:
            deadline += timedelta(days=1)
        return deadline.timestamp()
    except (ValueError, ZoneInfoNotFoundError, OverflowError, OSError):
        return None


def _named_reset(details, message, now):
    for key in ("resetsAt", "resets_at", "reset_at"):
        value = _instant(details.get(key))
        if value:
            return max(now + 1, value)
    seconds = _number(details.get("resets_in_seconds"))
    value = now + seconds if seconds else _text_reset(message, now)
    return max(now + 1, value) if value and math.isfinite(value) else None


def _codex_error(error, now):
    if isinstance(error, str):
        error = {"message": error}
    if not isinstance(error, dict):
        return None
    message = error.get("message", "")
    if not isinstance(message, str):
        return None
    # Some CLI versions wrap the service's JSON error in an HTTP diagnostic.
    encoded = re.match(r"(?:unexpected status 429 [^:\n]+:\s*)?(\{.*)", message, re.I)
    if encoded:
        try:
            body, _ = json.JSONDecoder().raw_decode(encoded[1])
        except ValueError:
            return None
        if isinstance(body, dict) and isinstance(body.get("error"), dict):
            error = body["error"]
            message = error.get("message", "")
    if (error.get("code") == "usage_limit_reached" or error.get("type") == "usage_limit_reached"
            or (isinstance(message, str) and LIMIT_MESSAGE.match(message.replace("’", "'")))):
        return _named_reset(error, message if isinstance(message, str) else "", now) or now + UNKNOWN_RESET_SECONDS
    return None


def _claude_events(events, now):
    before_work = True
    refused = False
    reset = None
    for event in events:
        tag = event.get("type")
        if tag == "system" and event.get("subtype") == "init":
            continue
        if tag == "rate_limit_event":
            info = event.get("rate_limit_info")
            refused = isinstance(info, dict) and info.get("status") == "rejected"
            reset = _named_reset(info, "", now) if refused else None
            continue
        if tag == "assistant" and event.get("error") == "rate_limit" and not event.get("parent_tool_use_id"):
            message = event.get("message", {})
            blocks = message.get("content", []) if isinstance(message, dict) else None
            if not isinstance(blocks, list) or any(
                not isinstance(b, dict) or b.get("type") != "text" for b in blocks
            ):
                before_work = False
                refused, reset = False, None
                continue
            words = " ".join(str(b.get("text", "")) for b in blocks)
            refused = True
            reset = reset or _named_reset(event, words, now)
            continue
        if tag == "result" and event.get("is_error") is True:
            if event.get("api_error_type") != "rate_limit_error" and not (
                refused and event.get("terminal_reason") in (None, "api_error")
                and event.get("api_error_type") is None
            ):
                before_work = False
                refused, reset = False, None
                continue
            usage = event.get("usage", {})
            if (event.get("num_turns", 0) not in (0, 1)
                    or not isinstance(usage, dict) or usage.get("output_tokens", 0) != 0):
                before_work = False
            refused = True
            reset = reset or _named_reset(event, str(event.get("result", "")), now)
            continue
        # A regular assistant message, tool result or unknown event may represent work.
        before_work = False
        refused, reset = False, None
    return (reset or now + UNKNOWN_RESET_SECONDS, before_work) if refused else None


def _codex_events(events, now):
    before_work = True
    refused = None
    thread = turn = False
    for event in events:
        tag = event.get("type")
        if tag in ("thread.started", "turn.started"):
            refused = None
            thread, turn = True, turn or tag == "turn.started"
        elif tag == "error":
            refused = _codex_error(event, now)
        elif tag == "turn.failed":
            refused = _codex_error(event.get("error"), now)
        else:
            # In particular, every item.started / completed can carry work or a tool call. Only the CLI's own startup
            # diagnostics, error items completed after the thread starts and before its first turn, precede any request.
            item = event.get("item")
            if not (thread and not turn and tag == "item.completed"
                    and isinstance(item, dict) and item.get("type") == "error"):
                before_work = False
            refused = None
    return (refused, before_work) if refused is not None else None


def usage_refusal(kind, log_path, now):
    """For a failed CLI, return (reset epoch seconds, before work) or None."""
    if kind not in ("claude", "codex"):
        return None
    now = float(now)
    try:
        with Path(log_path).open(encoding="utf-8") as stream:
            lines = (line.strip() for line in stream if line.strip())
            first = next(lines, "")
            # Only accept a standalone CLI diagnostic in an otherwise empty plain log.
            if not first.startswith("{"):
                diagnostic = re.fullmatch(r"(?:ERROR|Error):\s*(.+)", first)
                if diagnostic and next(lines, None) is None:
                    reset = _codex_error(diagnostic[1], now)
                    if reset is not None:
                        return (reset, True)
                return None

            def objects():
                for line in chain((first,), lines):
                    event = json.loads(line)
                    if not isinstance(event, dict):
                        raise ValueError("invalid event")
                    yield event

            return (_claude_events if kind == "claude" else _codex_events)(objects(), now)
    except (ValueError, OSError, RecursionError):
        return None


CODEX_SIGNED_OUT = re.compile(r"Your (?:access token|authentication session) could not be refreshed\b.*\bsign in again\b", re.S)


def signed_out(kind, log_path):
    """Whether the CLI ended a session because nobody is signed in to it, or its sign-in ended. Its last word says so; a
    refused request it tried again (Claude Code's api_retry) does not."""
    try:
        with Path(log_path).open(encoding="utf-8") as stream:
            lines = [line.strip() for line in stream if line.strip()]
        if kind == "codex":
            said = [json.loads(line) for line in lines if line.startswith("{")]
            if not said:
                return any(line.startswith("Error: Not logged in") for line in lines)
            error = said[-1].get("error") if said[-1].get("type") == "turn.failed" else None
            return isinstance(error, dict) and bool(CODEX_SIGNED_OUT.match(str(error.get("message", ""))))
        said = [json.loads(line) for line in lines if line.startswith("{") and '"assistant"' in line]
        said = [row for row in said if row.get("type") == "assistant"]
        return bool(said) and said[-1].get("error") == "authentication_failed"
    except (OSError, ValueError):
        return False


def no_work(kind, log_path):
    """Whether a failed CLI's log shows that no work started: no tool ran and no output was produced, so the same brief can
    run again on another model without repeating anything. A plain diagnostic (an option or model the CLI refused) is no
    work; any assistant output, tool call or tool result is work, as is a log that cannot be read."""
    if kind not in ("claude", "codex"):
        return False
    try:
        with Path(log_path).open(encoding="utf-8") as stream:
            lines = [line.strip() for line in stream if line.strip()]
    except OSError:
        return False
    for line in lines:
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            return False
        if not isinstance(event, dict):
            return False
        tag = event.get("type")
        if kind == "codex":
            if tag in ("thread.started", "turn.started", "error", "turn.failed"):
                continue
            return False
        if tag in ("system", "rate_limit_event"):
            continue
        if tag == "assistant" and event.get("error") and not event.get("parent_tool_use_id"):
            message = event.get("message", {})
            blocks = message.get("content", []) if isinstance(message, dict) else None
            if isinstance(blocks, list) and all(isinstance(b, dict) and b.get("type") == "text" for b in blocks):
                continue
            return False
        if tag == "result" and event.get("is_error") is True:
            usage = event.get("usage", {})
            if event.get("num_turns", 0) in (0, 1) and isinstance(usage, dict) and usage.get("output_tokens", 0) == 0:
                continue
        return False
    return True
