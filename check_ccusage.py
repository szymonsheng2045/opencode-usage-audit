"""Offline preflight for ccusage opencode daily --json (tested on 20.1.8)."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

SAMPLE = Path(__file__).parent / "examples" / "ccusage-opencode.json"
KEYS = ("inputTokens", "outputTokens", "cacheReadTokens",
        "cacheCreationTokens", "totalTokens")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key. Export the report again.")
    return obj


def counts(row):
    if not isinstance(row, dict) or any(
            type(row.get(k)) is not int or row[k] < 0 for k in KEYS):
        raise ValueError("Expected five nonnegative integer token counts per row.")
    return [row[k] for k in KEYS]


def inspect(doc):
    rows = doc.get("daily") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty OpenCode daily JSON report.")
    totals = counts(doc.get("totals"))
    sums = [0] * len(KEYS)
    gaps = {}
    flags = bool(doc["totals"].get("unpricedModels"))
    for row in rows:
        nums = counts(row)
        try:
            day = date.fromisoformat(row.get("date")).isoformat()
        except (TypeError, ValueError):
            raise ValueError("Expected an ISO date for each day.") from None
        if day in gaps:
            raise ValueError("Duplicate day. Use one daily report at a time.")
        gaps[day] = nums[-1] - sum(nums[:-1])
        sums = [x + y for x, y in zip(sums, nums)]
        models = row.get("modelBreakdowns", [])
        if not isinstance(models, list) or any(not isinstance(m, dict) for m in models):
            raise ValueError("Invalid model breakdown.")
        flags |= any(bool(m.get("missingPricing")) for m in models)
    if sums != totals:
        raise ValueError("Daily rows disagree with report totals. Re-export before pricing.")
    return totals, gaps, flags


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true", help="Read the bundled replay")
    src.add_argument("report", nargs="?", help="Local JSON file or - for stdin")
    args = parser.parse_args()
    try:
        raw = (SAMPLE.read_bytes() if args.demo else sys.stdin.buffer.read()
               if args.report == "-" else Path(args.report).read_bytes())
        totals, gaps, flags = inspect(json.loads(raw, object_pairs_hook=unique))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        parser.error("Cannot read the JSON report. Check the file or pipe.")
    except ValueError as exc:
        parser.error(str(exc) if len(str(exc)) < 120 else "Invalid JSON value.")
    print(f"Total {totals[-1]:,} | four fields {sum(totals[:-1]):,} | "
          f"difference {sum(gaps.values()):+,}")
    for day, gap in sorted(gaps.items()):
        if gap:
            print(f"{day}  {gap:+,}")
    if flags:
        print("Missing pricing flagged. Check rates before using a zero cost.")
    if any(gaps.values()):
        print("REVIEW: check reasoning and overlapping fields in the original export.")
        print("Do not assign the difference to a model or rate without separate evidence.")
    else:
        print("No daily arithmetic gap. This does not verify your bill.")
    return int(flags or any(gaps.values()))


if __name__ == "__main__":
    sys.exit(main())
