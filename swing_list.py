"""兩週換股觀察清單：只列名單、記成績，不下單。

每 10 個交易日排一次：近 60 日漲幅、近 20 日波動、月營收相對近 12 月高點，
三項百分位平均取前 10 檔；當天大盤收在 20 日均線下就空手。
做法來自 2021–2026 回測（見 docs/swing-list.md），上線後的成績才算數。

資料一天抓一次（證交所／櫃買收盤、公開資訊觀測站月營收），
每個交易日只存一份精簡快照；不掃盤中、不抓個股。
"""
from __future__ import annotations

import html
import re
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta

import hot_rank

WINDOW = 61                 # 60 個日報酬需要 61 天
REBALANCE_DAYS = 10
PICKS = 10
MIN_VALUE_M = 100           # 20 日均成交金額（百萬元）
COST = 0.0067               # 一買一賣的手續費、稅和滑價
INDEX_NAME = "發行量加權股價指數"
REV_URL = "https://mopsov.twse.com.tw/nas/t21/{market}/t21sc03_{roc}_{month}_{kind}.html"
STATE_KEY = "swing_list:state"
_HEADERS = {"User-Agent": "Mozilla/5.0"}


def day_key(day):
    return "swing_list:day:" + day


def rev_key(month):
    return "swing_list:rev:" + month


# ── 抓資料 ──

def fetch_day(day: date, http):
    """回傳 {"i": 大盤收盤, "r": {代號: [日報酬, 收盤, 成交金額百萬, 名稱]}}；休市回傳 {"closed": True}。

    上櫃還沒公布、或回應不是預期格式時丟例外，下次再試。
    """
    text = day.strftime("%Y%m%d")
    res = http.get("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX",
                   params={"date": text, "type": "ALLBUT0999", "response": "json"},
                   headers=_HEADERS, timeout=15)
    res.raise_for_status()
    payload = res.json()
    rows = hot_rank._parse_twse(payload, text)
    if not rows:
        if "沒有符合" in str((payload or {}).get("stat") or ""):
            return {"closed": True}
        raise ValueError("證交所收盤資料尚未公布")
    index = None
    for table in payload.get("tables") or []:
        for row in table.get("data") or []:
            if len(row) > 1 and str(row[0]).strip() == INDEX_NAME:
                index = hot_rank._num(row[1])
    if not index:
        raise ValueError("缺少大盤收盤")
    res = http.get("https://www.tpex.org.tw/www/zh-tw/afterTrading/otc",
                   params={"date": day.strftime("%Y/%m/%d"), "type": "EW", "response": "json"},
                   headers=_HEADERS, timeout=15)
    res.raise_for_status()
    otc = hot_rank._parse_tpex(res.json(), text)
    if not otc:
        raise ValueError("上櫃收盤資料尚未公布")
    rows.update(otc)
    out = {}
    for code, item in rows.items():
        previous = item["close"] - item["change"]
        if hot_rank.is_common_stock(code) and previous > 0:
            # 漲跌是相對交易所參考價，除權息當天也不會被當成下跌。
            out[code] = [round(item["change"] / previous, 5), item["close"],
                         round(item["value"] / 1e6, 1), item["name"]]
    return {"i": index, "r": out}


