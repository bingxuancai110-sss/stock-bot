"""首頁「法人鎖碼」「大戶增加」專區，與「個股」入口頁。

只讀公開資料：證交所三大法人買賣超（inst_history）、發行股數（t187ap03_L）、
集保股權分散表（每週一份，chip_data.ChipStore 累積）。不改任何既有計算。
"""
from __future__ import annotations

import html
from datetime import date

LOCK_MIN_STREAK = 3
LOCK_MIN_LOTS = 300
TOP_N = 10
LOCK_CAP = 60
LOCK_KINDS = ("all", "foreign", "trust")


def is_common_stock(code):
    code = str(code or "")
    return len(code) == 4 and code.isdigit() and not code.startswith("0")


# ───────────── 計算 ─────────────

def lock_board(rows, shares, top=LOCK_CAP, prices=None):
    """rows: [(code, trade_date, name, foreign_lots, trust_lots[, dealer_lots])]（任意順序）。

    從最新交易日往回數，三大法人合計／外資／投信各自連續買超的天數與累計張數；
    鎖碼程度＝累計買超張數 ÷ 發行張數。prices={code: 最新收盤價} 時另估買超金額（億元）。
    回傳 (最新日, {"all": [...], "foreign": [...], "trust": [...]})，
    每筆 {code, name, streak, lots, pct, amt}，預設依 pct 排序（顯示端可改依張數／金額）。
    """
    by_code, days = {}, set()
    for row in rows or []:
        code, day, name, foreign, trust = row[:5]
        dealer = row[5] if len(row) > 5 else 0
        code = str(code).strip()
        if not is_common_stock(code):
            continue
        f_, t_, d_ = int(foreign or 0), int(trust or 0), int(dealer or 0)
        by_code.setdefault(code, {})[day] = (name, f_, t_, f_ + t_ + d_)
        days.add(day)
    out = {k: [] for k in LOCK_KINDS}
    if not days:
        return None, out
    ordered = sorted(days, reverse=True)
    latest = ordered[0]
    for code, per_day in by_code.items():
        if latest not in per_day:
            continue
        issued = (shares or {}).get(code)
        if not issued:
            continue
        px = (prices or {}).get(code)
        for kind, idx in (("all", 3), ("foreign", 1), ("trust", 2)):
            streak = lots = 0
            for day in ordered:
                row = per_day.get(day)
                if not row or row[idx] <= 0:
                    break
                streak += 1
                lots += row[idx]
            if streak >= LOCK_MIN_STREAK and lots >= LOCK_MIN_LOTS:
                out[kind].append({"code": code, "name": per_day[latest][0] or code, "streak": streak,
                                  "lots": lots, "pct": lots * 1000 / issued * 100,
                                  "amt": (lots * 1000 * px / 1e8) if px else None})
    for kind in out:
        out[kind] = sorted(out[kind], key=lambda r: (-r["pct"], r["code"]))[:top]
    return latest, out


def big_board(latest, previous, names=None, top=TOP_N):
    """latest/previous: {code: [千張大戶比例%, 千張大戶人數, 總人數]}，比較兩週。"""
    out = []
    for code, now in (latest or {}).items():
        if not is_common_stock(code) or code not in (previous or {}):
            continue
        before = previous[code]
        try:
            ratio, holders, total = float(now[0]), int(now[1]), int(now[2])
            diff = ratio - float(before[0])
            holder_diff = holders - int(before[1])
        except (TypeError, ValueError, IndexError):
            continue
        if diff <= 0 or ratio >= 98 or total < 500:
            continue
        out.append({"code": code, "name": (names or {}).get(code) or code, "ratio": ratio,
                    "diff": diff, "holders": holders, "holder_diff": holder_diff})
    return sorted(out, key=lambda r: (-r["diff"], r["code"]))[:top]


def margin_board(days, names=None, top=TOP_N):
    """days: [(日期, {code: [融資餘額, 融資增減, 融券餘額, 融券增減]})] 由新到舊（至少 3 日）。
    近幾日融資持續減少＝散戶退場、籌碼變乾淨；依減少佔原餘額的比例排序。"""
    if not days or len(days) < 3:
        return None, []
    latest = days[0][1]
    out = []
    for code, row in latest.items():
        if not is_common_stock(code):
            continue
        try:
            bal = float(row[0])
            chg = 0.0
            for _, snap in days:
                chg += float((snap.get(code) or [0, 0])[1])
        except (TypeError, ValueError, IndexError):
            continue
        before = bal - chg
        if bal < 500 or before <= 0 or chg >= 0 or -chg < 300:
            continue
        out.append({"code": code, "name": (names or {}).get(code) or code, "bal": int(bal),
                    "drop": int(-chg), "pct": -chg / before * 100})
    return days[0][0], sorted(out, key=lambda r: (-r["pct"], r["code"]))[:top]


