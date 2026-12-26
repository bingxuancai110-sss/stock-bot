"""LINE 卡片的外觀：平常會想直接看到的數字都在卡片上，圖表、長清單和分析按按鈕進網頁。

這裡只排版，不抓資料、不碰資料庫；main.py 把數字算好再傳進來。
每張卡同一個骨架：淺藍抬頭（分類＋日期、標題）→ 白底內容（一段一個小標）→ 藍色按鈕。
漲跌只用文字上色（▲紅 ▼綠），不加色框。
"""
INK, SOFT, FAINT = "#10243E", "#52657A", "#8A98A8"
BLUE, MIST, LINE, TRACK = "#2F62A8", "#EAF1FA", "#E6ECF2", "#E3EAF2"
UP, DOWN = "#D93025", "#0B8F55"
MAX_ROWS = 8


def text(value, size="sm", color=INK, **extra):
    return {"type": "text", "text": str(value) if str(value) else "—", "size": size, "color": color, **extra}


def box(contents, layout="vertical", **extra):
    return {"type": "box", "layout": layout, "contents": list(contents), **extra}


def rule(margin="md"):
    return {"type": "separator", "margin": margin, "color": LINE}


def tone(value):
    return FAINT if not value else UP if value > 0 else DOWN


def move(value, digits=2, unit="%"):
    """+1.2 → ▲1.20%；沒有數字就寫「—」，不拿 0 充數。"""
    if value is None:
        return "—"
    if round(value, digits) == 0:
        return f"{0:.{digits}f}{unit}"
    return f"{'▲' if value > 0 else '▼'}{abs(value):,.{digits}f}{unit}"


def price(value):
    if value is None:
        return "—"
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.1f}" if value >= 100 else f"{value:,.2f}"


def link(label, uri, style="primary"):
    if not uri:  # 沒有登入連結 (例如在群組裡) 就不放按鈕
        return None
    return {"type": "button", "style": style, "height": "sm", "action": {"type": "uri", "label": label[:20], "uri": uri},
            **({"color": BLUE} if style != "secondary" else {})}


def say(label, words, style="link"):
    """按下去等於在聊天室打一行字。"""
    return {"type": "button", "style": style, "height": "sm", "action": {"type": "message", "label": label[:20], "text": words},
            **({"color": BLUE} if style != "secondary" else {})}


def card(kind, title, body, buttons=(), when="", size="mega", lead=""):
    """lead：抬頭標題下面一小行，十個字以內，沒有就不放。"""
    head = [text(kind, "xs", BLUE, weight="bold", flex=1)]
    if when:
        head.append(text(when, "xs", FAINT, align="end", flex=0))
    bubble = {"type": "bubble", "size": size,
              "header": box([box(head, "horizontal"), text(title, "xl", weight="bold", wrap=True, margin="sm"), *([text(lead, "sm", SOFT, wrap=True, margin="sm")] if lead else [])],
                            paddingAll="18px", paddingBottom="16px", backgroundColor=MIST),
              "body": box(body, paddingAll="18px", paddingTop="16px", paddingBottom="12px", backgroundColor="#FFFFFF")}
    buttons = [b for b in buttons if b]
    if buttons:
        bubble["footer"] = box(buttons, spacing="xs", paddingAll="18px", paddingTop="4px", paddingBottom="14px", backgroundColor="#FFFFFF")
    return bubble


def note(value, **extra):
    return text(value, "sm", SOFT, wrap=True, **extra)


def fact(label, value, color=INK, first=False):
    return box([text(label, "sm", SOFT, flex=0), text(value, "sm", color, align="end", weight="bold", flex=1, wrap=True)],
               "horizontal", spacing="md", margin="none" if first else "md")


def bar(share, color=BLUE, height="6px"):
    share = max(0.0, min(100.0, float(share or 0)))
    return box([box([], width=f"{share:.0f}%", height=height, backgroundColor=color, cornerRadius="3px")] if share >= 1 else [text(" ", "xxs")],
               height=height, backgroundColor=TRACK, cornerRadius="3px", margin="sm")


