"""Rebuild a disposable OpenCode fixture from public counts for ccusage 20.1.8."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from reprice import read


def replay(cli, fold):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        data = root / "opencode"
        data.mkdir()
        db = sqlite3.connect(data / "opencode.db")
        try:
            db.executescript("""
                CREATE TABLE session_message (
                    id TEXT PRIMARY KEY, session_id TEXT, type TEXT, seq INTEGER,
                    time_created INTEGER, data TEXT);
                CREATE TABLE session (
                    id TEXT PRIMARY KEY, time_created INTEGER, cost REAL,
                    tokens_input INTEGER, tokens_output INTEGER,
                    tokens_cache_read INTEGER, tokens_cache_write INTEGER,
                    tokens_reasoning INTEGER, model TEXT);
            """)
            for i, r in enumerate(read()):
                # One synthetic day per model, one assistant message per run.
                day = int(r["run"].startswith("b"))
                stamp = 1798761600000 + day * 86400000 + i * 1000
                reasoning = 0 if fold else int(r["reasoning"])
                provider, model = r["model"].split("/")
                msg = dict(
                    model=dict(id=model, providerID=provider),
                    time=dict(created=stamp), content=[], cost=0,
                    tokens=dict(input=int(r["uncached"]),
                                output=int(r["generated"]) - reasoning,
                                reasoning=reasoning,
                                cache=dict(read=int(r["cached"]), write=0)))
                db.execute("INSERT INTO session_message VALUES (?,?,?,?,?,?)",
                           (f"m{i}", f"s{i}", "assistant", 0, stamp, json.dumps(msg)))
            db.commit()
        finally:
            db.close()
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
        env.update(HOME=str(root), XDG_DATA_HOME=str(root), OPENCODE_DATA_DIR=str(data))
        result = subprocess.run([str(cli), "opencode", "daily", "--offline",
                                 "--timezone", "UTC", "--json", "--no-cost"],
                                env=env, cwd=root, check=True, stdout=subprocess.PIPE)
        return json.loads(result.stdout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path, help="Path to an installed ccusage executable")
    parser.add_argument("--fold", action="store_true", help="Count reasoning as output instead")
    args = parser.parse_args()
    json.dump(replay(args.cli.resolve(strict=True), args.fold), sys.stdout, indent=2)
    print()
