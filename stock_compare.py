"""個股概況的「跟別檔比」：一張小表，只比漲跌、本益比、營收成長、法人買賣、離支撐多遠。

只排版和標出較好的一檔；數字由 main.py 用和個股概況同一套資料準備好。
"""
from html import escape
import re

import price_levels

MAX_CODES = 4


def parse_codes(values, normalize):
    """「2330,2317」或空格、頓號分開的代號 → 不重複的代號，最多四檔。"""
    codes = []
    for part in re.split(r"[\s,，、+]+", " ".join(values)):
        code = normalize(part) if re.fullmatch(r"\d{4,6}[A-Za-z]?", part) else ""
        if code and code not in codes:
            codes.append(code)
    return codes[:MAX_CODES]


def item(code, name, stock, pe, revenue, inst):
    """一檔的五項數字；stock 是日線那包，revenue 是 [(期別, 月營收, 年增%, 累計年增%)]，inst 是 [(日期, 外資, 投信, 自營, 合計)]，都由舊到新。"""
    stock = stock or {}
    close, closes = stock.get("close"), [c for c in stock.get("closes") or [] if c]
    support = stock.get("support")
    lots = sum(row[4] or 0 for row in inst) if inst else None
    month = next((row for row in reversed(revenue or []) if row[2] is not None), None)
    return {
        "code": code, "name": name, "close": close, "pct": stock.get("pct"),
        "month_pct": (close / closes[-21] - 1) * 100 if close and len(closes) > 20 else None,
        "pe": pe, "yoy": float(month[2]) if month else None, "period": str(month[0]) if month else "",
        "lots": lots, "inst_days": len(inst or []), "amount": lots * 1000 * close / 1e8 if lots is not None and close else None,
        "support": support, "gap": (close - support) / close * 100 if close and support else None,
    }


def _tone(value):
    return "up" if value and value > 0 else "down" if value and value < 0 else ""


def _signed(value, unit="%", digits=1):
    return "—" if value is None else f'<b class="{_tone(value)}">{value:+,.{digits}f}{unit}</b>'


def _best(values, pick):
    """較好的那一檔；缺資料的不比，只有一檔有資料或一樣高就不標。"""
    known = [value for value in values if value is not None]
    if len(known) < 2:
        return None
    top = pick(known)
    return values.index(top) if known.count(top) == 1 else None


def table(items):
    days = max((it["inst_days"] for it in items), default=0)
    rows = [
        ("漲跌", "最近一天", [(_signed(it["pct"], digits=2), "20 天 " + ("—" if it["month_pct"] is None else f'{it["month_pct"]:+.1f}%')) for it in items], None),
        ("本益比", "越低越便宜", [("—" if not it["pe"] else f'<b>{it["pe"]:,.1f}</b>', "") for it in items], _best([it["pe"] or None for it in items], min)),
        ("營收成長", "和去年同月比", [(_signed(it["yoy"]), _month(it["period"])) for it in items], _best([it["yoy"] for it in items], max)),
        ("法人買賣", f"近 {days} 天" if days else "", [(_signed(it["amount"], " 億"), "" if it["lots"] is None else f'{it["lots"]:+,} 張') for it in items], _best([it["amount"] for it in items], max)),
        ("離支撐", "跌多少會碰到", [("—" if it["gap"] is None else f'<b>{it["gap"]:.1f}%</b>', "附近沒有" if it["gap"] is None else price_levels.text(it["support"])) for it in items], None),
    ]
    head = "".join(
        f'<th scope="col">{escape(it["name"])}<small>{escape(it["code"])}</small></th>' if not i else
        f'<th scope="col"><a href="/web/stock-analysis?code={escape(it["code"])}" data-app-nav="1">{escape(it["name"])}</a><small>{escape(it["code"])}'
        f'<button type="button" data-vs-drop="{escape(it["code"])}" aria-label="不比{escape(it["name"])}">✕</button></small></th>'
        for i, it in enumerate(items))
    body = "".join(
        f'<tr><th scope="row">{title}<small>{hint}</small></th>'
        + "".join(f'<td{" class=best" if i == best else ""}>{value}<small>{note}</small></td>' for i, (value, note) in enumerate(cells)) + "</tr>"
        for title, hint, cells, best in rows)
    return (f'<table class="vs-table" data-n="{len(items)}"><thead><tr><td></td>{head}</tr></thead><tbody>{body}</tbody></table>'
            '<p class="vs-note">有底色的是那一項比較好的一檔；「—」是沒有資料。法人金額用現價估算。</p>')


def _month(period):
    digits = re.sub(r"\D", "", period)
    return f"{int(digits[-2:])} 月" if len(digits) >= 5 else ""