def cells(pairs, columns=3):
    """小字標題在上、數字在下，一列幾格；pairs：[(標題, 數字, 顏色, 說明)]，說明是數字下面的小字；沒數字的那格不留。"""
    pairs = [pair for pair in pairs if pair[1] not in (None, "", "—")]
    rows = []
    for start in range(0, len(pairs), columns):
        line = pairs[start:start + columns]
        hinted = any(len(pair) > 3 and pair[3] for pair in line)
        line = [box([text(label, "xs", FAINT), text(value, "sm", rest[0] if rest else INK, weight="bold", margin="xs", adjustMode="shrink-to-fit")]
                    + ([text(rest[1] if len(rest) > 1 and rest[1] else " ", "xxs", SOFT, margin="xs", adjustMode="shrink-to-fit")] if hinted else []), flex=1) for label, value, *rest in line]
        rows.append(box(line + [box([], flex=1) for _ in range(columns - len(line))], "horizontal", spacing="sm", margin="lg"))
    return rows


def section(title, *body, side=""):
    """一段內容：細線、小標題（右邊可以放單位或日期）、內容；沒內容整段不畫。"""
    body = [part for part in body if part]
    if not body:
        return []
    top = [text(title, "xs", BLUE, weight="bold", flex=1)] + ([text(side, "xxs", FAINT, align="end", flex=0, gravity="center")] if side else [])
    return [rule("xl"), box(top, "horizontal", margin="lg"), *body]


def table(heads, rows):
    """第一欄是名稱，後面每欄靠右；rows：[[名稱, (字, 顏色), …]]"""
    out = [box([text(" ", "xxs", flex=2)] + [text(name, "xxs", FAINT, align="end", flex=3) for name in heads], "horizontal", margin="sm")]
    for name, *values in rows:
        out.append(box([text(name, "sm", SOFT, flex=2)] + [text(value, "sm", color, weight="bold", align="end", flex=3) for value, color in values], "horizontal", margin="md"))
    return out


def lots(value):
    return ("—", FAINT) if value is None else (f"{value:+,.0f}" if value else "0", tone(value))


def money(value):
    return "—" if value is None else f"{value:+,.0f}" if value else "0"


def stock_row(name, code, right, color=INK, under="", first=False, middle=""):
    """一檔兩行：股名代號、（現價）、漲跌；下面一行小字。"""
    top = [box([text(name, "md", weight="bold", flex=0), text(code, "xs", FAINT, flex=1, gravity="bottom", margin="sm")], "horizontal", flex=6)]
    if middle:
        top.append(text(middle, "sm", INK, align="end", gravity="center", flex=3))
    top.append(text(right, "sm", color, weight="bold", align="end", gravity="center", flex=4))
    parts = [box(top, "horizontal", spacing="xs")]
    if under:
        parts.append(text(under, "xs", SOFT, wrap=True, margin="xs"))
    return box(parts, margin="none" if first else "lg")


def more(total, shown, unit="檔"):
    return [text(f"還有 {total - shown} {unit}", "xs", FAINT, margin="lg")] if total > shown else []


def between(low, high, now):
    """支撐和壓力之間的位置：一條橫線加一個點。"""
    if not low or not high or not now or high <= low:
        return []
    spot = max(2, min(98, round((now - low) / (high - low) * 100)))
    track = box([box([], flex=spot, height="4px", backgroundColor=BLUE, cornerRadius="2px"),
                 box([], width="12px", height="12px", cornerRadius="6px", backgroundColor=BLUE),
                 box([], flex=100 - spot, height="4px", backgroundColor=TRACK, cornerRadius="2px")],
                "horizontal", alignItems="center", margin="xl")
    side = lambda label, value, away, **extra: box([text(f"{label} {price(value)}", "xs", SOFT, **extra), text(f"差 {max(0, away) * 100:.1f}%", "xxs", FAINT, margin="xs", **extra)], flex=1)
    ends = box([side("支撐", low, 1 - low / now), side("壓力", high, high / now - 1, align="end")], "horizontal", margin="sm")
    return [track, ends]


def quote_head(now, change, pct):
    return box([text(price(now), "3xl", weight="bold", flex=0),
                box([text(f"{move(change, 2, '')}" if change is not None else " ", "sm", tone(change), weight="bold"),
                     text(move(pct), "sm", tone(pct), weight="bold")], flex=1, margin="lg", justifyContent="center")], "horizontal")