def render_margin_zone(day, items, n_days):
    when = f"資料至 {_md(day)}" if day else ""
    if not items:
        body = '<p class="hc-empty">融資資料還在累積（需要連續 3 個交易日以上），或近期沒有明顯減少的股票。</p>'
    else:
        top = max(r["pct"] for r in items) or 1
        body = "".join(_row(i + 1, r["code"], r["name"], f'融資餘額 {r["bal"]:,} 張・減少 {r["drop"]:,} 張',
                            f'-{r["pct"]:.1f}%', r["pct"] / top, cls="hc-down") for i, r in enumerate(items))
    return ('<section class="hc-card" aria-label="融資減少">'
            f'<div class="hc-h"><b>融資減少</b><small>近 {n_days} 日融資餘額下降最多（散戶退場）</small><span>{when}</span></div>'
            f'<div class="hc-list">{body}</div>'
            '<p class="hc-foot">融資減少代表借錢買股的散戶在退場，籌碼較乾淨；不代表股價一定上漲。資料：證交所融資融券統計。</p>'
            '</section>')


def eps_yoy(quarters):
    """quarters: [(年, 季, [營收, 毛利, 營益, 淨利, EPS])] 由舊到新；回傳最新一季 EPS 年增率 %。"""
    if not quarters or len(quarters) < 5:
        return None
    y, s, latest = quarters[-1]
    for py, ps, vals in quarters:
        if py == y - 1 and ps == s:
            now_eps, old_eps = latest[4], vals[4]
            if now_eps is None or old_eps is None or old_eps <= 0:
                return None
            return (now_eps / old_eps - 1) * 100
    return None


# ───────────── 畫面 ─────────────

def _md(day):
    if isinstance(day, str):
        day = date.fromisoformat(day[:10]) if "-" in day else date(int(day[:4]), int(day[4:6]), int(day[6:8]))
    return f"{day.month}/{day.day}"


def _row(rank, code, name, sub, value, width, tab="chips", cls="hc-up"):
    return (f'<a class="hc-it" style="--i:{rank}" href="/web/stock-analysis?code={html.escape(code)}&tab={tab}" data-app-nav="1">'
            f'<span class="hc-rk">{rank}</span>'
            f'<span class="hc-nm"><b>{html.escape(name)}{"" if name == code else f"<small>{html.escape(code)}</small>"}</b><em>{sub}</em></span>'
            f'<span class="hc-rt"><b class="{cls}">{value}</b><i><s style="--w:{max(0.04, min(1.0, width)):.3f}"></s></i></span></a>')


_KIND_LABEL = {"all": "三大法人", "foreign": "外資", "trust": "投信"}
_SORTS = (("p", "佔股本"), ("l", "張數"), ("a", "金額"))


def _lock_sorted(items, sort):
    if sort == "l":
        key = lambda r: (-r["lots"], r["code"])
    elif sort == "a":
        items = [r for r in items if r.get("amt")]
        key = lambda r: (-r["amt"], r["code"])
    else:
        key = lambda r: (-r["pct"], r["code"])
    return sorted(items, key=key)[:TOP_N]


