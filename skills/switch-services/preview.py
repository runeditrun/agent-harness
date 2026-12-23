#!/usr/bin/env python3
"""Work on a rer-switch-preview/1 document: what a switch would have meant, for the owner to read.

    python3 -I pack/skills/switch-services/preview.py template
    python3 -I pack/skills/switch-services/preview.py check FILE...
    python3 -I pack/skills/switch-services/preview.py pair OLD NEW [--window MINUTES] [--from UTC] [--to UTC]
        [--old-zone NAME] [--new-zone NAME] [--same OLD=NEW]... [--out FILE]

check prints `fix` for what the Business would refuse and `look` for what an owner could trip on; exit 1 on any `fix`.

pair takes two lists of events, JSON (a list of objects) or CSV with a header: `at` when it began, and where known `end`,
`what` (which check, service or person) and `id`. A time is ISO with its zone, Unix seconds or milliseconds, or a clock
time without a zone together with --old-zone or --new-zone (for example Australia/Brisbane). An old event is matched by a
new one with the same `what`, where both have one, that overlaps it or lies within the window (15 minutes unless given).
--same says that one list's name is another's. It reads the files you name, writes only --out, and opens no connection.
"""
import argparse, csv, json, re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

UTC = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,3})?)?Z')
TEMPLATE = {
    'schema': 'rer-switch-preview/1', 'key': '', 'job': '', 'from': {'name': '', 'address': ''},
    'to': {'name': '', 'product': '', 'address': ''}, 'now': '', 'basis': None, 'period': None, 'ran_at': None,
    'cases': None, 'headline': None, 'measures': [], 'examples': [], 'not_compared': [],
    'change': {'steps': [], 'notices': None, 'sends': None, 'minutes': None}, 'needs': [],
    'back': {'steps': [], 'minutes': None, 'until': None}, 'url': None,
}


