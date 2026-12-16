"""The paper file's checks: the ONE implementation, used in three places.

  - the desk's importer (pipeline/editorial/paper.py) calls check(briefing, paper);
  - the bundle's check_paper.py is this file plus a small main, written at export, so the editor runs the same code;
  - paper.schema.json in the bundle is build_schema(briefing), generated from the same briefing.

Standard library only (the editor runs it with a plain python). Nothing here touches the network or the disk.

What it does, in order:
  1. normalise (never changes facts or wording): Unicode NFC, trimmed and collapsed whitespace, tags stripped, ids that
     differ only in case fixed, ranks renumbered, a video on a story the owner did not pick removed, optional scenes
     dropped when the estimated length is over the limit;
  2. validate against the day's schema (closed vocabulary: every id is an enum, every text has a length limit);
  3. the editorial checks: paraphrase (no 7-word run from the source), numbers and dates against the source, plain text,
     image licences, the video rules, the theme recipe's palette and novelty rules;
  4. a report per story: ready, warning or needs_fix, with the exact reason. One bad story never blocks the others.

Hard errors are only things that would publish something wrong or unsafe. Everything else is a warning.
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import re
import unicodedata

CHECK_VERSION = "1"
PAPER = "bought-paper/1"
BRIEFING = "bought-briefing/1"

# ---------------------------------------------------------------- text: the same rules the explainer's plan checker uses

_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", " ": " "})


def norm(text) -> str:
    """For comparing only: NFKC, straight quotes and dashes, one space."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or "")).translate(_QUOTES)).strip()


NUM = re.compile(r"(?<![\w.])\d+(?:[.,:]\d+)*")
SPELLED = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
           "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
           "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100, "dozen": 12, "half": 0.5, "million": 1e6, "billion": 1e9, "trillion": 1e12}
SCALES = {"thousand", "million", "billion", "trillion", "hundred"}       # multipliers: "$2B" and "2 billion" are the same number
DATEWORDS = re.compile(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|January|February|March|April|May|June|July|August|"
                       r"September|October|November|December|yesterday|today|tomorrow|tonight|last week|next week|last year|next year)\b", re.I)
MONTHS = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)(?:[a-z]*)\.?\b", re.I)


def numbers(text) -> set:
    """Numbers in a text, normalised: "1,200" -> "1200", "7:08" stays, "4.20" -> "4.2". Spelled numbers count too."""
    t = norm(text)
    out = set()
    for m in NUM.finditer(t):
        s = m.group(0)
        if ":" in s:
            out.add(s.lstrip("0") or "0")
            continue
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s) else s.replace(",", ".")
        try:
            v = float(s)
            out.add(f"{v:g}" if v < 1e15 else s)
        except ValueError:
            out.add(s)
    for w in re.findall(r"[a-z]+", t.lower()):
        if w in SPELLED:
            out.add("w:" + w)
    return out


def source_numbers(texts) -> set:
    have = set()
    for t in texts:
        have |= numbers(t)
    for w, v in SPELLED.items():                      # "three" is fine when the source says 3, and the other way round
        if f"{v:g}" in have:
            have.add("w:" + w)
        if "w:" + w in have:
            have.add(f"{v:g}")
    return have


