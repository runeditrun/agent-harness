"""The answer in plain words. The terminal and the page say the same sentences."""
from datetime import date, timedelta

KINDS = dict(counted='counted here', exact='known', outside='from outside', guess='GUESSED')


def cash(model, v):
    return f"{'−' if v <= -0.5 else ''}{model.money} {abs(v):,.0f}"


def gain(model, v):
    return 'no difference' if abs(v) < 0.5 else f'{model.money} {abs(v):,.0f} ' + ('more' if v > 0 else 'less')


def figure(v, share=False):
    if share:
        return f'{v * 100:.2g}%' if v < 0.1 else f'{v * 100:.0f}%'
    return f'{v:,.0f}' if abs(v) >= 100 or v == int(v) else f'{v:.3g}'


def day(when):
    when = date.fromisoformat(when) if isinstance(when, str) else when
    return f'{when.day} {when:%B %Y}'


def look_day(model):
    return day(date.fromisoformat(model.start) + timedelta(weeks=model.look))


def span(edge):
    return f'{figure(round(edge[0]))} to {figure(round(edge[2]))}, middle {figure(round(edge[1]))}'


def answer(model, r):
    best, row = r['best'], r['ways'][r['best']]
    better, same = round(row['ahead'] * 100), round(row['same'] * 100)
    worse = 100 - better - same
    odds = f'better in {better} of 100 plays, worse in {worse}' + (f', the same in {same}' if same else '')
    much = f"{gain(model, row['more_mean'])} on average over {model.weeks} weeks"
    range_ = f"8 plays in 10 lie between {gain(model, row['more'][0])} and {gain(model, row['more'][2])}"
    if r['verdict'] == 'ahead':
        out = [f'“{best}” beats “{model.nothing}”: {odds}. {much}; {range_}.']
    elif r['verdict'] == 'behind':
        out = [f'“{model.nothing}” wins. Even the best way, “{best}”, is {odds}. {much}; {range_}.']
    else:
        lean = '' if row['ahead'] > 0.4 or row['more_mean'] > 0 else f', leaning to “{model.nothing}”'
        out = [f'Not told apart{lean}. “{best}” against “{model.nothing}”: {odds}. {much}; {range_}.']
    if 'second' in r:
        n = round(r['second']['ahead'] * 100)
        out.append(f"Between the ways, “{best}” is better than “{r['second']['way']}” in {n} of 100 plays"
                   + ('.' if n >= 90 else ': not told apart either.'))
    return out


def what_decides(model, r):
    if not r['decides']:
        return ['Every number is exact, so only luck moves the answer.']
    top = r['decides'][0]
    number = model.numbers[top['name']]
    called = f"“{top['name']}” ({number.source})"
    out = []
    if top['turns_at'] is not None:
        at, first, then = figure(top['turns_at'], number.share), f'“{model.nothing}”', f"“{r['best']}”"
        if not top['more_is_better']:
            first, then = then, first
        out.append(f'{called} decides it. Below about {at}, {first} is better; above it, {then} is.')
        if top['worth'] > 0:
            out.append(f"Knowing it before we choose is worth about {cash(model, top['worth'])}.")
    else:
        out.append(f"No single number turns the answer round. {called} moves it most: {gain(model, top['at_low'])} "
                   f"when it is low, {gain(model, top['at_high'])} when it is high.")
    return out


def count_first(model, r):
    out, guessed = [], [d for d in r['decides'][:3] if model.numbers[d['name']].kind != 'counted']
    for d in guessed:
        n = model.numbers[d['name']]
        how = f'Where it could be counted: {n.find}.' if n.find else 'If no record of ours holds it, only trying shows it.'
        need = ''
        if n.share and d['turns_at'] and abs(n.middle - d['turns_at']) > 0.001:
            people = 6.2 * n.middle * (1 - n.middle) / (n.middle - d['turns_at']) ** 2
            need = f' About {max(10, round(people, -1 if people < 1000 else -2)):,.0f} people would tell which side it is on.'
        out.append(f"“{d['name']}” is {KINDS[n.kind]}. {how}{need}")
    if not guessed:
        out.append('The numbers that matter most are already counted here. More weeks of the same counts sharpen them.')
    s, m = r['seen'], model.measure
    if s['weeks']:
        people = f" (about {s['people']:,} people meeting it)" if s['people'] else ''
        out.append(f"If “{s['way']}” works as our middle numbers say, the count of “{m}” shows it, 8 times in 10, after "
                   f"{s['weeks']} weeks with it{people} and {s['weeks']} without. Giving it to every second person for "
                   f"{2 * s['weeks']} weeks is the same number of people and the better proof.")
    else:
        best = f" At best it shows it {round(s['peak'] * 100)} times in 100, after {s['peak_weeks']} weeks." if s['peak'] else ''
        out.append(f"Even if “{s['way']}” works as our middle numbers say, we are too small to see it in the count of “{m}”: "
                   f"weeks with it beside as many without never show it surely, however long we look (up to {s['tried']} weeks).{best} "
                   f"Choose by cost, by how easily it is undone, and by what people say.")
    if s['weeks'] != model.look:
        out.append(f"At our look after {model.look} weeks the count alone would show it {round(s['at_look'] * 100)} times in 100.")
    return out


def when_we_look(model, r):
    rows = r['by_week']
    out = [f"We start on {day(model.start)} and count “{model.measure}” on {look_day(model)}, after {model.look} weeks."]
    for w in rows:
        out.append(f"“{w}”: we expect {span(rows[w][model.measure][model.look - 1])}.")
    out.append('Inside the range does not prove that our act did it. A count before and after moves for many reasons.')
    return out


def number_rows(model):
    rows = []
    for name, n in model.numbers.items():
        f = lambda v: figure(v, n.share)
        size = f(n.middle) if n.exact else f'{f(n.low)} to {f(n.high)}, middle {f(n.middle)}'
        rows.append((name, KINDS[n.kind] + (f' ({n.seen})' if n.seen else ''), size, n.source))
    return rows


def blocks(model, r, past):
    """[(heading, [sentences])] in the order the owner reads them."""
    out = [('What decides it', what_decides(model, r)), ('What to count or try first', count_first(model, r)),
           ('When we look', when_we_look(model, r))]
    unused = [k for k in model.numbers if k not in model.read]
    if unused:
        out.append(('Not used', [f"The model never reads: {', '.join(unused)}."]))
    if past:
        out.append(('How our past forecasts did', past))
    return out


def terminal(model, r, past):
    lines = [model.decision, '', *answer(model, r), '',
             f'Over {model.weeks} weeks (low / middle / high; 8 plays in 10 lie between low and high)']
    for w, row in r['ways'].items():
        tri = lambda k, say=cash: ' / '.join(say(model, v) for v in row[k])
        lines.append(f'  {w}: brings {tri("brings")}; costs {tri("costs")}')
        if 'more' in row:
            lines.append(f'      more than doing nothing: {tri("more", gain)}; better in {round(row["ahead"] * 100)} of 100')
    for head, says in blocks(model, r, past):
        lines += ['', head, *('  ' + s for s in says)]
    lines += ['', 'Numbers'] + [f'  {a}: {c} — {b}. {d}' for a, b, c, d in number_rows(model)]
    return '\n'.join(lines)
