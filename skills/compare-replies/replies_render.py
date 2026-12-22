"""The words and counts of a checked comparison, and its Markdown; replies_page.py makes the HTML from the same lines.

Every word that came from the evidence file is shown literally: in the HTML escaped, in the Markdown inside a code span
or fenced block, where no renderer makes a link, image or tag of it.
"""
from collections import Counter
import re
import unicodedata

from replies_answer import GROUPS, TO, about_lines, answer_counts, ask_line, collision_lines, day_text, days_text, \
    goes_out
from replies_evidence import conversation, date_only

TITLE = "If sending had been on"
ACTION_WORDS = {"reply": "replied", "send": "sent", "do": "done this", "pass": "passed this to you",
                "hold": "held this unsent", "nothing": "done nothing"}
SAME_WORDS = {"same": "the same", "partly": "partly the same", "different": "different", "unknown": "not judged"}
FACTS = ("recorded", "attempted", "held", "delivered")
# One clause per fact and value, each saying only that fact, so every combination reads as given.
CLAUSES = {
    "recorded": {"yes": "a reply is recorded", "no": "no reply is recorded",
                 "unknown": "whether a reply is recorded is not known"},
    "attempted": {"yes": "a send was attempted", "no": "no send was attempted",
                  "unknown": "whether a send was attempted is not known"},
    "held": {"yes": "it was held back", "no": "it was not held back", "unknown": "whether it was held back is not known"},
    "delivered": {"yes": "it was delivered", "no": "it was not delivered", "unknown": "delivery is not known"},
}
# On an outbound turn the facts are about what this person was sent at the time, by a script or by hand.
OUTBOUND_RECORDED = {"yes": "a message to them is recorded", "no": "no message to them is recorded",
                     "unknown": "whether a message to them is recorded is not known"}
COLLIDES = {"yes": "Would have collided with something already sent", "no": "No collision found with anything already sent",
            "unknown": "Not known whether it would have collided with something already sent"}
UNKNOWN = "unknown"
SCOPE = ("This command sent nothing: it read only the manager's evidence file and wrote this page. What was sent at the "
         "time is only what each turn's facts say.")
SEPARATE = ("Recorded, attempted, held and delivered are separate facts: a recorded reply is not a delivered one. Recorded "
            "is about the reply in the support tool's record, or an outbound message in its sender's; attempted, held "
            "and delivered are about the mail copy to that person. A provider's acceptance is an attempt, not a delivery, and reading it later in a "
            "portal is neither.")
PREMISE = ("'Would have' is what the manager judges it would have done with sending switched on; it passes or holds a "
           "turn only where it would even then.")
COLLISION = ("A collision is another message to the same person that this one would have repeated or crossed, sent by your "
             "scripts or by hand, as the manager judges it. With nothing read to tell, it is not known.")
PER_TURN = ("Every total is per turn: one staff answer, send or recipient shared by two turns counts once on each, "
            "so no total is a count of distinct answers, sends or recipients.")
SEEN = {"yes": "The actual answer was seen before drafting, so this draft is not independent of it.",
        "no": "Drafted before seeing the actual answer.",
        "unknown": "Whether the actual answer was seen before drafting is not known."}
# A turn the manager could not judge has no draft, so nothing is said of a draft's independence.
SEEN_UNJUDGED = {"yes": "The actual answer was seen before this turn was found not judgeable.",
                 "no": "Found not judgeable before seeing the actual answer.",
                 "unknown": "Whether the actual answer was seen first is not known."}
# A decision with no draft words (a do, hold or nothing without them) has no draft: nothing is said of one.
SEEN_DECIDED = {"yes": "The actual answer was seen before deciding; no draft words are given.",
                "no": "Decided before seeing the actual answer; no draft words are given.",
                "unknown": "Whether the actual answer was seen before deciding is not known; no draft words are given."}
NO_SCRIPTS = "The manager names nothing it read of what your scripts sent."
ORDER = "Order against the other turns in this conversation is not known from the dates given."


def drafted(t):
    """A draft is the words given with a decided reply, send, do or hold; words on a nothing are not one."""
    return t["mine"]["action"] not in ("unknown", "nothing") and bool(t["mine"]["words"])


