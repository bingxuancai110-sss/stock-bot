"""Preview or import prior ETF snapshots. No network or production writes by default."""
import argparse
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from active_etf_history import PREFIX, SCHEMA, normalized, save_disclosure


def backfill(connection, *, apply=False, cutoff):
    with connection.cursor() as cursor:
        if apply:
            cursor.execute(SCHEMA)
        cursor.execute("""
            SELECT snapshot_key, payload->'history' FROM shared_data_snapshots
            WHERE snapshot_key ~ '^active_etf_holdings:00[0-9]{3}[AD]$'
            ORDER BY snapshot_key
        """)
        sources = cursor.fetchall()
        result = {"funds": len(sources), "valid": 0, "inserted": 0, "quarantined": []}
        for key, history in sources:
            for item in history if isinstance(history, list) else []:
                code = key.removeprefix(PREFIX)
                try:
                    normalized(item, cutoff)
                except (ValueError, TypeError, AttributeError, KeyError):
                    result["quarantined"].append({"code": code, "day": item.get("day") if isinstance(item, dict) else None})
                    continue
                result["valid"] += 1
                if apply and save_disclosure(cursor, code, item, cutoff):
                    result["inserted"] += 1
    if apply:
        connection.commit()
    else:
        connection.rollback()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write the archive to the explicitly selected database")
    option = parser.parse_args()
    url = os.environ.get("ACTIVE_ETF_MIGRATION_DB_URL")
    if not url:
        parser.error("ACTIVE_ETF_MIGRATION_DB_URL is required")
    import psycopg2

    cutoff = datetime.now(timezone(timedelta(hours=8))).date()
    with psycopg2.connect(url, connect_timeout=5) as connection:
        if not option.apply:
            connection.set_session(readonly=True)
        print(json.dumps(backfill(connection, apply=option.apply, cutoff=cutoff), ensure_ascii=False))


if __name__ == "__main__":
    main()
