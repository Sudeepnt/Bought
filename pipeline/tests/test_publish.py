import json
import io
import pytest
from PIL import Image
from pathlib import Path
from types import SimpleNamespace

from pipeline.funnel import publish as fp


pytestmark = pytest.mark.usefixtures('small_paper_media_unit_test')


@pytest.fixture(autouse=True)
def verified_source_picture_bytes(tmp_path, monkeypatch):
    from pipeline import imagelib
    data = io.BytesIO()
    Image.new('RGB', (600, 300), 'teal').save(data, 'PNG')
    monkeypatch.setenv('BOUGHT_DATA', str(tmp_path/'private-data'))
    monkeypatch.setattr(imagelib, 'download', lambda *a: data.getvalue())

def item(i, category="AI", video=False, picture=False, headline=None, summary="A summary of the story that is long enough to keep."):
    it = {"id": f"id{i}", "headline": headline or f"Story number {i}", "summary": summary, "source": "Techmeme", "category": category, "link": f"https://x.test/{i}",
          "image_url": None, "image_credit": None, "published_at": "2026-11-05T06:45:00Z"}
    if video:
        rel = f"explainers/id{i}"
        it.update(video_url=f"{rel}/16x9.mp4", poster_url=f"{rel}/16x9.jpg", image_url=f"{rel}/16x9.jpg", reel_url=f"{rel}/9x16.mp4", reel_poster_url=f"{rel}/9x16.jpg",
                  captions_url=f"{rel}/captions.vtt", plan_url=f"{rel}/plan.json", duration_s=40.1, explainer=True)
    if picture:
        it.update(image_url=f"https://x.test/{i}.jpg", image_credit="Wired")
    return it


def test_headline_credit_and_sources():
    assert fp.clean_headline("Pro-AI PAC ends flat (Tess Owen/Wired)") == "Pro-AI PAC ends flat"
    assert fp.clean_headline("Sources: Microsoft rejects a deal") == "Microsoft rejects a deal, sources say"
    assert fp.clean_headline("Source: Meta drops fruit names (Charles Rollet/Business Insider)") == "Meta drops fruit names, a source says"
    assert fp.clean_headline("Xbox adds phones (XBOX Wire)", "Techmeme") == "Xbox adds phones"
    assert fp.clean_headline("Chips are back (again)", "The Verge") == "Chips are back (again)"
    assert fp.clean_headline("Sources and company memo: YMTC pauses IPO") == "Sources and company memo: YMTC pauses IPO"


def test_summary_loses_boilerplate_and_the_repeated_headline():
    head = "Pro-AI PAC ends flat (Tess Owen/Wired)"
    assert fp.clean_summary("Tess Owen / Wired: Pro-AI PAC ends flat — Leading the Future had a war chest of $100 million", head) == "Leading the Future had a war chest of $100 million"
    assert fp.clean_summary("Article URL: https://a.test Comments URL: https://b.test Points: 9", "Title") == ""
    assert fp.clean_summary("Build vs.", "Title") == ""
    long = "Microsoft rejects an option to more than double its Texas data center contract"
    assert fp.clean_summary(f"Financial Times: Sources: {long[:60]}…", "Sources: " + long) == ""
    assert fp.clean_summary("Tess Owen / Wired: Pro-AI PAC ends flat", head) == ""


def test_sentences_do_not_break_on_initials():
    assert fp.split_sentences("Glade Brook, Coatue, and T. Rowe Price were among the buyers.") == ["Glade Brook, Coatue, and T. Rowe Price were among the buyers."]
    assert len(fp.split_sentences("The company raised a large round on Tuesday morning. Investors include Coatue.")) == 2


def test_each_story_appears_once_even_though_the_feed_repeats_the_top():
    top = item(1, video=True)
    feed = {"prime": [top, item(2)], "cards": [item(3)], "glance": [top]}
    assert [i["id"] for i in fp.unique_items(feed)] == ["id1", "id2", "id3"]


def test_public_numbering_starts_at_launch_and_is_stable_on_republish(tmp_path):
    old = tmp_path / "issues" / "2026-12-05"
    old.mkdir(parents=True)
    (old / "issue.json").write_text(json.dumps({"issue": "2026-12-05"}))
    assert fp.public_issue_numbers(tmp_path, "2026-12-05") == {}
    assert fp.public_issue_numbers(tmp_path, "2026-12-06") == {"2026-12-06": 1}
    launch = tmp_path / "issues" / "2026-12-06"
    launch.mkdir()
    (launch / "issue.json").write_text(json.dumps({"issue": "2026-12-06", "issue_number": 1}))
    (tmp_path / "issues" / "index.json").write_text(json.dumps({"issue_numbers": {"2026-12-06": 1}}))
    assert fp.public_issue_numbers(tmp_path, "2026-12-06") == {"2026-12-06": 1}
    assert fp.public_issue_numbers(tmp_path, "2026-12-07") == {"2026-12-06": 1, "2026-12-07": 2}