def day_cells(quote):
    """開高低、成交量、均線；價格和昨收比，高的紅、低的綠，沒資料的格子不留。"""
    prev = quote.get("prev")
    shade = lambda value: INK if not value or not prev else tone(value - prev) if value != prev else INK
    pairs = [(label, price(quote.get(key)), shade(quote.get(key))) for label, key in (("開盤", "open"), ("最高", "high"), ("最低", "low"))]
    now, ratio = quote.get("now"), quote.get("ratio")
    away = lambda key: move((now / quote[key] - 1) * 100, 1) if now and quote.get(key) else ""
    pairs += [("成交量", f"{quote['volume']:,.0f} 張" if quote.get("volume") else "", INK, f"{ratio:.1f} 倍" if ratio else ""), ("月線", price(quote.get("ma20")), INK, away("ma20")), ("季線", price(quote.get("ma60")), INK, away("ma60"))]
    return cells(pairs)


def spans(rows):
    """一排期間漲跌：[(1 週, 2.1, 大盤同期 0.8)]"""
    return cells([(label, move(value, 1), tone(value), move(market[0], 1) if market and market[0] is not None else "") for label, value, *market in rows if value is not None], 4)


def mine(held):
    """我的部位：股數、成本、損益；沒買就不畫。held：shares cost profit profit_pct"""
    if not held:
        return []
    return section("我買的", *cells([("股數", f"{held['shares']:,.0f} 股"), ("成本", price(held["cost"])),
                                   ("賺賠", f"{money(held['profit'])}", tone(held["profit"]))]), side=move(held.get("profit_pct")))


# ───────── 查詢 ─────────

def stock(name, code, now, change, pct, *, quote=None, support=None, resistance=None, trend=(), parties=(), basics=(), chips=(), news_rows=(),
          held=None, url=None, when="", watched=False, industry="", lead="", flow_day="今天"):
    """兩張左右滑：行情一張、公司和籌碼一張。沒資料的段落不畫，第二張全空就只回一張。

    trend：[(1 週, 漲跌%)]；parties：[(外資, 今天張數, 近 10 日張數, 連幾天)]；basics、chips：[(標題, 字, 顏色)]。
    flow_day：法人資料是哪一天，今天的還沒公布就寫日期。
    """
    kind = industry or "個股"
    first = [quote_head(now, change, pct), *day_cells({"now": now, **(quote or {})}), *between(support, resistance, now)]
    first += section("近期表現", *spans(trend), side="下排是大盤") + mine(held)
    second = section("法人買賣", *(table([flow_day, "近 10 日", "連續"], [[who, lots(today), lots(total), run_text(run)] for who, today, total, run in parties]) if parties else []), side="張")
    second += section("基本面", *cells(basics)) + section("籌碼", *cells(chips))
    second += section("新聞", *[headline(*row) for row in news_rows[:2]])
    buttons = [url and link("看 K 線和完整分析", url), None if watched else say("加入自選", f"加 {code}")]
    cards = [card(kind, f"{name} {code}", first, buttons, when, lead=lead)]
    if second:
        cards.append(card("公司和籌碼", f"{name} {code}", [{**second[1], "margin": "none"}, *second[2:]], (), when))
    return cards


def run_text(days):
    """連續買賣天數：3 → 買 3 天，-2 → 賣 2 天"""
    return (f"{'買' if days > 0 else '賣'} {abs(days)} 天", tone(days)) if days else ("—", FAINT)


def deck(cards):
    """好幾張左右滑；只有一張就直接是那一張。"""
    return cards[0] if len(cards) == 1 else {"type": "carousel", "contents": cards}


def etf(name, code, now, change, pct, *, quote=None, trend=(), facts=(), dividends=(), held=None, url=None, when="", watched=False, lead=""):
    """facts：[(類型, 高股息)]；dividends：[(日期, 金額)]，最近的在前。"""
    body = [quote_head(now, change, pct), *day_cells({"now": now, **(quote or {})})]
    body += section("近期表現", *spans(trend), side="下排是大盤") + section("這檔 ETF", *[fact(*pair) for pair in facts])
    body += section("最近配息", *[fact(day, amount) for day, amount in dividends[:2]], side="每股") + mine(held)
    return card("ETF", f"{name} {code}", body, [url and link("看完整分析", url), None if watched else say("加入自選", f"加 {code}")], when, lead=lead)