def moment(value):
    """The time a UTC string names, or None."""
    if not isinstance(value, str) or not UTC.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(re.sub(r'\.\d+', '', value[:-1])).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class Check:
    """What the Business would refuse (`fix`) and what an owner could trip on (`look`)."""

    def __init__(self, document):
        self.fix, self.look, self.document = [], [], document

    def text(self, value, at, most=300, null=False):
        if value is None and null:
            return
        if not isinstance(value, str) or not value.strip():
            self.fix.append(f'{at}: words are missing' + (' (null where not known)' if null else ''))
        elif len(value.strip()) > most:
            self.fix.append(f'{at}: {len(value.strip())} characters is more than {most}')

    def fields(self, value, at, required, optional=()):
        """True where value is an object with these fields and no other."""
        if not isinstance(value, dict):
            self.fix.append(f'{at}: an object with {", ".join((*required, *optional))}')
            return False
        self.fix += [f'{at}.{name}: missing' for name in required if name not in value]
        self.fix += [f'{at}.{name}: not a field of this document' for name in value if name not in (*required, *optional)]
        return True

    def rows(self, value, at, most):
        if not isinstance(value, list):
            self.fix.append(f'{at}: a list, empty where there is nothing')
            return []
        if len(value) > most:
            self.fix.append(f'{at}: {len(value)} is more than {most}')
        return [(f'{at}[{i}]', row) for i, row in enumerate(value)]

    def whole(self, value, at, null=True):
        if not (value is None and null) and (type(value) is not int or value < 0):
            self.fix.append(f'{at}: a whole number' + (', or null' if null else ''))

    def address(self, value, at, page=False, exact=False):
        ok = isinstance(value, str) and len(value) <= 300 and (
            re.fullmatch(r'https://[^\s/@]+(/\S*)?', value) and not (exact and re.search('[?#]', value)) or page and value.startswith('/business/'))
        if not ok:
            self.fix.append(f'{at}: an https address' + (' without ? or #' if exact else '') + (' or a /business/ page, or leave it out' if page else ''))

    def case_page(self, value, at):
        """A page with a real case or all of them: the Business takes it only on the new tool's own host or the old service's."""
        self.address(value, at)
        hosts = [host for host in (self.host(self.document.get(side)) for side in ('to', 'from')) if host]
        if self.host({'address': value}) not in hosts:
            self.fix.append(f'{at}: a page on {" or ".join(hosts) or "to.address"}, the tool itself or the old service')

    @staticmethod
    def host(side):
        address = side.get('address') if isinstance(side, dict) else None
        try:
            parts = urlsplit(address) if isinstance(address, str) else None
            return parts and parts.hostname and parts.hostname + (f':{parts.port}' if parts.port not in (None, 443) else '')
        except ValueError:
            return None

    def time(self, value, at):
        if moment(value) is None:
            self.fix.append(f'{at}: a UTC time such as 2026-12-17T09:30:00Z')
        return moment(value)

    def run(self):
        d = self.document
        if not self.fields(d, 'document', ('schema', 'key', 'job', 'from', 'to', 'now'), tuple(TEMPLATE)):
            return self
        d = {**TEMPLATE, 'change': None, 'back': None, **d}
        if d['schema'] != TEMPLATE['schema']:
            self.fix.append(f'schema: {TEMPLATE["schema"]}')
        if not isinstance(d['key'], str) or not re.fullmatch('[a-z0-9-]{1,60}', d['key']):
            self.fix.append('key: 1 to 60 of a-z, 0-9 and -')
        self.text(d['job'], 'job', 80)
        if isinstance(d['job'], str) and re.search(r'https?://|\S@\S+\.\S', d['job'], re.I):
            self.fix.append('job: name the job without a link or a mail address')
        self.text(d['now'], 'now')
        for name, short in (('job', 40), ('headline', 200)):
            if isinstance(d[name], str) and len(d[name]) > short:
                self.look.append(f'{name}: {len(d[name])} characters. The owner reads this first: under {short} is better')
        for side, required, optional in (('from', ('name',), ('address',)), ('to', ('name', 'product', 'address'), ())):
            if self.fields(d[side], side, required, optional):
                for name in required:
                    if name != 'address' and name in d[side]:
                        self.text(d[side][name], f'{side}.{name}', 80)
                if side == 'to' and 'address' in d[side] or d[side].get('address') is not None:
                    self.address(d[side]['address'], f'{side}.address', exact=True)
        self.compared(d)
        self.plan(d)
        if d['url'] is not None:
            self.case_page(d['url'], 'url')
        if len(json.dumps(d, ensure_ascii=False, separators=(',', ':')).encode()) > 24 * 1024:
            self.fix.append('document: more than 24 KiB; the rest belongs in the tool, at url')
        return self

    def compared(self, d):
        basis = d['basis']
        if basis not in ('replay', 'side_by_side', 'forecast', None):
            self.fix.append('basis: replay, side_by_side, forecast, or null where nothing is compared yet')
        measures, examples = self.rows(d['measures'], 'measures', 8), self.rows(d['examples'], 'examples', 12)
        if basis is None:
            self.fix += [f'{name}: null while basis is null' for name in ('period', 'ran_at', 'cases', 'headline') if d[name] is not None]
            self.fix += [f'{name}: empty while basis is null' for name in ('measures', 'examples') if d[name]]
            return
        start = end = None
        if d['period'] is not None and self.fields(d['period'], 'period', ('from', 'to')):
            start, end = (self.time(d['period'].get(name), f'period.{name}') for name in ('from', 'to'))
            if start and end and start > end:
                self.fix.append('period: from is after to')
        elif d['period'] is None and basis != 'forecast':
            self.fix.append('period: the days compared; null only for a forecast that read no history')
        self.whole(d['cases'], 'cases', null=basis == 'forecast' and d['period'] is None)
        ran = self.time(d['ran_at'], 'ran_at')
        if ran and ran > datetime.now(timezone.utc) + timedelta(minutes=5):
            self.fix.append('ran_at: this is in the future')
        self.text(d['headline'], 'headline')
        for at, row in measures:
            if self.fields(row, at, ('label',), ('old', 'new', 'better')):
                self.text(row.get('label'), f'{at}.label', 80)
                self.sides(row, at, 80)
        for at, row in examples:
            if not self.fields(row, at, ('at', 'title'), ('old', 'new', 'better', 'note', 'url')):
                continue
            when = self.time(row.get('at'), f'{at}.at')
            if when and start and end and not start <= when <= end:
                self.look.append(f'{at}.at: outside the period')
            self.text(row.get('title'), f'{at}.title', 160)
            self.sides(row, at, 240)
            self.text(row.get('note'), f'{at}.note', 240, null=True)
            if row.get('url') is not None:
                self.case_page(row['url'], f'{at}.url')
            if re.search(r'\S@\S+\.\S', ' '.join(str(row.get(name)) for name in ('title', 'old', 'new', 'note'))):
                self.fix.append(f'{at}: describe the case without a mail address; url opens the real one')
        if not any(isinstance(row, dict) and row.get('better') == 'old' for _, row in measures + examples):
            self.look.append('nothing says where the new tool does worse. If that is so, not_compared says how hard you looked')
        if not examples:
            self.look.append('examples: no real case for the owner to judge by')
        if not d['not_compared']:
            self.look.append('not_compared: is there nothing this could not show?')

    def sides(self, row, at, most):
        for name in ('old', 'new'):
            self.text(row.get(name), f'{at}.{name}', most, null=True)
        if row.get('better') not in ('old', 'new', 'same', None):
            self.fix.append(f'{at}.better: old, new, same or null')

    def plan(self, d):
        for at, row in self.rows(d['not_compared'], 'not_compared', 6):
            self.text(row, at)
        for name, required, optional, most in (('change', ('sends',), ('steps', 'steps_done', 'notices', 'minutes'), 8), ('back', (), ('steps', 'minutes', 'until'), 6)):
            part = d[name]
            if part is None:
                self.look.append(f'{name}: the owner sees that you have not said ' + ('what changes' if name == 'change' else 'how it goes back'))
            elif self.fields(part, name, required, optional):
                for at, row in self.rows(part.get('steps', []), f'{name}.steps', most):
                    self.text(row, at)
                done = part.get('steps_done')
                if done is not None and not (isinstance(done, list) and all(type(x) is bool for x in done) and len(done) == len(part.get('steps') or [])):
                    self.fix.append(f'{name}.steps_done: one true or false for each step, in the same order')
                self.whole(part.get('minutes'), f'{name}.minutes')
                for field in ('notices', 'sends'):
                    self.text(part.get(field), f'{name}.{field}', null=True)
                if not part.get('steps') or part.get('minutes') is None:
                    self.look.append(f'{name}: say the steps and how many minutes they take')
                if name == 'back' and part.get('until') is None:
                    self.look.append('back.until: until when can the owner go back?')
                elif name == 'back' and (self.time(part['until'], 'back.until') or datetime.now(timezone.utc)) < datetime.now(timezone.utc):
                    self.look.append('back.until: this has passed')
        for at, row in self.rows(d['needs'], 'needs', 6):
            if self.fields(row, at, ('words', 'who', 'done'), ('page',)):
                self.text(row.get('words'), f'{at}.words')
                if row.get('who') not in ('owner', 'manager'):
                    self.fix.append(f'{at}.who: owner or manager')
                if type(row.get('done')) is not bool:
                    self.fix.append(f'{at}.done: true or false')
                if row.get('page') is not None:
                    self.address(row['page'], f'{at}.page', page=True)