def render_lock(day, board):
    def rows(items, kind, sort):
        picked = _lock_sorted(items or [], sort)
        if not picked:
            return '<p class="hc-empty">目前沒有連買 3 天以上的股票。</p>' if sort != "a" else \
                '<p class="hc-empty">收盤價資料還沒到，暫時無法依金額排序。</p>'
        label = _KIND_LABEL[kind]
        val = {"p": lambda r: f'{r["pct"]:.2f}%', "l": lambda r: f'{r["lots"]:,} 張',
               "a": lambda r: f'{r["amt"]:,.1f} 億'}[sort]
        metric = {"p": "pct", "l": "lots", "a": "amt"}[sort]
        top = max(r[metric] for r in picked) or 1
        out = ""
        for i, r in enumerate(picked):
            sub = f'{label}連買 {r["streak"]} 天・{r["lots"]:,} 張' + (f'・約 {r["amt"]:,.1f} 億' if r.get("amt") else "")
            out += _row(i + 1, r["code"], r["name"], sub, val(r), r[metric] / top)
        return out
    when = f"資料至 {_md(day)}" if day else ""
    kinds = "".join(f'<input type="radio" name="hc-lk" id="hc-k-{k[0]}"{" checked" if k == "all" else ""}>' for k in LOCK_KINDS)
    sorts = "".join(f'<input type="radio" name="hc-ls" id="hc-s-{c}"{" checked" if c == "p" else ""}>' for c, _ in _SORTS)
    ktabs = "".join(f'<label for="hc-k-{k[0]}" data-no-haptic>{_KIND_LABEL[k]}</label>' for k in LOCK_KINDS)
    stabs = "".join(f'<label for="hc-s-{c}" data-no-haptic>{n}</label>' for c, n in _SORTS)
    lists = "".join(f'<div class="hc-list hc-lst hc-l-{k[0]}{c}">{rows((board or {}).get(k), k, c)}</div>'
                    for k in LOCK_KINDS for c, _ in _SORTS)
    return ('<section class="hc-card" aria-label="法人鎖碼">'
            f'<div class="hc-h"><b>法人鎖碼</b><small>連買 3 天以上・前 {TOP_N} 名</small><span>{when}</span></div>'
            f'<div class="hc-seg">{kinds}{sorts}'
            f'<div class="hc-tabs hc-ktabs">{ktabs}</div>'
            f'<div class="hc-tabs hc-stabs"><em>排序</em>{stabs}</div>{lists}</div>'
            '<p class="hc-foot">鎖碼＝連續買超期間累計買超張數 ÷ 發行張數；金額＝累計張數 × 最新收盤價估算。'
            '資料：證交所三大法人買賣超（上市）。</p>'
            '</section>')


def render_big(week, items, has_previous):
    when = f"{_md(week)} 集保" if week else ""
    if not has_previous:
        body = ('<p class="hc-empty">集保每週五公布一次股權分散表，官方只提供最新一週；'
                '要等下一週的資料進來才能比出「增加」，屆時這裡會自動出現排行。</p>')
    elif not items:
        body = '<p class="hc-empty">本週沒有千張大戶比例增加的股票。</p>'
    else:
        top = max(r["diff"] for r in items) or 1
        body = "".join(_row(i + 1, r["code"], r["name"],
                            f'大戶 {r["ratio"]:.1f}%・人數 {r["holder_diff"]:+d}',
                            f'+{r["diff"]:.2f}', r["diff"] / top, tab="tdcc") for i, r in enumerate(items))
    return ('<section class="hc-card" aria-label="大戶增加">'
            f'<div class="hc-h"><b>大戶增加</b><small>千張大戶持股比例・週變化（百分點）</small><span>{when}</span></div>'
            f'<div class="hc-list">{body}</div>'
            '<p class="hc-foot">千張大戶＝持有 1,000 張以上的股東。資料：集保結算所股權分散表。</p>'
            '</section>')


def render_zones(lock_day, lock, tdcc_week, big, has_previous, sheet=False, margin=None):
    lock_html = render_lock(lock_day, lock)
    big_html = render_big(tdcc_week, big, has_previous)
    m_day, m_items, m_n = margin if margin else (None, [], 0)
    margin_html = render_margin_zone(m_day, m_items, m_n)
    if not sheet:
        # 交易日首頁：整組收合，預設只露一條標題列，點開才展開，不擋住原本首頁。
        return ('<details class="hc-fold"><summary data-no-haptic><span class="hc-fold-t"><b>法人籌碼排行</b>'
                '<em>法人鎖碼・大戶增加・融資減少</em></span></summary>'
                f'<div class="hc-fold-b">{lock_html}{big_html}{margin_html}</div></details>')
    # 休市日放在懸浮泡泡的面板裡：上面三顆切換，一次看一區。
    return ('<div class="hc-zs"><input type="radio" name="hc-z" id="hc-z1" checked><input type="radio" name="hc-z" id="hc-z2">'
            '<input type="radio" name="hc-z" id="hc-z3">'
            '<div class="hc-tabs hc-ztabs"><label for="hc-z1" data-no-haptic>法人鎖碼</label><label for="hc-z2" data-no-haptic>大戶增加</label>'
            '<label for="hc-z3" data-no-haptic>融資減少</label></div>'
            f'<div class="hc-z hc-z-1">{lock_html}</div><div class="hc-z hc-z-2">{big_html}</div><div class="hc-z hc-z-3">{margin_html}</div></div>')