def watchlist(rows, total, url=None, when="", up=0, down=0, lead=""):
    """rows：[(股名, 代號, 現價, 漲跌%, 下面一行, 支撐, 壓力)]，漲跌大的在前。"""
    body = []
    for i, (name, code, now, pct, under, low, high) in enumerate(rows[:MAX_ROWS]):
        levels = [f"{label} {price(value)}" for label, value in (("支撐", low), ("壓力", high)) if value]
        row = stock_row(name, code, move(pct), tone(pct), "　".join(part for part in (under, *levels) if part), not i, price(now))
        body.append(row)
    return card("自選股", f"{total} 檔，{up} 漲 {down} 跌", body + more(total, len(rows[:MAX_ROWS])), [url and link("打開自選股", url)], when, lead=lead)


def holdings(summary, rows, total, url=None, when="", lead=""):
    """summary：value day_profit day_pct profit profit_pct cash up down market_pct day_word notes[(股名, 幾個字)]；
    rows：[{name code pct shares cost now profit profit_pct}]，市值大的在前。"""
    body = [text(summary.get("day_word") or "今天", "xs", FAINT),
            box([text(money(summary["day_profit"]), "xxl", tone(summary["day_profit"]), weight="bold", flex=0),
                 text(move(summary["day_pct"]), "sm", tone(summary["day_pct"]), weight="bold", gravity="bottom", margin="md", flex=1)], "horizontal"),
            *cells([("總市值", "" if summary["value"] is None else f"{summary['value']:,.0f}"), ("總賺賠", money(summary["profit"]), tone(summary["profit"])), ("報酬率", move(summary["profit_pct"]), tone(summary["profit_pct"])),
                    ("現金", f"{summary['cash']:,.0f}" if summary.get("cash") is not None else ""), ("大盤", move(summary.get("market_pct")), tone(summary.get("market_pct")))])]
    lines = []
    for row in rows[:MAX_ROWS]:
        lines.append(box([
            box([box([text(row["name"], "md", weight="bold", flex=0), text(row["code"], "xs", FAINT, flex=1, gravity="bottom", margin="sm")], "horizontal", flex=6),
                 text(price(row["now"]), "sm", align="end", gravity="center", flex=3), text(move(row["pct"]), "sm", tone(row["pct"]), weight="bold", align="end", gravity="center", flex=3)], "horizontal"),
            box([text(f"{row['shares']:,.0f} 股　成本 {price(row['cost'])}", "xs", SOFT, flex=6), text(f"{money(row['profit'])}　{move(row['profit_pct'], 1)}", "xs", tone(row["profit"]), align="end", flex=6)], "horizontal", margin="xs")], margin="lg"))
    return card("我的持股", f"{total} 檔，{summary['up']} 漲 {summary['down']} 跌", body + section("要留意", *[fact(*pair) for pair in summary.get("notes", ())[:3]]) + section("每一檔", *lines, side="總賺賠") + more(total, len(rows[:MAX_ROWS])), [url and link("打開持股頁", url)], when, lead=lead)


def shared_portfolio(owner, rows, cash=None, logs=(), url=None, when="", lead=""):
    """rows：[(股名, 代號, 占比%, 漲跌%)]，占比大的在前。公開給別人看的，沒有股數和金額。"""
    body = []
    for i, (name, code, weight, pct) in enumerate(rows[:10]):
        body.append(box([box([text(name, "sm", weight="bold", flex=0), text(code, "xs", FAINT, flex=4, gravity="bottom", margin="sm"), text(move(pct), "sm", tone(pct), weight="bold", align="end", flex=3),
                              text(f"{weight:.1f}%" if weight is not None else "—", "sm", align="end", flex=2)], "horizontal"), bar(weight)],
                        margin="none" if not i else "md"))
    if cash is not None:
        body.append(box([box([text("現金", "sm", weight="bold", flex=1), text(f"{cash:.1f}%", "sm", align="end", flex=1)], "horizontal"), bar(cash, FAINT)], margin="md"))
    body += more(len(rows), len(rows[:10]))
    return card("公開持股", f"{owner}的持股", body + section("最近操作", *[fact(what, who) for what, who in logs[:4]]), [url and link("打開台股 BOT", url)], when, lead=lead)


