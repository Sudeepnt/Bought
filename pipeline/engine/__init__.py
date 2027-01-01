"""The Bought engine: learns from all readers together which kinds of story they care about, and picks by it.

  tuning.py    every number: weights, caps, sizes, half-life. Change them there and nowhere else.
  features.py  what is known about a story before it is published
  learn.py     reader facts -> a reward per story -> a small model (ridge regression, as in LinUCB)
  pick.py      score, 200 -> 65 -> 50 plus spares, category sizes, order. Pure functions, no files, no network.
  flow.py      files, settings and the daily preparation's calls
  page.py      the section on the admin page
  outside.py   ranking for social posts and advice for the collector, by the same model

Plain Python and statistics; no AI model. Setting `engine_mode` (desk.db): "on" (default since 1 January 2027) picks the paper; "shadow" only writes down
what it would have picked, in data/engine/. Source, date, duplicate and evidence checks always come before the score.

Where the ideas come from (formulas written here, no code copied):
  Li, Chu, Langford, Schapire, "A Contextual-Bandit Approach to Personalized News Article Recommendation" (arXiv 1003.0146):
  predict a new story from its features, with a lift for what is little known.
  xai-org/x-algorithm (Apache-2.0): a weighted sum over predicted actions, skips counting against, and a multiplier that
  decays to a floor for each further post by the same author (here: the same source or subject).
"""
