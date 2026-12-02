"""Restore recent issues from the explicit dates in official arXiv listings."""
import argparse
import json
import os
import re
import time
from datetime import date
from urllib.request import Request, urlopen

import arxiv
from redate_archive import NAME, dump, key, parse_listing, rows
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--from-date', type=date.fromisoformat, required=True)
    parser.add_argument('--to-date', type=date.fromisoformat, required=True)
    parser.add_argument('--manifest', type=Path)
    args = parser.parse_args()
    start, end = args.from_date.isoformat(), args.to_date.isoformat()
    if start > end:
        parser.error('Invalid date range')
    evidence = {}
    for category in os.environ.get('CATEGORIES', 'quant-ph').split(','):
        category = category.strip()
        if not re.fullmatch(r'[A-Za-z0-9.-]+', category):
            parser.error('Invalid category')
        for kind in ('pastweek', 'new'):
            url = f'https://arxiv.org/list/{category}/{kind}?show=2000'
            with urlopen(Request(url, headers={'User-Agent': 'arXiv-daily-issue-sync/1.0'}), timeout=60) as response:
                mapping, current = parse_listing(response.read(), category)
            if current:
                evidence = {identifier: item for identifier, item in evidence.items()
                            if item != (current, f'https://arxiv.org/list/{category}/pastweek?show=2000')}
            for identifier, day in mapping.items():
                evidence[identifier] = (day, url)
            time.sleep(3.1)
    evidence = {identifier: item for identifier, item in evidence.items() if start <= item[0] <= end}
    if not evidence:
        raise ValueError('No matching dated official listings; older dates need saved announcement documents')
    known = {}
    directory = args.archive / 'data'
    for parent in (directory, directory / 'unverified'):
        for path in sorted(parent.glob('*.jsonl')):
            if NAME.fullmatch(path.name):
                for row in rows(path):
                    if row.get('summary'):
                        known.setdefault(key(row), row)
    missing = sorted(set(evidence) - set(known))
    client = arxiv.Client(page_size=100, delay_seconds=3.1, num_retries=3)
    for offset in range(0, len(missing), 100):
        for result in client.results(arxiv.Search(id_list=missing[offset:offset + 100])):
            identifier = key({'id': result.entry_id})
            if not result.summary.strip():
                raise ValueError(f'Missing abstract: {identifier}')
            known[identifier] = {
                'id': identifier, 'title': result.title, 'summary': result.summary,
                'authors': [author.name for author in result.authors], 'categories': result.categories,
                'comment': result.comment, 'abs': f'https://arxiv.org/abs/{identifier}',
                'pdf': f'https://arxiv.org/pdf/{identifier}',
            }
    unresolved = set(evidence) - set(known)
    if unresolved:
        raise ValueError(f'Incomplete API metadata; no files changed: {sorted(unresolved)}')
    groups = {}
    for identifier, (day, source) in evidence.items():
        row = {k: v for k, v in known[identifier].items() if k != 'AI'}
        row.update(id=identifier, announcement_date=day, announcement_source=source,
                   archive_date_basis='announcement')
        groups.setdefault(day, []).append(row)
    for day, batch in sorted(groups.items()):
        target = directory / f'{day}.jsonl'
        if target.exists() and rows(target) == batch:
            continue
        # Preserve pre-sync data for review; dated source determines the new set.
        if target.exists():
            import shutil
            backup = directory / 'date-backups' / f'sync-{time.time_ns()}'
            backup.mkdir(parents=True)
            shutil.copy2(target, backup / target.name)
        dump(target, batch)
        print(f'{day}: {len(batch)} official new submissions restored; translations preserved.', flush=True)
    if args.manifest:
        args.manifest.write_text(json.dumps({day: len(batch) for day, batch in groups.items()}), encoding='utf-8')


if __name__ == '__main__':
    main()
