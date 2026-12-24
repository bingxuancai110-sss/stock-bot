"""公司動態：重大訊息、法說會、董監（內部人）申報轉讓、庫藏股。

來源都是公開資訊觀測站／證交所／櫃買中心公開資料：
- 每日重大訊息：證交所 OpenAPI t187ap04_L、櫃買 mopsfin_t187ap04_O（只給最近一天，所以每天收進事件庫）。
- 單一公司今年全部重大訊息：公開資訊觀測站 ajax_t05st01（個股頁用，換股才抓，快取 6 小時）。
- 法說會：公開資訊觀測站 ajax_t100sb02_1，上市／上櫃本月與下月。
- 內部人持股轉讓事前申報：證交所 t187ap12_L、櫃買 mopsfin_t187ap12_O（每日，收進事件庫）。
- 庫藏股：重大訊息主旨含「買回」「庫藏」者。

事件庫是一份共享快照 company_events:v1，保留 45 天；通知中心「持股事件」與推播都讀它。
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import date, datetime, timedelta

import push_layout

_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
STORE_KEY = "company_events:v1"
KEEP_DAYS = 45
KIND_LABELS = {
    "material": "重大訊息",
    "conference": "法說會",
    "insider": "董監申報轉讓",
    "buyback": "庫藏股",
    "exdiv": "除權息",
}
BUYBACK_WORDS = ("買回", "庫藏")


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


def material_kind(subject):
    return "buyback" if any(w in subject for w in BUYBACK_WORDS) else "material"


# ───────────── 解析 ─────────────

def parse_material_rows(rows):
    out = []
    for r in rows or []:
        code = str(r.get("公司代號") or r.get("SecuritiesCompanyCode") or "").strip()
        subject = _clean(next((v for k, v in r.items() if str(k).strip() == "主旨"), ""))
        day = roc_to_iso(r.get("發言日期"))
        if not code or not subject or not day:
            continue
        hhmmss = str(r.get("發言時間") or "").strip().zfill(6)
        kind = material_kind(subject)
        out.append({
            "id": event_id("material", code, day, subject), "kind": kind, "code": code,
            "name": _clean(r.get("公司名稱") or r.get("CompanyName")), "day": day,
            "time": f"{hhmmss[:2]}:{hhmmss[2:4]}" if hhmmss.isdigit() else "",
            "title": subject, "detail": _clean(r.get("說明"), 600),
        })
    return out


def parse_insider_rows(rows):
    out = []
    for r in rows or []:
        code = str(r.get("公司代號") or r.get("SecuritiesCompanyCode") or "").strip()
        day = roc_to_iso(r.get("出表日期") or r.get("Date"))
        if not code or not day:
            continue
        try:
            shares = int(float(str(r.get("預定轉讓總股數-自有持股") or 0).replace(",", "") or 0))
        except ValueError:
            shares = 0
        role = _clean(r.get("申報人身分"))
        person = _clean(r.get("姓名"))
        method = _clean(r.get("預定轉讓方式及股數-轉讓方式"))
        title = f"{role}{person} 申報{method or '轉讓'} {shares / 1000:,.0f} 張" if shares else f"{role}{person} 申報轉讓"
        period = _clean(r.get("有效轉讓期間"))
        detail_bits = []
        if period and "~" in period:
            a, b = period.split("~", 1)
            detail_bits.append(f"轉讓期間 {roc_to_iso(a) or a} ～ {roc_to_iso(b) or b}")
        if r.get("受讓人"):
            detail_bits.append(f"受讓人：{_clean(r.get('受讓人'))}")
        out.append({
            "id": event_id("insider", code, day, title), "kind": "insider", "code": code,
            "name": _clean(r.get("公司名稱") or r.get("CompanyName")), "day": day, "time": "",
            "title": title, "detail": "；".join(detail_bits), "shares": shares,
        })
    return out


def parse_conference_page(page):
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [_clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 6 or not re.fullmatch(r"\d{4,6}[A-Z]?", cells[0]):
            continue
        day = roc_to_iso(cells[2])
        if not day:
            continue
        code, name, at, place, summary = cells[0], cells[1], cells[3], cells[4], cells[5]
        title = f"法說會 {int(day[5:7])}/{int(day[8:10])} {at}".strip()
        out.append({
            "id": event_id("conference", code, day, at), "kind": "conference", "code": code, "name": name,
            "day": day, "time": at, "title": title, "detail": _clean(f"{place}｜{summary}", 300),
        })
    return out


def parse_company_material_page(page, code):
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [_clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        cells = [c for c in cells if c != ""]
        if len(cells) < 5 or cells[0] != code:
            continue
        day = roc_to_iso(cells[2])
        if not day:
            continue
        subject = cells[4]
        out.append({"id": event_id("material", code, day, subject), "kind": material_kind(subject),
                    "code": code, "name": cells[1], "day": day, "time": cells[3][:5], "title": subject, "detail": ""})
    return out


# ───────────── 抓取 ─────────────

def fetch_daily(http):
    """四個來源各抓各的：一個連不上時，其他的照收；全部失敗才算失敗。"""
    events, errors = [], []
    sources = [
        ("https://openapi.twse.com.tw/v1/opendata/t187ap04_L", parse_material_rows),
        ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O", parse_material_rows),
        ("https://openapi.twse.com.tw/v1/opendata/t187ap12_L", parse_insider_rows),
        ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap12_O", parse_insider_rows),
    ]
    for url, parse in sources:
        try:
            r = http.get(url, headers=_HEADERS, timeout=15)
            r.raise_for_status()
            events += parse(r.json())
        except Exception as exc:
            errors.append(exc)
            print("⚠️ 公司動態來源 %s 抓取失敗：%s" % (url.rsplit("/", 1)[-1], type(exc).__name__), flush=True)
    if len(errors) == len(sources):
        raise errors[0]
    return events


def fetch_conferences(http, today: date):
    events = []
    months = [(today.year, today.month)]
    nxt = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    months.append((nxt.year, nxt.month))
    for market in ("sii", "otc"):
        for y, m in months:
            r = http.post("https://mopsov.twse.com.tw/mops/web/ajax_t100sb02_1",
                          data={"encodeURIComponent": "1", "step": "1", "firstin": "1", "off": "1",
                                "TYPEK": market, "year": str(y - 1911), "month": f"{m:02d}", "co_id": ""},
                          headers=_HEADERS, timeout=30)
            r.raise_for_status()
            events += parse_conference_page(r.content.decode("utf-8", errors="ignore"))
            time.sleep(1.5)
    return events


def fetch_company_material(http, code, today: date):
    r = http.post("https://mopsov.twse.com.tw/mops/web/ajax_t05st01",
                  data={"encodeURIComponent": "1", "step": "1", "firstin": "1", "off": "1", "queryName": "co_id",
                        "inpuType": "co_id", "TYPEK": "all", "co_id": code, "year": str(today.year - 1911)},
                  headers=_HEADERS, timeout=20)
    r.raise_for_status()
    return parse_company_material_page(r.content.decode("utf-8", errors="ignore"), code)


# ───────────── 事件庫 ─────────────

def merge(store, events, today: date, seen_at=None):
    """把新事件併入事件庫；回傳 (新庫, 這次新增的事件)。法說會以「第一次看到的日子」當通知日。"""
    store = dict(store or {})
    items = dict(store.get("events") or {})
    added = []
    stamp = seen_at or datetime.now().isoformat(timespec="minutes")
    for ev in events:
        if ev["id"] in items:
            continue
        ev = dict(ev)
        ev["seen"] = stamp
        ev["notice_day"] = today.isoformat() if ev["kind"] in ("conference", "exdiv") else ev["day"]
        items[ev["id"]] = ev
        added.append(ev)
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    items = {k: v for k, v in items.items()
             if max(v.get("notice_day") or "", v.get("day") or "") >= cutoff}
    store["events"] = items
    store["updated_at"] = stamp
    return store, added


def events_for_codes(store, codes, since: date, kinds=None):
    codes = set(codes or [])
    out = []
    for ev in (store or {}).get("events", {}).values():
        if ev.get("code") not in codes or (kinds and ev.get("kind") not in kinds):
            continue
        if (ev.get("notice_day") or ev.get("day") or "") < since.isoformat():
            continue
        out.append(ev)
    out.sort(key=lambda e: (e.get("notice_day") or e.get("day") or "", e.get("seen") or ""), reverse=True)
    return out


def notice_event(ev, shares=0):
    """轉成通知中心的事件格式。會影響要不要續抱的另外帶 headline、brief（和手機通知同一套白話），例行公告沒有。"""
    label = KIND_LABELS.get(ev.get("kind"), "持股事件")
    detail = ev.get("title") or ""
    if ev.get("detail"):
        detail = f"{detail}｜{ev['detail']}" if ev.get("kind") != "material" else detail
    # 通知台會留好幾天，日期一律寫幾月幾日，不寫「明天」。
    worth = push_text(ev, shares, date.min)
    return {
        **({"headline": worth[0], "brief": "，".join(worth[1].split("\n"))} if worth else {}),
        "title": f"{ev.get('name') or ev.get('code')} {ev.get('code')}｜{label}",
        "detail": detail[:400], "observed_at": ev.get("seen") or "", "event_key": ev.get("kind"),
        "evidence": {"code": ev.get("code"), "kind": ev.get("kind"), "id": ev.get("id")},
        "badge": label,
    }


# 會影響「要不要續抱」的重大訊息才推播：(主旨裡的字, 手機標題)。其餘例行公告只留在通知中心。
_WORTH_PUSH = [
    (r"終止上市|終止上櫃|下市|下櫃", "可能下市"),
    (r"停止買賣|暫停交易|停止交易", "要暫停交易"),
    (r"跳票|退票|重整|破產|違約|無法償還", "財務出狀況"),
    (r"火災|爆炸|停工|災害", "發生事故"),
    (r"股份交換|股份轉換|合併(?!財務|財報|營收|報表)|公開收購|收購", "有併購或換股"),
    (r"減資", "要減資"),
    (r"私募", "要私募增資"),
    (r"現金增資", "要現金增資"),
    (r"發行.*(轉換|交換)公司債", "要發可轉債"),
    (r"注意交易資訊|處置", "股價被列注意"),
    (r"自結", "公布自結獲利"),
    (r"股利|盈餘分[配派]", "公布股利"),
    (r"資本支出", "要擴大投資"),
    (r"董事長.*(異動|辭|解任|逝世)|(異動|辭|解任).*董事長", "董事長換人"),
    (r"總經理.*(異動|辭|解任|逝世)|(異動|辭|解任).*總經理", "總經理換人"),
]
# 子公司的事、員工認股註銷、補充更正、進度回報都不推播
_ROUTINE = re.compile(r"代(?!表|理|工)|子公司|孫公司|限制員工|更正|補充|記者會|展延|屆滿|賣回|轉換普通股|副董事長|副總經理|處分有價證券|競業")


def _short(text, limit=36):
    text = re.sub(r"\s+", "", str(text or ""))
    text = re.sub(r"^(公告)?(本公司)?(公告)?(董事會)?(決議)?(通過)?", "", text).rstrip("。")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _notice(subject):
    """公告沒有可整理的欄位時才用主旨；只剩幾個字等於重複標題，就請他點開看。"""
    text = _short(subject)
    return text if len(text) > 8 else "點開看公告內容"


def _field(detail, name):
    found = re.search(r"\d+\.%s[^:：\n]*[:：]\s*([^\n]+)" % name, detail or "")
    value = found.group(1).strip().rstrip("。") if found else ""
    return "" if value in ("不適用", "無", "NA", "N/A") else value


def _buyback_text(ev):
    subject = re.sub(r"\s+", "", ev.get("title") or "")
    if "決議" not in subject or _ROUTINE.search(subject):
        return None
    shares = re.sub(r"\D", "", _field(ev.get("detail"), "預定買回之數量"))
    prices = re.match(r"([\d.,]+)\s*[~～]\s*([\d.,]+)", _field(ev.get("detail"), "買回區間價格"))
    bits = [f"最多 {int(shares) // 1000:,} 張"] if shares else []
    if prices:
        bits.append("%s 到 %s 元" % tuple(f"{float(p.replace(',', '')):,g}" for p in prices.groups()))
    return "要買回庫藏股", push_layout.lines(*bits) or _notice(subject)


def _material_text(ev):
    subject = re.sub(r"\s+", "", ev.get("title") or "")
    if _ROUTINE.search(subject):
        return None
    head = next((words for pattern, words in _WORTH_PUSH if re.search(pattern, subject)), None)
    if not head:
        return None
    detail, body = ev.get("detail"), ""
    if head == "要減資" and _field(detail, "減資比率"):
        body = f"減資比率 {_field(detail, '減資比率')}"
    elif head == "要擴大投資" and _field(detail, "預計投資金額"):
        body = "預計投入 " + re.sub(r"約|新台幣|\s", "", _field(detail, "預計投資金額"))
    elif head.endswith("換人") and _field(detail, "舊任者姓名"):
        new = _field(detail, "新任者姓名")
        body = push_layout.lines(f"{_field(detail, '舊任者姓名')} 卸任", f"{new} 接任" if new else "接任者還沒公布")
    elif head == "股價被列注意":
        body = "公司公布了最近的獲利"
    return head, body or _notice(subject)


def _insider_text(ev):
    """只推真的要在市場上賣的；贈與、信託、洽特定人不會變成賣壓。"""
    subject = ev.get("title") or ""
    if not re.search(r"申報.*(一般交易|鉅額|盤後|拍賣)", subject) or not ev.get("shares"):
        return None
    who = next((role for role in ("董事", "監察人", "經理人", "大股東") if role in subject), "大股東")
    days = re.findall(r"\d{4}-(\d{2})-(\d{2})", ev.get("detail") or "")
    span = " 到 ".join(f"{int(m)}/{int(d)}" for m, d in days[:2])
    return f"{who}要賣 {ev['shares'] / 1000:,.0f} 張", (f"{span} 之間賣出" if span else "已向證交所申報")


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
    """(手機標題, 一行內文)；不值得打擾的回 None（通知中心照樣看得到）。"""
    kind = ev.get("kind")
    if kind == "exdiv":
        found = _exdiv_text(ev, shares)
    elif kind == "conference":
        day = date.fromisoformat(ev["day"])
        when = "明天" if today and day == today + timedelta(days=1) else f"{day.month}/{day.day} "
        found = f"{when}開法說會", f"{ev['time']} 開始" if ev.get("time") else "時間請看公司公告"
    else:
        found = {"buyback": _buyback_text, "insider": _insider_text, "material": _material_text}.get(kind, lambda _ev: None)(ev)
    if not found:
        return None
    if kind == "exdiv" and today and ev.get("day") != (today + timedelta(days=1)).isoformat():
        day = date.fromisoformat(ev["day"])
        found = found[0].replace("明天", f"{day.month}/{day.day} "), found[1]
    return f"{ev.get('name') or ev.get('code')} {found[0]}", found[1]


def upcoming(store, schedule, held, today, days=30):
    """自己的股票接下來要發生的事：[(日期, 股名, 什麼事, 細節, 代號)]，日期近的在前。held 是 {代號: 股數}，自選股的股數是 0。"""
    end = (today + timedelta(days=days)).isoformat()
    rows = [(ev["day"], ev.get("name") or ev["code"], "法說會", f"{ev['time']} 開始" if ev.get("time") else "", ev["code"])
            for ev in ((store or {}).get("events") or {}).values()
            if ev.get("kind") == "conference" and ev.get("code") in held and today.isoformat() <= (ev.get("day") or "") <= end]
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


def conferences_due(store, today: date, is_trading_day=None):
    """下一個交易日（含中間假日）要開、還沒提醒過的法說會；挑出來就記成提醒過。"""
    from exdividend import previous_trading_day
    due = []
    for ev in (store.get("events") or {}).values():
        if ev.get("kind") != "conference" or ev.get("reminded") or not ev.get("day") or ev["day"] <= today.isoformat():
            continue
        if previous_trading_day(date.fromisoformat(ev["day"]), is_trading_day) <= today:
            ev["reminded"] = True
            due.append(ev)
    return due


# ───────────── 個股頁卡片 ─────────────

def _md(day):
    return f"{int(day[5:7])}/{int(day[8:10])}"


def pick(code, company_material, conferences, insiders, today: date):
    """這檔值得列的事件：[(分類, 事件)]，法說會、庫藏股、董監轉讓、近 60 天重訊。"""
    upcoming = sorted((e for e in conferences if e["code"] == code and e["day"] >= today.isoformat()),
                      key=lambda e: e["day"])
    past_conf = sorted((e for e in conferences if e["code"] == code and e["day"] < today.isoformat()),
                       key=lambda e: e["day"], reverse=True)
    material = sorted(company_material, key=lambda e: (e["day"], e.get("time") or ""), reverse=True)
    buyback = [e for e in material if e["kind"] == "buyback"]
    recent = [e for e in material if e["day"] >= (today - timedelta(days=60)).isoformat()][:8]
    insider = sorted((e for e in insiders if e["code"] == code), key=lambda e: e["day"], reverse=True)[:5]
    out = [("法說會", e) for e in upcoming[:2]] or [("上次法說", e) for e in past_conf[:1]]
    out += [("庫藏股", e) for e in buyback[:1]] + [("董監轉讓", e) for e in insider]
    return out + [("重訊", e) for e in recent if e not in buyback[:1]]
