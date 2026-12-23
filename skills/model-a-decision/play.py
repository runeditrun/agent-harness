"""Plays each way week by week, many times. In one play every way meets the same people and the same luck."""
from hashlib import blake2b
from math import exp, isfinite, sqrt
from random import Random
from statistics import NormalDist

from known import HELPERS, Number, Refused

Z = NormalDist()
PLAYS = 2000
SEEN_PLAYS, SEEN_WEEKS = 300, 104


class Luck:
    """count(), some() and size(). The same name in the same week is the same luck in every way."""

    def __init__(self, series, play):
        self.head, self.t, self.used = f'{series}|{play}|', 0, {}

    def u(self, name):
        k = self.used[name] = self.used.get(name, 0) + 1
        d = blake2b(f'{self.head}{self.t}|{name}|{k}'.encode(), digest_size=7).digest()
        return (int.from_bytes(d, 'big') + 0.5) / 2 ** 56

    def count(self, name, average):
        """How many come this week, when `average` come in a usual one."""
        if not average >= 0:
            raise Refused(f'luck.count({name!r}) got an average of {average}')
        if average > 60:
            return max(0, round(average + sqrt(average) * Z.inv_cdf(self.u(name))))
        u, k, p = self.u(name), 0, exp(-average)
        total = p
        while u > total and k < 400:
            k += 1
            p *= average / k
            total += p
        return k

    def some(self, name, people, share):
        """How many of `people` do it, when each does with chance `share`."""
        n = int(round(people))
        if n < 0 or not -1e-9 <= share <= 1 + 1e-9:
            raise Refused(f'luck.some({name!r}) got {people} people and a share of {share:.3g}; a share lies in 0 to 1')
        p = min(1.0, max(0.0, share))
        if n == 0 or p == 0:
            self.used[name] = self.used.get(name, 0) + 1     # keeps its place in the week's luck, without the draw
            return 0
        u = self.u(name)
        if p > 0.5:
            return n - self._few(n, 1 - p, 1 - u)
        return self._few(n, p, u)

    @staticmethod
    def _few(n, p, u):
        if n * p * (1 - p) > 60:
            return min(n, max(0, round(n * p + sqrt(n * p * (1 - p)) * Z.inv_cdf(u))))
        k, q = 0, (1 - p) ** n
        total = q
        while u > total and k < n:
            q *= (n - k) / (k + 1) * p / (1 - p)
            k += 1
            total += q
        return k

    def size(self, name, low, high):
        """One order's or job's size, when 8 in 10 lie between low and high."""
        if not 0 < low <= high:
            raise Refused(f'luck.size({name!r}) needs 0 < low <= high')
        return sqrt(low * high) * (high / low) ** (Z.inv_cdf(self.u(name)) / 2.5631)


class State:
    """What the business remembers from week to week. Anything not yet set is 0."""

    def __init__(self):
        self.__dict__['_due'] = {}
        self.__dict__['_t'] = 0

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return 0

    def later(self, name, amount, weeks):
        """Put `amount` aside; s.now(name) gives it back that many weeks on."""
        key = (name, self._t + max(1, int(round(weeks))))
        self._due[key] = self._due.get(key, 0) + amount

    def now(self, name):
        return self._due.get((name, self._t), 0)


class Numbers:
    def __init__(self, numbers, levels, luck, read):
        self._n, self._levels, self._luck, self._read = numbers, levels, luck, read

    def __getattr__(self, name):
        if name not in self._levels:
            raise Refused(f'the model reads n.{name}, which is not in NUMBERS')
        self._read.add(name)
        number, level = self._n[name], self._levels[name]
        if not number.spread:
            return level
        luck = self._luck
        kept = luck.used.get(('scatter', name))
        if kept is None:
            d = blake2b(f'{luck.head}{luck.t}|scatter {name}'.encode(), digest_size=7).digest()
            kept = luck.used[('scatter', name)] = Z.inv_cdf((int.from_bytes(d, 'big') + 0.5) / 2 ** 56)
        return number.this_week(level, kept)


