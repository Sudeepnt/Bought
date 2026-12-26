"""Counts from recorded intake runs, kept separate from the cumulative story pool."""
from __future__ import annotations

import json
from pathlib import Path
import argparse
from datetime import date, datetime, timezone
import os


def require_recorded_snapshot(stats):
    """Daily assembly consumes the software's saved counters, never authored totals."""
    try:
        saved = json.loads(Path(stats['evidence']).read_text())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError('Recorded intake statistics evidence is missing') from exc
    keys = ('read', 'sources', 'duplicates', 'unique', 'on_brief', 'off_brief', 'expired',
            'scope', 'snapshot_at', 'intake_job', 'intake_at', 'scrape')
    if any(stats.get(key) != saved.get(key) for key in keys):
        raise ValueError('Newsroom statistics must match the recorded intake snapshot')


def scrape_run(row):
    if row is None:
        return None
    sources = json.loads(row['stats'])
    if not isinstance(sources, dict) or not sources:
        return None
    totals = dict(feeds_attempted=0, feeds_failed=0, items_seen=0, new_items=0, skipped_items=0)
    for stats in sources.values():
        attempted = stats.get('feeds', 1)
        failed = stats.get('failed', int(bool(stats.get('error'))))
        counts = [attempted, failed, stats.get('seen'), stats.get('new'), stats.get('skipped', 0)]
        if any(type(n) is not int or n < 0 for n in counts) or failed > attempted:
            raise ValueError('Recorded scrape counters are invalid')
        for key, value in zip(totals, counts):
            totals[key] += value
    return dict(run_id=row['id'], completed_at=row['at'], **totals)


def enrich_issue(issue):
    """Add an existing edition's own recorded run counters, without republishing."""
    from . import desk as dk, daily_release
    issue = date.fromisoformat(issue).isoformat()
    base = daily_release.root_for(issue)
    path = dk.public_dir()/'issues'/issue/'issue.json'
    original = path.read_bytes()
    page = json.loads(original)
    stats = page['stats']
    require_recorded_snapshot(stats)
    job = stats.get('intake_job', '')
    if not str(job).startswith('intake-run:'):
        raise ValueError('No recorded intake run belongs to this edition')
    desk = dk.connect()
    row = desk.execute('SELECT id,at,stats FROM runs WHERE id=?', (int(job.split(':')[1]),)).fetchone()
    run = scrape_run(row)
    if run is None or run['completed_at'] != stats.get('intake_at'):
        raise ValueError('Missing or mismatched original intake run')
    if stats.get('scrape') == run:
        return dict(issue=issue, changed=False)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = base/'stats-revisions'/stamp
    backup.mkdir(parents=True)
    evidence = Path(stats['evidence'])
    if evidence.resolve() != (base/'intake-stats.json').resolve():
        raise ValueError('Unexpected intake evidence path')
    old_evidence = evidence.read_bytes()
    (backup/'issue.json').write_bytes(original)
    (backup/'intake-stats.json').write_bytes(old_evidence)
    saved = json.loads(old_evidence)
    saved['scrape'] = run
    stats['scrape'] = run
    page['statistics_revised_at'] = datetime.now(timezone.utc).isoformat()
    def atomic(target, data):
        tmp = target.with_name(target.name+'.stats.tmp')
        tmp.write_bytes(data)
        os.chmod(tmp, target.stat().st_mode & 0o777)
        os.replace(tmp, target)
    assert path.read_bytes() == original and evidence.read_bytes() == old_evidence, 'Edition changed during statistics repair'
    atomic(evidence, (json.dumps(saved, indent=2)+'\n').encode())
    try:
        atomic(path, (json.dumps(page, ensure_ascii=False, indent=1)+'\n').encode())
    except BaseException:
        atomic(evidence, old_evidence)
        raise
    for suffix in ('.br', '.gz'):
        path.with_name(path.name+suffix).unlink(missing_ok=True)
    return dict(issue=issue, changed=True, scrape=run, backup=str(backup))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Restore true scrape counters from an edition\'s original saved run, without publishing or emailing.')
    parser.add_argument('--issue', required=True)
    print(json.dumps(enrich_issue(parser.parse_args().issue), indent=2))
