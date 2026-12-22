"""The owner's question, answered first: had sending been on, what would have gone out, what would have come to them or
been held, what is not known, where a send would have collided with their own scripts, and what is needed from them.

Every line here is made of counts and dates alone, so the page, the Markdown and the terminal can all show it.
"""
from collections import Counter

from replies_evidence import GOES_OUT, OUTBOUND, sort_key

TO = {"prospect": ("prospect", "prospects"), "subscriber": ("subscriber", "subscribers"),
      "customer": ("customer", "customers")}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def day_text(value):
    return f"{int(value[8:10])} {MONTHS[int(value[5:7]) - 1]} {value[:4]}"


def days_text(low, high):
    if low[:10] == high[:10]:
        return day_text(low)
    first = day_text(low)
    shared = first.split()[0] if low[:7] == high[:7] else first[:-5] if low[:4] == high[:4] else first
    return f"{shared} to {day_text(high)}"


def many(n, one, more):
    return f"{n} {one if n == 1 else more}"


def goes_out(t):
    return t["mine"]["action"] in GOES_OUT


def group(t):
    """The one place in the answer each turn has."""
    action = t["mine"]["action"]
    return {"pass": "kept", "hold": "kept", "unknown": "unknown"}.get(action, "out" if goes_out(t) else "none")


def answer_counts(turns):
    """Numbers only, for counts.json and the lines below."""
    out = [t for t in turns if goes_out(t)]
    replies = [t for t in out if not t["outbound"] and t["mine"]["action"] == "reply"]
    collides = Counter(t["collides"] for t in out)
    return {"turns": len(out), "replies": len(replies),
            "outbound": {key: sum(1 for t in out if t["outbound"] == key) for key in OUTBOUND},
            "outbound_people": {key: sum(t["mine"]["people"] or 0 for t in out if t["outbound"] == key) for key in OUTBOUND},
            "outbound_size_not_known": {key: sum(1 for t in out if t["outbound"] == key and not t["mine"]["people"])
                                        for key in OUTBOUND},
            "other_sends": sum(1 for t in out if not t["outbound"] and t["mine"]["action"] == "send"),
            "collides": {key: collides[key] for key in ("yes", "no", "unknown")},
            "replies_answered_at_the_time": dict(Counter(t["actual"]["recorded"] for t in replies))}


def not_on_file(numbers):
    """Who the evidence says nothing about: none on file is not none that would have gone."""
    on_file = numbers["outbound_turns"]
    names = [TO[key][1] for key in ("prospect", "subscriber") if not on_file.get(key)]
    if sum(on_file.values()) == numbers["turns"]:
        names.insert(0, "people who wrote in")
    return " or ".join(names)


def out_lines(numbers):
    out, missing = numbers["would_go_out"], not_on_file(numbers)
    came_in = numbers["turns"] > sum(numbers["outbound_turns"].values())
    parts = [many(out["replies"], "reply", "replies")] if came_in else []
    for key in OUTBOUND:
        n, people = out["outbound"][key], out["outbound_people"][key]
        if numbers["outbound_turns"].get(key):
            unsized = out["outbound_size_not_known"][key]
            sized = n - unsized
            lists = f"{unsized} to {'a list' if unsized == 1 else 'lists'} of unknown size"
            # Two messages may be to the same people: their sizes add up to copies, never to people.
            parts.append(f"{n} to {TO[key][1] if n != 1 else f'a {TO[key][0]}'}" if people == n and not unsized else
                         f"1 message to {people} {TO[key][1]}" if n == 1 and not unsized else
                         f"{n} messages to {TO[key][1]} ({people} copies in all)" if not unsized else
                         f"1 message to a list of {TO[key][1]} of unknown size" if n == 1 else
                         f"{n} messages to {TO[key][1]} ("
                         + (f"{many(people, 'copy', 'copies')} from the {sized} of known size, " if sized else "")
                         + f"{lists})")
    if out["other_sends"]:
        parts.append(many(out["other_sends"], "other send", "other sends") + " about a message that came in")
    return (f"{out['turns']} would have gone out",
            ", ".join(parts) + (f". Not known: anything to {missing}, as none is on file" if missing else "") + ".")


