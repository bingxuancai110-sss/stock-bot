"""LINE 回覆內容：持股、自選、解盤、籌碼、個股。"""
import html
import line_cards
import os
import re
import requests
import time
from background_jobs import run_in_background
from company_stores import _chip_store, _company_cached, _exdiv_schedule, _issued_shares
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from etf_info import _parse_history_date, get_etf_metadata
from etf_rankings import _etf_recent_distribution_records, _history_from_quote, _market_return_for_window
from flask import abort, request
from fugle_quotes import _fugle_background_service
from futures_snapshot import _futures_live_or_snapshot
from home_cards import _bar_rows, _home_watch_payload, _morning_bubble_visible
from home_quotes import _home_market_suffix_map
from industry_pages import _industry_map_store
from institutional_flows import (
    _HotRankDayStore, _t86_cache, build_chips_payload, fetch_institutional_data, get_cumulative_net_buy,
)
from leaderboard_data import _build_current_month_board, build_leaderboard
from line_links import _line_card, _line_full_web_url, _line_page_url, _uses_app_push_only
from linebot.models import FlexSendMessage, TextSendMessage
from market_index import fetch_institutional_total, fetch_taiex_summary, fetch_taifex_night_summary
from monthly_revenue import fetch_monthly_revenue
from pick_records import _load_persisted_screener_snapshot, _radar_rule_picks
from position_history import _position_change_journal_status
from position_records import _filter_voided_same_day_logs, _position_change_date, get_position_change_logs
from positions_store import get_positions, merge_positions
from premarket_changes import _morning_ma20_brief, build_today_attention_push
from price_history import _daily_bars, _fetch_taiex_history
from push_service import _push_line_with_retry
from review_pages import _calendar_events_between, _line_dividend_text, _line_try, _my_calendar_events
from screener_engine import (
    RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS, SCREENER_CACHE_SECONDS, _load_recent_live_radar_snapshot,
    _radar_live_cache_is_fresh, _screener_cache, _screener_snapshot_is_recent,
    _start_screener_background_refresh,
)
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_news import (
    _morning_macro_cache, _morning_macro_cache_lock, _news_company_names, _valid_news_uri,
    fetch_stock_news,
)
from stock_pages import _financial_store, _inst_history_rows_many, _revenue_history_rows
from stock_quotes import (
    _fetch_twse_mis_quotes, get_industry_map, get_realtime_stock, get_realtime_stocks_bulk, industry_name,
    normalize_code, short_company_name, stock_display_name,
)
from stock_scores import fmt_resistance, fmt_support
from stock_valuation import fetch_valuation
from trade_charts import _positions_fee_settings, net_profit
from trade_fees import is_etf
from tw_calendar import (
    _is_taiwan_intraday_window, _taiwan_post_close, _twse_calendar_day_info, is_twse_trading_day,
    taiwan_now, taiwan_today,
)
from user_accounts import get_notify_users, get_portfolio_cash, get_user_watchlist, is_user_quiet_hours
from watch_tags import _SwingStore
from web_app import app
from world_quotes import BRIEF_INDICES, BRIEF_MACRO, BRIEF_STOCKS, fetch_quotes_bulk



def _line_external_browser_url(url):
    """LINE URI action: force normal external browser instead of LINE in-app browser."""
    if not url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}openExternalBrowser=1"


def build_holdings_text(uid, limit=4800):
    """
    把持股整理成純文字，供使用者複製後貼給其他 AI 檢視。

    為什麼是純文字而不是 Flex 卡片：卡片是圖形介面，複製不了內容。
    這個功能的用途就是「拿出去給別人／別的工具讀」，格式必須可複製。

    欄位用空白分隔而不是 CSV 的逗號——股價本來就有千分位逗號，
    兩者混在一起 AI 反而容易切錯欄。

    刻意不放黑馬／雷達分數與套牢籌碼比例：
    那是本專案自己的評分邏輯與估算值，外部 AI 無從判斷怎麼解讀，
    放進去只會被當成客觀指標，反而誤導。
    """
    positions = merge_positions(get_positions(uid))
    if not positions:
        return "目前沒有持股資料。到網頁的持股頁新增之後再試一次。"

    codes = [p["code"] for p in positions]
    prices = get_realtime_stocks_bulk(codes, workers=12, rng="3mo") or {}
    inst = fetch_institutional_data() or {}
    rev = fetch_monthly_revenue() or {}
    val = fetch_valuation() or {}
    ind_map = get_industry_map() or {}
    cum_map = {}
    try:
        cum_map = {c: (cl, bd) for c, _n, cl, bd
                   in (get_cumulative_net_buy(days=10, top_n=len(codes) * 3,
                                              codes=codes) or [])}
    except Exception as exc:
        print(f"⚠️ 持股匯出取法人資料失敗: {exc}")

    # 最近一次操作：從操作日誌取每檔最新一筆
    last_action = {}
    try:
        for log in (get_position_change_logs(uid, limit=2000) or []):
            code = str(log.get("code") or "").strip()
            d = log.get("trade_date")
            if not code or not d:
                continue
            cur = last_action.get(code)
            if cur is None or d > cur[0]:
                label, _cls = _position_change_journal_status(log)
                last_action[code] = (d, label, int(log.get("shares_delta") or 0))
    except Exception as exc:
        print(f"⚠️ 持股匯出取操作日誌失敗: {exc}")

    total_value = 0.0
    total_cost = 0.0
    enriched = []
    for p in positions:
        code = p["code"]
        q = prices.get(code) or {}
        px = q.get("close")
        sh = int(p["shares"])
        cost = float(p["cost"])
        value = (px * sh) if px else None
        if value:
            total_value += value
        total_cost += cost * sh
        enriched.append((p, q, px, sh, cost, value))

    total_pl = total_value - total_cost if total_value else None
    lines = [f"台股持股　{taiwan_today().strftime('%Y/%m/%d')}"]
    if total_value:
        pct = (total_pl / total_cost * 100) if total_cost else 0
        lines.append(f"總市值 {total_value:,.0f}　成本 {total_cost:,.0f}　"
                     f"未實現 {total_pl:+,.0f}（{pct:+.2f}%）　{len(positions)} 檔")
    lines.append("")

    enriched.sort(key=lambda x: -(x[5] or 0))
    for p, q, px, sh, cost, value in enriched:
        code = p["code"]
        name = stock_display_name(code, inst)
        # get_industry_map 回的是產業「代碼」（例如 27、28），要轉成中文。
        # 專案其他地方都是這樣做的（長度 ≤3 才轉，否則已經是名稱），
        # 這裡先前直接印代碼，輸出就變成「光聖｜27」。
        raw_ind = ind_map.get(code)
        industry = (industry_name(raw_ind) if raw_ind and len(str(raw_ind)) <= 3
                    else (str(raw_ind) if raw_ind else "產業未分類"))
        lines.append(f"{code} {name}｜{industry}")
        if px:
            pl = (px - cost) * sh
            pl_pct = (px / cost - 1) * 100 if cost else 0
            weight = (value / total_value * 100) if total_value else 0
            lines.append(f"  {sh:,}股 成本{cost:,.2f} 現價{px:,.2f}")
            lines.append(f"  損益 {pl:+,.0f}（{pl_pct:+.1f}%）"
                         f" 權重 {weight:.1f}%"
                         + (f" 持有 {(taiwan_today() - p['bought_on']).days}天"
                            if p.get("bought_on") else ""))
        else:
            lines.append(f"  {sh:,}股 成本{cost:,.2f} 現價查無資料")

        # 基本面與籌碼：缺值就整段不寫，不要填 0 或「無」造成誤讀
        facts = []
        pe = (val.get(code) or {}).get("pe")
        if pe:
            facts.append(f"PE {pe:.1f}")
        yoy = (rev.get(code) or {}).get("yoy_pct")
        if yoy is not None:
            facts.append(f"營收年增 {yoy:+.1f}%")
        cl, _bd = cum_map.get(code, (None, None))
        if cl is not None:
            facts.append(f"法人十日 {int(cl):+,}張")
        if facts:
            lines.append("  " + " ".join(facts))

        pos60 = q.get("pos_vs_60d_high")
        if pos60 is not None:
            lines.append(f"  距60日高 {pos60:+.1f}%")

        # 除權提醒：股價已因配股下跌、但股數還沒更新時，損益會顯示成大幅虧損。
        # 不標的話，貼給其他 AI 分析會被當成真的虧了六成
        # （實例：緯穎成本 6,178、現價 2,340，比值 2.64，是 1 股配股後的結果）。
        if px and cost and cost / px >= 1.4:
            lines.append("  ⚠ 成本約為現價的 %.1f 倍，可能是除權配股後股數尚未更新，"
                         "此處損益不代表實際虧損" % (cost / px))

        act = last_action.get(code)
        if act:
            d, label, delta = act
            lines.append(f"  最近 {d.strftime('%m/%d')} {label} {abs(delta):,}股")
        lines.append("")

    lines.append("以上為個人輸入之持股整理，不構成投資建議。")
    out = "\n".join(lines).rstrip()

    # LINE 單則訊息上限 5000 字。超過會被整則拒收（不是截斷），
    # 所以這裡自己截，並明確告訴使用者少了幾檔——
    # 悄悄少掉幾檔比講出來危險，貼給別人分析時會漏掉部位。網頁複製沒有這個上限 (limit=None)。
    if limit and len(out) > limit:
        keep, used = [], 0
        for block in out.split("\n\n"):
            if used + len(block) > limit - 200:
                break
            keep.append(block)
            used += len(block) + 2
        shown = max(0, len(keep) - 1)
        out = ("\n\n".join(keep)
               + f"\n\n（訊息長度上限，僅列出前 {shown} 檔，共 {len(positions)} 檔。"
                 f"完整清單請到網頁的持股頁查看。）")
    return out


def _line_feature_web_url(user_id, feature, base_url=None, code=None):
    routes={
        "positions":("/web/stocks",{}),
        "positions_export":("/web/positions",{}),
        "quote":("/web/stock",{"code":normalize_code(code or "")}),
        "etf":("/web/stock-analysis",{"code":normalize_code(code or "")}),
        "news":("/web/stocks",{}),
        "premarket":("/web/premarket",{}),
        "debrief":("/web/portfolio",{}),
        "chips":("/web/workbench",{"tab":"籌碼"}),
        "swing":("/web/workbench",{"tab":"波段"}),
        "radar":("/web/workbench",{"tab":"雷達"}),
        "home":("/web/portfolio",{}),
        "leaderboard":("/web/leaderboard",{}),
    }
    target,params=routes.get(str(feature or ""),("/web/portfolio",{}))
    params={k:v for k,v in params.items() if v not in (None,"")}
    return _line_full_web_url(user_id,base_url,target,params)