# ───────── 市場 ─────────

def morning(indexes, stocks=(), risks=(), night=None, events=(), plan=(), news_rows=(), url=None, when="", lead=""):
    """indexes、stocks、risks：[(名稱, 價位, 漲跌%)]；night：(台指期夜盤點數, 漲跌%)；plan：大盤加減碼的幾行字；news_rows：[(標題, 連結, 媒體)]"""
    line = lambda label, value, pct: box([text(label, "sm", weight="bold", flex=5), text(value, "sm", SOFT, align="end", flex=4), text(move(pct), "sm", tone(pct), weight="bold", align="end", flex=3)], "horizontal", margin="md")
    body = [line(*row) for row in indexes] or [note("昨夜美股資料還沒到齊")]
    if indexes:
        body[0]["margin"] = "none"
    if night:
        body.append(line("台指期夜盤", *night))
    body += section("美股個股", *cells([(name, move(pct), tone(pct)) for name, _, pct in stocks[:3]]))
    body += section("利率、恐慌和油價", *cells([(name, value) for name, value, _ in risks[:3]]))
    body += section("今天留意", *[text(value, "sm", wrap=True, maxLines=2, margin="md") for value in events[:5]])
    body += section("大盤加減碼", *[text(value, "sm", INK if not i else SOFT, wrap=True, margin="md" if not i else "xs", **({"weight": "bold"} if not i else {})) for i, value in enumerate(plan[:2])])
    body += section("總經新聞", *[headline(*row) for row in news_rows[:2]])
    return card("盤前", "昨夜美股", body, [url and link("看今天的盤前", url)], when, lead=lead)


def headline(title, uri=None, source=""):
    item = box([text(title, "sm", wrap=True, maxLines=2), *([text(source, "xxs", FAINT, margin="xs")] if source else [])], margin="md")
    return {**item, "action": {"type": "uri", "label": "看原文", "uri": uri}} if uri else item


def recap(close, points, pct, *, quote=(), flows=(), remark="", breadth=None, others=(), pulls=(), buys=(), sells=(), url=None, when="", lead=""):
    """flows：[(外資, 億, 連買幾天)]；breadth：(漲幾家, 平幾家, 跌幾家)；buys、sells：[(股名, 張數)]；
    others：[(外資台指期, 字, 顏色)]；pulls：[(股名, 影響幾點)]"""
    body = [quote_head(close, points, pct), *cells(quote)]
    if breadth:
        up, flat, down = breadth
        whole = max(up + flat + down, 1)
        body += [box([text(f"漲 {up:,} 家", "xs", UP, flex=1), text(f"平 {flat:,}", "xs", FAINT, align="center", flex=1), text(f"跌 {down:,} 家", "xs", DOWN, align="end", flex=1)], "horizontal", margin="xl"),
                 box([box([], flex=max(1, round(n / whole * 100)), backgroundColor=c, height="6px") for n, c in ((up, UP), (flat, TRACK), (down, DOWN))], "horizontal", cornerRadius="3px", margin="sm")]
    party = [(label, f"{'買' if value > 0 else '賣'} {abs(value):,.1f} 億", tone(value), *hint) for label, value, *hint in flows]
    body += section("三大法人", *(cells(party + list(others)) or [remark and note(remark, margin="md")]))
    column = lambda label, rows, color: box([text(label, "xs", FAINT)] + [box([text(name, "sm", weight="bold", flex=3), text(f"{abs(n):,.0f}", "xs", color, align="end", gravity="center", flex=3)], "horizontal", margin="sm") for name, n in rows[:3]], flex=1)
    if pulls:
        body += section("拉抬和拖累大盤", *cells([(name, f"{points:+.0f} 點", tone(points)) for name, points in pulls[:6]]), side="估算")
    if buys or sells:
        body += section("法人買賣最多", box([column("買超", buys, UP), column("賣超", sells, DOWN)], "horizontal", spacing="xl", margin="md"), side="張")
    return card("收盤", "加權指數", body, [url and link("看今天的重點", url)], when, lead=lead)


