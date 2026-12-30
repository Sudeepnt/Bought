"""Load and validate config.yaml / sources.yaml."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PKG_DIR = Path(__file__).resolve().parent
SOURCE_TYPES = ("rss", "sitemap", "tldr", "hn_api", "github_rising", "x", "reddit", "bluesky")
POLLED_TYPES = ("rss", "sitemap", "tldr", "hn_api", "github_rising", "x", "reddit")   # bluesky is a stream (pipeline/stream/), not polled
ORIGINS = ("primary", "newsroom", "aggregator", "social", "tip")                      # canonical-link preference, strongest first
LANES = ("fast", "normal")
WATCH_LISTS = ("repos", "channels", "podcasts", "mastodon")                           # pipeline/watch/*.yaml, owner-editable
KEY_NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    name: str
    type: str
    url: str
    weight: int
    category: str
    image_rights: str = "use"          # use = its picture may go on its card; link_only = never (for a publisher who objects); free = also in videos (licensed)
    title_from_summary: bool = False   # a feed whose titles are bare product names: use "Name: tagline" as the headline
    always_on_brief: bool = False      # the whole feed is what we want, so it skips the keyword check (Product Hunt: every item is a launch)
    origin: str = "newsroom"           # primary (the source itself said it) | newsroom | aggregator | social | tip
    lane: str = "normal"               # fast: polled every few minutes by the light loop (funnel fast); normal: with the intake
    enabled: bool = True
    max_per_day: int = 0               # new stories a day from this source, 0 = no limit (firehoses like arXiv)
    keywords_required: bool = False    # an item must hit a brief.yaml keyword to be stored at all
    incident: bool = False             # a status page: only incidents that read as a real outage are kept
    watch: str = ""                    # one feed per entry of a watch list: url is a template with {} (pipeline/watch/)
    path_prefix: str = ""              # plain sitemaps (no news:title): only addresses under this path
    key_env: str = ""                  # the name of a key (env or the desk's key store) this source needs; never the key itself
    key_in: str = ""                   # how a key goes with each request: bearer | header:<Name> | query:<param>
    note: str = ""                     # for the desk: what this source is, its terms, why it is off

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")


@dataclass(frozen=True)
class Config:
    user_agent: str = "BoughtNewsBot/0.1"
    http_timeout_seconds: float = 15
    fetch_attempts: int = 3
    max_items_per_source: int = 60
    max_age_hours: float = 48
    filtered_size: int = 50
    slots: dict = field(default_factory=lambda: {"prime": 25, "cards": 25, "glance": 10})
    category_cap: float = 0.4
    category_balance_max_bonus: float = 2.0
    dedupe_jaccard: float = 0.7
    og_fallback: bool = True
    og_min_interval_seconds: float = 1.5
    og_max_per_source: int = 15
    ingest_reject_future: bool = False         # building a past date's issue: anything published after that date is left out
    # Phase 2a: audio for prime stories. tts_command reads the script on stdin and writes {wav}.
    media_enabled: bool = False
    tts_command: tuple = ()
    tts_timeout_seconds: float = 120
    tts_voices: tuple = ()                     # the newsroom's voices; the stories take turns ({voice} in tts_command)
    tts_speed: float = 1.0                     # {speed} for story audio (the podcast has podcast_speed)
    audio_base_url: str = "/media"
    media_time_budget_seconds: float = 900     # keeps a 30-min cron from overlapping itself
    media_max_attempts: int = 3
    script_max_chars: int = 600
    # The daily podcast: every story in one narrated episode (needs media_enabled for the TTS engine).
    podcast_enabled: bool = False
    podcast_stories: int = 50
    podcast_speed: float = 1.0
    podcast_gap_seconds: float = 0.7
    podcast_time_budget_seconds: float = 1500
    # Translations for the page's language picker. translate_command reads a JSON list on stdin and prints a JSON list
    # ({lang} is replaced by the language code); see translate_m2m.py. Locales are the picker's, e.g. hi-IN, es-ES, ar.
    translate_languages: tuple = ()
    translate_command: tuple = ()
    translate_timeout_seconds: float = 1800
    translate_time_budget_seconds: float = 3000
    # Badges on stories (see badges.py). Off by default; the "most" badges need engagement_file from the page's collector.
    badges_enabled: bool = False
    badges_exclusive_sources: tuple = ()
    badges_new_hours: float = 3
    badges_min_events: int = 30
    badges_max_per_type: int = 3           # AI / New go to the first few stories only, so badges stay special
    engagement_file: str = ""
    # The source -> video funnel (funnel/README.md). Videos are explainers drawn by code (pipeline/explainer/README.md).
    funnel_video_count: int = 5                # newspaper stories with video; other stories retain source-image cards
    funnel_time_budget_seconds: float = 5400   # a build stops starting new stories after this; rerun to continue
    funnel_publisher_images: bool = True       # the article's own picture on its card (never in a video). Each issue lists these in rights_review.json
    funnel_voices: tuple = ("af_heart", "am_michael", "bf_emma", "af_nova", "am_adam", "bf_isabella", "af_bella", "bm_george", "af_sky", "am_liam",
                            "af_kore", "bm_lewis", "af_jessica", "am_eric", "bf_lily", "af_river", "am_onyx", "bf_alice", "af_sarah", "bm_daniel")
    # jev: the model that decides which stories run and in which section. Empty = rules only. See funnel/contracts.py for what it may answer.
    funnel_evaluator_command: tuple = ()
    funnel_evaluator_version: str = "1"        # bump to ask again after changing the model or its prompt
    funnel_evaluator_max_candidates: int = 300 # the best stories by rule score; the rest are not sent
    funnel_evaluator_batch: int = 40
    funnel_evaluator_timeout_seconds: float = 300
    # The explainer engine (pipeline/explainer/). The only AI: one Claude Haiku call per story through the Batch API (the scene plan),
    # and the local Kokoro voice. No key, or the call fails: a plan made by rules, so a video is always possible.
    explainer_model: str = "claude-haiku-5-5"
    explainer_batch_wait_seconds: float = 5400     # how long a build waits for the overnight batch before using the rules' plan
    explainer_batch_poll_seconds: float = 30
    explainer_duration_s: tuple = (60, 90)         # what the plan aims for; the voice decides the real length
    explainer_scenes: tuple = (4, 7)
    explainer_fps: int = 30
    explainer_music_db: float = -27                # the music bed under the voice; it ducks further while someone speaks
    explainer_ratios: tuple = ("9x16", "16x9")
    explainer_source_images: bool = False          # a story's own (licensed: free or cleared) picture may appear in a video
    # the editor's paper file (pipeline/editorial/): the video format it plans to. Step 2 (3D) only changes these numbers.
    editorial_video_seconds: tuple = (60, 90)      # soft: outside it is a warning; over the top, optional scenes are dropped
    editorial_scenes: tuple = (4, 12)
    editorial_mix: dict = field(default_factory=lambda: {"explain2d": [40, 60], "image": [10, 25], "end_card": [3, 4]})
    editorial_min_seconds: dict = field(default_factory=lambda: {"explain2d": 4.0, "image": 2.5, "portrait": 3.0, "quote": 4.0, "end_card": 3.5})
    editorial_words_per_second: float = 2.5        # Kokoro at the funnel's speed, for the estimate before the voice is made
    explainer_tts_command: tuple = ()              # Kokoro reading many lines in one run (explainer/kokoro_lines.py); {voice} {speed}
    # Seeing it first (pipeline/signals.py, pipeline/adapters/, pipeline/stream/). Social posts are signals, never stories by themselves.
    fast_lane_minutes: float = 3                   # how often the light loop polls lane: fast sources (2 to 5)
    signal_keep_days: float = 7                    # a social post's snippet is kept this long, for clustering, then deleted
    signal_snippet_chars: int = 280
    trend_min_authors: int = 3                     # one account can't fake a trend
    velocity_bonus_max: float = 1.0                # the most a trend adds to a story's score (source weight x2 + freshness go to 15)
    social_titles_per_run: int = 30               # article pages opened per fast run to title what social posts link to
    hn_early_points: int = 30                      # Hacker News API: points within the first hn_early_hours
    hn_early_hours: float = 2
    github_rising_days: int = 3                    # repos created in the last N days ...
    github_rising_stars_per_day: float = 100       # ... gaining at least this many stars a day
    x_price_per_read_usd: float = 0.005            # X's pay-per-use price per post read (docs.x.com pricing, checked 2026-12-30); X dedupes a post within a UTC day
    x_price_per_user_usd: float = 0.010            # and per account looked up (once per account: the id is kept)


def expand_arg(arg: str) -> str:
    """Commands name their tools as ~/... or $BOUGHT_HOME/..., so one config.yaml works on a laptop and on the server.
    {wav}, {lang} and the other placeholders are left for the step that runs the command."""
    arg = re.sub(r"\$(\w+)|\$\{(\w+)\}", lambda m: os.environ.get(m.group(1) or m.group(2), DEFAULTS.get(m.group(1) or m.group(2), m.group(0))), arg)
    return os.path.expanduser(arg) if arg.startswith("~") else arg


DEFAULTS = {"BOUGHT_HOME": os.path.expanduser("~/.cache/bought")}


def load_config(path=None) -> Config:
    path = Path(path) if path else PKG_DIR / "config.yaml"
    raw = yaml.safe_load(path.read_text()) or {}
    unknown = set(raw) - set(Config.__dataclass_fields__)
    if unknown:
        raise ConfigError(f"unknown config keys: {sorted(unknown)}")
    for key in ("tts_voices", "translate_languages", "funnel_voices"):
        if isinstance(raw.get(key), list):
            raw[key] = tuple(map(str, raw[key]))
    for key in ("tts_command", "translate_command", "funnel_evaluator_command", "explainer_tts_command"):
        if isinstance(raw.get(key), list):
            raw[key] = tuple(expand_arg(str(a)) for a in raw[key])
    if isinstance(raw.get("badges_exclusive_sources"), list):
        raw["badges_exclusive_sources"] = tuple(map(str, raw["badges_exclusive_sources"]))
    for key in ("explainer_duration_s", "explainer_scenes", "explainer_ratios", "editorial_video_seconds", "editorial_scenes"):
        if isinstance(raw.get(key), list):
            raw[key] = tuple(raw[key])
    cfg = Config(**raw)
    if set(cfg.slots) != {"prime", "cards", "glance"} or any(
        not isinstance(n, int) or n < 0 for n in cfg.slots.values()
    ):
        raise ConfigError("slots must define non-negative ints for prime, cards, glance")
    if not 0 < cfg.category_cap <= 1:
        raise ConfigError("category_cap must be in (0, 1]")
    if not set(cfg.explainer_ratios) <= {"9x16", "16x9"} or not cfg.explainer_ratios:
        raise ConfigError("explainer_ratios must be 9x16 and/or 16x9")
    if cfg.translate_languages and not cfg.translate_command:
        raise ConfigError("translate_languages needs translate_command")
    if cfg.podcast_enabled and not cfg.tts_command:
        raise ConfigError("podcast_enabled needs tts_command")
    if cfg.media_enabled and not cfg.tts_command:
        raise ConfigError("media_enabled needs tts_command")
    if not 2 <= cfg.fast_lane_minutes <= 5:
        raise ConfigError("fast_lane_minutes must be between 2 and 5")
    if not 0 < cfg.signal_keep_days <= 7 or not 0 < cfg.signal_snippet_chars <= 280:
        raise ConfigError("social snippets: at most 280 characters, kept at most 7 days")
    if cfg.trend_min_authors < 3:
        raise ConfigError("trend_min_authors must be at least 3")
    return cfg


SOURCE_FIELDS = tuple(Source.__dataclass_fields__)


def make_source(s: dict, i=0) -> Source:
    """One entry of a sources file (or of the desk's edits), checked. Raises ConfigError with what is wrong."""
    if not isinstance(s, dict):
        raise ConfigError(f"sources[{i}] must be a mapping")
    unknown = set(s) - set(SOURCE_FIELDS)
    if unknown:
        raise ConfigError(f"sources[{i}]: unknown fields {sorted(unknown)}")
    try:
        origin = str(s.get("origin", "newsroom")).strip().lower()
        src = Source(
            name=str(s["name"]).strip(), type=str(s["type"]).strip().lower(),
            url=str(s["url"]).strip(), weight=int(s["weight"]),
            category=str(s["category"]).strip(),
            image_rights=str(s.get("image_rights") or ("link_only" if origin in ("social", "tip") else "use")).strip(),
            title_from_summary=bool(s.get("title_from_summary", False)), always_on_brief=bool(s.get("always_on_brief", False)),
            origin=origin, lane=str(s.get("lane", "normal")).strip().lower(), enabled=bool(s.get("enabled", True)),
            max_per_day=int(s.get("max_per_day", 0) or 0), keywords_required=bool(s.get("keywords_required", False)),
            incident=bool(s.get("incident", False)), watch=str(s.get("watch", "") or "").strip(),
            path_prefix=str(s.get("path_prefix", "") or "").strip(), key_env=str(s.get("key_env", "") or "").strip(),
            key_in=str(s.get("key_in", "") or "").strip(), note=str(s.get("note", "") or "").strip()[:500],
        )
    except KeyError as e:
        raise ConfigError(f"sources[{i}] is missing {e}") from None
    except (TypeError, ValueError) as e:
        raise ConfigError(f"sources[{i}]: {e}") from None
    _check(src, i)
    return src


def _check(src: Source, i) -> None:
    if src.type not in SOURCE_TYPES:
        raise ConfigError(f"{src.name}: type must be one of {SOURCE_TYPES}")
    if src.origin not in ORIGINS:
        raise ConfigError(f"{src.name}: origin must be one of {ORIGINS}")
    if src.lane not in LANES:
        raise ConfigError(f"{src.name}: lane must be fast or normal")
    if src.image_rights not in ("use", "link_only", "free"):
        raise ConfigError(f"{src.name}: image_rights must be use, link_only or free")
    if src.origin in ("social", "tip") and src.image_rights != "link_only":
        raise ConfigError(f"{src.name}: social and tip sources never give pictures (image_rights: link_only)")
    if not 1 <= src.weight <= 5:
        raise ConfigError(f"{src.name}: weight must be 1-5")
    if src.max_per_day < 0:
        raise ConfigError(f"{src.name}: max_per_day must be 0 (no limit) or more")
    if src.watch and src.watch not in WATCH_LISTS:
        raise ConfigError(f"{src.name}: watch must be one of {WATCH_LISTS}")
    if src.watch and "{}" not in src.url:
        raise ConfigError(f"{src.name}: a watch-list source needs {{}} in its url for each entry")
    if src.key_env and not KEY_NAME.match(src.key_env):
        raise ConfigError(f"{src.name}: key_env is a name like GITHUB_TOKEN (capitals, digits, _), never the key itself")
    if src.key_in and not (src.key_in == "bearer" or re.match(r"^(header|query):[A-Za-z0-9_-]{1,60}$", src.key_in)):
        raise ConfigError(f"{src.name}: key_in must be bearer, header:<Name> or query:<param>")
    if src.key_in and not src.key_env:
        raise ConfigError(f"{src.name}: key_in needs key_env")
    url_ok = src.url.startswith(("http://", "https://")) or (src.watch and src.url == "{}") or (src.type == "bluesky" and src.url.startswith("wss://"))
    if not src.name or len(src.name) > 80 or not src.category or not url_ok:
        raise ConfigError(f"sources[{i}]: name (up to 80 characters), category and an http(s) url are required")


def load_sources(path=None, edits=None) -> list:
    """edits: the desk's changes on top of the file (pipeline/sourcelist.py), {name: dict or None (removed)} plus new names."""
    path = Path(path) if path else PKG_DIR / "sources.yaml"
    raw = yaml.safe_load(path.read_text()) or {}
    entries = list(raw.get("sources") or [])
    if edits:
        in_file = {e.get("name") for e in entries if isinstance(e, dict)}
        entries = [({**e, **edits[e.get("name")]} if edits[e.get("name")] else None) if isinstance(e, dict) and e.get("name") in edits else e for e in entries]
        entries = [e for e in entries if e is not None] + [v for k, v in edits.items() if v and k not in in_file]
    out, seen = [], set()
    for i, s in enumerate(entries):
        src = make_source(s, i)
        if src.name in seen:
            raise ConfigError(f"duplicate source name: {src.name}")
        seen.add(src.name)
        out.append(src)
    return out
