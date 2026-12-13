"""Isolated Render entry point for Shadow Fund acceptance."""

from contextlib import contextmanager
from hmac import compare_digest
import os
from pathlib import Path
from threading import Lock, Timer
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, redirect, request
import psycopg2
from psycopg2.extras import Json, execute_values

STAGE_DB = "stock_bot_shadow_staging_db"
STAGE_HOST = "dpg-dcf7qp40916s73a6djag-a"
ACCESS = os.environ.get("SHADOW_STAGING_ACCESS", "")
DSN = os.environ.get("DATABASE_URL", "")
SOURCE = os.environ.get("SHADOW_STAGING_SOURCE_URL", "")
TEST_USER = "shadow-staging-review"
STAGING_SLOTS = ((18, 50), (19, 0), (19, 15), (19, 30))


def allowed_db(dsn):
    parsed = urlsplit(dsn)
    hostname = parsed.hostname or ""
    first_label = hostname.split(".",1)[0]
    return (parsed.scheme in {"postgres","postgresql"} and parsed.path == "/" + STAGE_DB
            and first_label == STAGE_HOST and bool(parsed.username and parsed.password))


def authenticated():
    auth = request.authorization
    return (len(ACCESS) >= 24 and auth is not None and auth.type == "basic"
            and auth.username == "staging"
            and compare_digest((auth.password or "").encode(),ACCESS.encode()))


def guarded(app):
    @app.before_request
    def stage_access():
        if request.path in {"/health","/staging/readiness"}:
            return None
        if not authenticated():
            return Response("Shadow Fund Staging requires authentication.",401,
                            {"WWW-Authenticate":'Basic realm="Shadow Fund Staging"',
                             "Cache-Control":"no-store"})
        if request.path.startswith("/static/") and request.method in {"GET","HEAD"}:
            return None
        if request.path.startswith("/web/active-etf") and request.method in {"GET","HEAD"}:
            return None
        if request.path in {"/","/staging/sync","/staging/acceptance","/staging/run","/staging/wake"}:
            return None
        abort(404)

    @app.after_request
    def stage_headers(response):
        response.headers["X-Robots-Tag"]="noindex, nofollow"
        response.headers["Cache-Control"]="private, no-store"
        return response
    return app


@contextmanager
def db_connect(dsn, *, read_only=False):
    conn=psycopg2.connect(dsn,connect_timeout=6,sslmode="require")
    try:
        if read_only:
            conn.set_session(readonly=True)
        with conn:
            yield conn
    finally:
        conn.close()


def initialize(dsn):
    for key in tuple(os.environ):
        if key.startswith(("LINE_", "FUGLE_", "GOOGLE_", "GEMINI_")):
            os.environ.pop(key,None)
    os.environ.update(SHADOW_STAGING_MODE="1", SHADOW_FUNDS_V1="1", ACTIVE_ETF_LEADER_V1="1",
                      SHORT_TERM_SCAN_ENABLED="0", DB_POOL_MIN="1", DB_POOL_MAX="4")
    os.environ.setdefault("LINE_CHANNEL_ACCESS_TOKEN","staging-disabled")
    os.environ.setdefault("LINE_CHANNEL_SECRET","staging-disabled")
    import main
    migration=Path(__file__).parent/"migrations"/"001_shadow_fund.sql"
    with db_connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(migration.read_text(encoding="utf-8"))
        cur.execute(
            "INSERT INTO users(user_id,display_name) VALUES (%s,%s) "
            "ON CONFLICT(user_id) DO UPDATE SET display_name=EXCLUDED.display_name",
            (TEST_USER,"Staging 驗收"),
        )
    main.current_web_user = lambda: TEST_USER if authenticated() else None
    return main.app, main


def sync_source():
    """Pull from restricted, public-market-data-only views over a read-only session."""
    counts = {}
    with db_connect(SOURCE,read_only=True) as origin, db_connect(DSN) as stage:
        with origin.cursor() as source:
            source.execute("SELECT current_user, current_setting('transaction_read_only')")
            if source.fetchone() != ("shadow_staging_reader", "on"):
                raise RuntimeError("Staging requires the dedicated read-only source role")
        with origin.cursor(name="stage_snapshots") as source, stage.cursor() as target:
            source.itersize=12
            source.execute("""SELECT snapshot_key,data_date,computed_at,payload
                              FROM shadow_staging.snapshot_feed""")
            counts["snapshots"]=0
            while records := source.fetchmany(12):
                execute_values(target,"""INSERT INTO shared_data_snapshots(snapshot_key,data_date,computed_at,payload)
                    VALUES %s ON CONFLICT(snapshot_key) DO UPDATE SET data_date=EXCLUDED.data_date,
                    computed_at=EXCLUDED.computed_at,payload=EXCLUDED.payload
                    WHERE EXCLUDED.computed_at >= shared_data_snapshots.computed_at""",
                    [(key, day, stamp, Json(payload)) for key,day,stamp,payload in records],page_size=12)
                counts["snapshots"]+=len(records)
        with origin.cursor() as source, stage.cursor() as target:
            source.execute("SELECT mode,snapshot_date,computed_at,rows_json FROM shadow_staging.factor_feed")
            rows=source.fetchall()
            if rows:
                execute_values(target,"""INSERT INTO screener_result_snapshots(mode,snapshot_date,computed_at,rows_json)
                    VALUES %s ON CONFLICT(mode) DO UPDATE SET snapshot_date=EXCLUDED.snapshot_date,
                    computed_at=EXCLUDED.computed_at,rows_json=EXCLUDED.rows_json
                    WHERE EXCLUDED.computed_at >= screener_result_snapshots.computed_at""",
                    [(mode,day,stamp,Json(values)) for mode,day,stamp,values in rows])
            counts["factor_snapshots"]=len(rows)
    return counts


