"""Fetch and verify only the latest issue; historical repair is a separate job."""
import argparse
import json
import os
import re
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

from arxiv_rss import parse_rss
from arxiv_metadata import listing_metadata
from redate_archive import dump, key, parse_listing, rows


def fetch_latest(categories):
    dates, papers = set(), {}
    for category in categories:
        if not re.fullmatch(r'[A-Za-z0-9.-]+', category):
            raise ValueError('Invalid arXiv category')
        source = f'https://rss.arxiv.org/rss/{category}'
        try:
            with urlopen(Request(source, headers={'User-Agent': 'quantum-daily-latest/1.0'}), timeout=90) as response:
                day, batch = parse_rss(response.read(), category)
        except Exception as error:
            print(f'::warning::{category}: RSS failed ({type(error).__name__}); checking official latest listing.', flush=True)
            source = f'https://arxiv.org/list/{category}/new?show=2000'
            with urlopen(Request(source, headers={'User-Agent': 'quantum-daily-latest/1.0'}), timeout=90) as response:
                content = response.read()
            mapping, day = parse_listing(content, category)
            batch = listing_metadata(content, mapping)
            if not day or set(batch) != set(mapping):
                raise ValueError(f'{category}: latest official listing is incomplete')
        date.fromisoformat(day)
        dates.add(day)
        for identifier, row in batch.items():
            row.update(id=identifier, announcement_date=day, archive_date_basis='announcement', announcement_source=source)
            papers.setdefault(identifier, row)
        print(f'{category}: {day}, {len(batch)} new submissions from {source}', flush=True)
    if len(dates) != 1:
        raise ValueError('Categories have different announcement dates; retry after the feeds update')
    return dates.pop(), list(papers.values())


def incomplete(raw, enhanced):
    ai = {key(row): row.get('AI') or {} for row in enhanced}
    return [key(row) for row in raw if not (ai.get(key(row), {}).get('abstract_zh') or '').strip()
            or 'application_tags' not in ai.get(key(row), {})]


def prepare(archive, day, batch):
    if any(row.get('announcement_date') != day for row in batch):
        raise ValueError('Paper announcement dates disagree')
    if len({key(row) for row in batch}) != len(batch):
        raise ValueError('Duplicate paper IDs in the latest issue')
    if not batch:
        return {'date': day, 'count': 0, 'has_papers': False, 'needs_translation': False}
    directory = archive / 'data'
    enhanced = directory / f'{day}_AI_enhanced_Chinese.jsonl'
    existing = rows(enhanced) if enhanced.exists() else []
    previous = {key(row): row.get('AI') or {} for row in existing}
    # Seed only this issue with existing translations. Remove stale IDs, and
    # normalize version suffixes before the enhancer's --resume merge.
    raw = [{name: value for name, value in row.items() if name != 'AI'} for row in batch]
    dump(directory / f'{day}.jsonl', raw)
    if enhanced.exists():
        dump(enhanced, [{**row, 'AI': previous.get(key(row), {})} for row in raw])
    missing = incomplete(raw, existing)
    return {'date': day, 'count': len(raw), 'has_papers': True, 'needs_translation': bool(missing)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['fetch', 'verify'])
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--date', type=date.fromisoformat)
    args = parser.parse_args()
    if args.command == 'fetch':
        categories = sorted({value.strip() for value in os.environ.get('CATEGORIES', 'quant-ph').split(',') if value.strip()})
        if not categories:
            parser.error('No categories selected')
        day, batch = fetch_latest(categories)
        result = prepare(args.archive, day, batch)
        print(json.dumps(result), flush=True)
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
                for name, value in result.items():
                    stream.write(f'{name}={str(value).lower() if isinstance(value, bool) else value}\n')
        return 0
    if not args.date:
        parser.error('--date is required for verify')
    day = args.date.isoformat()
    raw = rows(args.archive / 'data' / f'{day}.jsonl')
    enhanced = args.archive / 'data' / f'{day}_AI_enhanced_Chinese.jsonl'
    missing = incomplete(raw, rows(enhanced) if enhanced.exists() else [])
    report = args.archive / 'assets/update-status.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    status = json.loads(report.read_text()) if report.exists() else {}
    status[day] = {'papers': len(raw), 'pending': len(missing)}
    report.write_text(json.dumps(status, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    message = f'{day}: {len(raw)} papers, {len(missing)} pending.'
    print(message, flush=True)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(message + '\n')
    if missing:
        print(f'::error::{day}: incomplete translation/tagging for IDs: ' + ', '.join(missing))
    return 1 if missing else 0


if __name__ == '__main__':
    raise SystemExit(main())
