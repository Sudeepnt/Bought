"""Read-the-original links go to the article itself: never Techmeme's list of headlines, never an address cut at '?'."""
import gzip
import json
import sqlite3
from types import SimpleNamespace

from pipeline.funnel import links as fl
from pipeline.funnel import publish as fp

TECHMEME_PAGE = """<HTML><HEAD><TITLE>Techmeme: DoorDash says hackers used AI tools (Natalie Lung/Bloomberg)</TITLE>
<META PROPERTY="og:title" CONTENT="DoorDash says hackers used AI tools to access users&#39; data"/>
<meta name="twitter:description" content="Natalie Lung / Bloomberg: DoorDash says hackers used AI tools to access users&#39; data" />
</HEAD><BODY>
<STRONG CLASS="L1"><A CLASS="ourh" HREF="https://www.ft.com/content/other">Another story on the river</A></STRONG>
<STRONG CLASS="L1"><A CLASS="ourh" HREF="https://www.bloomberg.com/news/articles/2026-12-04/doordash-says-ai-used?utm_source=techmeme">DoorDash says hackers used AI tools to access users' data</A></STRONG>
</BODY></HTML>"""


def news(rows):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE articles (id TEXT PRIMARY KEY, canonical_url TEXT)")
    conn.executemany("INSERT INTO articles VALUES (?,?)", rows)
    return conn


def test_a_techmeme_page_names_the_outlet_s_article():
    url, outlet = fl.techmeme_outlet(TECHMEME_PAGE)
    assert url == "https://www.bloomberg.com/news/articles/2026-12-04/doordash-says-ai-used?utm_source=techmeme"
    assert outlet == "Bloomberg"
    assert fl.techmeme_outlet("<html>nothing here</html>") == ("", "")
    assert fl.outlet_from_headline("Waymo in talks (Jane Doe/Bloomberg)") == "Bloomberg"
    assert fl.outlet_from_headline("Xbox adds phones (XBOX Wire)") == "XBOX Wire"


def test_a_list_page_becomes_the_article_and_tracking_is_dropped():
    pages = []
    m = fl.SourceLinks(None, news([]), fetch_page=lambda u: pages.append(u) or TECHMEME_PAGE)
    assert m.resolve("a1", "https://www.techmeme.com/261203/p69") == ("https://www.bloomberg.com/news/articles/2026-12-04/doordash-says-ai-used", "Bloomberg")
    assert pages == ["https://www.techmeme.com/261203/p69"]
    assert m.resolve("a2", "https://www.wired.com/story/x") == ("https://www.wired.com/story/x", "")     # an article is left alone
    assert len(pages) == 1


def test_an_unreadable_list_page_falls_back_to_the_stored_address():
    m = fl.SourceLinks(None, news([("a1", "https://www.cnbc.com/2026/12/04/story.html")]), fetch_page=lambda u: "")
    assert m.resolve("a1", "https://www.techmeme.com/261203/p68") == ("https://www.cnbc.com/2026/12/04/story.html", "")


def test_an_address_cut_at_the_question_mark_gets_its_article_number_back_but_never_a_gift_token():
    m = fl.SourceLinks(None, news([("e1", "https://www.thelec.net/news/articleView.html?idxno=16279"),
                                  ("w1", "https://www.wsj.com/tech/apple-fine-7fb20883?st=Yjzs9h"),
                                  ("b1", "https://www.bloomberg.com/news/articles/x?accessToken=eyJ")]), fetch_page=lambda u: "")
    assert m.resolve("e1", "https://www.thelec.net/news/articleView.html")[0] == "https://www.thelec.net/news/articleView.html?idxno=16279"
    assert m.resolve("w1", "https://www.wsj.com/tech/apple-fine-7fb20883")[0] == "https://www.wsj.com/tech/apple-fine-7fb20883"
    assert m.resolve("b1", "https://www.bloomberg.com/news/articles/x")[0] == "https://www.bloomberg.com/news/articles/x"


def test_publish_sends_readers_to_the_article_and_names_the_outlet(tmp_path, small_paper_media_unit_test):
    base = tmp_path / "out" / "issues" / "2026-11-05"
    base.mkdir(parents=True)
    story = {"id": "id1", "headline": "DoorDash says hackers used AI tools (Natalie Lung/Bloomberg)", "summary": "A summary of the story that is long enough to keep.",
             "source": "Techmeme", "category": "AI", "link": "https://www.techmeme.com/261203/p69", "image_url": None, "image_credit": None,
             "published_at": "2026-11-05T06:45:00Z"}
    (base / "feed.json").write_text(json.dumps({"prime": [story], "cards": [], "glance": [dict(story)]}))
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 1, out_root=tmp_path / "out", public_root=tmp_path / "pub", keep=lambda *a: False,
               build_share=False, source_links=fl.SourceLinks(None, None, fetch_page=lambda u: TECHMEME_PAGE))
    [entry] = json.loads((tmp_path / "pub/issues/2026-11-05/issue.json").read_text())["stories"]
    assert entry["src"] == ["Bloomberg", "https://www.bloomberg.com/news/articles/2026-12-04/doordash-says-ai-used"]


def test_an_issue_already_out_is_mended_with_its_compressed_copy(tmp_path):
    path = tmp_path / "issue.json"
    path.write_text(json.dumps({"stories": [{"id": 0, "uid": "a1", "src": ["Techmeme", "https://www.techmeme.com/261203/p69"]},
                                            {"id": 1, "uid": "a2", "src": ["Wired", "https://www.wired.com/story/x"]}]}))
    (tmp_path / "issue.json.gz").write_bytes(gzip.compress(path.read_bytes()))
    m = fl.SourceLinks(None, None, fetch_page=lambda u: TECHMEME_PAGE)
    assert [c["story"] for c in fl.repair_issue(path, m, write=False)] == [0]
    assert "techmeme" in path.read_text()                                   # a check writes nothing
    changes = fl.repair_issue(path, m)
    assert changes[0]["now"].startswith("https://www.bloomberg.com/") and changes[0]["outlet"] == "Bloomberg"
    for raw in (path.read_bytes(), gzip.decompress((tmp_path / "issue.json.gz").read_bytes())):
        stories = json.loads(raw)["stories"]
        assert stories[0]["src"][0] == "Bloomberg" and "techmeme" not in stories[0]["src"][1] and stories[1]["src"][1] == "https://www.wired.com/story/x"
    assert fl.repair_issue(path, m) == []                                   # a second run finds nothing to do