def ready_app():
    app, main = initialize(DSN)
    guarded(app)
    schedule_lock = Lock()
    scheduled_day = None

    def sync_and_queue(day):
        with db_connect(DSN) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM shadow_batch WHERE day=%s AND status='completed'", (day,))
            if cur.fetchone():
                return "影子基金已完成入帳"
        try:
            counts = sync_source()
        except (psycopg2.Error, RuntimeError) as exc:
            return f"Staging snapshot import failed: {type(exc).__name__} {getattr(exc, 'pgcode', '') or ''}"
        now = main.taiwan_now()
        queued = now.date() == day and main._queue_shadow_funds(now)
        return {"imported": counts, "shadow_batch_queued": queued}

    def queue_slot(target):
        now = main.taiwan_now()
        if (now.date(), now.hour, now.minute) == (target.date(), target.hour, target.minute):
            main.run_in_background("Staging 市場快照同步", lambda: sync_and_queue(target.date()))

    @app.before_request
    def arm_staging_schedule():
        nonlocal scheduled_day
        if not SOURCE or request.path not in {"/health", "/staging/readiness"}:
            return
        now = main.taiwan_now()
        with schedule_lock:
            if scheduled_day == now.date() or not main.is_twse_trading_day(now.date()):
                return
            scheduled_day = now.date()
            for hour, minute in STAGING_SLOTS:
                target = now.replace(hour=hour, minute=minute, second=3, microsecond=0)
                delay = (target - now).total_seconds()
                if delay < -57:
                    continue
                timer = Timer(max(0, delay), queue_slot, args=(target,))
                timer.daemon = True
                timer.start()

    def bootstrap_market_data():
        with db_connect(DSN) as conn, conn.cursor() as cur:
            cur.execute("""SELECT EXISTS (SELECT 1 FROM shared_data_snapshots
                           WHERE snapshot_key LIKE 'active_etf_holdings:%')
                           AND EXISTS (SELECT 1 FROM shared_data_snapshots
                           WHERE snapshot_key LIKE 'active_etf_intelligence:v1:input:%')
                           AND EXISTS (SELECT 1 FROM screener_result_snapshots WHERE mode='blackhorse')""")
            if cur.fetchone()[0]:
                return "Staging 已有市場快照"
        try:
            return sync_source()
        except (psycopg2.Error, RuntimeError) as exc:
            return f"Staging snapshot import failed: {type(exc).__name__} {getattr(exc, 'pgcode', '') or ''}"

    if SOURCE:
        main.run_in_background("Staging 初始市場快照", bootstrap_market_data)

    @app.get("/staging/wake")
    def stage_home():
        return redirect("/web/active-etf?view=shadow")

    @app.get("/staging/readiness")
    def stage_readiness():
        from scripts.check_shadow_staging import evaluate

        with db_connect(DSN) as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM shadow_batch WHERE status='completed'")
            count=cur.fetchone()[0]
            cur.execute("""SELECT EXISTS (SELECT 1 FROM shared_data_snapshots
                           WHERE snapshot_key LIKE 'active_etf_holdings:%'),
                           EXISTS (SELECT 1 FROM screener_result_snapshots WHERE mode='blackhorse')""")
            holdings_loaded, factors_loaded = cur.fetchone()
            sessions = evaluate(cur)
        verified = sum(row["pass_session"] for row in sessions)
        return jsonify(environment="staging",database_ready=True,market_snapshot_connection=bool(SOURCE),
                       market_snapshots_loaded=holdings_loaded,factor_snapshot_loaded=factors_loaded,
                       published_sessions=count,verified_sessions=verified,
                       five_session_database_gate=len(sessions)==5 and verified==5)

    @app.post("/staging/sync")
    def stage_sync():
        if not SOURCE:
            return jsonify(error="snapshot_source_unconfigured"),503
        return jsonify(sync_source())

    @app.post("/staging/run")
    def stage_run():
        # Actual operational time comes from BOT's Taiwan clock. No date overrides.
        if not SOURCE:
            return jsonify(error="snapshot_source_unconfigured"),503
        now = main.taiwan_now()
        if (now.hour, now.minute) not in STAGING_SLOTS or not main.is_twse_trading_day(now.date()):
            return jsonify(queued=False,reason="outside_trading_slot")
        queue_slot(now)
        return jsonify(queued=True),202

    @app.get("/staging/acceptance")
    def stage_acceptance():
        from scripts.check_shadow_staging import evaluate
        with db_connect(DSN) as conn, conn.cursor() as cur:
            sessions=evaluate(cur)
        return jsonify(five_session_database_gate=len(sessions)==5
                       and all(row["pass_session"] for row in sessions),sessions=sessions)

    return app


def waiting_app():
    app=guarded(Flask(__name__))

    @app.get("/health")
    @app.get("/staging/readiness")
    def stage_waiting():
        return jsonify(environment="staging",database_ready=False,market_snapshot_connection=False)
    return app


app = ready_app() if allowed_db(DSN) and len(ACCESS)>=24 else waiting_app()
