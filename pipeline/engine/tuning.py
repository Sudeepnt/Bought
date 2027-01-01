"""Every number of the engine, in one place."""

# ---------- the funnel ----------
BUCKET = 200                 # stories whose original pages are checked first
PICK = 65                    # chosen and prepared: the paper plus the spares
PAPER = 50                   # never below edition_contract.MIN_PUBLIC_STORIES
FRONT = 30                   # the first 30 are the three films
BUCKET_MIN = 20              # places in the bucket kept for each category
MORE_PER_CATEGORY = 60       # further pages checked for a category that has too few stories after the bucket
MIN_PER_CATEGORY = 4         # default of the desk setting engine_min_per_category
MAX_PER_CATEGORY = 15
FILMS = (("Geopolitics",), ("Business", "Founders"), ("AI", "Technology", "Launches"))   # whose stories fill each film (roundup_selection)
FILM_STORIES = 10
FILM_FLOORS = {"Geopolitics": 7, "Business": 6, "Founders": 6}   # while the films are fixed to these subjects: six real geopolitics
                             # stories, ten company stories, and one of each left for the text sections. Empty it when the films change.
SIZE_STEP = 1                # a category's size moves by at most this much from one issue to the next
SIZE_GAIN = 0.6              # how strongly a category's interest pulls its size (one step of interest = up to 60% more than an even share)

# ---------- what readers do: how much each action says ----------
# Each action is compared with what is normal for that place in that issue (1.0 = normal), so the weights compare directly.
WEIGHTS = {"shares": 4.0, "comments": 4.0, "read": 3.0, "copied": 2.0, "likes": 1.5, "dwell": 1.0, "opens": 1.0, "source_clicks": 0.5, "skipped": -1.5}
ONE_VISITOR = {"read": 1800.0, "dwell": 120.0}   # the most one reader can add to a story in a day (analytics.py); 1 for everything counted
                             # in readers. A story is above normal only by what is left after taking one such visitor away.
COMMENTERS = 0.25            # of the readers who open the comments, at most this share is taken to have written (until writers are counted)
LIFT_CAP = 3.0               # three times the normal rate is the most one action can say
PRIOR_EVENTS = 2.0           # added to both what happened and what was expected: 1 share where 0.2 were expected is not a trend
PRIOR_READERS = 5.0          # the same for time: this many typical readers
POSITIONS = (1, 5, 10, 20, 30)   # places in the paper that are compared with each other: 1, 2-5, 6-10, 11-20, 21-30, 31+

# ---------- learning ----------
DAYS = 60
HALF_LIFE_DAYS = 14.0
POST_WEIGHT = 0.3            # one of our own posts with numbers counts this much, shared by the stories its film shows (a well-seen story counts up to 1)
HALF_SEEN = 50.0             # a story seen by this many readers counts half as much as one seen by very many
RIDGE = 6.0                  # pulls every feature toward "no difference": it takes about this many stories to believe half of an effect
MIN_STORIES = 3              # a topic, name or source is learned only from this many stories
MAX_FEATURES = 160
SHOW_STORIES = 5             # shown on the page only from this many stories
HALF_TRUST = 80.0            # evidence (well-seen recent stories, about 25 an issue) at which the engine has half its full say
FOLDS = 4                    # to test itself it keeps a quarter of the issues aside, four times
MIN_PROOF = 40               # fewer stories than this prove nothing
HALF_PROOF = 3.0             # its guesses must beat chance this clearly (in standard errors) for half its say

# ---------- the score ----------
# today's score (source trust x 2 + freshness 0..5 + trend 0..1) + trust x (interest + exploring)
INTEREST_POINTS = 2.0        # one step of interest = 2 points, about as much as one step of source trust and as today's scores
                             # differ between stories. It was 10 on a much smaller scale until 30 December: that moved nothing
INTEREST_CAP = 6.0           # never more than this either way
EXPLORE_POINTS = 1.5         # the most a completely unknown kind of story gains
REPEAT_DECAY = 0.88          # each further story from the same source or on the same subject counts a little less ...
REPEAT_FLOOR = 0.55          # ... down to this
FREE_SOURCE = 3              # the first stories of a source that are not discounted
FREE_SUBJECT = 2             # the same for a subject
