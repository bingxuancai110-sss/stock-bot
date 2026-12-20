"""早報「今日焦點」：昨天資金集中的個股與重大訊息（只列事實，不給買賣建議）。

全部由已有的公開資料整理：證交所／櫃買收盤成交值、三大法人買賣超（inst_history）、
公開資訊觀測站重大訊息。金額＝買賣超張數 × 當日收盤價的估算。
"""
from home_chips import is_common_stock


def inst_money_board(rows, prices, names=None, top=5):
    """rows: [(code, 日期, 名稱, 外資張, 投信張[, 自營張])]。
    回傳 (最新日, 買超前幾名, 賣超前幾名)，每筆 {code,name,lots,amt(億元)}；沒有收盤價的略過。"""
    latest = None
    per = {}
    for row in rows or []:
        code, day, name, foreign, trust = row[:5]
        dealer = row[5] if len(row) > 5 else 0
        code = str(code).strip()
        if not is_common_stock(code):
            continue
        if latest is None or day > latest:
            latest = day
        per.setdefault(day, {})[code] = (name, int(foreign or 0) + int(trust or 0) + int(dealer or 0))
    if latest is None:
        return None, [], []
    items = []
    for code, (name, lots) in per[latest].items():
        px = (prices or {}).get(code)
        if not px or not lots:
            continue
        items.append({"code": code, "name": (names or {}).get(code) or name or code,
                      "lots": lots, "amt": lots * 1000 * px / 1e8})
    buys = sorted((i for i in items if i["amt"] > 0), key=lambda i: -i["amt"])[:top]
    sells = sorted((i for i in items if i["amt"] < 0), key=lambda i: i["amt"])[:top]
    return latest, buys, sells


def pick_events(events, rank, since_iso, limit=6):
    """重大訊息：只留 since 之後、且在成交值排名內的公司（rank={代號: 名次}），依名次排序。"""
    out = []
    for ev in events or []:
        if ev.get("kind") not in ("material", "buyback"):
            continue
        day = ev.get("notice_day") or ev.get("day") or ""
        code = str(ev.get("code") or "")
        if day < since_iso or code not in rank:
            continue
        out.append(ev)
    out.sort(key=lambda e: (rank.get(str(e.get("code"))), e.get("day") or "", e.get("time") or ""))
    seen, uniq = set(), []
    for ev in out:
        key = (ev.get("code"), ev.get("title"))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(ev)
    return uniq[:limit]
