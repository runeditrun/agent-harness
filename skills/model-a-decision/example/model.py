# A worked example: an invented window cleaner decides whether to remind last year's customers.
DECISION = "Should we remind last year's customers that their windows are due?"
MONEY = "USD"
START = "2027-03-01"
WEEKS = 26
LOOK = 8
MEASURE = "returned"
NOTHING = "wait for them to ring"
WAYS = ["a postcard", "a postcard with 15 dollars off"]
ADVICE = """Send the plain postcard to all 140. It costs 189 dollars and pays for itself if 3 people come who would not have rung.

The numbers cannot promise that, and our list is too short to ever show it for sure. So choose by cost, and this is small.
Money off is no better, so keep the 15 dollars.

# The card

> Your windows were last done in spring. Shall we come again? Ring or text and we will find you a day.

# When we stop

- 26 April: ask everyone who came back whether it was the card. If fewer than 3 say yes, we send no second one."""

NUMBERS = dict(
    past=exact(140, "customers of spring 2026 not booked since, job book, 20 Feb 2027"),
    # Those who come back by themselves are in every way; the card is only paid for those it adds.
    rings=weekly([2, 1, 3, 2, 0, 2, 1, 2, 3, 1], "past customers who rang unasked, job book, 10 weeks to 20 Feb 2027"),
    added=outside(0.005, 0.03, 0.08, "own customers who act on post 3 to 10% (yotru.com, count), less those who ring anyway"),
    coupon=guess(1.0, 1.15, 1.6, "how many times as many answer with money off", find="split the first 40 cards in two"),
    job=amounts([96, 88, 110, 92, 104, 99, 85, 120], "average job that week, job book, 8 weeks to 20 Feb 2027"),
    again=share(31, 88, "customers who booked a second time within 4 months, job book, 2026"),
    cost=exact(22, "fuel, soap and card fee for one job, February 2027 bills"),
    card=exact(1.35, "printing and post for one card, printer's quote, 18 Feb 2027"),
    room=exact(7, "jobs that still fit in a week, diary, March and April 2027"),
)


def week(t, way, n, luck, s):
    costs = 0
    if way != NOTHING and t == 1:
        costs += n.past * n.card
        lift = n.coupon if "off" in way else 1
        came = luck.some("answer the card", n.past, min(1, n.added * lift))
        for weeks, part in ((1, 0.5), (2, 0.3), (4, 0.2)):          # answers trickle in over a month
            s.later("answers", came * part, weeks)
    s.waiting += s.now("answers")
    alone = luck.count("ring by themselves", n.rings)
    seconds = s.now("again")
    carded = min(s.waiting, max(0, n.room - alone - seconds))       # full is full: the rest wait a week
    s.waiting -= carded
    jobs = alone + seconds + carded
    s.later("again", luck.some("book again", alone + carded, n.again), 13)
    off = 15 * carded if "off" in way else 0
    return dict(brings=jobs * n.job - off, costs=costs + jobs * n.cost, returned=alone + carded,
                people=n.past if costs and way != NOTHING and t == 1 else 0)
