#!/usr/bin/env python3
"""Offline audit of one OpenCode Console usage CSV. Python 3.9+, standard library."""
import argparse
import csv
import io
import json
import re
import sys
from datetime import date
from pathlib import Path

VERSION = "1.0.0"
MAX_BYTES = 2_000_000
MAX_INT = 2**53 - 1
UNIT = 100_000_000
KEY = ("day", "user_type", "user_id", "provider", "model")
COUNTS = ("requests", "input_tokens", "output_tokens", "cache_read_tokens",
          "cache_write_5m_tokens", "cache_write_1h_tokens")
REQUIRED = set(KEY + COUNTS + ("cost_micro_cents", "cost_usd"))
OPTIONAL = {"user_name", "currency", "currency_code"}
HINTS = {
    "input": "Check that the local file is readable.",
    "limit": "Split by date. Check byte, row and exact integer limits.",
    "csv": "Use well-formed UTF-8 CSV with matching column counts.",
    "header": "Use a Console usage export with unique headers and both cost columns.",
    "empty": "No usage records. Check the workspace and date range.",
    "row": "Check day, account, provider, model, request count, token counts and USD currency.",
    "duplicate": "Same UTC day, account type and ID, provider and model. Check overlapping exports.",
    "amount": "Check both cost columns against the original export. One dollar is 100000000 micro-cents.",
}


class Invalid(Exception):
    def __init__(self, code, record=None, original=None):
        self.details = {"ok": False, "error": code, "hint": HINTS[code]}
        if record is not None:
            self.details["record"] = record
        if original is not None:
            self.details["first_record"] = original
        super().__init__(code)


def usd(units):
    whole, frac = divmod(units, UNIT)
    return f"{whole}." + f"{frac:08}".rstrip("0").ljust(2, "0")


def integer(value, record, code="row"):
    if not re.fullmatch("[0-9]+", value):
        raise Invalid(code, record)
    digits = value.lstrip("0") or "0"
    if len(digits) > 16 or int(digits) > MAX_INT:
        raise Invalid("limit", record)
    return int(digits)


def amount(row, record):
    units = integer(row["cost_micro_cents"], record, "amount")
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{1,8})0*)?", row["cost_usd"])
    if not match:
        raise Invalid("amount", record)
    fraction = (match[2] or "").ljust(8, "0")
    if integer(match[1], record, "amount") * UNIT + int(fraction) != units:
        raise Invalid("amount", record)
    return units


def daily_key(row, record):
    day, kind, uid, provider, model = key = tuple(row[k] for k in KEY)
    try:
        if not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
            raise ValueError
        date.fromisoformat(day)
    except ValueError:
        raise Invalid("row", record) from None
    if (kind not in {"service_account", "member"} or not 1 <= len(uid) <= 256
            or re.search(r"[\x00-\x1f]", uid)):
        raise Invalid("row", record)
    for value in (provider, model):
        if (not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,119}", value)
                or ".." in value
                or re.match(r"sk[-_]|(?:file|https?):|AKIA|AIza|(?:sub)?total$", value, re.I)):
            raise Invalid("row", record)
    if any(row.get(k, "USD").upper() != "USD" for k in ("currency", "currency_code")):
        raise Invalid("row", record)
    return key


def records(raw):
    if len(raw) > MAX_BYTES:
        raise Invalid("limit")
    try:
        text = raw.decode("utf-8-sig")
        if "\0" in text or "\ufffd" in text:
            raise Invalid("csv")
        header = text.partition("\n")[0].partition("\r")[0]
        delimiter = "\t" if "\t" in header else ";" if ";" in header and "," not in header else ","
        # csv.reader accepts bare quotes inside unquoted fields. Reject those too.
        start = True
        quoted = False
        columns = 1
        for char in text:
            if char == '"':
                if not (start or quoted):
                    raise Invalid("csv")
                quoted = not quoted
                start = not quoted  # permits a second quote in an escaped pair
            elif not quoted:
                start = char in (delimiter, "\r", "\n")
                if char == delimiter:
                    columns += 1
                    if columns > 60:
                        raise Invalid("header")
                elif char in "\r\n":
                    columns = 1
        if quoted:
            raise Invalid("csv")
        for fields in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True):
            if len(fields) > 60:
                raise Invalid("header")
            if len(fields) > 1 or (fields and fields[0].strip()):
                yield [v.strip() for v in fields]
    except (UnicodeError, csv.Error):
        raise Invalid("csv") from None