def _line_quote_day(quote):
    """報價是哪一天的 (YYYYMMDD)；沒有日期或日期在未來都回空字串，不猜。"""
    day = re.sub(r"\D", "", str((quote or {}).get("close_date") or ""))[:8]
    return day if len(day) == 8 and day <= taiwan_today().strftime("%Y%m%d") else ""


def _line_short_day(day):
    """20261225 或 2026-12-25 → 12/25；看不懂就空白。"""
    digits = re.sub(r"\D", "", str(day or ""))[:8]
    return f"{int(digits[4:6])}/{int(digits[6:])}" if len(digits) == 8 else ""


def _line_day_label(day):
    """卡片右上角的日期：盤中寫時間，其他時候寫哪一天收盤，不把舊價說成今天。"""
    label = _line_short_day(day)
    if not label:
        return ""
    if day == taiwan_today().strftime("%Y%m%d") and _is_taiwan_intraday_window():
        return f"{label} {taiwan_now().strftime('%H:%M')}"
    return label + " 收盤"


def _line_moves(codes, prices):
    """每檔的 (代號, 現價, 漲跌%)，和整批最新是哪一天；不是那一天的報價不寫漲跌。"""
    days = {code: _line_quote_day(prices.get(code)) for code in codes}
    newest = max(days.values(), default="")
    rows = []
    for code in codes:
        quote = prices.get(code) or {}
        try:
            now, pct = float(quote.get("close") or quote.get("price") or 0) or None, quote.get("pct")
            pct = float(pct) if pct is not None and newest and days[code] == newest else None
        except (TypeError, ValueError):
            now, pct = None, None
        rows.append((code, now, pct))
    return rows, newest


def _line_previous(now, pct):
    """用現價和漲跌幅反推昨收。"""
    return None if now is None or pct is None or pct <= -100 else now / (1 + pct / 100)


def _line_stock_name(code, quote=None):
    return short_company_name(stock_display_name(code, None, (quote or {}).get("name")))


def _line_market_history():
    """加權指數近一年收盤，算「大盤同期」用；收盤後 Yahoo 還沒補上今天時，用官方收盤補。"""
    import market_pulse
    history = list(market_pulse._cached("line_taiex_year", 1800, lambda: _fetch_taiex_history("1y") or None) or [])
    today = _line_try("大盤", fetch_taiex_summary) or {}
    day, close = _parse_history_date(_iso_day(today.get("date"))), _line_number(today.get("close"))
    if history and day and close and day > history[-1][0]:
        history.append((day, close))
    return history


def _iso_day(value):
    digits = re.sub(r"\D", "", str(value or ""))[:8]
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}" if len(digits) == 8 else ""


def _line_number(value):
    try:
        return float(str(value).replace(",", "").replace("+", "").replace("%", ""))
    except (TypeError, ValueError):
        return None


def _line_trend(stock, now, day):
    """近一週、一個月、三個月、一年的漲跌，和同一段日子的大盤；日線不夠長的那格不放。"""
    today = _parse_history_date(_iso_day(day))
    rows = [row for row in _history_from_quote(stock) if today and row[0] < today]
    if not rows or not now:
        return []
    market, out = _line_market_history(), []
    for label, back in (("1 週", 5), ("1 個月", 20), ("3 個月", 60), ("1 年", 238)):
        if len(rows) >= back:
            start, close = rows[-back]
            same = _market_return_for_window(market, start, today) if market and market[-1][0] >= today else None
            out.append((label, (now / close - 1) * 100, same))
    return out


def _line_price_levels(code):
    """支撐和壓力，和今日頁、個股頁是同一組數字；算不出來就不畫。"""
    import home_watch

    def work():
        stock = _daily_bars().get(code) or {}
        rows = zip(*(stock.get(field) or [] for field in ("close_dates", "closes", "highs", "lows")))
        return home_watch.levels([row for row in rows if all(row[1:])])
    return _line_try(f"支撐壓力 {code}", work) or {}


def _line_many_levels(codes):
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(codes, pool.map(_line_price_levels, codes)))


def _line_streak(rows, column):
    import home_watch
    return home_watch.streak([row[column] for row in rows or []])


def _line_flow_note(rows):
    """一檔最值得講的法人動向：外資或投信連續比較多天的那個；只有一天不算。"""
    runs = [(who, _line_streak(rows, column)) for who, column in (("外資", 1), ("投信", 2))]
    who, run = max(runs, key=lambda item: abs(item[1]))
    return f"{who}連{'買' if run > 0 else '賣'} {abs(run)} 天" if abs(run) >= 2 else ""


def _line_quote_cells(stock, now, pct):
    try:
        volume = float(stock.get("volume") or 0) / 1000
    except (TypeError, ValueError):
        volume = 0
    return {"open": (stock.get("opens") or [None])[-1], "high": stock.get("high"), "low": stock.get("low"), "prev": _line_previous(now, pct),
            "volume": volume, "ratio": stock.get("vol_ratio"), "ma20": stock.get("ma20"), "ma60": stock.get("ma60")}


def _line_holding(user_id, code, now):
    """我有沒有這一檔：股數、成本、扣掉費用後的賺賠，和持股頁同一種算法。"""
    held = next((row for row in merge_positions([p for p in get_positions(user_id) if str(p.get("code")) == code])), None) if user_id else None
    if not held or not now:
        return None
    profit, percent, _fee = net_profit(code, held["shares"], held["cost"], now, held.get("lots"), *_positions_fee_settings(user_id))
    return None if profit is None else {"shares": held["shares"], "cost": held["cost"], "profit": profit, "profit_pct": percent}


def _line_basics(code, stock):
    """基本面九格：月營收、EPS、估值、股利、三率；沒資料的格子不留。"""
    import wb_value
    out, ink = [], line_cards.INK
    move, tone = line_cards.move, line_cards.tone
    revenue = _line_try("月營收", lambda: wb_value._revenue(_revenue_history_rows([code]).get(code)))
    if revenue:
        month, run = revenue["months"][-1], revenue["streak"]
        out.append((f"{month['label']}營收", _line_billion(month["now"]), ink,
                    f"連 {run} 個月{'增' if revenue['growing'] else '減'}" if run >= 2 else ""))
        if month["yoy"] is not None:
            out.append(("比去年同月", move(month["yoy"], 1), tone(month["yoy"])))
    profit = _line_try("季報", lambda: wb_value._profit(_financial_store().quarters(code)))
    if profit and profit["eps4"] is not None:
        out.append(("近四季 EPS", f"{profit['eps4']:.2f} 元"))

    def value():
        day = (_load_shared_data_snapshot("valuation") or {}).get("data_date")
        return wb_value.to_latest((fetch_valuation() or {}).get(code) or {}, [bar[:2] for bar in _bar_rows(stock)], date.fromisoformat(str(day)[:10]) if day else None)
    pe, _pb, dividend = _line_try("估值", value) or (None, None, None)
    out += [("本益比", f"{pe:.1f} 倍" if pe else ""), ("殖利率", f"{dividend:.2f}%" if dividend else "")]
    ex = _line_next_dividend(code)
    if ex:
        out.append((f"下次{ex['label']}", ex["day"], ink, ex["text"]))
    if profit:
        last, before = profit["last"], profit["rows"][-2] if len(profit["rows"]) > 1 else {}
        for label, key in (("毛利率", "gross"), ("營益率", "op"), ("淨利率", "net")):
            if last.get(key) is not None:
                out.append((label, f"{last[key]:.1f}%", ink, move(last[key] - before[key], 1, "") if before.get(key) is not None else ""))
    return out


def _line_billion(value):
    """幾億；小公司留小數。"""
    return f"{value:,.0f} 億" if abs(value) >= 100 else f"{value:,.1f} 億" if abs(value) >= 1 else f"{value:,.2f} 億"


def _line_next_dividend(code):
    import exdividend
    today = taiwan_today().isoformat()
    item = next(iter(sorted((row for row in _line_try("除權息", lambda: _exdiv_schedule(saved_first=True), []) if row["code"] == code and row["ex_date"] >= today),
                            key=lambda row: row["ex_date"])), None)
    return item and {"label": exdividend.label(item), "day": _line_short_day(item["ex_date"]), "text": _line_dividend_text(item)}


def _line_big_holders(code):
    """籌碼三格：千張大戶、融資、券資比。"""
    out, ink = [], line_cards.INK
    store = _line_try("籌碼", _chip_store)
    if not store:
        return out
    weeks = _line_try("千張大戶", lambda: store.tdcc_series(code)) or []
    if weeks:
        share = weeks[-1][1][0]
        out.append(("千張大戶", f"{share:.1f}%", ink, "比上週 " + line_cards.move(share - weeks[-2][1][0]) if len(weeks) > 1 else ""))
    margin = _line_try("融資券", lambda: store.series("margin", code)) or []
    if margin:
        loan, change, short, _short_change = margin[-1][1]
        out.append(("融資", f"{loan:,} 張", ink, f"{change:+,}" if change else ""))
        if loan:
            out.append(("券資比", f"{short / loan * 100:.2f}%"))
    return out


def _line_etf_payouts(meta, now):
    """ETF 的配息：多久配一次、近一年配息率；紀錄不滿一年就不算配息率。"""
    records = _etf_recent_distribution_records(meta, limit=40)
    start = (taiwan_today() - timedelta(days=365)).isoformat()
    year = [row for row in records if row["ex_date"] > start]
    facts = []
    if meta.get("distribution_policy") == "non_distributing":
        return [("配息", "不配息")], []
    if records and records[-1]["ex_date"] <= start and year:
        often = {12: "每月", 4: "每季", 2: "每半年", 1: "每年"}.get(len(year))
        facts = [("配息", often)] if often else []
        if now:
            facts.append(("近一年配息率", f"{sum(row['amount'] for row in year) / now * 100:.2f}%"))
    return facts, [(row["ex_date"].replace("-", "/"), f"{row['amount']:g} 元") for row in records[:2]]


