"""Restore recent issues from the explicit dates in official arXiv listings."""
import argparse
import json
import os
import re
import time
from datetime import date
from urllib.request import Request, urlopen

from redate_archive import NAME, dump, key, parse_listing, rows
from pathlib import Path
from arxiv_metadata import listing_metadata, abstract_metadata
from arxiv_rss import parse_rss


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
    inline = {}
    for category in os.environ.get('CATEGORIES', 'quant-ph').split(','):
        category = category.strip()
        if not re.fullmatch(r'[A-Za-z0-9.-]+', category):
            parser.error('Invalid category')
        rss_day = None
        rss_records = {}
        rss_url = f'https://rss.arxiv.org/rss/{category}'
        try:
            with urlopen(Request(rss_url, headers={'User-Agent': 'arXiv-daily-issue-sync/1.0'}), timeout=90) as response:
                rss_day, rss_records = parse_rss(response.read(), category)
            inline.update(rss_records)
            evidence.update({identifier: (rss_day, rss_url) for identifier in rss_records})
            print(f'{category}/RSS: {rss_day}, {len(rss_records)} new submissions.', flush=True)
        except Exception as error:
            print(f'::warning::RSS unavailable or invalid ({type(error).__name__}); trying official HTML.', flush=True)
        for kind in (('pastweek',) if rss_day else ('pastweek', 'new')):
            url = f'https://arxiv.org/list/{category}/{kind}?show=2000'
            try:
                with urlopen(Request(url, headers={'User-Agent': 'arXiv-daily-issue-sync/1.0'}), timeout=60) as response:
                    content = response.read()
                    mapping, current = parse_listing(content, category)
                    if rss_day:
                        mapping = {identifier: day for identifier, day in mapping.items()
                                   if day != rss_day and identifier not in rss_records}
                    inline.update(listing_metadata(content, mapping))
            except Exception as error:
                print(f'::warning::读取或解析官方公告失败：{url}；{type(error).__name__}；HTTP {getattr(error, "code", "unknown")}', flush=True)
                continue
            print(f'{category}/{kind}: verified announcement counts: ' + json.dumps(
                {day: sum(value == day for value in mapping.values()) for day in sorted(set(mapping.values()))}), flush=True)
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
    known.update(inline)
    # Listing HTML already contains current abstracts. Recover older missing
    # metadata from public abstract pages; do not depend on export.arxiv.org.
    print(f'Abstracts available: {len(set(evidence) & set(known))}/{len(evidence)}; source=RSS/official HTML.', flush=True)
    for identifier in sorted(set(evidence) - set(known)):
        time.sleep(3.1)
        try:
            request = Request(f'https://arxiv.org/abs/{identifier}', headers={'User-Agent': 'arXiv-daily-issue-sync/1.0'})
            with urlopen(request, timeout=45) as response:
                known[identifier] = abstract_metadata(response.read(), identifier)
        except Exception as error:
            status = getattr(error, 'code', None)
            print(f'::warning::{identifier}: abstract fetch failed ({type(error).__name__}, HTTP {status}); will retry.', flush=True)
            if status == 403:
                # Respect an access denial rather than issuing requests for
                # every remaining paper on the same host in this run.
                break
    unresolved = set(evidence) - set(known)
    groups = {}
    for identifier, (day, source) in evidence.items():
        if identifier not in known:
            continue
        row = {k: v for k, v in known[identifier].items() if k != 'AI'}
        row.update(id=identifier, announcement_date=day, announcement_source=source,
                   archive_date_basis='announcement')
        groups.setdefault(day, []).append(row)
    incomplete_days = {evidence[identifier][0] for identifier in unresolved}
    for day in incomplete_days:
        groups.pop(day, None)
        print(f'::error::{day}: incomplete metadata; other complete issues will still be saved.', flush=True)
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
    if unresolved:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
