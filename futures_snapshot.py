"""外資期貨留倉：即時讀取與存檔備援。"""
import psycopg2
import requests
from db_core import _TimedConnection, _ipv4_addr, _url
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot



def _taiex_reduction_connect(connect_timeout=10):
    # Task-owned connections are never returned to the global website pool.
    return psycopg2.connect(database=_url.path[1:], user=_url.username, password=_url.password,
        host=_ipv4_addr, port=_url.port, sslmode='require', options='-c timezone=Asia/Taipei',
        connect_timeout=connect_timeout, keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3,
        connection_factory=_TimedConnection)


def _taiex_reduction_store(*, short_term=False):
    from taiex_job_store import ShortTermSnapshotStore, SnapshotStore
    if short_term:
        return ShortTermSnapshotStore(lambda: _taiex_reduction_connect(connect_timeout=4),
                                      lambda conn: conn.close(), load_timeout_ms=4000)
    return SnapshotStore(_taiex_reduction_connect, lambda conn: conn.close())

_FUTURES_SNAPSHOT_KEY = "taifex_foreign_futures:v1"


def _futures_live_or_snapshot(today):
    """先讀期交所（成功就順手存檔），逾時或失敗改用資料庫裡最近一次的存檔。"""
    import market_pulse
    try:
        data = market_pulse.fetch_foreign_futures(requests, today)
    except Exception as exc:
        print("⚠️ 外資期貨即時讀取失敗，改用存檔：%s" % type(exc).__name__, flush=True)
        data = None
    if data:
        try:
            _save_shared_data_snapshot(_FUTURES_SNAPSHOT_KEY, data, data_date=None,
                                       source_meta={"source": "TAIFEX 三大法人期貨", "day": str(data.get("day"))})
        except Exception:
            pass
        return data
    return _futures_from_snapshot()


def _futures_from_snapshot():
    try:
        snap = _load_shared_data_snapshot(_FUTURES_SNAPSHOT_KEY, max_age_seconds=10 * 86400)
        payload = (snap or {}).get("payload") if isinstance(snap, dict) else None
        if payload and payload.get("series"):
            payload["series"] = [tuple(x) for x in payload["series"]]
            return payload
    except Exception:
        pass
    return None
