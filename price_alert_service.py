"""自訂價格提醒：把判斷（price_alerts.py）接上報價、推播和登入。"""
import price_alerts
from company_stores import _exdiv_schedule
from fugle_quotes import _fugle_background_service
from line_links import _line_alert
from price_history import _daily_bars
from push_pages import _push_json, _same_origin_json_post
from push_service import _push_line_with_retry
from stock_quotes import get_market_map, normalize_code, short_company_name, stock_display_name
from tw_calendar import is_twse_trading_day, taiwan_now
from user_accounts import _alert_lines, is_user_quiet_hours
from web_app import app, web_login_required
from zone_notices import _zone_reach, _zone_sql


# ───────── 自訂價格提醒（K 線上拖線；判斷、文案和存取都在 price_alerts.py） ─────────
def _price_alert_push(uid, title, body, url, tag):
    _push_line_with_retry(uid, _line_alert(uid, title, body, url, tag))


def _price_alert_detail(code):
    import position_intraday
    return position_intraday.detail(code, (get_market_map() or {}).get(code), 60)


def _price_alert_close(code):
    closes = [value for value in (_daily_bars().get(code) or {}).get("closes") or [] if value]
    return float(closes[-1]) if closes else None

_price_alerts = price_alerts.Service(
    sql=_zone_sql, now=taiwan_now, trading_day=is_twse_trading_day,
    live=lambda uid: bool(_fugle_background_service and _fugle_background_service.enabled_for(uid)),
    quotes=lambda uid, codes, now: _fugle_background_service.quotes(uid, codes, now) if _fugle_background_service else {},
    lines=lambda codes, day: _alert_lines(codes, 60, day), detail=_price_alert_detail, close=_price_alert_close,
    exdiv=lambda day: {item["code"] for item in _exdiv_schedule(saved_first=True) if item.get("ex_date") == day.isoformat()},
    quiet=is_user_quiet_hours, push=_price_alert_push)

app.register_blueprint(price_alerts.create_blueprint(
    _price_alerts, login=web_login_required, same_origin=_same_origin_json_post, reply=_push_json,
    normalize=normalize_code, name_of=lambda code: short_company_name(stock_display_name(code)), reach=_zone_reach))