def counts(head, turns, generated_at):
    """Numbers only: no customer or company words, names, addresses, thread or message references. A turn it could
    not judge has no draft and no judged pair: it counts in `turns` and `mine` and apart in `could_not_judge`, never in
    `seen_answer_first` or `same`, whatever its evidence says. A decided turn with no draft words keeps its seen-first
    and judgment as given, and is also counted apart in `decided_without_draft`, so no total calls it a draft."""
    tally = lambda key, these=turns: dict(Counter(key(t) for t in these))
    decided = [t for t in turns if t["mine"]["action"] != "unknown"]
    unjudged = [t for t in turns if t["mine"]["action"] == "unknown"]
    undrafted = [t for t in decided if not drafted(t)]
    numbers = {
        "generated_at": generated_at,
        "window_from": head["window_from"], "window_to": head["window_to"],
        "turns": len(turns), "conversations": len({conversation(t) for t in turns}),
        "kind": tally(lambda t: t["kind"]),
        "seen_answer_first": tally(lambda t: t["seen_answer_first"], decided),
        "mine": tally(lambda t: t["mine"]["action"]),
        "actual": {name: tally(lambda t, n=name: t["actual"][n]) for name in FACTS},
        "same": tally(lambda t: t["same"], decided),
        "would_go_out": answer_counts(turns),
        "do_with_words": sum(1 for t in turns if t["mine"]["action"] == "do" and drafted(t)),
        "outbound_turns": dict(Counter(t["outbound"] for t in turns if t["outbound"])),
        "undated_turns": sum(1 for t in turns if not t["at"]),
        "date_only_turns": sum(1 for t in turns if date_only(t["at"])),
        "turns_order_not_known": sum(1 for t in turns if not t["order_known"]),
        "turns_with_checks": sum(1 for t in turns if t["checks"]),
        "sent_by_this_command": 0,
    }
    if undrafted:
        numbers["decided_without_draft"] = {"turns": len(undrafted),
                                            "seen_answer_first": tally(lambda t: t["seen_answer_first"], undrafted)}
    if unjudged:
        numbers["could_not_judge"] = {"seen_answer_first": tally(lambda t: t["seen_answer_first"], unjudged),
                                      "judgment_given": sum(1 for t in unjudged if t["same"] != "unknown")}
    return numbers


def answer_lines(head, turns, numbers):
    """The answer to the owner's question as plain lines of numbers and dates."""
    shown = [lines(numbers) for _, lines in GROUPS] + [collision_lines(numbers)]
    ask = ask_line(head, turns, numbers)
    return [f"{title}. {detail}".strip() for title, detail in shown] + ([f"Needed from you: {ask}"] if ask else [])


def tally_lines(numbers):
    """The totals, each line saying what it counts; every one is per turn."""
    kind, mine = numbers["kind"], numbers["mine"]

    def fact(name, label):
        n = numbers["actual"][name]
        return f"{label} on {n.get('yes', 0)} (no {n.get('no', 0)}, not known {n.get('unknown', 0)})"

    return [f"{numbers['turns']} turns in {numbers['conversations']} conversations: "
            f"{kind.get('real', 0)} real, {kind.get('test', 0)} test, {kind.get('unknown', 0)} not known.",
            f"With sending switched on, the manager would have, per turn: replied {mine.get('reply', 0)}, "
            f"sent {mine.get('send', 0)}, taken another action {mine.get('do', 0)}, passed to you {mine.get('pass', 0)}, held {mine.get('hold', 0)}, "
            f"done nothing {mine.get('nothing', 0)}"
            + (f"; could not judge from the history available {mine['unknown']}." if mine.get("unknown") else "."),
            "What happened, per turn: " + "; ".join(
                fact(name, label) for name, label in (("recorded", "a reply or message recorded"), ("attempted", "a send attempted"),
                                                      ("held", "held back"), ("delivered", "delivered"))) + ".",
            judged_line(numbers)]


def judged_line(numbers):
    """The judgments and drafts seen first, of the turns it decided; a turn it could not judge is said apart, and any
    judgment given on one is never counted."""
    same, seen = numbers["same"], numbers["seen_answer_first"].get("yes", 0)
    bare = numbers.get("decided_without_draft")
    seen_bare = bare["seen_answer_first"].get("yes", 0) if bare else 0
    line = (f"the same {same.get('same', 0)}, partly {same.get('partly', 0)}, different {same.get('different', 0)}, "
            f"not judged {same.get('unknown', 0)}; the actual answer seen before drafting on {seen - seen_bare}"
            + (f", and before deciding on {seen_bare} of the {bare['turns']} decisions with no draft words."
               if bare else "."))
    if "could_not_judge" not in numbers:
        return "Judged " + line
    u, unjudged = numbers["could_not_judge"], numbers["mine"]["unknown"]
    given = (f"; a judgment of the pair is given on {u['judgment_given']} and not counted (a Check line on each)"
             if u["judgment_given"] else "")
    return (f"Of the {numbers['turns'] - unjudged} turns it decided, judged {line} Of the {unjudged} it could not judge, "
            f"none is a draft or a judged pair; the actual answer seen first on "
            f"{u['seen_answer_first'].get('yes', 0)}{given}.")