def parse_revenue(text):
    """公開資訊觀測站月營收彙總表 → {代號: 當月營收（千元）}。"""
    out = {}
    for code, rest in re.findall(r"<tr align=right><td align=center>(\d{4})</td>(.*?)</tr>", text, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", rest, re.S | re.I)
        if len(cells) > 1:
            value = hot_rank._num(cells[1].strip())
            if value is not None:
                out[code] = value
    return out


def fetch_revenue(month: str, http):
    year, number = int(month[:4]), int(month[4:])
    out = {}
    for market in ("sii", "otc"):
        for kind in (0, 1):             # 1 是外國公司（KY）
            res = http.get(REV_URL.format(market=market, roc=year - 1911, month=number, kind=kind),
                           headers=_HEADERS, timeout=30)
            if res.status_code == 404 and kind == 1:
                continue
            res.raise_for_status()
            rows = parse_revenue(res.content.decode("big5", "ignore"))
            if kind == 0 and not rows:
                raise ValueError("月營收表格讀不到")
            out.update(rows)
    return out


# ── 計算 ──

def revenue_months(day: str):
    """這一天已經公布的最近 12 個營收月份（次月 11 日起算數）。"""
    year, month, number = int(day[:4]), int(day[4:6]), int(day[6:])
    month -= 1 if number >= 11 else 2
    out = []
    for _ in range(12):
        while month <= 0:
            month += 12
            year -= 1
        out.append(f"{year}{month:02d}")
        month -= 1
    return out          # 新到舊


def _percentiles(values):
    """百分位；同值給平均名次（很多檔同時「營收創新高」，不能讓代號大小決定先後）。"""
    ordered = sorted(values.values())
    top = max(len(ordered) - 1, 1)
    return {code: (bisect_left(ordered, v) + bisect_right(ordered, v) - 1) / 2 / top
            for code, v in values.items()}


def rank(history, revenues, limit=PICKS):
    return rank_all(history, revenues)[:limit]


def rank_all(history, revenues):
    """history：最近 61 個交易日（舊到新）的快照；revenues：12 個月（新到舊）。"""
    if len(history) < WINDOW or len(revenues) < 12:
        return []
    history = history[-WINDOW:]
    today = history[-1]["r"]
    momentum, swing, record, detail = {}, {}, {}, {}
    for code, (_, close, _, name) in today.items():
        if not 10 <= close <= 1000 or code not in history[0]["r"]:
            continue
        returns = [d["r"][code][0] if code in d["r"] else None for d in history[1:]]
        if sum(r is not None for r in returns) < 55:
            continue
        value = sum(d["r"][code][2] if code in d["r"] else 0 for d in history[-20:]) / 20
        if value < MIN_VALUE_M:
            continue
        total = 1.0
        for r in returns:
            total *= 1 + (r or 0)
        recent = [r or 0 for r in returns[-20:]]
        mean = sum(recent) / len(recent)
        momentum[code] = total - 1
        swing[code] = (sum((r - mean) ** 2 for r in recent) / len(recent)) ** 0.5
        sales = [m.get(code) for m in revenues[:12]]
        if all(s is not None for s in sales) and max(sales) > 0:
            record[code] = sales[0] / max(sales)
        detail[code] = {"code": code, "name": name, "close": close,
                        "ret60": momentum[code], "rev": record.get(code)}
    ranks = [_percentiles(f) for f in (momentum, swing, record)]
    scores = {code: sum(r[code] for r in ranks) / 3
              for code in momentum if all(code in r for r in ranks)}
    ordered = sorted(scores, key=lambda code: (-scores[code], code))
    return [dict(detail[code], place=n + 1, p=[round(r[code], 3) for r in ranks])
            for n, code in enumerate(ordered)]


def plan(previous, ranked, market_ok, today=None):
    """和上一期比，分出續抱／買進／賣出。回傳 (本期持有, 參考名單, 賣出清單)。"""
    held = {p["code"]: p for p in (previous or {}).get("picks") or []}
    top = ranked[:PICKS]
    picks = [dict(p, action="keep" if p["code"] in held else "buy") for p in top] if market_ok else []
    watch = [] if market_ok else top
    keeping = {p["code"] for p in picks}
    by_code = {p["code"]: p for p in ranked}
    sells = []
    for code, old in held.items():
        if code in keeping:
            continue
        now = by_code.get(code)
        close = ((today or {}).get(code) or [None, None])[1]
        if not market_ok:
            reason = "大盤收在月線下面，整批出場空手"
        elif now:
            reason = f'排名掉到第 {now["place"]} 名，只留前 {PICKS} 名'
        elif close and not 10 <= close <= 1000:
            reason = "股價超出 10–1000 元的篩選範圍"
        else:
            reason = "成交金額不到 1 億，或資料不齊"
        sells.append({"code": code, "name": old.get("name") or code, "reason": reason,
                      "close": now["close"] if now else close})
    return picks, watch, sells


def market_above_ma20(history):
    closes = [d["i"] for d in history[-20:]]
    return len(closes) == 20 and closes[-1] > sum(closes) / 20


# ── 成績 ──

def advance(periods, day, snapshot):
    """把一個新交易日記進成績。進場價是名單公布「隔天」的收盤。"""
    for period in periods:
        if period.get("closed") or not period.get("entry_day") or day <= period["entry_day"]:
            continue
        for pick in period["picks"]:
            row = snapshot["r"].get(pick["code"])
            if row:
                pick["growth"] = pick.get("growth", 1.0) * (1 + row[0])
        period["index_now"] = snapshot["i"]
        period["last_day"] = day
    for n, period in enumerate(periods):
        if not period.get("entry_day") and day > period["signal_day"]:
            period.update(entry_day=day, last_day=day, index_entry=snapshot["i"], index_now=snapshot["i"])
            for older in periods[:n]:
                older["closed"] = True


def performance(periods):
    """每一期的 (清單報酬, 大盤報酬)；清單報酬已扣換股成本。空手期是 0。"""
    out, held = [], set()
    for period in periods:
        codes = {p["code"] for p in period["picks"]}
        if period.get("entry_day"):
            gross = (sum(p.get("growth", 1.0) - 1 for p in period["picks"]) / PICKS
                     if period["picks"] else 0.0)
            # 換進來的付一次來回成本；續抱的不重複扣。
            cost = COST * len(codes - held) / PICKS
            out.append((period, gross - cost, period["index_now"] / period["index_entry"] - 1))
        held = codes
    return out


# ── 排程 ──

def update(state, now: datetime, store, http, day_budget=4, month_budget=2):
    """做一小段工作並回傳新的 state。store 需有 load(key)、save(key, payload)、delete(key)。

    一次最多抓 day_budget 天與 month_budget 個月，免費主機也吃得下；
    第一次上線要分好幾次才補齊 61 天。
    """
    state = dict(state or {})
    have = set(state.get("days") or [])
    closed = set(state.get("closed") or [])
    last = now.date() if (now.hour, now.minute) >= (15, 30) else now.date() - timedelta(days=1)

    wanted, cursor = [], last
    for _ in range(130):
        text = cursor.strftime("%Y%m%d")
        if cursor.weekday() < 5 and text not in closed:
            wanted.append(text)
        if len(wanted) >= WINDOW:
            break
        cursor -= timedelta(days=1)
    missing = [d for d in wanted if d not in have]
    for text in missing[:day_budget]:
        try:
            snapshot = fetch_day(datetime.strptime(text, "%Y%m%d").date(), http)
        except Exception as exc:        # 一天抓不到不擋其他天，下次再試
            print(f"換股清單 {text} 收盤暫時抓不到：{type(exc).__name__}", flush=True)
            continue
        if snapshot.get("closed"):
            # 當天的「查無資料」可能只是還沒公布，隔天再認定休市。
            if text != now.strftime("%Y%m%d"):
                closed.add(text)
            continue
        store.save(day_key(text), snapshot)
        have.add(text)
    state["closed"] = sorted(closed)[-60:]
    state["days"] = sorted(have)[-80:]
    for old in sorted(have)[:-80]:
        store.delete(day_key(old))

    days = state["days"]
    ready = [d for d in wanted if d not in closed]
    state["collected"] = sum(d in have for d in ready)
    if len(ready) < WINDOW or any(d not in have for d in ready):
        return state

    periods = state.get("periods") or []
    for text in days:
        if text > (state.get("applied") or days[-1]):
            advance(periods, text, store.load(day_key(text)))
    state["applied"] = days[-1]

    due = not periods or sum(d > periods[-1]["signal_day"] for d in days) >= REBALANCE_DAYS
    if due:
        months = revenue_months(days[-1])
        absent = [m for m in months if not store.load(rev_key(m))]
        for month in absent[:month_budget]:
            store.save(rev_key(month), fetch_revenue(month, http))
        state["months_missing"] = max(len(absent) - month_budget, 0)
        if len(absent) <= month_budget:
            history = [store.load(day_key(d)) for d in days[-WINDOW:]]
            market_ok = market_above_ma20(history)
            ranked = rank_all(history, [store.load(rev_key(m)) for m in months])
            # 空手期也排出名單給人參考，但不進成績。
            picks, watch, sells = plan(periods[-1] if periods else None, ranked, market_ok,
                                       history[-1]["r"])
            periods.append({"signal_day": days[-1], "market_ok": market_ok,
                            "picks": picks, "watch": watch, "sells": sells})
    state["periods"] = periods[-26:]
    return state


# ── 畫面 ──

CSS = """
.sw{font-family:var(--rd-num,inherit)}
.sw-card{background:#fff;border:1px solid #E1E3DE;border-radius:16px;padding:4px 16px;margin:12px 0}
.sw-head{display:flex;justify-content:space-between;align-items:baseline;gap:8px;padding:12px 0 8px}
.sw-head b{font-size:15.5px}.sw-sub{font-size:12px;font-weight:500;color:var(--ink-soft,#667085)}
.sw-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;padding:11px 0;border-top:1px solid #EFEFF4}
.sw-row b{font-size:15.5px;font-weight:700}.sw-row strong{font-size:15.5px;font-weight:700;text-align:right}
.sw-row small{font-size:12px;font-weight:500;color:var(--ink-soft,#667085)}.sw-row small.sw-r{text-align:right}
.sw .up{color:#D93025}.sw .down{color:#0B8F55}
.sw-empty{padding:18px 0;border-top:1px solid #EFEFF4;font-size:14px;line-height:1.7}
.sw-how{font-size:12px;font-weight:500;color:var(--ink-soft,#667085);padding:0 0 10px}
.sw-act{display:inline-block;font-style:normal;font-size:12px;font-weight:700;line-height:1;padding:4px 7px;border-radius:6px;margin-right:8px;vertical-align:2px}
.sw .sw-buy{background:#D93025;color:#fff}.sw .sw-sell{background:#0B8F55;color:#fff}
.sw .sw-keep,.sw .sw-wait{background:#EEF2F6;color:#475467}
.sw-note{font-size:11.5px;line-height:1.7;color:var(--ink-faint,#98A2B3);margin:14px 4px}
"""


def _pct(value):
    cls = "up" if value > 0.0005 else "down" if value < -0.0005 else "flat"
    return f'<span class="{cls}">{value * 100:+.1f}%</span>'


def _md(day):
    return f"{int(day[4:6])}/{int(day[6:])}"


ACTIONS = {"buy": "買進", "keep": "續抱", "sell": "賣出", "wait": "先不買"}


def _reason(pick):
    """為什麼在名單上：三項各贏過多少股票。"""
    ranks = pick.get("p") or []
    lead = f"（前 {max(round((1 - ranks[0]) * 100), 1)}%）" if ranks else ""
    parts = [f'近 60 天 {pick["ret60"] * 100:+.0f}%{lead}']
    if ranks:
        parts.append(f"波動前 {max(round((1 - ranks[1]) * 100), 1)}%")
    rev = pick.get("rev")
    if rev is not None:
        parts.append("月營收創一年新高" if rev >= 0.9999 else f"月營收是一年高點的 {rev * 100:.0f}%")
    return "・".join(parts)


def _item(action, name, code, right, under, reason):
    return (f'<div class="sw-row"><b><i class="sw-act sw-{action}">{ACTIONS[action]}</i>{html.escape(name)} '
            f'<small>{html.escape(code)}</small></b><strong>{right}</strong>'
            f'<small>{html.escape(reason)}</small><small class="sw-r">{under}</small></div>')


def _row(pick, live, action):
    if live:
        right, under = _pct(pick.get("growth", 1.0) - 1), "本期漲跌"
    else:
        right, under = f'{pick["close"]:,.2f}', "公布時收盤"
    return _item(action, pick["name"], pick["code"], right, under, _reason(pick))


def _sell_row(item):
    close = item.get("close")
    return _item("sell", item["name"], item["code"], f"{close:,.2f}" if close else "—", "公布時收盤",
                 item["reason"])


def render_page_body(state):
    state = state or {}
    periods = state.get("periods") or []
    parts = []
    if not periods:
        have = min(state.get("collected") or 0, WINDOW)
        text = (f"資料準備中：已收集 {have}/{WINDOW} 天收盤。" if have < WINDOW
                else "資料準備中：正在整理月營收。")
        parts.append(f'<div class="sw-card"><div class="sw-empty">{text}<br>'
                     '第一次要幾個小時，之後每天收盤後自己更新。</div></div>')
    else:
        current = periods[-1]
        live = bool(current.get("entry_day")) and current.get("last_day") != current.get("entry_day")
        sells = "".join(_sell_row(x) for x in current.get("sells") or [])
        ordered = sorted(current["picks"], key=lambda p: p.get("action") != "buy")
        rows = "".join(_row(p, live, p.get("action") or "buy") for p in ordered)
        if not current["market_ok"]:
            rows = '<div class="sw-empty">這期空手：公布那天大盤收在月線（20 日均線）下面。</div>' + sells
            if current.get("watch"):
                rows += ('<div class="sw-empty sw-sub">下面只是排名參考，不算成績。</div>'
                         + "".join(_row(p, False, "wait") for p in current["watch"]))
        elif not rows:
            rows = sells + '<div class="sw-empty">這期沒有符合條件的股票。</div>'
        else:
            rows = sells + rows
        left = REBALANCE_DAYS - sum(d > current["signal_day"] for d in state.get("days") or [])
        parts.append(f'<div class="sw-card"><div class="sw-head"><b>本期名單</b><span class="sw-sub">'
                     f'{_md(current["signal_day"])} 公布・約 {max(left, 0)} 個交易日後換</span></div>'
                     f'<div class="sw-how">買賣在公布後的下一個交易日做，換股日之前不動。</div>{rows}</div>')

        scores = performance(periods)
        if scores:
            mine = market = 1.0
            lines = []
            for period, ret, index in scores:
                mine *= 1 + ret
                market *= 1 + index
                label = f'{_md(period["entry_day"])}–{_md(period["last_day"])}'
                label += "" if period["picks"] else "（空手）"
                lines.append(f'<div class="sw-row"><b>{label}</b><strong>{_pct(ret)}</strong>'
                             f'<small>同期大盤 {index * 100:+.1f}%</small><small class="sw-r">清單</small></div>')
            total = (f'<div class="sw-row"><b>累計</b><strong>{_pct(mine - 1)}</strong>'
                     f'<small>同期大盤 {(market - 1) * 100:+.1f}%</small><small class="sw-r">清單</small></div>')
            parts.append(f'<div class="sw-card"><div class="sw-head"><b>實際成績</b><span class="sw-sub">'
                         f'{_md(scores[0][0]["entry_day"])} 開始記</span></div>{total}'
                         f'{"".join(reversed(lines))}</div>')
    parts.append(
        '<p class="sw-note">每 10 個交易日，依近 60 天漲幅、近 20 天波動、月營收高低排出 10 檔；'
        '只看成交金額 1 億以上、股價 10–1000 元的上市櫃股票。成績從公布隔天收盤起算，扣約 0.67% 交易成本。'
        '回測勝率不到五成、曾回落兩到三成。這是觀察用的紀錄，不是買賣建議。</p>')
    return f'<style>{CSS}</style><section class="sw" id="swing-list">{"".join(parts)}</section>'
