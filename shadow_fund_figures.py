"""影子基金的規則圖與配置圖：只負責畫，數字由呼叫端給。"""

from html import escape
from math import pi

from shadow_fund import FUNDS, POLICY

# 每檔基金一種顏色，清單、圖示、走勢線都用同一個。
CODES = tuple(FUNDS)

IDEAS = {
    "SF01": ("很多檔 ETF 一起買", "近 5 天有 3 檔以上 ETF 加碼，而且比前 5 天多。"),
    "SF02": ("跟著先買又買對的 ETF", "以前常率先布局、後來也贏大盤的 ETF，5 天內新買了什麼。"),
    "SF03": ("天天都有人買", "近 5 天至少 3 天在加碼，最新一天還在買。"),
    "SF04": ("下跌時經理人還在買", "近 5 天連股息算跌 3% 以上，ETF 卻持續加碼。"),
    "SF05": ("經理人在買，營收也要好", "前四種方法符合的取平均，佔 70%。營收名次佔 30%。"),
}


def _dots(x, filled):
    return "".join(f'<circle class="{"on" if index < filled else "off"}" cx="{x}" cy="{41 - index * 11}" r="4"/>'
                   for index in range(4))


def _ring(parts, *, radius, width, center, start=0.0, gap=1.5):
    """parts：[(比例, class)]，從正上方順時針畫。"""
    length = 2 * pi * radius
    drawn, offset = [], start
    for share, name in parts:
        size = max(0, share * length - gap)
        if size > 0:
            drawn.append(f'<circle class="{name}" cx="{center}" cy="{center}" r="{radius}" fill="none" stroke-width="{width}" '
                         f'stroke-dasharray="{size:.2f} {length - size:.2f}" stroke-dashoffset="{-offset * length:.2f}" '
                         f'transform="rotate(-90 {center} {center})"/>')
        offset += share
    return "".join(drawn)


# 每檔基金的 Logo：底色是基金的顏色，圖案用白色。t 是半透明，k 是挖空露出底色。
LOGOS = {
    # 共識擴散：大聲公，一個喊大家都跟
    "SF01": '<g transform="translate(1.5 2.8) scale(.88)"><path class="w" d="M8 19H16V31H8Q5 31 5 28V22Q5 19 8 19Z"/><path '
            'class="w" d="M18 18.6 30 11.2Q33 9.6 33 13V37Q33 40.4 30 38.8L18 31.4Z"/><path class="w" d="M9.5 33H16.5L18.5 '
            '40Q19 42.5 16.5 42.5H14.5Q12.5 42.5 12 40.5Z"/><path class="l" d="M37.5 19.5Q40.5 25 37.5 30.5"/><path '
            'class="l t" d="M42 14.5Q47 25 42 35.5"/></g>',
    # 領先布局：火箭，第一個衝出去
    "SF02": '<g transform="translate(3.2 4.8) scale(.82) rotate(45 24 24)"><path class="w" d="M24 2.5Q33.5 10 33.5 '
            '22V32H14.5V22Q14.5 10 24 2.5Z"/><path class="w" d="M12.5 23V36L7 39V31Q7 26 12.5 23ZM35.5 23V36L41 39V31Q41 '
            '26 35.5 23Z"/><circle class="k" cx="24" cy="18.5" r="4.2"/><path class="t" d="M18.5 34.5H29.5Q29.5 41 24 47 '
            '18.5 41 18.5 34.5Z"/></g>',
    # 連續增持：一直沒熄的火
    "SF03": '<path class="w" d="M25.5 5.5C27 12 37.5 17.5 37.5 29A13.5 13.5 0 0 1 10.5 29C10.5 22.5 14.5 18.5 16.5 14.5 '
            '18.5 16 19.8 18 20.2 20.5 23.8 17 25.8 11.5 25.5 5.5Z"/><path class="k" d="M24.5 24.5C25.5 28 30 29.8 30 '
            '34.2A6 6 0 0 1 18 34.2C18 31.2 19.8 29.8 20.8 28 21.6 28.8 22 29.4 22.2 30.2 23.6 28.8 24.5 26.8 24.5 24.5Z"/>',
    # 逆勢信念：下雨天照樣出門
    "SF04": '<path class="w" d="M24 9.5Q41 10.5 42.5 27 39.5 24 36.3 24T30.2 27Q27 24 24 24T17.8 27Q15 24 11.7 24T5.5 27Q7 '
            '10.5 24 9.5Z"/><rect class="w" x="22.4" y="5.5" width="3.2" height="7" rx="1.6"/><path class="l" d="M24 '
            '24V37.5Q24 41.5 28 41.5T32 37.5"/><path class="l t" d="M12.5 32V37M39 32V35"/>',
    # BOT 綜合策略：機器人，嘴巴的五格是四種方法加上營收
    "SF05": '<path class="l" d="M24 14V9.5"/><circle class="w" cx="24" cy="8.5" r="2.6"/><rect class="w" x="9.5" y="14" width="29" height="24" rx="7"/>'
            '<rect class="w" x="5" y="22" width="3" height="8" rx="1.5"/><rect class="w" x="40" y="22" width="3" height="8" rx="1.5"/>'
            '<circle class="k" cx="18" cy="23" r="2.9"/><circle class="k" cx="30" cy="23" r="2.9"/>'
            + "".join(f'<rect class="k" x="{14.5 + index * 4}" y="30" width="3" height="3.6" rx="1"/>' for index in range(5)),
}