def what_happened(t):
    actual, outbound = t["actual"], t["outbound"]
    if all(actual[name] == UNKNOWN for name in FACTS):
        return ("Not known whether anything was sent to them." if outbound else
                "Not known whether anyone replied, sent, held or delivered anything.")
    text = "; ".join((OUTBOUND_RECORDED if outbound and name == "recorded" else CLAUSES[name])[actual[name]]
                     for name in FACTS) + "."
    return text[0].upper() + text[1:]


def when_text(value):
    if not value:
        return "date unknown"
    if date_only(value):
        return f"{day_text(value)} (date only)"
    clock = value[11:].replace("Z", " UTC")
    clock = re.sub(r"^([0-9]{2}:[0-9]{2}):00(?=[ +-]|$)", r"\1", clock)
    return f"{day_text(value)}, " + re.sub(r"(?<=[0-9])([+-][0-9:]+)$", r" (\1)", clock)


def window_line(head):
    low, high = head["window_from"], head["window_to"]
    return days_text(low, high) if low and high else (
        f"{day_text(low) if low else 'start not known'} to {day_text(high) if high else 'end not known'}")


def longest_run(text):
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    return longest


def md(value):
    """Source words on one line as a code span: shown literally by any Markdown renderer."""
    text = " ".join(str(value).split())
    ticks = "`" * (longest_run(text) + 1)
    return f"{ticks} {text} {ticks}"


def md_block(value):
    """Source words, line breaks kept, as a fenced block no line of theirs can close."""
    text = "\n".join(str(value).splitlines())
    fence = "`" * max(3, longest_run(text) + 1)
    return f"{fence}text\n{text}\n{fence}"


def mine_line(t, w):
    mine = t["mine"]
    if mine["action"] == "unknown":
        line = "Could not judge what it would have done from the history available"
    elif mine["action"] == "hold" and not mine["words"]:
        line = "Would have held this turn"
    else:
        line = f"Would have {ACTION_WORDS[mine['action']]}"
    if t["outbound"] and goes_out(t):
        one, more = TO[t["outbound"]]
        line += (f" to {more}, how many is not known" if not mine["people"] else
                 f" to {mine['people']} {more}" if mine["people"] > 1 else f" to a {one}")
    if mine["to"]:
        line += f" · to {w(mine['to'])}"
    if not (t["outbound"] and goes_out(t)) and mine["people"] != 1:
        line += f" · {mine['people']} people" if mine["people"] else " · how many people is not known"
    if mine["would_send_at"]:
        line += f" · at {when_text(mine['would_send_at'])}"
    if mine["drafted_at"]:
        line += " · drafted " if drafted(t) else " · a draft time is given "
        line += when_text(mine["drafted_at"])
    return line


def source_line(actual, w):
    """Who answered and when; the four facts are in the sentence above it."""
    return " · ".join(part for part in (f"by {w(actual['by'])}" if actual["by"] else "",
                                        when_text(actual["at"]) if actual["at"] else "",
                                        f"reply {w(actual['reply_id'])}" if actual["reply_id"] else "") if part)


def collision_line(t, w):
    """Said of a turn that would have gone out, or wherever the manager gives something about one."""
    if not goes_out(t) and t["collides"] == "unknown" and not t["collides_why"]:
        return ""
    said = COLLIDES[t["collides"]] if goes_out(t) or t["collides"] != "yes" else (
        "If sent, it would have collided with something already sent")
    return said + (f": {w(t['collides_why'])}" if t["collides_why"] else ".")


def by_judgment(t, w):
    """The judgment, with what bears on reading it: whether the answer was seen first, the note on what happened (a
    stopped copy and its cause, other copies, later access), the gaps and any Check line."""
    judged = ("Judged against what happened: " if t["mine"]["action"] != "unknown" or t["same"] == "unknown"
              else "Not counted, as it could not judge this turn; the judgment given: ")
    lines = [judged + SAME_WORDS[t["same"]] + (f" ({w(t['same_note'])})" if t["same_note"] else ""),
             (SEEN_UNJUDGED if t["mine"]["action"] == "unknown" else SEEN if drafted(t) else SEEN_DECIDED)[
                 t["seen_answer_first"]]]
    if t["outbound"]:  # no answer to an outbound message: these are said only where the manager gave them
        lines = ([lines[0]] if t["same"] != "unknown" or t["same_note"] else []) + (
            [lines[1].replace("actual answer", "outcome")] if t["seen_answer_first"] != "unknown" else [])
    if t["actual"]["note"]:
        lines.append(f"Note on what happened: {w(t['actual']['note'])}")
    if t["gaps"]:
        lines.append(f"Gaps: {w(t['gaps'])}")
    return lines


