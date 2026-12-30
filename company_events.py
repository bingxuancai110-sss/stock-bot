"""持股事件：只收除權息提醒。

事件庫是一份共享快照 company_events:v1，保留 45 天；通知中心「持股事件」與推播都讀它。
公司公告（重大訊息、法說會、董監申報轉讓、庫藏股）已經整個拿掉，舊快照裡留下的也不再讀。
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta

import push_layout

STORE_KEY = "company_events:v1"
KEEP_DAYS = 45


def roc_to_iso(text):
    t = re.sub(r"[^\d/]", "", str(text or ""))
    if "/" in t:
        parts = t.split("/")
        if len(parts) == 3 and all(parts):
            return date(int(parts[0]) + 1911, int(parts[1]), int(parts[2])).isoformat()
        return None
    if len(t) == 7:
        return date(int(t[:3]) + 1911, int(t[3:5]), int(t[5:7])).isoformat()
    if len(t) == 8:
        return date(int(t[:4]), int(t[4:6]), int(t[6:8])).isoformat()
    return None


def _clean(text, limit=None):
    t = re.sub(r"<[^>]+>", "", str(text or "")).replace("&nbsp;", " ").replace("\r", "")
    t = re.sub(r"[ \t\u3000]+", " ", t).strip()
    return t[:limit] if limit else t


def event_id(kind, code, day, text):
    raw = f"{kind}|{code}|{day}|{text}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


# ───────────── 事件庫 ─────────────

def merge(store, events, today: date, seen_at=None):
    """把新事件併入事件庫；回傳 (新庫, 這次新增的事件)。"""
    store = dict(store or {})
    items = dict(store.get("events") or {})
    added = []
    stamp = seen_at or datetime.now().isoformat(timespec="minutes")
    for ev in events:
        if ev["id"] in items:
            continue
        ev = dict(ev)
        ev["seen"] = stamp
        ev["notice_day"] = today.isoformat()
        items[ev["id"]] = ev
        added.append(ev)
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    items = {k: v for k, v in items.items()
             if v.get("kind") == "exdiv" and max(v.get("notice_day") or "", v.get("day") or "") >= cutoff}
    store["events"] = items
    store["updated_at"] = stamp
    return store, added


def events_for_codes(store, codes, since: date):
    codes = set(codes or [])
    out = [ev for ev in (store or {}).get("events", {}).values()
           if ev.get("kind") == "exdiv" and ev.get("code") in codes
           and (ev.get("notice_day") or ev.get("day") or "") >= since.isoformat()]
    out.sort(key=lambda e: (e.get("notice_day") or e.get("day") or "", e.get("seen") or ""), reverse=True)
    return out


def notice_event(ev, shares=0):
    """轉成通知中心的事件格式；headline、brief 和手機通知同一套白話。"""
    # 通知台會留好幾天，日期一律寫幾月幾日，不寫「明天」。
    title, body = push_text(ev, shares, date.min)
    return {
        "headline": title, "brief": "，".join(body.split("\n")),
        "title": f"{ev.get('name') or ev.get('code')} {ev.get('code')}｜除權息",
        "detail": (ev.get("title") or "")[:400], "observed_at": ev.get("seen") or "", "event_key": ev.get("kind"),
        "evidence": {"code": ev.get("code"), "kind": ev.get("kind"), "id": ev.get("id")},
        "badge": "除權息",
    }


def _exdiv_text(ev, shares):
    if ev.get("cash") is None and ev.get("stock") is None:
        return ("明天除權", "公司現金增資，可以認購新股") if "現金增資" in (ev.get("title") or "") else ("明天除權息", ev.get("title") or "")
    bits = []
    if ev.get("cash"):
        bits += [f"每股配 {round(ev['cash'], 2 if ev['cash'] >= 1 else 3):g} 元", f"約領 {ev['cash'] * shares:,.0f} 元" if shares else ""]
    if ev.get("stock"):
        bits.append(f"每千股配 {ev['stock'] * 1000:,.0f} 股")
    return ("明天除權息" if ev.get("cash") and ev.get("stock") else "明天除息" if ev.get("cash") else "明天除權"), push_layout.lines(*bits)


def push_text(ev, shares=0, today=None):
    """(手機標題, 一行內文)。"""
    found = _exdiv_text(ev, shares)
    if today and ev.get("day") != (today + timedelta(days=1)).isoformat():
        day = date.fromisoformat(ev["day"])
        found = found[0].replace("明天", f"{day.month}/{day.day} "), found[1]
    return f"{ev.get('name') or ev.get('code')} {found[0]}", found[1]


def upcoming(schedule, held, today, days=30):
    """自己的股票接下來的除權息：[(日期, 股名, 什麼事, 細節, 代號)]，日期近的在前。held 是 {代號: 股數}，自選股的股數是 0。"""
    end = (today + timedelta(days=days)).isoformat()
    rows = []
    for item in schedule or []:
        if item["code"] in held and today.isoformat() <= item["ex_date"] <= end:
            detail = _exdiv_text(item, held[item["code"]])[1] if item.get("cash") or item.get("stock") else "配多少還沒公布"
            rows.append((item["ex_date"], item["name"], {"息": "除息", "權": "除權"}.get(item.get("kind"), "除權息"), "，".join(detail.split("\n")), item["code"]))
    return sorted(set(rows))


def push_group(items):
    """好幾則合成一則：items 是 [(股名, 標題, 內文)]，一件事一行，放得下就帶上最重要的數字。"""
    rows = []
    for _name, title, body in items:
        facts = [bit for bit in re.split(r"[，\n]", body) if re.search(r"\d", bit)]
        fact = next((bit for bit in facts if bit.startswith("約領")), facts[0] if facts else "")
        full = f"{title}，{fact}"
        rows.append(full if fact and push_layout.width(full) <= push_layout.LINE else title)
    names = [name for name, _title, _body in items]
    return push_layout.who(names, "有新消息" if len(set(names)) > 1 else f"有 {len(items)} 則消息"), push_layout.rows(rows, "則")
