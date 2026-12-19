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
import html
import re
import time
from datetime import date, datetime, timedelta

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
    events = []
    for url in ("https://openapi.twse.com.tw/v1/opendata/t187ap04_L",
                "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"):
        r = http.get(url, headers=_HEADERS, timeout=15)
        r.raise_for_status()
        events += parse_material_rows(r.json())
    for url in ("https://openapi.twse.com.tw/v1/opendata/t187ap12_L",
                "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap12_O"):
        r = http.get(url, headers=_HEADERS, timeout=15)
        r.raise_for_status()
        events += parse_insider_rows(r.json())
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


def notice_event(ev):
    """轉成通知中心的事件格式。"""
    label = KIND_LABELS.get(ev.get("kind"), "持股事件")
    detail = ev.get("title") or ""
    if ev.get("detail"):
        detail = f"{detail}｜{ev['detail']}" if ev.get("kind") != "material" else detail
    return {
        "title": f"{ev.get('name') or ev.get('code')} {ev.get('code')}｜{label}",
        "detail": detail[:400], "observed_at": ev.get("seen") or "", "event_key": ev.get("kind"),
        "evidence": {"code": ev.get("code"), "kind": ev.get("kind"), "id": ev.get("id")},
        "badge": label,
    }


def push_text(ev):
    label = KIND_LABELS.get(ev.get("kind"), "持股事件")
    title = f"{ev.get('name') or ev.get('code')}｜{label}"
    return title, (ev.get("title") or "")[:120]


# ───────────── 個股頁卡片 ─────────────

def _md(day):
    return f"{int(day[5:7])}/{int(day[8:10])}"


def render_card(code, company_material, conferences, insiders, today: date):
    upcoming = sorted((e for e in conferences if e["code"] == code and e["day"] >= today.isoformat()),
                      key=lambda e: e["day"])
    past_conf = sorted((e for e in conferences if e["code"] == code and e["day"] < today.isoformat()),
                       key=lambda e: e["day"], reverse=True)
    material = sorted(company_material, key=lambda e: (e["day"], e.get("time") or ""), reverse=True)
    buyback = [e for e in material if e["kind"] == "buyback"]
    recent = [e for e in material if e["day"] >= (today - timedelta(days=60)).isoformat()][:8]
    insider = sorted((e for e in insiders if e["code"] == code), key=lambda e: e["day"], reverse=True)[:5]

    def row(e, tag):
        detail = f'<p>{html.escape(e["detail"])}</p>' if e.get("detail") else ""
        return (f'<li class="ce-item"><span class="ce-tag ce-{e["kind"]}">{tag}</span>'
                f'<div><b>{html.escape(e["title"])}</b><small>{_md(e["day"])}{(" " + html.escape(e["time"])) if e.get("time") and e["kind"] != "conference" else ""}</small>{detail}</div></li>')

    blocks = []
    if upcoming:
        blocks.append("".join(row(e, "法說會") for e in upcoming[:2]))
    elif past_conf:
        blocks.append(row(past_conf[0], "上次法說"))
    if buyback:
        blocks.append(row(buyback[0], "庫藏股"))
    blocks += [row(e, "董監轉讓") for e in insider]
    blocks += [row(e, "重訊") for e in recent if e not in buyback[:1]]
    if not blocks:
        return '<p class="ce-empty">近 60 天沒有重大訊息、法說會、董監申報轉讓或庫藏股消息。</p>'
    return (f'<ul class="ce-list">{"".join(blocks)}</ul>'
            '<p class="ce-src">資料來源：公開資訊觀測站、證交所／櫃買中心公開資料。董監申報轉讓自上線日起每日累積。</p>')


CE_CSS = """
.ce-list,.sa-wrap .ce-list{margin:0;padding:0;list-style:none}
.ce-item{display:grid;grid-template-columns:auto minmax(0,1fr);gap:10px;align-items:start;padding:10px 0;border-top:1px solid var(--st-sep,#ebebe3)}
.ce-item:first-child{border-top:0;padding-top:2px}
.ce-item b{display:block;font-size:13.5px;line-height:1.55;font-weight:800;color:var(--st-ink,#26382f)}
.ce-item small{display:block;margin-top:2px;font-size:11px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
.ce-item p{margin:4px 0 0;font-size:12px;line-height:1.55;color:var(--st-ink-soft,#5d6b60)}
.ce-tag{display:inline-block;min-width:52px;padding:3px 7px;border-radius:7px;background:var(--st-soft,#eef3f0);text-align:center;font-size:11px;font-weight:900;color:var(--st-ink-soft,#5d6b60);white-space:nowrap}
.ce-tag.ce-conference{background:#e8f1fb;color:#2b5d8a}.ce-tag.ce-buyback{background:#fdf0e3;color:#9a5b17}.ce-tag.ce-insider{background:#f3ecfb;color:#6b4c96}
.ce-empty{margin:4px 0;color:var(--st-ink-faint,#778278);font-size:12.5px;line-height:1.6}
.ce-src{margin:8px 0 0;color:var(--st-ink-faint,#94a3ae);font-size:10.5px}
"""


def placeholder(code):
    return (f'<style>{CE_CSS}</style><div data-lazy-src="/web/api/company-events?code={html.escape(code)}">'
            '<p class="ce-empty">讀取中…</p></div>')
