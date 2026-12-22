"""個股分析「基本面與估值」卡：每季 EPS 與毛利率、營業利益率、淨利率走勢。

來源：公開資訊觀測站「綜合損益表（彙總報表）」ajax_t163sb04，上市 sii、上櫃 otc 各一份，
一份含整個市場。報表數字是「年初至該季累計」，單季 = 本季累計 − 上季累計（Q1 直接用）。
金融保險業沒有營業收入／毛利欄位，只顯示 EPS。

每季資料公布後就不會再變，存成共享快照 fin_is:{民國年}Q{季}:{市場}；
最新一季每 12 小時重抓一次（晚交的公司會補上）。缺的季由背景執行緒慢慢補。
"""
from __future__ import annotations

import html
import re
import threading
import time
from datetime import date

_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
URL = "https://mopsov.twse.com.tw/mops/web/ajax_t163sb04"
MARKETS = ("sii", "otc")
QUARTERS_SHOWN = 8
REQUEST_GAP = 3.0
LATEST_REFRESH = 12 * 3600
# 各季法定公告期限（Q1 5/15、Q2 8/14、Q3 11/14、年報 3/31）；期限前先不找該季。
_DEADLINES = {1: (5, 15), 2: (8, 14), 3: (11, 14)}

COL_REV = ("營業收入",)
COL_GROSS = ("營業毛利（毛損）淨額", "營業毛利（毛損）")
COL_OP = ("營業利益（損失）", "營業利益")
COL_NET = ("淨利（淨損）歸屬於母公司業主", "淨利（損）歸屬於母公司業主", "本期淨利（淨損）", "本期稅後淨利（淨損）")
COL_EPS = ("基本每股盈餘（元）",)


def _num(text):
    t = re.sub(r"<[^>]+>", "", str(text)).replace(",", "").replace("&nbsp;", "").strip()
    if t in ("", "--", "-"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _pick(fields, names):
    for n in names:
        if n in fields:
            return fields.index(n)
    return None


def parse_report(page):
    """{code: [營收, 毛利, 營業利益, 淨利, EPS]}（千元、元；缺欄為 None），累計值。"""
    out = {}
    for table in re.findall(r"<table class=.hasBorder.*?</table>", page, re.S):
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)
        if not rows:
            continue
        fields = [re.sub(r"\s+|<[^>]+>", "", h) for h in re.findall(r"<th[^>]*>(.*?)</th>", rows[0], re.S)]
        if not fields or "公司代號" not in fields[0].replace(" ", "").replace("\n", "") and "代號" not in fields[0]:
            continue
        idx = [_pick(fields, COL_REV), _pick(fields, COL_GROSS), _pick(fields, COL_OP),
               _pick(fields, COL_NET), _pick(fields, COL_EPS)]
        if idx[4] is None:
            continue
        for row in rows[1:]:
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            if len(cells) < len(fields):
                continue
            code = re.sub(r"<[^>]+>", "", cells[0]).strip()
            if not code:
                continue
            out[code] = [(_num(cells[i]) if i is not None else None) for i in idx]
    return out


def periods_back(today: date, count=QUARTERS_SHOWN + 1):
    """由新到舊列出已過公告期限的季：[(民國年, 季)]。"""
    roc = today.year - 1911
    latest = None
    for season in (3, 2, 1):
        m, d = _DEADLINES[season]
        if (today.month, today.day) > (m, d):
            latest = (roc, season)
            break
    if latest is None:
        latest = (roc - 1, 4) if (today.month, today.day) > (3, 31) else (roc - 1, 3)
    out, (y, s) = [], latest
    while len(out) < count:
        out.append((y, s))
        y, s = (y, s - 1) if s > 1 else (y - 1, 4)
    return out


def single_quarters(cumulative):
    """cumulative: {(年, 季): [營收, 毛利, 營益, 淨利, EPS]} → 由舊到新的單季 [(年,季, 值)]。"""
    out = []
    for (y, s) in sorted(cumulative):
        cur = cumulative[(y, s)]
        if s == 1:
            single = list(cur)
        else:
            prev = cumulative.get((y, s - 1))
            if prev is None:
                continue
            single = [(c - p) if c is not None and p is not None else None for c, p in zip(cur, prev)]
        out.append((y, s, single))
    return out


def margins(single):
    rev, gross, op, net, eps = single
    def pct(x):
        return (x / rev * 100) if rev and x is not None and rev > 0 else None
    return {"eps": eps, "gross": pct(gross), "op": pct(op), "net": pct(net)}