def check(files):
    bad = False
    for file in files:
        try:
            result = Check(json.loads(Path(file).read_text(encoding='utf-8-sig'))).run()
        except (OSError, ValueError) as error:
            result = Check(None)
            result.fix.append(f'cannot read it as JSON: {error}')
        for kind in ('fix', 'look'):
            for words in getattr(result, kind):
                print(f'{file}: {kind}: {words}')
        if not result.fix:
            print(f'{file}: the format is right')
        bad = bad or bool(result.fix)
    return 1 if bad else 0


def when(value, zone, where):
    if value in (None, ''):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool) or re.fullmatch(r'\d{9,13}(\.\d+)?', str(value)):
        number = float(value)
        return datetime.fromtimestamp(number / 1000 if number > 1e11 else number, timezone.utc)
    words = str(value).strip()
    words = re.sub(r'(\.\d+)?Z$', '+00:00', words)
    words = re.sub(r'([+-]\d{2})(\d{2})$', r'\1:\2', re.sub(r'\.\d+', '', words))
    try:
        time = datetime.fromisoformat(words)
    except ValueError:
        sys.exit(f'preview: {where}: {value!r} is not a time this reads: ISO 8601 or Unix')
    if time.tzinfo is None:
        if zone is None:
            sys.exit(f'preview: {where}: {value!r} has no zone. Find out which it is, then give --old-zone or --new-zone')
        time = time.replace(tzinfo=zone)
    return time.astimezone(timezone.utc)


def events(file, zone, names):
    raw = Path(file).read_text(encoding='utf-8-sig')
    try:
        rows = json.loads(raw) if raw.lstrip()[:1] in ('[', '{') else list(csv.DictReader(raw.splitlines()))
    except ValueError as error:
        sys.exit(f'preview: {file}: {error}')
    if not isinstance(rows, list) or not all(isinstance(row, dict) and row.get('at') not in (None, '') for row in rows):
        sys.exit(f'preview: {file}: a list of events, each with `at`')
    found = []
    for i, row in enumerate(rows):
        start = when(row['at'], zone, f'{file} event {i + 1} at')
        end = when(row.get('end'), zone, f'{file} event {i + 1} end') or start
        if end < start:
            sys.exit(f'preview: {file} event {i + 1}: it ends before it begins')
        what = str(row.get('what') or '').strip()
        found.append({'id': str(row.get('id') or i + 1), 'at': start, 'end': end, 'what': names.get(what, what)})
    return sorted(found, key=lambda event: event['at'])


def meets(old, new, window, shift=timedelta(0)):
    return (not old['what'] or not new['what'] or old['what'].lower() == new['what'].lower()) \
        and new['at'] + shift <= old['end'] + window and new['end'] + shift >= old['at'] - window