def audit(raw):
    lines = records(raw)
    fields = [v.lower() for v in next(lines, [])]
    if (len(set(fields)) != len(fields) or not REQUIRED.issubset(fields)
            or set(fields) - REQUIRED - OPTIONAL):
        raise Invalid("header")
    seen = {}
    total = service = requests = zero = 0
    first = last = ""
    top_record = None
    top = 0
    for n, values in enumerate(lines, 2):
        if n > 10001:
            raise Invalid("limit", n)
        if len(fields) != len(values):
            raise Invalid("csv", n)
        row = dict(zip(fields, values))
        key = daily_key(row, n)
        if key in seen:
            raise Invalid("duplicate", n, seen[key])
        seen[key] = n
        cost = amount(row, n)
        count = integer(row["requests"], n)
        for col in COUNTS[1:]:
            integer(row[col], n)
        if cost and not count:
            raise Invalid("row", n)
        total += cost
        requests += count
        if max(total, requests) > MAX_INT:
            raise Invalid("limit", n)
        if row["user_type"] == "service_account":
            service += cost
        if cost > top:
            top, top_record = cost, n
        if not cost:
            zero += 1
        first = min(first or key[0], key[0])
        last = max(last, key[0])
    if not seen:
        raise Invalid("empty")
    return {"ok": True, "records": len(seen), "first_day": first, "last_day": last,
            "requests": requests, "cost_micro_cents": total, "cost_usd": usd(total),
            "service_usd": usd(service), "zero_cost_records": zero,
            "largest_positive_record": top_record}


def run(path):
    try:
        if path == "-":
            data = sys.stdin.buffer.read(MAX_BYTES + 1)
        else:
            with open(path, "rb") as file:
                data = file.read(MAX_BYTES + 1)
        return audit(data)
    except OSError:
        return Invalid("input").details
    except Invalid as error:
        return error.details


CASES = [
    ("1-original.csv", {"ok": True, "cost_usd": "23.138348", "requests": 565}),
    ("2-duplicate.csv", {"error": "duplicate", "record": 5, "first_record": 2}),
    ("3-different-account.csv", {"ok": True, "cost_usd": "38.261696", "requests": 977}),
    ("4-mismatch.csv", {"error": "amount", "record": 2}),
    ("5-zero.csv", {"ok": True, "cost_usd": "0.00", "requests": 412, "zero_cost_records": 1}),
]


def describe(result):
    if not result["ok"]:
        where = f" at record {result['record']}" if "record" in result else ""
        if "first_record" in result:
            where += f" (first seen at {result['first_record']})"
        return result["error"] + where + ". " + result["hint"]
    return (f"{result['first_day']} to {result['last_day']} UTC | {result['requests']} requests | "
            f"USD {result['cost_usd']} reported | USD {result['service_usd']} service accounts | "
            f"{result['zero_cost_records']} zero-cost records")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("file", nargs="?", help="local CSV path or - for standard input")
    mode.add_argument("--demo", action="store_true", help="verify five bundled examples")
    parser.add_argument("--json", action="store_true", help="one JSON object on stdout")
    args = parser.parse_args()
    if args.demo:
        cases = []
        for name, expected in CASES:
            actual = run(Path(__file__).parent / "examples" / name)
            matched = all(actual.get(k) == v for k, v in expected.items())
            cases.append({"file": name, "matched": matched, "result": actual})
            if not args.json:
                print("PASS" if matched else "FAIL", name, describe(actual))
        count = sum(c["matched"] for c in cases)
        result = {"ok": count == len(cases), "matched": count, "cases": cases}
        if not args.json:
            print(f"{count}/{len(cases)} matched, including expected rejections.")
    else:
        result = run(args.file)
        if not args.json:
            print(describe(result))
            if result["ok"]:
                if result["largest_positive_record"]:
                    print("Review record", result["largest_positive_record"], "first (header = 1).")
                print("Usage alone cannot prove an overcharge or explain a zero-cost row.")
    if args.json:
        print(json.dumps({"version": VERSION, **result}, sort_keys=True))
    return 0 if result["ok"] else 2 if result.get("error") == "input" else 1


if __name__ == "__main__":
    sys.exit(main())
