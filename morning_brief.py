"""App 首頁「早報」懸浮氣球：開盤前（開盤日 05:00–13:30）顯示，點開是半屏面板。

只放大盤層級的公開資料（昨夜美股、風險指標、外資台指期、匯率），不含任何個股、
持股或買賣建議。「開盤偏多／偏空」由固定公式算出，公式寫在面板最下方。
"""
from html import escape

# 開盤氣氛公式：這四個標的的昨夜漲跌幅，用固定權重加權（缺哪個就把權重重新分配）。
MOOD_WEIGHTS = (("^SOX", 0.40), ("^IXIC", 0.25), ("^GSPC", 0.15), ("TSM", 0.20))
FORMULA_NOTE = ("氣氛指針＝費城半導體 40%、那斯達克 25%、S&P 500 15%、台積電 ADR 20% "
                "的昨夜漲跌幅加權；≥ +1% 偏多、+0.3%～+1% 小幅偏多、±0.3% 內震盪，反向同理。"
                "這只是照昨夜數字算的氣氛，不是預測，也不是買賣建議。")


def mood(pcts):
    """pcts: {代號: 漲跌幅%或 None}。回傳 (加權漲跌幅, 標題, 指針 6~94)；資料全缺回 None。"""
    got = [(w, pcts.get(sym)) for sym, w in MOOD_WEIGHTS if pcts.get(sym) is not None]
    total = sum(w for w, _ in got)
    if not got or total <= 0:
        return None
    score = sum(w * p for w, p in got) / total
    if score >= 1.0:
        title = "偏多"
    elif score >= 0.3:
        title = "小幅偏多"
    elif score > -0.3:
        title = "震盪"
    elif score > -1.0:
        title = "小幅偏空"
    else:
        title = "偏空"
    pointer = max(6.0, min(94.0, 50.0 + 15.0 * score))
    return score, title, pointer


def _cls(value):
    if value is None or abs(value) < 0.005:
        return ""
    return "mb-up" if value > 0 else "mb-dn"


def _pct(value):
    return "—" if value is None else f"{value:+.2f}%"


def _num(value, digits=2, suffix=""):
    return "—" if value is None else f"{value:,.{digits}f}{suffix}"


def _box(label, value_html, cls="", sub=""):
    sub_html = f"<em>{escape(sub)}</em>" if sub else ""
    return (f'<div class="mb-bx"><small>{escape(label)}</small>'
            f'<b class="{cls}">{value_html}</b>{sub_html}</div>')


def render_sheet(data):
    """data: {'quotes': {symbol: {'label','close','pct'}}, 'us_date', 'futures', 'fx', 'today'}"""
    q = data.get("quotes") or {}
    pct = {s: (v or {}).get("pct") for s, v in q.items()}
    result = mood(pct)
    if result is None:
        return ""
    score, title, pointer = result
    ups = [pct.get(s) for s in ("^DJI", "^IXIC", "^GSPC", "^SOX") if pct.get(s) is not None]
    if ups:
        n_up = sum(1 for p in ups if p > 0)
        if n_up == len(ups):
            sub = "昨夜美股四大指數全收紅"
        elif n_up == 0:
            sub = "昨夜美股四大指數全收黑"
        else:
            sub = f"昨夜美股四大指數 {n_up} 個收紅、{len(ups) - n_up} 個收黑"
    else:
        sub = "昨夜美股資料暫缺"
    date_text = escape(str(data.get("today") or ""))
    us_date = data.get("us_date")
    us_label = f"昨夜美股{f'（{escape(us_date)} 收盤）' if us_date else ''}"

    def tile(label, sym):
        p = pct.get(sym)
        return f'<div class="mb-tile"><small>{escape(label)}</small><b>{_pct(p)}</b></div>'

    def idx(sym, label=None):
        v = q.get(sym) or {}
        return _box(label or v.get("label") or sym, _pct(v.get("pct")), _cls(v.get("pct")),
                    _num(v.get("close")) if v.get("close") is not None else "")

    risk = []
    vix = q.get("^VIX") or {}
    risk.append(_box("VIX 恐慌指數", _num(vix.get("close")), _cls(vix.get("pct")), _pct(vix.get("pct"))))
    tnx = q.get("^TNX") or {}
    risk.append(_box("美國 10 年債", _num(tnx.get("close"), 3, "%"), _cls(tnx.get("pct")), _pct(tnx.get("pct"))))
    dxy = q.get("DX-Y.NYB") or {}
    risk.append(_box("美元指數", _num(dxy.get("close")), _cls(dxy.get("pct")), _pct(dxy.get("pct"))))
    oil = q.get("BZ=F") or {}
    risk.append(_box("布蘭特原油", _num(oil.get("close")), _cls(oil.get("pct")), _pct(oil.get("pct"))))

    tw = []
    fut = data.get("futures") or {}
    if fut.get("net") is not None:
        net = fut["net"]
        chg = fut.get("change")
        sub_f = f"{fut.get('day', '')}｜較前一日 {chg:+,} 口" if chg is not None else str(fut.get("day", ""))
        tw.append(_box("外資台指期淨部位", f"{net:+,} 口", "mb-up" if net > 0 else ("mb-dn" if net < 0 else ""), sub_f))
    fx = data.get("fx") or {}
    if fx.get("rate") is not None:
        tw.append(_box("美元／台幣", f"{fx['rate']:.3f}", "", _pct(fx.get("pct"))))
    tw_html = (f'<div class="mb-sec">台股相關</div><div class="mb-g">{"".join(tw)}</div>' if tw else "")

    return (
        f'<div class="mb-hero"><div class="mb-d">{date_text}・盤前</div>'
        f'<div class="mb-t">今天開盤{escape(title)}</div><div class="mb-s">{escape(sub)}</div>'
        f'<div class="mb-meter"><i style="left:{pointer:.0f}%"></i></div>'
        '<div class="mb-ml"><span>偏空</span><span>中性</span><span>偏多</span></div>'
        f'<div class="mb-tiles">{tile("費半", "^SOX")}{tile("台積電 ADR", "TSM")}{tile("那斯達克", "^IXIC")}</div></div>'
        f'<div class="mb-sec">{us_label}</div><div class="mb-g">'
        f'{idx("^DJI")}{idx("^IXIC")}{idx("^GSPC")}{idx("^SOX")}</div>'
        f'<div class="mb-sec">風險與商品</div><div class="mb-g">{"".join(risk)}</div>'
        f'{tw_html}<p class="mb-note">{escape(FORMULA_NOTE)}</p>')


