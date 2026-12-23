"""What a manager would notice breaking: play, save once, no edits, score, past scores shown, an honest range. python3 -I THIS"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]


class Decide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / 'forecasts/postcard'
        self.folder.mkdir(parents=True)
        text = (SKILL / 'example/model.py').read_text().replace('START = "2027-03-01"', 'START = "2099-03-02"')
        (self.folder / 'model.py').write_text(text)

    def run_it(self, *words, ok=True):
        p = subprocess.run([sys.executable, '-I', str(SKILL / 'decide.py'), *map(str, words)], capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def change(self, old, new):
        path = self.folder / 'model.py'
        self.assertIn(old, path.read_text())
        path.write_text(path.read_text().replace(old, new))

    def test_plays_saves_and_scores_in_the_companys_folder(self):
        self.assertEqual(self.run_it('play', self.folder), self.run_it('play', self.folder))     # same inputs, same answer
        self.run_it('save', self.folder)
        kept, = self.folder.glob('forecast-*.json')
        low, _, high = json.loads(kept.read_text())['by_week']['a postcard']['returned'][7]
        said = self.run_it('score', self.folder, '--did', 'a postcard', '--weeks', 8, '--came', f'returned={high + 50}')
        self.assertIn('above the range', said)
        self.assertIn('not proof', said)
        self.assertIn('0 lay inside', self.run_it('play', self.folder))                          # shown at the next forecast
        self.assertIn('postcard', (self.folder / 'page.html').read_text())

    def test_a_saved_forecast_cannot_be_changed_unseen(self):
        self.run_it('save', self.folder)
        kept, = self.folder.glob('forecast-*.json')
        with self.assertRaises(PermissionError):
            kept.open('a')
        os.chmod(kept, 0o644)
        kept.write_text(kept.read_text().replace('"look": 8', '"look": 9'))
        self.assertIn('was changed', self.run_it('score', self.folder, '--did', 'a postcard', '--weeks', 8, '--came', 'returned=9', ok=False))

    def test_no_forecast_after_the_act(self):
        self.change('START = "2099-03-02"', 'START = "2020-03-02"')
        self.assertIn('already past', self.run_it('save', self.folder, ok=False))

    def test_an_act_that_does_nothing_never_wins(self):
        self.change('if way != NOTHING and t == 1', 'if False')
        self.assertNotIn(' beats ', self.run_it('play', self.folder, ok=False))

    def test_a_number_without_a_source_is_refused(self):
        self.change('card=exact(1.35, "printing and post for one card, printer\'s quote, 18 Feb 2027")', 'card=1.35')
        self.assertIn('NUMBERS', self.run_it('play', self.folder, ok=False))

    def test_a_switch_is_written_for_the_owners_page(self):
        with open(self.folder / 'model.py', 'a') as f:
            f.write('''
SWITCH = dict(way="a postcard", key="reminders", job="Reminders", old="Telephone", new=dict(name="Post", product="post", address=""),
    now="The owner rings round.", count=dict(returned=("Customers back", "more")), steps=["Print."], notices="Customers.", back=["Stop."])
''')
        self.run_it('save', self.folder)
        doc = json.loads((self.folder / 'switch-preview.json').read_text())
        self.assertEqual((doc['schema'], doc['basis']), ('rer-switch-preview/1', 'forecast'))
        self.assertTrue(all(len(m[k]) <= 80 for m in doc['measures'] for k in ('old', 'new')))


if __name__ == '__main__':
    unittest.main()