def _line_portfolio_quotes(user_id, positions):
    """持股報價：先用存好的和富果，盤中只補缺的，收盤後才補最近一天收盤。"""
    codes = list(dict.fromkeys(str(x.get("code") or "").strip() for x in positions if x.get("code")))
    if not codes:
        return {}
    # Use the recent per-user quote snapshot first. During market hours only,
    # refresh from the official MIS batch endpoint; do not make LINE wait for
    # a per-symbol Yahoo history fan-out after a cold start.
    prices = _load_line_holdings_quote_snapshot(user_id, codes)
    fugle_quotes = _line_fugle_holdings_quotes(user_id, codes)
    missing_live = [code for code in codes if code not in fugle_quotes]
    if missing_live and _is_taiwan_intraday_window():
        try:
            fresh = _fetch_twse_mis_quotes(
                missing_live, market_suffix=_home_market_suffix_map(missing_live),
                force_refresh=True, cache_result=False, quick_mode=True)
            prices.update(fresh or {})
        except Exception as quote_exc:
            print("⚠️ LINE 官方盤中行情刷新失敗：%s" % type(quote_exc).__name__, flush=True)
    # A fallback cannot overwrite a fresh, owner-scoped Fugle observation.
    prices.update(fugle_quotes)
    if _is_taiwan_intraday_window():
        return prices

    def _has_close(quote):
        try:
            return isinstance(quote, dict) and float(quote.get("close") or quote.get("price") or 0) > 0
        except (TypeError, ValueError):
            return False

    # 休市或開盤前沒有官方盤中報價時，補抓最近日 K 收盤；週末快取週期
    # 已固定指向上週五的 postclose key，因此不會把週五資料標成今日行情。
    try:
        # 只抓一天沒有前一天可以比，漲跌會變成 0.00%。
        fallback = get_realtime_stocks_bulk(
            codes, workers=3, rng="5d", skip_mis=True, request_timeout=5) or {}
    except Exception as quote_exc:
        print("⚠️ LINE 最近收盤回退失敗：%s" % type(quote_exc).__name__, flush=True)
        return prices
    for code, quote in fallback.items():
        if _has_close(quote):
            existing = prices.get(code) or {}
            old_day, new_day = _line_quote_day(existing), _line_quote_day(quote)
            if (not _has_close(existing) or not old_day or new_day > old_day or
                    (new_day == old_day and not existing.get("close_is_final"))):
                prices[code] = quote
    return prices


def _line_position_notes(user_id, positions):
    """持股要留意的幾個字：[(股名, 離支撐 3.2%)]；和今日頁「要注意」同一份，再加一週內的除權息。"""
    import exdividend
    today = taiwan_today()
    notes = [(short_company_name(item["name"]), item["text"].split("，")[0]) for item in (_line_try("要注意", lambda: _home_watch_payload(user_id, positions)) or {}).get("notes") or []]
    coming = exdividend.upcoming_for_positions(_line_try("除權息", lambda: _exdiv_schedule(saved_first=True), []), {str(p["code"]): p["shares"] for p in positions}, today, 7)
    dividends = [(short_company_name(item["name"]), f"{_line_short_day(item['ex_date'])} {exdividend.label(item)} {_line_dividend_text(item)}".strip()) for item in coming]
    return (notes[:2] if dividends else notes) + dividends + (notes[2:] if dividends else [])


def _line_market_pct(day):
    """大盤同一天的漲跌%；大盤還停在別天就不比。"""
    taiex = _line_try("大盤", fetch_taiex_summary) or {}
    if not day or re.sub(r"\D", "", str(taiex.get("date") or ""))[:8] != day:
        return None
    pct = _line_number(taiex.get("pct"))
    return None if pct is None else abs(pct) * (-1 if taiex.get("sign") == "-" else 1)


def build_line_holdings_message(user_id, base_url=None):
    """LINE 持股：總市值、今天賺賠、每一檔；算法和持股頁一樣（賺賠扣掉手續費和稅）。"""
    url = _line_feature_web_url(user_id, "positions_export", base_url)
    positions = merge_positions(get_positions(user_id))
    if not positions:
        return _line_card("還沒有持股", line_cards.message("我的持股", "還沒有持股", ["到網頁加進來"], [url and line_cards.link("到網頁加", url)]))
    prices = _line_portfolio_quotes(user_id, positions)
    moves, day = _line_moves([str(position["code"]) for position in positions], prices)
    fees = _positions_fee_settings(user_id)
    rows, value, cost, today, profit = [], 0.0, 0.0, 0.0, 0.0
    for position, (code, now, pct) in zip(positions, moves):
        paid, before = position["cost"] * position["shares"], _line_previous(now, pct)
        gain, gain_pct = None, None
        if now:
            gain, gain_pct, fee = net_profit(code, position["shares"], position["cost"], now, position.get("lots"), *fees)
            value, cost, profit = value + now * position["shares"], cost + paid, profit + now * position["shares"] - paid - fee
            today += (now - before) * position["shares"] if before else 0
        rows.append({"name": _line_stock_name(code, prices.get(code)), "code": code, "pct": pct, "shares": position["shares"], "cost": position["cost"],
                     "now": now, "profit": gain, "profit_pct": gain_pct, "worth": (now or 0) * position["shares"]})
    rows.sort(key=lambda row: row["worth"], reverse=True)
    # 少一檔報價，加總就會少算，寧可不寫。
    whole, moved = all(row["now"] for row in rows), all(row["pct"] is not None for row in rows)
    day_pct = today / (value - today) * 100 if whole and moved and value > today else None
    market = _line_market_pct(day)
    gap = None if day_pct is None or market is None else day_pct - market
    summary = {"value": value if whole else None, "day_profit": today if whole and moved else None, "day_pct": day_pct,
               "profit": profit if whole else None, "profit_pct": profit / cost * 100 if whole and cost else None,
               "cash": get_portfolio_cash(user_id) or None, "market_pct": market, "day_word": "今天" if day == taiwan_today().strftime("%Y%m%d") else _line_short_day(day),
               "up": sum((row["pct"] or 0) > 0 for row in rows), "down": sum((row["pct"] or 0) < 0 for row in rows),
               "notes": _line_try("要留意", lambda: _line_position_notes(user_id, positions), [])}
    # 通知列不寫金額，免得旁邊的人看到。
    return _line_card(f"我的持股　{summary['up']} 漲 {summary['down']} 跌", line_cards.holdings(
        summary, rows, len(rows), url, _line_day_label(day), lead="" if gap is None or abs(gap) < .005 else f"{'贏' if gap > 0 else '輸'}大盤 {abs(gap):.2f}%"))


def _line_public_portfolio(owner, url=None):
    """公開持股：占比最大的幾檔、現金、最近一天的操作；沒有股數、成本和金額。"""
    positions = merge_positions(get_positions(owner))
    prices = _line_portfolio_quotes(owner, positions) if positions else {}
    moves, day = _line_moves([str(position["code"]) for position in positions], prices)
    cash = get_portfolio_cash(owner)
    worth = {code: now * float(position.get("shares") or 0) if now else None for (code, now, _), position in zip(moves, positions)}
    held = sum(value or 0 for value in worth.values())
    total = (cash or 0) + held
    # 少一檔報價或沒填現金，占比就會算錯，整張都不寫占比。
    known = cash is not None and total > 0 and all(value is not None for value in worth.values())
    rows = [(_line_stock_name(code, prices.get(code)), code, worth[code] / total * 100 if known else None, pct) for code, _, pct in moves]
    rows.sort(key=lambda row: row[2] or 0, reverse=True)
    before = sum(worth[code] / (1 + pct / 100) for code, _, pct in moves if pct is not None and worth[code]) if known and all(row[2] is not None for row in moves) else 0
    return _line_card("秉軒的持股　" + "　".join(f"{row[0]} {line_cards.move(row[3])}" for row in rows[:3]), line_cards.shared_portfolio(
        "秉軒", rows, cash / total * 100 if known else None, _line_latest_operations(owner, worth if known else {}, total), url, _line_day_label(day),
        lead=f"股票 {line_cards.move((held / before - 1) * 100)}" if before else ""))


def _line_latest_operations(user_id, worth=None, total=0):
    """最近一個有操作的交易日：[(12/25 加碼, 智邦 9% 到 14%)]；同一檔多筆合起來算，占比用現在的價格回推。"""
    dated = []
    for item in _filter_voided_same_day_logs(get_position_change_logs(user_id, limit=100) or []):
        day, delta = _position_change_date(item.get("trade_date")), int(float(item.get("shares_delta") or 0))
        if day and delta and item.get("action") in ("add", "reduce"):
            dated.append((day, delta, item))
    if not dated:
        return []
    latest, merged = max(row[0] for row in dated), {}
    for _, delta, item in sorted((row for row in dated if row[0] == latest), key=lambda row: int(row[2].get("id") or 0)):
        whole = merged.setdefault(str(item.get("code")), {"delta": 0, "shares_before": item.get("shares_before")})
        whole.update(delta=whole["delta"] + delta, shares_after=item.get("shares_after"))
    out = []
    for code, whole in merged.items():
        if not whole["delta"]:
            continue
        label, _ = _position_change_journal_status({**whole, "action": "add" if whole["delta"] > 0 else "reduce"})
        text, after, before = _line_stock_name(code), int(whole["shares_after"] or 0), int(whole["shares_before"] or 0)
        if (worth or {}).get(code) and total and after:
            now = worth[code] / total * 100
            text += f" {now * before / after:.0f}% 到 {now:.0f}%" if before else f" {now:.0f}%"
        out.append((f"{latest.month}/{latest.day} {({'刪除': '賣光', '新增': '新買'}).get(label, label)}", text))
    return out


def _line_market_flows(day):
    """三大法人買賣超 [(外資, 億, 連買 3 天)]；day 那天還沒公布就回空的。"""
    import home_watch
    totals = []
    current = date.fromisoformat(_iso_day(day))
    for back in range(12):
        when = current - timedelta(days=back)
        if not is_twse_trading_day(when):
            continue
        # 每天只跟證交所要一次，抓過的存起來；最多往回看六個交易日。
        found = _institutional_total_on(when)
        if not found:
            break
        totals.append(found)
        if len(totals) == 6:
            break
    if not totals:
        return []
    out = []
    for label in ("外資", "投信", "自營商"):
        # 「外資自營商」算外資；自營商分自行買賣和避險兩列，合起來講。
        values = [sum(value for name, value in total.items() if name.startswith(label)) / 1e8 for total in reversed(totals)]
        run = home_watch.streak(values)
        many = "以上" if abs(run) == len(values) else ""  # 往回只看到這裡，可能更久
        out.append((label, values[-1], f"連{'買' if run > 0 else '賣'} {abs(run)} 天{many}" if abs(run) >= 2 else ""))
    return out


