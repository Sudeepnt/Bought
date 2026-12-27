"""Require an attributed editorial fit review for each daily video story."""

def require_selection(issue, videos, stories):
    if issue < '2026-12-28':
        return
    lookup = {s.get('uid') or s.get('id'): s for s in stories}
    buckets = set()
    for video in videos:
        bucket = video.get('bucket')
        primary = {'geopolitics': 'tech_geopolitics', 'technology': 'product_launch', 'business': 'company_development'}.get(bucket)
        if not primary or bucket in buckets:
            raise ValueError('Require one reviewed roundup per video category')
        buckets.add(bucket)
        ids = [c.get('id') or c.get('slug') for c in video['chapters']]
        review = video.get('selection_review') or []
        if len(review) != 10 or [r.get('id') for r in review] != ids:
            raise ValueError('Every video story needs an ordered category-fit review')
        fits = []
        for row in review:
            story = lookup[row['id']]
            source = story.get('source_url') or story['src'][1]
            if row.get('source_url') != source or len((row.get('reason') or '').split()) < 8:
                raise ValueError('Category-fit review requires original-source evidence and a specific reason')
            kind = row.get('kind')
            if kind not in {primary, 'supporting_technology'} or (bucket == 'business' and kind != primary):
                raise ValueError('Story does not fit its video category')
            fits.append(kind == primary)
        if sum(fits) < 6 or not fits[0] or any(not fits[i] and fits[i+1] for i in range(9)):
            raise ValueError('Genuine category developments must form the majority and lead the roundup')
    if buckets != {'geopolitics', 'technology', 'business'}:
        raise ValueError('Three reviewed video categories required')
