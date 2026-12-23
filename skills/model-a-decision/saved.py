"""Saved forecasts and their scores: written once, read-only, beside the model they came from."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path

from known import Refused
from words import day, figure, span


def stamp():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H%M%SZ')


def write_once(path, record):
    record['seal'] = seal(record)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444), 'w', encoding='utf-8') as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
        f.write('\n')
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


def score(path, did, weeks, came, note=''):
    f = load(path)
    ways = [f['nothing'], *f['ways']]
    if did not in ways:
        raise Refused(f'--did must be one of: {"; ".join(ways)}. If something else was done, this forecast cannot be scored')
    if not 1 <= weeks <= f['weeks']:
        raise Refused(f'this forecast covers 1 to {f["weeks"]} weeks')
    lines, rows, now = [], [], date.today()
    for name, value in came.items():
        if name not in f['by_week'][did]:
            raise Refused(f'the forecast has no “{name}”; it has: {", ".join(f["by_week"][did])}')
        edge, idle = f['by_week'][did][name][weeks - 1], f['by_week'][f['nothing']][name][weeks - 1]
        low, middle, high = edge
        inside = low <= value <= high
        side = high - middle if value >= middle else middle - low
        out = 0.0 if value == middle else (value - middle) / side if side else (9.0 if value > middle else -9.0)
        rows.append(dict(name=name, came=value, low=low, middle=middle, high=high, inside=inside, out=round(out, 3)))
        words = f'“{name}”: we expected {span(edge)}. {figure(value)} came, ' + (
            'inside the range.' if inside else 'above the range.' if value > high else 'below the range.')
        if did != f['nothing'] and idle[0] <= value <= idle[2]:
            words += f' “{f["nothing"]}” was expected to bring {span(idle)}, so this count alone does not show that our act did anything.'
        lines.append(words)
    head = [f'“{did}”, {weeks} weeks from {day(f["start"])}.']
    if date.fromisoformat(f['start']) + timedelta(weeks=weeks) > now:
        head.append(f'By this computer\'s clock ({now}) those weeks are not over.')
    if weeks != f['look']:
        head.append(f'The forecast named {f["look"]} weeks as the day to look, not {weeks}.')
    tail = ['This compares what came with what we expected. A before-and-after is not proof that the act caused it: season, '
            'other changes and luck move the same count.']
    record = dict(form='decision-score/1', scored_at=stamp(), forecast=Path(path).name, decision=f['decision'], did=did,
                  weeks=weeks, counts=rows, note=note, says=head + lines + tail)
    write_once(Path(path).with_name(f'score-{Path(path).stem[9:]}-week{weeks}.json'), record)
    return record


def scores(folder):
    return [load(p) for p in sorted(folder.glob('score-*.json'))]


def past(root):
    """What earlier scores in this company say about its ranges."""
    records = [s for folder in sorted(p for p in root.iterdir() if p.is_dir()) for s in scores(folder)] if root.is_dir() else []
    counts = [c for s in records for c in s['counts']]
    if not counts:
        return []
    n, inside = len(counts), sum(c['inside'] for c in counts)
    out = [f'{n} counts scored so far; {inside} lay inside their range. An honest range holds about 8 in 10.']
    if n >= 5:
        need = sorted(abs(c['out']) for c in counts)[max(0, -(-n * 8 // 10) - 1)]
        if need > 1.15:
            out.append(f'Our ranges were too narrow: they needed to be about {need:.1f} times as wide. Widen the guesses in this one.')
        elif need < 0.6:
            out.append('Our ranges were wider than they needed to be.')
        over = sum(c['out'] < 0 for c in counts)
        if over >= 0.75 * n:
            out.append(f'Less came than our middle in {over} of {n}: our middles are too hopeful.')
        elif sum(c['out'] > 0 for c in counts) >= 0.75 * n:
            out.append(f'More came than our middle in {sum(c["out"] > 0 for c in counts)} of {n}: our middles are too low.')
    for s in records[-6:]:
        out.append(f'{s["decision"]} ({s["did"]}, {s["weeks"]} weeks): ' + '; '.join(
            f'{c["name"]} {figure(c["came"])}, expected {figure(round(c["low"]))} to {figure(round(c["high"]))}' for c in s['counts']) + '.')
    return out
