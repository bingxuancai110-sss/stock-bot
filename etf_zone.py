"""ETF 專區的畫面：一檔一列、點開才看細節。

只負責把已算好的排名和商品資料排成畫面，不抓資料、不改分數。
"""
import html
import math

VISIBLE_ROWS = 10

PERIODS = (("short", "近 2 個月"), ("long", "近 1 年"))
SORTS = (
    ("score", "綜合分數", "score"),
    ("return", "報酬", "return_pct"),
    ("excess", "贏大盤", "excess_pct"),
    ("yield", "殖利率", "distribution_annualized_yield_pct"),
)

CSS = """<style>
.ez{--l:var(--sb-app-line,#E3E9EF);--m:var(--sb-app-muted,#66788A);--i:var(--sb-app-ink,#10243E);--s:var(--sb-app-surface,#fff);color:var(--i)}
.ez *{box-sizing:border-box}
.ez .ez-tabs{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:3px;padding:3px;border-radius:12px;background:var(--sb-app-primary-soft,#E4EAF0);margin:2px 0 12px}
.ez .ez-tabs a{padding:9px 2px;border-radius:9px;text-align:center;text-decoration:none;font-size:13px;font-weight:700;color:var(--m)!important}
.ez .ez-tabs a.on{background:var(--s);color:var(--i)!important;box-shadow:0 1px 4px rgba(16,36,62,.14)}
.ez .ez-bar{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:0 0 9px}
.ez .ez-chip{padding:7px 11px;border:1px solid var(--l);border-radius:99px;background:var(--s);font-size:12px;font-weight:700;text-decoration:none;color:var(--m)!important;white-space:nowrap}
.ez .ez-chip.on{border-color:var(--i);color:var(--i)!important}
.ez .ez-line{margin:0 2px 9px;font-size:12px;line-height:1.6;color:var(--m)}
.ez .ez-card{background:var(--s);border:1px solid var(--l);border-radius:14px;overflow:hidden}
.ez .ez-r,.ez .ez-h{display:grid;grid-template-columns:20px minmax(0,1fr) 54px 56px 46px;gap:7px;align-items:center;padding:11px 12px}
.ez .ez-h{padding:9px 30px 9px 12px;font-size:11px;color:var(--m);border-bottom:1px solid var(--l)}
.ez .ez-h span:nth-child(n+3),.ez .ez-r>span:nth-child(n+3){text-align:right}
.ez details.ez-d{border-top:1px solid var(--l)}
.ez .ez-h+details.ez-d,.ez .ez-rest>details.ez-d:first-of-type{border-top:0}
.ez .ez-d>summary{list-style:none;cursor:pointer}
.ez .ez-d>summary::-webkit-details-marker,.ez .ez-rest>summary::-webkit-details-marker{display:none}
.ez .ez-n{font-size:12px;font-weight:700;color:var(--m);font-variant-numeric:tabular-nums}
.ez .ez-r b{display:block;font-size:14px;line-height:1.35;font-variant-numeric:tabular-nums}
.ez .ez-name b{font-size:13.5px;overflow-wrap:anywhere}
.ez .plain :is(.ez-r,.ez-h){grid-template-columns:minmax(0,1fr) 80px}
.ez .plain :is(.ez-r,.ez-h)>span:is(:nth-child(4),:nth-child(5)),.ez .plain :is(.ez-r,.ez-h)>span:first-child{display:none}
.ez .ez-r small{display:block;margin-top:1px;font-size:11px;color:var(--m);font-variant-numeric:tabular-nums}
.ez .ez-r .up{color:var(--up)!important}.ez .ez-r .down{color:var(--down)!important}
.ez .ez-b{padding:2px 12px 13px}
.ez .ez-g{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px 8px;padding:11px;border-radius:10px;background:var(--sb-app-canvas,#F2F5F8)}
.ez .ez-g span{min-width:0;font-size:11px;line-height:1.4;color:var(--m)}
.ez .ez-g b{display:block;font-size:13px;color:var(--i);overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.ez .ez-p{margin:9px 1px 0;font-size:12px;line-height:1.65;color:var(--m)}
.ez .ez-go{display:block;margin-top:10px;padding:10px;border:1px solid var(--l);border-radius:10px;text-align:center;text-decoration:none;font-size:13px;font-weight:700;color:var(--i)!important}
.ez .ez-rest{border-top:1px solid var(--l)}
.ez .ez-rest>summary{list-style:none;cursor:pointer;padding:13px;text-align:center;font-size:13px;font-weight:700;color:var(--i)}
.ez .ez-rest[open]>summary{border-bottom:1px solid var(--l)}
.ez .ez-how{margin-top:12px;padding:0 2px;font-size:12px;line-height:1.75;color:var(--m)}
.ez .ez-how>summary{cursor:pointer;padding:8px 0;font-weight:700}
.ez .ez-empty{padding:20px 14px;font-size:13px;line-height:1.7;color:var(--m)}
@media(max-width:360px){.ez .ez-r,.ez .ez-h{grid-template-columns:18px minmax(0,1fr) 50px 52px 44px;gap:4px;padding-left:9px}}
</style>"""


