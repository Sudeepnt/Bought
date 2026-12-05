"""Social posting for Bought: plan the day's posts from the live issue, post them, read back the numbers, learn what works.

compose.py   the day's posts from the issue (rules, never rewritten claims: headline and dek as published)
platforms.py one small adapter per network (Bluesky, Telegram, Discord, X, LinkedIn): post and read metrics
store.py     the tables in the desk database (posts, metric snapshots, clicks, settings)
learn.py     features per post, scores, what goes up and what falls; writes learnings.json and learnings.txt
run.py       plan, post what is due, refresh metrics, learn; the server's clock and `python -m pipeline social` call these
A network with no key is simply waiting: its posts stay planned and show on the desk page as "needs keys".
"""
