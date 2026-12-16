"""A story's "Read the original" link (and its picture's link): the article itself, never a list of headlines.

Two ways a link went wrong in published issues (December 2026):
  - an aggregator's own page: a Techmeme permalink (techmeme.com/261203/p69) opens Techmeme's river of headlines;
  - an address cut at '?': thelec.net/news/articleView.html?idxno=16279 lost its idxno and became a 404.
The news database keeps every article's full address, and a Techmeme page names the outlet's article (its "ourh" link)
and the outlet ("Natalie Lung / Bloomberg: ..."). publish() runs every story through SourceLinks, and
`python -m pipeline repair-links` mends issues that are already out.
"""
from __future__ import annotations

import html as htmllib
import logging
import re
from urllib.parse import parse_qsl, urlsplit

from ..urls import canonicalize_url

log = logging.getLogger(__name__)
LIST_PAGE = re.compile(r"^https?://(?:www\.)?techmeme\.com/\d{6}/p\d+", re.I)


def is_list_page(url) -> bool:
    return bool(LIST_PAGE.match(str(url or "")))


def known_link(conn, article_id) -> str:
    """The article's full address as the news database stored it, or "" when it has none."""
    try:
        row = conn.execute("SELECT canonical_url FROM articles WHERE id=?", (article_id,)).fetchone()
    except Exception:
        return ""
    url = row[0] if row else ""
    return url if isinstance(url, str) and url.startswith(("https://", "http://")) else ""


def _without_query(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc.lower()}{p.path.rstrip('/')}"


ARTICLE_KEYS = re.compile(r"^(idx?no|id|aid|nid|sid|no|num|seq|p|v|story|storyid|story_id|article|articleid|article_id|newsid|news_id|"
                          r"contentid|content_id|docid|postid|post_id)$", re.I)


def _names_the_article(url: str) -> bool:
    """Its query says which article (?idxno=16279, ?id=..., ?v=...). A gift or share token (?st=, ?accessToken=) does not:
    someone's personal access link is never put back."""
    return any(ARTICLE_KEYS.match(k) for k, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True))


def _meta(page: str, name: str) -> str:
    for pat in (r'<meta[^>]+(?:property|name)="%s"[^>]*content="([^"]*)"', r'<meta[^>]+content="([^"]*)"[^>]*(?:property|name)="%s"'):
        m = re.search(pat % re.escape(name), page, re.I)
        if m:
            return htmllib.unescape(m.group(1)).strip()
    return ""


def techmeme_outlet(page: str) -> tuple:
    """(article address, outlet name) named on a Techmeme permalink page; ("", "") when it names none.
    The page lists the whole river, so the story's own link is the "ourh" link whose words are the page's headline."""
    title = " ".join(_meta(page, "og:title").split())
    url = ""
    for m in re.finditer(r'<a\s+class="?ourh"?\s+href="([^"]+)"[^>]*>(.*?)</a>', page, re.I | re.S):
        words = " ".join(htmllib.unescape(re.sub(r"<[^>]+>", "", m.group(2))).split())
        if title and words[:60] == title[:60]:
            url = htmllib.unescape(m.group(1))
            break
    said = re.match(r"^(?:[^:/]{1,60} / )?([^:/]{2,40}):\s", _meta(page, "twitter:description"))
    return url, (said.group(1).strip() if said and url else "")


def outlet_from_headline(headline) -> str:
    """Techmeme ends its headline with the outlet: "... (Natalie Lung/Bloomberg)" or "... (XBOX Wire)"."""
    m = re.search(r"\((?:[^()/]{1,60}/)?([^()/]{2,40})\)\s*$", str(headline or ""))
    return m.group(1).strip() if m else ""


class SourceLinks:
    """Mends one story's link: resolve(article id, link) -> (link, outlet). outlet is set only when the link moved from an
    aggregator's page to the outlet's article. Pages are read with ingest.LiveFetcher (robots.txt, a per-host delay)."""

    def __init__(self, cfg, conn, fetch_page=None):
        self.cfg, self.conn, self.fetch_page, self.fetcher = cfg, conn, fetch_page, None

    def page(self, url: str) -> str:
        if self.fetch_page:
            return self.fetch_page(url) or ""
        if self.fetcher is None:
            from ..ingest import LiveFetcher
            self.fetcher = LiveFetcher(self.cfg)
        buf = self.fetcher.page(url)
        return buf.decode("utf-8", "ignore") if buf else ""

    def resolve(self, article_id, link) -> tuple:
        link = str(link or "")
        known = "" if self.conn is None else known_link(self.conn, article_id)
        if known and not is_list_page(known) and not is_list_page(link) and known != link and _names_the_article(known) \
                and not urlsplit(link).query and _without_query(known) == _without_query(link):
            return known, ""                                   # the address was cut at '?': the stored one is whole
        if not is_list_page(link):
            return link, ""
        try:
            url, outlet = techmeme_outlet(self.page(link))
        except Exception as e:
            log.warning("could not read %s: %s", link, str(e)[:160])
            url, outlet = "", ""
        try:
            url = canonicalize_url(url) if url else ""
        except ValueError:
            url = ""
        if url and not is_list_page(url):
            return url, outlet
        if known and not is_list_page(known):
            return known, ""
        log.warning("story %s still links to a list of headlines: %s", article_id, link)
        return link, ""

    def close(self):
        if self.fetcher is not None:
            self.fetcher.close()


def repair_issue(path, links, write: bool = True) -> list:
    """Mend the links of an issue that is already out (public/issues/<date>/issue.json). Returns what changed.
    Its compressed copies (.gz, .br), which the web server prefers, are made again so readers get the mended file."""
    import gzip
    import json
    import os
    import shutil
    import subprocess
    from pathlib import Path
    path = Path(path)
    data = json.loads(path.read_text())
    changes = []
    for story in data.get("stories", []):
        src = list(story.get("src") or ["", ""]) + ["", ""]
        link, outlet = links.resolve(story.get("uid"), src[1])
        name = outlet or src[0]
        if (name, link) != (src[0], src[1]):
            changes.append({"story": story.get("id"), "uid": story.get("uid"), "was": src[1], "now": link, "outlet": name})
            story["src"] = [name, link]
    if changes and write:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        gz, br = path.with_name(path.name + ".gz"), path.with_name(path.name + ".br")
        if gz.exists():
            gz.write_bytes(gzip.compress(path.read_bytes(), 9))
        if br.exists():
            if shutil.which("brotli"):
                subprocess.run(["brotli", "-q", "11", "-f", "-o", str(br), str(path)], check=True)
            else:
                br.unlink()                                    # a stale copy would hide the mended links
    return changes