def logo(code):
    return (f'<svg class="sfx-logo {code}" viewBox="0 0 48 48" aria-hidden="true"><rect class="bg" width="48" height="48" rx="13"/>'
            f'{LOGOS[code]}</svg>')


def figure(code):
    """五檔基金各自的看法，一張小圖。規則裡用來說明方法。"""
    if code == "SF01":  # 前 5 天 1 檔在買，近 5 天 3 檔在買
        art = (_dots(14, 1) + _dots(58, 3)
               + '<path class="soft" d="M25 25H45M40 20l5 5-5 5"/>')
    elif code == "SF02":  # 第一個進場的，後面才跟上
        art = ('<path class="soft" d="M12 38C32 38 38 16 62 11"/><circle class="off" cx="37" cy="27" r="4"/>'
               '<circle class="off" cx="50" cy="16" r="4"/><circle class="off" cx="62" cy="11" r="4"/>'
               '<circle class="on" cx="12" cy="38" r="5.5"/><path class="line" d="M12 32V12"/><path class="on" d="M12 11h13l-4 5 4 5H12z"/>')
    elif code == "SF03":  # 五天裡四天在買，最新一天還在買
        art = "".join(f'<rect class="{"on" if height > 6 else "off"}" x="{7 + index * 12.5}" y="{43 - height}" width="8.5" height="{height}" rx="2"/>'
                      for index, height in enumerate((16, 5, 21, 27, 34)))
    elif code == "SF04":  # 股價往下，買盤變大
        art = ('<path class="soft" d="M6 7 20 13 32 11 46 20 66 25"/>'
               + "".join(f'<rect class="on" x="{7 + index * 16}" y="{44 - height}" width="9" height="{height}" rx="2"/>'
                         for index, height in enumerate((5, 9, 13, 16))))
    else:
        etf, revenue = POLICY["composite_weights"]
        art = '<g transform="translate(12 0)">' + _ring(
            [(etf, "c0"), (revenue, "c4")], radius=17, width=9, center=24) + "</g>"
    return f'<svg class="sfx-art {code}" viewBox="0 0 72 48" aria-hidden="true">{art}</svg>'


