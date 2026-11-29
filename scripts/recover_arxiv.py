"""Recover missing abstracts by first-submission date (UTC), not announcement date."""

import argparse
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

import arxiv


def identifier(value):
    return re.sub(r"v\d+$", "", value.rsplit("/abs/", 1)[-1])


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def recover(archive, start, end, categories, client):
    if start > end or (end - start).days > 30:
        raise ValueError("请选择先后顺序正确、最多 31 天的日期范围。")
    directory = archive / "data"
    directory.mkdir(parents=True, exist_ok=True)
    known = {
        identifier(row["id"])
        for parent in (directory, directory / "unverified")
        for path in parent.glob("*.jsonl")
        for row in read_rows(path)
    }
    failures = 0
    day = start
    while day <= end:
        stamp = day.strftime("%Y%m%d")
        query = "(" + " OR ".join(f"cat:{cat}" for cat in categories) + ")"
        query += f" AND submittedDate:[{stamp}0000 TO {stamp}2359]"
        try:
            pending = {}
            # No max_results cap: the client paginates until all matches are read.
            search = arxiv.Search(query=query, sort_by=arxiv.SortCriterion.SubmittedDate,
                                  sort_order=arxiv.SortOrder.Ascending)
            for result in client.results(search):
                key = identifier(result.entry_id)
                if key in known or result.primary_category not in categories:
                    continue
                if result.published.date() != day or not result.summary.strip():
                    raise ValueError(f"Unexpected metadata: {result.entry_id}")
                pending[key] = {
                    "id": key, "abs": f"https://arxiv.org/abs/{key}",
                    "pdf": f"https://arxiv.org/pdf/{key}", "title": result.title,
                    "authors": [author.name for author in result.authors],
                    "categories": result.categories, "comment": result.comment,
                    "summary": result.summary, "submitted_at": result.published.isoformat(),
                    "archive_date_basis": "first_submission_utc",
                    "source": "arxiv_api_history",
                }
            if pending:
                # First-submission dates must never appear as announcement issues.
                target = directory / "unverified" / f"{day}.jsonl"
                target.parent.mkdir(parents=True, exist_ok=True)
                rows = read_rows(target) if target.exists() else []
                temporary = target.with_suffix(".jsonl.tmp")
                temporary.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n"
                                              for row in [*rows, *pending.values()]), encoding="utf-8")
                temporary.replace(target)
                known.update(pending)
            print(f"{day}: recovered {len(pending)} missing papers (first submission UTC).", flush=True)
        except Exception as error:
            failures += 1
            print(f"::error::{day}: recovery failed: {error}", flush=True)
        day += timedelta(days=1)
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--from-date", type=date.fromisoformat, required=True)
    parser.add_argument("--to-date", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    categories = {value.strip() for value in os.environ.get("CATEGORIES", "quant-ph").split(",") if value.strip()}
    if not categories or any(not re.fullmatch(r"[A-Za-z0-9.-]+", value) for value in categories):
        parser.error("Invalid categories")
    try:
        return recover(args.archive, args.from_date, args.to_date, categories,
                       arxiv.Client(page_size=100, delay_seconds=3.1, num_retries=3))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