def test_lead_is_the_first_story_with_a_video_and_a_video_is_never_a_brief():
    stories = [item(0)] + [item(i, video=True) for i in range(1, 3)] + [item(i, category="Tech business", video=i == 9) for i in range(3, 10)]
    out = fp.lay_out({"prime": stories, "cards": [], "glance": []})
    assert out[0][0]["id"] == "id1" and out[0][1] == "lead"
    assert [s for _, s in out[:4]] == ["lead", "top", "top", "top"]
    assert all(not (i.get("video_url") and s == "b") for i, s in out)
    assert len(out) == len({i["id"] for i, _ in out}) == 10


def explainer_files(base, i=1):
    d = base / "explainers" / f"id{i}"
    d.mkdir(parents=True, exist_ok=True)
    for name in ("16x9.mp4", "16x9.jpg", "9x16.mp4", "9x16.jpg", "captions.vtt", "plan.json"):
        (d / name).write_bytes(name.encode())
    return d


def test_publish_writes_the_issue_the_site_reads(tmp_path):
    base = tmp_path / "out" / "issues" / "2026-11-05"
    explainer_files(base)
    feed = {"generated_at": "2026-11-05T06:52:43Z", "prime": [item(1, video=True, headline="Acme raises $20M for robots"), item(2, picture=True), item(3)], "cards": [], "glance": []}
    (base / "feed.json").write_text(json.dumps(feed))
    (base / "rights_review.json").write_text(json.dumps({"note": "n", "pictures": []}))

    kept = []

    def fake_keep(url, context, ua):
        kept.append((url, context))
        return True

    (pub_old := tmp_path / "public" / "issues" / "2026-11-05" / "media").mkdir(parents=True)
    (pub_old / "id2.jpg").write_bytes(b"a copy an earlier publish served")

    marked = []
    conn = SimpleNamespace(execute=lambda q, a=(): marked.append((q, a)) if q.startswith("UPDATE") else SimpleNamespace(fetchone=lambda: [0]))
    pub = tmp_path / "public"
    res = fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 22, out_root=tmp_path / "out", public_root=pub, keep=fake_keep, build_share=False)
    assert res["stories"] == 3 and res["videos"] == 1 and res["pictures"] == 1
    assert len(marked) == 3 and all("status='used'" in q and a[0] == "issue:2026-11-05" for q, a in marked)   # they can't run again tomorrow
    page = json.loads((pub / "issues/2026-11-05/issue.json").read_text())
    lead = page["stories"][0]
    ex = "issues/2026-11-05/explainers/id1"
    assert lead["sz"] == "lead" and lead["video"].startswith(f"{ex}/16x9.mp4?v=") and lead["poster"].startswith(f"{ex}/16x9.jpg?v=")
    assert lead["reel"].startswith(f"{ex}/9x16.mp4?v=") and lead["reel_poster"].startswith(f"{ex}/9x16.jpg?v=") and page["clips"][0] == lead["id"]
    assert all((pub / ex / n).exists() for n in ("16x9.mp4", "16x9.jpg", "9x16.mp4", "9x16.jpg", "captions.vtt", "plan.json"))
    story = page['stories'][1]
    assert story['media'] == 'pic' and story['picture_source'] == 'https://x.test/2.jpg'
    assert story['picture'].startswith('issues/2026-11-05/images/') and (pub/story['picture']).is_file()
    assert not (pub_old / 'id2.jpg').exists(), 'the obsolete unverified filename is removed'
    assert [u for u, _ in kept] == ["https://x.test/2.jpg"]                                                      # the library's copy, with its context
    assert kept[0][1] == {"issue": "2026-11-05", "article_id": "id2", "article_url": "https://x.test/2", "source": "Techmeme", "credit": "Wired",
                          "headline": "Story number 2", "summary": "A summary of the story that is long enough to keep.", "section": "AI", "kicker": "AI",
                          "published_at": "2026-11-05T06:45:00Z"}
    assert page["stories"][2]["media"] == "none"
    assert page["nums"][0][0] == "$20M" and page["nums"][0][2] == 0
    assert page["polls"] == {} and page["rx"] == {}      # no made-up counts
    assert json.loads((pub / "issues/index.json").read_text()) == {"latest": "2026-11-05", "dates": ["2026-11-05"]}
    # the legal list includes the picture shown on the card
    assert json.loads((base / "rights_review.json").read_text())["card_pictures"][0]["article_id"] == "id2"


