"""The twelve SOPs: complete data, a page that shows them all, and a Markdown copy that is the same text."""
import re
from html import unescape
from pathlib import Path

import pytest

from pipeline import sops

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("News acquisition", "News selection and rejection", "News verification", "Content creation and quality control",
         "Backup news management", "Newspaper publishing", "Social media publishing", "Newsletter distribution",
         "KPI collection and storage", "Algorithm optimization", "Human intervention and failure recovery", "System change management")
KEYS = [k for k, _ in sops.FIELDS]
LISTS = ("procedure", "rules", "kpis")


def texts(sop):
    """Every sentence of one SOP."""
    out = [sop["id"], sop["name"], sop["status"]] + ([sop["gap"]] if sop["gap"] else [])
    for key in KEYS:
        out += sops._items(sop[key])
    return out


def plain(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", "", html)).split())


def test_twelve_in_the_priority_order_with_ids_in_order():
    assert [s["name"] for s in sops.SOPS] == list(NAMES)
    assert [s["id"] for s in sops.SOPS] == [f"SOP-{n:03d}" for n in range(1, 13)]
    assert len({s["id"] for s in sops.SOPS}) == 12


@pytest.mark.parametrize("sop", sops.SOPS, ids=lambda s: s["id"])
def test_every_field_is_filled(sop):
    assert set(sop) == {"id", "name", "status", "gap", *KEYS}
    assert KEYS == ["objective", "trigger", "responsible", "inputs", "procedure", "rules", "outputs", "exceptions", "human", "kpis", "storage"]
    for key in KEYS:
        value = sop[key]
        if key in LISTS:
            assert isinstance(value, list)
        assert value and all(isinstance(v, str) and v.strip() for v in sops._items(value)), key
    assert len(sop["procedure"]) >= 3
    assert sop["status"] in sops.STATUSES
    assert bool(sop["gap"].strip()) == (sop["status"] == "partly")      # "partly" says exactly what is missing; "in use" has nothing to add


@pytest.mark.parametrize("sop", sops.SOPS, ids=lambda s: s["id"])
def test_plain_writing(sop):
    for text in texts(sop):
        assert "\u2014" not in text and "\u2013" not in text and "\n" not in text
        assert text.count("`") % 2 == 0


def test_verification_says_how_far_the_fact_check_goes():
    sop = sops.SOPS[2]
    assert "only writes down what it finds" in sop["gap"] and any("Full Fact" in step for step in sop["procedure"]) and any("verification.json" in x for x in sop["storage"])


def test_page_shows_all_twelve_without_a_script():
    html = sops.page("2027-01-01")
    mine = html[html.index("<main"):html.index("</main>")]               # the shell's own scripts come after main
    assert '<div class="sops">' in mine and "<script" not in mine and " on" + "click=" not in mine
    assert html.count('<details class="card"') == 12 and html.count('<details class="card" id="sop-001" open>') == 1
    assert html.count(" open>") == 1
    text = plain(html)
    for sop in sops.SOPS:
        assert f'href="#{sop["id"].lower()}"' in html and f'id="{sop["id"].lower()}"' in html
        for sentence in texts(sop):
            assert " ".join(sentence.replace("`", "").split()) in text, sentence
    for _, label in sops.FIELDS:
        assert html.count(f"<dt>{label}</dt>") == 12
    assert html.count("Not built yet:") == sum(s["status"] == "partly" for s in sops.SOPS)
    assert "<title>SOPs · Bought. admin</title>" in html


def test_page_escapes(monkeypatch):
    bad = dict(sops.SOPS[0], name='<img src=x onerror=1>', objective='a & b <script>alert(1)</script>',
               procedure=['<b>one</b> `<i>file</i>`', "two", "three"], gap='"><svg>', status="partly")
    monkeypatch.setattr(sops, "SOPS", (bad, *sops.SOPS[1:]))
    html = sops.page()
    for raw in ("<img src=x", "<script>alert", "<b>one</b>", "<i>file</i>", '"><svg>'):
        assert raw not in html
    assert "&lt;img src=x onerror=1&gt;" in html and "a &amp; b &lt;script&gt;" in html
    assert "<code>&lt;i&gt;file&lt;/i&gt;</code>" in html


def test_markdown_matches_the_data():
    md = sops.as_markdown()
    assert md.startswith(f"# {sops.TITLE}\n") and md.endswith("\n") and not md.endswith("\n\n")
    assert re.findall(r"^## (SOP-\d{3}) (.+)$", md, re.M) == [(s["id"], s["name"]) for s in sops.SOPS]
    parts = re.split(r"^## SOP-\d{3} .+$", md, flags=re.M)
    assert len(parts) == 13
    for p in sops.INTRO:
        assert p in parts[0]
    for sop, part in zip(sops.SOPS, parts[1:]):
        assert f"| {sop['id']} | {sop['name']} | {sop['status']} |" in parts[0]
        assert f"Status: {sop['status']}\n" in part
        assert (f"Not built yet: {sop['gap']}\n" in part) if sop["gap"] else ("Not built yet" not in part)
        assert re.findall(r"^### (.+)$", part, re.M) == [label for _, label in sops.FIELDS]
        for key, label in sops.FIELDS:
            block = part.split(f"### {label}\n\n")[1].split("\n\n### ")[0].strip().split("\n")
            value = sop[key]
            if key in sops.NUMBERED:
                assert block == [f"{i}. {v}" for i, v in enumerate(value, 1)]
            elif isinstance(value, list):
                assert block == [f"- {v}" for v in value]
            else:
                assert block == [value]


def test_the_file_in_the_repository_is_the_markdown():
    assert (ROOT / "SOPS.md").read_text(encoding="utf-8") == sops.as_markdown(), "write it again: python -m pipeline.sops > SOPS.md"
