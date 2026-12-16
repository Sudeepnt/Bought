import io
import json

from PIL import Image

from pipeline import imagelib


def png(colour="red") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), colour).save(buf, "PNG")
    return buf.getvalue()


def use(story, issue="2026-11-05"):
    return {"issue": issue, "article_id": story, "headline": f"Story {story}", "source": "Wired", "article_url": f"https://x.test/{story}"}


def test_the_picture_is_kept_as_served_with_its_context(tmp_path):
    assert imagelib.keep("https://x.test/a.png", use("a"), "t", root=tmp_path, fetch=lambda *a: png())
    [entry] = imagelib.entries(tmp_path)
    assert (tmp_path / entry["file"]).read_bytes() == png() and entry["file"].endswith(".png")
    assert (entry["width"], entry["height"]) == (40, 20) and "not licensed" in entry["rights"]
    assert entry["uses"] == [dict(use("a"), image_url="https://x.test/a.png")]


def test_one_file_per_picture_and_every_story_that_used_it(tmp_path):
    calls = []
    fetch = lambda url, ua: calls.append(url) or png()
    for url, story in (("https://x.test/a.png", "a"), ("https://x.test/a.png", "a"), ("https://x.test/a.png", "b"), ("https://cdn.test/same.png", "c")):
        assert imagelib.keep(url, use(story), "t", root=tmp_path, fetch=fetch)
    assert calls == ["https://x.test/a.png", "https://cdn.test/same.png"]          # a known address is not downloaded again
    [entry] = imagelib.entries(tmp_path)
    assert [u["article_id"] for u in entry["uses"]] == ["a", "b", "c"] and len(entry["image_urls"]) == 2
    assert len(list(tmp_path.glob("*.png"))) == 1 and not list(tmp_path.glob("*.tmp"))


def test_what_is_not_a_picture_is_refused(tmp_path):
    def gone(*a):
        raise OSError("404")
    for fetch in (lambda *a: b"<html>sorry</html>", gone):
        assert not imagelib.keep("https://x.test/a.png", use("a"), "t", root=tmp_path, fetch=fetch)
    assert not list(tmp_path.glob("*"))


def test_readers_are_only_ever_linked_over_https():
    assert imagelib.hotlink("http://x.test/a.jpg") == imagelib.hotlink("https://x.test/a.jpg") == "https://x.test/a.jpg"
    for bad in (None, "", "explainers/id1/16x9.jpg", "javascript:alert(1)", "data:image/png;base64,AA", "https://x.test/a b.jpg"):
        assert imagelib.hotlink(bad) == ""


def test_the_default_folder_is_private_data(tmp_path, monkeypatch):
    monkeypatch.setenv("BOUGHT_DATA", str(tmp_path))
    assert imagelib.keep("https://x.test/a.png", use("a"), "t", fetch=lambda *a: png("blue"))
    [path] = (tmp_path / "library" / "images").glob("*.json")
    assert json.loads(path.read_text())["uses"][0]["headline"] == "Story a"


def test_a_thumbnail_is_too_narrow_to_show_and_an_unread_picture_is_not_judged(tmp_path):
    big = io.BytesIO()
    Image.new("RGB", (imagelib.MIN_WIDTH, 300), "blue").save(big, "PNG")
    assert imagelib.keep("https://x.test/thumb.png", use("a"), "t", root=tmp_path, fetch=lambda *a: png())        # 40 px wide
    assert imagelib.keep("https://x.test/full.png", use("b"), "t", root=tmp_path, fetch=lambda *a: big.getvalue())
    assert imagelib.size("https://x.test/thumb.png", tmp_path) == (40, 20)
    assert not imagelib.sharp("https://x.test/thumb.png", tmp_path)
    assert imagelib.sharp("https://x.test/full.png", tmp_path)
    assert imagelib.size("https://x.test/never.png", tmp_path) is None and imagelib.sharp("https://x.test/never.png", tmp_path)