def _institutional_total_on(day):
    """某一天三大法人的買賣金額 {單位: 元}；證交所還沒公布就回 None，不拿別天的代替。"""
    key = f"institutional_total:{day.isoformat()}"
    saved = (_load_shared_data_snapshot(key, 40 * 86400) or {}).get("payload")
    if saved:
        return saved
    found = fetch_institutional_total(day)
    if not found or found.get("date") != day.strftime("%Y%m%d"):
        return None
    _save_shared_data_snapshot(key, found["breakdown"], data_date=day)
    return found["breakdown"]


def _line_us_stocks():
    """盤前卡的三檔美股；和盤前頁同一個來源，十分鐘內共用。"""
    import market_pulse
    wanted = (("台積電 ADR", "TSM"), ("輝達", "NVDA"), ("美光", "MU"))
    quotes = market_pulse._cached("line_us_stocks", 600, lambda: fetch_quotes_bulk([symbol for _, symbol in wanted]) or None) or {}
    return [(name, f"{quotes[symbol][0]:,.2f}", quotes[symbol][1]) for name, symbol in wanted if quotes.get(symbol)]


def _line_today_events(user_id):
    """今天留意：我的持股要注意的、今天公布的美國數據；一件一行、幾個字。"""
    positions = merge_positions(get_positions(user_id))
    lines = [f"{name}　{what}" for name, what in (_line_position_notes(user_id, positions) if positions else [])[:3]]
    today = taiwan_today()
    return lines + [f"{event['time']}　{event['title']}".strip("　") for event in _calendar_events_between(today, today)][:2]


def build_line_swing_message(user_id, base_url=None):
    """LINE 波段：準備買賣的和手上的；和波段頁預設的 3 檔同一份。"""
    import swing_list
    state = _SwingStore().load(swing_list.STATE_KEY) or {}
    book = (state.get("books") or {}).get(str(swing_list.SIZES[0])) or {}
    held, price = book.get("holdings") or {}, line_cards.price
    buying, selling, keeping, gains = [], [], [], []
    for pick in book.get("buy") or []:
        buying.append((short_company_name(pick["name"]), pick["code"], f"停損 {price(swing_list._fresh_levels(pick)['exit'])}", line_cards.INK, "", price(pick["close"])))
    for code, stock in held.items():
        gain, at = swing_list._gain(stock) * 100, swing_list.levels(stock)
        gains.append(gain)
        row = (short_company_name(stock["name"]), code, line_cards.move(gain), line_cards.tone(gain), f"成本 {price(at['cost'])}　跌破 {price(at['exit'])} 賣", price(stock["close"]))
        (selling if code in (book.get("sell") or {}) else keeping).append(row)
    day = re.sub(r"\D", "", str((book.get("curve") or [[""]])[-1][0]))[:8]
    coming = ""
    if len(day) == 8:
        following = date.fromisoformat(_iso_day(day)) + timedelta(days=1)
        while not is_twse_trading_day(following):
            following += timedelta(days=1)
        coming = f"{following.month}/{following.day}"
    empty = "名單還在整理" if not book else "大盤偏弱，先不買" if not book.get("market_ok") else "手上沒有股票"
    names = [row[0] for row in buying + selling + keeping]
    return _line_card("波段：" + ("、".join(names[:3]) or empty), line_cards.picks(
        "波段名單", [("準備買", coming, buying), ("準備賣", coming, selling), ("手上的", "買進後", keeping)], url=_line_feature_web_url(user_id, "swing", base_url),
        label="看完整波段", when=f"{_line_short_day(day)} 收盤" if day else "", empty=empty, lead=f"平均 {line_cards.move(sum(gains) / len(gains), 1)}" if gains else ""))


def build_line_industry_message(user_id, text, base_url=None):
    """產業地圖、產業轉強／轉弱、概念股、#題材：一張卡，按鈕進產業地圖。"""
    import industry_map_ui
    catalogue, days, _, _, _ = _industry_map_store.snapshot()
    return _line_card(*industry_map_ui.line_card(catalogue, days, text, lambda path: _line_page_url(user_id, path, base_url), short_company_name))


def _leaderboard_result(user_id, kind):
    """這一期我的名次和報酬、第一名、大盤；沒有我的成績就回 None。"""
    boards, (series, market) = build_leaderboard(top_n=100, days=365)
    if kind == "month":
        rows, mine, same = _build_current_month_board(boards, series, market)[0], "month_ret", "month_mkt_ret"
    else:
        rows, mine, same = boards.get("season") or [], "season_ret", "season_mkt_ret"
    place = next((number for number, row in enumerate(rows, 1) if str(row.get("user_id")) == str(user_id) and row.get(mine) is not None), None)
    if not place:
        return None
    row, move, tone = rows[place - 1], line_cards.move, line_cards.tone
    return place, [(label, move(value), tone(value)) for label, value in (("你的報酬", row[mine]), ("第 1 名", rows[0].get(mine)), ("大盤", row.get(same))) if value is not None]

# 選單卡：小標、[(按鈕字, 送出的指令, static/line-icons 的圖示)]
LINE_MENU = (
    ("我的", (("持股", "持股", "positions"), ("自選", "自選", "watch"), ("新聞", "新聞", "news"), ("行事曆", "行事曆", "calendar"))),
    ("市場", (("盤前", "盤前", "premarket"), ("解盤", "解盤", "close"), ("產業地圖", "產業地圖", "map"), ("概念股", "概念股", "concept"))),
    ("選股", (("雷達", "雷達", "radar"), ("籌碼", "籌碼", "chips"), ("波段", "波段", "swing"))),
    ("其他", (("通知設定", "設定", "bell"), ("安裝教學", "安裝教學", "install"), ("匯出持股", "匯出持股", "copy"))),
)


def build_line_web_message(user_id, base_url=None):
    """「網頁」：一顆按鈕用手機瀏覽器打開；想自己選瀏覽器可以拿網址。"""
    url = _line_full_web_url(user_id, base_url, "/web/login")
    if not url:
        return TextSendMessage(text="登入連結暫時做不出來，請稍後再試。")
    return _line_card("打開台股 BOT 網頁版", line_cards.message(
        "網頁版", "打開台股 BOT", ["不用再登入"],
        [line_cards.link("打開網頁", _line_external_browser_url(url)), line_cards.say("給我網址，我自己貼", "產生登入網址"),
         line_cards.say("加到手機主畫面", "安裝教學")]))


def build_line_install_message(user_id, base_url=None):
    url = _line_full_web_url(user_id, base_url, "/web/install")
    return _line_card("把台股 BOT 加到手機主畫面", line_cards.message(
        "安裝教學", "加到手機主畫面", ["iPhone：Safari → 分享 → 加入主畫面", "Android：Chrome → ⋮ → 加到主畫面"], [url and line_cards.link("看圖文教學", url)]))


def build_line_chips_message(user_id, base_url=None):
    """LINE 籌碼：和網頁籌碼同一份名單，一起買的三檔，其他各兩檔。"""
    result = build_chips_payload()
    payload = result.get("payload") or {}
    url = _line_feature_web_url(user_id, "chips", base_url)
    if not payload.get("available"):
        return _line_card("籌碼資料整理中", line_cards.message("選股", "籌碼還在整理", ["等一下再打一次「籌碼」"], [url and line_cards.link("先到網頁看", url)]))
    lists = payload.get("groups") or {}

    def row(item, side, under):
        close = item.get("snapshot_price")
        return (short_company_name(item.get("name") or item["code"]), item["code"], f"{'買' if side > 0 else '賣'} {_line_billion(abs(item['amount_billion']))}",
                line_cards.tone(side), under, line_cards.price(close) if close else "")

    def top(key, count):
        return sorted(lists.get(key) or [], key=lambda item: -abs(item.get("amount_billion") or 0))[:count]

    def worth(item, who):
        return _line_billion(item[f"{who}_lots"] * item["snapshot_price"] / 1e5) if item.get("snapshot_price") else f"{item[f'{who}_lots']:,} 張"

    both = [row(item, 1, f"外資 {worth(item, 'foreign')}　投信 {worth(item, 'trust')}") for item in top("both_buy", 3)]
    fans = [row(item, 1, f"{item['total_days']} 天買 {item['hit_days']} 天") for item in top("trust_buy", 2)]
    left = [row(item, -1, f"{item['total_days']} 天賣 {item['hit_days']} 天") for item in top("trust_sell", 2)]
    turned = [item for item in payload.get("institutional_shifts") or [] if item.get("event_type") in ("賣轉買", "買轉賣")][:2]
    shifts = [(short_company_name(item["name"]), item["code"], item["event_type"], line_cards.tone(item["current_total_lots"]),
               f"{'買' if item['current_total_lots'] > 0 else '賣'} {abs(item['current_total_lots']):,} 張", "") for item in turned]
    day = _line_short_day(result.get("data_date") or payload.get("data_date"))
    groups = [("外資投信同買", "", both), ("投信認養", "", fans), ("突變", _line_short_day(turned[0].get("data_date")) if turned else "", shifts), ("投信調節", "", left)]
    return _line_card("法人買賣：" + ("、".join(item[0] for item in (both or fans)[:3]) or "目前沒有"), line_cards.picks(
        "法人買賣", groups, url=url, label="看完整籌碼", when="，".join(bit for bit in (f"近 {payload['actual_days']} 天" if payload.get("actual_days") else "", day and f"到 {day}") if bit)))