def test_a_picture_that_cannot_be_fetched_is_left_out(tmp_path):
    base = tmp_path / "out" / "issues" / "2026-11-05"
    base.mkdir(parents=True)
    (base / "feed.json").write_text(json.dumps({"prime": [item(2, picture=True)], "cards": [], "glance": []}))
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 1, out_root=tmp_path / "out", public_root=tmp_path / "pub", keep=lambda *a: False, build_share=False)
    assert json.loads((tmp_path / "pub/issues/2026-11-05/issue.json").read_text())["stories"][0]["media"] == "none"


def test_publish_independent_clips_do_not_create_newspaper_videos(tmp_path):
    base = tmp_path / "out" / "issues" / "2026-11-05"
    explainer_files(base, 1)
    explainer_files(base, 2)
    wide, portrait = item(1, video=True), item(2, video=True)
    for key in ("video_url", "poster_url", "image_url"):
        portrait.pop(key, None)
    portrait["script"] = "This is a different news story for Clips."
    feed = {"prime": [wide, portrait], "cards": [], "glance": [], "clip_story_ids": ["id2"]}
    (base / "feed.json").write_text(json.dumps(feed))
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    result = fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 1, out_root=tmp_path / "out", public_root=tmp_path / "pub", keep=lambda *a: False, build_share=False)
    page = json.loads((tmp_path / "pub/issues/2026-11-05/issue.json").read_text())
    by_uid = {s["uid"]: s for s in page["stories"]}
    assert by_uid["id1"]["video"] and not by_uid["id2"].get("video")
    assert by_uid["id2"]["reel"].startswith("issues/2026-11-05/explainers/id2/9x16.mp4?v=")
    assert page["clips"] == [by_uid["id2"]["id"]]
    assert by_uid["id2"]["cc"] == ["This is a different news story for Clips."]
    assert result["videos"] == 2


def test_explicit_clips_reject_duplicate_or_overlapping_story_selections():
    wide = item(1, video=True)
    with pytest.raises(ValueError, match="duplicates a newspaper"):
        fp.clip_ids({"prime": [wide], "clip_story_ids": ["id1"]})
    with pytest.raises(ValueError, match="unique"):
        fp.clip_ids({"prime": [wide], "clip_story_ids": ["id1", "id1"]})


@pytest.mark.parametrize('date,count', [('2026-12-09', 10), ('2026-12-10', 5)])
def test_five_video_policy_keeps_source_cards_and_independent_clips(tmp_path, date, count):
    base = tmp_path / 'out' / 'issues' / date
    base.mkdir(parents=True)
    wide = [item(i, video=True) for i in range(10)]
    clips = [item(i, video=True) for i in range(10, 15)]
    for story in clips:
        for key in ('video_url', 'poster_url', 'image_url'):
            story.pop(key, None)
    feed = {'issue': date, 'prime': wide + clips, 'cards': [], 'glance': wide[:],
            'clip_story_ids': [s['id'] for s in clips]}
    original = json.dumps(feed)
    (base / 'feed.json').write_text(original)
    (base / 'issue.json').write_text(json.dumps({'prime': [item(i, picture=True) for i in range(15)]}))
    # Converted stories deliberately have no media files: publishing must use their source pictures.
    for i in list(range(count)) + list(range(10, 15)):
        explainer_files(base, i)
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    public = tmp_path / 'public'
    fp.publish(SimpleNamespace(user_agent='t'), date, conn, 1, out_root=tmp_path / 'out',
               public_root=public, keep=lambda *a: True, build_share=False)
    page = json.loads((public / 'issues' / date / 'issue.json').read_text())
    by_uid = {s['uid']: s for s in page['stories']}
    assert len(by_uid) == 15
    assert {s['uid'] for s in page['stories'] if s.get('video')} == {f'id{i}' for i in range(count)}
    assert {page['stories'][i]['uid'] for i in page['clips']} == {f'id{i}' for i in range(10, 15)}
    for i in range(count, 10):
        story = by_uid[f'id{i}']
        assert story['media'] == 'pic' and story['picture_source'] == f'https://x.test/{i}.jpg'
        assert story['picture'].startswith(f'issues/{date}/images/') and (public/story['picture']).is_file()
        assert story['src'][1] == f'https://x.test/{i}'
        assert not any(story.get(k) for k in ('video', 'poster', 'reel', 'cc'))
        assert story['len'] == 0
    assert page['stats']['videos'] == count + 5
    assert (base / 'feed.json').read_text() == original  # frozen inputs remain intact
    normalized = fp.newspaper_feed(date, feed, base)
    assert json.dumps(feed) == original
    if count == 5:
        assert all(not s.get('video_url') for s in normalized['glance'][5:])