def headings(turns, w):
    """Each conversation's heading; the desk is named where two desks have the same thread label."""
    desks = Counter(thread for _, thread in {conversation(t) for t in turns})
    named = {}
    for t in turns:
        line = f"Conversation {w(t['thread'])}"
        if desks[t["thread"]] > 1:
            line += f" · desk {w(t['desk'])}" if t["desk"] else " · desk not named"
        named.setdefault(conversation(t), line)
    # Spacing collapses on the page and Unicode forms look alike: say so where two headings would read the same.
    alike = Counter(unicodedata.normalize("NFC", " ".join(line.split())) for line in named.values())
    return {key: line + (" · written differently from another desk that reads the same (spacing or Unicode form)"
                         if alike[unicodedata.normalize("NFC", " ".join(line.split()))] > 1 else "")
            for key, line in named.items()}


def turn_meta(t, w):
    meta = [f"Turn {w(t['turn'])}", "outbound" if t["outbound"] else when_text(t["received_at"]),
            ("real or test not known" if t["kind"] == "unknown" else t["kind"]) + (f" ({w(t['kind_why'])})" if t["kind_why"] else "")]
    if t["from"]:
        meta.append(f"from {w(t['from'])}")
    if t["desk"] and t["desk"] != t["source"]:
        meta.append(f"desk {w(t['desk'])}")
    if t["source"]:
        meta.append(f"read in {w(t['source'])}")
    return " · ".join(meta)


def case_name(t, w):
    """A turn in a list: who it is with, and enough of the words to know it by."""
    who = t["from"] or t["mine"]["to"] or (f"a {TO[t['outbound']][0]}" if t["outbound"] else "")
    said = " ".join((t["customer_words"] or (t["mine"]["words"] if t["outbound"] else "") or "").split())
    said = said if len(said) <= 90 else said[:89].rstrip() + "…"
    return ": ".join(part for part in (w(who) if who else "", w(said) if said else "") if part) or "(no words given)"


def markdown(head, turns, numbers):
    asks = [line for line in (ask_line(head, turns, numbers),) if line] + [md(n) for n in head["needs_from_owner"]]
    out = [f"# {TITLE}", "",
           (f"{md(head['company'])} · " if head["company"] else "") + f"{window_line(head)} · made "
           + when_text(numbers["generated_at"]), ""]
    for title, detail in [lines(numbers) for _, lines in GROUPS] + [collision_lines(numbers)]:
        out += [f"- **{title}.** {detail}".rstrip()]
    out += [f"  - Case {n}, {case_name(t, md)}" + (f". {md(t['collides_why'])}" if t["collides_why"] else "")
            for n, t in enumerate(turns, 1) if goes_out(t) and t["collides"] == "yes"]
    out += ["", f"Read of your scripts: {md(head['scripts_read'])}" if head["scripts_read"] else NO_SCRIPTS, ""]
    if asks:
        out += ["**Needed from you**", "", *(f"- {line}" for line in asks), ""]
    out += [*about_lines(numbers), ""]
    if head["read_note"]:
        out += ["What was read, and what could not be read:", "", md_block(head["read_note"]), ""]
    named, current = headings(turns, md), None
    for n, t in enumerate(turns, 1):
        if conversation(t) != current:
            current = conversation(t)
            out += [f"## {named[current]}", ""]
        out += [f"### Case {n} · {turn_meta(t, md)}", ""]
        if not t["order_known"]:
            out += [ORDER, ""]
        if not t["outbound"] or t["customer_words"]:
            out += ["**They wrote**", "", md_block(t["customer_words"]) if t["customer_words"] else "(words not given)", ""]
        out += [f"**{mine_line(t, md)}**", ""]
        if t["mine"]["words"]:
            out += [md_block(t["mine"]["words"]), ""]
        if t["mine"]["why"]:
            out += [f"Why: {md(t['mine']['why'])}", ""]
        out += [f"**What happened:** {what_happened(t)}", ""]
        for line in (source_line(t["actual"], md), md_block(t["actual"]["words"]) if t["actual"]["words"] else "",
                     collision_line(t, md), *by_judgment(t, md), *(f"Check: {note}." for note in t["checks"])):
            out += [line, ""] if line else []
    out += ["## How this was counted", "", PREMISE, "", *(f"- {line}" for line in tally_lines(numbers)), "",
            PER_TURN, COLLISION, SEPARATE, SCOPE]
    return "\n".join(out)