HC_CSS = """
#app-page-content #hv2 details.hc-fold{display:block!important;margin:0 0 12px!important;padding:0!important;border-radius:var(--st-radius,16px)!important;background:var(--st-surface,#fff)!important;box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06))!important;overflow:hidden}
#app-page-content #hv2 details.hc-fold>summary{display:flex!important;align-items:center!important;justify-content:space-between!important;gap:10px;min-height:56px;padding:12px 16px!important;list-style:none!important;cursor:pointer;background:none!important;border:0!important;-webkit-tap-highlight-color:transparent}
#hv2 .hc-fold>summary::-webkit-details-marker{display:none}
#hv2 .hc-fold>summary::marker{content:""}
#hv2 .hc-fold>summary::after{content:"›";flex:none;font-size:24px;line-height:1;font-weight:700;color:var(--st-ink-faint,#94a3ae);transform:rotate(90deg);transition:transform .2s}
#hv2 .hc-fold[open]>summary::after{transform:rotate(-90deg)}
#hv2 .hc-fold-t{display:flex!important;flex-direction:column;gap:2px;min-width:0}
#hv2 .hc-fold-t b{display:block;font-size:15px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .hc-fold-t em{display:block;font-style:normal;font-size:11.5px;font-weight:600;color:var(--st-ink-faint,#94a3ae)}
#hv2 .hc-fold-b{padding:0 10px}
#hv2 .hc-fold .hc-card{box-shadow:none;border-top:1px solid var(--st-sep,#eef2f5);border-radius:0;margin:0;padding-left:4px;padding-right:4px}
#hv2 .hc-wrap{margin:0 0 12px}
#hv2 .hc-banner{margin:0 0 10px;padding:9px 12px;border-radius:12px;background:var(--st-accent-soft,#e2edf6);color:var(--st-accent,#1c5a86);font-size:12.5px;font-weight:600}
#hv2 .hc-banner b{font-weight:900}
#hv2 .hc-card{margin:0 0 12px;padding:14px 14px 10px;border-radius:var(--st-radius,16px);background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06))}
#hv2 .hc-h{display:flex;align-items:baseline;gap:8px;margin:0 0 8px;flex-wrap:wrap}
#hv2 .hc-h b{font-size:15px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .hc-h small{font-size:11px;font-weight:600;color:var(--st-ink-faint,#94a3ae)}
#hv2 .hc-h span{margin-left:auto;font-size:11px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
#hv2 :is(.hc-seg,.hc-zs,.hc-fab)>input{position:absolute!important;left:0!important;top:0!important;width:1px!important;height:1px!important;min-width:0!important;margin:0!important;padding:0!important;border:0!important;opacity:0;pointer-events:none;-webkit-appearance:none;appearance:none}
#hv2 .hc-tabs{display:flex;gap:3px;padding:3px;border-radius:10px;background:var(--st-soft,#f1f5f8);margin:0 0 4px}
#hv2 .hc-tabs label{flex:1;text-align:center;height:30px;line-height:30px;border-radius:8px;font-size:12.5px;font-weight:700;color:var(--st-ink-soft,#4d6074);cursor:pointer}
#hv2 .hc-lst{display:none}
#hv2 #hc-k-a:checked~#hc-s-p:checked~.hc-l-ap{display:block}
#hv2 #hc-k-a:checked~#hc-s-l:checked~.hc-l-al{display:block}
#hv2 #hc-k-a:checked~#hc-s-a:checked~.hc-l-aa{display:block}
#hv2 #hc-k-f:checked~#hc-s-p:checked~.hc-l-fp{display:block}
#hv2 #hc-k-f:checked~#hc-s-l:checked~.hc-l-fl{display:block}
#hv2 #hc-k-f:checked~#hc-s-a:checked~.hc-l-fa{display:block}
#hv2 #hc-k-t:checked~#hc-s-p:checked~.hc-l-tp{display:block}
#hv2 #hc-k-t:checked~#hc-s-l:checked~.hc-l-tl{display:block}
#hv2 #hc-k-t:checked~#hc-s-a:checked~.hc-l-ta{display:block}
#hv2 #hc-k-a:checked~.hc-ktabs label[for=hc-k-a],#hv2 #hc-k-f:checked~.hc-ktabs label[for=hc-k-f],#hv2 #hc-k-t:checked~.hc-ktabs label[for=hc-k-t]{background:var(--st-surface,#fff);color:var(--st-ink,#1d2939);box-shadow:0 1px 3px rgba(0,0,0,.08)}
#hv2 #hc-s-p:checked~.hc-stabs label[for=hc-s-p],#hv2 #hc-s-l:checked~.hc-stabs label[for=hc-s-l],#hv2 #hc-s-a:checked~.hc-stabs label[for=hc-s-a]{background:var(--st-surface,#fff);color:var(--st-ink,#1d2939);box-shadow:0 1px 3px rgba(0,0,0,.08)}
#hv2 .hc-stabs{background:none;padding:0 0 4px}#hv2 .hc-stabs em{font-style:normal;font-size:11.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae);line-height:30px;padding-right:4px}#hv2 .hc-stabs label{height:26px;line-height:26px;font-size:12px;background:var(--st-soft,#f1f5f8)}
#app-page-content #hv2 a.hc-it{display:grid!important;grid-template-columns:18px minmax(0,1fr) auto!important;gap:10px!important;align-items:center!important;padding:8px 0!important;border-top:1px solid var(--st-sep,#eef2f5);text-decoration:none!important;color:inherit!important;background:none!important}
#hv2 .hc-list a.hc-it:first-child{border-top:0}
#hv2 .hc-rk{font-weight:900;font-size:13px;text-align:center;color:var(--st-ink-faint,#94a3ae);font-variant-numeric:tabular-nums}
#hv2 .hc-it:nth-child(-n+3) .hc-rk{color:var(--st-accent,#1c5a86)}
#hv2 .hc-nm{display:flex;flex-direction:column;min-width:0}
#hv2 .hc-nm b{font-size:14px;font-weight:800;color:var(--st-ink,#1d2939);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#hv2 .hc-nm b small{font-size:11.5px;font-weight:500;color:var(--st-ink-faint,#94a3ae);margin-left:6px}
#hv2 .hc-nm em{font-style:normal;font-size:11.5px;font-weight:600;color:var(--st-ink-soft,#4d6074);margin-top:1px}
#hv2 .hc-rt{display:flex;flex-direction:column;align-items:flex-end;gap:4px}
#hv2 .hc-rt b{font-size:15px;font-weight:900;font-variant-numeric:tabular-nums}
#hv2 .hc-rt i{display:block;width:64px;height:3px;border-radius:2px;background:var(--st-soft,#eef2f6);overflow:hidden}
#hv2 .hc-rt s{display:block;height:100%;border-radius:2px;background:var(--st-up,#D93025);transform-origin:left;transform:scaleX(var(--w))}
#hv2 .hc-up{color:var(--st-up,#D93025)}
#hv2 .hc-empty{margin:4px 0 6px;font-size:12.5px;line-height:1.6;color:var(--st-ink-faint,#94a3ae)}
#hv2 .hc-foot{margin:6px 0 0;font-size:10.5px;line-height:1.5;color:var(--st-ink-faint,#94a3ae)}
#hv2 .hc-play .hc-it{animation:hc-in .38s ease both;animation-delay:calc(var(--i) * 60ms)}
#hv2 .hc-play .hc-rt s{animation:hc-bar .6s ease both;animation-delay:calc(var(--i) * 60ms + 120ms)}
@keyframes hc-in{from{opacity:0;transform:translateX(-8px)}to{opacity:1;transform:none}}
@keyframes hc-bar{from{transform:scaleX(0)}to{transform:scaleX(var(--w))}}
@media(prefers-reduced-motion:reduce){#hv2 .hc-play .hc-it,#hv2 .hc-play .hc-rt s{animation:none}}
#hv2 .hc-ztabs{margin:0 0 10px}
#hv2 #hc-z1:checked~.hc-ztabs label[for=hc-z1],#hv2 #hc-z2:checked~.hc-ztabs label[for=hc-z2],#hv2 #hc-z3:checked~.hc-ztabs label[for=hc-z3]{background:var(--st-surface,#fff);color:var(--st-ink,#1d2939);box-shadow:0 1px 3px rgba(0,0,0,.08)}
#hv2 .hc-z-2,#hv2 .hc-z-3{display:none}#hv2 #hc-z2:checked~.hc-z-1,#hv2 #hc-z3:checked~.hc-z-1{display:none}#hv2 #hc-z2:checked~.hc-z-2,#hv2 #hc-z3:checked~.hc-z-3{display:block}
#hv2 .hc-down{color:var(--st-down,#0B8F55)}#hv2 .hc-down+i s,#hv2 .hc-rt b.hc-down~i s{background:var(--st-down,#0B8F55)}
#hv2 .hc-sheet .hc-card{box-shadow:none;padding:0;margin:0}
#hv2 .hc-sheet .hc-card .hc-h b{display:none}
#hv2 .hc-bubble{position:fixed;right:16px;bottom:calc(env(safe-area-inset-bottom,0px) + 96px);z-index:900;display:flex;align-items:center;gap:6px;height:48px;padding:0 16px 0 12px;border-radius:24px;background:var(--st-ink,#0e2235);color:#fff;font-size:14px;font-weight:900;box-shadow:0 8px 24px rgba(14,34,53,.32);cursor:pointer;-webkit-tap-highlight-color:transparent}
#hv2 .hc-bubble svg{width:22px;height:22px;fill:none;stroke:#fff;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#hv2 .hc-bubble i{position:absolute;top:6px;right:8px;width:9px;height:9px;border-radius:50%;background:var(--st-up,#e5383b);border:2px solid var(--st-ink,#0e2235)}
#hv2 .hc-fab.seen .hc-bubble i{display:none}
#hv2 .hc-fab.bounce .hc-bubble{animation:hc-bounce 1.1s ease .6s both}
@keyframes hc-bounce{0%{transform:translateY(30px) scale(.6);opacity:0}45%{transform:translateY(-8px) scale(1.04);opacity:1}65%{transform:translateY(0) scale(.98)}80%{transform:translateY(-3px)}100%{transform:none}}
#hv2 .hc-scrim{position:fixed;inset:0;z-index:1000;background:rgba(10,20,30,.38);opacity:0;pointer-events:none;transition:opacity .25s}
#hv2 .hc-sheet{position:fixed;left:0;right:0;bottom:0;z-index:1001;max-height:78vh;display:flex;flex-direction:column;padding:8px 16px calc(env(safe-area-inset-bottom,0px) + 16px);border-radius:22px 22px 0 0;background:var(--st-surface,#fff);box-shadow:0 -10px 30px rgba(10,20,30,.18);transform:translateY(105%);visibility:hidden;pointer-events:none;transition:transform .32s cubic-bezier(.2,.8,.25,1),visibility 0s linear .32s}
#hv2 #hc-open:checked~.hc-scrim{opacity:1;pointer-events:auto}
#hv2 #hc-open:checked~.hc-sheet{transform:none;visibility:visible;pointer-events:auto;transition:transform .32s cubic-bezier(.2,.8,.25,1),visibility 0s}
#hv2 #hc-open:checked~.hc-bubble{opacity:0;pointer-events:none}
#hv2 .hc-grab{width:38px;height:5px;border-radius:3px;background:var(--st-sep,#d6dde4);margin:0 auto 8px}
#hv2 .hc-sheet-h{display:flex;align-items:center;justify-content:space-between;margin:0 0 10px}
#hv2 .hc-sheet-h b{font-size:16px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .hc-sheet-h small{display:block;font-size:11px;font-weight:600;color:var(--st-ink-faint,#94a3ae)}
#hv2 .hc-sheet-h label{width:32px;height:32px;border-radius:50%;display:grid;place-items:center;background:var(--st-soft,#f1f5f8);color:var(--st-ink-soft,#4d6074);font-size:15px;cursor:pointer}
#hv2 .hc-sheet .hc-wrap{overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;margin:0}
@media(min-width:700px){#hv2 .hc-sheet{left:50%;right:auto;width:520px;margin-left:-260px}}
@media(prefers-reduced-motion:reduce){#hv2 .hc-fab.bounce .hc-bubble{animation:none}#hv2 .hc-sheet{transition:none}}
"""


