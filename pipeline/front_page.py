"""Source-backed figures and completeness checks for the fixed newspaper layout."""
import re
from .editorial.currency import DOLLAR_FIGURE

FIGURE = re.compile(DOLLAR_FIGURE + r'\+?|[£€]\s?\d[\d,.]*(?:\s*(?:trillion|billion|million|[TBMK]\b))?\+?'
                    r'|\b\d[\d,]*(?:\.\d+)?\s*(?:%|GB\b|MB\b|requests\b|models\b|pull requests\b)', re.I)


def numbers(stories):
    rows, used = [], set()
    for story in stories:
        texts = [story.get('t', ''), story.get('dek', ''), *story.get('body', []), story.get('why', '')]
        for text in texts:
            match = FIGURE.search(text)
            if not match:
                continue
            value = match[0].strip()
            if value.casefold() in used:
                continue
            # Preserve the sentence containing the actual figure, including its scope.
            sentence = next((s for s in re.split(r'(?<=[.!?])\s+', text) if value in s), text)
            rows.append([value, sentence.strip(), story['id']])
            used.add(value.casefold())
            break
        if len(rows) == 5:
            break
    return rows


def require_complete_sections(page):
    if page['issue'] < '2026-12-27':
        return
    stories = page['stories']
    known = {s['id'] for s in stories}
    rows = page.get('nums') or []
    if len(rows) != 5 or len({r[2] for r in rows}) != 5 or any(not r[0] or not r[1] or r[2] not in known for r in rows):
        raise ValueError('Day in numbers requires five sourced figures linked to five distinct stories')
    if len(page.get('brief') or []) != 3:
        raise ValueError('Front page requires three brief stories')
    missing = {'AI', 'Technology', 'Business', 'Founders', 'Launches', 'Geopolitics'} - {s.get('cat') for s in stories}
    if missing:
        raise ValueError('Newspaper sections cannot be empty: ' + ', '.join(sorted(missing)))