def card(items, choices, message=""):
    """items 第一檔是正在看的這檔；choices 是還沒選的持股和自選 [(代號, 名稱)]。"""
    others = [it["code"] for it in items[1:]]
    full = len(items) >= MAX_CODES
    chips = "" if full else "".join(
        f'<button type="button" data-vs-add="{escape(code)}">{escape(name)}</button>' for code, name in choices)
    pick = ('<p class="vs-note">最多一次比四檔。</p>' if full else
            '<form class="vs-form" data-vs-form><input name="q" aria-label="要比的股票代號或名稱" placeholder="輸入代號或名稱" autocomplete="off" enterkeyhint="go">'
            '<button type="submit">加入</button></form>' + (f'<div class="vs-chips" role="group" aria-label="我的持股和自選">{chips}</div>' if chips else ""))
    note = f'<p class="vs-msg" role="status">{escape(message)}</p>' if message else ""
    return (f'<div data-vs-with="{escape(",".join(others))}"><div class="vs-h"><h3>跟別檔比</h3>'
            '<button type="button" data-vs-close aria-label="關閉">✕</button></div>'
            f'{table(items) if others else ""}{note}{pick}</div>')


CSS = """
#sp-detail .sp-acts{display:flex;gap:8px}
#stockbot-app #sp-detail#sp-detail .sp-vs-open{appearance:none;min-height:0!important;margin:0!important;padding:8px 14px!important;border:0!important;border-radius:999px!important;background:var(--st-surface,#fff)!important;box-shadow:0 1px 3px rgba(16,40,64,.08)!important;font:inherit;font-size:14px!important;font-weight:700!important;color:var(--st-accent,#1F5A85)!important;-webkit-text-fill-color:currentColor!important}
#stockbot-app #sp-detail#sp-detail .sp-vs-open[aria-expanded=true]{background:var(--st-soft,#EEF2F5)!important}
#sp-detail .sp-vs[hidden]{display:none}
#sp-detail .sp-vs{padding:14px}
#sp-detail .sp-vs.is-busy>div{opacity:.5;pointer-events:none}
#sp-detail .vs-h{display:flex;align-items:center;justify-content:space-between}
#sp-detail .vs-h h3{margin:0;font-size:16px!important;font-weight:700!important;color:var(--ink)!important}
#stockbot-app #sp-detail#sp-detail :is(.vs-h,.vs-table) button{appearance:none;display:inline-grid;place-items:center;min-width:0!important;min-height:0!important;margin:0!important;padding:0!important;border:0!important;border-radius:50%!important;background:none!important;box-shadow:none!important;font-size:14px!important;color:var(--faint)!important;-webkit-text-fill-color:currentColor!important}
#stockbot-app #sp-detail#sp-detail .vs-h button{width:36px;height:36px}
#stockbot-app #sp-detail#sp-detail .vs-table button{width:28px;height:28px;margin:-6px -8px -6px 0!important;font-size:12px!important}
#stockbot-app #sp-detail#sp-detail .vs-table{width:100%;margin:8px 0 0!important;border:0!important;border-radius:0!important;box-shadow:none!important;border-collapse:separate;border-spacing:0;table-layout:fixed;background:none!important}
#stockbot-app #sp-detail#sp-detail .vs-table :is(th,td){padding:9px 4px!important;border:0!important;border-top:1px solid var(--tint)!important;background:none!important;text-align:right!important;vertical-align:top;font-size:15px!important;font-weight:400;line-height:1.35!important;color:var(--ink)!important;overflow-wrap:anywhere}
#stockbot-app #sp-detail#sp-detail .vs-table thead :is(th,td){border-top:0!important;font-weight:700!important;font-size:14px!important}
#stockbot-app #sp-detail#sp-detail .vs-table :is(tbody th,thead td){width:84px;padding-left:0!important;text-align:left!important;font-weight:700!important;font-size:14px!important}
#sp-detail .vs-table small{display:block;margin-top:1px;font-size:12px!important;font-weight:400!important;color:var(--soft)!important}
#sp-detail .vs-table a{color:var(--navy)!important;text-decoration:none}
#sp-detail .vs-table b{font-weight:700;white-space:nowrap}
#sp-detail .vs-table b.up{color:var(--up)!important}#sp-detail .vs-table b.down{color:var(--down)!important}
#stockbot-app #sp-detail#sp-detail .vs-table td.best{background:var(--tint)!important;border-radius:10px}
#stockbot-app #sp-detail#sp-detail .vs-table[data-n="4"] :is(td,thead th){font-size:13px!important}
#stockbot-app #sp-detail#sp-detail .vs-table[data-n="4"] :is(tbody th,thead td){width:66px}
#sp-detail .vs-note,#sp-detail .vs-msg{margin:10px 0 0;font-size:12px!important;line-height:1.55;color:var(--soft)!important}
#sp-detail .vs-msg{color:var(--st-warn,#B25E00)!important}
#sp-detail .vs-form{display:flex;gap:8px;margin:12px 0 0}
#stockbot-app #sp-detail#sp-detail .vs-form input{flex:1;min-width:0;height:44px!important;margin:0!important;padding:0 14px!important;border:1px solid var(--line)!important;border-radius:12px!important;background:var(--st-surface,#fff)!important;box-shadow:none!important;font-size:16px!important;color:var(--ink)!important}
#stockbot-app #sp-detail#sp-detail .vs-form button{flex:none;width:auto!important;height:44px;min-height:0!important;margin:0!important;padding:0 18px!important;border:0!important;border-radius:12px!important;background:var(--navy)!important;box-shadow:none!important;font-size:15px!important;font-weight:700!important;color:var(--st-surface,#fff)!important;-webkit-text-fill-color:currentColor!important}
#sp-detail .vs-chips{display:flex;gap:8px;margin:10px -14px 0;padding:0 14px 2px;overflow-x:auto;scrollbar-width:none}
#stockbot-app #sp-detail#sp-detail .vs-chips button{flex:none;width:auto!important;min-height:36px!important;margin:0!important;padding:0 13px!important;border:0!important;border-radius:999px!important;background:var(--tint)!important;box-shadow:none!important;font-size:14px!important;font-weight:600!important;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important}
"""