def news(rows, total, url=None, when="", lead=""):
    """rows：[(股名, 標題, 連結, 媒體和時間, 今天漲跌%)]"""
    body = []
    for i, (name, title, uri, source, pct) in enumerate(rows[:8]):
        item = box([box([text(name, "xs", BLUE, weight="bold", flex=0), text(move(pct), "xs", tone(pct), margin="md", flex=1), text(source, "xxs", FAINT, align="end", flex=1)], "horizontal"), text(title, "sm", wrap=True, maxLines=2, margin="xs")], margin="none" if not i else "lg")
        body.append({**item, "action": {"type": "uri", "label": "看原文", "uri": uri}} if uri else item)
    return card("新聞", "自選股新聞", body + more(total, len(rows[:8]), "則"), [url and link("看每檔的公告和新聞", url)], when, lead=lead)


def ranked_bars(rows, top):
    return [box([box([text(name, "sm", weight="bold", flex=0), text(who[0] if who else " ", "xs", FAINT, gravity="center", margin="md", flex=1), text(move(v), "sm", tone(v), weight="bold", align="end", flex=0)], "horizontal"),
                 bar(abs(v) / top * 100, tone(v))], margin="md") for name, v, *who in rows]


def industry(strong, weak, url=None, when="", lead=""):
    """strong、weak：[(產業, 漲跌%, 帶頭的股票)]"""
    top = max([abs(v) for _, v, *_who in list(strong) + list(weak)] or [1]) or 1
    body = []
    for label, rows in (("漲最多", strong[:5]), ("跌最多", weak[:5])):
        if rows:
            body += [text(label, "xs", BLUE, weight="bold", margin="xl" if body else "none")] + ranked_bars(rows, top)
    return card("產業地圖", "資金往哪裡去", body or [note("今天的產業資料還沒整理好")], [url and link("打開產業地圖", url), say("找概念股", "概念股")], when, lead=lead)


def concept(name, pct, rows, total, url=None, when="", facts=(), lead=""):
    """rows：[(股名, 代號, 漲跌%, 現價, 下面一行)]，漲多的在前；facts 是整組的數字。"""
    body = [box([text("整組漲跌", "sm", SOFT, flex=0, gravity="bottom"), text(move(pct), "xxl", tone(pct), weight="bold", align="end")], "horizontal"), *cells(facts)]
    body += section("成分股", *[stock_row(n, c, move(v), tone(v), under, middle=price(now)) for n, c, v, now, under in rows[:MAX_ROWS]], side=f"共 {total} 檔") + more(total, len(rows[:MAX_ROWS]))
    return card("概念股", name, body, [url and link("看全部成分股", url)], when, lead=lead)


def calendar(days, events, url=None, title="接下來的大事", lead=""):
    """days：[(日, 有沒有開盤, 有沒有事件, 是不是今天)]，從星期一開始排、7 天一列；events：[(日期, 時間, 名稱)]"""
    def cell(day, is_open, busy, today):
        return box([text(day, "sm", "#FFFFFF" if today else INK if is_open else FAINT, align="center", weight="bold"),
                    text("●" if busy else "休" if not is_open else " ", "xxs", "#FFFFFF" if today else BLUE if busy else FAINT, align="center")],
                   flex=1, paddingTop="5px", paddingBottom="3px", cornerRadius="8px", **({"backgroundColor": BLUE} if today else {}))
    body = [box([text(week, "xxs", FAINT, align="center", flex=1) for week in "一二三四五六日"], "horizontal", spacing="xs")]
    body += [box([cell(*day) for day in days[i:i + 7]], "horizontal", spacing="xs", margin="sm") for i in range(0, len(days), 7)]
    body += section("日程", *([box([text(day, "sm", BLUE, weight="bold", flex=0), text(what, "sm", wrap=True, flex=1, margin="lg"), *([text(clock, "xs", FAINT, align="end", flex=0, gravity="center")] if clock else [])],
                               "horizontal", margin="md") for day, clock, what in events[:6]] or [note("最近沒有排定的大事", margin="md")]))
    return card("行事曆", title, body, [url and link("看整個月", url)], lead=lead)