def render_chips_web_body(result):
    """網頁籌碼超人完整版：完整五區、資料日期與換算說明。"""
    payload = result.get("payload") or {}
    if payload.get("building"):
        return '''<section class="card"><div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
<b>籌碼超人正在整理</b><div class="screener-fast-note">目前沒有可使用的完整資料，本頁已立即回應；法人資料整理完成後重新整理即可查看。</div>
<p><a class="btn" href="/web/chips">重新整理查看結果</a></p>
</div></div></section>'''
    if not payload.get("available"):
        return '<section class="card"><div class="empty">法人歷史資料還不夠，暫時無法建立近十日籌碼整理。</div></section>'
    esc = html.escape
    group_info = [
        ("trust_buy", "🏦 投信認養", "國內基金持續站在買方，至少 6／10 天才列入認養。"),
        ("foreign_buy", "🌐 外資認養", "外資近十日持續買超；外資也可能包含指數或 ETF 被動調整。"),
        ("both_buy", "🔥 外資投信同買", "外資與投信同時站買方，顯示兩類資金方向一致。"),
        ("trust_sell", "📉 投信調節", "投信近十日持續賣超，作為籌碼面的撤退訊號觀察。"),
        ("both_sell", "❄️ 外資投信同賣", "外資與投信同時站賣方，顯示兩類資金方向一致轉弱。"),
    ]
    sections = []
    shift_items = payload.get("institutional_shifts") or []
    shift_prior_days = int(payload.get("shift_prior_days") or 5)
    shift_rows = []
    for item in shift_items:
        changes = "、".join(item.get("investor_changes") or []) or "三大法人合計方向變化"
        current_total = int(item.get("current_total_lots") or 0)
        ratio = float(item.get("magnitude_ratio") or 0)
        ratio_text = f"；約前{shift_prior_days}日平均絕對值 {ratio:.1f} 倍" if ratio >= 2.5 else ""
        detail = (f"{item.get('event_type')}・{changes}・今日三大法人 {current_total:+,} 張"
                  f"・{item.get('consensus')}{ratio_text}")
        shift_rows.append(
            f'<div class="chips-row chips-row-rich"><div><b>{esc(str(item.get("name") or item.get("code")))}</b>'
            f'<small>（{esc(str(item.get("code") or ""))}）・{esc(detail)}</small>'
            f'<details class="chips-inline-chart" data-chips-code="{esc(str(item.get("code") or ""))}"><summary>查看近20日法人圖</summary><div class="chips-inline-chart-body"><span>點開後載入，不影響整頁速度。</span></div></details></div>'
            f'<strong>{esc(str(item.get("event_type") or "方向變化"))}</strong></div>')
    if not shift_rows:
        shift_rows.append('<div class="chips-empty">目前沒有符合「方向反轉或異常放大」條件的標的</div>')
    shift_section = (
        '<section class="chips-section chips-shift-section">'
        '<h2>⚡ 法人籌碼突變</h2>'
        f'<p>比較最新 T86 與前 {shift_prior_days} 個交易日平均方向；只列出方向反轉或異常放大的標的。</p>'
        f'{"".join(shift_rows)}</section>')
    for key, title, note in group_info:
        rows = []
        for item in ((payload.get("groups") or {}).get(key) or []):
            if key in ("trust_buy", "trust_sell"):
                detail = (f"投信 {int(item.get('lots') or 0):+,} 張・"
                          f"{item.get('hit_days', 0)}/{item.get('total_days', 0)} 天同方向")
            elif key == "foreign_buy":
                detail = f"外資 {int(item.get('lots') or 0):+,} 張"
            else:
                detail = (f"外資 {int(item.get('foreign_lots') or 0):+,} 張・"
                          f"投信 {int(item.get('trust_lots') or 0):+,} 張")
            rows.append(
                f'<div class="chips-row chips-row-rich"><div><b>{esc(str(item.get("name") or item.get("code")))}</b>'
                f'<small>（{esc(str(item.get("code") or ""))}）・{esc(detail)}</small>'
                f'<details class="chips-inline-chart" data-chips-code="{esc(str(item.get("code") or ""))}"><summary>查看近20日法人圖</summary><div class="chips-inline-chart-body"><span>點開後載入，不影響整頁速度。</span></div></details></div>'
                f'<strong>{float(item.get("amount_billion") or 0):,.0f} 億</strong></div>')
        if not rows:
            rows.append('<div class="chips-empty">近期無符合標的</div>')
        sections.append(
            f'<section class="chips-section"><h2>{esc(title)}</h2>'
            f'<p>{esc(note)}</p>{"".join(rows)}</section>')
    data_date = result.get("data_date") or payload.get("data_date") or "未標日期"
    source = result.get("source") or "未標來源"
    return f'''<div class="tabs">\n  <a href="/web/screener?mode=blackhorse&view=list">黑馬</a>\n  <a href="/web/screener?mode=radar&view=list">雷達</a>\n  <a href="/web/chips" class="on">籌碼超人</a>\n  <a href="/web/screener?mode=review">成效</a>\n  <a href="/web/screener?mode=turning">轉折觀察</a>\n</div>\n<div class="chips-meta">資料來源：<b>{esc(str(source))}</b>　資料日：<b>{esc(str(data_date))}</b>　近 <b>{int(payload.get("actual_days") or 0)}</b> 個交易日</div>
<div class="callout">億＝以整理當下可取得的真實股價，將法人近十日累計張數換算為億元；天數＝近十日站同方向的天數。這裡只看法人籌碼，不含基本面與估值。</div>
{shift_section}
{"".join(sections)}
<div class="callout">認養需至少 6／10 天持續同向；單日爆量隔天就跑的不算。法人買不代表便宜，法人賣不代表公司變壞。以上為公開資料整理，不構成投資建議。</div>'''


def generate_morning_brief():
    """
    盤前總經簡報：美股指數、殖利率與波動率、台廠相關重要個股、總經新聞標題。
    數據全部來自實際報價；CPI／非農這類發布結果與解讀不自行生成，
    改列新聞標題與連結，由你自己判讀。
    """
    lines = [f"☀️ 盤前總經簡報　{taiwan_now().strftime('%m/%d')}", "═" * 13]

    # 十幾個代號一次並行抓完，取代原本一個一個等的做法
    all_syms = ([s for _l, s in BRIEF_INDICES] + [s for _l, s in BRIEF_MACRO]
                + [s for _l, s in BRIEF_STOCKS] + ["^TNX"])
    quotes = fetch_quotes_bulk(all_syms)

    def fmt_rows(title, targets, as_yield=False):
        block = [f"\n【{title}】"]
        got = False
        for label, sym in targets:
            q = quotes.get(sym)
            if not q:
                continue
            got = True
            close, pct, diff = q
            arrow = "⚪" if abs(pct) < 0.005 else ("🔴" if pct > 0 else "🟢")
            if as_yield:
                # 殖利率用「基點」表達比百分比變化直觀（升息循環常用語言）
                block.append(f"{arrow} {label}：{close:.3f}%（{diff*100:+.1f} bps）")
            else:
                block.append(f"{arrow} {label}：{close:,.2f}（{pct:+.2f}%）")
        return block if got else [f"\n【{title}】\n資料暫缺"]

    lines += fmt_rows("美股指數", BRIEF_INDICES)

    # 殖利率與 VIX 分開處理：^TNX 是殖利率本身，用 bps 表示變化才有意義
    lines.append("\n【債市與風險指標】")
    tnx = quotes.get("^TNX")
    if tnx:
        close, pct, diff = tnx
        arrow = "⚪" if abs(diff) < 0.0005 else ("🔴" if diff > 0 else "🟢")
        lines.append(f"{arrow} 美10年債殖利率：{close:.3f}%（{diff*100:+.1f} bps）")
    for label, sym in BRIEF_MACRO[1:]:
        q = quotes.get(sym)
        if not q:
            continue
        close, pct, _diff = q
        arrow = "⚪" if abs(pct) < 0.005 else ("🔴" if pct > 0 else "🟢")
        lines.append(f"{arrow} {label}：{close:,.2f}（{pct:+.2f}%）")

    lines += fmt_rows("重點個股", BRIEF_STOCKS)

    # 總經新聞：只給標題與連結，不生成解讀
    news = fetch_stock_news("CPI OR 非農 OR 聯準會 OR 美債殖利率", max_items=3, within_hours=36)
    if news:
        lines.append("\n【總經焦點】")
        for n in news:
            src = f"（{n['source']}）" if n["source"] else ""
            lines.append(f"・{n['title']}{src}")
            if n["link"]:
                lines.append(f"　{n['link']}")

    lines.append("\n═" * 1)
    lines.append("※ 為前一交易日收盤數據")
    brief = "\n".join(lines)
    return brief[:4750] + "\n…（已截斷）" if len(brief) > 4800 else brief

# --- 盤後解盤：使用者手動輸入關鍵字才觸發，不自動推播 ---
def _taiex_turnover(day):
    """集中市場成交金額 (當天, 前一個交易日)，單位元；當天還沒公布就回 None。"""
    def load():
        rows = {}
        for month in (day.replace(day=1) - timedelta(days=1), day):  # 月初第一天要拿上個月最後一天來比
            data = requests.get("https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK", params={"response": "json", "date": month.strftime("%Y%m%d")},
                                timeout=10, headers={"User-Agent": "Mozilla/5.0"}).json()
            for row in data.get("data") or []:
                year, rest = str(row[0]).split("/", 1)
                rows[f"{int(year) + 1911}-{rest.replace('/', '-')}"] = _line_number(row[2])
        return rows
    rows = _company_cached(f"taiex_turnover:{day.isoformat()}", 600, load) or {}
    before = max((key for key in rows if key < day.isoformat()), default=None)
    return (rows[day.isoformat()], rows.get(before)) if rows.get(day.isoformat()) else None


