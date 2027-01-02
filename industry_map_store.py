"""Compact, once-per-market close archive on the existing BOT snapshot store."""
from base64 import b64decode, b64encode
from datetime import date, datetime, timedelta
import gzip
import json
from threading import Lock
import time
import zlib

from industry_map import (ARCHIVE_PREFIX, DATA, ROSTER_KEY, Catalogue, base_catalogue,
                          catalogue_source, contiguous_days,
                          daily_concept_rotation, number, pack_market)


def completed_closes(cur, since, through):
    keys = [ARCHIVE_PREFIX + market + ":" + (since + timedelta(days=i)).isoformat()
            for i in range((through - since).days + 1) for market in ("twse", "tpex")]
    cur.execute("""
        SELECT data_date, MAX(computed_at) FROM shared_data_snapshots
        WHERE snapshot_key = ANY(%s)
          AND split_part(snapshot_key, ':', 5) = data_date::text
        GROUP BY data_date
        HAVING COUNT(DISTINCT split_part(snapshot_key, ':', 4)) = 2
        ORDER BY data_date DESC
    """, (keys,))
    return cur.fetchall()


class IndustryStore:
    def __init__(self, connect, release, trading_day, safe=None, probe_connect=None, probe_release=None,
                 inst_day=None):
        self.connect = connect
        self.release = release
        # 「有沒有新收盤」只是一個小查詢，可走連線池，不必每次新開一條遠端連線。
        self.probe_connect = probe_connect or connect
        self.probe_release = probe_release or release
        self.trading_day = trading_day
        # 某天全市場法人：[(代號, 日期, 名稱, 外資, 投信, 自營, 合計)]，由呼叫端提供共用的那一份。
        self.inst_day = inst_day
        self.safe = safe
        self.roster_day = None
        self.roster = {}
        self.built_roster = None
        self.lock = Lock()
        self.loaded_at = -float("inf")
        self.retry_after = -float("inf")
        self.completed_cache = None
        self.cached = None
        self.written = {}
        self.rotation_lock = Lock()
        self.rotation_cache = None

    def latest_rotation(self, cur, day, stamp):
        """Read one adjacent closing pair for notifications and keep only the summary."""
        cached = self.rotation_cache
        key = day, stamp
        if cached and cached[0] == key and time.monotonic() < cached[1]:
            return cached[2]
        if not self.rotation_lock.acquire(blocking=False):
            return None
        try:
            cached = self.rotation_cache
            if cached and cached[0] == key and time.monotonic() < cached[1]:
                return cached[2]
            result = self._read_rotation(cur, day)
            self.rotation_cache = (key, time.monotonic() + (3600 if result else 180), result)
            return result
        finally:
            self.rotation_lock.release()

    def _read_rotation(self, cur, day):
        current = date.fromisoformat(day)
        previous = current - timedelta(days=1)
        for _ in range(14):
            if self.trading_day(previous):
                break
            previous -= timedelta(days=1)
        else:
            return None
        days = [previous.isoformat(), day]
        keys = {ARCHIVE_PREFIX + market + ":" + item: (item, market)
                for item in days for market in ("twse", "tpex")}
        cur.execute("""
            SELECT snapshot_key, data_date, payload
            FROM shared_data_snapshots
            WHERE snapshot_key = ANY(%s)
        """, ([ROSTER_KEY, *keys],))
        roster = self.roster
        pairs = {item: {} for item in days}
        for snapshot_key, snapshot_date, raw in cur.fetchall():
            if snapshot_key == ROSTER_KEY:
                if 0 <= (date.today() - snapshot_date).days <= 45:
                    roster = self.unpack(raw) or roster
                continue
            expected, market = keys[snapshot_key]
            payload = self.unpack(raw)
            if snapshot_date.isoformat() == expected and payload.get("day") == expected:
                pairs[expected][market] = payload
        complete = {
            item: {"day": item, "benchmark": pair["twse"]["benchmark"],
                   "quotes": {**pair["twse"]["quotes"], **pair["tpex"]["quotes"]}}
            for item, pair in pairs.items() if {"twse", "tpex"} <= pair.keys()
        }
        if not roster or len(complete) < 2:
            seed = bundled_seed()
            roster = roster or seed["roster"]
            for entry in seed["days"]:
                if entry["day"] in pairs:
                    complete.setdefault(entry["day"], entry)
        if not all(item in complete for item in days):
            return None
        catalogue = (Catalogue(catalogue_source(), roster=roster)
                     if roster else base_catalogue())
        return daily_concept_rotation(catalogue, [complete[item] for item in days])

    def write(self, key, day, payload, *, replace=False):
        packed = b64encode(zlib.compress(json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")).encode(), level=3)).decode("ascii")
        clause = ("DO UPDATE SET payload=EXCLUDED.payload, data_date=EXCLUDED.data_date,"
                  " computed_at=NOW() WHERE shared_data_snapshots.data_date <= EXCLUDED.data_date"
                  if replace else "DO NOTHING")
        conn = self.connect()
        try:
            with conn, conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout=4000")
                cur.execute("""
                    INSERT INTO shared_data_snapshots(snapshot_key, data_date, payload)
                    VALUES (%s, %s, %s::jsonb) ON CONFLICT (snapshot_key) """ + clause,
                    (key, day, json.dumps({"packed": packed})))
            self.loaded_at = -float("inf")
            self.retry_after = -float("inf")
            self.completed_cache = None
            self.rotation_cache = None
            print("產業地圖快照 %s %s bytes" % (key, len(packed)), flush=True)
        finally:
            self.release(conn)

    @staticmethod
    def unpack(payload):
        return json.loads(zlib.decompress(b64decode(payload["packed"])))

    def archive(self, market, day, quotes, benchmark, roster):
        key = ARCHIVE_PREFIX + market + ":" + day
        if self.written.get(market) == day:
            return False
        # Check market response breadth before publishing a completed slice.
        tag = "上市" if market == "twse" else "上櫃"
        count = sum(row[1] == tag for row in base_catalogue().stocks.values())
        selected = {code: q for code, q in quotes.items()
                    if len(code) == 4 and code.isascii() and code.isdigit() and code[0] != "0"}
        issued = {code: row[3] for code, row in roster.items() if len(row) > 3}
        data = pack_market(selected, session=day, issued=issued)
        reference = number(benchmark)
        if len(data) < .75 * count or (market == "twse" and reference is None):
            print(f"產業地圖快照待補 {market} {day} 行情={len(data)} 大盤={reference is not None}", flush=True)
            return False
        payload = {"day": day, "quotes": data, "benchmark": reference}
        if market == "twse" and "0050" in quotes:
            benchmark_quote = pack_market({"0050": quotes["0050"]}, session=day, issued=issued).get("0050")
            if benchmark_quote:
                payload["etf_benchmark"] = benchmark_quote
        self.write(key, day, payload)
        self.written[market] = day
        return True

    def latest_completed_day(self, expected):
        cached = self.completed_cache
        if cached and cached[0] == expected and time.monotonic() < cached[1]:
            return cached[2]
        day = date.fromisoformat(expected)
        conn = self.probe_connect()
        try:
            with conn, conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout=1500")
                rows = completed_closes(cur, day - timedelta(days=6), day)
                result = rows[0][0].isoformat() if rows else None
                self.completed_cache = (expected, time.monotonic() + 60, result)
                return result
        finally:
            self.probe_release(conn)

    def snapshot(self, *, expected=None, force=False, max_age=180):
        now = time.monotonic()
        previous_days = self.cached[1] if self.cached else []
        latest = previous_days[-1]["day"] if previous_days else None
        behind = bool(expected and (not latest or latest < expected))
        if now < self.retry_after or (not force and not behind and now - self.loaded_at < max_age):
            return self.cached or (base_catalogue(), [], {}, None, False)
        if not self.lock.acquire(blocking=False):
            return self.cached or (base_catalogue(), [], {}, None, False)
        try:
            # Updating a recent cache only decodes new market pairs and reuses
            # its history. Reserve the larger budget for cold or long catch-up reads.
            recent_cache = bool(latest and expected and
                                0 <= (date.fromisoformat(expected) - date.fromisoformat(latest)).days <= 7)
            if self.safe and not self.safe(reserve_mb=48 if recent_cache else 80):
                self.retry_after = now + 25
                return self.cached or (base_catalogue(), [], {}, None, False)
            if behind and not force and self.cached and latest and now - self.loaded_at < 180:
                # 收盤後到存檔完成可能要好幾小時；這段期間先用小查詢確認
                # 有沒有比快取更新的完整收盤，沒有就沿用快取，不重讀整份資料。
                try:
                    published = self.latest_completed_day(expected)
                except Exception as exc:
                    print("產業地圖收盤檢查暫緩：" + type(exc).__name__, flush=True)
                    published = latest
                if not published or published <= latest:
                    self.retry_after = now + 60
                    return self.cached
            fresh = self.read()
            if self.cached:
                # 沒有新的一天就沿用同一份，掛在它上面算好的排行和走勢才不用重算。
                old = self.cached[1]
                if len(old) == len(fresh[1]) and all(a is b for a, b in zip(old, fresh[1])):
                    fresh = (fresh[0], old, *fresh[2:])
            self.cached = fresh
            self.loaded_at = now
            after = self.cached[1][-1]["day"] if self.cached[1] else ""
            if expected and after < expected:
                self.retry_after = now + 25
            return self.cached
        except Exception as exc:
            print("產業地圖讀取暫緩：" + type(exc).__name__, flush=True)
            self.retry_after = now + 25
            return self.cached or (base_catalogue(), [], {}, None, False)
        finally:
            self.lock.release()

    def read(self):
        conn = self.connect()
        try:
            with conn, conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout=4000")
                previous = self.cached[1] if self.cached else []
                after = previous[-1]["day"] if previous else None
                cur.execute("""
                    SELECT snapshot_key, data_date, computed_at, payload FROM shared_data_snapshots
                    WHERE snapshot_key = %s
                       OR (snapshot_key LIKE %s AND data_date >= CURRENT_DATE - 110
                            AND data_date <= CURRENT_DATE
                            AND (%s::date IS NULL OR data_date > %s::date))
                    ORDER BY data_date DESC LIMIT 145
                """, (ROSTER_KEY, ARCHIVE_PREFIX + "%", after, after))
                roster = None
                roster_day = None
                rows = {}
                stamps = {}
                for key, day, timestamp, raw in cur.fetchall():
                    if key == ROSTER_KEY:
                        candidate = self.unpack(raw)
                        if 0 <= (date.today() - day).days <= 45 and candidate:
                            roster = candidate
                            roster_day = day.isoformat()
                        continue
                    payload = self.unpack(raw)
                    market = key[len(ARCHIVE_PREFIX):].partition(":")[0]
                    if day.isoformat() != payload.get("day") or market not in ("twse", "tpex"):
                        continue
                    rows.setdefault(day.isoformat(), {})[market] = payload
                    self.written[market] = max(day.isoformat(), self.written.get(market, ""))
                    stamps[day.isoformat()] = max(stamps.get(day.isoformat(), timestamp), timestamp)
                combined = {
                    day: {"day": day, "benchmark": markets["twse"]["benchmark"],
                          "quotes": {**markets["twse"]["quotes"], **markets["tpex"]["quotes"]}}
                    for day, markets in rows.items() if {"twse", "tpex"} <= markets.keys()
                }
                combined = {**{item["day"]: item for item in previous}, **combined}
                backfill_time = None
                backfill_latest = None
                backfill_count = 0
                if not previous:
                    seed = bundled_seed()
                    combined = {**{item["day"]: item for item in seed["days"]}, **combined}
                    if len(contiguous_days(combined.items(), self.trading_day)) < 61:
                        history, backfill_time = bundled_history(
                            (date.today() - timedelta(days=110)).isoformat(), combined)
                        backfill_latest = max(history, default=None)
                        backfill_count = len(history)
                        combined.update(history)
                    if roster is None:
                        roster, roster_day = seed["roster"], seed["roster_day"]
                    self.roster, self.roster_day = roster or {}, roster_day
                elif roster:
                    self.roster, self.roster_day = roster, roster_day
                roster = self.roster or None
                days = contiguous_days(combined.items(), self.trading_day)
                inst = {}
                if days and not self.inst_day:
                    cur.execute("""
                        SELECT code, foreign_net_lots, trust_net_lots, dealer_net_lots
                        FROM inst_history WHERE trade_date=%s
                    """, (days[-1]["day"],))
                    inst = {code: dict(foreign=foreign, trust=trust, dealer=dealer)
                            for code, foreign, trust, dealer in cur.fetchall()}
                if not roster:
                    catalogue = base_catalogue()
                elif self.cached and self.built_roster == roster:
                    catalogue = self.cached[0]
                else:
                    catalogue, self.built_roster = Catalogue(catalogue_source(), roster=roster), roster
                updated = stamps.get(days[-1]["day"]) if days else None
                if updated is None and days:
                    old = self.cached[3] if self.cached and previous else None
                    seed_time = bundled_seed()["verified_at"] if not previous else None
                    archived_at = backfill_time if days[-1]["day"] == backfill_latest else seed_time
                    updated = old or (datetime.fromisoformat(archived_at) if archived_at else None)
                if backfill_count and days:
                    print(f"產業地圖歷史快照：補入 {backfill_count} 日，"
                          f"有效連續 {len(days)} 日（{days[0]['day']} 至 {days[-1]['day']}）", flush=True)
        finally:
            self.release(conn)
        if days and self.inst_day:
            inst = {row[0]: dict(foreign=row[3], trust=row[4], dealer=row[5])
                    for row in self.inst_day(date.fromisoformat(days[-1]["day"]))}
        return catalogue, days, inst, updated, roster is not None

def bundled_history(earliest, existing):
    """Read the one-time backfill without changing saved daily snapshots."""
    path = DATA / "industry_official_history.jsonl.gz"
    if not path.exists():
        return {}, None
    days = {}
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        metadata = json.loads(next(stream))
        for line in stream:
            row = json.loads(line)
            day = row["day"]
            if day < earliest:
                break
            if day not in existing:
                days[day] = row
    return days, metadata["verified_at"]


def bundled_seed():
    path = DATA / "industry_official_seed.json.gz"
    if not path.exists():
        return {"days": [], "roster": {}, "roster_day": None, "verified_at": None}
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)
