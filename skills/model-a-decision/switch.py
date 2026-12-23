"""When the decision is a switch from an old service to a new one: the same forecast in the form the owner's Switching page reads
(rer-switch-preview/1). The tool fills in what it played; SWITCH in model.py holds the rest. Nothing is sent.

SWITCH = dict(way="answer in HappyToHelp",                 # which of WAYS is the switch
    key="support-inbox", job="Support inbox", old="Zendesk", new=dict(name="HappyToHelp", product="happytohelp", address="https://..."),
    now="who does this job today, one sentence",
    count=dict(answered_late=("Answered after a day", "less")),   # counts week() returns: its label, and whether less or more is better
    not_compared=["what this could not show"], steps=["..."], notices="who will notice what", sends=None,
    needs=[dict(words="...", who="owner", done=False)], back=["..."])
"""
from datetime import datetime, timezone
import json

from known import Refused
from words import answer, figure

MUST = ('way', 'key', 'job', 'old', 'new', 'now', 'count', 'steps', 'notices', 'back')


def switch_preview(model, r):
    s = model.switch
    lacks = [k for k in MUST if k not in s] if isinstance(s, dict) else MUST
    if lacks:
        raise Refused(f'SWITCH lacks {", ".join(lacks)}; switch.py shows the whole of it')
    if s['way'] not in model.ways:
        raise Refused(f'SWITCH: way must be one of {"; ".join(model.ways)}')
    said = ' (low to high)'
    measures = []
    for name, (label, good) in list(s['count'].items())[:8]:
        if name not in r['by_week'][model.nothing] or good not in ('less', 'more'):
            raise Refused(f'SWITCH: count holds a name week() returns, with a label and "less" or "more"; not {name}')
        old, new = (r['by_week'][w][name][model.look - 1] for w in (model.nothing, s['way']))
        apart = new[0] > old[2] or new[2] < old[0]            # only when the ranges do not touch
        better = None if not apart else 'new' if (new[1] < old[1]) == (good == 'less') else 'old'
        show = lambda e: f'{figure(round(e[1]))} ({figure(round(e[0]))} to {figure(round(e[2]))})'
        measures.append(dict(label=f'{label}, {model.look} weeks{said}', old=show(old), new=show(new), better=better))
    guessed = [n.source for n in model.numbers.values() if n.kind == 'guess']
    limits = ['A forecast from counts and guesses. No old history was run through the new tool.']
    if guessed:
        limits.append(f'Guessed, not counted: {"; ".join(guessed)}.')
    return json.dumps(dict({
        'schema': 'rer-switch-preview/1', 'key': s['key'], 'job': s['job'], 'from': {'name': s['old']}, 'to': s['new'],
        'now': s['now'], 'basis': 'forecast', 'period': None, 'ran_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'cases': None, 'headline': s.get('headline') or answer(model, r)[0], 'measures': measures, 'examples': [],
        'not_compared': [*limits, *s.get('not_compared', [])][:6],
        'change': {'steps': s['steps'][:8], 'notices': s['notices'], 'sends': s.get('sends'), 'minutes': s.get('minutes')},
        'needs': s.get('needs', [])[:6], 'back': {'steps': s['back'][:6], 'minutes': None, 'until': None}, 'url': None}),
        ensure_ascii=False, indent=1) + '\n'