class FinancialStore:
    def __init__(self, http, load_many, save, today_fn):
        self.http, self._load_many, self._save, self.today = http, load_many, save, today_fn
        self.mem: dict[str, dict] = {}
        self.absent: dict[str, float] = {}
        self.fetched_at: dict[str, float] = {}
        self.lock = threading.Lock()
        self.worker = None

    @staticmethod
    def key(y, s, market):
        return f"fin_is:{y}Q{s}:{market}"

    def _hydrate(self, keys):
        # 休市日、還沒公布的期別永遠查不到：兩分鐘內不重問，否則每檔都多一趟資料庫來回
        now = time.monotonic()
        missing = [k for k in keys if k not in self.mem and now - self.absent.get(k, -1e9) > 120]
        if not missing:
            return
        try:
            found = self._load_many(missing) or {}
        except Exception:
            return
        self.absent.update((k, now) for k in missing if not found.get(k))
        for k, v in found.items():
            if isinstance(v, dict) and v:
                self.mem[k] = v

    def quarters(self, code):
        periods = periods_back(self.today())
        keys = [self.key(y, s, m) for y, s in periods for m in MARKETS]
        self._hydrate(keys)
        cumulative = {}
        for y, s in periods:
            for m in MARKETS:
                row = (self.mem.get(self.key(y, s, m)) or {}).get(code)
                if row:
                    cumulative[(y, s)] = row
                    break
        self._ensure_worker(periods)
        return single_quarters(cumulative)[-QUARTERS_SHOWN:]

    def _ensure_worker(self, periods):
        with self.lock:
            if self.worker and self.worker.is_alive():
                return
            self.worker = threading.Thread(target=self._backfill, args=(periods,), name="fin-backfill", daemon=True)
            self.worker.start()

    def _backfill(self, periods):
        latest = periods[0]
        for y, s in periods:
            for m in MARKETS:
                k = self.key(y, s, m)
                stale = (y, s) == latest and time.time() - self.fetched_at.get(k, 0) > LATEST_REFRESH
                if k in self.mem and not stale:
                    continue
                if time.time() - self.fetched_at.get(k, 0) < 1800:
                    continue
                self.fetched_at[k] = time.time()
                try:
                    r = self.http.post(URL, data={"encodeURIComponent": "1", "step": "1", "firstin": "1", "off": "1",
                                                  "isQuery": "Y", "TYPEK": m, "year": str(y), "season": f"{s:02d}"},
                                       headers=_HEADERS, timeout=30)
                    r.raise_for_status()
                    rows = parse_report(r.content.decode("utf-8", errors="ignore"))
                except Exception as exc:
                    print("⚠️ 季報 %sQ%s %s 抓取失敗：%s" % (y, s, m, type(exc).__name__), flush=True)
                    rows = {}
                if rows:
                    self.mem[k] = rows
                    try:
                        self._save(k, rows, self.today())
                    except Exception:
                        pass
                time.sleep(REQUEST_GAP)


# ───────────── 畫面 ─────────────

