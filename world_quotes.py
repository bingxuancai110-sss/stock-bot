"""國際行情報價（Yahoo）。"""
import requests
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from stock_quotes import _skips_trading_day, _yahoo_reported_previous



def fetch_quote(symbol):
    """抓單一標的最新收盤與漲跌。回傳 (價格, 漲跌幅%, 漲跌絕對值) 或 None。"""
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
        res = requests.get(url, timeout=8, headers={'User-Agent': 'Mozilla/5.0'}).json()
        result = res.get('chart', {}).get('result', [])
        if not result:
            return None
        meta = result[0].get('meta', {})
        close = meta.get('regularMarketPrice')
        quote_block = result[0].get('indicators', {}).get('quote', [{}])[0]
        raw_closes = quote_block.get('close', []) or []
        timestamps = result[0].get('timestamp', []) or []
        if not close:
            close = next((c for c in reversed(raw_closes) if c is not None), None)
        if close is None or float(close) <= 0:
            return None

        # 漲跌幅的基準必須是「報價日期之前最近一個有效交易日」，
        # 不能從尾端找第一個不同價格。若昨天收盤恰好等於今天現價，
        # 舊邏輯會跳過昨天、抓到前天，造成多日漲跌被誤標成單日漲跌。
        # 以 Yahoo 日K時間戳與市場時區判斷今日 K 棒是否已存在，並跳過 null
        # 價格但不跳過「價格相同」的有效交易日。
        prev = None
        try:
            from zoneinfo import ZoneInfo
            tz_name = str(meta.get('exchangeTimezoneName') or '')
            if not tz_name and str(symbol).upper().endswith(('.TW', '.TWO')):
                tz_name = 'Asia/Taipei'
            market_tz = ZoneInfo(tz_name) if tz_name else timezone.utc
            quote_ts = meta.get('regularMarketTime')
            quote_day = (datetime.fromtimestamp(int(quote_ts), market_tz).date()
                         if quote_ts else None)
            dated_closes = []
            for ts, value in zip(timestamps, raw_closes):
                if value is None:
                    continue
                bar_day = datetime.fromtimestamp(int(ts), market_tz).date()
                dated_closes.append((bar_day, float(value)))
            if dated_closes:
                prior_days = [(day, value) for day, value in dated_closes
                              if quote_day is None or day < quote_day]
                same_day = [(day, value) for day, value in dated_closes
                            if quote_day is not None and day == quote_day]
                if prior_days:
                    prev = prior_days[-1][1]
                    # Yahoo 偶爾整天缺一根日K（美股指數也會），前一根就不是昨收。
                    # 台股照交易日曆判斷；其他市場中間有平日就改用它自報的漲跌幅，
                    # 遇到休市日那個漲跌幅本來就是對前一交易日，一樣正確。
                    if quote_day:
                        last_day = prior_days[-1][0]
                        if tz_name == 'Asia/Taipei':
                            gap = _skips_trading_day(last_day, quote_day)
                        else:
                            gap = any((last_day + timedelta(days=n)).weekday() < 5
                                      for n in range(1, (quote_day - last_day).days))
                        if gap:
                            prev = _yahoo_reported_previous(meta) or prev
                elif len(dated_closes) >= 2:
                    prev = dated_closes[-2][1]
                elif same_day and meta.get('chartPreviousClose'):
                    prev = float(meta['chartPreviousClose'])
        except (ImportError, TypeError, ValueError, OverflowError, OSError):
            prev = None

        # 時間戳缺失／格式異常時才使用保守 fallback；仍採最近一筆有效日K，
        # 不再掃描並跳過「價格相同」的交易日。
        if prev is None:
            valid_closes = [float(c) for c in raw_closes if c is not None]
            if len(valid_closes) >= 2:
                prev = valid_closes[-2] if abs(valid_closes[-1] - float(close)) <= max(0.005, abs(float(close)) * 1e-6) else valid_closes[-1]
            else:
                prev = meta.get('chartPreviousClose')
        try:
            prev = float(prev)
        except (TypeError, ValueError):
            return None
        if prev <= 0:
            return None
        # 順手記下這筆報價的日期。回傳值維持既有的三元組（很多地方在用），
        # 日期改放進模組層的小字典，需要的頁面自己去查。
        # 沒有日期的話，畫面只能寫「既有收盤資料」，
        # 使用者分不出那是昨天的還是前天的——實際發生過。
        try:
            stamp = meta.get('regularMarketTime')
            _QUOTE_OBSERVED_AT.pop(symbol, None)
            _QUOTE_DATES.pop(symbol, None)
            if stamp:
                _QUOTE_OBSERVED_AT[symbol] = datetime.fromtimestamp(int(stamp), timezone.utc).isoformat()
                _QUOTE_DATES[symbol] = datetime.fromtimestamp(
                    int(stamp), timezone(timedelta(hours=-4))).strftime("%m/%d")
        except (TypeError, ValueError, OSError):
            pass
        return close, (close - prev) / prev * 100, close - prev
    except Exception as e:
        print(f"❌ 抓取 {symbol} 失敗: {e}")
        return None

# 各代號最近一次取得報價的日期（美東時間），供畫面標示資料日。
# 只是顯示用的輔助資料，抓不到就不標，不影響任何計算。
_QUOTE_DATES = {}

_QUOTE_OBSERVED_AT = {}

# 盤前簡報要看的標的。想增減直接改這裡，格式是 (顯示名稱, Yahoo代號)
BRIEF_INDICES = [
    ("道瓊", "^DJI"), ("那斯達克", "^IXIC"),
    ("S&P 500", "^GSPC"), ("費城半導體", "^SOX"),
]

BRIEF_MACRO = [
    ("美10年債殖利率", "^TNX"), ("VIX 恐慌指數", "^VIX"),
    ("美元指數", "DX-Y.NYB"), ("布蘭特原油", "BZ=F"),
]

BRIEF_STOCKS = [
    ("輝達 NVDA", "NVDA"), ("博通 AVGO", "AVGO"), ("超微 AMD", "AMD"),
    ("美光 MU", "MU"), ("Lumentum LITE", "LITE"), ("台積電ADR", "TSM"),
]


def fetch_quotes_bulk(symbols, workers=12):
    """並行抓多個 Yahoo 代號的報價，回傳 {symbol: (價格, 漲跌幅%, 漲跌值) 或 None}。"""
    symbols = list(dict.fromkeys(s for s in symbols if s))
    if not symbols:
        return {}

    def safe(s):
        try:
            return fetch_quote(s)
        except Exception as e:
            print(f"⚠️ 並行抓取報價失敗 {s}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=min(workers, len(symbols))) as ex:
        return dict(zip(symbols, ex.map(safe, symbols)))