def placeholder(position, body=None):
    """body 有值＝伺服器已備好內容，直接嵌入。"""
    inner = body or ""
    ready = ' data-hc-loaded="1" data-hc-inline="1"' if body else ""
    if position != "fab":
        return (f'<style>{HC_CSS}</style>'
                f'<div class="hc-wrap" data-home-chips{ready} data-pos="{position}">{inner}</div>')
    return (f'<style>{HC_CSS}</style><div class="hc-fab" data-hc-fab>'
            '<input type="checkbox" id="hc-open" aria-label="打開週末籌碼特別版">'
            '<label for="hc-open" class="hc-bubble" data-no-haptic><svg viewBox="0 0 24 24" aria-hidden="true">'
            '<path d="M4 19V10m5 9V5m5 14v-6m5 6V8"/></svg>籌碼<i aria-hidden="true"></i></label>'
            '<label for="hc-open" class="hc-scrim" aria-hidden="true"></label>'
            '<div class="hc-sheet" role="dialog" aria-label="週末籌碼特別版"><div class="hc-grab" data-hc-grab></div>'
            '<div class="hc-sheet-h" data-hc-grab><div><b>週末籌碼特別版</b><small>休市日整理・點一檔看個股</small></div>'
            '<label for="hc-open" aria-label="關閉" data-no-haptic>✕</label></div>'
            '<div class="hc-wrap" data-home-chips'+ready+' data-pos="fab">'+inner+'</div></div></div>')