def _line(points, color, lo, hi, w, h):
    pts = [(i, v) for i, v in enumerate(points) if v is not None]
    if len(pts) < 2:
        return ""
    step = w / max(1, len(points))
    span = (hi - lo) or 1
    coords = " ".join(f"{(i + .5) * step:.1f},{h - 6 - (v - lo) / span * (h - 12):.1f}" for i, v in pts)
    return (f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-linejoin="round" vector-effect="non-scaling-stroke"/>')


def render(quarters):
    if not quarters:
        return ('<p class="qf-empty">季報資料整理中（第一次要從公開資訊觀測站補近兩年），稍後重新整理就會出現。</p>')
    rows = [(y, s, margins(v)) for y, s, v in quarters]
    labels = [f"{(y + 1911) % 100:02d}Q{s}" for y, s, _ in rows]
    eps = [m["eps"] for _, _, m in rows]
    has_margin = any(m["gross"] is not None or m["op"] is not None for _, _, m in rows)
    # EPS 長條
    w, h = 300, 90
    valid = [e for e in eps if e is not None]
    top = max([abs(e) for e in valid] + [0.01])
    bw = w / len(rows)
    bars = []
    zero = h / 2 if any(e < 0 for e in valid) else h - 14
    scale = (zero - 8) / top
    for i, e in enumerate(eps):
        if e is None:
            continue
        bh = abs(e) * scale
        y = zero - bh if e >= 0 else zero
        color = "var(--st-up,#D93025)" if e >= 0 else "var(--st-down,#0B8F55)"
        bars.append(f'<rect x="{i * bw + bw * .2:.1f}" y="{y:.1f}" width="{bw * .6:.1f}" height="{max(bh, 1):.1f}" rx="2" fill="{color}" opacity=".85"/>')
    eps_svg = (f'<svg class="qf-svg" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">'
               f'<line x1="0" x2="{w}" y1="{zero:.1f}" y2="{zero:.1f}" stroke="currentColor" stroke-opacity=".15"/>{"".join(bars)}</svg>')
    axis = "".join(f"<span>{html.escape(l)}</span>" for l in labels)
    eps_axis = "".join(f"<span><b>{e:.2f}</b>{html.escape(l)}</span>" if e is not None else f"<span>{html.escape(l)}</span>"
                       for e, l in zip(eps, labels))
    latest = rows[-1][2]
    ttm = sum(valid[-4:]) if len(valid) >= 4 else None

    def pct(v):
        return f"{v:.1f}%" if v is not None else "—"

    metrics = (f'<div class="qf-ms"><div><span>最新單季 EPS</span><b>{latest["eps"]:.2f} 元</b><small>{labels[-1]}</small></div>'
               if latest["eps"] is not None else '<div class="qf-ms">')
    metrics += (f'<div><span>近四季 EPS</span><b>{ttm:.2f} 元</b></div>' if ttm is not None else "")
    if has_margin:
        metrics += (f'<div><span>毛利率</span><b>{pct(latest["gross"])}</b></div>'
                    f'<div><span>營業利益率</span><b>{pct(latest["op"])}</b></div>'
                    f'<div><span>淨利率</span><b>{pct(latest["net"])}</b></div>')
    metrics += "</div>"
    margin_html = ""
    if has_margin:
        series = {k: [m[k] for _, _, m in rows] for k in ("gross", "op", "net")}
        vals = [v for s in series.values() for v in s if v is not None]
        lo, hi = min(vals) - 3, max(vals) + 3
        lines = (_line(series["gross"], "var(--st-accent,#2b648a)", lo, hi, w, 80)
                 + _line(series["op"], "#c08a2b", lo, hi, w, 80)
                 + _line(series["net"], "#7a5aa6", lo, hi, w, 80))
        margin_html = (
            '<div class="qf-chart"><div class="qf-legend"><i style="background:var(--st-accent,#2b648a)"></i>毛利率'
            '<i style="background:#c08a2b"></i>營業利益率<i style="background:#7a5aa6"></i>淨利率</div>'
            f'<svg class="qf-svg" viewBox="0 0 {w} 80" preserveAspectRatio="none" aria-hidden="true">{lines}</svg>'
            f'<div class="qf-axis">{axis}</div></div>')
    return (f'{metrics}<div class="qf-chart"><div class="qf-legend"><i style="background:var(--st-up,#D93025)"></i>每季 EPS（元）</div>'
            f'{eps_svg}<div class="qf-axis">{eps_axis}</div></div>{margin_html}'
            '<p class="qf-src">公開資訊觀測站綜合損益表；單季由累計數相減。金融業只有 EPS。</p>')


QF_CSS = """
.qf-wrap{margin-top:14px;padding-top:12px;border-top:1px solid var(--st-sep,#ebebe3)}
.qf-wrap h3{margin:0 0 10px;font-size:14px;font-weight:900;color:var(--st-ink,#26382f)}
.qf-ms{display:grid;grid-template-columns:repeat(auto-fit,minmax(92px,1fr));gap:8px}
.qf-ms>div{padding:9px 10px;border-radius:12px;background:var(--st-soft,#f7f7f1)}
.qf-ms span{display:block;font-size:11px;font-weight:800;color:var(--st-ink-faint,#778278)}
.qf-ms b{display:block;margin-top:3px;font-size:15px;font-weight:900;font-variant-numeric:tabular-nums;color:var(--st-ink,#26382f)}
.qf-ms small{font-size:10.5px;color:var(--st-ink-faint,#94a3ae);font-weight:700}
.qf-chart{margin-top:10px;padding:10px;border-radius:12px;background:var(--st-soft,#f7f7f1)}
.qf-legend{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;font-size:11px;font-weight:800;color:var(--st-ink-soft,#5d6b60)}
.qf-legend i{display:inline-block;width:10px;height:3px;margin-right:-6px;border-radius:2px}
.qf-svg{display:block;width:100%;height:80px;margin-top:6px;color:var(--st-ink,#26382f)}
.qf-axis{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;text-align:center;margin-top:4px;font-size:9.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae);font-variant-numeric:tabular-nums}
.qf-axis b{display:block;font-size:10px;color:var(--st-ink-soft,#5d6b60)}
.qf-empty{margin:4px 0;color:var(--st-ink-faint,#778278);font-size:12.5px;line-height:1.6}
.qf-src{margin:8px 0 0;color:var(--st-ink-faint,#94a3ae);font-size:10.5px}
"""


def section(code):
    return (f'<style>{QF_CSS}</style><div class="qf-wrap"><h3>季報 EPS 與三率</h3>'
            f'<div data-lazy-src="/web/api/stock-quarterly?code={html.escape(code)}"><p class="qf-empty">讀取中…</p></div></div>')
