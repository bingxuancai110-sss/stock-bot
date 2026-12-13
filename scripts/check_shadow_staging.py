"""Evaluate the five-session hosted staging gate without writing to the database.

Use an independently configured SHADOW_STAGING_DSN with SELECT rights only.
CPU, RAM, HTTP and LINE comparisons require separate external measurements.
"""

from argparse import ArgumentParser
import os

from psycopg2 import connect

from shadow_fund_actions import REPORTS
from shadow_fund import FUNDS, VERSION


def evaluate(cursor):
    cursor.execute("""
        SELECT b.day::text, b.version, b.status, b.coverage,
               COUNT(f.fund), COUNT(*) FILTER (WHERE f.summary->>'status' = '暫估淨值'),
               ARRAY_AGG(DISTINCT f.fund) FILTER (WHERE f.fund IS NOT NULL)
        FROM shadow_batch b LEFT JOIN shadow_fund_day f USING(day)
        WHERE b.coverage->>'slot' IN ('primary','retry','final')
        GROUP BY b.day,b.version,b.status,b.coverage
        ORDER BY b.day DESC LIMIT 5
    """)
    result = []
    for day, version, status, coverage, count, provisional, funds in cursor.fetchall():
        reports = coverage.get("corporate_actions", {})
        result.append(dict(day=day, completed=status=="completed", version=version,
                           official_actions=set(reports) == set(REPORTS) and all(reports.values()),
                           funds=count, reconciled=not provisional,
                           pass_session=(status=="completed" and version==VERSION and len(funds or [])==len(FUNDS)
                                         and set(funds or [])==set(FUNDS) and not provisional
                                         and set(reports)==set(REPORTS) and all(reports.values()))))
    return list(reversed(result))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-isolated-staging", action="store_true")
    args = parser.parse_args()
    if not args.confirm_isolated_staging or not os.environ.get("SHADOW_STAGING_DSN"):
        parser.error("Set SHADOW_STAGING_DSN for the isolated Staging database and confirm the target")
    import json

    with connect(os.environ["SHADOW_STAGING_DSN"], connect_timeout=6) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cursor:
            results = evaluate(cursor)
    okay = len(results) == 5 and all(row["pass_session"] for row in results)
    print(json.dumps({"five_session_database_gate":okay,"sessions":results},ensure_ascii=False,indent=2))
    return 0 if okay else 1


if __name__=="__main__":
    raise SystemExit(main())
