"""Saved forecasts and their scores: written once, read-only, beside the model they came from."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_hex

from known import Refused
from words import day, figure, span

WINDOWS = os.name == 'nt'


def stamp():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H%M%SZ')


def write_once(path, record):
    """Under its own name a record is whole or not there. Cut off, a save leaves at most an .unfinished file, which nothing reads."""
    record['seal'] = seal(record)
    part = path.with_name(f'{path.name}.{token_hex(8)}.unfinished')
    fd = os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444)     # if this is refused, a file there is not ours to remove
    ours = True
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(record, f, ensure_ascii=False, indent=1)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        (os.rename if WINDOWS else os.link)(part, path)     # refuses a name that is taken; a rename elsewhere would replace it
        ours = not WINDOWS                                  # once renamed, nothing of ours has the first name
    finally:
        if ours:
            if WINDOWS and part.exists():
                part.chmod(0o600)                           # Windows deletes no read-only file
            part.unlink(missing_ok=True)
    return path


def seal(record):
    plain = {k: v for k, v in record.items() if k != 'seal'}
    return sha256(json.dumps(plain, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def load(path):
    record = json.loads(Path(path).read_text(encoding='utf-8'))
    if record.get('seal') != seal(record):
        raise Refused(f'{Path(path).name} was changed after it was saved, so it cannot be scored')
    return record


def save(folder, model, r):
    if date.fromisoformat(model.start) < date.today():
        raise Refused(f'START is {day(model.start)}, already past. A forecast is saved before the act. If the act has begun, set '
                      f'START to today and count from today')
    at = stamp()
    numbers = {k: dict(kind=n.kind, low=n.low, middle=n.middle, high=n.high, seen=n.seen, source=n.source)
               for k, n in model.numbers.items()}
    return write_once(folder / f'forecast-{at}.json', dict(
        form='decision-forecast/1', saved_at=at, decision=model.decision, start=model.start, look=model.look,
        weeks=model.weeks, measure=model.measure, advice=model.advice, nothing=model.nothing, ways=list(model.ways), money=model.money,
        numbers=numbers, result={k: v for k, v in r.items() if k != 'by_week'}, by_week=r['by_week'], model=model.text))


def forecasts(folder):
    return sorted(folder.glob('forecast-*.json'))


def score(path, did, weeks, came, note='', correct=False):
    """(record, True), or (the correction already saved, False) when an interrupted one is asked for again."""
    path = Path(path)
    f = load(path)
    ways = [f['nothing'], *f['ways']]
    if did not in ways:
        raise Refused(f'--did must be one of: {"; ".join(ways)}. If something else was done, this forecast cannot be scored')
    if not 1 <= weeks <= f['weeks']:
        raise Refused(f'this forecast covers 1 to {f["weeks"]} weeks')
    target, here = path.with_name(f'score-{path.stem[9:]}-week{weeks}.json'), scores(path.parent)
    before = next((s for s in here if s['forecast'] == path.name and s['weeks'] == weeks), None)
    first = {}
    if correct:
        came, first = amended(path, did, weeks, came, note, before, here)
        if 'correction' in before and note == before['note'] and came == {c['name']: c['came'] for c in before['counts']}:
            return before, False
        target = path.with_name(f'correction-{path.stem[9:]}-week{weeks}-{before.get("correction", 0) + 1}.json')
    elif before:
        raise Refused(f'{target.name} is already there and is never overwritten. If its counts have changed since, give the new '
                      f'ones with --correct and --note "why they changed"')
    lines, rows, now, at = [], [], date.today(), stamp()
    for name, value in came.items():
        if name not in f['by_week'][did]:
            raise Refused(f'the forecast has no “{name}”; it has: {", ".join(f["by_week"][did])}')
        edge, idle = f['by_week'][did][name][weeks - 1], f['by_week'][f['nothing']][name][weeks - 1]
        low, middle, high = edge
        inside = low <= value <= high
        side = high - middle if value >= middle else middle - low
        out = 0.0 if value == middle else (value - middle) / side if side else (9.0 if value > middle else -9.0)
        rows.append(dict(name=name, came=value, low=low, middle=middle, high=high, inside=inside, out=round(out, 3)))
        if first.get(name, value) != value:
            rows[-1]['first'] = first[name]
        words = f'“{name}”: we expected {span(edge)}. {counted(rows[-1])} came, ' + (
            'inside the range.' if inside else 'above the range.' if value > high else 'below the range.')
        if did != f['nothing'] and idle[0] <= value <= idle[2]:
            words += f' “{f["nothing"]}” was expected to bring {span(idle)}, so this count alone does not show that our act did anything.'
        lines.append(words)
    head = [f'“{did}”, {weeks} weeks from {day(f["start"])}.']
    if correct:
        head.append(corrected(at, note))
    if date.fromisoformat(f['start']) + timedelta(weeks=weeks) > now:
        head.append(f'By this computer\'s clock ({now}) those weeks are not over.')
    if weeks != f['look']:
        head.append(f'The forecast named {f["look"]} weeks as the day to look, not {weeks}.')
    tail = ['This compares what came with what we expected. A before-and-after is not proof that the act caused it: season, '
            'other changes and luck move the same count.']
    record = dict(form='decision-score/1', scored_at=at, forecast=path.name, decision=f['decision'], did=did,
                  weeks=weeks, counts=rows, note=note, says=head + lines + tail)
    if correct:
        record.update(form='decision-correction/1', correction=before.get('correction', 0) + 1)
    write_once(target, record)
    return record, True


def amended(path, did, weeks, came, note, before, here):
    """All counts as they now stand, and as they were first scored. Counts not named again stand as they were."""
    if not before:
        there = '; '.join(f'{s["forecast"]} “{s["did"]}” at {s["weeks"]} weeks' for s in here) or 'none'
        raise Refused(f'{path.name} has no score at {weeks} weeks to correct. Scored in this folder: {there}. Choose with '
                      f'--forecast and --weeks')
    if before['did'] != did:
        raise Refused(f'that score is for “{before["did"]}”. A correction is for the same way, the same weeks and the same forecast')
    if not note.strip():
        raise Refused('--correct needs --note "why the counts changed"')
    return ({**{c['name']: c['came'] for c in before['counts']}, **came},
            {c['name']: c.get('first', c['came']) for c in before['counts']})


def counted(c):
    return figure(c['came']) + (f' (first counted {figure(c["first"])})' if 'first' in c else '')


def corrected(at, note):
    return f'Corrected {day(at[:10])}: {note}'


def scores(folder):
    """One record for each forecast and week: its last correction, or else the score itself."""
    last = {}
    for s in [*map(load, sorted(folder.glob('score-*.json'))),
              *sorted(map(load, folder.glob('correction-*.json')), key=lambda s: s['correction'])]:
        last[s['forecast'], s['weeks']] = s
    return list(last.values())


def past(root):
    """What earlier scores in this company say about its ranges."""
    folders = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    records = [(folder, s) for folder in folders for s in scores(folder)]
    if not records:
        return []
    records.sort(key=lambda r: r[1]['scored_at'])
    planned, lines = {}, []
    for folder, s in records:
        f = forecast_of(folder, s)
        lines.append(line(s, f))
        if f and s['weeks'] == f['look']:       # one count a decision: its other counts and weeks move together with this one
            planned.update({(folder, f['start']): c for c in s['counts'] if c['name'] == f['measure']})
    return ranges(list(planned.values())) + lines[-6:]


def forecast_of(folder, s):
    """The forecast a score belongs to, or None when that file is gone or was changed: the score still stands."""
    try:
        return load(folder / s['forecast'])
    except (OSError, ValueError, Refused):
        return None


def ranges(counts):
    """What the planned counts, one for each decision, say about our ranges."""
    n, inside = len(counts), sum(c['inside'] for c in counts)
    if not n:
        return ['No decision has its planned count yet: the one the forecast named, on the day it named.']
    out = [f'{n} decision{"s" if n > 1 else ""} with the planned count scored so far; {inside} lay inside the range. '
           f'An honest range holds about 8 in 10.']
    if n < 5:
        return [out[0] + ' Fewer than 5 decisions cannot say whether our ranges are too wide or too narrow.']
    need = sorted(abs(c['out']) for c in counts)[max(0, -(-n * 8 // 10) - 1)]
    if need > 1.15:
        out.append(f'Our ranges were too narrow: they needed to be about {need:.1f} times as wide. Widen the guesses in this one.')
    elif need < 0.6:
        out.append('Our ranges were wider than they needed to be.')
    under, over = sum(c['out'] < 0 for c in counts), sum(c['out'] > 0 for c in counts)
    if under >= 0.75 * n:
        out.append(f'Less came than our middle in {under} of {n}: our middles are too hopeful.')
    elif over >= 0.75 * n:
        out.append(f'More came than our middle in {over} of {n}: our middles are too low.')
    return out


def line(s, f):
    """One score in the history, with what a reader must know before leaning on it."""
    about = f'{s["did"]}, {s["weeks"]} weeks'
    if not f:
        about += ', its forecast cannot be read'
    elif s['weeks'] != f['look']:
        about += f', {"progress only" if s["weeks"] < f["look"] else "a later look"}: the planned look is at {f["look"]} weeks'
    elif date.fromisoformat(f['start']) + timedelta(weeks=s['weeks']) > datetime.strptime(
            s['scored_at'] + '+0000', '%Y-%m-%dT%H%M%SZ%z').astimezone().date():
        about += ', counted before those weeks were over by this computer\'s clock'
    out = f'{s["decision"]} ({about}): ' + '; '.join(
        f'{c["name"]} {counted(c)}, expected {figure(round(c["low"]))} to {figure(round(c["high"]))}' for c in s['counts']) + '.'
    if 'correction' in s:
        return f'{out} {corrected(s["scored_at"], s["note"])}'
    return f'{out} Note: {s["note"]}' if s['note'] else out
