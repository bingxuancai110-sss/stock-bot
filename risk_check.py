"""持股頁「體檢」：把現在的持股放回過去一年，估大盤跌時會少多少、誰最集中、誰常一起動。

只做計算，不連網；股價由 main 傳進來。用的是收盤價，沒有把配息加回去。
數字是用過去推估，不是預測。
"""
from array import array
from datetime import date
import threading
import time

MAX_HOLDINGS = 40
MIN_BETA_DAYS = 40  # 少於這個天數，跟大盤的關係不可靠
_SPLIT_LOW, _SPLIT_HIGH = 0.55, 1.8  # 一天變成一半或兩倍不是漲跌，是分割或減資


def etf_group(code):
    """ETF 依代號末碼分類；不是 ETF 回 None。"""
    code = str(code)
    if not code.startswith("00"):
        return None
    return {"A": "主動式 ETF", "D": "主動式 ETF", "B": "債券 ETF",
            "L": "槓桿 ETF", "R": "反向 ETF"}.get(code[-1:], "ETF")


def smooth_splits(rows):
    """把分割、減資前的價格換算成現在的尺度；沒有就原樣回傳。"""
    out, scale, later = [], 1.0, None
    for day, close in reversed(rows):
        if later and not _SPLIT_LOW < later / close < _SPLIT_HIGH:
            scale *= later / close
        out.append((day, close * scale))
        later = close
    return out[::-1]


def _mean(values):
    return sum(values) / len(values)


def _cov(a, b):
    ma, mb = _mean(a), _mean(b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (len(a) - 1)


def _align(rows, days):
    """照大盤的日期排好；當天沒成交就沿用前一天，上市前是 None。"""
    prices, last, out = dict(rows), None, []
    for day in days:
        last = prices.get(day) or last
        out.append(last)
    return out


def _returns(line):
    return [b / a - 1 for a, b in zip(line, line[1:])]


def analyze(holdings, closes, market):
    """holdings: [{code, name, group, shares}]；closes: {代號: [(日期, 收盤)]}；market: [(日期, 指數)]。

    回傳給頁面畫圖的資料，由市值大到小；資料不夠回 None。
    """
    if len(market) < MIN_BETA_DAYS + 1:
        return None
    days, index = [d for d, _ in market], [v for _, v in market]
    index_returns = _returns(index)
    # 大盤常比個股晚一兩天才有；持股照樣走到最新一天，只是那幾天不拿來算跟大盤的關係
    later = [{d for d, _ in closes.get(item["code"]) or [] if d > days[-1]} for item in holdings]
    fresh = sorted(d for d in set().union(*later) if sum(d in own for own in later) * 2 >= sum(map(bool, later)))
    days, index = days + fresh, index + index[-1:] * len(fresh)
    rows, skipped = [], []
    for item in holdings:
        history = smooth_splits([(d, c) for d, c in closes.get(item["code"]) or [] if c and c > 0])
        line = _align(history, days)
        if not history or line[-1] is None:
            skipped.append(item["name"])
            continue
        start = next(i for i, price in enumerate(line) if price)
        rows.append({**item, "line": line, "start": start, "value": history[-1][1] * item["shares"]})
    rows.sort(key=lambda row: -row["value"])
    if not rows:
        return None
    for row in rows:
        own = _returns(row["line"][row["start"]:len(days) - len(fresh)])
        against = index_returns[row["start"]:]
        row["short"] = row["start"] > 5
        spread = _cov(against, against) if len(own) >= MIN_BETA_DAYS else 0
        row["guess"] = not spread
        row["beta"] = _cov(own, against) / spread if spread else 1.0
        if not row["short"]:
            row["line"] = [row["line"][row["start"]]] * row["start"] + row["line"][row["start"]:]
            row["ret"] = _returns(row["line"])
            row["sd"] = _cov(row["ret"], row["ret"]) ** .5
    full = [row for row in rows if not row["short"]]

    def together(a, b):
        if a["short"] or b["short"] or not a["sd"] or not b["sd"]:
            return 0
        return 100 if a is b else round(_cov(a["ret"], b["ret"]) / a["sd"] / b["sd"] * 100)

    total = [sum(row["shares"] * row["line"][i] for row in full) for i in range(len(days))] if full else []
    return {
        "code": [row["code"] for row in rows], "n": [row["name"] for row in rows],
        "g": [row["group"] for row in rows], "v": [round(row["value"], 2) for row in rows],
        "q": [row["shares"] for row in rows],
        "b": [round(row["beta"], 3) for row in rows],
        "sd": [None if row["short"] else round(row["sd"] * 100, 2) for row in rows],
        "yr": [None if row["short"] else round((row["line"][-1] / row["line"][0] - 1) * 100, 1) for row in rows],
        "px": [None if row["short"] else [round(p / row["line"][-1], 3) for p in row["line"][::5] + row["line"][-1:]]
               for row in rows],
        "r": [None if row["short"] else [round(v * 100, 1) for v in row["ret"]] for row in rows],
        "c": [[together(a, b) for b in rows] for a in rows],
        "d": [d.isoformat() for d in days], "hist": [round(v / total[-1], 5) for v in total],
        "m": [round(v / index[-1], 5) for v in index], "late": len(fresh),
        "short": [row["name"] for row in rows if row["short"]],
        "guess": [row["name"] for row in rows if row["guess"]], "skipped": skipped,
    }


class CloseStore:
    """一年收盤的記憶體備份；每檔約 3KB，換了 stamp（例如收盤後）或過期就重抓。"""

    def __init__(self, limit=150):
        self._limit, self._lock, self._saved = limit, threading.Lock(), {}

    def get(self, codes, fetch, stamp, ttl):
        """fetch(缺的代號) 回 {代號: [(日期, 收盤)]}；抓不到時沿用舊的。"""
        now = time.time()
        with self._lock:
            have = {code: self._saved[code] for code in codes if code in self._saved}
        missing = [code for code in codes
                   if code not in have or have[code][1] != stamp or now - have[code][0] >= ttl]
        for code, rows in (fetch(missing) if missing else {}).items():
            if not rows:
                continue
            entry = (now, stamp, array("i", (d.toordinal() for d, _ in rows)), array("d", (c for _, c in rows)))
            have[code] = entry
            with self._lock:
                self._saved.pop(code, None)
                while len(self._saved) >= self._limit:
                    self._saved.pop(next(iter(self._saved)))
                self._saved[code] = entry
        return {code: [(date.fromordinal(d), c) for d, c in zip(entry[2], entry[3])] for code, entry in have.items()}