@pytest.mark.parametrize('remote_poster', [False, True])
def test_converted_story_without_source_image_does_not_use_video_poster(tmp_path, remote_poster):
    feed = {'prime': [item(i, video=True) for i in range(6)], 'clip_story_ids': []}
    if remote_poster:
        feed['prime'][5].update(image_url='https://cdn.test/poster.jpg', poster_url='https://cdn.test/poster.jpg')
    result = fp.newspaper_feed('2026-12-10', feed, tmp_path)
    story = result['prime'][5]
    assert story['image_url'] is None and not story.get('video_url') and not story.get('reel_url')
    assert story['link'] == feed['prime'][5]['link']


def test_a_video_story_s_source_picture_goes_to_the_library_too(tmp_path):
    base = tmp_path / "out" / "issues" / "2026-11-05"
    explainer_files(base)
    frozen = item(1)
    frozen["image_url"] = "http://x.test/original.jpg"                      # the list as frozen, before the explainer's poster replaced it
    (base / "issue.json").write_text(json.dumps({"prime": [frozen], "cards": [], "glance": []}))
    (base / "feed.json").write_text(json.dumps({"prime": [item(1, video=True)], "cards": [], "glance": []}))
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    kept = []
    fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 1, out_root=tmp_path / "out", public_root=tmp_path / "pub",
               keep=lambda url, *a: kept.append(url) or True, build_share=False)
    assert kept == ["https://x.test/original.jpg"]
    assert not json.loads((tmp_path / "pub/issues/2026-11-05/issue.json").read_text())["stories"][0]["picture"]


def test_a_language_that_invents_or_copies_is_refused():
    items = [item(i, headline=f"Acme raises ${i}0M in new round of funding") for i in range(1, 11)]
    good = {f"id{i}": {"headline": f"एक्मे ने ${i}0M जुटाए"} for i in range(1, 11)}
    assert fp.language_ok(items, good)
    invented = {f"id{i}": {"headline": "ಕಲಬುರಗಿ ಸ 11 ಅಕ್ಟೋಬರ್ 2"} for i in range(1, 11)}
    assert not fp.language_ok(items, invented)
    copied = {f"id{i}": {"headline": f"Acme raises ${i}0M in new round of funding"} for i in range(1, 11)}
    assert not fp.language_ok(items, copied)
    assert not fp.language_ok(items, {})


def test_captions_follow_the_script_in_short_pieces():
    script = "AI. " + "word " * 40 + "ends here. Source: Techmeme."
    parts = fp.captions(script)
    assert parts[0] == "AI." and parts[-1] == "Source: Techmeme."
    assert all(len(p) <= 78 for p in parts)
    assert " ".join(parts) == " ".join(script.split())
    assert fp.captions("") == []



def test_a_thumbnail_is_swapped_for_the_article_s_own_sharp_picture(tmp_path):
    base = tmp_path / "out" / "issues" / "2026-11-05"
    base.mkdir(parents=True)
    (base / "feed.json").write_text(json.dumps({"prime": [item(2, picture=True)], "cards": [], "glance": []}))
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    asked, kept = [], []
    fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 1, out_root=tmp_path / "out", public_root=tmp_path / "pub",
               keep=lambda url, *a: kept.append(url) or True, build_share=False,
               sharp=lambda url: url != "https://x.test/2.jpg", share_picture=lambda link: asked.append(link) or "https://x.test/big-2.jpg")
    story = json.loads((tmp_path / "pub/issues/2026-11-05/issue.json").read_text())["stories"][0]
    assert asked == ["https://x.test/2"] and kept == ["https://x.test/2.jpg", "https://x.test/big-2.jpg"]
    assert story['media'] == 'pic' and story['picture_source'] == 'https://x.test/big-2.jpg'
    assert story['picture'].startswith('issues/2026-11-05/images/')


def test_a_thumbnail_with_nothing_sharper_runs_as_a_text_story(tmp_path):
    base = tmp_path / "out" / "issues" / "2026-11-05"
    base.mkdir(parents=True)
    (base / "feed.json").write_text(json.dumps({"prime": [item(2, picture=True), item(3, picture=True)], "cards": [], "glance": []}))
    conn = SimpleNamespace(execute=lambda q, a=(): SimpleNamespace(fetchone=lambda: [0]))
    small = {"https://x.test/2.jpg", "https://x.test/small-3.jpg"}           # 2: the article has no share picture; 3: only another thumbnail
    fp.publish(SimpleNamespace(user_agent="t"), "2026-11-05", conn, 1, out_root=tmp_path / "out", public_root=tmp_path / "pub",
               keep=lambda *a: True, build_share=False, sharp=lambda url: url not in small and url != "https://x.test/3.jpg",
               share_picture=lambda link: "" if link.endswith("/2") else "https://x.test/small-3.jpg")
    stories = {s["uid"]: s for s in json.loads((tmp_path / "pub/issues/2026-11-05/issue.json").read_text())["stories"]}
    assert stories["id2"]["media"] == stories["id3"]["media"] == "none"
    assert not stories["id2"]["picture"] and not stories["id3"]["picture"]
