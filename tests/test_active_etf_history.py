"""ETF storage checks. Set STOCKBOT_ETF_TEST_DSN only for a disposable test database."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import requests
import active_etf_tracker

from active_etf_history import normalized, read_attempts, record_attempt, save_disclosure
from scripts.backfill_active_etf_history import backfill


class ValidationTest(unittest.TestCase):
    def test_unknown_date_or_missing_positions_cannot_be_archived(self):
        cutoff = date(2026, 12, 10)
        with self.assertRaises(ValueError):
            normalized({"day": "2026-12-11", "source": "https://official.invalid"}, cutoff)
        with self.assertRaises(ValueError):
            normalized({"day": "2026-12-10", "source": "https://official.invalid", "rows": {}}, cutoff)
        with self.assertRaises(ValueError):
            normalized({"day": "2026-12-10", "source": "http://official.invalid"}, cutoff)


    def test_retry_metadata_and_persisting_outside_preview_window(self):
        now = datetime(2026, 12, 10)
        code = "00401A"
        history = [{"day": f"2026-12-{day:02d}", "unit": "shares", "source": "https://official.invalid",
                    "rows": {"2330": {"code": "2330", "name": "sample", "shares": 1, "weight": 90}}}
                   for day in range(5, 10)]
        older = {**history[0], "day": "2026-12-04"}
        read = lambda key: {"payload": {"history": history}}
        note, write = Mock(), Mock()
        with patch.dict(active_etf_tracker.ISSUER_CACHE, clear=True), \
             patch("etf_issuer_holdings.fetch_issuer", side_effect=requests.Timeout), \
             patch("active_etf_tracker.print", create=True):
            result = active_etf_tracker.fetch_holdings(
                code, now, read, write, refresh=True, name="主動摩根台灣鑫收",
                target_day="2026-12-10", archive=True, note_attempt=note,
            )
            self.assertEqual(result, history)
            write.assert_not_called()
            note.assert_called_once_with(code, "2026-12-10", "fetch_failed")
        with patch.dict(active_etf_tracker.ISSUER_CACHE, clear=True), \
             patch("etf_issuer_holdings.fetch_issuer", return_value=older):
            result = active_etf_tracker.fetch_holdings(
                code, now, read, write, refresh=True, name="主動摩根台灣鑫收", archive=True,
            )
            self.assertEqual(result, history)
            self.assertEqual(write.call_args.kwargs["etf_observation"][1], older)
            self.assertEqual(write.call_args.kwargs["data_date"], "2026-12-09")


@unittest.skipUnless(os.getenv("STOCKBOT_ETF_TEST_DSN") and os.getenv("STOCKBOT_ETF_SOURCE_SAMPLE"),
                     "Requires disposable PostgreSQL and a locally fetched issuer sample")
class ArchiveTest(unittest.TestCase):
    def test_backfill_revision_rotation_rollback_and_readback(self):
        import psycopg2

        dsn = os.environ["STOCKBOT_ETF_TEST_DSN"]
        sample = json.loads(Path(os.environ["STOCKBOT_ETF_SOURCE_SAMPLE"]).read_text(encoding="utf-8"))
        code = sample["fund"]
        item = sample["disclosure"]
        day = date.fromisoformat(item["day"])
        cutoff = day + timedelta(days=7)
        retrieved = datetime.now(timezone.utc)
        # Date variants and the changed quantity below exercise revisions and cache
        # rotation in a disposable database. Only item contains sourced observations.
        with psycopg2.connect(dsn) as connection:
            with connection.cursor() as cur:
                cur.execute("CREATE TABLE shared_data_snapshots (snapshot_key TEXT PRIMARY KEY, payload JSONB)")
                cur.execute("INSERT INTO shared_data_snapshots VALUES (%s,%s::jsonb)",
                            ("active_etf_holdings:" + code, json.dumps({"history": [item]})))
            connection.commit()
            self.assertEqual(backfill(connection, cutoff=cutoff)["valid"], 1)
            self.assertEqual(backfill(connection, cutoff=cutoff, apply=True)["inserted"], 1)
            self.assertEqual(backfill(connection, cutoff=cutoff, apply=True)["inserted"], 0)
            with connection.cursor() as cur:
                self.assertFalse(save_disclosure(cur, code, item, cutoff, fetched_at=retrieved))
                corrected = deepcopy(item)
                symbol = next(iter(corrected["rows"]))
                corrected["rows"][symbol]["shares"] += 1000
                self.assertTrue(save_disclosure(cur, code, corrected, cutoff, fetched_at=retrieved))
                self.assertFalse(save_disclosure(cur, code, item, cutoff,
                                                 fetched_at=retrieved + timedelta(seconds=1)))
                record_attempt(cur, code, item["day"], "fetch_failed", None)
                record_attempt(cur, code, item["day"], "validated", item["day"])
                for offset in range(1, 7):
                    another = {**item, "day": (day + timedelta(days=offset)).isoformat()}
                    self.assertTrue(save_disclosure(cur, code, another, cutoff))
                cur.execute("UPDATE shared_data_snapshots SET payload = %s::jsonb",
                            (json.dumps({"history": []}),))
        connection.close()
        with psycopg2.connect(dsn) as restarted:
            with restarted.cursor() as cur:
                cur.execute("SELECT COUNT(*), COUNT(DISTINCT data_date) FROM active_etf_disclosures")
                self.assertEqual(cur.fetchone(), (8, 7))
                cur.execute("""
                    SELECT quantity, version_origin, published_at, fetched_at
                    FROM active_etf_disclosure_positions p JOIN active_etf_disclosures d ON p.disclosure_id=d.id
                    WHERE data_date = %s AND security_id = %s ORDER BY d.id
                """, (day, symbol))
                versions = cur.fetchall()
                self.assertEqual(float(versions[0][0]), float(item["rows"][symbol]["shares"]))
                self.assertEqual(versions[1][0] - versions[0][0], 1000)
                self.assertEqual(versions[0][1:], ("issuer", None, retrieved))
                cur.execute("""
                    SELECT quantity FROM active_etf_disclosure_positions p
                    JOIN active_etf_disclosures d ON p.disclosure_id=d.id
                    WHERE data_date = %s AND security_id = %s
                    ORDER BY last_seen_at DESC NULLS LAST, d.id DESC LIMIT 1
                """, (day, symbol))
                self.assertEqual(cur.fetchone()[0], versions[0][0])
                cur.execute("SELECT state, attempt_count FROM active_etf_disclosure_attempts")
                self.assertEqual(cur.fetchone(), ("validated", 2))
                self.assertEqual(read_attempts(cur, [code], day)[code]["observed_date"], item["day"])
                record_attempt(cur, code, day, "invalid", None)
            restarted.rollback()
            with restarted.cursor() as cur:
                cur.execute("SELECT state, attempt_count FROM active_etf_disclosure_attempts")
                self.assertEqual(cur.fetchone(), ("validated", 2))
        print(f"Official integration fixture: {code}, {day}, {len(item['rows'])} positions; {item['source']}")