class Model:
    """A manager's model.py, checked."""

    def __init__(self, text, name='model.py'):
        space = dict(HELPERS, __name__='model')
        try:
            exec(compile(text, name, 'exec'), space)
        except Refused:
            raise
        except Exception as e:
            raise Refused(f'{name} does not run: {type(e).__name__}: {e}{_line(e, name)}')
        self.text, self.name = text, name
        get = space.get
        self.decision, self.nothing, self.ways = get('DECISION'), get('NOTHING'), get('WAYS')
        self.money, self.weeks, self.look = get('MONEY', 'USD'), get('WEEKS'), get('LOOK')
        self.measure, self.start, self.advice = get('MEASURE'), get('START'), str(get('ADVICE', '') or '').strip()
        self.numbers, self.week, self.switch = get('NUMBERS'), get('week'), get('SWITCH')
        for what in ('decision', 'nothing', 'measure', 'start', 'money'):
            v = getattr(self, what)
            if not isinstance(v, str) or not v.strip():
                raise Refused(f'{what.upper()} must be set, in words')
        if not isinstance(self.ways, (list, tuple)) or not 1 <= len(self.ways) <= 4 or \
                not all(isinstance(w, str) and w.strip() for w in self.ways) or self.nothing in self.ways or \
                len(set(self.ways)) < len(self.ways):
            raise Refused('WAYS lists one to four different ways in words; doing nothing goes in NOTHING, not here')
        for what in ('weeks', 'look'):
            v = getattr(self, what)
            if type(v) is not int or not 1 <= v <= 156:
                raise Refused(f'{what.upper()} is a whole number of weeks, 1 to 156')
        if self.look > self.weeks:
            raise Refused('LOOK (when you count what came) cannot be after WEEKS (how long the money is counted)')
        if not isinstance(self.numbers, dict) or not self.numbers or \
                not all(isinstance(v, Number) for v in self.numbers.values()):
            raise Refused('NUMBERS holds every number the model uses, each made with weekly, amounts, share, exact, '
                          'outside or guess')
        if not callable(self.week):
            raise Refused('the model needs its def week(t, way, n, luck, s)')
        self.read = set()

    def levels(self, play):
        """This play's true level of each number: one draw from its range."""
        return {k: v.sample(Random(f'level {k} {play}')) for k, v in self.numbers.items()}

    def middles(self):
        return {k: v.middle for k, v in self.numbers.items()}

    def run(self, way, weeks, play, levels, series='a'):
        """One play of one way: a list of what each week returned."""
        luck, s, out = Luck(series, play), State(), []
        for t in range(1, weeks + 1):
            luck.t, luck.used, s.__dict__['_t'] = t, {}, t
            try:
                got = self.week(t, way, Numbers(self.numbers, levels, luck, self.read), luck, s)
            except Refused as e:
                raise Refused(f'week {t}, "{way}": {e}')
            except Exception as e:
                raise Refused(f'week {t}, "{way}": {type(e).__name__}: {e}{_line(e, self.name)}')
            if not isinstance(got, dict) or 'brings' not in got or 'costs' not in got or self.measure not in got:
                raise Refused(f"week() must return dict(brings=..., costs=..., {self.measure}=...) every week, "
                              f"with any other counts you like")
            for k, v in got.items():
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v):
                    raise Refused(f'week {t}, "{way}": {k} came out as {v!r}')
            out.append(got)
        return out

    def play(self, plays=PLAYS):
        """{way: {key: [running totals by week, one list a play]}} and the levels drawn."""
        ways, drawn = [self.nothing, *self.ways], [self.levels(i) for i in range(plays)]
        book = {}
        for way in ways:
            rows = [self.run(way, self.weeks, i, drawn[i]) for i in range(plays)]
            keys = list(rows[0][0])
            if any(set(w) != set(keys) for r in rows[:50] for w in r):
                raise Refused('week() must return the same names every week and in every way')
            book[way] = {k: [_running(r, k) for r in rows] for k in keys}
            if set(book[way]) != set(book[ways[0]]):
                raise Refused('week() must return the same names every week and in every way')
        return book, drawn


def _running(weeks, key):
    total, out = 0, []
    for w in weeks:
        total += w[key]
        out.append(total)
    return out


def _line(e, name):
    tb, line = e.__traceback__, getattr(e, 'lineno', None)
    while tb:
        if tb.tb_frame.f_code.co_filename == name:
            line = tb.tb_lineno
        tb = tb.tb_next
    return f' ({name} line {line})' if line else ''
