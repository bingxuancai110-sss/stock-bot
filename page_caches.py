"""頁面片段與走勢圖的短期快取。"""
import threading
import time


_WEB_FRAGMENT_CACHE = {}

_WEB_FRAGMENT_CACHE_LOCK = threading.RLock()

_WEB_FRAGMENT_CACHE_MAX = 96

# 富果背景行情：每個開著的頁面每 15 秒問一次，每次 7 趟 DB（約 4 秒）。
# 同一份行情與持股的計算結果短暫重用；持股／今日快取被清掉時一起清。
_FUGLE_BG_VIEW_CACHE = {}

# Trend chart content is identical across 今日／持股 when user, period and benchmark are identical.
_PORTFOLIO_TREND_HTML_CACHE = {}

_PORTFOLIO_TREND_HTML_CACHE_LOCK = threading.RLock()


def _web_fragment_cache_get(page, key, ttl_seconds):
    cache_key = (str(page), key)
    now = time.monotonic()
    with _WEB_FRAGMENT_CACHE_LOCK:
        entry = _WEB_FRAGMENT_CACHE.get(cache_key)
        if not entry:
            return None
        if now - entry[0] > max(0.0, float(ttl_seconds)):
            _WEB_FRAGMENT_CACHE.pop(cache_key, None)
            return None
        return entry[1]


def _web_fragment_cache_put(page, key, body):
    if not key or not isinstance(body, str) or not body:
        return
    cache_key = (str(page), key)
    with _WEB_FRAGMENT_CACHE_LOCK:
        _WEB_FRAGMENT_CACHE[cache_key] = (time.monotonic(), body)
        if len(_WEB_FRAGMENT_CACHE) > _WEB_FRAGMENT_CACHE_MAX:
            oldest = sorted(_WEB_FRAGMENT_CACHE.items(), key=lambda item: item[1][0])[:24]
            for old_key, _entry in oldest:
                _WEB_FRAGMENT_CACHE.pop(old_key, None)


def _web_fragment_cache_clear(page=None, user_id=None):
    page = str(page) if page is not None else None
    user_id = str(user_id).strip() if user_id is not None else None
    with _WEB_FRAGMENT_CACHE_LOCK:
        for cache_key in list(_WEB_FRAGMENT_CACHE):
            cache_page, key = cache_key
            if page is not None and cache_page != page:
                continue
            if user_id is not None:
                if not isinstance(key, tuple) or not key or str(key[0]).strip() != user_id:
                    continue
            _WEB_FRAGMENT_CACHE.pop(cache_key, None)
        if page is None or page.startswith(("positions", "portfolio")):
            for cache_key in list(_FUGLE_BG_VIEW_CACHE):
                if user_id is None or cache_key[0] == user_id:
                    _FUGLE_BG_VIEW_CACHE.pop(cache_key, None)


def _clear_portfolio_trend_html_cache(user_id):
    uid_key = str(user_id).strip()
    with _PORTFOLIO_TREND_HTML_CACHE_LOCK:
        for key in list(_PORTFOLIO_TREND_HTML_CACHE):
            if key and key[0] == uid_key:
                _PORTFOLIO_TREND_HTML_CACHE.pop(key, None)
        for key in list(_PORTFOLIO_TREND_SERIES_CACHE):
            if key and key[0] == uid_key:
                _PORTFOLIO_TREND_SERIES_CACHE.pop(key, None)

_PORTFOLIO_TREND_SERIES_CACHE = {}

import market_scan_memory
market_scan_memory.register(globals())