# ───────────── 「個股」入口頁 ─────────────

def _badge(label, value, cls=""):
    return f'<span class="sk-bd"><small>{html.escape(label)}</small><b class="{cls}">{value}</b></span>'


def _signed(value, digits=0, unit=""):
    if value is None:
        return '—', ""
    cls = "sk-up" if value > 0 else "sk-down" if value < 0 else ""
    return f"{value:+,.{digits}f}{unit}", cls


def stock_card(code, name, quote, eps, foreign5, big_diff):
    price = ""
    if quote and quote.get("close"):
        chg = quote.get("change") or 0
        prev = quote["close"] - chg
        pct = chg / prev * 100 if prev else 0
        cls = "sk-up" if chg > 0 else "sk-down" if chg < 0 else ""
        arrow = "▲" if chg > 0 else "▼" if chg < 0 else ""
        price = f'<span class="sk-px {cls}">{quote["close"]:,.2f} {arrow}{abs(pct):.1f}%</span>'
    e, ec = _signed(eps, 0, "%")
    f, fc = _signed(foreign5, 0, " 張")
    b, bc = _signed(big_diff, 2)
    return (f'<a class="sk-card" href="/web/stock-analysis?code={html.escape(code)}" data-app-nav="1">'
            f'<span class="sk-h"><b>{html.escape(name)}<small>{html.escape(code)}</small></b>{price}</span>'
            f'<span class="sk-bds">{_badge("EPS 年增", e, ec)}{_badge("外資 5 日", f, fc)}{_badge("大戶週變化", b, bc)}</span></a>')


