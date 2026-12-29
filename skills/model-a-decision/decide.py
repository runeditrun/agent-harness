#!/usr/bin/env python3
"""Play a decision before you make it, save the forecast, score it later. Reads and writes only the folder you name.

  decide.py new   FOLDER                 a model.py to fill in (one folder a decision, e.g. forecasts/trial-restart)
  decide.py play  FOLDER                 play it: the answer in words, and FOLDER/page.html for the owner
  decide.py play  FOLDER --if NAME=VALUE [NAME=VALUE ...]     only asks: what if this number were exactly so? Writes nothing
  decide.py save  FOLDER                 play it and save the forecast, before the act; never overwritten
  decide.py score FOLDER --did "WAY" --weeks N --came NAME=COUNT [NAME=COUNT ...] [--note "..."] [--forecast FILE]
  decide.py score ... --correct --note "WHY"      the counts of a score changed later: adds a correction, keeps the score
  decide.py past  FOLDER                 how this company's earlier forecasts did (all folders beside FOLDER)
"""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import saved  # noqa: E402
from known import Refused, exact  # noqa: E402
from page import page  # noqa: E402
from play import Model  # noqa: E402
from read import read  # noqa: E402
from switch import switch_preview  # noqa: E402
from words import answer, day, terminal  # noqa: E402


def pairs(given, what):
    """NAME=NUMBER arguments as a dict."""
    out = {}
    for item in given:
        name, _, value = item.partition('=')
        try:
            out[name.strip()] = float(value.replace(',', ''))
        except ValueError:
            raise Refused(f'{what} takes NAME=NUMBER, not {item!r}') from None
    return out


def played(folder, fixed=None):
    path = folder / 'model.py'
    if not path.is_file():
        raise Refused(f'no model.py in {folder}; start with: decide.py new {folder}')
    model = Model(path.read_text(encoding='utf-8'))
    for name, value in (fixed or {}).items():
        if name not in model.numbers:
            raise Refused(f'NUMBERS has no {name}')
        model.numbers[name] = exact(value, f'asked: what if it were {value:g}?')
    book, drawn = model.play()
    return model, read(model, book, drawn)


def show(folder, model, r, state, came=()):
    past = saved.past(folder.parent)
    (folder / 'page.html').write_text(page(model, r, past, state, came), encoding='utf-8')
    return terminal(model, r, past)


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument('do', choices=('new', 'play', 'save', 'score', 'past'))
    cli.add_argument('folder', type=Path)
    cli.add_argument('--if', dest='fixed', nargs='+', default=[])
    cli.add_argument('--did')
    cli.add_argument('--weeks', type=int)
    cli.add_argument('--came', nargs='+', default=[])
    cli.add_argument('--note', default='')
    cli.add_argument('--correct', action='store_true')
    cli.add_argument('--forecast', type=Path)
    a = cli.parse_args()
    folder = a.folder.resolve()
    if HERE.parent in (folder, *folder.parents):
        raise Refused('a forecast belongs in the company\'s own folder, not among the shared skills')
    if a.do == 'new':
        if not folder.parent.parent.is_dir():       # a new record/ beside the real one would be taken for the company's record
            raise Refused(f'there is no {folder.parent.parent}; use the record folder your prompt names')
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / 'model.py', 'x', encoding='utf-8') as f:
            f.write((HERE / 'template.py').read_text(encoding='utf-8'))
        print(f'{a.folder}/model.py is ready to fill in. Worked example: {HERE}/example/model.py')
    elif a.do == 'play' and a.fixed:
        model, r = played(folder, pairs(a.fixed, '--if'))
        print(f'What if {", ".join(a.fixed)}? Nothing is written.\n' + terminal(model, r, []))
    elif a.do == 'play':
        print(show(folder, *played(folder), state='A draft: not saved yet.'))
        print(f'\nPage: {a.folder}/page.html (a draft; "save" before the act)')
    elif a.do == 'save':
        model, r = played(folder)
        path = saved.save(folder, model, r)
        show(folder, model, r, f'Saved {path.stem[9:]}, before the start on {day(model.start)}.')
        print('\n'.join(answer(model, r)))
        print(f'\nSaved: {a.folder}/{path.name} (read-only). Page: {a.folder}/page.html')
        if model.switch:
            (folder / 'switch-preview.json').write_text(switch_preview(model, r), encoding='utf-8')
            print(f'For the owner\'s Switching page: {a.folder}/switch-preview.json (nothing is sent)')
        if not model.advice:
            print('The page has no advice from you: write ADVICE in model.py, play and save again.')
    elif a.do == 'score':
        if a.forecast and a.forecast.parent.resolve() != folder:      # the score goes beside the forecast, the page in FOLDER
            raise Refused(f'{a.forecast} is not in {a.folder}, so nothing was written. Score a forecast in its own folder, and give '
                          f'--forecast the whole path to a file there')
        kept = [a.forecast] if a.forecast else saved.forecasts(folder)
        if not kept:
            raise Refused(f'no saved forecast in {folder}')
        if a.did is None or a.weeks is None or not a.came:
            raise Refused('score needs --did "WAY" --weeks N --came NAME=COUNT')
        record, new = saved.score(kept[-1], a.did, a.weeks, pairs(a.came, '--came'), a.note, a.correct)
        f = saved.load(kept[-1])
        model = Model(f['model'])
        model.read = set(f['numbers'])
        show(folder, model, dict(f['result'], by_week=f['by_week']),
             f'Saved {f["saved_at"]}, {"corrected" if a.correct else "scored"} {record["scored_at"]}.', record['says'])
        if not new:
            print('This correction was already saved, so nothing was added. The page is written again.')
        print('\n'.join(record['says']))
        print('\n' + '\n'.join(saved.past(folder.parent)))
        print(f'\nPage: {a.folder}/page.html')
    else:
        print('\n'.join(saved.past(folder.parent)) or 'No forecast of this company has been scored yet.')


if __name__ == '__main__':
    try:
        main()
    except FileExistsError as e:
        sys.exit(f'refused: {Path(e.filename2 or e.filename).name} is already there and is never overwritten')
    except (Refused, ValueError) as e:
        sys.exit(f'refused: {e}')