BUTTON = '<button type="button" class="sp-vs-open" data-vs-open aria-expanded="false" aria-controls="sp-vs">跟別檔比</button>'
BOX = '<section class="wbk-card sp-vs" id="sp-vs" data-vs hidden></section>'

SCRIPT = """<script>(function(){
  var root=document.getElementById('sp-detail'),box=root&&root.querySelector('[data-vs]');if(!box||box.dataset.ready)return;box.dataset.ready='1';
  var button=root.querySelector('[data-vs-open]'),turn=0;
  function chosen(){var now=box.querySelector('[data-vs-with]');return now&&now.dataset.vsWith?now.dataset.vsWith.split(','):[]}
  function show(open){
    button.setAttribute('aria-expanded',String(open));
    if(window.StockBotMotion){box.hidden=open;window.StockBotMotion.reveal(box,open)}else box.hidden=!open;
  }
  function load(codes,query){
    var mine=++turn;box.classList.add('is-busy');
    if(!box.firstElementChild)box.innerHTML='<div class="sp-wait">讀取中…</div>';
    return fetch('/web/api/stock-compare?'+new URLSearchParams({code:root.dataset.code,with:codes.join(','),q:query||''}),{credentials:'same-origin'})
      .then(function(r){if(!r.ok)throw 0;return r.text()})
      .then(function(html){if(mine!==turn)return;
        box.innerHTML=html;
        var fresh=box.firstElementChild;
        if(fresh&&fresh.animate&&!matchMedia('(prefers-reduced-motion: reduce)').matches)fresh.animate([{opacity:.3},{opacity:1}],{duration:200,easing:'cubic-bezier(.22,.8,.26,1)'})})
      .catch(function(){
        if(mine!==turn)return;
        if(box.querySelector('.sp-wait'))box.innerHTML='<div class="sp-wait">暫時讀不到，關起來再點一次。</div>';
        else{var p=box.querySelector('.vs-msg')||box.firstElementChild.appendChild(document.createElement('p'));p.className='vs-msg';p.textContent='沒有讀到，再試一次。'}
      }).then(function(){if(mine===turn)box.classList.remove('is-busy')});
  }
  button.addEventListener('click',function(){
    var open=button.getAttribute('aria-expanded')!=='true';
    if(open&&!box.querySelector('[data-vs-with]'))load([]);
    show(open);
  });
  box.addEventListener('click',function(e){
    var hit=e.target.closest('[data-vs-add],[data-vs-drop],[data-vs-close]');if(!hit)return;
    if('vsClose' in hit.dataset){show(false);return}
    load(hit.dataset.vsAdd?chosen().concat(hit.dataset.vsAdd):chosen().filter(function(code){return code!==hit.dataset.vsDrop}));
  });
  box.addEventListener('submit',function(e){
    e.preventDefault();e.stopPropagation();
    var field=e.target.elements.q;if(field.value.trim())load(chosen(),field.value.trim());
  });
  var asked=new URLSearchParams(location.search).get('compare');
  if(asked){load(asked.split(','));show(true)}
})();</script>"""
