"""One short page the owner can read on a phone. A single file, no network, nothing to run."""
from html import escape as h

from words import answer, blocks, cash, gain, number_rows

OPEN = ('What decides it', 'When we look')       # the rest of the working is folded away

STYLE = '''
:root{color-scheme:light dark;--bg:#fff;--ink:#191919;--soft:#666;--line:#ddd;--bar:#257de0}
@media (prefers-color-scheme:dark){:root{--bg:#191919;--ink:#efefef;--soft:#9c9c9c;--line:#3a3a3a;--bar:#338ced}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:40rem;padding:1.25rem 1rem 3rem;background:var(--bg);color:var(--ink);
font:1.0625rem/1.5 system-ui,sans-serif;overflow-wrap:break-word}
h1{font-size:1.5rem;line-height:1.25;margin:0 0 .75rem}h2{font-size:1.125rem;margin:1.75rem 0 .4rem}
p{margin:.4rem 0}.first{font-size:1.1875rem}.soft{color:var(--soft);font-size:.9375rem}
.way{margin:.9rem 0}.way b{display:block}.way svg{display:block;width:100%;height:18px;margin:.2rem 0}
summary{font-size:1.125rem;font-weight:700;margin-top:1rem;padding:.5rem 0;cursor:pointer}ul{margin:.4rem 0;padding-left:1.2rem}
blockquote{margin:.6rem 0;padding:0 0 0 .9rem;border-left:3px solid var(--line)}
dt{font-weight:600;margin-top:.7rem}dd{margin:0}
'''


def bars(model, r):
    """Each way against doing nothing: a bar from low to high, a dot at the middle, a line at no difference."""
    rows = [(w, x) for w, x in r['ways'].items() if 'more' in x]
    lo, hi = min(0, *(x['more'][0] for _, x in rows)), max(0, *(x['more'][2] for _, x in rows))
    at = lambda v: 2 + 96 * (v - lo) / ((hi - lo) or 1)
    out = []
    for w, x in rows:
        a, m, b = x['more']
        none = max(abs(a), abs(b)) < 0.5
        words = 'No difference in 8 plays of 10' if none else f'{gain(model, a)} to {gain(model, b)}, middle {gain(model, m)}'
        out.append(
            f'<div class="way"><b>{h(w)}</b><svg role="img" aria-label="{h(words)}"><title>{h(words)}</title>'
            f'<line x1="{at(0):.1f}%" x2="{at(0):.1f}%" y1="0" y2="18" stroke="var(--soft)"/>'
            f'<line x1="{at(a):.1f}%" x2="{at(b):.1f}%" y1="9" y2="9" stroke="var(--bar)" stroke-width="4" '
            f'stroke-linecap="round"/><circle cx="{at(m):.1f}%" cy="9" r="5.5" fill="var(--bar)" stroke="var(--bg)" '
            f'stroke-width="2"/></svg><span>{h(words)}. Better in {round(x["ahead"] * 100)} of 100 plays.</span><br>'
            f'<span class="soft">Brings {cash(model, x["brings"][1])}, costs {cash(model, x["costs"][1])} (middle).</span></div>')
    n = r['ways'][model.nothing]
    out.append(f'<p class="soft">The upright line is “{h(model.nothing)}”: brings {cash(model, n["brings"][1])}, costs '
               f'{cash(model, n["costs"][1])} (middle).</p>')
    return f'<h2>More than doing nothing, over {model.weeks} weeks</h2>' + ''.join(out)


def advice_html(text):
    """ADVICE as the manager wrote it: paragraphs, "# " a heading, "- " a list, "> " words to send. The first one stands large."""
    out = []
    for part in (p.strip() for p in text.split('\n\n')):
        if not part:
            continue
        if part.startswith('# '):
            head, _, part = part[2:].partition('\n')
            out.append(f'<h2>{h(head)}</h2>')
            if not part.strip():
                continue
        lines = part.split('\n')
        if lines[0].startswith('- '):
            items = []
            for line in lines:
                if line.startswith('- ') or not items:
                    items.append(line[2:] if line.startswith('- ') else line)
                else:
                    items[-1] += ' ' + line.strip()
            out.append('<ul>' + ''.join(f'<li>{h(i)}</li>' for i in items) + '</ul>')
        elif lines[0].startswith('>'):
            out.append('<blockquote>' + ''.join(f'<p>{h(x.lstrip("> "))}</p>' for x in lines if x.strip('> ')) + '</blockquote>')
        else:
            out.append(f'<p{" class=first" if not out else ""}>{h(" ".join(lines))}</p>')
    return out


def page(model, r, past, state, came=()):
    says = answer(model, r)
    advice = advice_html(model.advice)
    if advice:
        advice.append('<h2>What the numbers say</h2>')
    body = [f'<h1>{h(model.decision)}</h1>', *advice, *(f'<p>{h(s)}</p>' for s in says)]
    if came:
        body.append('<h2>What came</h2>' + ''.join(f'<p>{h(s)}</p>' for s in came))
    body.append(bars(model, r))
    parts = [(head, ''.join(f'<p>{h(s)}</p>' for s in lines)) for head, lines in blocks(model, r, past)]
    body += [f'<h2>{h(head)}</h2>{lines}' for head, lines in parts if head in OPEN]
    body += [f'<details><summary>{h(head)}</summary>{lines}</details>' for head, lines in parts if head not in OPEN]
    body.append('<details><summary>The numbers it stands on</summary><dl>' + ''.join(
        f'<dt>{h(name)}: {h(size)}</dt><dd>{h(kind[0].upper() + kind[1:])}. <span class="soft">{h(source)}</span></dd>'
        for name, kind, size, source in number_rows(model)) + '</dl></details>')
    body.append(f'<p class="soft">{h(state)} Played, not proved: it is only as good as the numbers above.</p>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>{h(model.decision)}</title><style>{STYLE}</style><body>' + '\n'.join(body) + '</body></html>\n')