def number(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def pct(value, digits=1):
    value = number(value)
    return "—" if value is None else f"{value:+.{digits}f}%"


def tone(value):
    value = number(value)
    return "" if not value else ("up" if value > 0 else "down")


def dividend_text(row, meta):
    """殖利率只在官方配息滿一年時才給數字；其他情況講清楚原因。"""
    annual = number(row.get("distribution_annualized_yield_pct"))
    if annual is not None:
        return f"{annual:.1f}%"
    if "non_distributing" in (row.get("distribution_status"), meta.get("distribution_policy")):
        return "不配息"
    if row.get("distribution_status") == "partial":
        return "未滿一年"
    return "—"


def order_rows(rows, products, sort_key, descending):
    """有數值的照順序排、缺數值的放最後；沒進排名的商品接在後面，不補名次。"""
    field = next(item[2] for item in SORTS if item[0] == sort_key)
    metas = dict(products)
    ranked, missing, seen = [], [], set()
    for row in rows:
        code = str(row.get("code") or "").upper()
        if not code or code in seen:
            continue
        seen.add(code)
        value = number(row.get(field))
        entry = (code, metas.get(code) or {}, row)
        if value is None:
            missing.append(entry)
        else:
            ranked.append((-value if descending else value, code, entry))
    ranked.sort(key=lambda item: item[:2])
    result = [(rank, *entry) for rank, (_v, _c, entry) in enumerate(ranked, 1)]
    result += [(None, *entry) for entry in missing]
    result += [(None, str(code).upper(), meta, {}) for code, meta in products
               if str(code).upper() not in seen]
    return result


def _last_column(sort_key, row, meta):
    if sort_key == "yield":
        return dividend_text(row, meta), ""
    if sort_key == "excess":
        return pct(row.get("excess_pct")).rstrip("%"), tone(row.get("excess_pct"))
    score = number(row.get("score"))
    return ("—" if score is None else f"{score:.0f}"), ""


def _row_html(entry, sort_key, quote):
    esc = html.escape
    rank, code, meta, row = entry
    name = str(row.get("name") or meta.get("name") or code)
    metrics = meta.get("official_metrics") or {}
    size = number(row.get("asset_size_billion"))
    size = number(metrics.get("asset_size_billion")) if size is None else size
    holders = number(row.get("holders"))
    holders = number(metrics.get("holders")) if holders is None else holders
    quote = quote or {}
    close = number(quote.get("close"))
    today = quote.get("pct") if close is not None else None
    close = number(row.get("official_close")) if close is None else close
    last, last_tone = _last_column(sort_key, row, meta)
    facts = [
        ("殖利率（近一年）", dividend_text(row, meta)),
        ("大盤同期", pct(row.get("market_return_pct"))),
        ("最大回檔", pct(row.get("max_drawdown_pct"))),
        ("規模", "—" if size is None else f"{size:,.0f} 億"),
        ("受益人數", "—" if holders is None else f"{holders:,.0f}"),
        ("上市日", str(meta.get("listing_date") or "—")),
    ]
    lines = []
    if meta.get("benchmark"):
        lines.append(f"追蹤：{meta['benchmark']}")
    records = [item for item in (row.get("distribution_recent_records")
                                 or meta.get("distribution_records") or [])
               if isinstance(item, dict) and number(item.get("amount")) is not None][:4]
    if records:
        lines.append("最近配息：" + "、".join(
            f"{str(item.get('ex_date') or '')[2:7].replace('-', '/')} {number(item['amount']):g} 元"
            for item in records))
    return (
        '<details class="ez-d"><summary class="ez-r">'
        f'<span class="ez-n">{rank or "—"}</span>'
        f'<span class="ez-name"><b>{esc(name)}</b><small>{esc(code)}</small></span>'
        f'<span><b>{"—" if close is None else f"{close:,.2f}"}</b>'
        f'<small class="{tone(today)}">{pct(today, 2) if today is not None else ""}</small></span>'
        f'<span><b class="{tone(row.get("return_pct"))}">{pct(row.get("return_pct"))}</b></span>'
        f'<span><b class="{last_tone}">{esc(last)}</b></span></summary>'
        '<div class="ez-b"><div class="ez-g">'
        + "".join(f"<span>{esc(label)}<b>{esc(value)}</b></span>" for label, value in facts)
        + "</div>" + "".join(f'<p class="ez-p">{esc(line)}</p>' for line in lines)
        + f'<a class="ez-go" data-app-nav="1" href="/web/stock-analysis?code={esc(code, quote=True)}">看完整分析</a>'
        '</div></details>')


def render(categories, selected, products, payload, period="short", sort_key="score",
           descending=True, quotes=None, note=""):
    """整頁內容。payload 是排名快照；沒有排名時仍列出商品。"""
    esc = html.escape
    payload = payload if isinstance(payload, dict) else {}
    period = period if period in dict(PERIODS) else "short"
    sort_key = sort_key if sort_key in {item[0] for item in SORTS} else "score"
    rows = ((payload.get("categories") or {}).get(period) or {}).get(selected) or []
    entries = order_rows(rows, products, sort_key, descending)
    quotes = quotes or {}

    def href(**changes):
        args = {"category": selected, "period": period, "sort": sort_key,
                "order": "desc" if descending else "asc", **changes}
        return esc("/web/etf?" + "&".join(f"{k}={v}" for k, v in args.items()), quote=True)

    tabs = "".join(
        f'<a class="ez-tab{" on" if key == selected else ""}" href="{href(category=key, order="desc")}">{esc(label)}</a>'
        for key, label in categories)
    bar = summary = ""
    if rows:
        bar = '<div class="ez-bar">' + "".join(
            f'<a class="ez-chip{" on" if key == period else ""}" href="{href(period=key)}">{label}</a>'
            for key, label in PERIODS) + '</div><div class="ez-bar">' + "".join(
            f'<a class="ez-chip{" on" if key == sort_key else ""}" '
            f'href="{href(sort=key, order="asc" if key == sort_key and descending else "desc")}">{label}'
            f'{(" ↓" if descending else " ↑") if key == sort_key else ""}</a>'
            for key, label, _field in SORTS) + "</div>"
        excess = [number(row.get("excess_pct")) for row in rows]
        excess = [value for value in excess if value is not None]
        market = next((number(row.get("market_return_pct")) for row in rows
                       if number(row.get("market_return_pct")) is not None), None)
        if excess and market is not None:
            summary = (f'<p class="ez-line">大盤{dict(PERIODS)[period]} {market:+.1f}%，'
                       f'{len(excess)} 檔裡有 {sum(value > 0 for value in excess)} 檔表現比大盤好。</p>')
    if note:
        summary += f'<p class="ez-line">{esc(note)}</p>'

    last_label = {"yield": "殖利率", "excess": "贏大盤"}.get(sort_key, "分數")
    rendered = [_row_html(entry, sort_key, quotes.get(entry[1])) for entry in entries]
    if rendered:
        table = ('<div class="ez-h"><span></span><span>名稱</span><span>股價</span>'
                 f'<span>報酬</span><span>{last_label}</span></div>' + "".join(rendered[:VISIBLE_ROWS]))
        if rendered[VISIBLE_ROWS:]:
            table += (f'<details class="ez-rest"><summary>看其餘 {len(rendered) - VISIBLE_ROWS} 檔</summary>'
                      + "".join(rendered[VISIBLE_ROWS:]) + "</details>")
    else:
        table = '<div class="ez-empty">這一類目前沒有上市商品。</div>'
    day = payload.get("market_data_date") or payload.get("data_date")
    how = ('<details class="ez-how"><summary>分數怎麼算</summary>'
           "分數看五件事：贏大盤多少、報酬、回檔深不深、波動大不大、資料夠不夠；主動式和高股息還會看配息。"
           "只跟同一類比，不同類的分數不能互相比。報酬沒有把配息算進去。"
           "上市太短、資料不夠的排在最後，不給名次。"
           + (f"排名資料日 {esc(str(day))}。" if day else "") + "</details>") if rows else ""
    return (CSS + f'<div class="ez"><nav class="ez-tabs" aria-label="ETF 分類">{tabs}</nav>'
            + bar + summary + f'<section class="ez-card{"" if rows else " plain"}">{table}</section>' + how + "</div>")


def visible_codes(selected, products, payload, period, sort_key, descending):
    """第一眼看得到的那幾檔，只有這些需要抓即時價。"""
    rows = (((payload or {}).get("categories") or {}).get(period) or {}).get(selected) or []
    return [entry[1] for entry in order_rows(rows, products, sort_key, descending)[:VISIBLE_ROWS]]