def strings(node, path="", skip=frozenset({"template", "object", "highlight", "arrows", "size", "state", "mode", "kind", "winner", "part"})):
    """Every string a reader sees or hears, with where it is."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            if k not in skip:
                yield from strings(v, f"{path}.{k}" if path else k, skip)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from strings(v, f"{path}[{i}]", skip)


def close(v: float, s: str) -> bool:
    try:
        x = float(s)
    except ValueError:
        return False
    return any(abs(v - x * k) < 1e-6 * max(1, abs(v)) for k in (1, 1e3, 1e6, 1e9, 1e12))


TAG = re.compile(r"<[^>]{0,200}>")
URL = re.compile(r"(https?://|www\.)\S+|\b[\w-]+\.(com|org|net|io|ai|co|dev|app|gov|edu)(/\S*)?\b", re.I)
MARKUP = re.compile(r"[<>]|&(lt|gt|amp|quot|#\d+);|\bjavascript:|\bon\w+=|\{\{|\}\}", re.I)


def clean(text) -> str:
    """The auto-normalisation for a reader text: NFC, no tags, one space. Wording and facts are untouched."""
    t = unicodedata.normalize("NFC", str(text))
    t = TAG.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def words(text) -> list:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", norm(text).lower().replace("'", "'"))


def longest_run(text, source_grams: dict) -> int:
    """The longest run of consecutive words in text that also appears, in order, in the source (5 to 7+; 0 below 5)."""
    w = words(text)
    best = 0
    for n in (7, 6, 5):
        grams = source_grams.get(n, set())
        if any(tuple(w[i:i + n]) in grams for i in range(len(w) - n + 1)):
            best = n
            break
    return best


def grams_of(text) -> dict:
    w = words(text)
    return {n: {tuple(w[i:i + n]) for i in range(len(w) - n + 1)} for n in (5, 6, 7)}


ALLEGATION = re.compile(r"\b(alleged(ly)?|accus\w*|charged|fraud\w*|scandal\w*|arrest\w*|lawsuits?|resign\w*|fired)\b", re.I)
ATTRIBUTION = re.compile(r"\b(according to|said|says|told|reported|reports|claims?|claimed|alleges?|alleged|filing|court|complaint|prosecutors?|police)\b", re.I)
NAME = re.compile(r"(?<![.!?:]\s)(?<!^)\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b")

# ---------------------------------------------------------------- colours (theme recipes)

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def luminance(h) -> float:
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def hue_bucket(h) -> int:
    r, g, b = _rgb(h)
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return -1 if sat < 0.12 or light < 0.06 or light > 0.96 else int(hue * 360 // 30) % 12     # -1: grey, it has no hue


def recipe_hash(recipe: dict) -> str:
    """The same as library/kit.cjs recipeHash: the recipe without its name, keys sorted, hex in lower case."""
    def sort(v):
        if isinstance(v, dict):
            return {k: sort(v[k]) for k in sorted(v)}
        if isinstance(v, list):
            return [sort(x) for x in v]
        if isinstance(v, str) and HEX.match(v):
            return v.lower()
        return v
    rest = {k: v for k, v in recipe.items() if k != "name"}
    return hashlib.sha256(json.dumps(sort(rest), separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


NOVELTY = ("background", "frame", "type", "caption", "card", "transition", "motion", "line_style", "fill")


def recipe_fields(recipe: dict) -> dict:
    """The 12 things two looks are compared on."""
    p = recipe.get("palette") or {}
    out = {k: recipe.get(k) for k in NOVELTY}
    out["layout"] = json.dumps(recipe.get("layout") or {}, sort_keys=True)
    out["bg_hue"] = hue_bucket(p["bg"]) if HEX.match(str(p.get("bg", ""))) else None
    out["accent_hue"] = hue_bucket(p["accent"]) if HEX.match(str(p.get("accent", ""))) else None
    return out


def differences(a: dict, b: dict) -> int:
    return sum(1 for k in a if a[k] != b.get(k))


def palette_errors(p: dict) -> list:
    errs = []
    for k in ("bg", "ink", "mute", "line", "accent", "accent2"):
        if not HEX.match(str(p.get(k, ""))):
            errs.append(f"palette.{k} must be a #rrggbb colour")
    if errs:
        return errs
    for k, need in (("ink", 4.5), ("mute", 3), ("accent", 3)):
        c = contrast(p[k], p["bg"])
        if c < need:
            errs.append(f"palette: {k} on bg has contrast {c:.2f}; it needs {need}")
    if abs(luminance(p["line"]) - luminance(p["bg"])) < 0.15:
        errs.append("palette: line is too close to bg to be seen (luminance difference under 0.15)")
    ha, hb = hue_bucket(p["accent"]), hue_bucket(p["accent2"])
    if ha == hb and abs(luminance(p["accent"]) - luminance(p["accent2"])) < 0.12:
        errs.append("palette: accent and accent2 are too alike to tell apart")
    return errs

# ---------------------------------------------------------------- limits (the paper's real UI)

# Lengths that fit the paper's card and reader layouts (public/styles.css clamps headlines on cards to 3-4 lines and the
# deks to 2-3; the longest real headlines in tests/fixtures/explainer/real_stories.json run about 180 characters
# before cleaning, 120 after). Template fields get their counts from their own declarations ("2-6 pairs", "up to 4").
LIMITS = {"kick": 22, "t": 120, "dek": 240, "gist_item": 150, "gist": 3, "body_item": 650, "body": 3, "why": 300,
          "narration": 420, "caption": 90, "field": 90, "note": 400, "name": 40}


def _count_from(description: str):
    d = str(description or "")
    m = re.search(r"(\d+)\s*-\s*(\d+)", d)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"up to (\d+)", d)
    return (0, int(m.group(1))) if m else (None, None)


def _limit_field(schema: dict) -> dict:
    """A template field's schema with item counts and text lengths, so the editor can't overflow the frame."""
    s = json.loads(json.dumps(schema))
    if s.get("type") == "string" and "enum" not in s and "const" not in s:
        s.setdefault("maxLength", LIMITS["field"])
        s.setdefault("minLength", 1)
    if s.get("type") == "array":
        lo, hi = _count_from(s.get("description"))
        if hi:
            s.setdefault("maxItems", hi)
            if lo:
                s.setdefault("minItems", lo)
        if isinstance(s.get("items"), dict):
            s["items"] = _limit_field(s["items"])
            if s["items"].get("type") == "array":              # pairs like [time, what happened]
                s["items"].setdefault("minItems", 2)
                s["items"].setdefault("maxItems", 2)
    if s.get("type") == "object":
        s["properties"] = {k: _limit_field(v) for k, v in (s.get("properties") or {}).items()}
    return s

# ---------------------------------------------------------------- the day's schema


def _string(n, lo=1):
    return {"type": "string", "minLength": lo, "maxLength": n}


def build_schema(briefing: dict) -> dict:
    """paper.schema.json for this briefing: every id an enum, every text a length."""
    cat = briefing.get("catalogue") or {}
    kit = cat.get("theme_kit") or {}
    opts = kit.get("options") or {}
    layout = briefing["paper_layout"]
    cfg = briefing.get("config") or {}
    lib_images = [i["id"] for i in cat.get("library_images", [])]
    portraits = [p["id"] for p in cat.get("portraits", [])]
    presets = [p["id"] for p in cat.get("presets", [])]
    moods = cat.get("music", ["standard"])
    defs = {}
    defs["recipe"] = {"type": "object", "additionalProperties": False,
                      "required": ["name", "palette", *NOVELTY, "layout"],
                      "properties": {"name": _string(LIMITS["name"], 3),
                                     "palette": {"type": "object", "additionalProperties": False, "required": ["bg", "ink", "mute", "line", "accent", "accent2"],
                                                 "properties": {k: {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"} for k in ("bg", "ink", "mute", "line", "accent", "accent2")}},
                                     **{k: {"type": "string", "enum": list(opts.get(k, []))} for k in NOVELTY},
                                     "layout": {"type": "object", "additionalProperties": False, "required": ["9x16", "16x9"],
                                                "properties": {r: {"type": "string", "enum": list((opts.get("layout") or {}).get(r, []))} for r in ("9x16", "16x9")}}}}
    theme = {"anyOf": [{"type": "object", "additionalProperties": False, "required": ["recipe"], "properties": {"recipe": {"$ref": "#/$defs/recipe"}}}]}
    if presets:
        theme["anyOf"].append({"type": "object", "additionalProperties": False, "required": ["preset"], "properties": {"preset": {"type": "string", "enum": presets}}})
    defs["theme"] = theme
    common = {"narration": _string(LIMITS["narration"]), "priority": {"type": "string", "enum": ["essential", "optional"]}}
    explain = []
    for t in cat.get("templates", []):
        if t["id"] == "end_card":
            continue
        data = {"type": "object", "additionalProperties": False, "required": list(t.get("required", [])),
                "properties": {k: _limit_field(v) for k, v in (t.get("fields") or {}).items()}}
        defs["tpl_" + t["id"]] = {"type": "object", "additionalProperties": False, "required": ["kind", "template", "data", "narration", "priority"],
                                  "properties": {"kind": {"const": "explain2d"}, "template": {"const": t["id"]}, "data": data, **common}}
        explain.append({"$ref": "#/$defs/tpl_" + t["id"]})
    motions = (cat.get("media") or {}).get("photo", {}).get("motions", ["push_in"])
    defs["portrait"] = {"type": "object", "additionalProperties": False, "required": ["kind", "id", "narration", "priority"],
                        "properties": {"kind": {"const": "portrait"}, "id": {"type": "string", "enum": portraits}, "caption": _string(LIMITS["caption"], 0), **common}}
    defs["end_card"] = {"type": "object", "additionalProperties": False, "required": ["kind"], "properties": {"kind": {"const": "end_card"}}}
    stories = []
    for n, st in enumerate(briefing["stories"]):
        sid = st["id"]
        quotes = [q["id"] for q in st.get("quote_candidates", [])]
        imgs = [i["id"] for i in st.get("images", [])]
        scene_kinds = [*explain, {"$ref": "#/$defs/end_card"}]
        if quotes:
            scene_kinds.append({"type": "object", "additionalProperties": False, "required": ["kind", "quote_id", "narration", "priority"],
                                "properties": {"kind": {"const": "quote"}, "quote_id": {"type": "string", "enum": quotes}, **common}})
        image_ids = []
        if imgs:
            image_ids.append({"type": "object", "additionalProperties": False, "required": ["kind", "source", "id", "motion", "narration", "priority"],
                              "properties": {"kind": {"const": "image"}, "source": {"const": "story"}, "id": {"type": "string", "enum": imgs},
                                             "motion": {"type": "string", "enum": motions}, "caption": _string(LIMITS["caption"], 0), **common}})
        if lib_images:
            image_ids.append({"type": "object", "additionalProperties": False, "required": ["kind", "source", "id", "motion", "narration", "priority"],
                              "properties": {"kind": {"const": "image"}, "source": {"const": "library"}, "id": {"type": "string", "enum": lib_images},
                                             "motion": {"type": "string", "enum": motions}, "caption": _string(LIMITS["caption"], 0), **common}})
        scene_kinds += image_ids
        if portraits:
            scene_kinds.append({"$ref": "#/$defs/portrait"})
        lo, hi = cfg.get("scenes", [4, 12])
        video = {"type": "object", "additionalProperties": False, "required": ["theme", "music", "scenes"],
                 "properties": {"theme": {"$ref": "#/$defs/theme"}, "music": {"type": "string", "enum": moods},
                                "scenes": {"type": "array", "minItems": lo, "maxItems": hi, "items": {"anyOf": scene_kinds}}}}
        card_ids = [{"type": "object", "additionalProperties": False, "required": ["use"], "properties": {"use": {"const": "none"}, "id": {"type": "string", "maxLength": 0}}}]
        if imgs:
            card_ids.append({"type": "object", "additionalProperties": False, "required": ["use", "id"], "properties": {"use": {"const": "source"}, "id": {"type": "string", "enum": imgs}}})
        if lib_images:
            card_ids.append({"type": "object", "additionalProperties": False, "required": ["use", "id"], "properties": {"use": {"const": "library"}, "id": {"type": "string", "enum": lib_images}}})
        defs[f"story_{n}"] = {
            "type": "object", "additionalProperties": False,
            "required": ["id", "section", "front", "rank", "kick", "t", "dek", "gist", "body", "why", "quote_ids", "card_image", "video"],
            "properties": {
                "id": {"const": sid},
                "section": {"type": "string", "enum": [s["id"] for s in layout["sections"]]},
                "front": {"enum": ["lead", "top", None]},
                "rank": {"type": "integer", "minimum": 1, "maximum": 999},
                "kick": _string(LIMITS["kick"]), "t": _string(LIMITS["t"], 8), "dek": _string(LIMITS["dek"], 0),
                "gist": {"type": "array", "maxItems": LIMITS["gist"], "items": _string(LIMITS["gist_item"])},
                "body": {"type": "array", "maxItems": LIMITS["body"], "items": _string(LIMITS["body_item"])},
                "why": _string(LIMITS["why"], 1),
                "geography": {"type": "array", "minItems": 1, "uniqueItems": True, "items": {
                    "type": "object", "additionalProperties": False, "required": ["kind", "label"],
                    "properties": {"kind": {"enum": ["country", "economy"]}, "label": _string(80)}}},
                "quote_ids": {"type": "array", "maxItems": 2, "items": {"type": "string", "enum": quotes}} if quotes else {"type": "array", "maxItems": 0},
                "card_image": {"anyOf": card_ids},
                "video": {"anyOf": [{"type": "null"}, video]} if st.get("video") else {"type": "null"},
            }}
        stories.append({"$ref": f"#/$defs/story_{n}"})
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema", "title": f"Bought paper file for {briefing['date']}",
        "type": "object", "additionalProperties": False, "required": ["format", "date", "briefing_sha", "stories", "library_requests", "notes_for_editor"],
        "properties": {
            "format": {"const": PAPER}, "date": {"const": briefing["date"]}, "briefing_sha": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            "stories": {"type": "array", "minItems": 1, "maxItems": len(stories), "items": {"anyOf": stories}},
            "library_requests": {"type": "array", "maxItems": 40, "items": {"type": "object", "additionalProperties": False, "required": ["type", "name", "why", "used_by", "used_instead"],
                                 "properties": {"type": {"type": "string", "enum": ["set3d", "object", "portrait", "image"]}, "name": _string(80), "why": _string(240),
                                                "used_by": {"type": "array", "items": {"type": "string", "enum": [s["id"] for s in briefing["stories"]]}}, "used_instead": _string(80, 0)}}},
            "notes_for_editor": {"type": "array", "maxItems": 60, "items": _string(LIMITS["note"])},
        },
        "$defs": defs,
    }

# ---------------------------------------------------------------- a small JSON Schema validator (the subset build_schema uses)

_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict, "array": list, "null": type(None)}


def _is(v, t) -> bool:
    if t in ("integer", "number") and isinstance(v, bool):
        return False
    if t == "integer" and isinstance(v, float):
        return v.is_integer()
    return isinstance(v, _TYPES[t])


def validate(value, schema: dict, root: dict = None, path: str = "") -> list:
    root = root or schema
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        return validate(value, root["$defs"][name], root, path)
    where = path or "the file"
    if "anyOf" in schema:
        branches = schema["anyOf"]
        resolved = [root["$defs"][b["$ref"].split("/")[-1]] if "$ref" in b else b for b in branches]
        typed = [r for r in resolved if "type" not in r or any(_is(value, x) for x in (r["type"] if isinstance(r["type"], list) else [r["type"]]))]
        resolved = typed or resolved                          # a video object is checked as a video, not reported as "must be null"
        # a discriminator: branches that fix a value (kind, template, source, use, id) are matched on it, for a clear error
        if isinstance(value, dict):
            # narrow step by step (kind, then template, source, use, id): each key that every remaining branch fixes
            fit, used = resolved, False
            for k in ("kind", "template", "source", "use", "id"):
                objs = [r for r in fit if r.get("type") == "object"]
                if not objs or not all("const" in ((r.get("properties") or {}).get(k) or {}) for r in objs):
                    continue
                used = True
                left = [r for r in objs if r["properties"][k]["const"] == value.get(k)]
                if not left:
                    allowed = sorted({str(r["properties"][k]["const"]) for r in objs})
                    return [f"{where}: {k} {json.dumps(value.get(k))} is not allowed here (allowed: {', '.join(allowed)})"]
                fit = left
            if used and len(fit) == 1:
                return validate(value, fit[0], root, path)
            resolved = fit
        errs = []
        for r in resolved:
            e = validate(value, r, root, path)
            if not e:
                return []
            errs.append(e)
        return min(errs, key=len) if errs else [f"{where}: does not match"]
    if "const" in schema and value != schema["const"]:
        return [f"{where} must be {json.dumps(schema['const'])}"]
    if "enum" in schema and value not in schema["enum"]:
        shown = [json.dumps(x) for x in schema["enum"]][:12]
        more = f" and {len(schema['enum']) - 12} more" if len(schema["enum"]) > 12 else ""
        return [f"{where}: {json.dumps(value)} is not one of {', '.join(shown)}{more}" if schema["enum"] else f"{where}: nothing is available to choose here"]
    t = schema.get("type")
    if t and not any(_is(value, x) for x in (t if isinstance(t, list) else [t])):
        return [f"{where} must be {t if isinstance(t, str) else ' or '.join(t)}"]
    errs = []
    if isinstance(value, str):
        if len(value) > schema.get("maxLength", 10 ** 9):
            errs.append(f"{where} is {len(value)} characters; the most is {schema['maxLength']}")
        if len(value) < schema.get("minLength", 0):
            errs.append(f"{where} is empty or too short" if schema["minLength"] > len(value) else "")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{where}: {json.dumps(value)} is not in the right form")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{where} must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errs.append(f"{where} must be at most {schema['maximum']}")
    if isinstance(value, list):
        if len(value) > schema.get("maxItems", 10 ** 9):
            errs.append(f"{where} has {len(value)} items; the most is {schema['maxItems']}")
        if len(value) < schema.get("minItems", 0):
            errs.append(f"{where} has {len(value)} items; it needs at least {schema['minItems']}")
        if isinstance(schema.get("items"), dict):
            for i, v in enumerate(value):
                errs += validate(v, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for k in schema.get("required", []):
            if k not in value:
                errs.append(f"{where} needs {k}")
        for k, v in value.items():
            if k in props:
                errs += validate(v, props[k], root, f"{path}.{k}" if path else k)
            elif schema.get("additionalProperties") is False:
                errs.append(f"{where} has no field {k!r}")
    return [e for e in errs if e]

# ---------------------------------------------------------------- normalise


def _walk_text(node, fn, skip=("id", "section", "front", "kind", "template", "source", "use", "quote_id", "quote_ids", "priority", "motion", "music",
                                "preset", "type", "used_by", "palette", "layout", "format", "date", "briefing_sha", "object", "highlight", "arrows",
                                "part", "size", "state", "mode", "winner")):
    if isinstance(node, dict):
        return {k: (v if k in skip or k in NOVELTY else _walk_text(v, fn, skip)) for k, v in node.items()}
    if isinstance(node, list):
        return [_walk_text(v, fn, skip) for v in node]
    if isinstance(node, str):
        return fn(node)
    return node


def estimate_seconds(video: dict, cfg: dict) -> float:
    wps = float(cfg.get("words_per_second", 2.5))
    least = cfg.get("min_seconds", {})
    total = 0.0
    for sc in video.get("scenes", []):
        if not isinstance(sc, dict):
            continue
        kind = sc.get("kind")
        spoken = len(str(sc.get("narration", "")).split()) / wps
        total += max(spoken, float(least.get(kind, 3.5 if kind == "end_card" else 2.5)))
    return round(total, 1)


def normalize(briefing: dict, paper: dict) -> tuple:
    """(paper, fixes). Safe, deterministic changes only."""
    fixes = []
    if not isinstance(paper, dict):
        return paper, fixes
    paper = json.loads(json.dumps(paper))
    known = {s["id"].lower(): s["id"] for s in briefing.get("stories", [])}
    sections = {s["id"].lower(): s["id"] for s in briefing["paper_layout"]["sections"]}
    sections.update({s["name"].lower(): s["id"] for s in briefing["paper_layout"]["sections"]})
    cfg = briefing.get("config") or {}
    video_ok = {s["id"]: bool(s.get("video")) for s in briefing.get("stories", [])}
    stories = paper.get("stories") if isinstance(paper.get("stories"), list) else []
    for st in stories:
        if not isinstance(st, dict):
            continue
        sid = st.get("id")
        if isinstance(sid, str) and sid not in video_ok and sid.lower() in known:
            st["id"] = known[sid.lower()]
            fixes.append((st["id"], f"id {sid!r} written as {st['id']!r}"))
        sec = st.get("section")
        if isinstance(sec, str) and sec.lower() in sections and sections[sec.lower()] != sec:
            st["section"] = sections[sec.lower()]
            fixes.append((st.get("id"), f"section {sec!r} written as {st['section']!r}"))
        before = json.dumps(st, ensure_ascii=False)
        cleaned = _walk_text(st, clean)
        if json.dumps(cleaned, ensure_ascii=False) != before:
            st.clear()
            st.update(cleaned)
            fixes.append((st.get("id"), "spaces, Unicode or tags tidied"))
        if st.get("video") and not video_ok.get(st.get("id"), True):
            st["video"] = None
            fixes.append((st.get("id"), "the owner did not choose a video for this story, so its video plan was removed"))
        vid = st.get("video")
        if isinstance(vid, dict) and isinstance(vid.get("scenes"), list):
            hi = float((cfg.get("video_seconds") or [60, 90])[1])
            while estimate_seconds(vid, cfg) > hi:
                drop = next((i for i in range(len(vid["scenes"]) - 1, -1, -1) if isinstance(vid["scenes"][i], dict) and vid["scenes"][i].get("priority") == "optional"), None)
                if drop is None:
                    break
                vid["scenes"].pop(drop)
                fixes.append((st.get("id"), f"optional scene {drop + 1} dropped so the video fits {hi:g} s"))
    # ranks: 1, 2, 3 ... within each section, and among the tops; gaps and ties renumbered, the file's order breaks ties
    def renumber(group, label):
        order = sorted(group, key=lambda x: (x[1].get("rank") if isinstance(x[1].get("rank"), int) else 999, x[0]))
        for n, (_, st) in enumerate(order, 1):
            if st.get("rank") != n:
                fixes.append((st.get("id"), f"rank {st.get('rank')} renumbered to {n} in {label}"))
                st["rank"] = n
    good = [(i, s) for i, s in enumerate(stories) if isinstance(s, dict)]
    for sec in {s.get("section") for _, s in good if not s.get("front")}:
        renumber([x for x in good if x[1].get("section") == sec and not x[1].get("front")], sec)
    renumber([x for x in good if x[1].get("front") == "top"], "the top stories")
    return paper, fixes

# ---------------------------------------------------------------- the checks


def _source_text(st: dict) -> str:
    return " \n ".join([st.get("title_original", ""), st.get("text_excerpt", ""), st.get("summary", "")] + [q.get("text", "") for q in st.get("quote_candidates", [])])


def _allowed_numbers(st: dict, briefing: dict) -> set:
    facts = st.get("facts") or {}
    texts = [_source_text(st)] + [str(x) for k in ("numbers", "dates") for x in facts.get(k, [])]
    texts += [f"{r.get('date', '')} {r.get('headline', '')}" for r in st.get("related_past", [])]
    have = source_numbers(texts)
    return have


def _months(text) -> set:
    return {m.group(1).lower()[:3] for m in MONTHS.finditer(norm(text))}


def check_recipe(recipe: dict, sid: str, history: list, others: list, names_used: set) -> tuple:
    """(errors, warnings) for one recipe against the last 14 issues and the other videos of this issue."""
    errs, warns = [], []
    errs += palette_errors(recipe.get("palette") or {})
    name = str(recipe.get("name", "")).strip()
    if not name:
        errs.append("theme recipe needs a name")
    elif name.lower() in names_used:
        errs.append(f"theme name {name!r} was used before; give it a new name")
    h = recipe_hash(recipe)
    mine = recipe_fields(recipe)
    for past in history:
        if past.get("hash") == h:
            errs.append(f"theme recipe repeats {past.get('name')!r} from {past.get('date')} exactly")
            continue
        if past.get("fields") and differences(mine, past["fields"]) < 4:
            errs.append(f"theme recipe is too close to {past.get('name')!r} from {past.get('date')}: change at least 4 of background, frame, type, caption, card, "
                        f"transition, motion, line style, fill, layout, background hue, accent hue (now {differences(mine, past['fields'])} differ)")
    for other_id, other in others:
        if recipe_hash(other) == h:
            errs.append(f"theme recipe is the same as story {other_id}'s")
        elif differences(mine, recipe_fields(other)) < 4:
            errs.append(f"theme recipe is too close to story {other_id}'s in this issue (only {differences(mine, recipe_fields(other))} of 12 differ; at least 4 must)")
    return errs, warns


def check(briefing: dict, paper) -> dict:
    """The report for one paper file (or a merged set of files) against its briefing."""
    report = {"format": "bought-check/1", "version": CHECK_VERSION, "ok": False, "issue": {"errors": [], "warnings": []}, "stories": {}, "missing": [],
              "themes": {"new": 0, "preset": 0, "videos": 0}, "fixes": [], "seconds": {}}
    issue = report["issue"]
    if not isinstance(paper, dict):
        issue["errors"].append("the file is not a JSON object")
        return report
    paper, fixes = normalize(briefing, paper)
    report["paper"] = paper
    report["fixes"] = [f"{sid}: {msg}" if sid else msg for sid, msg in fixes]
    if paper.get("format") != PAPER:
        issue["errors"].append(f"format must be {PAPER!r}")
    if paper.get("date") != briefing.get("date"):
        issue["errors"].append(f"date must be {briefing.get('date')!r} (the briefing's date)")
    shas = {briefing.get("sha")} | set(briefing.get("accepted_shas") or [])
    if paper.get("briefing_sha") not in shas - {None}:
        issue["errors"].append("briefing_sha does not match this briefing: copy it from the briefing's \"sha\" field")
    schema = build_schema(briefing)
    top = {k: v for k, v in paper.items() if k != "stories"}
    top["stories"] = []
    for e in validate(top, {**schema, "properties": {**schema["properties"], "stories": {"type": "array"}}}, schema):
        issue["errors"].append(e)
    if not isinstance(paper.get("stories"), list):
        issue["errors"].append("stories must be a list")
        return report
    by_id = {s["id"]: (n, s) for n, s in enumerate(briefing["stories"])}
    cat = briefing.get("catalogue") or {}
    objects = {o["id"]: set(o.get("parts", [])) for o in cat.get("drawings", [])}
    images = {}
    for s in briefing["stories"]:
        for im in s.get("images", []):
            images[im["id"]] = im
    cfg = briefing.get("config") or {}
    hist = briefing.get("history") or {}
    past = hist.get("recipes", [])
    names_used = {str(x).lower() for x in hist.get("theme_names", [])}
    presets_recent = set(hist.get("presets_used_30d", []))
    seen, recipes, presets = set(), [], []
    for st in paper["stories"]:
        if not isinstance(st, dict) or not isinstance(st.get("id"), str):
            issue["errors"].append("every story needs an id")
            continue
        sid = st["id"]
        r = report["stories"].setdefault(sid, {"status": "ready", "errors": [], "warnings": [], "fixes": [m for i, m in fixes if i == sid]})
        if sid not in by_id:
            issue["errors"].append(f"story {sid!r} is not in the briefing")
            r["errors"].append("this id is not in the briefing")
            continue
        if sid in seen:
            r["errors"].append("this story appears twice in the file")
            continue
        seen.add(sid)
        n, src = by_id[sid]
        r["errors"] += [e.replace("the file", "the story", 1) for e in validate(st, schema["$defs"][f"story_{n}"], schema, "")]
        text = _source_text(src)
        grams = grams_of(text)
        have = _allowed_numbers(src, briefing)
        months = _months(text + " " + " ".join(str(x) for x in (src.get("facts") or {}).get("dates", [])) + " " + " ".join(x.get("date", "") for x in src.get("related_past", [])))
        joined = norm(text).lower()
        reader = [(k, st.get(k)) for k in ("kick", "t", "dek", "why")] + [(f"gist[{i}]", x) for i, x in enumerate(st.get("gist") or [])] + [(f"body[{i}]", x) for i, x in enumerate(st.get("body") or [])]
        vid = st.get("video") if isinstance(st.get("video"), dict) else None
        spoken = []
        if vid:
            for i, sc in enumerate(vid.get("scenes") or []):
                if isinstance(sc, dict):
                    for path, s in strings({k: v for k, v in sc.items() if k not in ("kind", "template", "source", "id", "quote_id", "priority", "motion")}):
                        spoken.append((f"scene {i + 1} {path}", s))
        for where, value in reader + spoken:
            if not isinstance(value, str) or not value:
                continue
            if URL.search(value) or MARKUP.search(value):
                r["errors"].append(f"{where}: plain text only (no links, tags or markup): {value[:60]!r}")
            run = longest_run(value, grams)
            if run >= 7:
                r["errors"].append(f"{where}: 7 or more words in a row are the source's own; say it in your own words")
            elif run >= 5:
                r["warnings"].append(f"{where}: {run} words in a row match the source; consider rewording")
            for num in numbers(value) - have:
                if num.removeprefix("w:") in SCALES:
                    continue
                r["errors"].append(f"{where}: {num.removeprefix('w:')!r} is not in the source")
            for d in DATEWORDS.findall(value):
                word = d.lower()
                mon = word[:3] if word[:3] in {"jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"} and len(word) > 3 else None
                if mon and mon in months:
                    continue
                if word not in joined:
                    r["errors"].append(f"{where}: says {d!r}, which is not in the source")
            for name in NAME.findall(value):
                if name.lower() not in joined and name.split()[-1].lower() not in joined:
                    r["warnings"].append(f"{where}: {name!r} is not named in the source")
            if ALLEGATION.search(value) and not ATTRIBUTION.search(value):
                r["warnings"].append(f"{where}: an allegation word with no attribution nearby (\"according to…\", \"X said…\")")
        ci = st.get("card_image") if isinstance(st.get("card_image"), dict) else {}
        if ci.get("use") == "source" and ci.get("id") in images and ci["id"] not in {i["id"] for i in src.get("images", [])}:
            r["errors"].append("card_image: that picture belongs to another story")
        if src.get("video") and st.get("video") is None:
            r["warnings"].append("the owner chose a video for this story but there is no plan: it will use the rules' plan")
        if vid:
            report["themes"]["videos"] += 1
            scenes = [sc for sc in vid.get("scenes") or [] if isinstance(sc, dict)]
            if scenes and scenes[-1].get("kind") != "end_card":
                r["errors"].append("the last scene must be end_card")
            if any(sc.get("kind") == "end_card" for sc in scenes[:-1]):
                r["errors"].append("end_card can only be the last scene")
            if scenes and not (scenes[0].get("kind") == "explain2d" and scenes[0].get("template") in ("kinetic_type", "object")):
                r["warnings"].append("the first scene should be the hook: kinetic_type or object, with the headline")
            run_key, run_len, img_run, used_imgs = None, 0, 0, []
            for i, sc in enumerate(scenes):
                key = sc.get("template") if sc.get("kind") == "explain2d" else sc.get("kind")
                run_len = run_len + 1 if key == run_key else 1
                run_key = key
                if run_len == 3:
                    r["warnings"].append(f"scene {i + 1}: three {key} scenes in a row")
                img_run = img_run + 1 if sc.get("kind") == "image" else 0
                if img_run == 3:
                    r["warnings"].append(f"scene {i + 1}: more than 2 image scenes in a row")
                if sc.get("kind") == "image":
                    used_imgs.append(sc.get("id"))
                    if sc.get("source") == "story":
                        im = images.get(sc.get("id")) or {}
                        if im.get("license_status") not in ("free", "cleared"):
                            r["errors"].append(f"scene {i + 1}: story image {sc.get('id')} is not cleared for videos (licence {im.get('license_status', 'unknown')}); use a library image")
                        elif not cfg.get("explainer_source_images"):
                            r["errors"].append(f"scene {i + 1}: source images in videos are switched off (explainer_source_images); use a library image")
                        if sc.get("id") not in {x["id"] for x in src.get("images", [])}:
                            r["errors"].append(f"scene {i + 1}: image {sc.get('id')} belongs to another story")
                if sc.get("kind") == "explain2d" and sc.get("template") == "object":
                    d = sc.get("data") or {}
                    parts = objects.get(d.get("object"))
                    if parts is not None:
                        for p in d.get("highlight") or []:
                            if p not in parts:
                                r["errors"].append(f"scene {i + 1}: {d.get('object')} has no part {p!r} (it has {', '.join(sorted(parts))})")
                        for pair in d.get("arrows") or []:
                            if not (isinstance(pair, list) and len(pair) == 2 and all(p in parts for p in pair)):
                                r["errors"].append(f"scene {i + 1}: arrow {pair!r} must join two parts of {d.get('object')}")
                        for lab in d.get("labels") or []:
                            if isinstance(lab, dict) and lab.get("part") not in parts:
                                r["errors"].append(f"scene {i + 1}: label for unknown part {lab.get('part')!r}")
                    person = d.get("person")
                    if isinstance(person, dict) and person.get("name"):
                        nm = norm(person["name"]).lower()
                        if nm not in joined and nm.split(" ")[-1] not in joined:
                            r["errors"].append(f"scene {i + 1}: {person['name']!r} is not named in the source")
                if sc.get("kind") == "explain2d" and sc.get("template") == "bar_chart":
                    for b in (sc.get("data") or {}).get("bars") or []:
                        if isinstance(b, dict):
                            shown = numbers(str(b.get("display", "")))
                            try:
                                v = float(b.get("value", 0))
                            except (TypeError, ValueError):
                                continue
                            if shown and f"{v:g}" not in shown and not any(close(v, x) for x in shown):
                                r["errors"].append(f"scene {i + 1}: bar {b.get('label')!r} has value {b.get('value')} but shows {b.get('display')!r}")
                if sc.get("kind") == "explain2d" and sc.get("template") in ("line_chart", "versus"):
                    d = sc.get("data") or {}
                    vals = d.get("series") or [x.get(s) for x in d.get("rows") or [] if isinstance(x, dict) for s in ("a", "b")]
                    for v in vals:
                        try:
                            if f"{float(v):g}" not in have:
                                r["errors"].append(f"scene {i + 1}: value {float(v):g} is not in the source")
                        except (TypeError, ValueError):
                            pass
            if len(used_imgs) != len(set(used_imgs)):
                r["warnings"].append("the same image is used twice in this video")
            secs = estimate_seconds(vid, cfg)
            report["seconds"][sid] = secs
            lo, hi = cfg.get("video_seconds", [60, 90])
            if not lo <= secs <= hi:
                r["warnings"].append(f"the video is about {secs:g} s by its words; aim for {lo}-{hi} s (the voice decides the real length)")
            th = vid.get("theme") if isinstance(vid.get("theme"), dict) else {}
            if isinstance(th.get("recipe"), dict):
                report["themes"]["new"] += 1
                e, w = check_recipe(th["recipe"], sid, past, recipes, names_used)
                r["errors"] += e
                r["warnings"] += w
                recipes.append((sid, th["recipe"]))
                names_used.add(str(th["recipe"].get("name", "")).lower())
            elif th.get("preset"):
                report["themes"]["preset"] += 1
                presets.append(sid)
                if th["preset"] in presets_recent:
                    r["errors"].append(f"preset {th['preset']!r} was used in the last 30 days; make a new recipe")
    total_videos = report["themes"]["videos"]
    allowed = min(1, total_videos // 10)
    for sid in presets[allowed:]:
        report["stories"][sid]["errors"].append(f"presets: at most {allowed} in this issue ({total_videos} videos); make a new recipe instead")
    report["themes"]["share"] = round(report["themes"]["preset"] / total_videos, 2) if total_videos else 0
    # the paper as a whole: only for a complete file (a part is checked again when the parts are merged)
    part = briefing.get("part") or {"index": 1, "of": 1}
    if part.get("of", 1) == 1:
        report["missing"] = [s["id"] for s in briefing["stories"] if s["id"] not in seen]
        if report["missing"]:
            issue["errors"].append(f"{len(report['missing'])} stories from the briefing are missing: {', '.join(report['missing'][:8])}{' …' if len(report['missing']) > 8 else ''}")
        valid = [s for s in paper["stories"] if isinstance(s, dict) and s.get("id") in by_id]
        leads = [s["id"] for s in valid if s.get("front") == "lead"]
        tops = [s["id"] for s in valid if s.get("front") == "top"]
        fr = briefing["paper_layout"]["front"]
        if len(leads) != fr["lead"]:
            issue["errors"].append(f"the front page needs exactly {fr['lead']} lead story; the file has {len(leads)}")
        if len(tops) != fr["top"]:
            issue["errors"].append(f"the front page needs exactly {fr['top']} top stories; the file has {len(tops)}")
        for sec in briefing["paper_layout"]["sections"]:
            n = sum(1 for s in valid if s.get("section") == sec["id"] and not s.get("front"))
            if not sec.get("min", 0) <= n <= sec.get("max", 999):
                issue["errors"].append(f"section {sec['name']} has {n} stories (not counting the front page); it needs {sec.get('min', 0)} to {sec.get('max')}")
    for sid, r in report["stories"].items():
        r["errors"] = list(dict.fromkeys(r["errors"]))
        r["warnings"] = list(dict.fromkeys(r["warnings"]))
        r["status"] = "needs_fix" if r["errors"] else "warning" if r["warnings"] else "ready"
    report["ok"] = not issue["errors"] and all(r["status"] != "needs_fix" for r in report["stories"].values())
    return report


def fix_request(report: dict) -> str:
    """What to paste back to the editor: only the stories that failed, and why."""
    lines = []
    for e in report["issue"]["errors"]:
        lines.append(f"- whole paper: {e}")
    bad = [(sid, r) for sid, r in report["stories"].items() if r["status"] == "needs_fix"]
    for sid, r in bad:
        lines.append(f"- story {sid}:")
        lines += [f"    {e}" for e in r["errors"]]
    if not lines:
        return "Nothing to fix."
    ids = ", ".join(sid for sid, _ in bad) or "none"
    return ("These problems were found in paper.json. Fix only these and return a paper file with only the corrected stories "
            f"(ids: {ids}). Keep format, date and briefing_sha.\n" + "\n".join(lines))


def text_report(report: dict) -> str:
    """What check_paper.py prints."""
    if report.get("ok"):
        w = sum(len(r["warnings"]) for r in report["stories"].values())
        return "OK" + (f" ({w} warnings, none blocking)" if w else "")
    return fix_request(report)
