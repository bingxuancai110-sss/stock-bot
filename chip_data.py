"""個股「法人籌碼」卡的融資券、大戶、外資三個小分頁資料。

來源（皆為官方公開資料，整個市場一天一份，跟使用者無關）：
- 融資融券：證交所 MI_MARGN、櫃買 margin/balance（張）。
- 外資持股比率：證交所 MI_QFIIS、櫃買 insti/qfii（%）。
- 千張大戶：集保結算所開放資料 1-5 股權分散表（每週一份，只提供最新一週，
  所以歷史從開始抓的那週起逐週累積）。

每天／每週的資料抓到後存成共享快照，之後只讀快照。缺的日子由背景執行緒慢慢補，
每次請求間隔幾秒，避免被交易所擋。
"""
from __future__ import annotations

import csv
import html
import io
import threading
import time
from datetime import date, datetime, timedelta

_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
HISTORY_DAYS = 20
REQUEST_GAP = 2.5
EMPTY_RETRY = 1800
TDCC_LEVEL_1000 = "15"   # 持股 1,000,001 股以上
TDCC_TOTAL = "17"


def _num(value):
    text = str(value if value is not None else "").replace(",", "").replace("%", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def _code(value):
    return str(value or "").strip()


# ───────────── 解析 ─────────────

def parse_twse_margin(payload):
    out = {}
    if not isinstance(payload, dict) or str(payload.get("stat") or "").upper() != "OK":
        return out
    for table in payload.get("tables") or []:
        fields = [str(f).strip() for f in (table.get("fields") or [])]
        if len(fields) < 13 or fields[0] != "代號":
            continue
        for row in table.get("data") or []:
            if len(row) < 13:
                continue
            fin_prev, fin, short_prev, short = (_num(row[5]), _num(row[6]), _num(row[11]), _num(row[12]))
            if fin is None or short is None:
                continue
            out[_code(row[0])] = [int(fin), int(fin - (fin_prev or 0)), int(short), int(short - (short_prev or 0))]
    return out


def parse_tpex_margin(payload):
    out = {}
    for table in (payload or {}).get("tables") or []:
        fields = [str(f).strip() for f in (table.get("fields") or [])]
        need = ("代號", "前資餘額(張)", "資餘額", "前券餘額(張)", "券餘額")
        if not all(n in fields for n in need):
            continue
        idx = {n: fields.index(n) for n in need}
        for row in table.get("data") or []:
            if len(row) <= max(idx.values()):
                continue
            fin, fin_prev = _num(row[idx["資餘額"]]), _num(row[idx["前資餘額(張)"]])
            short, short_prev = _num(row[idx["券餘額"]]), _num(row[idx["前券餘額(張)"]])
            if fin is None or short is None:
                continue
            out[_code(row[idx["代號"]])] = [int(fin), int(fin - (fin_prev or 0)), int(short), int(short - (short_prev or 0))]
    return out


def parse_twse_qfii(payload):
    out = {}
    if not isinstance(payload, dict) or str(payload.get("stat") or "").upper() != "OK":
        return out
    fields = [str(f).strip() for f in (payload.get("fields") or [])]
    rows = payload.get("data") or []
    if not fields:
        table = next((t for t in payload.get("tables") or [] if t.get("fields")), {})
        fields = [str(f).strip() for f in table.get("fields") or []]
        rows = table.get("data") or []
    if "證券代號" not in fields or "全體外資及陸資持股比率" not in fields:
        return out
    ci, pi = fields.index("證券代號"), fields.index("全體外資及陸資持股比率")
    for row in rows:
        if len(row) > max(ci, pi):
            pct = _num(row[pi])
            if pct is not None:
                out[_code(row[ci])] = round(pct, 2)
    return out


def parse_tpex_qfii(payload):
    out = {}
    for table in (payload or {}).get("tables") or []:
        fields = [str(f).strip() for f in (table.get("fields") or [])]
        pi = next((i for i, f in enumerate(fields) if f.startswith("僑外資及陸資持股比率")), None)
        if "代號" not in fields or pi is None:
            continue
        ci = fields.index("代號")
        for row in table.get("data") or []:
            if len(row) > max(ci, pi):
                pct = _num(row[pi])
                if pct is not None:
                    out[_code(row[ci])] = round(pct, 2)
    return out


def parse_tdcc(text):
    """回傳 (資料日期 YYYYMMDD, {code: [千張大戶比例%, 千張大戶人數, 總人數]})。"""
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    next(reader, None)
    day, out = "", {}
    for row in reader:
        if len(row) < 6:
            continue
        code, level = _code(row[1]), row[2].strip()
        if level not in (TDCC_LEVEL_1000, TDCC_TOTAL):
            continue
        day = day or row[0].strip()
        item = out.setdefault(code, [0.0, 0, 0])
        if level == TDCC_LEVEL_1000:
            item[0] = _num(row[5]) or 0.0
            item[1] = int(_num(row[3]) or 0)
        else:
            item[2] = int(_num(row[3]) or 0)
    return day, out


# ───────────── 抓取 ─────────────

def fetch_margin_day(http, day: date):
    d8 = day.strftime("%Y%m%d")
    r = http.get("https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN",
                 params={"date": d8, "selectType": "ALL", "response": "json"}, headers=_HEADERS, timeout=12)
    r.raise_for_status()
    rows = parse_twse_margin(r.json())
    if not rows:
        return {}
    time.sleep(REQUEST_GAP)
    r = http.get("https://www.tpex.org.tw/www/zh-tw/margin/balance",
                 params={"date": day.strftime("%Y/%m/%d"), "response": "json"}, headers=_HEADERS, timeout=12)
    r.raise_for_status()
    payload = r.json()
    if str(payload.get("date") or "")[:8] == d8:
        rows.update(parse_tpex_margin(payload))
    return rows


def fetch_qfii_day(http, day: date):
    d8 = day.strftime("%Y%m%d")
    r = http.get("https://www.twse.com.tw/rwd/zh/fund/MI_QFIIS",
                 params={"date": d8, "selectType": "ALLBUT0999", "response": "json"}, headers=_HEADERS, timeout=12)
    r.raise_for_status()
    rows = parse_twse_qfii(r.json())
    if not rows:
        return {}
    time.sleep(REQUEST_GAP)
    r = http.get("https://www.tpex.org.tw/www/zh-tw/insti/qfii",
                 params={"date": day.strftime("%Y/%m/%d"), "response": "json"}, headers=_HEADERS, timeout=12)
    r.raise_for_status()
    rows.update(parse_tpex_qfii(r.json()))
    return rows


def fetch_tdcc_week(http):
    r = http.get("https://opendata.tdcc.com.tw/getOD.ashx", params={"id": "1-5"}, headers=_HEADERS, timeout=40)
    r.raise_for_status()
    return parse_tdcc(r.content.decode("utf-8-sig", errors="ignore"))


def parse_outstanding(text):
    """回傳 (資料日期 YYYYMMDD, {code: 總股數})；ETF 是發行單位數。"""
    day, out = "", {}
    for row in csv.reader(io.StringIO(text.lstrip("\ufeff"))):
        if len(row) >= 5 and row[2].strip() == TDCC_TOTAL and (_num(row[4]) or 0) > 0:
            day = day or row[0].strip()
            out[_code(row[1])] = int(_num(row[4]))
    return day, out


def fetch_outstanding(http):
    r = http.get("https://opendata.tdcc.com.tw/getOD.ashx", params={"id": "1-5"}, headers=_HEADERS, timeout=40)
    r.raise_for_status()
    return parse_outstanding(r.content.decode("utf-8-sig", errors="ignore"))


# ───────────── 快取與背景補資料 ─────────────

class ChipStore:
    """kind: margin / qfii / tdcc。load_many(keys)->{key: payload}，save(key, payload, day)。"""

    def __init__(self, http, load_many, save, now_fn):
        self.http, self._load_many, self._save, self.now = http, load_many, save, now_fn
        self.mem: dict[str, dict] = {}
        self.absent: dict[str, float] = {}
        self.empty_at: dict[str, float] = {}
        self.lock = threading.Lock()
        self.worker = None
        self.tdcc_checked = 0.0

    def expected_days(self, count=HISTORY_DAYS):
        now = self.now()
        # 融資券約 21:30、外資持股約 15:30 公布；保守以 21:30 後才找當天。
        cursor = now.date() if (now.hour, now.minute) >= (21, 30) else now.date() - timedelta(days=1)
        days = []
        while len(days) < count + 8:
            if cursor.weekday() < 5:
                days.append(cursor)
            cursor -= timedelta(days=1)
        return days

    def _key(self, kind, day):
        return f"chips_{kind}:{day.strftime('%Y%m%d') if isinstance(day, date) else day}"

    def _hydrate(self, keys):
        # 休市日、還沒公布的期別永遠查不到：兩分鐘內不重問，否則每檔都多一趟資料庫來回
        now = time.monotonic()
        missing = [k for k in keys if k not in self.mem and now - self.absent.get(k, -1e9) > 120]
        if missing:
            try:
                loaded = self._load_many(missing) or {}
            except Exception:
                return
            self.absent.update((k, now) for k in missing if not loaded.get(k))
            for k, v in loaded.items():
                if isinstance(v, dict) and v:
                    self.mem[k] = v

    def series(self, kind, code, count=HISTORY_DAYS):
        """回傳 [(date, value)] 由舊到新；並讓背景補缺的日子。"""
        days = self.expected_days(count)
        keys = [self._key(kind, d) for d in days]
        self._hydrate(keys)
        out = []
        for d, k in zip(days, keys):
            data = self.mem.get(k)
            if data and code in data:
                out.append((d, data[code]))
            if len(out) >= count:
                break
        self._ensure_worker()
        return list(reversed(out))

    def tdcc_series(self, code, weeks=12):
        index_key = "chips_tdcc_index"
        self._hydrate([index_key])
        weeks_list = (self.mem.get(index_key) or {}).get("days") or []
        keys = [self._key("tdcc", d) for d in weeks_list[-weeks:]]
        self._hydrate(keys)
        out = []
        for d, k in zip(weeks_list[-weeks:], keys):
            data = self.mem.get(k) or {}
            if code in data:
                out.append((d, data[code]))
        self._ensure_worker()
        return out

    def day_snapshots(self, kind, count=5):
        """最近幾個交易日的全市場資料：[(日期, {code: [...]})] 由新到舊。"""
        days = self.expected_days(count)
        keys = [self._key(kind, d) for d in days]
        self._hydrate(keys)
        out = [(d, self.mem.get(k)) for d, k in zip(days, keys) if self.mem.get(k)]
        self._ensure_worker()
        return out[:count]

    def tdcc_latest(self, weeks=2):
        """最新幾週的全市場千張大戶資料：[(YYYYMMDD, {code: [...]})] 由新到舊。"""
        index_key = "chips_tdcc_index"
        self._hydrate([index_key])
        days = sorted((self.mem.get(index_key) or {}).get("days") or [], reverse=True)[:weeks]
        keys = [self._key("tdcc", d) for d in days]
        self._hydrate(keys)
        self._ensure_worker()
        return [(d, self.mem.get(k) or {}) for d, k in zip(days, keys) if self.mem.get(k)]

    def _ensure_worker(self):
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            self.worker = threading.Thread(target=self._backfill, name="chip-backfill", daemon=True)
            self.worker.start()

    def _backfill(self):
        try:
            for kind, fetch in (("margin", fetch_margin_day), ("qfii", fetch_qfii_day)):
                for day in self.expected_days()[:HISTORY_DAYS + 4]:
                    key = self._key(kind, day)
                    if key in self.mem or time.time() - self.empty_at.get(key, 0) < EMPTY_RETRY:
                        continue
                    self._hydrate([key])
                    if key in self.mem:
                        continue
                    try:
                        rows = fetch(self.http, day)
                    except Exception as exc:
                        print("⚠️ 籌碼資料 %s %s 抓取失敗：%s" % (kind, day, type(exc).__name__), flush=True)
                        rows = {}
                    if rows:
                        self.mem[key] = rows
                        try:
                            self._save(key, rows, day)
                        except Exception:
                            pass
                    else:
                        self.empty_at[key] = time.time()
                    time.sleep(REQUEST_GAP)
            if time.time() - self.tdcc_checked > 6 * 3600:
                self.tdcc_checked = time.time()
                self._refresh_tdcc()
        except Exception as exc:
            print("⚠️ 籌碼背景補資料中斷：%s" % type(exc).__name__, flush=True)

    def _refresh_tdcc(self):
        index_key = "chips_tdcc_index"
        self._hydrate([index_key])
        index = dict(self.mem.get(index_key) or {"days": []})
        try:
            day, rows = fetch_tdcc_week(self.http)
        except Exception as exc:
            print("⚠️ 集保股權分散表抓取失敗：%s" % type(exc).__name__, flush=True)
            return
        if not day or not rows or day in index["days"]:
            return
        key = self._key("tdcc", day)
        self.mem[key] = rows
        index["days"] = sorted(set(index["days"]) | {day})[-60:]
        self.mem[index_key] = index
        as_date = datetime.strptime(day, "%Y%m%d").date()
        try:
            self._save(key, rows, as_date)
            self._save(index_key, index, as_date)
        except Exception:
            pass


# ───────────── 畫面 ─────────────

def _md(d):
    if isinstance(d, str):
        return f"{int(d[4:6])}/{int(d[6:8])}"
    return f"{d.month}/{d.day}"


def sparkline(values, width=280, height=54, color="var(--st-accent,#2b648a)"):
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = width / (len(vals) - 1)
    pts = " ".join(f"{i * step:.1f},{height - 4 - (v - lo) / span * (height - 8):.1f}" for i, v in enumerate(vals))
    last_x, last_y = pts.split(" ")[-1].split(",")
    return (f'<svg class="ck-spark" viewBox="0 0 {width} {height}" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" '
            f'vector-effect="non-scaling-stroke"/><circle cx="{last_x}" cy="{last_y}" r="3" fill="{color}"/></svg>')


def _signed(value, digits=0, unit=""):
    if value is None:
        return '<span class="ck-flat">—</span>'
    cls = "ck-up" if value > 0 else "ck-down" if value < 0 else "ck-flat"
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return f'<span class="{cls}">{sign}{abs(value):,.{digits}f}{unit}</span>'


def _metric(label, value_html, note_html=""):
    return (f'<div class="ck-m"><span>{html.escape(label)}</span><b>{value_html}</b>'
            f'{f"<small>{note_html}</small>" if note_html else ""}</div>')


def _range_note(series):
    if len(series) < 2:
        return "資料累積中"
    return f"{_md(series[0][0])}–{_md(series[-1][0])}"


def render_margin(series):
    if not series:
        return '<p class="ck-empty">融資融券資料整理中，稍後重新整理就會出現。</p>'
    d, (fin, fin_chg, short, short_chg) = series[-1]
    ratio = short / fin * 100 if fin else None
    fin_5 = sum(v[1] for _, v in series[-5:])
    short_5 = sum(v[3] for _, v in series[-5:])
    return (
        f'<div class="ck-ms">'
        f'{_metric("融資餘額", f"{fin:,} 張", "當日 " + _signed(fin_chg) + "・近5日 " + _signed(fin_5))}'
        f'{_metric("融券餘額", f"{short:,} 張", "當日 " + _signed(short_chg) + "・近5日 " + _signed(short_5))}'
        f'{_metric("券資比", f"{ratio:.2f}%" if ratio is not None else "—", "融券 ÷ 融資")}'
        f'</div>'
        f'<div class="ck-chart"><div class="ck-legend"><i class="a"></i>融資餘額<i class="b"></i>融券餘額'
        f'<em>{_range_note(series)}</em></div>'
        f'{sparkline([v[0] for _, v in series])}{sparkline([v[2] for _, v in series], color="var(--st-down,#0B8F55)")}</div>'
        f'<p class="ck-src">{_md(d)} 證交所／櫃買中心信用交易統計，單位：張。</p>')


def render_qfii(series):
    if not series:
        return '<p class="ck-empty">外資持股資料整理中，稍後重新整理就會出現。</p>'
    d, pct = series[-1]
    first = series[0][1]
    week = series[-6][1] if len(series) >= 6 else first
    return (
        f'<div class="ck-ms">'
        f'{_metric("外資持股比率", f"{pct:.2f}%")}'
        f'{_metric("近 5 日變化", _signed(pct - week, 2, " 百分點"))}'
        f'{_metric(f"近 {len(series)} 日變化", _signed(pct - first, 2, " 百分點"))}'
        f'</div><div class="ck-chart"><div class="ck-legend"><i class="a"></i>外資持股比率'
        f'<em>{_range_note(series)}</em></div>{sparkline([v for _, v in series])}</div>'
        f'<p class="ck-src">{_md(d)} 證交所／櫃買中心外資及陸資持股統計。</p>')


def render_tdcc(series):
    if not series:
        return '<p class="ck-empty">集保股權分散表整理中（每週五更新），稍後重新整理就會出現。</p>'
    d, (pct, holders, total) = series[-1]
    prev = series[-2][1][0] if len(series) >= 2 else None
    chart = (f'<div class="ck-chart"><div class="ck-legend"><i class="a"></i>千張大戶持股比例'
             f'<em>{_range_note(series)}・{len(series)} 週</em></div>{sparkline([v[0] for _, v in series])}</div>'
             if len(series) >= 2 else
             '<p class="ck-empty">走勢從本週開始每週累積一點，下週起就能看到變化。</p>')
    return (
        f'<div class="ck-ms">'
        f'{_metric("千張大戶持股", f"{pct:.2f}%", "較上週 " + _signed(pct - prev, 2, " 百分點") if prev is not None else "")}'
        f'{_metric("千張大戶人數", f"{holders:,} 人")}'
        f'{_metric("總股東人數", f"{total:,} 人")}'
        f'</div>{chart}'
        f'<p class="ck-src">{_md(d)} 集保結算所股權分散表；千張大戶＝持有 1,000 張以上。</p>')


CHIPS_CSS = """
.ck-tabs{position:relative}
.ck-tabs>input{position:absolute;opacity:0;pointer-events:none}
.ck-tabbar{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;padding:4px;margin:0 0 12px;border-radius:12px;background:var(--st-soft,#eef3f0)}
.ck-tabbar label{padding:8px 0;border-radius:9px;text-align:center;font-size:13.5px;font-weight:800;color:var(--st-ink-soft,#5d6b60);cursor:pointer}
.ck-panel{display:none}
#ck-t1:checked~.ck-tabbar label[for=ck-t1],#ck-t2:checked~.ck-tabbar label[for=ck-t2],#ck-t3:checked~.ck-tabbar label[for=ck-t3],#ck-t4:checked~.ck-tabbar label[for=ck-t4]{background:var(--st-surface,#fff);color:var(--st-ink,#26382f);box-shadow:0 2px 8px rgba(20,40,30,.08)}
#ck-t1:checked~.ck-p1,#ck-t2:checked~.ck-p2,#ck-t3:checked~.ck-p3,#ck-t4:checked~.ck-p4{display:block}
.ck-ms{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.ck-m{min-width:0;padding:10px;border-radius:12px;background:var(--st-soft,#f7f7f1)}
.ck-m>span{display:block;font-size:11px;font-weight:800;color:var(--st-ink-faint,#778278)}
.ck-m b{display:block;margin-top:4px;font-size:15px;font-weight:900;font-variant-numeric:tabular-nums;color:var(--st-ink,#26382f)}
.ck-m small{display:block;margin-top:3px;font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#778278);line-height:1.45}
.ck-chart{margin-top:10px;padding:10px;border-radius:12px;background:var(--st-soft,#f7f7f1)}
.ck-legend{display:flex;align-items:center;gap:6px;font-size:11px;font-weight:800;color:var(--st-ink-soft,#5d6b60)}
.ck-legend i{display:inline-block;width:10px;height:3px;border-radius:2px;background:var(--st-accent,#2b648a)}
.ck-legend i.b{margin-left:8px;background:var(--st-down,#0B8F55)}
.ck-legend em{margin-left:auto;font-style:normal;color:var(--st-ink-faint,#94a3ae)}
.ck-spark{display:block;width:100%;height:54px;margin-top:6px}
.ck-up{color:var(--st-up,#D93025)}.ck-down{color:var(--st-down,#0B8F55)}.ck-flat{color:var(--st-ink-faint,#94a3ae)}
.ck-empty{margin:4px 0;color:var(--st-ink-faint,#778278);font-size:12.5px;line-height:1.6}
.ck-src{margin:8px 0 0;color:var(--st-ink-faint,#94a3ae);font-size:10.5px}
@media(max-width:420px){.ck-ms{grid-template-columns:1fr 1fr}.ck-ms .ck-m:first-child{grid-column:1/-1}}
"""


def render_tabs(institutional_html, code):
    lazy = lambda part: (f'<div data-lazy-src="/web/api/stock-chips?code={html.escape(code)}&part={part}">'
                         '<p class="ck-empty">讀取中…</p></div>')
    return (
        f'<style>{CHIPS_CSS}</style><div class="ck-tabs">'
        '<input type="radio" name="ck-tab" id="ck-t1" checked><input type="radio" name="ck-tab" id="ck-t2">'
        '<input type="radio" name="ck-tab" id="ck-t3">'
        '<div class="ck-tabbar" role="tablist"><label for="ck-t1" data-no-haptic>三大法人</label><label for="ck-t2" data-no-haptic>融資融券</label>'
        '<label for="ck-t3" data-no-haptic>大戶</label></div>'
        f'<div class="ck-panel ck-p1">{institutional_html}</div>'
        f'<div class="ck-panel ck-p2">{lazy("margin")}</div>'
        f'<div class="ck-panel ck-p3">{lazy("tdcc")}</div></div>')