def build_market_recap_line_message(user_id, base_url=None):
    """LINE 解盤：指數、成交金額、漲跌家數、三大法人、拉抬拖累、買賣超前三。"""
    import hot_rank
    import market_pulse
    url = _line_feature_web_url(user_id, "debrief", base_url)
    taiex = fetch_taiex_summary() or {}
    close, points, pct = (_line_number(taiex.get(key)) for key in ("close", "pts", "pct"))
    day = re.sub(r"\D", "", str(taiex.get("date") or ""))[:8]
    if close is None or len(day) != 8:
        return _line_card("大盤資料還沒到", line_cards.message("收盤", "大盤資料還沒到", ["晚一點再打一次「解盤」"], [url and line_cards.link("打開網頁", url)]))
    sign = -1 if taiex.get("sign") == "-" else 1
    points, pct = (value if value is None else abs(value) * sign for value in (points, pct))
    today, now = date.fromisoformat(_iso_day(day)), taiwan_now()
    with ThreadPoolExecutor(max_workers=3) as pool:
        flows = pool.submit(_line_try, "三大法人", lambda: _line_market_flows(day), [])
        futures = pool.submit(_line_try, "外資期貨", lambda: market_pulse._cached("futures", 300 if 14 <= now.hour < 17 else 1800, lambda: _futures_live_or_snapshot(now.date())))
        fx = pool.submit(_line_try, "匯率", lambda: market_pulse._cached("fx", 300, lambda: market_pulse.fetch_usd_twd(requests)))
        days = _line_try("收盤行情", lambda: hot_rank.collect_days(now.replace(tzinfo=None), requests, _HotRankDayStore(), need=1), []) or []
        flows, futures, fx = flows.result(), futures.result(), fx.result()
    # 每個來源公布的時間不一樣；不是同一天的就不放，不混在一起說。
    rows = days[0][1] if days and days[0][0] == today else {}
    quote, traded = [], _line_try("成交金額", lambda: _taiex_turnover(today))
    if traded:
        quote.append(("成交金額", f"{traded[0] / 1e8:,.0f} 億", line_cards.INK, line_cards.move((traded[0] / traded[1] - 1) * 100, 0) if traded[1] else ""))
    history = _line_try("大盤月線", _line_market_history, [])
    closes = [value for when, value in history if when <= today][-20:]
    if len(closes) == 20 and history[-1][0] >= today:
        average = sum(closes) / 20
        quote.append(("月線", f"{average:,.0f}", line_cards.INK, line_cards.move((close / average - 1) * 100, 1)))
    if fx:
        quote.append(("美元兌台幣", f"{fx['rate']:.2f}"))
    board = hot_rank.build_board(*days[0]) if rows else None
    breadth = (board["up"], board["count"] - board["up"] - board["down"], board["down"]) if board else None
    others = []
    if futures and re.sub(r"\D", "", str(futures.get("day") or ""))[:8] == day:
        net, change = futures["net"], futures.get("change")
        more = "" if not change else f"{'多' if (change > 0) == (net > 0) else '少'} {abs(change):,} 口"
        others.append(("外資台指期", f"{'多單' if net > 0 else '空單'} {abs(net) / 10000:.1f} 萬口", line_cards.tone(net), more))
    pulls = _line_try("拉抬拖累", lambda: market_pulse.index_contributions(rows, _issued_shares(), _line_number(taiex.get("previous_close"))), []) if rows else []
    pulls = sorted(((short_company_name(name), value) for _code, name, value in pulls or []), key=lambda item: -item[1])
    pulls = [item for item in pulls[:3] if item[1] > 0] + [item for item in pulls[::-1][:3] if item[1] < 0]
    bought = _line_try("買賣超", lambda: fetch_institutional_data(wait=False), {}) or {}
    ranked = []
    if re.sub(r"\D", "", str(_t86_cache.get("data_date") or ""))[:8] == day:
        ranked = sorted(((short_company_name(info["name"]), info["total_net_lots"]) for code, info in bought.items()
                         if len(code) == 4 and code.isdigit() and not code.startswith("00")), key=lambda item: -item[1])
    remark = "" if flows or others else "三大法人下午三點後公布"
    return _line_card(f"加權指數 {close:,.0f} {line_cards.move(pct)}", line_cards.recap(
        close, points, pct, quote=quote, flows=flows, remark=remark, breadth=breadth, others=others, pulls=pulls,
        buys=[item for item in ranked[:3] if item[1] > 0], sells=[item for item in ranked[::-1][:3] if item[1] < 0], url=url, when=_line_day_label(day)))


def build_single_stock_report(code, user_id=None, base_url=None):
    """LINE 打代號：左右滑兩張。第一張行情、支撐壓力、我的部位，第二張法人、基本面、籌碼、新聞。"""
    stock = get_realtime_stock(code, request_timeout=5)
    if not stock:
        return f"找不到 {code}，請確認代號。"
    [(_, now, pct)], day = _line_moves([code], {code: stock})
    if pct == 0 and not stock.get("volume") and day != taiwan_today().strftime("%Y%m%d"):
        pct = None  # 舊日線缺漲跌時來源會補 0，不能當成平盤
    name = _line_stock_name(code, stock)
    year = _line_try("日線", lambda: _daily_bars().get(code)) or stock
    with ThreadPoolExecutor(max_workers=4) as pool:
        trend = pool.submit(_line_try, "近期表現", lambda: _line_trend(year, now, day), [])
        flows = pool.submit(_line_try, "法人", lambda: _inst_history_rows_many([code], 30).get(code), [])
        basics = pool.submit(_line_try, "基本面", lambda: _line_basics(code, year), [])
        chips = pool.submit(_line_try, "籌碼", lambda: _line_big_holders(code), [])
        news = pool.submit(_line_try, "新聞", lambda: fetch_stock_news(name, max_items=2, within_hours=96, subject_name=name, known_names=_news_company_names([name])), [])
        levels = _line_price_levels(code)
        held = _line_try("持股", lambda: _line_holding(user_id, code, now))
        flows = flows.result() or []
        parties = [(who, flows[-1][column], sum(row[column] or 0 for row in flows[-10:]), _line_streak(flows, column))
                   for column, who in enumerate(("外資", "投信", "自營商"), 1)] if flows else []
        run = _line_streak(flows, 4)
        flow_day = re.sub(r"\D", "", flows[-1][0])[:8] if flows else ""
        group = _line_try("產業", lambda: (get_industry_map() or {}).get(code))
        cards = line_cards.stock(
            name, code, now, None if _line_previous(now, pct) is None else now - _line_previous(now, pct), pct,
            quote=_line_quote_cells(stock, now, pct), support=levels.get("support"), resistance=levels.get("resistance"), trend=trend.result(),
            parties=parties, flow_day="今天" if flow_day == taiwan_today().strftime("%Y%m%d") else _line_short_day(flow_day),
            basics=basics.result(), chips=chips.result(), held=held,
            news_rows=[(item["title"], _valid_news_uri(item.get("link")), item.get("source") or "") for item in news.result()],
            url=user_id and _line_feature_web_url(user_id, "quote", base_url, code), when=_line_day_label(day),
            watched=bool(user_id and code in get_user_watchlist(user_id)), industry=industry_name(group) if group else "",
            lead=f"法人連{'買' if run > 0 else '賣'} {abs(run)} 天" if abs(run) >= 2 else "")
    return _line_card(f"{name} {code}　{line_cards.price(now)} {line_cards.move(pct)}", line_cards.deck(cards))


def build_single_etf_report(code, user_id=None, base_url=None):
    """LINE 打 ETF 代號：行情、近期表現、追蹤什麼、配息。"""
    code = str(code).strip()
    stock = get_realtime_stock(code, request_timeout=5)
    if not stock:
        return f"找不到 {code}，請確認代號。"
    meta = _line_try("ETF 資料", lambda: get_etf_metadata(code)) or {}
    [(_, now, pct)], day = _line_moves([code], {code: stock})
    year = _line_try("日線", lambda: _daily_bars().get(code)) or stock
    payout, dividends = _line_etf_payouts(meta, now)
    target = str(meta.get("benchmark") or "").strip()
    facts = ([("追蹤", target)] if target else [("類型", meta["category"])] if meta.get("category") not in (None, "", "待分類") else []) + payout
    name = short_company_name(meta.get("name") if meta.get("name") not in (None, "", code) else stock_display_name(code, None, stock.get("name")))
    return _line_card(f"{name} {code}　{line_cards.price(now)} {line_cards.move(pct)}", line_cards.etf(
        name, code, now, None if _line_previous(now, pct) is None else now - _line_previous(now, pct), pct,
        quote=_line_quote_cells(stock, now, pct), trend=_line_try("近期表現", lambda: _line_trend(year, now, day), []), facts=facts, dividends=dividends,
        held=_line_try("持股", lambda: _line_holding(user_id, code, now)), url=user_id and _line_feature_web_url(user_id, "etf", base_url, code),
        when=_line_day_label(day), watched=bool(user_id and code in get_user_watchlist(user_id))))


def build_line_watchlist_message(user_id, base_url=None):
    """LINE 自選股：漲跌最大的 8 檔，附法人動向和支撐壓力。"""
    url = _line_feature_web_url(user_id, "positions", base_url)
    codes = get_user_watchlist(user_id)
    if not codes:
        return _line_card("還沒有自選股", line_cards.message("自選股", "還沒有自選股", ["打「加 2330」加進來"], [url and line_cards.link("到網頁加", url)]))
    prices = get_realtime_stocks_bulk(codes, workers=3, rng="5d", request_timeout=5) or {}
    moves, day = _line_moves(codes, prices)
    moves.sort(key=lambda row: -1 if row[2] is None else abs(row[2]), reverse=True)
    shown = [row[0] for row in moves[:line_cards.MAX_ROWS]]
    levels, flows = _line_many_levels(shown), _line_try("法人", lambda: _inst_history_rows_many(shown, 30), {})
    rows = [(_line_stock_name(code, prices.get(code)), code, now, pct, _line_flow_note(flows.get(code)), levels[code].get("support"), levels[code].get("resistance"))
            for code, now, pct in moves[:line_cards.MAX_ROWS]]
    return _line_card("自選股　" + "　".join(f"{row[0]} {line_cards.move(row[3])}" for row in rows[:3]),
                      line_cards.watchlist(rows, len(codes), url, _line_day_label(day), sum((row[2] or 0) > 0 for row in moves), sum((row[2] or 0) < 0 for row in moves)))


