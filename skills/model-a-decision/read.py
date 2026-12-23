"""What the plays say: what each way brings, how often it beats doing nothing, which unknown decides it, what could be seen."""
from random import Random
from statistics import mean

from play import SEEN_PLAYS, SEEN_WEEKS

SURE = 0.90      # ahead in this share of the plays: told apart
PARTS = 8        # slices when asking what one number does to the answer


def edges(values):
    """Low, middle, high: one play in ten lies under low, one in ten over high."""
    v = sorted(values)
    n = len(v)
    return [v[min(n - 1, int(n * q))] for q in (0.1, 0.5, 0.9)]


def read(model, book, drawn):
    none, last = model.nothing, model.weeks - 1
    money = {w: [b[last] - c[last] for b, c in zip(k['brings'], k['costs'])] for w, k in book.items()}
    ways = {}
    for w, k in book.items():
        row = dict(brings=edges([x[last] for x in k['brings']]), costs=edges([x[last] for x in k['costs']]),
                   left=edges(money[w]), mean=mean(money[w]))
        if w != none:
            d = [a - b for a, b in zip(money[w], money[none])]
            row.update(more=edges(d), more_mean=mean(d), ahead=sum(x > 0.005 for x in d) / len(d),
                       same=sum(abs(x) <= 0.005 for x in d) / len(d))
            if all(book[w][m] == book[none][m] for m in k):
                raise_same(w)
        ways[w] = row
    best = max(model.ways, key=lambda w: ways[w]['mean'])
    counts = [m for m in book[none] if m not in ('brings', 'costs')]
    out = dict(ways=ways, best=best, verdict=verdict(ways[best]), decides=decides(model, money, drawn, best),
               by_week={w: {m: [edges([r[t] for r in book[w][m]]) for t in range(model.weeks)]
                            for m in ('brings', 'costs', *counts)} for w in book})
    others = [w for w in model.ways if w != best]
    if others:
        second = max(others, key=lambda w: ways[w]['mean'])
        d = [a - b for a, b in zip(money[best], money[second])]
        out['second'] = dict(way=second, ahead=sum(x > 0.005 for x in d) / len(d))
    out['seen'] = seen(model, best)
    return out


def raise_same(way):
    from known import Refused
    raise Refused(f'"{way}" came out exactly like doing nothing in every play: does week() test for that way by the '
                  f'very words in WAYS?')


def verdict(row):
    if row['ahead'] >= SURE:
        return 'ahead'
    return 'behind' if row['ahead'] + row['same'] <= 1 - SURE else 'not told apart'


def decides(model, money, drawn, best):
    """For each unknown: what knowing it would be worth, and where the answer turns."""
    ways, n = list(money), len(drawn)
    top, none = max(mean(money[w]) for w in ways), money[model.nothing]
    out = []

    def worth(order):
        size = n // PARTS
        cuts = [order[i * size:(i + 1) * size] for i in range(PARTS)]
        return mean(max(mean(money[w][i] for i in c) for w in ways) for c in cuts) - top, cuts

    shuffled = []
    for i in range(20):                              # what slicing by nothing at all would seem to be worth
        order = list(range(n))
        Random(f'shuffle {i}').shuffle(order)
        shuffled.append(worth(order)[0])
    by_chance = max(shuffled)
    for name in sorted(model.read):
        number = model.numbers[name]
        if number.exact:
            continue
        order = sorted(range(n), key=lambda i: drawn[i][name])
        value, cuts = worth(order)
        gap = [mean(money[best][i] - none[i] for i in c) for c in cuts]
        at = [mean(drawn[i][name] for i in c) for c in cuts]
        turn = None
        if gap[0] * gap[-1] < 0:
            signs = [i for i in range(PARTS - 1) if gap[i] * gap[i + 1] <= 0]
            i = signs[len(signs) // 2]
            turn = at[i] + (at[i + 1] - at[i]) * (gap[i] / (gap[i] - gap[i + 1]) if gap[i] != gap[i + 1] else 0.5)
        out.append(dict(name=name, worth=max(0.0, value - by_chance), turns_at=turn, more_is_better=gap[-1] > gap[0],
                        at_low=gap[0], at_high=gap[-1], swing=abs(gap[-1] - gap[0])))
    out.sort(key=lambda d: (-(d['worth'] if d['turns_at'] is not None else 0), d['turns_at'] is None, -d['swing']))
    return out


def seen(model, way):
    """If the way works as well as our middle numbers say, how many weeks with and without it until the count shows it?
    Plays the two on different luck, as two stretches of real weeks are."""
    m, weeks, mids = model.measure, SEEN_WEEKS, model.middles()
    try:
        model.run(way, weeks, 0, mids)
    except Exception:
        weeks = model.weeks                          # a model with a calendar in it may not run on
    a, b, c, people = [], [], [], []
    for i in range(SEEN_PLAYS):
        for series, w, into in (('with', way, a), ('without', model.nothing, b), ('again', model.nothing, c)):
            rows, total, line = model.run(w, weeks, i, mids, series), 0, []
            for r in rows:
                total += r[m]
                line.append(total)
            into.append(line)
            if w == way and 'people' in rows[0]:
                people.append([r['people'] for r in rows])

    def chance(t):
        up = mean(x[t] for x in a) >= mean(x[t] for x in b)
        luck = sorted((x[t] - y[t]) * (1 if up else -1) for x, y in zip(b, c))
        bar = luck[int(0.95 * len(luck))]
        return sum((x[t] - y[t]) * (1 if up else -1) > bar for x, y in zip(a, b)) / len(a)

    first = next((t for t in range(3, weeks) if chance(t) >= 0.8 and chance(min(weeks - 1, t + 2)) >= 0.8), None)
    peak = max(range(3, weeks), key=chance) if first is None and weeks > 4 else None
    met = None
    if people and first is not None:
        met = round(mean(sum(p[:first + 1]) for p in people))
    return dict(way=way, weeks=first + 1 if first is not None else None, tried=weeks, people=met,
                at_look=chance(model.look - 1), peak=chance(peak) if peak else None, peak_weeks=peak + 1 if peak else None, people_a_week=mean(mean(p) for p in people) if people else None)