def render_stocks_page(groups, query="", message=""):
    """groups: [(標題, id, [card_html...], 空白說明)]。"""
    radios, tabs, panels = [], [], []
    for i, (title, gid, cards, empty) in enumerate(groups):
        radios.append(f'<input type="radio" name="sk-g" id="sk-{gid}"{" checked" if i == 0 else ""}>')
        tabs.append(f'<label for="sk-{gid}" data-no-haptic>{html.escape(title)} {len(cards)}</label>')
        panels.append(f'<div class="sk-panel sk-p-{gid}">{"".join(cards) or f"<p class=sk-empty>{html.escape(empty)}</p>"}</div>')
    rules = "".join(f'.sk-wrap #sk-{gid}:checked~.sk-tabs label[for=sk-{gid}]{{background:var(--st-ink,#0e2235);color:#fff}}'
                    f'.sk-wrap #sk-{gid}:checked~.sk-p-{gid}{{display:block}}' for _, gid, _, _ in groups)
    msg = f'<p class="sk-msg">{html.escape(message)}</p>' if message else ""
    return (f'<style>{SK_CSS}{rules}</style><div class="sk-wrap">'
            '<form class="sk-search" method="get" action="/web/stocks" role="search">'
            f'<input type="search" name="q" value="{html.escape(query, quote=True)}" placeholder="輸入代號或名稱，例如 2330 或 台積電" '
            'autocomplete="off" enterkeyhint="search" aria-label="搜尋個股"><button type="submit">查詢</button></form>'
            f'{msg}{"".join(radios)}<div class="sk-tabs">{"".join(tabs)}</div>{"".join(panels)}'
            '<script>(function(){var f=document.currentScript.parentNode.querySelector(".sk-search");if(!f)return;'
            'f.addEventListener("submit",function(e){if(!f.isConnected)return;var q=(f.q.value||"").trim();if(!q){e.preventDefault();return}'
            'e.preventDefault();var b=f.querySelector("button");if(b)b.disabled=true;'
            'fetch("/web/api/stock-resolve?q="+encodeURIComponent(q),{credentials:"same-origin"}).then(function(r){return r.json()}).then(function(d){'
            'if(b)b.disabled=false;if(d&&d.code){var a=document.createElement("a");a.href="/web/stock-analysis?code="+encodeURIComponent(d.code);'
            'a.setAttribute("data-app-nav","1");a.hidden=true;f.appendChild(a);a.click();setTimeout(function(){a.remove()},50)}'
            'else{var m=f.parentNode.querySelector(".sk-msg");if(!m){m=document.createElement("p");m.className="sk-msg";f.after(m)}'
            'm.textContent="找不到「"+q+"」，請改用股票代號試試。"}}).catch(function(){if(b)b.disabled=false;f.submit()})},true)})();</script>'
            '<p class="sk-foot">點一檔就進個股頁；上方「總覽／基本面／產業／籌碼／技術／動態」可以直接跳到想看的地方。'
            'EPS 年增＝最新一季 EPS 比去年同季；大戶週變化＝千張大戶持股比例本週比上週（百分點）。</p></div>')


