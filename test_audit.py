import csv
import io
import json
import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from audit import audit, Invalid, MAX_BYTES, MAX_INT, run

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
BASE = (EXAMPLES / "1-original.csv").read_bytes()
HEADER, SERVICE, MEMBER, LAST = BASE.splitlines()


def cli(*args, raw=b""):
    return subprocess.run([sys.executable, str(ROOT / "audit.py"), *args],
                          input=raw, capture_output=True, timeout=10)


class CSVTests(unittest.TestCase):
    def reject(self, raw, code):
        with self.assertRaises(Invalid) as err:
            audit(raw)
        self.assertEqual(err.exception.details["error"], code)

    def test_account_id_is_the_only_change(self):
        a = (EXAMPLES / "2-duplicate.csv").read_bytes()
        b = (EXAMPLES / "3-different-account.csv").read_bytes()
        self.assertEqual(b.replace(b"svcacct_other", b"svcacct_demo"), a)
        for data in (a, b):
            rows = csv.DictReader(io.StringIO(data.decode()))
            self.assertEqual(sum(Decimal(r["cost_usd"]) for r in rows), Decimal("38.261696"))
        self.reject(a, "duplicate")
        self.assertEqual(audit(b)["requests"], 977)

    def test_display_name_does_not_define_identity(self):
        self.reject(BASE + b"\n" + SERVICE.replace(b"CI Pipeline", b"New name"), "duplicate")

    def test_distinct_daily_keys(self):
        for old, new in [(b"11-24", b"11-25"), (b"service_account", b"member"),
                         (b"opencode", b"opencode-go"), (b"sonnet", b"other")]:
            self.assertEqual(audit(BASE + b"\n" + SERVICE.replace(old, new))["records"], 4)

    def test_precision(self):
        for amount in (1, 9, 10, 100, 101, 99999999, 100000000, MAX_INT):
            usd = format(Decimal(amount) / 10**8, ".8f")
            sample = SERVICE.replace(b"1512334800,15.123348", f"{amount},{usd}0".encode())
            result = audit(HEADER + b"\n" + sample)
            self.assertEqual(Decimal(result["cost_usd"]), Decimal(usd))
            self.assertEqual(result["cost_micro_cents"], amount)

    def test_reject_rounding_scientific_and_negative(self):
        for value in (b"15.12334801", b"15.123348001", b"-15.123348", b"15123348e-6", b"NaN"):
            self.reject(BASE.replace(b"15.123348", value), "amount")

    def test_bad_date_count_or_route(self):
        for old, new in [(b"2026-11-24", b"2026-02-29"), (b",412,", b",0,"),
                         (b",412,", b",1.5,"), (b"svcacct_demo", b""),
                         (b"opencode", b"https://example.org"), (b"1830211", b"-1")]:
            self.reject(BASE.replace(old, new), "row")

    def test_amount_not_double_counted(self):
        result = audit(BASE)
        self.assertEqual((result["cost_usd"], result["service_usd"]), ("23.138348", "15.123348"))
        self.assertEqual(result["largest_positive_record"], 2)
        self.assertEqual((result["first_day"], result["last_day"]), ("2026-11-23", "2026-11-24"))

    def test_zero_cost_keeps_requests(self):
        result = run(EXAMPLES / "5-zero.csv")
        self.assertEqual(result["requests"], 412)
        self.assertIsNone(result["largest_positive_record"])

    def test_invalid_csv(self):
        for change in [b'"broken', b'bare"name', b'"two"x', b"\0", b"\xff"]:
            self.reject(BASE.replace(b"CI Pipeline", change), "csv")
        self.reject(BASE + b"\nshort", "csv")
        self.reject(HEADER, "empty")

    def test_headers(self):
        for bad in (b"user_id", b"cost_usd", b"unknown"):
            self.reject(BASE.replace(b"day", bad), "header")
        self.reject(BASE.replace(b",cost_usd", b""), "header")
        self.reject(BASE.replace(b",user_name", b",currency"), "row")

    def test_quoted_newlines_bom_and_separators(self):
        expected = audit(BASE)
        for sep in (b",", b";", b"\t"):
            data = BASE.replace(b",", sep).replace(b"CI Pipeline", b'"Ops, ""EU""\nteam"')
            self.assertEqual(audit(b"\xef\xbb\xbf" + data.replace(b"\n", b"\r\n")), expected)

    def test_limits(self):
        self.reject(b"a" * (MAX_BYTES + 1), "limit")
        self.reject(BASE.replace(b"412,", str(MAX_INT).encode() + b","), "limit")
        samples = [MEMBER.replace(b"user_demo", str(i).encode()) for i in range(10001)]
        self.assertEqual(audit(b"\n".join([HEADER] + samples[:-1]))["records"], 10000)
        self.reject(b"\n".join([HEADER] + samples), "limit")

    def test_demo(self):
        p = cli("--demo", "--json")
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["matched"], 5)
        self.assertEqual([c["result"]["ok"] for c in obj["cases"]], [True, False, True, False, True])

    def test_stdin_repeats_and_privacy(self):
        p = cli("-", "--json", raw=BASE)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stderr, b"")
        self.assertEqual(p.stdout, cli(str(EXAMPLES / "1-original.csv"), "--json").stdout)
        for private in (b"CI Pipeline", b"svcacct_demo", b"claude-", b"user_demo"):
            self.assertNotIn(private, p.stdout)

    def test_errors_without_partial_totals(self):
        for name, err, record in [("2-duplicate.csv", "duplicate", 5), ("4-mismatch.csv", "amount", 2)]:
            p = cli(str(EXAMPLES / name), "--json")
            self.assertEqual(p.returncode, 1)
            result = json.loads(p.stdout)
            self.assertEqual((result["error"], result["record"]), (err, record))
            self.assertNotIn("cost_usd", result)
        p = cli(str(ROOT / "missing-private-name.csv"), "--json")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(json.loads(p.stdout)["error"], "input")
        self.assertNotIn(b"private-name", p.stdout + p.stderr)

    def test_offline(self):
        with patch("socket.socket", side_effect=AssertionError("network")):
            self.assertTrue(run(EXAMPLES / "1-original.csv")["ok"])


if __name__ == "__main__":
    unittest.main()
