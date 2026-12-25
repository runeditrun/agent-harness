"""The manager's own drafts alone, as plain-text answers the owner can read in their Business: each one request.reply's
16,000 UTF-16 units at most, with the names, addresses and words of customers and prospects left out."""
import re

LIMIT = 16000  # request.reply state done or declined: the Business refuses more
DRAFTED = {"reply": "Would have replied", "send": "Would have sent", "do": "Would have done",
           "pass": "Would have passed to you", "hold": "Held"}
CUSTOMER, ADDRESS, QUOTED = "[customer]", "[address]", "[customer's words]"
MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# The Business refuses an answer where a link is followed, anywhere after it once spaces are taken out, by ? or #:
# a link is shown with its :// as [://], every word of it kept.
LINK = re.compile(r"(?i)\b(https?)://")
# "Hi Dana," "Dear Mr Lee:" at the start of a line: the name greeted.
GREETING = re.compile(r"(?im)^([ \t]*(?:hi|hello|hey|dear|good (?:morning|afternoon|evening))[ \t]+)"
                      r"([^\s,!:;.]+(?:[ \t]+[^\s,!:;.]+){0,2})(?=[ \t]*[,!:;.\n]|[ \t]*$)")
NOT_A_NAME = {"there", "all", "everyone", "team", "folks", "friends", "again", "[customer]"}
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def units(text):
    return len(text.encode("utf-16-le")) // 2


def plain(text):
    """Line breaks as \\n alone and no other control character, which the Business refuses."""
    return CONTROL.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n"))


def private(turns, keep_local):
    """Exact texts of customers and prospects to leave out: keep_local, each turn's sender and recipient, and each
    capitalised word of a sender's name, or of a recipient's where it is a person with an address ("Dana Lee <d@x>")
    rather than a list ("the winter list"). A word taken from a name is matched in its own case, so a sender named Will
    or May leaves "will" and "may" in the drafts; a whole text is matched in any case."""
    found = {(t, re.I) for t in keep_local if len(t) > 1}
    for item in turns:
        to = item["mine"]["to"]
        for value, person in ((item["from"], True), (to, bool(to and MAIL.search(to)))):
            if not value or len(value) < 2:
                continue
            found.add((value, re.I))
            if person:
                found.update((w, 0) for w in re.findall(r"[^\W\d_][\w'’-]+", MAIL.sub(" ", value)) if w[0].isupper())
    return sorted(found, key=lambda name: (-len(name[0]), name))


def quoted(item):
    """The customer's own sentences a draft could quote: long enough to be theirs, not a stock phrase."""
    said = item["customer_words"] or ""
    return sorted({s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", said) if len(s.strip()) >= 20},
                  key=len, reverse=True)


def scrub(text, item, names, tally):
    """The text with customers' words, names and addresses replaced, and each link's :// written [://]."""
    for sentence in quoted(item):
        text, n = re.subn(re.escape(sentence), QUOTED, text, flags=re.I)
        tally["customer's words"] += n
    text, n = MAIL.subn(ADDRESS, text)
    tally["addresses"] += n
    for name, case in names:
        text, n = re.subn(r"(?<!\w)" + re.escape(MAIL.sub(ADDRESS, name)) + r"(?!\w)", CUSTOMER, text, flags=case)
        tally["names and senders"] += n

    def greet(match):
        if match[2].lower() in NOT_A_NAME or match[2].startswith(("[", "{")):
            return match[0]
        tally["names greeted"] += 1
        return match[1] + CUSTOMER
    text = GREETING.sub(greet, text)
    text = re.sub(r"\[customer\](?:[ \t]+\[customer\])+", CUSTOMER, text)
    text, n = LINK.subn(r"\1[://]", text)
    tally["links"] += n
    return plain(text)


def heading(number, total, item):
    mine, kind = item["mine"], item["outbound"]
    to = (f"to a list of {kind}s of unknown size" if not mine["people"] else f"to {mine['people']} {kind}s"
          if mine["people"] > 1 else f"to a {kind}") if kind else \
        "answering a message that came in" if mine["action"] == "reply" else "about a message that came in"
    when = (mine["would_send_at"] if kind else item["received_at"]) or ""
    return " · ".join(p for p in (f"{number} of {total}", DRAFTED[mine["action"]], to, when[:10]) if p)


def cut(text, room):
    """The longest start of text within room units, ended at a paragraph, a line or a space where one is near."""
    if units(text) <= room:
        return text, ""
    end, used = 0, 0
    while end < len(text) and used + units(text[end]) <= room:
        used += units(text[end])
        end += 1
    for mark in ("\n\n", "\n", " "):
        at = text.rfind(mark, 0, end)
        if at > end // 2:
            return text[:at].rstrip(), text[at:].lstrip()
    return text[:end], text[end:]


def blocks(turns, names, room):
    """Each draft as one or more blocks that each fit an answer on their own."""
    drafted = [t for t in turns if t["mine"]["action"] in DRAFTED and t["mine"]["words"]]
    tally = {"customer's words": 0, "names and senders": 0, "addresses": 0, "names greeted": 0, "links": 0}
    out = []
    for number, item in enumerate(drafted, 1):
        head = heading(number, len(drafted), item)
        why = scrub(item["mine"]["why"], item, names, tally) if item["mine"]["why"] else None
        rest = scrub(item["mine"]["words"], item, names, tally)
        first = True
        while rest:
            top = head if first else f"{number} of {len(drafted)} (continued)"
            if first and why:
                top += f"\nWhy: {why}"
            piece, rest = cut(rest, room - units(top) - 2)
            out.append(f"{top}\n\n{piece}")
            first = False
    return out, len(drafted), tally


def parts(head, turns):
    """The answers, in order: part 1 says what they are; each but the last asks for the next."""
    names = private(turns, head["keep_local"])
    window = "–".join(w for w in (head["window_from"], head["window_to"]) if w)
    about = (f"The words of my own drafts{' at ' + head['company'] if head['company'] else ''}"
             f"{', from the comparison of ' + window if window else ''}. Nothing here was sent. Customers' and "
             f"prospects' names, addresses and words stay in the company's folder, shown as {CUSTOMER}, {ADDRESS} or "
             f"{QUOTED}; a link's :// is written [://].")
    top = "Part {i} of {n}."
    more = "Send me a new request, such as \"next drafts\", for part {j}."
    wide = dict(i=999999, n=999999, j=999999)
    room = LIMIT - units(about) - units(top.format(**wide)) - units(more.format(**wide)) - 6
    pieces, total, tally = blocks(turns, names, room)
    grouped = []
    for piece in pieces:
        budget = LIMIT - units(top.format(**wide)) - units(more.format(**wide)) - 6 - (0 if grouped else units(about))
        if grouped and units("\n\n".join(grouped[-1] + [piece])) <= budget:
            grouped[-1].append(piece)
        else:
            grouped.append([piece])
    n = len(grouped)
    answers = []
    for i, group in enumerate(grouped, 1):
        lines = [top.format(i=i, n=n) + (" " + about if i == 1 else ""), *group]
        if i < n:
            lines.append(more.format(j=i + 1))
        answers.append("\n\n".join(lines))
    return answers, total, tally
