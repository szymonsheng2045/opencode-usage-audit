# OpenCode Usage Audit

Check an OpenCode Console usage CSV for duplicate daily records and mismatched `cost_usd` and `cost_micro_cents` values. This free Python CLI runs offline with the standard library. It needs no API key, browser session, extension or account. It sends no telemetry.

[Inspect the one-field difference between cases 2 and 3](https://szymonsheng2045.github.io/opencode-usage-audit/)

**Can two identical costs both be valid?** Yes. [Case 2](examples/2-duplicate.csv) and [case 3](examples/3-different-account.csv) each add up to **$38.261696** before validation. Change just one account ID and a duplicate becomes a valid record. Run both below.

[Check a file in your browser at A2A Crucible](https://a2a-crucible.xyz/opencode-go-charges/#gh-audit-readme) · [Download the source ZIP](https://github.com/szymonsheng2045/opencode-usage-audit/archive/refs/heads/main.zip) · [Test results](https://github.com/szymonsheng2045/opencode-usage-audit/actions/workflows/checks.yml)

![Three CLI examples showing a duplicate, a different account and a cost mismatch](examples/opencode-usage-audit.png)

## Check a ccusage OpenCode daily report

Does the sum of input, output, cache reads and cache writes equal the reported total **on each day**? Check before repricing. Python 3.9+ works offline. The demo includes a deliberate review case and needs no installation of ccusage.

    python3 check_ccusage.py --demo

Expect **229,745 total**, **213,853 across four fields**, **+15,892 to review** and a missing-price warning. To check your own report, run this locally with an installed ccusage CLI (tested with 20.1.8). No upload is needed.

    ccusage opencode daily --offline --json --no-cost | python3 check_ccusage.py -

Or use `python3 check_ccusage.py daily.json`. Exit 0 means the daily sums match with no detected missing-price flag, 1 means review, and 2 means invalid input. The JSON does not always identify the source agent. Use a single OpenCode daily export. A zero gap says nothing about payment or rate accuracy.

### Reproduce the difference

[This fixture](examples/ccusage-opencode.json) comes from **replaying** the [18 public run counts](examples/opencode-runs.csv) in a temporary SQLite database. Dates and message structure are synthetic. The original generated counts include reasoning. The first replay splits that field into visible output and reasoning. The control groups both under output, keeping total usage constant. To reproduce on macOS or Linux, replace the last argument with the path to your installed ccusage 20.1.8 executable.

    python3 replay_ccusage.py /path/to/ccusage > split.json
    python3 replay_ccusage.py --fold /path/to/ccusage > folded.json
    python3 check_ccusage.py split.json
    python3 check_ccusage.py folded.json

| Replay | Input | Output | Cache reads | Cache writes | Reported total | Difference |
|---|---:|---:|---:|---:|---:|---:|
| Separate reasoning | 63,445 | 6,024 | 144,384 | 0 | 229,745 | +15,892 |
| Folded into output | 63,445 | 21,916 | 144,384 | 0 | 229,745 | 0 |

The gap matches the two known reasoning counts (6,633 and 9,259) **in this fixture only**. Both runs have missing pricing flags. A positive gap alone cannot establish an overcharge, identify a model or tell you which rate applies. Check the original token definitions before pricing. A daily aggregate also cannot tell you how many tasks passed.

## When does a cheaper model cost more?

Run `python3 reprice.py` with the [18 anonymized runs](examples/opencode-runs.csv). It works offline. To test your own usage, [drop an existing OpenCode session into the browser calculator](https://a2a-crucible.xyz/opencode-go-vs-zen/#gh-task). Keep all raw session files private.

Both models ran under **free** OpenCode routes. Each completed the same three small coding tasks three times. All 18 passed the task-specific tests. The amounts below **simulate** paid rates at 10,000 accepted tasks with the same mix. We did not run the candidate through Novita or measure paid savings.

| Scenario | Projected cost | Savings vs baseline |
| --- | ---: | ---: |
| DeepSeek V4.1 Flash at standard rates | $8.27 | — |
| HY4 Flash at alternative rates | $7.27 | +$1.00 |
| HY4 with all cache reads billed as ordinary input | $11.79 | −$3.52 |
| HY4 with the original cache and one $5 repair | $12.27 | −$4.00 |

**Break-even requires retaining 77.90% of the candidate's observed cache reads.** This is a share of previously cached tokens, not the model's overall hit rate. The baseline stays fixed. These nine runs per model do not establish quality on your workload.

For each model add uncached input × input rate, cache reads × read rate and generated tokens × output rate. Divide by one million and multiply by 10,000 / 9. Reasoning is already included in generated tokens. There were no cache writes. With fewer cache reads, reprice the displaced tokens at input rates. At break-even, the retained share is (cold cost − baseline cost) / (cold cost − cached cost).

The fixed rates per million tokens were $0.12 / $0.0024 / $0.48 for the [OpenCode baseline](https://opencode.ai/inference/v1/models) and $0.07 / $0.003 / $0.281 for the [alternative](https://api.novita.ai/openai/v1/models), recorded 2027-01-01 UTC+8. The replay never contacts either endpoint. Check current prices and run your own acceptance tests before switching.

## Run all five checks

Use Python 3.9 or later. Unzip the download and open a terminal in its folder, or clone the repository.

```sh
git clone https://github.com/szymonsheng2045/opencode-usage-audit.git
cd opencode-usage-audit
python3 audit.py --demo
```

Expect **5/5 matched**, including two deliberate rejections. On Windows use `py -3` in place of `python3`.

| File | Change | Expected result |
|---|---|---|
| [1 · Original](examples/1-original.csv) | Three daily records | 565 requests, $23.138348 including $15.123348 from a service account |
| [2 · Duplicate](examples/2-duplicate.csv) | Append record 2 | Reject record 5 as a duplicate of record 2 |
| [3 · Different account](examples/3-different-account.csv) | In case 2, change only the appended user ID | 977 requests, $38.261696 |
| [4 · Mismatch](examples/4-mismatch.csv) | Add one micro-cent in one column | Reject record 2 for a $0.00000001 mismatch |
| [5 · Zero](examples/5-zero.csv) | Retain 412 requests at zero reported cost | $0.00, origin of coverage unknown |

The header counts as record 1. Blank lines are skipped. Case 1 adapts the [OpenCode sample](https://opencode.ai/docs/console/api/usage-export/) with replacement identifiers. Cases 2–5 are synthetic. The browser checker uses TypeScript. This repository independently recomputes the same five files in Python.

## Check your own export

In OpenCode Console, choose **Activity → Usage → Export usage**. Keep one workspace per file. Save the unmodified export outside the repository and run one of these commands.

```sh
python3 audit.py "$HOME/Downloads/usage.csv"
python3 audit.py examples/1-original.csv --json
python3 audit.py - --json < examples/1-original.csv
```

The script reads the file without changing it. It reports UTC date range, request count, total, service-account subtotal, zero-cost row count and the record with the highest positive cost. It omits names, IDs and model labels. The totals themselves can be sensitive. Keep private exports and results out of issues and public CI logs.

### How to interpret a result

- Within a workspace the key is `day`, `user_type`, `user_id`, `provider`, `model`. A request ID belongs to a different kind of log. A duplicate in an export can result from overlapping date ranges. Check the source before removing rows.
- Each row must satisfy `cost_micro_cents / 100000000 = cost_usd` exactly. The CLI checks integer units without floating-point rounding. Adding both columns doubles the original example from $23.138348 to $46.276696.
- A zero-cost row can reflect free usage or a personal subscription. Today's UTC totals may change. Hosted services such as web search can be absent. A valid export can still be incomplete.
- **Can this prove I was overcharged on OpenCode Go?** No. To investigate a falling dollar balance, compare the highlighted record with your model route, account, [Go limits and Use balance setting](https://opencode.ai/docs/console/go/) and [billing history](https://opencode.ai/docs/console/billing/). A quota drop alone does not establish a debit.

## Automation contract

`--json` writes one object to stdout. USD values are decimal strings. Counts and micro-cents are integers. A failed check stops at the first error and returns no partial totals. Check `ok` and the exit status before using a total.

```json
{
  "version": "1.0.0", "ok": true, "records": 3,
  "first_day": "2026-11-23", "last_day": "2026-11-24", "requests": 565,
  "cost_micro_cents": 2313834800, "cost_usd": "23.138348",
  "service_usd": "15.123348", "zero_cost_records": 0, "largest_positive_record": 2
}
```

| Exit | Meaning | Next step |
|---|---|---|
| 0 | File checks passed, or all demo expectations matched | Inspect the largest positive record, null if none |
| 1 | Invalid data or a failed demo expectation | Review `error`, `hint` and optional `record` / `first_record` on file errors |
| 2 | Unreadable input or invalid arguments | Check the path and arguments. Syntax errors print usage on stderr. |

Accepted input is UTF-8 with an optional BOM, comma, tab or semicolon delimiters, and the [example headers](examples/1-original.csv) in any order. Only `user_name` may be omitted. Optional `currency` or `currency_code` must indicate USD. Use the original export if a spreadsheet rounded one column. This checker deliberately requires both money columns. Limits are 2,000,000 bytes, 10,000 data records, the Python CSV field limit and 9,007,199,254,740,991 for counts and micro-cent integers including aggregate requests and cost.

Run `python3 -m unittest -v` to verify the edge cases. When reporting an issue, give the version and a synthetic example only.

Maintained by A2A Crucible. Independent of OpenCode. The CLI and browser checks are free. The website’s optional $19 model allocation report requires separate paired model evaluations. [MIT license](LICENSE).
