"""Synchronize official issues and resume unfinished translations unattended."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from redate_archive import key, rows

ROOT = Path(__file__).resolve().parents[1]


def pending(raw, translated):
    existing = {key(row): row.get('AI') or {} for row in translated}
    return [key(row) for row in raw
            if not (existing.get(key(row), {}).get('abstract_zh') or '').strip()
            or 'application_tags' not in existing.get(key(row), {})]


def run(*args):
    return subprocess.run([sys.executable, *map(str, args)], cwd=ROOT).returncode


def complete_issue(directory, day):
    original = directory / f'{day}.jsonl'
    translated = directory / f'{day}_AI_enhanced_Chinese.jsonl'
    if not original.exists() or not translated.exists():
        return False
    raw = rows(original)
    return bool(raw) and all(row.get('announcement_date') == day for row in raw) and not pending(raw, rows(translated))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    args = parser.parse_args()
    archive = args.archive.resolve()
    today = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    failures = 0
    problems = []
    with tempfile.TemporaryDirectory() as temporary:
        manifest = Path(temporary) / 'issues.json'
        if complete_issue(archive / 'data', today.isoformat()):
            print('Today is already archived with complete translations; skipping external fetch.', flush=True)
            sync_code = 0
        else:
            sync_code = run(ROOT / 'scripts/sync_announcements.py', '--archive', archive,
                            '--from-date', today - timedelta(days=14), '--to-date', today,
                            '--manifest', manifest)
        failures += bool(sync_code)
        if sync_code:
            problems.append({'stage': 'sync_announcements', 'exit_code': sync_code})
            print(f'::error::官方公告同步失败（退出码 {sync_code}）。即使已有日期全部翻译完成，同步步骤仍需修复。')
        expected = json.loads(manifest.read_text()) if manifest.exists() else {}
    dates = set(expected)
    directory = archive / 'data'
    # Known unfinished issues remain eligible after leaving the rolling list.
    for path in directory.glob('????-??-??.jsonl'):
        batch = rows(path)
        if batch and all(row.get('announcement_date') == path.stem for row in batch):
            dates.add(path.stem)
    status = {}
    for day in sorted(dates, reverse=True):
        raw_file = directory / f'{day}.jsonl'
        translated_file = directory / f'{day}_AI_enhanced_Chinese.jsonl'
        raw = rows(raw_file)
        translated = rows(translated_file) if translated_file.exists() else []
        missing = pending(raw, translated)
        if day in expected and len({key(row) for row in raw}) != expected[day]:
            raise ValueError(f'{day}: official count mismatch')
        attempted = bool(missing)
        if missing:
            print(f'{day}: {len(missing)} papers require translation or tags.', flush=True)
            if not os.environ.get('OPENAI_API_KEY', '').strip():
                print('::error::Missing OPENAI_API_KEY; English data will still be archived.')
                failures += 1
                problems.append({'stage': 'credentials', 'date': day, 'reason': 'missing_api_key'})
            else:
                code = run(ROOT / 'ai/enhance.py', '--resume', '--max_workers', '3', '--data', raw_file)
                failures += bool(code)
                if code:
                    problems.append({'stage': 'translation', 'date': day, 'exit_code': code})
                translated = rows(translated_file) if translated_file.exists() else []
                missing = pending(raw, translated)
                failures += bool(missing)
                if missing:
                    problems.append({'stage': 'translation_pending', 'date': day, 'paper_ids': missing})
        if translated_file.exists() and (attempted or not (directory / f'{day}.md').exists()):
            code = run(ROOT / 'to_md/convert.py', '--data', translated_file)
            failures += bool(code)
            if code:
                problems.append({'stage': 'markdown', 'date': day, 'exit_code': code})
        status[day] = {'papers': len(raw), 'pending': len(missing)}
    target = archive / 'assets/update-status.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(status, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    diagnostics = {'sync_exit_code': sync_code, 'issues': status, 'problems': problems}
    (target.parent / 'update-diagnostics.json').write_text(
        json.dumps(diagnostics, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as stream:
            stream.write('## arXiv 更新检查\n\n| 日期 | 原始论文 | 待完成 |\n|---|---:|---:|\n')
            for day, counts in status.items():
                stream.write(f"| {day} | {counts['papers']} | {counts['pending']} |\n")
            stream.write('\n官方同步退出码：' + str(sync_code) + '\n\n')
            for problem in problems:
                stream.write('- ' + json.dumps(problem, ensure_ascii=False) + '\n')
    print(json.dumps(status, ensure_ascii=False), flush=True)
    if failures:
        print('::error::Incomplete updates; saved progress will be retried by the next run.')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