def _look():
    """怎麼從持股變化裡，扣掉申購帶進來的部分。"""
    return ('<svg class="sfx-pic" viewBox="0 0 290 104" role="img" aria-label="今天比昨天多的持股，扣掉申購帶進來的，剩下才是經理人自己加碼">'
            '<rect class="base" x="8" y="46" width="46" height="38" rx="4"/><rect class="base" x="92" y="46" width="46" height="38" rx="4"/>'
            '<rect class="flow" x="92" y="30" width="46" height="14" rx="3"/><rect class="on" x="92" y="8" width="46" height="20" rx="4"/>'
            '<path class="soft" d="M63 56H82M77 51l5 5-5 5"/><path class="lead" d="M142 18H158M142 37H158M142 65H158"/>'
            '<text class="strong" x="164" y="22">經理人自己加碼</text><text x="164" y="41">申購帶進來的，扣掉</text>'
            '<text x="164" y="69">原本就有的</text><text x="31" y="100" text-anchor="middle">昨天</text>'
            '<text x="115" y="100" text-anchor="middle">今天</text></svg>')


def _scale():
    """信念分數：幾分買、幾分抱、幾分賣。"""
    low, high = POLICY["exit"], POLICY["entry"]
    zones = (("賣出", low, "z-out"), ("續抱", high - low, "z-keep"), ("買進", 100 - high, "z-in"))
    bar = "".join(f'<span class="{name}" style="flex:{width}">{word}</span>' for word, width, name in zones)
    ticks = "".join(f'<i style="left:{value}%">{value}</i>' for value in (low, high))
    return f'<div class="sfx-scale" role="img" aria-label="信念 {high} 分以上買進，{low} 到 {high} 分續抱，低於 {low} 分賣出"><div>{bar}</div><p><i style="left:0">0</i>{ticks}<i style="left:100%">100</i></p></div>'


def _week(any_day):
    days = "".join(f'<span class="{"on" if day == "五" else "now" if any_day else ""}"><b>{day}</b><small>'
                   f'{"調整" if day == "五" else "有新訊號就買" if any_day else "只檢查"}</small></span>' for day in "一二三四五")
    return f'<div class="sfx-week">{days}</div>'


def _stop():
    stop = round(POLICY["stop"] * 100)
    return ('<svg class="sfx-pic" viewBox="0 0 290 84" role="img" '
            f'aria-label="收盤比買進成本低 {stop}% 就賣出"><path class="dash" d="M8 24H206"/><path class="dash warn" d="M8 62H206"/>'
            '<path class="path" d="M8 24 30 15 52 21 76 12 98 30 122 27 146 45 168 43 188 62"/><circle class="sell" cx="188" cy="62" r="5"/>'
            f'<text x="214" y="28">買進成本</text><text class="warn" x="214" y="66">低 {stop}% 就賣</text></svg>')


def _part(word, title, text, *, art="", chips=(), out=False):
    tags = "".join(f"<span>{escape(chip)}</span>" for chip in chips)
    return (f'<div class="sfx-rule"><i>{word}</i><div><b>{escape(title)}</b><p>{escape(text)}</p>{art}'
            + (f'<div class="sfx-tags{" out" if out else ""}">{tags}</div>' if tags else "") + "</div></div>")