def build_news_digest(user_id, base_url=None):
    """自選股新聞：每檔先輪一則，最多八則，點標題看原文。沒有自選股回 None。"""
    codes = get_user_watchlist(user_id)
    if not codes:
        return None

    # 名稱不必先重新抓整份法人行情，避免新聞指令被不必要的外部查詢拖慢。
    names = {code: stock_display_name(code) for code in codes}
    all_company_names = _news_company_names(names.values())

    def fetch_one(code):
        try:
            return fetch_stock_news(
                names[code], max_items=2, within_hours=36,
                subject_name=names[code], known_names=all_company_names)
        except Exception as e:
            print(f"⚠️ 並行抓新聞失敗 {code}: {e}")
            return []

    with ThreadPoolExecutor(max_workers=min(4, len(codes))) as ex:
        news_map = dict(zip(codes, ex.map(fetch_one, codes)))

    records, seen = [], set()
    for turn in range(2):
        for code in codes:
            for item in (news_map.get(code) or [])[turn:turn + 1]:
                title = str(item.get("title") or "").strip()
                if title and title.casefold() not in seen:
                    seen.add(title.casefold())
                    records.append((code, title, _valid_news_uri(item.get("link")), item.get("ago") or ""))

    url = _line_feature_web_url(user_id, "news", base_url)
    if not records:
        return _line_card("自選股沒有新聞", line_cards.message("新聞", "自選股沒有新聞", ["近一天半"], [url and line_cards.link("看每檔的公告", url)]))
    shown = records[:line_cards.MAX_ROWS]
    asked = list(dict.fromkeys(row[0] for row in shown))
    moves, _day = _line_moves(asked, _line_try("報價", lambda: get_realtime_stocks_bulk(asked, workers=3, rng="5d", request_timeout=5), {}) or {})
    moved = {code: pct for code, _now, pct in moves}
    rows = [(short_company_name(names[code]), title, link, ago, moved.get(code)) for code, title, link, ago in shown]
    now = taiwan_now()
    return _line_card("自選股新聞\n" + "\n".join(f"{row[0]}｜{row[1]}" for row in rows[:3]), line_cards.news(rows, len(records), url, f"{now.month}/{now.day}"))

# ── 推播額度保護 ──
# LINE 免費方案每月 200 則「主動推播」（回覆訊息不計入）。
# 以每人每個交易日 1 則計算，一個月約 20 個交易日 → 最多約 9 人。
#
# 沒有這道保護的話，開通人數一多，額度會在月中某天突然用完，
# 而且是「前面幾個人收到、後面的人沒收到」這種難以察覺的失敗——
# 使用者不會來抱怨，只會覺得這個服務時好時壞。
# 寧可一開始就明確擋下，並在回應裡講清楚超出多少。
PUSH_MONTHLY_QUOTA = 200

PUSH_TRADING_DAYS = 21          # 一個月的交易日數，抓保守值

PUSH_MAX_USERS = PUSH_MONTHLY_QUOTA // PUSH_TRADING_DAYS   # ≈ 9 人


def _apply_line_push_quota(users):
    """LINE 額度上限只套用在真的要走 LINE 的人；只走 App 的人全部照送。

    回傳 (要推播的名單, 因 LINE 上限被略過的人數)，名單維持原本順序。"""
    users = list(users or [])
    targets, line_count, over = [], 0, 0
    for uid in users:
        if _uses_app_push_only(uid):
            targets.append(uid)
        elif line_count < PUSH_MAX_USERS:
            targets.append(uid)
            line_count += 1
        else:
            over += 1
    return targets, over


def push_to_users(users, build_fn, label):
    """
    對名單推播，並在超過額度上限時只送前 N 位。

    名單順序來自資料庫（依 user_id 固定排序），所以「前 N 位」每次都一樣，
    不會今天這幾個收到、明天換另幾個——後者更糟，因為每個人都只收到一半。
    回傳統計字串。
    """
    targets, over = _apply_line_push_quota(users)

    sent, failed, empty = 0, 0, 0
    for uid in targets:
        if is_user_quiet_hours(uid):
            print(f"🔕 {label}跳過靜音時段 {uid}")
            continue
        msg = build_fn(uid)
        if not msg:
            empty += 1
            continue
        try:
            outbound = (msg if isinstance(msg, (TextSendMessage, FlexSendMessage))
                        else TextSendMessage(text=str(msg)))
            _push_line_with_retry(uid, outbound)
            sent += 1
        except Exception as e:
            print(f"❌ {label}推播失敗 {uid}: {e}")
            failed += 1

    result = f"{label} done. sent={sent}, failed={failed}, empty={empty}"
    if over:
        warn = (f"⚠️ LINE 推播名單超過免費方案可負擔的 {PUSH_MAX_USERS} 人，"
                f"本次略過 {over} 位 LINE 使用者（App 推播使用者不受影響）。"
                f"請用「停用 N」減少開通人數。")
        print(warn)
        result += f" | {warn}"
    return result