# ───────── 選股 ─────────

def picks(title, groups, *, url=None, when="", others=(), empty="目前沒有符合條件的股票", label="看完整名單", lead=""):
    """groups：[(小標, 右邊的說明, [(股名, 代號, 右邊的字, 顏色, 下面一行, 現價)])]；只有一組時小標可以空白。"""
    body = []
    for name, side, rows in groups:
        lines = [stock_row(n, c, right, color, under, middle=now) for n, c, right, color, under, now in rows]
        if lines and not name:
            lines[0]["margin"] = "none"
        if name and lines:
            part = section(name, *lines, side=side)
            body += part if body else [{**part[1], "margin": "none"}, *part[2:]]
        else:
            body += lines
    body = body or [note(empty)]
    if others:
        body += [rule("xl"), box([say(name, words) for name, words in others[:3]], "horizontal", margin="sm")]
    return card("選股", title, body, [url and link(label, url)], when, lead=lead)


# ───────── 提醒 ─────────

def alert(title, body, url=None, label="打開看 K 線", kind="提醒", when="", facts=(), buttons=(), lead=""):
    """facts：[(標題, 數字, 顏色)]，例如現價、今天漲跌、支撐、成本。"""
    lines = [line.strip() for line in str(body).splitlines() if line.strip()]
    content = [text(line, "sm" if i else "md", SOFT if i else INK, wrap=True, margin="sm" if i else "none") for i, line in enumerate(lines[:8])] or [note("點下面看內容")]
    if facts:
        content += [rule("lg"), *cells(facts)]
    return card(kind, title, content, [url and link(label, url), *buttons], when, lead=lead)


# ───────── 入口與設定 ─────────

def menu(groups, icon, url=None, admin=None):
    """groups：[(小標, [(按鈕字, 送出的指令, 圖示名)])]，一列四格；icon(圖示名) 回圖片網址。"""
    def tile(label, words, name):
        return box([box([{"type": "image", "url": icon(name), "size": "28px", "aspectRatio": "1:1", "aspectMode": "fit"}], width="52px", height="52px", cornerRadius="16px", backgroundColor=MIST,
                        justifyContent="center", alignItems="center"), text(label, "xs", INK, align="center", weight="bold", margin="sm")],
                   flex=1, alignItems="center", action={"type": "message", "label": label, "text": words})
    body = []
    for name, tiles in groups:
        body += [text(name, "xs", BLUE, weight="bold", margin="xl" if body else "none"), box([tile(*item) for item in tiles] + [box([], flex=1)] * (4 - len(tiles)), "horizontal", margin="md")]
    body.append(box([text("直接打字也可以", "sm", weight="bold"), *[box([text(words, "sm", BLUE, weight="bold", flex=4), text(hint, "sm", SOFT, flex=6)], "horizontal", margin="sm")
                     for words, hint in (("2330", "查一檔股票"), ("加 2330", "加進自選股"), ("刪 2330", "從自選股拿掉"), ("#散熱", "找概念股"))]],
                    margin="xl", paddingAll="14px", cornerRadius="12px", backgroundColor=MIST))
    return card("選單", "台股 BOT", body, [url and link("打開網頁", url), admin and link("管理後台", admin, "secondary")])


def postback(label, data, style="primary"):
    return {"type": "button", "style": style, "height": "sm", "action": {"type": "postback", "label": label[:20], "data": data, "displayText": label},
            **({"color": BLUE} if style != "secondary" else {})}


def message(kind, title, lines, buttons=()):
    """一兩句話的小卡：加自選、設定、綁定、登入、測試通知。"""
    return card(kind, title, [note(line, margin="none" if not i else "md") for i, line in enumerate(lines)], buttons)


def settings(rows, url=None, remark=""):
    """rows：[(名稱, 狀態文字, 有沒有開)]"""
    return card("設定", "LINE 通知", [fact(name, state, BLUE if on else FAINT, first=not i) for i, (name, state, on) in enumerate(rows)] + ([rule("lg"), note(remark, margin="lg")] if remark else []),
                [url and link("到網頁調整", url), say("傳一則測試通知", "測試通知")])
