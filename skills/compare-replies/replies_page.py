"""The one HTML page: the owner's question answered in the first screen, then each case beside what happened. No script and no
outside resource; every word from the evidence is escaped."""
import html

from replies_answer import GROUPS, about_lines, ask_line, collision_lines, goes_out, group
from replies_evidence import conversation
from replies_render import (COLLISION, NO_SCRIPTS, ORDER, PER_TURN, PREMISE, SCOPE, SEPARATE, TITLE, by_judgment,
                            case_name, collision_line, headings, mine_line, source_line, tally_lines, turn_meta,
                            what_happened, when_text, window_line)

STYLE = """
:root{--line:#dcdce1;--soft:#5b5b62;--out:#1c6e42;--kept:#8a5200;--unknown:#6a3fa0;--none:#5b5b62;--bad:#a1260d}
*{box-sizing:border-box}
body{font:16px/1.45 -apple-system,system-ui,sans-serif;margin:0 auto;max-width:68rem;padding:1.25rem 1rem 4rem;
color:#1d1d1f;background:#fff;overflow-wrap:anywhere}
h1{font-size:1.6rem;line-height:1.2;margin:0}h2{font-size:1.25rem;margin:2.5rem 0 .5rem}
h3{font-size:.85rem;font-weight:500;color:var(--soft);margin:1.75rem 0 .4rem}
p{margin:.3rem 0}a{color:inherit}.small{font-size:.85rem;color:var(--soft)}
.answer{border-top:1px solid var(--line);margin-top:.8rem}
.answer details{border-bottom:1px solid var(--line)}
summary{padding:.45rem 0;cursor:pointer}summary b{font-size:1.1rem}summary span{margin-left:.4rem;font-size:.92rem;color:var(--soft)}
.answer li summary{padding:.15rem 0}.answer li details{border:0}
.answer ul,.ask ul{margin:0;padding:0 0 .6rem 1.1rem}.answer li,.ask li{margin:.25rem 0;font-size:.92rem}
.out b.tone{color:var(--out)}.kept b.tone{color:var(--kept)}.unknown b.tone{color:var(--unknown)}
.none b.tone{color:var(--none)}.collide b.tone,.check{color:var(--bad)}
.ask{background:#fff6dd;border-radius:.5rem;padding:.7rem .9rem;margin:.9rem 0}.ask p,.ask li{font-size:.95rem}
.ask ul{padding-bottom:0}
.case{border:1px solid var(--line);border-left-width:4px;border-radius:.4rem;margin:.5rem 0;padding:.7rem .9rem;scroll-margin-top:.5rem}
.case.out{border-left-color:var(--out)}.case.kept{border-left-color:var(--kept)}
.case.unknown{border-left-color:var(--unknown)}.case:target{box-shadow:0 0 0 2px #1d1d1f}
.sides{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1.25rem;margin:.5rem 0}
.sides.two{grid-template-columns:repeat(2,minmax(0,1fr))}
.sides h4{margin:0 0 .3rem;font-size:.8rem;font-weight:600;color:var(--soft)}
@media(max-width:44rem){.sides,.sides.two{grid-template-columns:minmax(0,1fr);gap:.9rem}}
"""


def e(value):
    return html.escape(value or "", quote=True)


def para(value):
    return "".join(f"<p>{e(line)}</p>" for line in (value or "").splitlines() if line.strip())


def item(n, t, why=None):
    return (f'<li><a href="#case-{n}">Case {n}</a> · {case_name(t, e)}'
            + (f'<br><span class="small">{e(why)}</span>' if why else "") + "</li>")


def row(tone, title, detail, items, opened=False):
    """A line of the answer that opens to the cases behind it."""
    head = f'<b class="tone">{e(title)}</b>' + (f"<span>{e(detail)}</span>" if detail else "")
    return (f'<details class="{tone}"{" open" if opened else ""}><summary>{head}</summary>'
            f'<ul>{"".join(items) or "<li>None.</li>"}</ul></details>')


