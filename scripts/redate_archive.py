"""Refile papers using dates explicitly printed on official arXiv listings."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from lxml import html


NAME = re.compile(r"(\d{4}-\d{2}-\d{2})(?:_AI_enhanced_(Chinese|English))?\.jsonl")


def key(row):
    return re.sub(r"v\d+$", "", row["id"].rsplit("/abs/", 1)[-1])


def text(node):
    return " ".join(node.text_content().split())


def parse_listing(content, category):
    root = html.fromstring(content)
    pages = root.xpath('//*[@id="dlpage"]')
    if not pages:
        raise ValueError("Missing arXiv listing container")
    page = pages[0]
    current = None
    for heading in page.xpath('.//h3'):
        match = re.fullmatch(r"Showing new listings for \w+, (\d+ \w+ \d{4})", text(heading))
        if match:
            current = datetime.strptime(match[1], "%d %B %Y").date().isoformat()
    mapping = {}
    groups = []
    for listing in page.xpath('.//dl'):
        active = None
        for node in listing:
            if node.tag == 'h3':
                heading = text(node)
                new = re.fullmatch(r"New submissions \(showing (\d+) of (\d+) entries\)", heading)
                historical = re.fullmatch(r"\w+, (\d+ \w+ \d{4}) \(showing (\d+) of (\d+) entries ?\)", heading)
                if new and current:
                    active = [current, int(new[1]), int(new[2]), 0]
                elif historical and not current:
                    active = [datetime.strptime(historical[1], '%d %b %Y').date().isoformat(),
                              int(historical[2]), int(historical[3]), 0]
                else:
                    active = None
                if active:
                    groups.append(active)
            elif node.tag == 'dt' and active is not None:
                active[3] += 1
                details = node.getnext()
                if details is None or details.tag != 'dd':
                    raise ValueError('Missing listing metadata')
                primary = details.xpath('.//span[contains(concat(" ",normalize-space(@class)," ")," primary-subject ")]')
                if not primary:
                    raise ValueError('Missing primary subject')
                if not text(primary[0]).endswith(f'({category})'):
                    continue
                links = node.xpath('.//a[@title="Abstract"]/@href')
                if len(links) != 1 or '/abs/' not in links[0]:
                    raise ValueError('Missing abstract link')
                identifier = key({'id': links[0]})
                if identifier in mapping and mapping[identifier] != active[0]:
                    raise ValueError(f'Conflicting announcement dates for {identifier}')
                mapping[identifier] = active[0]
    if not groups or any(shown != total or count != total for _, shown, total, count in groups):
        raise ValueError('Incomplete or unsupported dated listing; no files changed')
    return mapping, current


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def dump(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in records), encoding='utf-8')


def rearrange(archive, start, end, evidence, snapshots):
    directory = archive / 'data'
    records = {}
    touched = []
    # Include pending records, so repeating this operation can resolve them later.
    for parent in (directory, directory / 'unverified'):
        for path in sorted(parent.glob('*.jsonl')):
            match = NAME.fullmatch(path.name)
            if not match:
                continue
            original = rows(path)
            retained = []
            for row in original:
                identifier = key(row)
                printed = row.get('announcement_date')
                if printed and row.get('archive_date_basis') != 'first_submission_utc':
                    date.fromisoformat(printed)
                else:
                    printed = None
                verified = evidence.get(identifier, {}).get('date') or printed
                if not (start <= match[1] <= end or (verified and start <= verified <= end)):
                    retained.append(row)
                    continue
                candidate = dict(row)
                candidate['id'] = identifier
                candidate['previous_archive_dates'] = sorted(set(row.get('previous_archive_dates', [])) | {match[1]})
                candidate.pop('announcement_date', None)
                if verified:
                    candidate['announcement_date'] = verified
                    candidate['archive_date_basis'] = 'announcement'
                    if identifier in evidence:
                        candidate['announcement_source'] = evidence[identifier]['source']
                previous = records.get(identifier)
                if previous:
                    # Prefer a Chinese translation and preserve richer AI data.
                    a, b = previous.get('AI') or {}, candidate.get('AI') or {}
                    score = lambda ai: (bool(ai.get('abstract_zh')), len(json.dumps(ai)))
                    candidate['AI'] = a if score(a) >= score(b) else b
                    if not verified and previous.get('announcement_date'):
                        for field in ('announcement_date', 'announcement_source', 'archive_date_basis'):
                            if field in previous:
                                candidate[field] = previous[field]
                records[identifier] = candidate
            if len(retained) != len(original):
                touched.append((path, retained))
    if not records:
        raise ValueError('No archived papers in this range')
    groups, pending = defaultdict(list), defaultdict(list)
    for row in records.values():
        if row.get('announcement_date'):
            groups[row['announcement_date']].append(row)
        else:
            row['archive_date_basis'] = 'unverified'
            pending[(row.get('submitted_at') or start)[:10]].append(row)
    with tempfile.TemporaryDirectory() as temp:
        staged = Path(temp)
        for day, batch in groups.items():
            # A move across the requested range must not overwrite unrelated papers
            # already in the destination day's files.
            preserved = {}
            for existing in directory.glob(f'{day}*.jsonl'):
                if not NAME.fullmatch(existing.name):
                    continue
                for row in rows(existing):
                    identifier = key(row)
                    if identifier not in records:
                        old = preserved.get(identifier)
                        if old is None or (row.get('AI') and not old.get('AI')):
                            preserved[identifier] = row
            batch.extend(preserved.values())
            dump(staged / f'{day}.jsonl', [{k: v for k, v in row.items() if k != 'AI'} for row in batch])
            translated = [row for row in batch if row.get('AI')]
            if translated:
                target = staged / f'{day}_AI_enhanced_Chinese.jsonl'
                dump(target, translated)
                subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'to_md/convert.py'),
                                '--data', str(target)], check=True)
        for day, batch in pending.items():
            dump(staged / 'unverified' / f'{day}.jsonl', batch)
        # Backup every path that will be rewritten, including stale Markdown.
        paths = {path for path, _ in touched}
        paths |= {directory / path.relative_to(staged) for path in staged.rglob('*') if path.is_file()}
        paths |= {path.with_name(path.name[:10] + '.md') for path, _ in touched if path.parent == directory}
        backup = directory / 'date-backups' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        for path in paths:
            if path.exists():
                dest = backup / path.relative_to(directory)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
        backup.mkdir(parents=True, exist_ok=True)
        for name, content in snapshots.items():
            (backup / name).write_bytes(content)
        report = {'range': [start, end], 'dates': {day: len(batch) for day, batch in sorted(groups.items())},
                  'unverified': sum(map(len, pending.values())), 'unique_papers': len(records),
                  'evidence': evidence}
        (backup / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        for path, retained in touched:
            if retained:
                dump(path, retained)
            else:
                path.unlink()
            if path.parent == directory:
                path.with_name(path.name[:10] + '.md').unlink(missing_ok=True)
        for path in staged.rglob('*'):
            if path.is_file():
                dest = directory / path.relative_to(staged)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
    print(json.dumps({k: v for k, v in report.items() if k != 'evidence'}, ensure_ascii=False))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--from-date', type=date.fromisoformat, required=True)
    parser.add_argument('--to-date', type=date.fromisoformat, required=True)
    parser.add_argument('--listing', action='append', default=[], metavar='CATEGORY=HTML_FILE',
                        help='Use a saved official dated listing; repeat for older announcement documents.')
    args = parser.parse_args()
    if args.from_date > args.to_date:
        parser.error('Start date must be no later than end date')
    evidence, snapshots = {}, {}
    for entry in args.listing:
        category, separator, filename = entry.partition('=')
        if not separator or not re.fullmatch(r'[A-Za-z0-9.-]+', category):
            parser.error('Use --listing CATEGORY=HTML_FILE')
        content = Path(filename).read_bytes()
        mapping, _ = parse_listing(content, category)
        source = f'saved-listing:{Path(filename).name}'
        for identifier, day in mapping.items():
            if identifier in evidence and evidence[identifier]['date'] != day:
                raise ValueError(f'Conflicting saved dates: {identifier}')
            evidence[identifier] = {'date': day, 'source': source}
        snapshots[f'saved-{len(snapshots)}.html'] = content
    if args.listing:
        rearrange(args.archive, args.from_date.isoformat(), args.to_date.isoformat(), evidence, snapshots)
        return
    for category in os.environ.get('CATEGORIES', 'quant-ph').split(','):
        category = category.strip()
        if not re.fullmatch(r'[A-Za-z0-9.-]+', category):
            parser.error('Invalid category')
        for kind in ('pastweek', 'new'):
            url = f'https://arxiv.org/list/{category}/{kind}?show=2000'
            request = Request(url, headers={'User-Agent': 'arXiv-daily-date-repair/1.0'})
            with urlopen(request, timeout=60) as response:
                content = response.read()
            mapping, current = parse_listing(content, category)
            # A current new-submissions snapshot takes priority over the rolling list.
            if current:
                evidence = {identifier: item for identifier, item in evidence.items()
                            if item['date'] != current or item['source'] != f'https://arxiv.org/list/{category}/pastweek?show=2000'}
            for identifier, day in mapping.items():
                if identifier in evidence and evidence[identifier]['date'] != day and not current:
                    raise ValueError(f'Conflicting official dates: {identifier}')
                evidence[identifier] = {'date': day, 'source': url}
            snapshots[f'{category}-{kind}.html'] = content
            time.sleep(3.1)
    rearrange(args.archive, args.from_date.isoformat(), args.to_date.isoformat(), evidence, snapshots)


if __name__ == '__main__':
    main()