def stamp(time):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ')


def length(delta):
    minutes = round(abs(delta.total_seconds()) / 60, 1)
    return f'{minutes:g} min'


def pair(options):
    try:
        from zoneinfo import ZoneInfo
        zones = [ZoneInfo(name) if name else None for name in (options.old_zone, options.new_zone)]
    except (ImportError, KeyError, ValueError) as error:
        sys.exit(f'preview: this zone is not known here: {error}')
    names = dict(item.split('=', 1) for item in options.same)
    old, new = events(options.old, zones[0], names), events(options.new, zones[1], {})
    bounds = [when(value, timezone.utc, name) for value, name in ((options.since, '--from'), (options.to, '--to'))]
    for name, rows in (('old', old), ('new', new)):
        kept = [row for row in rows if (not bounds[0] or row['end'] >= bounds[0]) and (not bounds[1] or row['at'] < bounds[1])]
        if len(kept) < len(rows):
            print(f'{len(rows) - len(kept)} {name} events are outside the period and not counted')
        rows[:] = kept
        print(f'{name}: {len(rows)} events' + (f', {stamp(rows[0]["at"])} to {stamp(rows[-1]["at"])}' if rows else ''))
    window = timedelta(minutes=options.window)
    pairs = [(a, [b for b in new if meets(a, b, window)]) for a in old]
    used = {id(b) for _, found in pairs for b in found}
    missed, extra = [a for a, found in pairs if not found], [b for b in new if id(b) not in used]
    print(f'\nmatched {len(old) - len(missed)} of {len(old)} old events; missed {len(missed)}; extra {len(extra)} of {len(new)} new events')
    for a, found in pairs:
        if found:
            delay = found[0]['at'] - a['at']
            print(f'  matched {stamp(a["at"])} {a["what"]} [{a["id"]}] by [{", ".join(b["id"] for b in found)}], '
                  + f'{length(delay)} {"later" if delay >= timedelta(0) else "earlier"}; lasted {length(a["end"] - a["at"])} '
                  + f'in the old, {length(max(b["end"] for b in found) - found[0]["at"])} in the new')
    for label, rows in (('missed ', missed), ('extra  ', extra)):
        for row in rows:
            print(f'  {label} {stamp(row["at"])} {row["what"]} [{row["id"]}] lasted {length(row["end"] - row["at"])}')
    # Events only one side has that would meet if one clock were moved by the same whole or half hours.
    shifts = {}
    for half in range(-28, 29):
        shift = timedelta(minutes=30 * half)
        count = sum(any(meets(a, b, min(window, timedelta(minutes=10)), shift) for b in extra) for a in missed) if half else 0
        if count >= 2:
            shifts[count] = min(shifts.get(count, shift), shift, key=abs)
    if shifts:
        count = max(shifts)
        print(f'\nlook: {count} of the missed would match an extra if the new list were moved by {shifts[count].total_seconds() / 3600:+g} hours. '
              'Is one list in another zone?')
    if old and new and not options.since:
        before = [a for a in old if a['at'] < new[0]['at'] - window]
        if before:
            print(f'\nlook: {len(before)} old events are before the first new one. Was the new tool running then? --from leaves out days it was not')
    if options.out:
        plain = lambda row: {**row, 'at': stamp(row['at']), 'end': stamp(row['end'])}
        Path(options.out).write_text(json.dumps({
            'matched': [{'old': plain(a), 'new': [plain(b) for b in found], 'minutes_later': round((found[0]['at'] - a['at']).total_seconds() / 60, 1)}
                        for a, found in pairs if found],
            'missed': [plain(a) for a in missed], 'extra': [plain(b) for b in extra]}, indent=1) + '\n')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    verbs = parser.add_subparsers(dest='verb', required=True)
    verbs.add_parser('template')
    verbs.add_parser('check').add_argument('files', nargs='+')
    pairing = verbs.add_parser('pair')
    pairing.add_argument('old')
    pairing.add_argument('new')
    pairing.add_argument('--window', type=float, default=15)
    pairing.add_argument('--from', dest='since')
    pairing.add_argument('--to')
    pairing.add_argument('--old-zone')
    pairing.add_argument('--new-zone')
    pairing.add_argument('--same', action='append', default=[])
    pairing.add_argument('--out')
    options = parser.parse_args()
    if options.verb == 'template':
        print(json.dumps(TEMPLATE, indent=1))
        return 0
    if options.verb == 'check':
        return check(options.files)
    if any('=' not in item for item in options.same):
        parser.error('--same OLD=NEW')
    return pair(options)


if __name__ == '__main__':
    sys.exit(main())
