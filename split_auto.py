"""股票／ETF 分割（含反分割、變更面額）自動調整股數：只用證交所官方預告表，不靠價格猜。

資料來源（證交所，皆為預告表，恢復買賣日前就會公布，比例是官方數字）：
- ETF 分割(反分割)預告表 /rwd/zh/split/TWTC9U：分割(反分割)比率 ＝ 分割後單位數 ÷ 分割前單位數
- 變更股票面額預告表 /rwd/zh/change/TWTB7U：變更股票面額換股率 ＝ 變更前面額 ÷ 變更後面額

規則與 exright_auto 相同：恢復買賣日（事件日）前買進的批次股數 × 比率、總成本不變、
畸零股捨去；只處理事件日在最近 7 天內、且事件日前就已記下的公告；同一事件只套用一次。
"""
from __future__ import annotations

from datetime import date, timedelta

import exright_auto

STORE_KEY = "split_official:v1"
KEEP_DAYS = 60
SOURCES = (
    ("etf", "https://www.twse.com.tw/rwd/zh/split/TWTC9U?response=json"),
    ("par", "https://www.twse.com.tw/rwd/zh/change/TWTB7U?response=json"),
)
_HEADERS = {"User-Agent": "Mozilla/5.0"}


def roc_to_iso(text):
    """'115/12/08' → '2026-12-08'；無法解析回 ''。"""
    try:
        y, m, d = str(text).strip().split("/")
        return date(int(y) + 1911, int(m), int(d)).isoformat()
    except (ValueError, AttributeError):
        return ""


def _ratio(text):
    try:
        value = float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 1 + exright_auto.MAX_STOCK_PER_SHARE and value != 1 else None


def parse_etf(payload):
    """ETF 分割(反分割)預告表 → [{code,name,ex_date,ratio,kind}]。"""
    out = []
    fields = (payload or {}).get("fields") or []
    idx = {name: i for i, name in enumerate(fields)}
    need = ("ETF代號", "名稱", "恢復買賣日期", "分割(反分割)比率")
    if any(k not in idx for k in need):
        return out
    for row in (payload or {}).get("data") or []:
        ex, ratio = roc_to_iso(row[idx["恢復買賣日期"]]), _ratio(row[idx["分割(反分割)比率"]])
        code = str(row[idx["ETF代號"]]).strip()
        if code and ex and ratio:
            out.append({"code": code, "name": str(row[idx["名稱"]]).strip(), "ex_date": ex,
                        "ratio": ratio, "kind": "反分割" if ratio < 1 else "分割"})
    return out


def parse_par(payload):
    """變更股票面額預告表 → [{code,name,ex_date,ratio,kind}]。"""
    out = []
    fields = (payload or {}).get("fields") or []
    idx = {name: i for i, name in enumerate(fields)}
    need = ("股票代號", "名稱", "恢復買賣日期", "變更股票面額換股率")
    if any(k not in idx for k in need):
        return out
    for row in (payload or {}).get("data") or []:
        ex, ratio = roc_to_iso(row[idx["恢復買賣日期"]]), _ratio(row[idx["變更股票面額換股率"]])
        code = str(row[idx["股票代號"]]).strip()
        if code and ex and ratio:
            out.append({"code": code, "name": str(row[idx["名稱"]]).strip(), "ex_date": ex,
                        "ratio": ratio, "kind": "變更面額"})
    return out


def fetch_upcoming(http):
    events = []
    for kind, url in SOURCES:
        try:
            resp = http.get(url, headers=_HEADERS, timeout=20)
            resp.raise_for_status()
            payload = resp.json()
        except Exception:
            continue
        events += parse_etf(payload) if kind == "etf" else parse_par(payload)
    return events


def remember(store, events, seen_at):
    store = dict(store or {})
    known = dict(store.get("events") or {})
    changed = False
    for ev in events or []:
        key = f"{ev['code']}|{ev['ex_date']}"
        old = known.get(key)
        if old and abs(float(old.get("ratio") or 0) - ev["ratio"]) < 1e-9:
            continue
        known[key] = {**ev, "first_seen": (old or {}).get("first_seen") or seen_at}
        changed = True
    store["events"] = known
    return store, changed


def prune(store, today: date):
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    return {**store, "events": {k: v for k, v in (store.get("events") or {}).items()
                                if v.get("ex_date", "") >= cutoff}}


def due(store, today: date, window=exright_auto.APPLY_WINDOW_DAYS):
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


def ratio_text(ratio):
    if ratio >= 1:
        return f"1 單位變 {ratio:g} 單位"
    return f"{1 / ratio:g} 單位合成 1 單位"


def push_text(ev, before, after):
    name = ev.get("name") or ev["code"]
    return (f"{name} {ev['code']} {ev.get('kind') or '分割'}，股數已自動調整",
            f"{ratio_text(float(ev['ratio']))}：{before:,} → {after:,} 股，總成本不變（畸零股捨去）。")