MB_CSS = """
#hv2 .mb-fab>input{position:absolute!important;left:0!important;top:0!important;width:1px!important;height:1px!important;min-width:0!important;margin:0!important;padding:0!important;border:0!important;opacity:0;pointer-events:none;-webkit-appearance:none;appearance:none}
#hv2 .mb-bubble{position:fixed;left:16px;bottom:calc(env(safe-area-inset-bottom,0px) + 96px);z-index:900;display:flex;align-items:center;gap:6px;height:48px;padding:0 16px 0 12px;border-radius:24px;background:linear-gradient(135deg,#16466b,#0b2540);color:#fff;font-size:14px;font-weight:900;box-shadow:0 8px 24px rgba(14,34,53,.32);cursor:pointer;-webkit-tap-highlight-color:transparent}
#hv2 .mb-bubble svg{width:22px;height:22px;fill:none;stroke:#fff;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#hv2 .mb-bubble i{position:absolute;top:6px;right:8px;width:9px;height:9px;border-radius:50%;background:#ff6a6a;border:2px solid #0b2540}
#hv2 .mb-fab.seen .mb-bubble i{display:none}
#hv2 .mb-fab.bounce .mb-bubble{animation:mb-bounce 1.1s ease .6s both}
@keyframes mb-bounce{0%{transform:translateY(30px) scale(.6);opacity:0}45%{transform:translateY(-8px) scale(1.04);opacity:1}65%{transform:translateY(0) scale(.98)}80%{transform:translateY(-3px)}100%{transform:none}}
#hv2 .mb-scrim{position:fixed;inset:0;z-index:1000;background:rgba(10,20,30,.38);opacity:0;pointer-events:none;transition:opacity .25s}
#hv2 .mb-sheet{position:fixed;left:0;right:0;bottom:0;z-index:1001;max-height:82vh;display:flex;flex-direction:column;padding:8px 14px calc(env(safe-area-inset-bottom,0px) + 16px);border-radius:22px 22px 0 0;background:var(--st-surface,#fff);box-shadow:0 -10px 30px rgba(10,20,30,.18);transform:translateY(105%);transition:transform .32s cubic-bezier(.2,.8,.25,1)}
#hv2 #mb-open:checked~.mb-scrim{opacity:1;pointer-events:auto}
#hv2 #mb-open:checked~.mb-sheet{transform:none}
#hv2 #mb-open:checked~.mb-bubble{opacity:0;pointer-events:none}
#hv2 .mb-grab{width:38px;height:5px;border-radius:3px;background:var(--st-sep,#d6dde4);margin:0 auto 8px}
#hv2 .mb-sheet-h{display:flex;align-items:center;justify-content:space-between;margin:0 0 10px}
#hv2 .mb-sheet-h b{font-size:16px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mb-sheet-h label{width:32px;height:32px;border-radius:50%;display:grid;place-items:center;background:var(--st-soft,#f1f5f8);color:var(--st-ink-soft,#4d6074);font-size:15px;cursor:pointer}
#hv2 .mb-body{overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch}
#hv2 .mb-hero{position:relative;padding:18px 16px 18px;border-radius:20px;color:#fff;overflow:hidden;background:radial-gradient(circle at 85% 20%,#ff9a8b 0,#ff6a6a 28%,transparent 55%),linear-gradient(160deg,#16466b,#0b2540)}
#hv2 .mb-d{font-size:12px;opacity:.78}
#hv2 .mb-t{font-size:30px;font-weight:900;letter-spacing:1px;margin:6px 0 2px;line-height:1.2}
#hv2 .mb-s{font-size:13px;opacity:.92}
#hv2 .mb-meter{margin-top:16px;height:10px;border-radius:6px;background:linear-gradient(90deg,#0F9D63,#ddd 50%,#E5383B);position:relative}
#hv2 .mb-meter i{position:absolute;top:-5px;width:20px;height:20px;margin-left:-10px;border-radius:50%;background:#fff;border:4px solid #0b2540;box-shadow:0 0 0 3px rgba(255,255,255,.4)}
#hv2 .mb-ml{display:flex;justify-content:space-between;font-size:11px;opacity:.8;margin-top:8px}
#hv2 .mb-tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:14px}
#hv2 .mb-tile{background:rgba(255,255,255,.14);border-radius:14px;padding:8px 10px}
#hv2 .mb-tile small{display:block;font-size:11px;opacity:.85}
#hv2 .mb-tile b{font-size:16px;font-weight:800}
#hv2 .mb-sec{font-size:12px;font-weight:700;color:var(--st-ink-faint,#8b9bab);margin:16px 2px 8px;display:flex;align-items:center;gap:6px}
#hv2 .mb-sec:before{content:"";width:4px;height:12px;border-radius:2px;background:#1c5a86}
#hv2 .mb-g{display:grid;grid-template-columns:1fr 1fr;gap:8px}
#hv2 .mb-bx{background:var(--st-soft,#f6f8fb);border-radius:14px;padding:10px 12px;min-width:0}
#hv2 .mb-bx small{display:block;font-size:11.5px;color:var(--st-ink-soft,#6b7c8e)}
#hv2 .mb-bx b{display:block;font-size:19px;font-weight:800;color:var(--st-ink,#1d2939)}
#hv2 .mb-bx em{display:block;font-style:normal;font-size:11px;color:var(--st-ink-faint,#8b9bab);margin-top:2px}
#hv2 .mb-up{color:var(--st-up,#e5383b)!important}#hv2 .mb-dn{color:var(--st-down,#0b8f55)!important}
#hv2 .mb-note{font-size:11px;line-height:1.6;color:var(--st-ink-faint,#8b9bab);margin:14px 2px 4px}
#hv2 .mb-empty{padding:24px 8px;text-align:center;color:var(--st-ink-faint,#8b9bab);font-size:13px}
@media(min-width:700px){#hv2 .mb-sheet{left:50%;right:auto;width:520px;margin-left:-260px}}
@media(prefers-reduced-motion:reduce){#hv2 .mb-fab.bounce .mb-bubble{animation:none}#hv2 .mb-sheet{transition:none}}
"""


def placeholder(body=None):
    """body 有值＝伺服器已備好內容，直接嵌入；沒有就由 morning-brief.js 補抓。"""
    inner = body or '<p class="mb-empty">早報整理中…</p>'
    ready = ' data-mb-loaded="1"' if body else ""
    return (f'<style>{MB_CSS}</style><div class="mb-fab" data-mb-fab>'
            '<input type="checkbox" id="mb-open" aria-label="打開早報">'
            '<label for="mb-open" class="mb-bubble" data-no-haptic><svg viewBox="0 0 24 24" aria-hidden="true">'
            '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4"/></svg>早報<i aria-hidden="true"></i></label>'
            '<label for="mb-open" class="mb-scrim" aria-hidden="true"></label>'
            '<div class="mb-sheet" role="dialog" aria-label="盤前早報"><div class="mb-grab" data-mb-grab></div>'
            '<div class="mb-sheet-h" data-mb-grab><b>盤前早報</b>'
            '<label for="mb-open" aria-label="關閉" data-no-haptic>✕</label></div>'
            f'<div class="mb-body" data-mb-body{ready}>{inner}</div></div></div>')