SK_CSS = """
.sk-wrap{max-width:720px;margin:0 auto}
.sk-search{display:flex;gap:8px;margin:4px 0 12px}
.sk-search input{flex:1;min-width:0;height:44px;padding:0 14px;border-radius:14px;border:1px solid var(--st-sep,#e3e9ef);background:var(--st-surface,#fff);font-size:15px;color:var(--st-ink,#1d2939)}
#app-page-content .sk-search button{height:44px!important;padding:0 16px!important;border-radius:14px!important;border:0!important;background:var(--st-accent,#1c5a86)!important;color:#fff!important;font-weight:800!important;font-size:14px!important}
.sk-msg{margin:-4px 0 10px;font-size:12.5px;color:var(--st-warn,#b4690e)}
.sk-wrap>input{position:absolute!important;width:1px!important;height:1px!important;margin:0!important;padding:0!important;opacity:0;pointer-events:none;-webkit-appearance:none;appearance:none}
.sk-tabs{display:flex;gap:6px;margin:0 0 10px;flex-wrap:wrap}
.sk-tabs label{height:32px;line-height:32px;padding:0 13px;border-radius:999px;background:var(--st-surface,#fff);box-shadow:inset 0 0 0 1px var(--st-sep,#e3e9ef);font-size:13px;font-weight:700;color:var(--st-ink-soft,#4d6074);cursor:pointer}
.sk-panel{display:none}
#app-page-content a.sk-card{display:block!important;margin:0 0 10px;padding:12px 14px!important;border-radius:var(--st-radius,16px)!important;background:var(--st-surface,#fff)!important;box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06));text-decoration:none!important;color:inherit!important}
.sk-h{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.sk-h b{font-size:15px;font-weight:900;color:var(--st-ink,#1d2939)}
.sk-h b small{font-size:12px;font-weight:500;color:var(--st-ink-faint,#94a3ae);margin-left:6px}
.sk-px{font-size:14px;font-weight:800;font-variant-numeric:tabular-nums;white-space:nowrap}
.sk-bds{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:8px}
.sk-bd{display:flex;flex-direction:column;padding:6px 8px;border-radius:10px;background:var(--st-soft,#f3f6f9)}
.sk-bd small{font-size:10.5px;font-weight:600;color:var(--st-ink-faint,#8b9bab)}
.sk-bd b{font-size:13.5px;font-weight:900;font-variant-numeric:tabular-nums;color:var(--st-ink,#1d2939);white-space:nowrap}
.sk-up{color:var(--st-up,#D93025)!important}.sk-down{color:var(--st-down,#0B8F55)!important}
.sk-empty{padding:18px 4px;font-size:13px;color:var(--st-ink-faint,#94a3ae)}
.sk-foot{margin:6px 2px 0;font-size:11px;line-height:1.6;color:var(--st-ink-faint,#94a3ae)}
"""
