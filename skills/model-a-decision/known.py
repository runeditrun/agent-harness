"""The numbers a forecast stands on: counted here, from outside, guessed, or exact. Each knows its low, middle and high."""
from math import exp, log, sqrt
from random import Random
from statistics import NormalDist, mean, variance

Z = NormalDist()
EDGE = 1.2816        # low and high are the 1-in-10 edges
# How far a level moves by itself from one quarter to the next. Set on played companies, not on real ones.
DRIFT = 0.30         # counts of people and their rates
MONEY_DRIFT = 0.15   # money a week, or an average price
OUTSIDE_PEOPLE = 30  # another firm's rate weighs at most like this many of our own people


class Refused(Exception):
    """Something in the model the manager has to put right; the words say what."""


class Number:
    def __init__(self, kind, source, sample, exact=False, spread=0.0, share=False, low=None, middle=None, high=None,
                 seen='', find=''):
        if not isinstance(source, str) or len(source.strip()) < 3:
            raise Refused(f'every number needs its source in words (a {kind} one has none)')
        self.kind, self.source, self.sample, self.exact = kind, source.strip(), sample, exact
        self.spread, self.share, self.seen, self.find = spread, share, seen, str(find).strip()
        if low is None:
            draws = sorted(sample(Random(f'edges {i}')) for i in range(4001))
            low, middle, high = draws[400], draws[2000], draws[3600]
        self.low, self.middle, self.high = low, middle, high

    def this_week(self, level, z):
        """The level with this week's own scatter around it."""
        return level * exp(self.spread * z - self.spread ** 2 / 2) if self.spread else level


def _real(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) == float('inf'):
        raise Refused(f'{what} must be a number, not {v!r}')
    return float(v)


def _weeks(values, what):
    if not isinstance(values, (list, tuple)) or len(values) < 3:
        raise Refused(f'{what} needs at least 3 weeks in a list, one number a week, zeros included')
    x = [_real(v, what) for v in values]
    if min(x) < 0:
        raise Refused(f'{what} cannot hold a negative week')
    return x


def weekly(counts, source, find=''):
    """People or things counted week by week here: weekly([9, 6, 0, 8], "trials that ended, Nectar, 3-30 Nov")."""
    x = _weeks(counts, 'weekly()')
    if any(v != int(v) for v in x):
        raise Refused('weekly() counts whole people or things; use amounts() for money a week')
    n, m = len(x), mean(x)
    # Scatter beyond plain luck, held back towards plain luck when few weeks are known.
    over = max(1.0, ((variance(x) / m if m else 1.0) * (n - 1) + 4) / (n + 3))

    def sample(r):
        return r.gammavariate((sum(x) + 0.5) / over, over / n) * exp(r.gauss(0, DRIFT))
    return Number('counted', source, sample, spread=sqrt(log(1 + (over - 1) / m)) if m else 0.0, find=find,
                  seen=f'{int(sum(x))} in {n} weeks')


def amounts(values, source, find=''):
    """Money (or hours) counted week by week here: amounts([310, 275.5, 402], "card takings, Stripe, 3-23 Nov")."""
    x = _weeks(values, 'amounts()')
    n, m = len(x), mean(x)
    rel = sqrt(variance(x)) / m if m else 0.0

    def sample(r):
        t = r.gauss(0, 1) / sqrt(r.gammavariate((n - 1) / 2, 2) / (n - 1))   # few weeks known: longer tails
        return m * exp(max(-2.0, min(2.0, t * rel / sqrt(n))) + r.gauss(0, MONEY_DRIFT))
    return Number('counted', source, sample, spread=sqrt(log(1 + rel * rel)), find=find, seen=f'{n} weeks')


def share(part, of, source, outside=None, find=''):
    """part of `of` people did it here: share(6, 71, "ended trials that paid, Nectar, Oct-Dec").
    With few people counted, add other firms' range: outside=(0.04, 0.18), and name it in the source."""
    k, n = _real(part, 'share()'), _real(of, 'share()')
    if not 0 <= k <= n or n < 1:
        raise Refused('share(part, of) needs 0 <= part <= of, and at least one person')
    a, b = 0.5, 0.5
    if outside is not None:
        lo, hi = (_real(v, 'outside=') for v in outside)
        if not 0 < lo < hi < 1:
            raise Refused('outside=(low, high) are shares between 0 and 1, low first')
        mid, sd = (lo + hi) / 2, (hi - lo) / (2 * EDGE)
        people = min(OUTSIDE_PEOPLE, max(1.0, mid * (1 - mid) / sd ** 2 - 1))
        a, b = mid * people, (1 - mid) * people

    def sample(r):
        p = r.betavariate(a + k, b + n - k)
        if not 0 < p < 1:
            return p
        return 1 / (1 + (1 - p) / p * exp(-r.gauss(0, DRIFT)))
    return Number('counted', source, sample, share=True, find=find, seen=f'{int(k)} of {int(n)}')


def exact(value, source, find=''):
    """Known and not in doubt: a price on the page, customers paying today."""
    v = _real(value, 'exact()')
    return Number('exact', source, lambda r: v, exact=True, low=v, middle=v, high=v, find=find)


def _three(kind, low, middle, high, source, find):
    lo, mid, hi = (_real(v, f'{kind}()') for v in (low, middle, high))
    if not lo < mid < hi:
        raise Refused(f'{kind}(low, middle, high) must rise: got {low}, {middle}, {high}')
    is_share = 0 < lo and hi < 1
    if is_share:
        to, back = (lambda v: log(v / (1 - v))), (lambda v: 1 / (1 + exp(-v)))
    elif lo > 0:
        to, back = log, exp
    else:
        to, back = (lambda v: v), ((lambda v: max(0.0, v)) if lo == 0 else (lambda v: v))
    down, up, at = (to(mid) - to(lo)) / EDGE, (to(hi) - to(mid)) / EDGE, to(mid)

    def sample(r):
        z = r.gauss(0, 1)
        return back(at + z * (down if z < 0 else up))
    return Number(kind, source, sample, share=is_share, low=lo, middle=mid, high=hi, find=find)


def outside(low, middle, high, source, find=''):
    """Another firm's or a published figure. Name where it is from."""
    return _three('outside', low, middle, high, source, find)


def guess(low, middle, high, source, find=''):
    """Nobody has counted it. Low and high: you would be surprised, one time in ten each, to be under or over."""
    return _three('guess', low, middle, high, source, find)


HELPERS = dict(weekly=weekly, amounts=amounts, share=share, exact=exact, outside=outside, guess=guess)
