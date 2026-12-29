"""富果背景行情：服務啟動、換算成今日頁與持股頁的數字。"""
import time
from db_core import get_db_connection, release_db_connection
from fugle_background import start_server_service
from home_quotes import _calculate_home_quote_payload, _fugle_market_quote, day_pl_by_code
from page_caches import _FUGLE_BG_VIEW_CACHE, _WEB_FRAGMENT_CACHE_LOCK
from position_records import get_position_change_logs
from positions_store import get_positions, merge_positions
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from trade_charts import net_profit
from trade_fees import get_fee_settings, get_profile
from tw_calendar import _is_taiwan_intraday_window, taiwan_now, taiwan_today
from user_accounts import get_portfolio_target_weights
from web_process import on_web_process_start


_FUGLE_BG_VIEW_CACHE_SECONDS = 60.0


def _apply_fugle_browser_quotes(uid, raw, market_raw=None, background=False):
    from fugle_live import normalize_quotes, normalize_market
    positions = merge_positions(get_positions(uid))
    codes = {str(p.get("code") or "").strip() for p in positions}
    now = taiwan_now()
    if background:
        market_raw = next((row for row in raw if row.get("code") == "IX0001"), market_raw)
        raw = [row for row in raw if row.get("code") in codes]
    quotes = normalize_quotes(raw, codes, now,
        max_observation_age=(86400 if background and now.hour*60+now.minute >= 810 else 120))
    if background:
        for quote in quotes.values():
            quote["source"] = "富果背景定時查詢（伺服器）"
    market = normalize_market(market_raw, now,
        max_observation_age=(86400 if background and now.hour*60+now.minute >= 810 else 120))
    if background and market:
        market = dict(market, source="富果加權指數（伺服器背景更新）")
    if market is None:
        market = _fugle_market_quote(now)
    market_payload = ({"pct": market.get("pct"), "source": market.get("source"),
                       "updated_at": market.get("updated_at"), "stale": bool(market.get("stale"))}
                      if market and market.get("pct") is not None else None)
    logs = get_position_change_logs(uid, 5000, trade_date=taiwan_today())
    reduced = {str(x.get("code") or "") for x in logs if int(x.get("shares_delta") or 0) < 0}
    home = _calculate_home_quote_payload(uid, positions, quotes, quotes, market_payload,
                                         _is_taiwan_intraday_window(now), logs, reduced,
                                         quote_is_current=lambda q: True)
    home["note"] = "持股採富果本機直連行情；5 檔成交串流，其餘定時查詢。資料未齊不計算完整組合。"
    home["quote_freshness"] = {"text": "富果當日有效行情 %s／%s 檔 · 串流與定時查詢共用計算" % (len(quotes), len(codes))}
    fee_disc, min_fee = get_fee_settings(get_profile(uid))
    targets = get_portfolio_target_weights(uid)
    updates = []
    total_value = total_cost = total_fee = 0.0
    day_by_code, total_day, day_base = day_pl_by_code(positions, quotes, logs)
    for p in positions:
        code = str(p["code"])
        total_cost += float(p["cost"]) * int(p["shares"])
        q = quotes.get(code)
        if not q:
            continue
        shares, cost, price = int(p["shares"]), float(p["cost"]), q["close"]
        value = price * shares
        net, net_pct, fee = net_profit(code, shares, cost, price, p.get("lots"), fee_disc, min_fee)
        day_pl = day_by_code.get(code)
        total_value += value
        total_fee += float(fee or 0)
        updates.append(dict(code=code,price=price,pct=q["pct"],day_pl=day_pl,value=value,target_pct=targets.get(code),
                            gross_pct=(price-cost)/cost*100 if cost else None,
                            net_pl=net,net_pct=net_pct,source=q["source"],updated_at=q["updated_at"]))
    complete = len(quotes) == len(codes) and bool(codes)
    home["portfolio"]["ready"] = complete
    for row in updates:
        row["weight"] = row["value"] / total_value * 100 if complete and total_value else None
    totals = dict(complete=complete,value=total_value if complete else None,
                  net_pl=total_value-total_cost-total_fee if complete else None,
                  net_pct=(total_value-total_cost-total_fee)/total_cost*100 if complete and total_cost else None,
                  day_pl=total_day if complete else None,fee=total_fee if complete else None,
                  day_pct=total_day/day_base*100 if complete and day_base else None)
    import hashlib, json
    view_context = hashlib.sha256(json.dumps(
        {"uid": str(uid), "positions": sorted(positions, key=lambda p: str(p.get("code"))),
         "fees": [fee_disc, min_fee], "targets": targets, "logs": logs},
        sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()
    return dict(ok=True,view_codes=sorted(codes),view_context=view_context,view_as_of=now.strftime("%Y-%m-%d %H:%M:%S"),
                home=home,positions=dict(ok=True,updates=updates,totals=totals,
                market_open=_is_taiwan_intraday_window(now),note=home["quote_freshness"]["text"]))


def _fugle_background_view(uid, rows):
    import copy
    import hashlib
    import json
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()
    key = (str(uid).strip(), digest)
    now = time.monotonic()
    with _WEB_FRAGMENT_CACHE_LOCK:
        hit = _FUGLE_BG_VIEW_CACHE.get(key)
    if hit and now - hit[0] < _FUGLE_BG_VIEW_CACHE_SECONDS:
        return copy.deepcopy(hit[1])
    view = _apply_fugle_browser_quotes(uid, rows, background=True)
    with _WEB_FRAGMENT_CACHE_LOCK:
        for old in [k for k in _FUGLE_BG_VIEW_CACHE if k[0] == key[0]]:
            _FUGLE_BG_VIEW_CACHE.pop(old, None)
        _FUGLE_BG_VIEW_CACHE[key] = (now, copy.deepcopy(view))
    return view

_fugle_background_service = start_server_service(
    get_positions=get_positions, merge_positions=merge_positions,
    get_connection=get_db_connection, release_connection=release_db_connection,
    load_snapshot=_load_shared_data_snapshot, save_snapshot=_save_shared_data_snapshot,
    now=taiwan_now, on_start=on_web_process_start,
)
