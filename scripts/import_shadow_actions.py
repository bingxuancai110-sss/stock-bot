"""Import independently verified, dated company action evidence.

This command accepts an explicit DSN through SHADOW_ACTION_DATABASE_URL. It
records reviewed evidence in the existing snapshot store and refuses to change
a session that has already been published.
"""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse

from psycopg2 import connect
from psycopg2.extras import Json

from shadow_fund import numeric, positive
from shadow_fund_inputs import ACTION_SOURCE
from shadow_fund_store import LOCK_ID


def validate_actions(day, package):
    if type(package) is not dict or not package or set(package) - {"stocks","funds"}:
        raise ValueError("Expected stocks and/or funds maps")
    for kind, items in package.items():
        if type(items) is not dict:
            raise ValueError("Expected identifier map")
        for code, action in items.items():
            pattern = r"[0-9]{4}" if kind == "stocks" else r"[0-9]{5,6}[A-Z]"
            if not re.fullmatch(pattern,code) or not isinstance(action,dict) or not positive(action.get("ratio")):
                raise ValueError(f"Invalid ratio or identifier: {code}")
            if urlparse(action.get("source","")).scheme != "https":
                raise ValueError(f"Missing HTTPS evidence source: {code}")
            if kind == "stocks":
                cash = numeric(action.get("cash"))
                if cash is None or cash < 0:
                    raise ValueError(f"Missing cash per pre-event share: {code}")
                if cash and date.fromisoformat(action.get("pay_day","")) < day:
                    raise ValueError(f"Payment precedes ex-date: {code}")
    return package


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("date",type=date.fromisoformat)
    parser.add_argument("file",type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    if args.file.stat().st_size > 500_000:
        parser.error("Evidence file exceeds 500 KB")
    payload=validate_actions(args.date,json.loads(args.file.read_text(encoding="utf-8")))
    if not args.write:
        print(f"Valid evidence for {args.date}: {sum(map(len,payload.values()))} items")
        return
    with connect(os.environ["SHADOW_ACTION_DATABASE_URL"]) as db, db.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_ID,))
        cur.execute("SELECT 1 FROM shadow_signal_day WHERE day=%s", (args.date,))
        if cur.fetchone():
            parser.error("This session is locked. Reconcile through an explicit, audited accounting correction.")
        cur.execute("""INSERT INTO shared_data_snapshots(snapshot_key,data_date,payload)
                       VALUES (%s,%s,%s) ON CONFLICT(snapshot_key) DO NOTHING""",
                    (ACTION_SOURCE+args.date.isoformat(),args.date,Json(payload)))
        if cur.rowcount != 1:
            parser.error("Evidence already registered for this date.")
        print("Registered reviewed evidence.")


if __name__ == "__main__":
    main()