def kept_lines(numbers):
    mine = numbers["mine"]
    passed, held = mine.get("pass", 0), mine.get("hold", 0)
    return f"{passed + held} passed to you or held", f"{passed} passed to you, {held} held unsent." if passed + held else ""


def unknown_lines(numbers):
    n = numbers["mine"].get("unknown", 0)
    return f"{n} the manager could not judge", "What it read does not settle these." if n else ""


def none_lines(numbers):
    mine = numbers["mine"]
    done = mine.get("do", 0)
    return (f"{mine.get('nothing', 0) + done} with no reply or send",
            f"{done} of them where it would have done something else"
            + (f", {numbers['do_with_words']} with words written for it." if numbers["do_with_words"] else ".") if done else "")


GROUPS = (("out", out_lines), ("kept", kept_lines), ("unknown", unknown_lines), ("none", none_lines))


def collision_lines(numbers):
    out = numbers["would_go_out"]
    total, yes, no, unknown = out["turns"], *(out["collides"][key] for key in ("yes", "no", "unknown"))
    if not total:
        return "No send to collide with anything", "Nothing on file would have gone out."
    of = f"of the {total}"
    any_of = f"any {of}" if total > 1 else "the one"
    if yes:
        title = f"{yes} {of} would have collided with something already sent" + (f"; {unknown} not known" if unknown else "")
    elif unknown == total:
        title = f"Collisions with messages already sent: not known for {any_of}"
    elif unknown:
        title = f"Collisions with messages already sent: not known for {unknown} {of}"
    else:
        title = (f"None {of} would" if total > 1 else "The one would not") + " have collided with anything already sent"
    # Nothing known is said as nothing known, never beside a zero.
    return title, f"{no} checked and clear." if no else ""


def ask_line(head, turns, numbers):
    """What only the owner can give to settle the collisions; None when nothing about them is open."""
    unknown, missing = numbers["would_go_out"]["collides"]["unknown"], not_on_file(numbers)
    outbound_missing = [TO[key][1] for key in ("prospect", "subscriber") if not numbers["outbound_turns"].get(key)]
    if not unknown and not outbound_missing:
        return None
    dates = sorted((t["at"] for t in turns if t["at"]), key=sort_key)
    low, high = head["window_from"] or (dates[0] if dates else None), head["window_to"] or (dates[-1] if dates else None)
    days = f", {days_text(low, high)}" if low and high else ""
    settles = ([f"whether {many(unknown, 'more send', 'more sends')} would have collided"] if unknown and
               unknown != numbers["would_go_out"]["turns"] else
               [f"whether {'it' if unknown == 1 else f'any of the {unknown}'} would have collided"] if unknown else [])
    settles += [f"what your scripts sent to {' and '.join(outbound_missing)}"] if outbound_missing else []
    return (("The rest of your scripts' send log" if head["scripts_read"] else "Your scripts' send log") + days
            + f": who got which message, and when. It shows {' and '.join(settles)}.")


def about_lines(numbers):
    """What to weigh the answer by: what the turns are, and how independent the drafts are of the real answers."""
    kind, out = numbers["kind"], numbers["would_go_out"]
    outbound = sum(numbers["outbound_turns"].values())
    line = (f"From {many(numbers['turns'], 'recent turn', 'recent turns')}: "
            f"{many(numbers['turns'] - outbound, 'message', 'messages')} in, {outbound} outbound.")
    if kind.get("test"):
        line += f" {many(kind['test'], 'is a test', 'are tests')}."
    if kind.get("unknown"):
        line += f" {kind['unknown']} not known to be real or a test."
    lines = [line]
    if out["replies"]:
        then = out["replies_answered_at_the_time"]
        parts = [f"{then[key]} {text}" for key, text in (("yes", "got an answer on record"), ("no", "got none"),
                                                         ("unknown", "not known")) if then.get(key)]
        lines.append(f"What happened to those {many(out['replies'], 'reply', 'replies')} at the time: {', '.join(parts)}.")
    return lines
