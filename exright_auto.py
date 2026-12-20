"""除權（配股）自動調整股數：只用證交所／櫃買官方除權公告，不靠價格猜。

像緯穎 6669 每仟股配 1,984 股，除權日股價會像分割一樣掉到約三分之一；
股數沒跟著調，持股頁就會顯示成大賠。這裡在除權日當天把「除權日前買進」的
持股股數乘上 (1 + 每股配股)，畸零股捨去，總成本不變（成本攤到新股數上）。

安全原則：
- 只處理官方公告的無償配股（TWT48U_ALL / tpex_exright_prepost 的 StockDividendRatio）。
- 只處理在除權日當天或之前就已記下的公告，且除權日在最近 7 天內——
  上線前已發生的除權（使用者可能已自己改過）不會被補做。
- 除權日當天或之後才買的那幾筆不調（領不到配股）。
- 同一使用者／股票／除權日只套用一次（由 main 端資料庫鍵保證）。
"""
from __future__ import annotations

from datetime import date, timedelta

STORE_KEY = "exright_official:v1"
KEEP_DAYS = 60
APPLY_WINDOW_DAYS = 7
MAX_STOCK_PER_SHARE = 19.0


def _key(code, ex_date):
    return f"{code}|{ex_date}"


def remember(store, schedule, seen_at):
    """把公告裡有配股的除權事件記進 store；回傳 (store, 是否有新增)。"""
    store = dict(store or {})
    events = dict(store.get("events") or {})
    changed = False
    for item in schedule or []:
        try:
            stock = float(item.get("stock") or 0)
        except (TypeError, ValueError):
            continue
        code, ex_date = str(item.get("code") or "").strip(), str(item.get("ex_date") or "")[:10]
        if not code or not ex_date or not (0 < stock <= MAX_STOCK_PER_SHARE):
            continue
        key = _key(code, ex_date)
        old = events.get(key)
        if old and abs(float(old.get("stock") or 0) - stock) < 1e-9:
            continue
        events[key] = {"code": code, "name": item.get("name") or code, "ex_date": ex_date,
                       "stock": stock, "first_seen": (old or {}).get("first_seen") or seen_at}
        changed = True
    store["events"] = events
    return store, changed


def prune(store, today: date):
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    events = {k: v for k, v in (store.get("events") or {}).items() if v.get("ex_date", "") >= cutoff}
    return {**store, "events": events}


def due(store, today: date, window=APPLY_WINDOW_DAYS):
    """今天該套用的除權事件：除權日已到、在 window 天內、而且是除權日前（含當天）就記下的公告。"""
    out = []
    oldest = (today - timedelta(days=window)).isoformat()
    for ev in (store or {}).get("events", {}).values():
        ex = ev.get("ex_date", "")
        if not (oldest <= ex <= today.isoformat()):
            continue
        if str(ev.get("first_seen") or "")[:10] > ex:
            continue
        out.append(ev)
    out.sort(key=lambda e: (e["ex_date"], e["code"]))
    return out


def ratio_of(ev):
    return 1.0 + float(ev.get("stock") or 0)


def _as_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def plan_lots(lots, ex_date, ratio, allow_reverse=False):
    """lots: [(id, shares, cost, bought_on)]。

    回傳 (計畫, 調整前股數, 調整後股數)；計畫是 [(id, 舊股數, 舊成本, 新股數, 新成本)]。
    只有除權日前買進的批次（沒填日期的舊資料視為除權前）參與；畸零股以總數捨去，
    依原股數比例分回各筆，餘數給最大的一筆，跟券商總數對得起來。
    """
    ex = _as_date(ex_date)
    eligible = []
    for lot_id, shares, cost, bought_on in lots or []:
        shares, cost = int(shares or 0), float(cost or 0)
        bought = _as_date(bought_on)
        if shares <= 0 or cost <= 0:
            continue
        if ex is not None and bought is not None and bought >= ex:
            continue
        eligible.append((lot_id, shares, cost))
    low = 0.0 if allow_reverse else 1.0
    if not eligible or not (low < ratio <= 1.0 + MAX_STOCK_PER_SHARE):
        return [], 0, 0
    eligible.sort(key=lambda r: (r[1], str(r[0])))  # 最大的一筆放最後拿餘數
    before = sum(r[1] for r in eligible)
    after = int(before * ratio + 1e-9)
    if ratio >= 1.0:
        if after <= before:
            return [], before, before
    else:  # 反分割：股數變少；任何一筆會變成 0 股就不自動調整（交給本人）
        if after < 1 or after >= before:
            return [], before, before
        if any(int(after * shares / before) < 1 for _, shares, _ in eligible):
            return [], before, before
    plan, allocated = [], 0
    for idx, (lot_id, shares, cost) in enumerate(eligible):
        if idx == len(eligible) - 1:
            new_shares = after - allocated
        else:
            new_shares = int(after * shares / before)
            allocated += new_shares
        if new_shares <= 0:
            continue
        plan.append((lot_id, shares, cost, new_shares, round(shares * cost / new_shares, 4)))
    return plan, before, after


def push_text(ev, before, after):
    name = ev.get("name") or ev["code"]
    return (f"{name} {ev['code']} 除權，股數已自動調整",
            f"每股配 {float(ev['stock']):g} 股：{before:,} → {after:,} 股，總成本不變（畸零股捨去）。")
