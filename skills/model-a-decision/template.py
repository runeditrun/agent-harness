# One decision. Fill in the capitals and NUMBERS, then write week(): the steps from the act to money, as they go here.
# Run, from the company folder: python3 -I pack/skills/model-a-decision/decide.py play <this folder>

DECISION = ""                 # the question, in one plain sentence
MONEY = "USD"
START = "2027-01-04"          # the day the act would begin
WEEKS = 26                    # how long the money is counted
LOOK = 8                      # after how many weeks we count what came
MEASURE = "paid"              # the count we will look at then; one of the names week() returns
NOTHING = "do nothing"        # what goes on if we do not act
WAYS = ["first way", "second way"]      # one to four ways, in words
ADVICE = """"""                 # after you have played: what you would do and why, to the owner. It stands first on their page.
                              # Blank line: new paragraph. "# " a heading, "- " a list, "> " words that would be sent.

# Every number, each with where it is from. The low and high of a guess: under or over it one time in ten each.
#   weekly([9, 6, 0, 8], "what, where, dates")          counted here, week by week, zeros too
#   amounts([310, 275.5, 402], "...")                   money a week, counted here
#   share(6, 71, "...", outside=(0.04, 0.18))           6 of 71 people here; with few, add other firms' low and high
#   exact(29, "...")                                    known for sure
#   outside(0.03, 0.05, 0.08, "who measured it, when")  another firm's or a published figure
#   guess(0.02, 0.06, 0.20, "...", find="where we could count it")     nobody has counted it
NUMBERS = dict(
)


def week(t, way, n, luck, s):
    """Week t (1, 2, ...) under this way. Called for every week in turn; the same people and luck meet every way.
    n.name                             a number from NUMBERS, as it is in this play
    luck.count("arrive", n.arrive)     how many come this week, when that many come in a usual one
    luck.some("buy", people, n.buys)   how many of these people do it
    luck.size("order", 40, 160)        one order's size, 8 in 10 between the two
    s.paying                           anything to remember between weeks; 0 until you set it
    s.later("due", people, 2)          set aside; s.now("due") gives them back two weeks on
    luck.some("outage", 1, n.outage)   does it happen this week: 1 or 0
    What you return is added up over the weeks. For customers in all, return this week's change; for an average wait,
    return the hours and the people."""
    if t == 1:
        s.paying = 0
    acted = way != NOTHING
    return dict(brings=0, costs=0, paid=0, people=0)     # money in and out this week; your counts; people who met the act