def rules(fund=None):
    """規則用圖一步一步畫出來；給基金代碼就只講那一檔的看法。"""
    if fund:
        idea, detail = IDEAS[fund]
        picked = _part("挑", idea, detail, art=f'<div class="sfx-big">{figure(fund)}</div>')
    else:
        rows = "".join(f'<div>{figure(code)}<p><b>{escape(FUNDS[code][0].removesuffix("基金"))}</b><small>{escape(IDEAS[code][1])}</small></p></div>'
                       for code in CODES)
        picked = _part("挑", "五檔基金，五種看法", "同一份資料，每檔各用一種方法打信念分數，滿分 100。",
                       art=f'<div class="sfx-ideas">{rows}</div>')
    lots = f'{POLICY["min_turnover"] / 10_000:,.0f} 萬'
    outs = [f'信念低於 {POLICY["exit"]} 分', "買進的理由消失", f'比成本低 {POLICY["stop"] * 100:.0f}%']
    if fund in (None, "SF02", "SF04"):
        outs.append(("" if fund else "領先、逆勢這兩檔，") + "最多抱約 20 個交易日")
    any_day = fund == "SF02"
    weekly = ("有新訊號當天就買，其他調整等到每週最後一個交易日。" if any_day else
              "每週最後一個交易日才調整，平常只檢查要不要賣。" + ("" if fund else "領先布局例外，有新訊號當天就買。"))
    parts = (
        _part("看", "經理人今天真的買了什麼", "每個交易日 19:00 起，比對台股主動 ETF 前後兩天的持股。", art=_look(),
              chips=("四分之三以上的 ETF 資料到齊才算", "連續 10 天齊全才開始買")),
        picked,
        _part("買", f'信念 {POLICY["entry"]} 分以上才買', "分數越高買越多，沒有夠好的就留現金。", art=_scale(),
              chips=("零股也買", f"平均一天成交 {lots}以上", "波動大的少買", "同產業太擠就少買")),
        _part("換", "一週調整一次", weekly, art=_week(any_day),
              chips=(f'差不到 {POLICY["buffer"] * 100:.0f} 個百分點不動', "用當天收盤價成交", "扣手續費、稅和滑價")),
        _part("賣", "每天檢查，碰到一項就賣", "跌停或停牌賣不掉，就等下一個交易日。", art=_stop(), chips=outs, out=True),
    )
    return f'<div class="sfx-box"><h2>規則</h2>{"".join(parts)}</div>'


def shares(industries, cash):
    """產業由大到小，第 6 名以後併成「其他」，最後放現金。"""
    ordered = sorted(((name, weight) for name, weight in (industries or {}).items() if weight > 0), key=lambda row: -row[1])
    if len(ordered) > 6:
        ordered = ordered[:5] + [("其他產業", sum(weight for _, weight in ordered[5:]))]
    rows = [(name, weight, f"p{index}") for index, (name, weight) in enumerate(ordered)]
    if cash is not None and cash > 0:
        rows.append(("現金", cash, "cash"))
    return rows


def allocation_bar(industries, cash):
    rows = shares(industries, cash)
    label = "、".join(f"{name} {weight:.0%}" for name, weight, _ in rows)
    return ('<span class="sfx-mix" role="img" aria-label="' + escape(label, quote=True) + '">'
            + "".join(f'<i class="{name}" style="flex:{weight:.4f}"></i>' for _, weight, name in rows) + "</span>")


def allocation_ring(industries, cash, count):
    rows = shares(industries, cash)
    held = 1 - (cash or 0)
    ring = _ring([(weight, name) for _, weight, name in rows], radius=50, width=17, center=60, gap=2 if len(rows) > 1 else 0)
    keys = "".join(f'<li><i class="{name}"></i><span>{escape(label)}</span><b>{weight:.1%}</b></li>' for label, weight, name in rows)
    return (f'<div class="sfx-ring"><div><svg viewBox="0 0 120 120" role="img" aria-label="股票 {held:.1%}，現金 {cash or 0:.1%}">{ring}</svg>'
            f'<p><small>股票</small><b>{held:.0%}</b><small>{count or 0:.0f} 檔</small></p></div><ul>{keys}</ul></div>')


def curve(mine, market):
    """頂端走勢線：自己是亮線，0050 是淡線。"""
    values = [value for value in [*mine, *market] if value is not None]
    if len(mine) < 2 or not values:
        return ""
    low, high = min(values), max(values)
    span = (high - low) or 1

    def path(row):
        commands, pen = [], "M"
        for index, value in enumerate(row):
            if value is None:
                pen = "M"
                continue
            commands.append(f"{pen}{index / (len(row) - 1) * 320:.1f} {60 - (value - low) / span * 54:.1f}")
            pen = "L"
        return "".join(commands)
    lines = "".join(f'<path class="{name}" pathLength="1" d="{path(row)}"/>'
                    for name, row in (("market", market), ("mine", mine)) if any(value is not None for value in row))
    return f'<svg class="sfx-curve" viewBox="0 0 320 64" preserveAspectRatio="none" role="img" aria-label="和 0050 的走勢比較">{lines}</svg>'
