"""Read and check the evidence file a manager writes for compare.py. Reads that one file; nothing else."""
from datetime import date
import json
import re

# The limit is on the content as UTF-8, so the same turns pass or fail alike whether the file writes its words as
# characters or as \u escapes (up to six bytes for one); a file past FILE_LIMIT as written is not read at all.
LIMIT_BYTES = 2_000_000
FILE_LIMIT = 8 * LIMIT_BYTES
TRISTATE = ("yes", "no", "unknown")
KINDS = ("real", "test", "unknown")
# `pass`: put in front of the owner. `unknown`: the manager cannot judge the turn from the history it has; never taken
# from a missing or other value.
ACTIONS = ("reply", "send", "do", "pass", "hold", "nothing", "unknown")
GOES_OUT = ("reply", "send")
# A turn nobody wrote in for: the message the manager would have started, and who it is to.
OUTBOUND = ("prospect", "subscriber", "customer")
SAME = ("same", "partly", "different", "unknown")
REPLY_FACTS = ("recorded", "attempted", "held", "delivered")
WHEN_HELP = ("a time with its zone (2026-12-18T09:14:00Z or 2026-12-18T19:14:00+10:00), a date alone "
             "(2026-12-18) when only the day is known, or null when unknown")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
CLOCK = re.compile(
    r"[T ](?P<hour>[01][0-9]|2[0-3]):(?P<minute>[0-5][0-9])"
    r"(?::(?P<second>[0-5][0-9])(?:[.,](?P<fraction>[0-9]+))?)?"
    r"(?P<zone>Z|[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9])?"
)


class Refused(Exception):
    """The evidence cannot be compared as written; each line says where and why, without repeating its words."""

    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


def when(value):
    """The date or zoned time as written, or None when unknown; ValueError for a clock time without its zone."""
    if value in (None, "", "unknown"):
        return None
    if not isinstance(value, str):
        raise ValueError(f"not a date or time; give {WHEN_HELP}")
    text = value.strip()
    span(text)
    return text


def span(text):
    """UTC bounds as (whole seconds, fractional digits), independent of Python's ISO parser precision."""
    day = text[:10]
    try:
        if not DAY.fullmatch(day):
            raise ValueError
        midnight = date.fromisoformat(day).toordinal() * 86400
    except ValueError:
        raise ValueError(f"not a date or time; give {WHEN_HELP}") from None
    if date_only(text):
        # The day could have been recorded anywhere from UTC+14 to UTC-12.
        return (midnight - 14 * 3600, ""), (midnight + 36 * 3600, "")

    clock = CLOCK.fullmatch(text, 10)
    if not clock:
        raise ValueError(f"not a date or time; give {WHEN_HELP}")
    zone = clock["zone"]
    if not zone:
        raise ValueError(f"a clock time without its zone has no place in time; give {WHEN_HELP}")
    seconds = midnight + int(clock["hour"]) * 3600 + int(clock["minute"]) * 60 + int(clock["second"] or 0)
    if zone != "Z":
        offset = int(zone[1:3]) * 3600 + int(zone[-2:]) * 60
        seconds -= offset if zone[0] == "+" else -offset
    # After removing trailing zeros, digits compare lexically even beyond microseconds. Keep the input for display.
    instant = (seconds, (clock["fraction"] or "").rstrip("0"))
    return instant, instant


def date_only(text):
    return text is not None and len(text) == 10