def answer(head, turns, numbers):
    cases = list(enumerate(turns, 1))
    rows = [row(key, *lines(numbers), [item(n, t, None if key == "out" else t["mine"]["why"])
                                       for n, t in cases if group(t) == key]) for key, lines in GROUPS]
    rows.insert(3, collisions(head, [(n, t) for n, t in cases if goes_out(t)], numbers))
    asks = [line for line in (ask_line(head, turns, numbers), *head["needs_from_owner"]) if line]
    ask = ('<div class="ask"><b>Needed from you</b><ul>' + "".join(f"<li>{e(a)}</li>" for a in asks) + "</ul></div>"
           if asks else "")
    # What needs no message comes last: it changes nothing for the owner.
    return f'<div class="answer">{"".join(rows[:4])}</div>{ask}<div class="answer">{rows[4]}</div>'


def collisions(head, going, numbers):
    """Where a send would have collided is shown at once while it is a few; what is not known opens under it."""
    title, detail = collision_lines(numbers)
    read = f"Read of your scripts: {head['scripts_read']}" if head["scripts_read"] else NO_SCRIPTS
    hit = [f'<li><a href="#case-{n}">Case {n}</a> · {e(t["collides_why"]) or case_name(t, e)}</li>'
           for n, t in going if t["collides"] == "yes"]
    unknown = [item(n, t, t["collides_why"]) for n, t in going if t["collides"] == "unknown"]
    if hit and unknown:
        unknown = [f'<li><details><summary>{len(unknown)} not known</summary><ul>{"".join(unknown)}</ul></details></li>']
    return row("collide" if hit else "unknown" if unknown else "none", title, f"{detail} {read}".strip(), hit + unknown,
               opened=0 < len(hit) <= 4)


def case(n, t):
    mine, actual = t["mine"], t["actual"]
    sides = []
    if not t["outbound"] or t["customer_words"]:
        sides.append(f'<div><h4>They wrote</h4>{para(t["customer_words"]) or "<p>(words not given)</p>"}</div>')
    sides.append(f"<div><h4>With sending on</h4><p><b>{mine_line(t, e)}</b></p>{para(mine['words'])}"
                 + (f'<p class="small">Why: {e(mine["why"])}</p>' if mine["why"] else "") + "</div>")
    source = source_line(actual, e)
    # The first fact leads; the other three and who sent it stay beside it, smaller.
    first, _, others = what_happened(t).rstrip(".").partition("; ")
    rest = [f'<p class="small">{line}</p>' for line in (e(others[:1].upper() + others[1:]), source) if line]
    sides.append(f"<div><h4>What happened</h4><p><b>{e(first)}</b></p>{para(actual['words'])}{''.join(rest)}</div>")
    clash, order = collision_line(t, e), "" if t["order_known"] else f"<br>{ORDER}"
    foot = [f'<p class="{"check" if t["collides"] == "yes" else "small"}">{clash}</p>'] if clash else []
    foot += [f'<p class="small">{line}</p>' for line in by_judgment(t, e)]
    foot += [f'<p class="check">Check: {e(note)}.</p>' for note in t["checks"]]
    return (f'<article class="case {group(t)}" id="case-{n}"><p class="small"><b>Case {n}</b> · {turn_meta(t, e)}{order}</p>'
            f'<div class="sides{" two" if len(sides) == 2 else ""}">{"".join(sides)}</div>{"".join(foot)}</article>')


def page(head, turns, numbers):
    cases, named, current = [], headings(turns, e), None
    for n, t in enumerate(turns, 1):
        if conversation(t) != current:
            current = conversation(t)
            cases.append(f"<h3>{named[current]}</h3>")
        cases.append(case(n, t))
    company = f"{e(head['company'])} · " if head["company"] else ""
    read = (f"<h2>What was read, and what could not be read</h2>{para(head['read_note'])}" if head["read_note"] else "")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{TITLE} · {e(window_line(head))}</title>
<style>{STYLE}</style></head><body>
<h1>{TITLE}</h1>
<p class="small">{company}{e(window_line(head))} · made {e(when_text(numbers['generated_at'][:16] + "Z"))}</p>
{answer(head, turns, numbers)}
{"".join(f"<p class='small'>{e(line)}</p>" for line in about_lines(numbers))}
<h2>Each case, beside what happened</h2>
{"".join(cases)}
{read}
<h2>How this was counted</h2>
<div class="small"><p>{e(PREMISE)}</p>{"".join(f"<p>{e(line)}</p>" for line in tally_lines(numbers))}
<p>{e(PER_TURN)}</p><p>{e(COLLISION)}</p><p>{e(SEPARATE)}</p><p>{e(SCOPE)}</p></div>
</body></html>
"""