@app.route("/cron/push-news", methods=["POST", "GET"])
def cron_push_news():
    """盤後推播自選股新聞。建議每個交易日 15:00 跑一次，一天一則。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)
    return run_in_background(
        "新聞推播",
        lambda: push_to_users(get_notify_users(), build_news_digest, "新聞推播")), 200

# --- 排程推播訊息建構與 Cron 端點 ---
def build_digest(user_id):
    codes = get_user_watchlist(user_id)
    if not codes:
        return None
    inst_data = fetch_institutional_data()
    price_map = get_realtime_stocks_bulk(codes)   # 並行抓，取代逐檔序列請求
    lines = [f"☀️ 【每日自選股摘要】", "─" * 14]
    for code in codes:
        data = price_map.get(code)
        if data:
            name = stock_display_name(code, inst_data, data["name"])
            light = "🔴" if data['pct'] >= 0 else "🟢"
            lines.append(
                f"\n{light} {name} {code}｜{data['close']:.2f}（{data['pct']:+.2f}%）\n"
                f"🛡️ 支撐：{fmt_support(data)} | 🚧 壓力：{fmt_resistance(data['resistance'])}"
            )
        else:
            lines.append(f"\n⚪ {code} 查無行情")
    return "\n".join(lines)


def build_morning_push(user_id):
    """保留純文字版本，供沒有網頁入口時的相容 fallback 使用。"""
    return build_today_attention_push(user_id)


def _morning_macro_data():
    """取得盤前 LINE 的美股與總經資料；同一天共用一次結果。"""
    today = taiwan_today()
    with _morning_macro_cache_lock:
        if (_morning_macro_cache.get("date") == today
                and _morning_macro_cache.get("data") is not None):
            return list(_morning_macro_cache["data"])

    symbols = ([s for _label, s in BRIEF_INDICES]
               + [s for _label, s in BRIEF_MACRO])
    quotes = fetch_quotes_bulk(symbols)
    data = []
    for group, targets in (("美股指數", BRIEF_INDICES),
                           ("風險指標", BRIEF_MACRO)):
        for label, symbol in targets:
            q = quotes.get(symbol)
            if q:
                close, pct, diff = q
                data.append({"group": group, "label": label, "symbol": symbol,
                             "close": close, "pct": pct, "diff": diff})
            else:
                data.append({"group": group, "label": label, "symbol": symbol,
                             "close": None, "pct": None, "diff": None})
    with _morning_macro_cache_lock:
        _morning_macro_cache["date"] = today
        _morning_macro_cache["data"] = list(data)
    return data


def _push_move(pct):
    """通知不能上色，用 ▲▼ 代替正負號，和 App 裡的寫法一致。"""
    return "平盤" if abs(pct) < .05 else f"{'▲' if pct > 0 else '▼'}{abs(pct):.1f}%"


def _morning_app_push(user_id):
    """App 手機通知版的盤前訊息：只有昨夜美股指數，點開回首頁。"""
    if not _morning_bubble_visible():
        return None
    parts = []
    for item in _morning_macro_data():
        if item.get("group") == "美股指數" and item.get("pct") is not None and item.get("label") in ("費城半導體", "那斯達克", "S&P 500"):
            parts.append((item["label"], f"{item['label'].replace('費城半導體', '費半').replace('S&P 500', '標普')} {_push_move(item['pct'])}"))
    if not parts:
        return None
    parts = [text for _label, text in sorted(parts, key=lambda p: p[0] != "費城半導體")]
    return {"title": f"昨夜{parts[0]}", "body": "　".join(parts[1:]) or "美股收盤",
            "url": "/web/portfolio", "tag": "morning-brief"}


def _morning_message_with_app_push(user_id):
    """排程用：盤前 LINE 訊息，並附上給 App 通知用的內容（只有 App 訂閱者會用到）。"""
    message = build_morning_push_message(user_id)
    try:
        app_push = _morning_app_push(user_id)
        if message is not None and app_push:
            message._app_push = app_push
    except Exception as exc:
        print("⚠️ 早報 App 通知內容整理失敗：%s" % type(exc).__name__, flush=True)
    return message


def build_morning_push_message(user_id, base_url=None):
    """盤前卡：昨夜美股、台指期夜盤、利率油價、今天留意、大盤加減碼。"""
    data = {item.get("label"): item for item in _morning_macro_data() if item.get("pct") is not None and item.get("close") is not None}

    def pick(pairs, form):
        return [(show, form(show, data[label]["close"]), data[label]["pct"]) for label, show in pairs if label in data]

    indexes = pick((("費城半導體", "費城半導體"), ("那斯達克", "那斯達克"), ("S&P 500", "標普 500"), ("道瓊", "道瓊")), lambda _show, value: f"{value:,.2f}")
    risks = pick((("美10年債殖利率", "美國 10 年債"), ("VIX 恐慌指數", "恐慌指數"), ("布蘭特原油", "布蘭特原油")), lambda show, value: f"{value:.2f}{'%' if '債' in show else ''}")
    night = _line_try("夜盤", fetch_taifex_night_summary) or {}
    brief, plan = _morning_ma20_brief(user_id), []
    if brief and brief.get("target_pct") is None:
        plan = [brief["title"]]
    elif brief:
        plan = [{"reduce": "減碼到", "refill": "加碼到"}.get(brief["kind"], "股票配置") + f" {brief['target_pct']}%", brief.get("prices") or ""]
    events = _line_try("今天留意", lambda: _line_today_events(user_id), []) or []
    now = taiwan_now()
    alt = ["昨夜美股　" + ("　".join(f"{label} {line_cards.move(pct, 1)}" for label, _, pct in indexes[:3]) or "資料還沒到齊")]
    alt += events[:1] + plan[:1]
    return _line_card("\n".join(alt), line_cards.morning(
        indexes, _line_try("美股個股", _line_us_stocks, []), risks, (f"{_line_number(night['close']):,.0f}", _line_number(night.get("pct"))) if _line_number(night.get("close")) else None,
        events, [text for text in plan if text], (), _line_feature_web_url(user_id, "premarket", base_url), f"{now.month}/{now.day}"))


def build_line_added_message(user_id, code, tag="", base_url=None):
    """加自選的回覆：現價和漲跌，按鈕看這一檔。"""
    quote = _line_try("報價", lambda: get_realtime_stock(code, request_timeout=3)) or {}
    [(_, now, pct)], _day = _line_moves([code], {code: quote})
    name, url = _line_stock_name(code, quote), _line_feature_web_url(user_id, "etf" if is_etf(code) else "quote", base_url, code)
    lines = [f"{line_cards.price(now)}　{line_cards.move(pct)}"] if now else []
    return _line_card(f"已加入自選：{name} {code}", line_cards.message(
        "自選股", f"已加入 {name} {code}", lines + ([f"分類：{tag}"] if tag else []), [url and line_cards.link("看這檔", url), line_cards.say("看自選股", "自選")]))


def build_push_request_message(user_id, base_url=None):
    """申請每日推播的回覆。"""
    url = _line_feature_web_url(user_id, "premarket", base_url)
    return _line_card("已收到每日推播的申請", line_cards.message(
        "盤前推播", "申請收到了", ["開通後每天早上自動送", "現在打「盤前」也看得到"], [url and line_cards.link("看今天的盤前", url)]))


def _line_screener_snapshot(mode, intraday=False):
    """LINE 只讀已完成結果；盤中優先使用最近的 radar_live 快照。"""
    now = time.time()
    if intraday and mode == "radar":
        live = _load_recent_live_radar_snapshot()
        if live and isinstance(live.get("rows"), list):
            live_meta = live.get("source_meta") or {}
            live_cache = {
                "at": now, "rows": live.get("rows") or [],
                "radar_live": True,
                "skipped": live.get("skipped", 0),
                "momentum": live.get("momentum") or {},
                "source_date": live.get("source_date"),
                "scan_universe_count": live.get("scan_universe_count") or live_meta.get("scan_universe_count"),
                "scan_finished_at": live.get("scan_finished_at") or live_meta.get("scan_finished_at"),
                "radar_diagnostics": live.get("radar_diagnostics") or live_meta.get("radar_diagnostics") or {},
            }
            _screener_cache[mode] = live_cache
            return live_cache, "盤中跨 worker 即時資料", True
    cached = _screener_cache.get(mode)
    if cached and isinstance(cached.get("rows"), list):
        age = now - float(cached.get("at") or 0)
        if (intraday and age <= SCREENER_CACHE_SECONDS and
                _radar_live_cache_is_fresh(cached)):
            return cached, "盤中記憶體快取（5分鐘內）", True
        if not intraday and _screener_snapshot_is_recent(cached, 3):
            return cached, "最近完整資料", False

    persisted = _load_persisted_screener_snapshot(mode)
    if persisted and _screener_snapshot_is_recent(persisted, 3):
        if not intraday:
            return persisted, "共享完整資料", False
        # 盤中可先顯示最近收盤結果，但不可把它稱為即時行情。
        return persisted, "最近收盤紀錄（盤中更新中）", False
    return None, "尚無可用資料", False


def _build_line_radar_pending_message(user_id, base_url=None,
                                      already_running=False):
    """盤中第一次查雷達的立即回覆；掃完另外送結果。"""
    url = _line_feature_web_url(user_id, "radar", base_url)
    return _line_card("雷達正在掃描", line_cards.message(
        "選股", "雷達正在掃描", ["等一下再打一次「雷達」" if already_running else "掃完會自動傳給你"], [url and line_cards.link("先到網頁看", url)]))


def build_line_screener_message(user_id, base_url=None, _completed_live_scan=False):
    """LINE 雷達：挑法和網頁雷達同一套；只讀算好的結果，盤中還沒掃過才啟動一次掃描。"""
    intraday = _is_taiwan_intraday_window()
    if intraday and not _completed_live_scan:
        # 正常點擊只讀最近 10 分鐘定時快照；不因同一使用者再次輸入而重掃。
        live = _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
        if live and isinstance(live.get("rows"), list):
            return build_line_screener_message(user_id, base_url, _completed_live_scan=True)
        # 尚未有定時快照時只允許一次冷啟動；之後由排程接手每 10 分鐘更新。
        started = _start_screener_background_refresh(
            "radar", intraday=True, radar_deep_limit=48,
            on_complete=lambda: _push_line_with_retry(
                user_id, build_line_screener_message(user_id, base_url, _completed_live_scan=True), reply=True),
            on_failure=lambda _exc: _push_line_with_retry(
                user_id, TextSendMessage(text="雷達這次沒有掃完，請稍後再打一次「雷達」。"), reply=True))
        return _build_line_radar_pending_message(user_id, base_url, already_running=not started)

    snapshot, _source, is_live = _line_screener_snapshot("radar", intraday=intraday)
    source_day = re.sub(r"\D", "", str((snapshot or {}).get("source_date") or ""))[:8]
    is_live = bool(intraday and snapshot and (is_live or _completed_live_scan))
    if not is_live and (intraday or source_day != taiwan_today().strftime("%Y%m%d")):
        _start_screener_background_refresh("radar", intraday=intraday)

    found = _radar_rule_picks((snapshot or {}).get("rows"))
    shown = found[:5]
    levels = _line_many_levels([str(row["code"]) for row in shown]) if shown else {}

    def under(row):
        run, support = int(row.get("streak") or 0), levels[str(row["code"])].get("support")
        return "　".join(bit for bit in ("60 天新高" if row["breakout"] == "季線新高" else "20 天新高", f"法人連買 {run} 天" if run > 1 else "", f"支撐 {line_cards.price(support)}" if support else "") if bit)

    rows = [(short_company_name(row.get("name") or row["code"]), str(row["code"]), line_cards.move(row.get("pct")), line_cards.tone(row.get("pct")), under(row),
             line_cards.price(row.get("close")) if row.get("close") else "") for row in shown]
    when = f"{_line_short_day(source_day)} 收盤" if len(source_day) == 8 else ""
    if is_live:
        try:
            scanned = datetime.fromisoformat(str(snapshot.get("scan_finished_at") or "").replace("Z", "+00:00"))
            when = f"{(scanned.astimezone(taiwan_now().tzinfo) if scanned.tzinfo else scanned):%H:%M} 掃描"
        except ValueError:
            when = "盤中"
    return _line_card("雷達：" + ("、".join(row[0] for row in rows) or "目前沒有"), line_cards.picks(
        f"雷達 {len(found)} 檔" if found else "雷達", [("", "", rows)], url=_line_feature_web_url(user_id, "radar", base_url), when=when,
        empty="目前沒有符合的股票" if snapshot is not None else "還在整理，等一下再打一次「雷達」", others=[("籌碼", "籌碼"), ("波段", "波段")]))


def _line_holdings_quote_snapshot_key(uid):
    """LINE 持股查詢只讀該使用者的行情快照，不保存任何持股數或成本。"""
    return "line_holdings_quotes:" + str(uid).strip()


def _save_line_holdings_quote_snapshot(uid, codes, prices):
    """預熱時保存精簡行情；LINE 冷啟動不必為每檔持股重新打行情 API。"""
    quote_fields = (
        "close", "price", "pct", "previous_close", "high", "low", "volume",
        "updated_at", "fetched_at", "quote_updated_at", "trade_at", "source",
        "close_date", "close_time", "close_is_final", "has_live_trade_price",
        "limit_up", "limit_down", "limit_known",
    )
    clean = {}
    for code in codes or []:
        quote = (prices or {}).get(str(code))
        if not isinstance(quote, dict):
            continue
        try:
            close = float(quote.get("close") or quote.get("price") or 0)
        except (TypeError, ValueError):
            continue
        if close <= 0:
            continue
        clean[str(code)] = {key: quote.get(key) for key in quote_fields
                            if quote.get(key) is not None}
    if not clean:
        return False
    return _save_shared_data_snapshot(
        _line_holdings_quote_snapshot_key(uid),
        {"quotes": clean, "saved_at": time.time()},
        data_date=taiwan_today(),
        source_meta={"source": "LINE holdings quote warmup", "count": len(clean)},
    )


def _load_line_holdings_quote_snapshot(uid, codes, max_age_seconds=18 * 3600):
    """讀取近期預熱快照，只回傳使用者目前仍持有的代號。"""
    try:
        saved = _load_shared_data_snapshot(
            _line_holdings_quote_snapshot_key(uid),
            max_age_seconds=max_age_seconds)
    except Exception as exc:
        print("⚠️ LINE 持股行情快照讀取失敗：%s" % type(exc).__name__, flush=True)
        return {}
    payload = (saved or {}).get("payload") or {}
    quotes = payload.get("quotes") if isinstance(payload, dict) else None
    if not isinstance(quotes, dict):
        return {}
    current_codes = {str(code).strip() for code in (codes or []) if str(code).strip()}
    result = {}
    for code in current_codes:
        quote = quotes.get(code)
        if not isinstance(quote, dict):
            continue
        try:
            if float(quote.get("close") or quote.get("price") or 0) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        result[code] = dict(quote)
    return result


def _line_big_calendar_flex(user_id=None, base_url=None):
    """行事曆卡：從這週一開始兩週，加上接下來的大事；整個月在網頁。"""
    today = taiwan_today()
    events = _my_calendar_events(user_id, today, today + timedelta(days=45))
    busy, monday = {event["day"] for event in events}, today - timedelta(days=today.weekday())
    days = [monday + timedelta(days=n) for n in range(14)]
    strip = [(day.day, _twse_calendar_day_info(day)["open"], day in busy, day == today) for day in days]
    rows = [(f"{event['day'].month}/{event['day'].day}", event["time"], event["title"]) for event in events[:6]]
    return _line_card("接下來的大事：" + ("、".join(f"{day} {title}" for day, _, title in rows[:3]) or "最近沒有"), line_cards.calendar(
        strip, rows, user_id and _line_full_web_url(user_id, base_url, "/web/calendar")))


def _line_fugle_holdings_quotes(user_id, codes):
    """Read only the requesting owner's recent, same-day private collector rows."""
    service = _fugle_background_service
    if service is None or not service.enabled_for(user_id):
        return {}
    try:
        from fugle_live import normalize_quotes
        now = taiwan_now()
        snapshot = service.read(user_id) or {}
        allowed = set(codes)
        raw = [row for code, row in (snapshot.get("quotes") or {}).items()
               if code in allowed]
        quotes = normalize_quotes(raw, allowed, now,
            max_observation_age=86400 if _taiwan_post_close(now) else 180)
        for quote in quotes.values():
            quote["source"] = "富果伺服器背景行情"
        return quotes
    except Exception as exc:
        print("⚠️ LINE 富果行情讀取失敗：%s" % type(exc).__name__, flush=True)
        return {}