def sort_key(text):
    """Dated turns by the middle of what their date allows, undated ones after them."""
    if text is None:
        return (1,)
    low, high = span(text)
    return (0, (low[0] + high[0]) // 2, low[1])


def overlaps(a, b):
    """True when two dates given cannot tell which came first: their spans meet."""
    (a_low, a_high), (b_low, b_high) = span(a), span(b)
    return a_low <= b_high and b_low <= a_high


def words(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def choice(value, allowed, where, problems, default="unknown"):
    if value in (None, ""):
        return default
    if value is True:
        value = "yes"
    if value is False:
        value = "no"
    if value not in allowed:
        problems.append(f"{where}: not one of {', '.join(allowed)}")
        return default
    return value


def people(value, where, problems):
    """How many people one message is to: one unless a list is given its size, None where that is not known."""
    if value in (None, ""):
        return 1
    if value == "unknown":
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        problems.append(f"{where}: a whole number of people, 1 or more, 'unknown', or left out for one person")
        return 1
    return value


def not_text(raw, mine, actual):
    """The text fields given as something else, by name; a live file with one still builds."""
    fields = [(key, raw.get(key)) for key in ("from", "customer_words", "kind_why", "same_note", "collides_why", "gaps")]
    fields += [(f"mine.{key}", mine.get(key)) for key in ("words", "to", "why")]
    fields += [(f"actual.{key}", actual.get(key)) for key in ("words", "by", "note")]
    found = [name for name, value in fields if value is not None and not isinstance(value, str)]
    return found + [key for key in ("mine", "actual") if raw.get(key) is not None and not isinstance(raw[key], dict)]


def lines(value, where, problems):
    """One text or a list of them, as a list."""
    if value is None or isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(v is not None and not isinstance(v, str) for v in value):
        problems.append(f"{where}: text, or a list of texts")
        return []
    return [words(v) for v in value if words(v)]


def utf8_size(value):
    """The content's size as UTF-8, however the file spelled it; UnicodeEncodeError for half a character."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def load(path):
    try:
        with open(path, "rb") as handle:
            raw = handle.read(FILE_LIMIT + 1)
    except OSError as error:
        raise Refused([f"the evidence file: {error.strerror}"])
    if len(raw) > FILE_LIMIT:
        raise Refused([f"the evidence file: over {FILE_LIMIT} bytes as written, so not read; its content stays under "
                       f"{LIMIT_BYTES} bytes as UTF-8"])
    try:
        data = json.loads(raw)  # UTF-8, with or without a byte order mark
    except json.JSONDecodeError as error:
        raise Refused([f"the evidence file: not readable JSON at line {error.lineno} column {error.colno}"])
    except (ValueError, RecursionError):
        raise Refused(["the evidence file: not readable as UTF-8 JSON"])
    try:
        size = utf8_size(data)
    except UnicodeEncodeError:
        turns = data.get("turns") if isinstance(data, dict) and isinstance(data.get("turns"), list) else []
        where = [f"turn {n}" for n, t in enumerate(turns, 1) if not encodes(t)] or ["the evidence file"]
        raise Refused([f"{w}: half a character (a lone \\u escape such as \\ud83d); the export cut a character"
                       for w in where])
    if size > LIMIT_BYTES:
        raise Refused([f"the evidence file: {size} bytes of content as UTF-8; a comparison of recent turns stays under "
                       f"{LIMIT_BYTES}, refused whole rather than cut: split it into two"])
    return check(data)


def encodes(value):
    try:
        utf8_size(value)
        return True
    except UnicodeEncodeError:
        return False


def dated(value, where, problems):
    try:
        return when(value)
    except ValueError as error:
        problems.append(f"{where}: {error}")
        return None


def check(data):
    problems = []
    if not isinstance(data, dict) or not isinstance(data.get("turns"), list):
        raise Refused(["the file is an object with a \"turns\" list (compare.py template shows one)"])
    window = data.get("window") if isinstance(data.get("window"), dict) else {}
    head = {"company": words(data.get("company")), "read_note": words(data.get("read_note")),
            "window_from": dated(window.get("from"), "window.from", problems),
            "window_to": dated(window.get("to"), "window.to", problems),
            "scripts_read": "; ".join(lines(data.get("scripts_read"), "scripts_read", problems)) or None,
            "needs_from_owner": lines(data.get("needs_from_owner"), "needs_from_owner", problems),
            "keep_local": lines(data.get("keep_local"), "keep_local", problems)}
    turns, seen = [], {}
    for index, raw in enumerate(data["turns"], 1):
        where = f"turn {index}"
        if not isinstance(raw, dict):
            problems.append(f"{where}: each turn is an object")
            continue
        thread, turn = (words(str(raw[k])) if raw.get(k) is not None else None for k in ("thread", "turn"))
        for key in ("desk", "source"):
            if raw.get(key) is not None and not isinstance(raw[key], str):
                problems.append(f"{where} {key}: text, or left out")
        source = words(raw.get("source"))
        # The desk: the turn's own `desk` text, else its whole `source`, else unnamed; as written, never split.
        desk = words(raw.get("desk")) or source or ""
        if not thread or not turn:
            problems.append(f"{where}: \"thread\" and \"turn\" name the conversation and the message in it, as the source names them")
        elif (desk, thread, turn) in seen:
            problems.append(f"{where}: the same thread and turn as turn {seen[(desk, thread, turn)]}, in the same desk")
        else:
            seen[(desk, thread, turn)] = index
        mine = raw.get("mine") if isinstance(raw.get("mine"), dict) else {}
        actual = raw.get("actual") if isinstance(raw.get("actual"), dict) else {}
        action = mine.get("action")
        if action not in ACTIONS:
            problems.append(f"{where} mine.action: not one of {', '.join(ACTIONS)}")
        if action in ("reply", "send") and not words(mine.get("words")):
            problems.append(f"{where} mine.words: a {action} carries the words it would have sent")
        if action == "unknown" and not words(mine.get("why")):
            problems.append(f"{where} mine.why: an unknown says why the history available cannot settle it")
        facts = {name: choice(actual.get(name), TRISTATE, f"{where} actual.{name}", problems) for name in REPLY_FACTS}
        turns.append({
            "index": index, "desk": desk, "thread": thread, "turn": turn,
            "outbound": choice(raw.get("outbound"), OUTBOUND, f"{where} outbound", problems, default=None),
            "received_at": dated(raw.get("received_at"), f"{where} received_at", problems),
            "source": source, "from": words(raw.get("from")),
            "customer_words": words(raw.get("customer_words")),
            "kind": choice(raw.get("kind"), KINDS, f"{where} kind", problems),
            "kind_why": words(raw.get("kind_why")),
            "seen_answer_first": choice(raw.get("seen_answer_first"), TRISTATE, f"{where} seen_answer_first", problems),
            "mine": {"action": action, "words": words(mine.get("words")), "to": words(mine.get("to")),
                     "people": people(mine.get("people"), f"{where} mine.people", problems),
                     "why": words(mine.get("why")),
                     "drafted_at": dated(mine.get("drafted_at"), f"{where} mine.drafted_at", problems),
                     "would_send_at": dated(mine.get("would_send_at"), f"{where} mine.would_send_at", problems)},
            "actual": {**facts, "words": words(actual.get("words")), "by": words(actual.get("by")),
                       "reply_id": words(str(actual["reply_id"])) if actual.get("reply_id") is not None else None,
                       "at": dated(actual.get("at"), f"{where} actual.at", problems),
                       "note": words(actual.get("note"))},
            "same": choice(raw.get("same"), SAME, f"{where} same", problems),
            "same_note": words(raw.get("same_note")),
            "collides": choice(raw.get("collides"), TRISTATE, f"{where} collides", problems),
            "collides_why": words(raw.get("collides_why")),
            "gaps": words(raw.get("gaps")),
            "checks": [], "not_text": not_text(raw, mine, actual),
            "order_known": True,
        })
    if not turns and not problems:
        problems.append("no turns: a comparison needs at least one")
    if problems:
        raise Refused(problems)
    for item in turns:
        if item["outbound"] and item["mine"]["action"] == "reply":
            item["mine"]["action"] = "send"  # nobody wrote in, so it is a send, on the page and in every total
        # An outbound turn has no message in; when it would have gone places it.
        item["at"] = item["received_at"] or (item["mine"]["would_send_at"] if item["outbound"] else None)
        item["checks"] = contradictions(item) + collision_checks(item, head) + [
            f"{name} is given but not as text, so the page leaves it out" for name in item.pop("not_text")]
    # Each conversation (a thread within one desk) together, its turns in the order their dates allow; conversations
    # by their earliest turn.
    first = {}
    for item in turns:
        first[conversation(item)] = min(first.get(conversation(item), (2,)), sort_key(item["at"]))
    turns.sort(key=lambda t: (first[conversation(t)], t["thread"], t["desk"], sort_key(t["at"]), t["index"]))
    for item in turns:
        others = [o for o in turns if o is not item and conversation(o) == conversation(item)]
        if item["at"] is None:
            item["order_known"] = not others
        else:
            item["order_known"] = not any(o["at"] and overlaps(o["at"], item["at"])
                                          for o in others)
    return head, turns


def conversation(item):
    """A conversation is a thread within one desk: two desks may both have a thread 1."""
    return item["desk"], item["thread"]


def collision_checks(item, head):
    """Whether the owner's own scripts had already sent this person something it would repeat or cross. A `no` that rests on
    nothing read becomes unknown: nothing loaded is never none found."""
    notes, why = [], item["collides_why"]
    if item["collides"] == "no" and not why and not head["scripts_read"]:
        item["collides"] = "unknown"
        notes.append("no collision is given with nothing named that was read to rule it out; it counts as not known")
    if item["collides"] == "yes" and not why and not head["scripts_read"]:
        item["collides"] = "unknown"
        notes.append("a collision is given without what it collided with or anything read; it counts as not known")
    elif item["collides"] == "yes" and not why:
        notes.append("a collision is given without what it collided with")
    if item["outbound"] and item["mine"]["action"] in GOES_OUT and item["collides"] != "yes" and (
            "yes" in (item["actual"][name] for name in ("recorded", "attempted", "delivered"))):
        notes.append("a message to this person is given at the time, while no collision is given")
    if item["outbound"] and (item["received_at"] or item["customer_words"]):
        notes.append("a message in is given on an outbound turn")
    return notes


def contradictions(item):
    """Facts that look inconsistent as written. Shown beside the turn; the manager decides what is right."""
    facts, notes = item["actual"], []
    if facts["delivered"] == "yes" and facts["attempted"] == "no":
        notes.append("delivered is yes while attempted is no")
    if facts["delivered"] == "yes" and facts["held"] == "yes":
        notes.append("held and delivered are both yes")
    if facts["delivered"] == "yes" and facts["recorded"] == "no":
        notes.append("delivered is yes while no reply is recorded")
    if facts["words"] and facts["recorded"] == "no":
        notes.append("actual words are given while recorded is no")
    if item["received_at"] and facts["at"] and span(facts["at"])[1] < span(item["received_at"])[0]:
        notes.append("the actual reply is dated before the customer's message")
    if item["mine"]["action"] == "unknown":
        if item["mine"]["words"] or item["mine"]["to"] or item["mine"]["drafted_at"]:
            notes.append("words, a recipient or a draft time are given while the action is unknown; they are no draft")
        if item["same"] != "unknown":
            notes.append(f"the pair is judged {item['same']} while the action is unknown")
    if item["mine"]["action"] == "nothing" and (item["mine"]["words"] or item["mine"]["to"]):
        notes.append("words or a recipient are given while it would have done nothing; they are no draft")
    return notes
