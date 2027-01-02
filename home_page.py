"""今日頁。"""
import html
import json
import os
import price_limits
import re
import requests
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from daily_home_context import (
    _HOMEPAGE_CACHE_LOCK, _HOMEPAGE_SHARED_CACHE, _HOMEPAGE_SHARED_CACHE_BY_KEY, _get_daily_home_context,
)
from datetime import date, datetime, timedelta
from db_core import DB_DIAG_ENABLED, DB_POOL_MAX, _DB_DIAG_LOCAL, connection_pool
from flask import request
from home_assets import _HOME_FEEDBACK_STYLE, _HOME_IMPACT_STYLE, _HV2_CSS, _HV2_CTRL_CSS, _HV2_JS
from home_cards import (
    _HOME_WATCH_CACHE, _home_chips_placeholder, _home_watch_view, _market_pulse_placeholder, _morning_bubble_placeholder,
)
from home_prices import (
    _get_homepage_render_prices, _homepage_quote_for, _same_day_home_quote_map,
    _schedule_homepage_taiex_refresh,
)
from home_quotes import (
    _build_daily_pretrade_exposure, _build_home_intraday_payload, _mis_quote_is_current_for_contribution,
    _today_realized_by_code,
)
from industry_data import TWSE_BASE
from institutional_flows import fetch_institutional_data
from leaderboard_data import get_fast_rank_summary
from market_index import _market_date_matches, fetch_taiex_intraday, fetch_taiex_summary
from market_quotes import quote_freshness
from monthly_revenue import fetch_monthly_revenue
from page_caches import _web_fragment_cache_clear, _web_fragment_cache_get, _web_fragment_cache_put
from page_shell import fmt_pct, render_loading_shell, respond_page, wants_fragment
from position_history import render_position_change_journal
from position_records import _position_change_date, get_position_change_logs, get_realized_trades
from positions_page import _HOMEPAGE_JOURNAL_CACHE
from positions_store import get_positions, merge_positions
from review_store import _workbench_json_response
from shared_snapshots import _load_shared_data_snapshots_bulk
from stock_quotes import (
    _realtime_cache_period, _store_realtime_cache, get_industry_map, industry_name, stock_display_name,
)
from stock_valuation import fetch_valuation
from today_changes import (
    _daily_signal_state, _format_level_price, _level_score_label, _premarket_display_date,
)
from trade_charts import PROFILE_FIELDS, _positions_fee_settings, net_profit, portfolio_trend_series_cached, update_profile
from trade_fees import is_etf
from tw_calendar import (
    _is_taiwan_intraday_window, _taiwan_post_close, is_twse_trading_day, taiwan_now, taiwan_today,
    closed_day_label,
)
from user_accounts import get_portfolio_cash, valid_web_csrf
from web_app import app, web_login_required


_HOMEPAGE_SHARED_CACHE_BY_KEY_MAX = 24

_HOMEPAGE_SHARED_TTL = max(60.0, float(os.environ.get("HOMEPAGE_SHARED_TTL_SECONDS", "600")))  # 個股即時價格仍另行更新

_HOMEPAGE_SHARED_STALE_MAX_AGE = max(3600.0, float(os.environ.get("HOMEPAGE_SHARED_STALE_MAX_AGE_SECONDS", "86400")))

_HOMEPAGE_JOURNAL_TTL = 60.0  # operation log only changes on a trade; mutations explicitly invalidate it


def _db_diag_set(operation=None, request_id=None):
    if operation is not None:
        _DB_DIAG_LOCAL.operation = str(operation)
    if request_id is not None:
        _DB_DIAG_LOCAL.request_id = str(request_id)


def is_active_etf(code):
    """
    主動式ETF代號末碼為英文字母（如 00981A 股票型、00982D 債券型）。
    由經理人主動選股，不是追蹤指數的一籃子部位，
    風險特性更接近集中持股，不該被當成「已分散」看待。
    """
    code = str(code).strip()
    return is_etf(code) and code[-1:].isalpha()

# ============================================================
# 組合分析
# ============================================================
def pearson(xs, ys):
    """兩組報酬率的相關係數。長度不足或無波動時回傳 None，不硬算。"""
    n = min(len(xs), len(ys))
    if n < 10:
        return None
    xs, ys = xs[-n:], ys[-n:]
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / (sxx * syy) ** 0.5


def daily_returns(closes):
    return [(closes[i] - closes[i - 1]) / closes[i - 1]
            for i in range(1, len(closes)) if closes[i - 1]]


def avg_correlation(price_map):
    """組合內兩兩相關係數的平均。這是判斷『假分散』的核心指標。"""
    codes = [c for c, p in price_map.items() if p and p.get("closes")]
    # 只取近 60 筆：持股頁可能抓了一年的序列，但相關係數看的是
    # 「最近的連動程度」，用一整年會把早就改變的關係也算進來。
    rets = {c: daily_returns(price_map[c]["closes"][-61:]) for c in codes}
    vals = []
    for i in range(len(codes)):
        for j in range(i + 1, len(codes)):
            r = pearson(rets[codes[i]], rets[codes[j]])
            if r is not None:
                vals.append(r)
    return (sum(vals) / len(vals)) if vals else None


def effective_holdings(n, avg_corr):
    """
    把「檔數 + 平均相關係數」換算成等效的獨立持股數。
    公式取自等權重組合的變異數：n / (1 + (n-1)·ρ)。
    八檔高度連動的電子股，等效可能只有兩檔。
    """
    if n <= 1 or avg_corr is None:
        return None
    denom = 1 + (n - 1) * max(avg_corr, 0)
    return n / denom if denom > 0 else None


def build_profile_alerts(profile, holdings, top, ordered_industries, th):
    """
    把問卷答案轉成「對你而言」的提醒。
    同樣一個 68% 集中度，對十年不動的人和明年要用錢的人意義完全不同——
    這裡不改變事實，只改變該提醒什麼、以及用什麼標準衡量。
    """
    out = []
    if not profile:
        return out

    horizon = profile.get("horizon")
    share = profile.get("asset_share")
    income = profile.get("income_type")
    freq = profile.get("check_frequency")
    hold = profile.get("holding_period")
    others = profile.get("other_assets")
    top_w = top["weight"] if top else 0
    # 判斷「集中風險」時要排除ETF：ETF本身就是一籃子股票，
    # 它是分散的來源而非集中的來源，把它當成單一族群會得出相反的結論。
    # 主動式ETF例外——它由經理人選股，不是一籃子部位，仍要算進集中度判斷。
    real_inds = [x for x in (ordered_industries or [])
                 if not x[0].startswith("ETF") and x[0] != "未分類"]
    top_ind = real_inds[0] if real_inds else None
    etf_weight = sum(w for name, w in (ordered_industries or [])
                     if name.startswith("ETF"))

    # 短年期 × 高集中：時間不夠攤平波動
    if horizon in ("1 年內", "1–3 年") and top_ind and top_ind[1] >= 30:
        out.append(("資金年期",
                    f"你標記這筆錢{horizon}可能會用到，但{top_ind[0]}佔 "
                    f"{top_ind[1]:.0f}%。族群回檔時，這個年期未必來得及等到回升。"))

    # 長年期：反過來說明波動不必然是問題
    if horizon == "10 年以上" and top_ind and top_ind[1] >= 35:
        out.append(("資金年期",
                    f"集中在{top_ind[0]}（{top_ind[1]:.0f}%）波動會較大，"
                    f"但你標記這筆錢 10 年以上不會動用，時間本身是可用的緩衝。"))

    # 身家比重放大集中度的實質風險
    if share == "幾乎全部" and top_w >= th["position"] * 0.7:
        out.append(("資產比重",
                    f"這筆投資是你幾乎全部的可動用資產，"
                    f"而單一持股已佔 {top_w:.0f}%。單一事件的影響會直接反映在生活上。"))
    elif share == "不到四分之一" and top_w >= th["position"] * 0.7:
        out.append(("資產比重",
                    f"單一持股佔組合 {top_w:.0f}%，但這筆投資佔你可動用資產不到四分之一，"
                    f"換算後的實質曝險相對有限。"))

    # 收入穩定度影響「被迫賣出」的風險
    if income in ("接案或營業收入", "目前無固定收入") and top_ind and top_ind[1] >= 35:
        out.append(("收入穩定度",
                    f"你的收入並非固定薪資，而組合有 {top_ind[1]:.0f}% 集中在單一族群。"
                    f"若收入與股市同時轉弱，可能被迫在低點賣出。"))

    # 只有台股 → 集中度沒有其他資產分散
    if others == "幾乎只有台股" and top_ind and top_ind[1] >= 35:
        out.append(("資產分散",
                    f"你的部位幾乎只有台股，{top_ind[0]}又佔 {top_ind[1]:.0f}%，"
                    f"整體風險沒有其他資產類別可以分攤。"))

    # 自述年期與實際持有習慣矛盾
    if horizon in ("3–10 年", "10 年以上") and hold in ("幾天", "幾週"):
        out.append(("習慣落差",
                    f"你標記這筆錢{horizon}才會用到，但平均持股只抱{hold}。"
                    f"長期規劃與實際操作之間有落差，值得留意是哪一邊需要調整。"))

    # 「曾經在虧損時加碼」是問卷裡最有預測力的一題，
    # 這裡用實際的分批進場紀錄去驗證他現在是不是又在做同一件事。
    if profile.get("drawdown_experience") == "曾經在虧損時加碼":
        averaging = []
        for h in holdings:
            lots = h.get("lots") or []
            if len(lots) < 2:
                continue
            ordered_lots = sorted(lots, key=lambda l: (l["bought_on"] or date.min))
            # 後買的成本比先買的低，且目前仍虧損 → 正在往下攤平
            if (ordered_lots[-1]["cost"] < ordered_lots[0]["cost"]
                    and h.get("pl") is not None and h["pl"] < 0):
                averaging.append(h["name"])
        if averaging:
            out.append(("加碼行為",
                        f"你曾表示在虧損時加碼過。目前{'、'.join(averaging)}"
                        f"正是這個型態：後買的成本低於先買，且仍在虧損。"))
        else:
            out.append(("加碼行為",
                        "你曾表示在虧損時加碼過。目前的持股中沒有出現"
                        "「越跌越買且仍虧損」的型態。"))

    # 資金年期未定：說明為何沒有年期相關提醒
    if horizon == "沒有特定用途":
        out.append(("資金年期",
                    "你未指定這筆錢的使用時點，因此沒有年期相關的提醒。"
                    "若有明確用途時點，集中度的判讀會不一樣。"))

    # 被動ETF佔比高：這是分散，不是集中，該說明而不是警示
    if etf_weight >= 25:
        out.append(("ETF 佔比",
                    f"被動ETF佔組合 {etf_weight:.0f}%。這部分本身已分散於一籃子標的，"
                    f"因此上述集中度是以個股與主動式ETF計算，未把被動ETF視為單一族群。"))

    # 看盤頻率高 × 已有虧損部位
    losers = [h for h in holdings if h["pl"] is not None and h["pl"] < 0]
    if freq == "一天多次" and len(losers) >= 2:
        out.append(("看盤頻率",
                    f"你每天多次查看帳戶，目前有 {len(losers)} 檔在虧損。"
                    f"高頻檢視在波動期容易放大情緒，判斷前先確認依據有沒有變。"))

    return out

_HV2_PLAIN_CSS = ''

_HV2_PALETTE = ["#1A56DB"] * 10


def _hv2_bang(css):
    out = []
    for chunk in re.split(r'(\{[^{}]*\})', css):
        if chunk.startswith('{') and chunk.endswith('}'):
            decls = [d.strip() for d in chunk[1:-1].split(';') if d.strip()]
            chunk = '{' + ';'.join((d if '!important' in d else d + '!important') for d in decls) + '}'
        out.append(chunk)
    return ''.join(out)

_HV2_PLAIN_CSS = '#hv2 .impact-stale{margin:8px 0 0;padding:10px 12px;border-radius:10px;background:rgba(246,173,60,.14);color:#F6C36A;border:1px solid rgba(246,173,60,.28);font-size:13px;line-height:1.5}'

_HV2_STYLE = '<style id="hv2-style">' + _hv2_bang(_HV2_CSS) + _hv2_bang(_HV2_CTRL_CSS) + _HV2_PLAIN_CSS + '</style>'


def _hv2_rank_item(label, s):
    """排名小項目：s 是 rank_status[board]。"""
    lab = html.escape(str(s.get("label") or label))
    if s.get("rank") is None:
        return f'<div class="hv2-rank-item"><small>{lab}</small><b>尚未上榜</b><small>累積有效紀錄後開始顯示</small></div>'
    if s.get("delta") is None:
        return f'<div class="hv2-rank-item"><small>{lab}</small><b>#{s["rank"]}</b><small>收盤紀錄後更新排名變化</small></div>'
    if s.get("direction") == "up":
        move = f'<em class="up">↑ {s["delta"]} 名</em>'
    elif s.get("direction") == "down":
        move = f'<em class="down">↓ {abs(s["delta"])} 名</em>'
    else:
        move = '<em class="flat">無變化</em>'
    return f'<div class="hv2-rank-item"><small>{lab}</small><b>#{s["rank"]}{move}</b><small>前次收盤 #{s["previous"]}</small></div>'


def _hv2_group_html(kind, title, count, rows_html, limit=3, total=None):
    """正／負貢獻群組；rows_html 為已組好的列，total 是整邊合計（不只畫面上這幾檔）。"""
    side = "positive" if kind == "up" else "negative"
    return (f'<div class="hv2-group hv2-g-{kind}" data-hv2-group data-limit="{limit}">'
            f'<div class="hv2-ghead"><span class="hv2-pill {kind}" data-impact-count="{side}">{title} {count} 檔</span>'
            f'<b class="hv2-gsum {kind}" data-impact-sum="{side}">{f"{total:+.2f}%" if total else "0.00%"}</b></div>'
            f'<div data-home-contribution-rows="{side}" data-hv2-rows>{rows_html}</div>'
            f'<button type="button" class="hv2-more" data-hv2-more hidden>查看其餘 ▾</button></div>')


def _hv2_versus(relative):
    """今天和大盤比的結果：(說法, 數字)。"""
    if relative is None:
        return "和大盤比", "—"
    if abs(relative) < 0.005:
        return "和大盤", "一樣"
    return ("贏大盤" if relative > 0 else "輸大盤"), f"{abs(relative):.2f} 個百分點"


def _hv2_today_strip(d):
    """總市值卡下緣：今天賺賠、漲跌、大盤、贏或輸大盤。"""
    pct, relative = d.get("portfolio_pct"), d.get("relative")
    base = float(d.get("day_base") or 0)
    money = pct / 100 * base if pct is not None and base else None
    label, versus = _hv2_versus(relative)
    tone = lambda value: "" if not value else ("up" if value > 0 else "down")
    text = "—" if money is None else f"{money:+,.0f}"
    return (f'<div class="hv2-strip"><div class="hv2-cmp" data-home-today data-base="{base:.2f}" data-pct="{"" if pct is None else pct}">'
            f'<div><span class="hv2-k">今天</span><b class="{tone(money)}" data-home-today-money data-home-sensitive data-home-original="{text}">{text}</b></div>'
            f'<div><span class="hv2-k">漲跌</span><b data-home-portfolio-pct>{d["portfolio_html"]}</b></div>'
            f'<div><span class="hv2-k">大盤</span><b data-home-market-pct>{d["market_html"]}</b></div>'
            f'<div><span class="hv2-k" data-home-versus-label>{label}</span><b class="{tone(relative)}" data-home-versus>{versus}</b>'
            f'<span data-home-relative hidden>{d["relative_html"]}</span></div></div></div>')


def _hv2_panel_buttons():
    """大盤多空：和捷徑同一排的圖示按鈕，點了在下面打開。回傳 (按鈕, 內容)。"""
    button = ('<button type="button" class="pulse" data-home-tile="pulse" aria-expanded="false" aria-controls="home-panel-pulse" aria-label="大盤多空">'
              '<i aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 17a8 8 0 0 1 16 0M12 17l4-6"/><circle cx="12" cy="17" r="1.4"/></svg></i>'
              '<span><b>大盤</b></span></button>')
    body = _market_pulse_placeholder() or '<p class="hv2-panel-note">收盤後更新</p>'
    return button, f'<div id="home-panel-pulse" data-home-panel="pulse" hidden>{body}</div>'


def _hv2_head_html(d):
    """總市值卡。沒有持股時同一張卡，改成「還沒有持股＋新增持股」。"""
    if d.get("empty"):
        return ('<div class="hv2-head hv2-head-empty"><div><span class="hv2-k">總市值</span>'
                '<b class="hv2-px">0</b><span class="hv2-sub2">還沒有持股 · 記一筆就會開始算損益</span></div>'
                '<a class="hv2-empty-add" href="/web/positions" data-app-nav="1">＋ 新增持股</a></div>')
    pct, relative = d.get("portfolio_pct"), d.get("relative")
    base = float(d.get("day_base") or 0)
    money = pct / 100 * base if pct is not None and base else None
    label, versus = _hv2_versus(relative)
    tone = "" if not money else "up" if money > 0 else "down"
    text = "—" if money is None else f"{money:+,.0f}"
    day_word = html.escape(d.get("day_word") or "今天")
    trend = html.escape(json.dumps(d.get("trend_rows") or [], ensure_ascii=False, separators=(",", ":")), quote=True)
    return f"""    <div class="duel-top" data-home-today data-base="{base:.2f}" data-pct="{"" if pct is None else pct}">
      <div class="duel-now"><span class="hv2-k" data-home-today-label data-day="{day_word}">{day_word}{"賺" if tone == "up" else "賠" if tone == "down" else ""}</span>
        <button type="button" class="hv2-eye" data-home-privacy-toggle aria-label="隱藏總市值與成本" aria-pressed="false">
          <svg class="eye-open" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3.2"/></svg>
          <svg class="eye-closed" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18M10.7 5.2A10.8 10.8 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3 3.8M6.2 6.5C3.5 8.4 2 12 2 12s3.5 7 10 7a10.5 10.5 0 0 0 4-.8M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>
        </button>
        <b class="duel-money {tone}" data-home-today-money style="--len:{max(6, len(text))}" data-home-sensitive data-home-original="{text}">{text}</b></div>
      <div class="duel-vs"><span class="duel-chip"><span data-home-versus-label>{label}</span> <b data-home-versus>{versus}</b></span>
        <div class="hv2-cmp"><div>我 <b data-home-portfolio-pct>{d["portfolio_html"]}</b></div><div>大盤 <b data-home-market-pct>{d["market_html"]}</b></div></div>
        <span data-home-relative hidden>{d["relative_html"]}</span></div>
    </div>
    <div class="duel-chart" data-home-duel="{trend}" data-day="{html.escape(d.get("trend_day") or "")}"></div>
    <div class="hv2-strip hv2-head">
      <div><span class="hv2-k">總市值</span><b class="hv2-px" data-home-sensitive data-home-original="{d["total_value"]:,.0f}">{d["total_value"]:,.0f}</b></div>
      <div><span class="hv2-k">成本・{d["holdings_count"]} 檔</span><b data-home-sensitive data-home-original="{d["total_cost"]:,.0f}">{d["total_cost"]:,.0f}</b></div>
      <div class="hv2-head-r"><span class="hv2-k">總損益</span><b>{d["pl_html"]}</b></div>
    </div>"""

_HV2_EMPTY_STYLE = r"""<style>
#app-page-content #hv2.hv2 .hv2-head-empty{display:flex!important;align-items:flex-start!important;justify-content:space-between!important;gap:12px!important}
#app-page-content #hv2.hv2 .hv2-head-empty .hv2-sub2{white-space:normal!important}
#app-page-content #hv2.hv2 a.hv2-empty-add{flex:none!important;display:inline-flex!important;align-items:center!important;min-height:36px!important;padding:0 14px!important;border-radius:99px!important;border:1px solid rgba(255,255,255,.32)!important;background:rgba(255,255,255,.16)!important;color:#fff!important;-webkit-text-fill-color:#fff!important;font-size:13px!important;font-weight:800!important;text-decoration:none!important;white-space:nowrap!important}
#app-page-content #hv2.hv2 a.hv2-empty-add:active{transform:scale(.97)!important}
#hv2[data-home-empty] :is(.home-impact-section,[aria-label="首頁完整持股明細"],.hv2-watch,.hv2-journal-wrap,.home-quote-quality,.home-quote-refresh,.hv2-sync){display:none!important}
#app-page-content#app-page-content[data-sb-has~="home-empty"] :is(.home-analysis-disclosure,.today-target-section){display:none!important}
</style>"""


def _render_home_v2(d):
    """首頁 v2（看盤軟體版型）：純函式，只吃已算好的字串／數值。"""
    if d.get("empty"):
        # 沒有持股也顯示跟大家一樣的首頁；只把「只跟持股有關、空的」區塊收起來。
        d = dict(d, portfolio_html="—", relative_html="—", portfolio_pct=None, relative=None)
    panel_buttons, panels = _hv2_panel_buttons()
    return (_HV2_STYLE + (_HV2_EMPTY_STYLE if d.get("empty") else "") + _HOME_IMPACT_STYLE + _HOME_FEEDBACK_STYLE + f"""
<div id="hv2" class="hv2"{' data-home-empty' if d.get("empty") else ''}>
  <section class="hv2-sec first" data-home-privacy-card aria-label="我的投資">
    {_hv2_head_html(d)}{_hv2_today_strip(d) if d.get("empty") else ""}
  </section>
  <section class="hv2-status" data-home-status>
    <span class="hv2-src" data-home-market-freshness>{html.escape(d["market_status"])}</span>
    <div class="hv2-sync" aria-live="polite"><b data-home-live-title>{html.escape(d["sync_title"])}</b>　<span data-home-live-note>{html.escape(d["sync_detail"])}</span></div>
    {'<button type="button" class="home-quote-refresh" data-home-quote-refresh>更新行情</button>' if d["live_script"] else ''}
    <p class="home-quote-quality" data-home-quote-quality aria-live="polite">{html.escape(d.get("quote_quality", "持股行情同步中"))}</p>
  </section>
  {_home_chips_placeholder()}
  {_morning_bubble_placeholder()}

  <section class="hv2-feature-section" aria-label="常用功能">
    <div class="hv2-feature-launcher">
      <a class="stocks" href="/web/stocks" data-app-nav="1"><i aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4M8.5 12.5l1.8-2 1.7 1.5 2-2.5"/></svg></i><span aria-label="個股概況"><b>個股</b></span><em aria-hidden="true">›</em></a>
      <a class="holdings industry" href="/web/industry-map" data-app-nav="1"><i aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M3 4h7v7H3zm10 0h8v4h-8zm0 7h8v9h-8zM3 14h7v6H3z"/></svg></i><span aria-label="產業地圖"><b>產業</b></span><em aria-hidden="true">›</em></a>
      {panel_buttons}
    </div>
  {panels}
  </section>

  <section class="hv2-watch" data-home-watch="{html.escape(json.dumps(d.get('watch') or {}, ensure_ascii=False), quote=True)}" aria-label="要注意的持股" hidden></section>

  <section class="hv2-sec home-impact-section" aria-label="今日持股對組合的影響">
    <div class="hv2-st"><span class="hv2-h"{' data-title="%s"' % d["impact_title"] if d.get("impact_title") else ""}>{d.get("impact_title") or "今日組合貢獻"}</span><div class="hi-mode" data-impact-mode="share" role="group" aria-label="切換貢獻卡的數字"><i aria-hidden="true"></i><button type="button" data-impact-view="share" aria-pressed="true">影響總資產</button><button type="button" data-impact-view="pct" aria-pressed="false">個股漲跌</button></div></div>
    {"" if d["contribution_day_label"] == "今日" else '<p class="hi-day">' + html.escape(d["contribution_day_label"]) + '</p>'}
    {d["stale_notice"]}{d.get("impact_basis_notice", "")}
    <div class="hv2-impact">
      <div data-impact-split data-counts="{','.join(map(str, d.get('impact_counts', [])))}" data-sums="{','.join(f'{v:.6f}' for v in d.get('impact_sums', []))}" hidden><i aria-hidden="true"><i></i></i></div>
      <div class="home-impact-groups">{d["contribution_groups"]}</div>
    </div>
  </section>

  {d["holdings_html"]}

  <div class="hv2-journal-wrap" aria-label="近期操作日報">{d["journal_html"]}</div>

  {d["live_script"]}
</div>
""" + _HV2_JS)

_HV2_OFFICIAL = {"at": 0.0, "data": {}}


def _hv2_official_closes():
    """證交所 OpenAPI 全市場最新交易日收盤（含 ETF）。回傳 {代號: (漲跌幅%, 日期YYYYMMDD或空字串)}；失敗回傳 {}。"""
    now = time.time()
    if _HV2_OFFICIAL["data"] and now - _HV2_OFFICIAL["at"] < 900:
        return _HV2_OFFICIAL["data"]
    out = {}
    try:
        resp = requests.get(f"{TWSE_BASE}/exchangeReport/STOCK_DAY_ALL", timeout=6,
                            headers={"accept": "application/json", "user-agent": "Mozilla/5.0"})
        rows = resp.json() if resp.ok else []
        for r in rows if isinstance(rows, list) else []:
            code = str(r.get("Code") or r.get("證券代號") or "").strip()
            try:
                close = float(str(r.get("ClosingPrice") or r.get("收盤價") or "").replace(",", ""))
                change = float(str(r.get("Change") or r.get("漲跌價差") or "").replace(",", "").replace("+", "").strip())
            except (TypeError, ValueError):
                continue
            prev = close - change
            if not code or close <= 0 or prev <= 0:
                continue
            raw_day = str(r.get("Date") or r.get("日期") or "").strip().replace("/", "").replace("-", "")
            day = ""
            if len(raw_day) == 7 and raw_day.isdigit():
                day = "%04d%s" % (int(raw_day[:3]) + 1911, raw_day[3:])
            elif len(raw_day) == 8 and raw_day.isdigit():
                day = raw_day
            out[code] = ((close / prev - 1.0) * 100.0, day)
    except Exception as exc:
        print("⚠️ 證交所官方收盤抓取失敗：%s" % type(exc).__name__, flush=True)
        return _HV2_OFFICIAL["data"] or {}
    if out:
        _HV2_OFFICIAL.update({"at": now, "data": out})
    return out


def render_daily_home_top(uid, holdings, total_value, total_cost, price_map, pl_total,
                           taiex=None, position_journal_html="", daily_context=None,
                           rank_status=None, daily_pretrade_exposure=None,
                           realized_by_code=None, intraday_payload=None, empty=False, trend_rows=None):


    # 新版首頁上半部：先講今天，再提供完整分析入口。
    calendar_today = taiwan_today()
    display_date = _premarket_display_date(calendar_today)
    has_context = (isinstance(daily_context, dict)
                   and ("snapshot" in daily_context or "timeline" in daily_context))
    context = (daily_context if has_context
               else _get_daily_home_context(uid, display_date)) or {}
    display_snapshot = context.get("snapshot") or {}
    timeline = context.get("timeline") or {}
    signal_state = _daily_signal_state(display_snapshot, timeline)
    events = (timeline.get("new", []) + timeline.get("ongoing", []))[:3]
    taiex = (fetch_taiex_summary() if taiex is None else taiex) or {}
    intraday_window = _is_taiwan_intraday_window()
    # Use the last completed Taiwan trading session outside live market hours. This is
    # intentionally separate from display_date, which may be the next pre-market date.
    market_data_target_day = calendar_today
    _market_clock = taiwan_now()
    if not intraday_window and (
            not is_twse_trading_day(calendar_today) or _market_clock.hour < 9):
        market_data_target_day = calendar_today - timedelta(days=1)
        for _ in range(15):
            if is_twse_trading_day(market_data_target_day):
                break
            market_data_target_day -= timedelta(days=1)
    intraday_taiex = fetch_taiex_intraday(stale_while_revalidate=True) if intraday_window else None

    # 首頁今日價格與組合計算統一採用已驗證的同日即時報價。
    # 官方 MIS 是主來源；只有 MIS 暫缺時才允許已標示、時間新鮮的 Yahoo 1 分 K 備援。
    # 不可以因顯示層只接受 MIS，就把 API 已驗證的備援價丟掉，造成日 K 與組合績效不一致。
    try:
        price_map = price_map if isinstance(price_map, dict) else dict(price_map or {})
        payload_quotes = (intraday_payload or {}).get("quotes") or {}
        for payload_code, payload_quote in payload_quotes.items():
            if (isinstance(payload_quote, dict) and
                    str(payload_quote.get("close_date") or "").replace("-", "")[:8] == calendar_today.strftime("%Y%m%d") and
                    _mis_quote_is_current_for_contribution(payload_quote)):
                price_map[str(payload_code)] = dict(payload_quote)
        today_key = calendar_today.strftime("%Y%m%d")
        holding_codes = [str(h.get("code") or "").strip() for h in holdings if h.get("code")]
        valid_today_quotes = {}
        for code in holding_codes:
            quote = price_map.get(code) or (next((h.get("price") for h in holdings
                                                   if str(h.get("code") or "").strip() == code), None))
            quote_source = str((quote or {}).get("source") or "") if isinstance(quote, dict) else ""
            eligible_source = ("MIS" in quote_source.upper() or
                               "Yahoo Finance 1 分 K 備援" in quote_source)
            if (isinstance(quote, dict) and eligible_source and
                    str(quote.get("close_date") or "").replace("-", "")[:8] == today_key and
                    _mis_quote_is_current_for_contribution(quote)):
                valid_today_quotes[code] = dict(quote)
        # Rendering is cache-only. Live quote workers and the private Fugle feed
        # refresh prices after the page is interactive; missing quotes are not zero.
        if valid_today_quotes:
            # 讓曝險計算與持股 renderer 使用同一份官方今日報價，不能讓 price_map
            # 裡殘留的舊 Yahoo／舊快取優先覆蓋 holding.price。
            price_map.update({code: dict(quote) for code, quote in valid_today_quotes.items()})
            for holding in holdings:
                code = str(holding.get("code") or "").strip()
                if code in valid_today_quotes:
                    holding["price"] = dict(valid_today_quotes[code])
            # 重算當日曝險；原本外層算出的曝險可能使用到過期價格。
            today_logs = get_position_change_logs(uid, 5000, trade_date=calendar_today)
            daily_pretrade_exposure = _build_daily_pretrade_exposure(
                holdings, price_map, today_logs, {})
        print("⚡ 首頁今日有效行情覆蓋（MIS／標示備援）：%s/%s 檔" % (
            len(valid_today_quotes), len(holding_codes)), flush=True)
    except Exception as quote_refresh_exc:
        print("⚠️ 首頁今日官方行情同步失敗：%s" % type(quote_refresh_exc).__name__, flush=True)
    market_pct = None
    if intraday_window:
        # 盤中只認 TWSE MIS 當日、帶時間且未過時的 t00 指數；失敗絕不回退日K。
        if intraday_taiex and intraday_taiex.get("pct") is not None:
            market_pct = float(intraday_taiex["pct"])
            if intraday_taiex.get("stale"):
                market_status_text = f"TAIEX 最近有效・{intraday_taiex.get('updated_at')}"
                home_sync_title = "今日資料已整合完成"
                home_sync_detail = "大盤剛才的即時連線暫時失敗，先沿用今天最後一筆有效行情；連線恢復後會自動更新。"
            else:
                market_status_text = f"即時 TAIEX・更新 {intraday_taiex.get('updated_at')}"
                home_sync_title = "今日資料已整合完成"
                home_sync_detail = "大盤與持股分開標示來源；個股可能使用延遲備援，請看下方行情時間。"
        else:
            market_status_text = "即時 TAIEX 暫時無法取得，未使用日K資料"
            home_sync_title = "即時大盤暫時無法取得"
            home_sync_detail = "持股行情仍可顯示；大盤與相對大盤不使用昨日收盤或資料補值。"
    else:
        # 收盤／非交易時段才使用已驗證資料日的日K。
        market_is_current = _market_date_matches(taiex.get("date"), market_data_target_day)
        if market_is_current:
            for key in ("pct", "change_pct", "percent"):
                if taiex.get(key) is not None:
                    try:
                        market_pct = float(taiex[key])
                    except (TypeError, ValueError):
                        pass
                    break
        if market_pct is not None:
            source = str(taiex.get("source") or "收盤資料")
            updated_at = taiex.get("updated_at")
            market_status_text = (f"{source}・更新 {updated_at}"
                                  if updated_at else f"{source} {taiex.get('date')}")
        else:
            market_status_text = "大盤正式收盤資料尚未確認，未使用舊資料"
        home_sync_title = "今日資料已整合完成"
        home_sync_detail = "收盤資料與今日事件已載入；詳細貢獻明細可往下展開查看。"
    closed_label = closed_day_label(calendar_today)
    if closed_label:
        # 休市日沒有新行情：直接講休市，不寫任何「更新中／等行情」的字。
        day_text = f"{market_data_target_day:%m/%d}"
        home_sync_title = closed_label
        home_sync_detail = f"顯示 {day_text} 收盤資料。"
        market_status_text = (f"大盤 {day_text} 收盤" if market_pct is not None
                              else f"沒有 {day_text} 大盤收盤資料")
    # The contribution date is a market-session date, not always the calendar date.
    # On weekends/holidays and before the opening bell we use the latest prior TWSE session.
    # After close we use today's completed daily bar; during a live session we require fresh
    # same-session intraday quotes only.
    _contribution_now = taiwan_now()
    _contribution_live = _is_taiwan_intraday_window(_contribution_now)
    contribution_target_day = market_data_target_day

    def _norm_contribution_day(value):
        if isinstance(value, datetime):
            value = value.date()
        if isinstance(value, date):
            return value.strftime("%Y%m%d")
        raw = str(value or "").strip()
        digits = re.sub(r"\D", "", raw)
        if len(digits) >= 8:
            return digits[:8]
        return ""

    def holding_day_word(holding):
        """逐檔顯示報價所屬日期；休市日不把最近交易日誤稱為今天。"""
        if contribution_target_day != calendar_today:
            return "最近交易日"
        code = str(holding.get("code") or "").strip()
        price = (price_map or {}).get(code) or holding.get("price") or {}
        stamp = str(price.get("updated_at") or price.get("trade_at") or "").strip()
        stamp_day = _norm_contribution_day(stamp)
        return "今天" if stamp_day == calendar_today.strftime("%Y%m%d") else "最近交易日"

    def holding_day_pct(holding):
        code = str(holding.get("code") or "").strip()
        price = (price_map or {}).get(code) or holding.get("price") or {}
        source = str(price.get("source") or "").upper()
        target_key = contribution_target_day.strftime("%Y%m%d")
        close_day = _norm_contribution_day(price.get("close_date"))

        # During trading hours, never substitute a previous close for a live value.
        if _contribution_live:
            if close_day != calendar_today.strftime("%Y%m%d"):
                return None
            if not ("MIS" in source or "YAHOO FINANCE 1 分 K 備援" in source):
                return None
            if not _mis_quote_is_current_for_contribution(price):
                return None
            try:
                value = price.get("pct")
                return float(value) if value is not None else None
            except (TypeError, ValueError):
                return None

        # Closed-market path: use an exact-date completed daily bar from the existing history
        # cache. Require both the target bar and a preceding bar; don't fabricate a percentage.
        dates = list(price.get("close_dates") or [])
        closes = list(price.get("closes") or [])
        normalized_dates = [_norm_contribution_day(x) for x in dates]
        matching = [i for i, d in enumerate(normalized_dates) if d == target_key and i < len(closes)]
        if matching:
            idx = matching[-1]
            prev_idx = next((j for j in range(idx - 1, -1, -1)
                             if normalized_dates[j] and normalized_dates[j] < target_key
                             and j < len(closes)), None)
            if prev_idx is not None:
                try:
                    close_value = float(closes[idx])
                    prev_value = float(closes[prev_idx])
                    if close_value > 0 and prev_value > 0:
                        return (close_value / prev_value - 1.0) * 100.0
                except (TypeError, ValueError, ZeroDivisionError):
                    pass

        # Some quote providers supply an explicit date and daily percent instead of a series.
        # Accept it only when its date exactly matches the expected market session.
        if close_day == target_key:
            try:
                value = price.get("pct")
                if value is not None and ("MIS" in source or "YAHOO" in source or price.get("close_is_final")):
                    return float(value)
            except (TypeError, ValueError):
                pass
        # V289：與「持股」頁共用同一份日線快取（close／pct）。ETF 常沒有逐日序列、
        # 也沒有明確的 close_date，原本會被誤判成「沒有收盤資料」，造成整個首頁顯示資料不足。
        # 規則：這筆日線最後一根的日期就是目標交易日，或快取根本沒帶日期，就採用它的 pct；
        # 只有「帶了日期而且日期比目標日舊」才視為真的缺資料。每檔只在日誌記一次原因。
        try:
            _pc, _pp = price.get("close"), price.get("pct")
            if _pc is not None and _pp is not None and float(_pc) > 0:
                _last = next((d for d in reversed(normalized_dates) if d), "") or close_day
                _logged = holding_day_pct.__dict__.setdefault("_logged", set())
                if _last == target_key or _last == "":
                    if (code, "ok") not in _logged:
                        _logged.add((code, "ok"))
                        print("ℹ️ 首頁收盤補值 %s：最後日線=%s 目標日=%s 來源=%s" % (code, _last or "無日期", target_key, source or "—"), flush=True)
                    return float(_pp)
                if (code, "old") not in _logged:
                    _logged.add((code, "old"))
                    print("⚠️ 首頁收盤資料偏舊 %s：最後日線=%s 目標日=%s 來源=%s" % (code, _last, target_key, source or "—"), flush=True)
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        # V291：歷史日線落後時（ETF 常見），改用證交所官方「全市場最新交易日收盤」。
        try:
            _off = _hv2_official_closes().get(code)
            if _off is not None:
                _logged2 = holding_day_pct.__dict__.setdefault("_logged", set())
                if (not _off[1]) or _off[1] == target_key:
                    if (code, "off") not in _logged2:
                        _logged2.add((code, "off"))
                        print("ℹ️ 首頁收盤補值（證交所官方）%s：日期=%s 目標日=%s pct=%.2f" % (code, _off[1] or "無日期", target_key, _off[0]), flush=True)
                    return float(_off[0])
                if (code, "offold") not in _logged2:
                    _logged2.add((code, "offold"))
                    print("⚠️ 證交所官方收盤日期不符 %s：官方=%s 目標日=%s" % (code, _off[1], target_key), flush=True)
            elif (code, "offnone") not in holding_day_pct.__dict__.setdefault("_logged", set()):
                holding_day_pct.__dict__["_logged"].add((code, "offnone"))
                print("⚠️ 證交所官方收盤查無 %s（可能是上櫃或欄位不同）" % code, flush=True)
        except Exception as _exc:
            print("⚠️ 證交所官方收盤補值失敗：%s" % type(_exc).__name__, flush=True)
        return None

    raw_exposure = (daily_pretrade_exposure if daily_pretrade_exposure is not None
                    else _build_daily_pretrade_exposure(holdings, price_map, [], {}))
    realized_by_code = realized_by_code or {}
    contribution_holdings = []
    for exposure in raw_exposure:
        source_holding = exposure.get("holding") or {}
        contribution_holding = dict(source_holding)
        contribution_holding.update({
            "code": exposure.get("code") or source_holding.get("code"),
            "name": source_holding.get("name") or exposure.get("name"),
            # 僅供本 renderer 的今日貢獻計算；原始 holdings 仍保留目前權重，
            # 供下方完整持股頁與所有其他既有功能使用。
            "weight": float(exposure.get("daily_weight") or 0),
            "contribution_weight": float(exposure.get("daily_weight") or 0),
            "current_weight": float(exposure.get("current_weight") or 0),
            "daily_opening_shares": int(exposure.get("daily_opening_shares") or 0),
            "current_shares": int(exposure.get("current_shares") or 0),
            "reduced_today": bool(exposure.get("reduced_today")),
            "fully_reduced_today": bool(exposure.get("fully_reduced_today")),
            # 今天有買賣時，貢獻要用成交價切段後的數字；漏傳會退回「日初權重 × 漲跌」。
            "contribution_pct": exposure.get("contribution_pct"),
            "contribution_basis": exposure.get("basis") or "current",
            "basis_available": bool(exposure.get("basis_available", True)),
        })
        code = str(contribution_holding.get("code") or "").strip()
        if code in realized_by_code:
            contribution_holding["today_realized_pl"] = realized_by_code[code]
        contribution_holdings.append(contribution_holding)
    holding_changes = [(h, holding_day_pct(h)) for h in contribution_holdings]
    valid_changes = [(h, pct) for h, pct in holding_changes if pct is not None]

    def contribution_value(h, pct):
        """今日對整體組合的百分點貢獻；優先使用交易切段後的精確口徑。"""
        value = h.get("contribution_pct")
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                pass
        try:
            return float(h.get("weight") or 0) * float(pct or 0) / 100
        except (TypeError, ValueError):
            return 0.0

    # Do not label a partial sum as the whole portfolio's daily return. Individual fresh
    # ticker contributions may still be shown, but the portfolio total needs complete coverage.
    portfolio_pct = None
    relative = None

    # 只納入「報價確實是今天」的持股。
    #
    # MIS 是逐檔回報，同一分鐘內不同次載入拿到的標的可能不一樣；
    # 拿不到的會退回昨收，那筆的「今日漲跌」其實是昨天的數字。
    # 混在一起的結果是清單每次重整都在跳——實測同一分鐘兩次載入，
    # 正貢獻從 4 檔變 2 檔，旺矽、緯穎、禾伸堂整個消失、柏承跑進來。
    #
    # 寧可少列幾檔，也不要讓昨天的漲跌混進今日貢獻裡。
    # 這裡曾經加過「只列今日報價」的過濾，已移除。
    #
    # 原意是解決清單每次重整換一批成員的問題，但判斷依據用的是
    # updated_at，而那個欄位只有官方 MIS 來源才有值——走 Yahoo 的
    # 一律沒有，於是被整批判成「非今日」排除掉，13 檔持股只剩 1 檔，
    # 摘要句子還會提到清單裡看不到的標的。修出來的問題比原本的大。
    #
    # 歷史／黏著快取可支援畫面其他區塊，但不能作為今日漲跌貢獻的依據。
    # 只有最近 120 秒內有官方成交時間的盤中報價才可列入。
    stale_holdings = [
        holding for holding in contribution_holdings
        if holding_day_pct(holding) is None
    ]
    if valid_changes and not stale_holdings:
        portfolio_pct = sum(contribution_value(h, pct) for h, pct in valid_changes)
        relative = (portfolio_pct - market_pct
                    if market_pct is not None else None)

    # 首屏直接採用已並行完成的首頁績效 payload，避免先顯示「資料不足」再等前端 API。
    # 只有所有持股都有同日有效官方行情時才覆蓋；不以部分持股加總假裝整體報酬。
    try:
        _first_load_portfolio = (intraday_payload or {}).get("portfolio") or {}
        _first_load_market = (intraday_payload or {}).get("market") or {}
        if (_first_load_portfolio.get("ready") and
                int(_first_load_portfolio.get("stale_count") or 0) == 0 and
                _first_load_portfolio.get("pct") is not None and
                _first_load_portfolio.get("relative") is not None):
            portfolio_pct = float(_first_load_portfolio["pct"])
            relative = float(_first_load_portfolio["relative"])
            if _first_load_market.get("pct") is not None:
                market_pct = float(_first_load_market["pct"])
            print("⚡ 首頁首屏直接套用完整績效：組合=%+.4f%%、相對大盤=%+.4f%%" %
                  (portfolio_pct, relative), flush=True)
    except (TypeError, ValueError, OverflowError) as _first_load_exc:
        print("⚠️ 首頁首屏績效 payload 不完整：%s" % type(_first_load_exc).__name__, flush=True)

    # 被排除的標的要說出來，不能讓它們無聲消失——
    # 使用者會以為自己看漏了，或以為那幾檔今天沒動。
    if stale_holdings:
        names = "、".join(
            html.escape(str(h.get("name") or h.get("code")))
            for h in stale_holdings[:4])
        more = f" 等 {len(stale_holdings)} 檔" if len(stale_holdings) > 4 else ""
        if closed_label:
            stale_notice = (
                f'<p class="impact-stale">{names}{more} 沒有 {contribution_target_day:%m/%d} 收盤資料，'
                f'不計入該日貢獻。</p>')
        elif contribution_target_day != calendar_today:
            stale_notice = (
                f'<p class="impact-stale">{names}{more} 尚未取得 {contribution_target_day:%m/%d} 最近交易日的有效收盤資料，'
                f'暫不計入該日貢獻；資料更新後會自動補上。</p>')
        else:
            stale_notice = (
                f'<p class="impact-stale">{names}{more} 尚未取得足夠新的盤中行情，'
                f'暫不計入今日貢獻；取得有效行情後會自動補上。</p>')
    else:
        # Keep the element in the DOM so the 15-second live updater can reveal it if a
        # later MIS batch misses a ticker or its last-trade timestamp becomes stale.
        stale_notice = '<p class="impact-stale" style="display:none"></p>'

    # 「最大貢獻／最大拖累」看的是對組合的實際影響，不是單看個股漲跌幅。
    # 例如權重 40% 下跌 2%，通常比權重 1% 下跌 10% 更拖累整體組合。
    gain_entry = max(
        ((h, pct, contribution_value(h, pct)) for h, pct in valid_changes if contribution_value(h, pct) > 0),
        key=lambda item: item[2], default=None)
    loss_entry = min(
        ((h, pct, contribution_value(h, pct)) for h, pct in valid_changes if contribution_value(h, pct) < 0),
        key=lambda item: item[2], default=None)
    biggest_gain = gain_entry[0] if gain_entry else None
    biggest_gain_pct = gain_entry[1] if gain_entry else None
    biggest_gain_contribution = gain_entry[2] if gain_entry else None
    biggest_loss = loss_entry[0] if loss_entry else None
    biggest_loss_pct = loss_entry[1] if loss_entry else None
    biggest_loss_contribution = loss_entry[2] if loss_entry else None
    # 首頁貢獻明細固定以「前 5 名」呈現；不虛構不存在的正貢獻。
    # 正向包含 0.00% 的中性持股，讓接近五檔時仍保持穩定版型；負向同理只取真正拖累。
    impact_counts = [sum(contribution_value(h, pct) > 0 for h, pct in valid_changes),
                     sum(contribution_value(h, pct) < 0 for h, pct in valid_changes)]
    impact_sums = [sum(max(contribution_value(h, pct), 0) for h, pct in valid_changes),
                   sum(min(contribution_value(h, pct), 0) for h, pct in valid_changes)]
    # 今天賺賠金額＝對組合的貢獻 × 日初市值，和上面的百分點同一個口徑。
    _day_base = float((raw_exposure[0].get("opening_total_value") if raw_exposure else 0) or 0)
    _day_amounts = ({str(h.get("code")): contribution_value(h, pct) / 100 * _day_base
                     for h, pct in valid_changes} if _day_base else {})
    positive_entries = sorted(
        ((h, pct, contribution_value(h, pct)) for h, pct in valid_changes if contribution_value(h, pct) > 0),
        key=lambda item: item[2], reverse=True)
    negative_entries = sorted(
        ((h, pct, contribution_value(h, pct)) for h, pct in valid_changes if contribution_value(h, pct) < 0),
        key=lambda item: item[2])
    reduced_contribution_holdings = [h for h in contribution_holdings if h.get("reduced_today")]
    has_pretrade_basis = any(h.get("contribution_basis") == "pretrade"
                             for h in reduced_contribution_holdings)
    basis_fallback = any(not h.get("basis_available", True)
                         for h in reduced_contribution_holdings)
    realized_today_total = sum(float(value) for value in realized_by_code.values()) if realized_by_code else 0.0
    # 首頁只需要顯示自己的排名與升降，不需要為此阻塞整個完整排行榜重算。
    # 使用最近兩次已保存的收盤快照；若外層已平行取得就直接重用。
    if rank_status is None:
        rank_started = time.monotonic()
        rank_status = get_fast_rank_summary(uid)
        print("⏱️ 今日完整頁：排名摘要 %.0fms" % ((time.monotonic() - rank_started) * 1000))

    # 首頁事件視覺化：代號永遠有名稱；支撐／壓力／收盤價格用漲跌語意著色。
    # 紅＝數值往上、綠＝數值往下；不是單純依事件 severity 上色。
    position_name_map = {}
    for p in holdings:
        code = str(p.get("code") or "").strip()
        if code:
            position_name_map[code] = stock_display_name(code, fallback=code)

    def event_code_and_name(event):
        event = event if isinstance(event, dict) else {}
        evidence = event.get("evidence") if isinstance(event.get("evidence"), dict) else {}
        code = ""
        name = ""
        for source in (evidence,):
            for k in ("code", "stock_code", "symbol", "ticker"):
                value = source.get(k)
                if value:
                    code = str(value).strip()
                    break
            if source.get("name"):
                name = str(source.get("name")).strip()
        if not code:
            for side in ("new", "old", "current", "previous"):
                nested = evidence.get(side)
                if isinstance(nested, dict):
                    for k in ("code", "stock_code", "symbol", "ticker"):
                        if nested.get(k):
                            code = str(nested[k]).strip()
                            break
                    if not name and nested.get("name"):
                        name = str(nested.get("name")).strip()
                if code:
                    break
        if not code:
            import re as _re
            blob = f"{event.get('title') or ''} {event.get('detail') or ''}"
            m = _re.search(r"(?<!\d)(\d{4})(?!\d)", blob)
            code = m.group(1) if m else ""
        if code and not name:
            name = position_name_map.get(code) or stock_display_name(code, fallback=code)
        return code, name

    def price_span(value, direction="flat", extra_class=""):
        if value in (None, ""):
            return ""
        cls = "daily-price-up" if direction == "up" else ("daily-price-down" if direction == "down" else "daily-price-flat")
        if extra_class:
            cls += " " + extra_class
        return f'<span class="{cls}">{html.escape(_format_level_price(value))}</span>'

    def colored_compare(label, old_value, new_value):
        if old_value is None and new_value is None:
            return ""
        if old_value is None:
            return f'<span class="daily-level-label">{html.escape(label)}</span> <span class="daily-level-new">今日 {price_span(new_value, "up", "daily-price-new")}</span>'
        if new_value is None:
            return f'<span class="daily-level-label">{html.escape(label)}</span> <span class="daily-level-old">前日 {price_span(old_value, "flat")}</span> <span class="daily-level-muted">→ 無有效參考</span>'
        try:
            old_num, new_num = float(old_value), float(new_value)
            direction = "up" if new_num > old_num else ("down" if new_num < old_num else "flat")
        except (TypeError, ValueError):
            direction = "flat"
        return (f'<span class="daily-level-label">{html.escape(label)}</span> '
                f'{price_span(old_value, "flat", "daily-price-old")} '
                f'<span class="daily-level-arrow">→</span> '
                f'{price_span(new_value, direction, "daily-price-new")}')

    def event_detail_html(event):
        event = event if isinstance(event, dict) else {}
        category = str(event.get("category") or "")
        evidence = event.get("evidence") if isinstance(event.get("evidence"), dict) else {}
        if category == "watchlist_position":
            old = evidence.get("old") if isinstance(evidence.get("old"), dict) else {}
            new = evidence.get("new") if isinstance(evidence.get("new"), dict) else {}
            parts = []
            support = colored_compare("支撐", old.get("support"), new.get("support"))
            resistance = colored_compare("壓力", old.get("resistance"), new.get("resistance"))
            close = colored_compare("收盤", old.get("close"), new.get("close"))
            if support: parts.append(support)
            if resistance: parts.append(resistance)
            if close: parts.append(close)
            old_pos, new_pos = old.get("position"), new.get("position")
            if old_pos is not None and new_pos is not None and old_pos != new_pos:
                try:
                    pos_dir = "daily-score-up" if float(new_pos) > float(old_pos) else "daily-score-down"
                except (TypeError, ValueError):
                    pos_dir = "daily-score-flat"
                old_label = _level_score_label(old_pos)
                new_label = _level_score_label(new_pos)
                parts.append(
                    f'<span class="daily-score-change">位階 <b>{html.escape(old_label)}</b>'
                    f' → <b class="{pos_dir}">{html.escape(new_label)}</b>'
                    f' <small>（分數 {html.escape(str(old_pos))} → {html.escape(str(new_pos))}）</small></span>'
                )
            return ''.join(f'<div class="daily-event-line">{x}</div>' for x in parts) or '<div class="daily-event-line daily-level-muted">支撐／壓力有效參考不足</div>'
        if category == "watchlist":
            old = evidence.get("old") if isinstance(evidence.get("old"), dict) else {}
            new = evidence.get("new") if isinstance(evidence.get("new"), dict) else {}
            if old.get("total") is not None or new.get("total") is not None:
                try:
                    ov, nv = float(old.get("total")), float(new.get("total"))
                    cls = "daily-score-up" if nv > ov else ("daily-score-down" if nv < ov else "daily-score-flat")
                except (TypeError, ValueError):
                    cls = "daily-score-flat"
                return f'<div class="daily-event-line"><span class="daily-level-label">綜合分數</span> <b>{html.escape(str(old.get("total", "待確認")))}</b> → <b class="{cls}">{html.escape(str(new.get("total", "待確認")))}</b></div>'
        return f'<div class="daily-event-line">{html.escape(str(event.get("detail") or "依事件明細中的既有資料比較。"))}</div>'

    def timeline_rows(items, status_label, status_class, start=1):
        rows = []
        for idx, raw_event in enumerate(items or [], start):
            event = raw_event if isinstance(raw_event, dict) else {}
            level = html.escape(str(event.get("severity") or "B"))
            title_raw = str(event.get("title") or "")
            code, name = event_code_and_name(event)
            # 若事件標題本身只有「你的8996...」，把它改成「8996｜股票名稱」層級，
            # 讓使用者第一眼先看到是哪一檔，再看發生什麼事。
            clean_title = title_raw
            if code and name:
                clean_title = clean_title.replace(f"你的{code}", "").strip(" ：:｜|")
                if not clean_title:
                    clean_title = "今日變化"
            else:
                clean_title = title_raw
            stock_html = ""
            if code:
                stock_html = f'<div class="daily-event-stock"><span class="daily-event-code">{html.escape(code)}</span><b>{html.escape(name or code)}</b></div>'
            title_html = f'<div class="daily-event-title"><strong>{html.escape(clean_title)}</strong></div>'
            detail_html = event_detail_html(event)
            rows.append(f'''<article class="daily-event timeline-{status_class} level-{level}">
              <div class="daily-event-top"><span class="event-status event-status-{status_class}">{status_label}</span>{stock_html}</div>
              {title_html}
              <div class="daily-event-detail">{detail_html}</div>
            </article>''')
        return "".join(rows)

    # 首頁與盤前完整頁採同一資訊層級：先給最高優先級 3 項，
    # 其餘資料不刪除，放進未預設開啟的 details，避免首頁被 20～30 項事件淹沒。
    new_events = [event for event in (timeline.get("new") or [])
                  if isinstance(event, dict)]
    ongoing_events = [event for event in (timeline.get("ongoing") or [])
                      if isinstance(event, dict)]
    resolved_events = [event for event in (timeline.get("resolved") or [])
                       if isinstance(event, dict)]
    current_events = new_events + ongoing_events
    visible_events = current_events[:3]
    visible_new_count = min(len(new_events), len(visible_events))
    timeline_html = timeline_rows(visible_events[:visible_new_count], "新", "new")
    timeline_html += timeline_rows(visible_events[visible_new_count:], "續", "ongoing",
                                   visible_new_count + 1)

    visible_ongoing_count = max(0, len(visible_events) - visible_new_count)
    extra_new_events = new_events[visible_new_count:]
    extra_ongoing_events = ongoing_events[visible_ongoing_count:]
    extra_count = len(extra_new_events) + len(extra_ongoing_events) + len(resolved_events)
    extra_html = timeline_rows(extra_new_events, "新", "new", visible_new_count + 1)
    extra_html += timeline_rows(extra_ongoing_events, "續", "ongoing", visible_ongoing_count + 1)
    if resolved_events:
        if extra_html:
            extra_html += '<div class="timeline-divider">✓ 昨日事件已解除</div>'
        else:
            extra_html = '<div class="timeline-divider">✓ 昨日事件已解除</div>'
        extra_html += timeline_rows(resolved_events, "解", "resolved")
    if extra_html:
        events_html = timeline_html
        if events_html:
            events_html += (f'<details class="home-more-events">'
                            f'<summary>查看其餘 {extra_count} 個變化</summary>'
                            f'{extra_html}</details>')
        else:
            events_html = (f'<div class="daily-empty"><b>今日沒有新的重大提醒</b></div>'
                           f'<details class="home-more-events">'
                           f'<summary>查看其餘 {extra_count} 個變化</summary>'
                           f'{extra_html}</details>')
    elif timeline_html:
        events_html = timeline_html
    else:
        state_icon = "🕘" if signal_state["kind"] == "not_updated" else ("📌" if signal_state["kind"] == "baseline" else "😴")
        events_html = f'''<div class="daily-empty">
      <b>{state_icon} {html.escape(signal_state["title"])}</b><br><span>{html.escape(signal_state["detail"])}</span>
    </div>'''

    def rank_line(board):
        s = rank_status[board]
        if s["rank"] is None:
            return f'''<div class="rank-mini"><span>{s["label"]}</span><b>尚未上榜</b><small>累積有效紀錄後開始顯示</small></div>'''
        if s["delta"] is None:
            return f'''<div class="rank-mini"><span>{s["label"]}</span><b>#{s["rank"]}</b><small>收盤紀錄後更新排名變化</small></div>'''
        previous_label = "前次收盤"
        if s["direction"] == "up":
            movement = f'<em class="up">↑ {s["delta"]} 名</em>'
            streak = f"・連續 {s['streak']} 次上升" if s["streak"] >= 2 else ""
        elif s["direction"] == "down":
            movement = f'<em class="down">↓ {abs(s["delta"])} 名</em>'
            streak = f"・連續 {s['streak']} 次下降" if s["streak"] >= 2 else ""
        else:
            movement, streak = '<em class="flat">— 無變化</em>', ""
        return f'''<div class="rank-mini"><span>{s["label"]}</span><b>#{s["rank"]} {movement}</b><small>{previous_label} #{s["previous"]}{streak}</small></div>'''

    def contribution_basis_text(holding, compact=False):
        basis = holding.get("contribution_basis")
        if basis == "intraday_trade_segments":
            if holding.get("fully_reduced_today"):
                return ("今日已全數賣出，只計算賣出前的實際跌幅"
                        if compact else
                        "今日貢獻按成交價切段計算；全數賣出後的股價漲跌不再算入組合")
            return ("依今日成交價切段計算" if compact else
                    "今日貢獻依交易前後實際持股與成交價切段計算")
        if not holding.get("reduced_today") and not holding.get("contribution_basis", "").endswith("fallback"):
            return f"佔你的組合 {holding['weight']:.1f}%"
        current_text = ("目前已刪除（0.0%）" if holding.get("fully_reduced_today")
                        else f"目前權重 {holding.get('current_weight', 0):.1f}%")
        if holding.get("contribution_basis") == "current_fallback":
            return (f"今日交易價格資料不足，暫用目前權重 {holding.get('current_weight', 0):.1f}%"
                    if compact else
                    f"今日交易價格資料不足，暫以目前權重 {holding.get('current_weight', 0):.1f}% 顯示")
        return (f"操作前 {holding.get('daily_opening_shares', 0):,} 股／{holding.get('weight', 0):.1f}% → {current_text}"
                if compact else
                f"操作前 {holding.get('daily_opening_shares', 0):,} 股、{holding.get('weight', 0):.1f}%；{current_text}")

    def realized_today_text(holding):
        if not holding.get("reduced_today"):
            return ""
        value = holding.get("today_realized_pl")
        if value is None:
            return "今日已實現損益：無正式賣出紀錄"
        try:
            return f"今日已實現損益：{float(value):+,.0f} 元"
        except (TypeError, ValueError):
            return "今日已實現損益：資料待確認"

    gain_html = (
        f"{html.escape(str(biggest_gain['name']))} {fmt_pct(biggest_gain_pct)}"
        f"<small class=\"contribution-note\">{html.escape(contribution_basis_text(biggest_gain, compact=True))}</small>"
        if biggest_gain and biggest_gain_pct is not None and biggest_gain_contribution is not None
        else "—")
    loss_html = (
        f"{html.escape(str(biggest_loss['name']))} {fmt_pct(biggest_loss_pct)}"
        f"<small class=\"contribution-note\">{html.escape(contribution_basis_text(biggest_loss, compact=True))}</small>"
        if biggest_loss and biggest_loss_pct is not None and biggest_loss_contribution is not None
        else "—")

    # 第一屏只放一個由真實資料決定的「今天先看這裡」，不自行生成訊號。
    # 優先順序：盤前事件 > 持股下跌 > 持股上漲 > 排名變化 > 無重大提醒。
    focus_href, focus_cta = "/web/premarket", "查看今日變化"
    focus_class = "focus-market"
    if events:
        focus_kicker = "市場有新變化"
        focus_title = str(events[0].get("title") or "今日有新的市場變化")
        focus_detail = (f"今日已偵測 {len(events)} 個變化，先看優先級最高的事件。")
    else:
        loss_pct = biggest_loss_pct
        gain_pct = biggest_gain_pct
        if biggest_loss and loss_pct is not None and biggest_loss_contribution is not None:
            focus_kicker = "先看你的持股"
            focus_title = f"{html.escape(str(biggest_loss['name']))} 今日 {loss_pct:+.2f}%"
            focus_detail = (f"這檔持股對組合拖累 {abs(biggest_loss_contribution):.2f} 個百分點，"
                            "查看完整持股與提醒。")
            focus_href, focus_cta, focus_class = "/web/positions", "查看持股", "focus-down"
        elif biggest_gain and gain_pct is not None and biggest_gain_contribution is not None:
            focus_kicker = "你的持股有變化"
            focus_title = f"{html.escape(str(biggest_gain['name']))} 今日 {gain_pct:+.2f}%"
            focus_detail = (f"這檔持股對組合貢獻 +{biggest_gain_contribution:.2f} 個百分點，"
                            "查看組合貢獻與完整資料。")
            focus_href, focus_cta, focus_class = "/web/positions", "查看持股", "focus-up"
        else:
            moved = next((rank_status[b] for b in ("short", "long")
                          if rank_status[b].get("direction") in ("up", "down")), None)
            if moved:
                focus_kicker = "你的排行榜有變化"
                direction_text = "上升" if moved.get("direction") == "up" else "下降"
                focus_title = f"{moved['label']}排名{direction_text}至 #{moved['rank']}"
                focus_detail = f"昨日 #{moved['previous']}，查看完整排行榜戰況。"
                focus_href, focus_cta, focus_class = "/web/leaderboard", "查看排行榜", "focus-rank"
            else:
                focus_kicker = "今天先確認狀態"
                focus_title = "今天沒有新的重大提醒"
                focus_detail = "市場與你的持股目前沒有符合提醒規則的新變化。"
                focus_href, focus_cta, focus_class = "/web/positions", "查看持股", "focus-quiet"

    focus_html = f'''<section class="daily-focus {focus_class}">
  <div class="daily-focus-head"><span>{html.escape(focus_kicker)}</span><small>今日焦點</small></div>
  <h2>{html.escape(focus_title)}</h2>
  <p>{html.escape(focus_detail)}</p>
  <a href="{focus_href}">{html.escape(focus_cta)} →</a>
</section>'''
    market_text = (fmt_pct(market_pct) if market_pct is not None
                   else "—" if closed_label else "資料尚未更新")
    # 今日組合不可回退成持有至今的未實現損益率；兩者口徑不同。
    portfolio_text = fmt_pct(portfolio_pct) if portfolio_pct is not None else "資料不足"
    relative_text = fmt_pct(relative) if relative is not None else "資料不足"

    quote_text = _homepage_quote_for(display_date)

    quote_rows = [h.get("price") for h in holdings
                  if isinstance(h.get("price"), dict)]
    final_quote_rows = [p for p in quote_rows if p.get("close_is_final")]
    if _taiwan_post_close() and quote_rows:
        if len(final_quote_rows) == len(quote_rows):
            close_sync_note = (f"收盤後已同步官方最後成交／市撮價：{len(final_quote_rows)} 檔，"
                               "資料時間以各檔回傳的 13:30 收盤撮合為準。")
        elif final_quote_rows:
            close_sync_note = (f"收盤資料部分同步：官方最後成交／市撮價 {len(final_quote_rows)}／"
                               f"{len(quote_rows)} 檔，其餘資料待官方回傳，未把盤中價標成正式收盤。")
        else:
            close_sync_note = ("官方收盤資料尚未回傳；目前不把盤中報價冒充正式收盤，"
                               "請稍後重新整理。")
    else:
        close_sync_note = "盤中行情會隨市場更新；收盤後切換至官方最後成交／市撮價。"

    portfolio_pct_class = "up" if (portfolio_pct or 0) > 0 else "down" if (portfolio_pct or 0) < 0 else "flat"
    pl_class = "up" if (pl_total or 0) > 0 else "down" if (pl_total or 0) < 0 else "flat"

    def contribution_detail_rows(entries, value_class):
        if not entries:
            return '<div class="hv2-empty">目前沒有可顯示的項目。</div>'
        rows = []
        _mx = max([abs(_e[2]) for _e in entries] + [0.0001])
        for idx, (holding, pct, contribution) in enumerate(entries, 1):
            code = html.escape(str(holding.get("code") or ""))
            detail_basis = html.escape(contribution_basis_text(holding))
            realized_text = realized_today_text(holding)
            realized_note = (f'・今日已實現 {html.escape(realized_text)}' if realized_text else '')
            detail_html = (f'<div class="hv2-chart-detail" data-hv2-chart-detail hidden>'
                           f'個股漲跌 {pct:+.2f}%・{detail_basis}{realized_note}</div>')
            rows.append(
                f'''<div class="hv2-row" data-hv2-item data-home-chart-row data-code="{code}" data-name="{html.escape(str(holding['name']), quote=True)}" data-contribution="{contribution:.6f}" data-stock-pct="{pct:.6f}" data-no-haptic><div class="hv2-row-main"><b>{html.escape(str(holding['name']))}{f' <small>({code})</small>' if code else ''}</b><i class="hv2-cbar"><i style="width:{min(100.0, abs(contribution) / _mx * 100.0):.0f}%"></i></i></div><strong class="{value_class}">{contribution:+.2f} 個百分點</strong>{detail_html}</div>''')
        return ''.join(rows)

    positive_lead = positive_entries[0] if positive_entries else None
    negative_lead = negative_entries[0] if negative_entries else None
    _contribution_day_label = "今日" if contribution_target_day == calendar_today else f"最近交易日（{contribution_target_day:%m/%d}）"
    if positive_lead and negative_lead:
        impact_sentence = (f"{_contribution_day_label}主要是 {negative_lead[0]['name']} 拉低組合，"
                           f"{positive_lead[0]['name']} 幫忙抵銷部分跌幅。")
    elif negative_lead:
        impact_sentence = f"{_contribution_day_label}組合主要受到 {negative_lead[0]['name']} 影響而下跌。"
    elif positive_lead:
        impact_sentence = f"{_contribution_day_label}組合主要受到 {positive_lead[0]['name']} 支撐。"
    else:
        impact_sentence = "目前沒有足夠行情資料判斷是哪幾檔影響組合。"

    def impact_lead_card(entry, title, value_class):
        if not entry:
            return f'''<div class="impact-lead impact-muted"><small>{title}</small><b>目前沒有資料</b></div>'''
        holding, pct, contribution = entry
        amount_text = f"增加約 {abs(contribution):.2f}%" if contribution > 0 else f"減少約 {abs(contribution):.2f}%"
        change_word = "上漲" if pct > 0 else "下跌"
        realized_text = realized_today_text(holding)
        realized_html = (f'<small class="impact-realized {"up" if holding.get("today_realized_pl", 0) >= 0 else "down"}">'
                         f'{html.escape(realized_text)}</small>' if realized_text else "")
        amount_label = "增加約" if contribution > 0 else "減少約"
        amount_value = f"{abs(contribution):.2f}%"
        return f'''<div class="impact-lead {value_class}">
  <small>{title}</small><h3>{html.escape(str(holding['name']))}</h3>
  <p>{holding_day_word(holding)}{change_word} {abs(pct):.2f}%・{html.escape(contribution_basis_text(holding, compact=True))}</p>
  <strong><span>對整體組合{amount_label}</span><b>{amount_value}</b></strong>
 </div>'''

    # Reference layout: each side lists every real entry; the group shows four and folds the rest.
    # Zero-contribution / unchanged holdings are excluded from both ranked lists.
    positive_entries = [e for e in positive_entries if e[2] > 0]
    negative_entries = [e for e in negative_entries if e[2] < 0]
    positive_count = len(positive_entries)
    negative_count = len(negative_entries)
    positive_display_count = positive_count
    negative_display_count = negative_count
    basis_notice = ""
    has_intraday_basis = any(h.get("contribution_basis") == "intraday_trade_segments"
                             for h in contribution_holdings if h.get("reduced_today"))
    if has_intraday_basis:
        realized_summary = (f"・今日正式已實現損益 {realized_today_total:+,.0f} 元"
                            if realized_by_code else "")
        basis_notice = (f'<div class="contribution-basis-notice"><b>今日有 {len(reduced_contribution_holdings)} 檔持股異動：</b>'
                        f'貢獻依成交價切段計算；賣出後的漲跌不再算進你的組合{html.escape(realized_summary)}</div>')
    elif basis_fallback:
        basis_notice = ('<div class="contribution-basis-notice fallback"><b>今日有交易，但成交價格資料不足：</b>'
                        '相關標的暫用可驗證的目前權重計算，避免製造假的日內精度。</div>')
    # +/- 貢獻：主卡 + 正負各 5 檔明細。只改這一區，其餘首頁維持原樣。
    positive_rows_html = contribution_detail_rows(positive_entries, "up")
    negative_rows_html = contribution_detail_rows(negative_entries, "down")
    contribution_groups = (
        _hv2_group_html("up", "拉抬", impact_counts[0], positive_rows_html, limit=4, total=impact_sums[0])
        + _hv2_group_html("down", "拖累", impact_counts[1], negative_rows_html, limit=4, total=impact_sums[1]))
    contribution_html = contribution_groups


    if display_date != calendar_today and display_snapshot.get("source_date"):
        hero_eyebrow = (f"最近交易日 {display_snapshot['source_date']}　·　"
                        f"下次盤前 {display_snapshot.get('briefing_date') or display_date}")
    else:
        hero_eyebrow = f"TODAY · {display_date.strftime('%Y / %m / %d')}"

    portfolio_label = "你的組合（今日基準）" if has_pretrade_basis else "你的組合"
    home_intraday_script = ""
    # 盤中開啟的頁面需要收盤後補上正式收盤結果；收盤後新開的頁面也要執行一次同步，
    # 避免只有大盤更新、今日組合／相對大盤仍停在舊的「資料不足」。
    if intraday_window or _taiwan_post_close():
        home_intraday_script = price_limits.JS + r'''<script>
(function(){
  var timer=null,busy=false,stopped=false,disposed=false,marketEl=document.querySelector('[data-home-market-pct]');
  if(!marketEl)return;
  var homeRoot=marketEl.closest('#hv2'),refreshButton=homeRoot.querySelector('[data-home-quote-refresh]');
  var scrollAt=-Infinity,contributionTimer=null,pendingContribution=null,requestController=null,manualTimer=null;
  function onScroll(){scrollAt=performance.now();}
  window.addEventListener('scroll',onScroll,{passive:true});
  function token(){try{return new URLSearchParams(window.location.search).get('t')||localStorage.getItem('stockbot_web_token')||''}catch(e){return ''}}
  function esc(v){return String(v==null?'—':v).replace(/[&<>'"]/g,function(c){return({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'})[c]})}
  function pct(v){var n=Number(v);if(!Number.isFinite(n))return '資料尚未更新';return '<span class="'+(n>0?'up':n<0?'down':'flat')+'">'+(n>0?'+':'')+n.toFixed(2)+'%</span>'}
  function schedule(){
    if(timer)clearTimeout(timer);
    if(disposed)return;
    // 停掉之後改成每 5 分鐘探一次，而不是永久停止。
    // 原本 stopped=true 就再也不排程，收盤後開著的頁面隔天開盤也不會恢復，
    // 使用者只會看到「盤中已結束」而價格永遠不動。
    timer=setTimeout(refresh, stopped ? 300000 : 5000);
  }
  function setHtml(selector,value){var el=document.querySelector(selector);if(el&&el.innerHTML!==value)el.innerHTML=value;}
  function setText(el,value){if(el&&el.textContent!==value)el.textContent=value;}
  function updateQuote(el,value,markup){
    if(!el)return;
    var field=markup?'innerHTML':'textContent';
    if(el[field]===value)return;
    var previous=el.textContent;
    el[field]=value;
    window.StockBotDashboardMotion?.quote(el,previous,el.textContent);
  }
  function queueContributions(positive,negative,counts,sums){
    pendingContribution={positive:positive,negative:negative,counts:counts,sums:sums};
    if(contributionTimer)clearTimeout(contributionTimer);
    function settle(){
      var wait=200-(performance.now()-scrollAt);
      if(wait>0){contributionTimer=setTimeout(settle,wait);return;}
      if(disposed||!homeRoot.isConnected)return;
      var next=pendingContribution;
      var split=homeRoot.querySelector('[data-impact-split]');
      if(split){split.dataset.counts=Array.isArray(next.counts)?next.counts.join(','):'';split.dataset.sums=Array.isArray(next.sums)?next.sums.join(','):'';}
      setHtml('[data-home-impact-lead="positive"]',leadHtml(next.positive[0],'幫你撐住組合','impact-up'));
      setHtml('[data-home-impact-lead="negative"]',leadHtml(next.negative[0],'主要拖累組合','impact-down'));
      patchContributionRows(homeRoot.querySelector('[data-home-contribution-rows="positive"]'),next.positive,'up');
      patchContributionRows(homeRoot.querySelector('[data-home-contribution-rows="negative"]'),next.negative,'down');
      setText(homeRoot.querySelector('[data-home-positive-count]'),String(next.positive.length));
      setText(homeRoot.querySelector('[data-home-negative-count]'),String(next.negative.length));
      homeRoot.dispatchEvent(new CustomEvent('home:contributionsupdated'));
    }
    settle();
  }
  function realized(item){if(item.realized_pl==null)return '';var n=Number(item.realized_pl);if(!Number.isFinite(n))return '';return '<small class="impact-realized '+(n>=0?'up':'down')+'">今日已實現損益：'+(n>=0?'+':'')+n.toLocaleString('zh-TW',{maximumFractionDigits:0})+' 元</small>';}
  function leadHtml(item,title,kind){if(!item)return '<div class="impact-lead impact-muted"><small>'+esc(title)+'</small><b>目前沒有資料</b></div>';var change=item.pct>0?'上漲':'下跌',amount=item.contribution>0?'增加約':'減少約';return '<div class="impact-lead '+kind+'"><small>'+esc(title)+'</small><h3>'+esc(item.name)+'</h3><p>今天'+change+' '+Math.abs(Number(item.pct)).toFixed(2)+'%・'+esc(item.basis_text)+'</p><strong><span>對整體組合'+amount+'</span><b>'+Math.abs(Number(item.contribution)).toFixed(2)+'%</b></strong></div>'; }
  function rowsHtml(items,kind){if(!items||!items.length)return '<div class="hv2-empty">目前沒有可顯示的項目。</div>';var mx=Math.max.apply(null,items.map(function(x){return Math.abs(Number(x.contribution))||0;}).concat([0.0001]));return items.map(function(item){var contribution=Number(item.contribution)||0,pct=Number(item.pct)||0,realizedText=item.realized_pl==null?'':'・今日已實現 '+esc(Number(item.realized_pl).toLocaleString('zh-TW',{maximumFractionDigits:0}))+' 元';return '<div class="hv2-row" data-hv2-item data-home-chart-row data-code="'+esc(item.code||'')+'" data-name="'+esc(item.name)+'" data-contribution="'+contribution.toFixed(6)+'" data-stock-pct="'+pct.toFixed(6)+'" data-no-haptic><div class="hv2-row-main"><b>'+esc(item.name)+'</b><i class="hv2-cbar"><i style="width:'+Math.min(100,Math.abs(contribution)/mx*100).toFixed(0)+'%"></i></i></div><strong class="'+kind+'">'+(contribution>0?'+':'')+contribution.toFixed(2)+' 個百分點</strong><div class="hv2-chart-detail" data-hv2-chart-detail hidden>個股漲跌 '+(pct>0?'+':'')+pct.toFixed(2)+'%・'+esc(item.basis_text)+realizedText+'</div></div>';}).join('');}
  function patchContributionRows(container,items,kind){
    if(!container)return;
    if((!items||!items.length)&&!container.querySelector('[data-home-chart-row]')&&container.querySelector('.hv2-empty'))return;
    var oldRows=Array.prototype.slice.call(container.querySelectorAll('[data-home-chart-row]')),byKey=new Map(),kept=new Set();
    oldRows.forEach(function(row){byKey.set(row.dataset.code||row.dataset.name,row);});
    (items||[]).forEach(function(item,index){
      var key=String(item.code||item.name),row=byKey.get(key);
      if(!row){var wrapper=document.createElement('div');wrapper.innerHTML=rowsHtml([item],kind);row=wrapper.firstElementChild;row.hidden=true;}
      kept.add(row);
      row.dataset.code=String(item.code||'');row.dataset.name=String(item.name||'');
      row.dataset.contribution=(Number(item.contribution)||0).toFixed(6);row.dataset.stockPct=(Number(item.pct)||0).toFixed(6);
      var label=row.querySelector('.hv2-row-main>b'),labelHtml=esc(item.name)+(item.code?' <small>('+esc(item.code)+')</small>':'');
      if(label&&label.innerHTML!==labelHtml)label.innerHTML=labelHtml;
      var stock=Number(item.pct)||0,realizedText=item.realized_pl==null?'':'・今日已實現 '+Number(item.realized_pl).toLocaleString('zh-TW',{maximumFractionDigits:0})+' 元';
      setText(row.querySelector('[data-hv2-chart-detail]'),'個股漲跌 '+(stock>0?'+':'')+stock.toFixed(2)+'%・'+String(item.basis_text||'')+realizedText);
      var current=container.children[index];if(current!==row)container.insertBefore(row,current||null);
    });
    oldRows.forEach(function(row){if(!kept.has(row))row.remove();});
    Array.prototype.slice.call(container.querySelectorAll('.hv2-empty')).forEach(function(el){el.remove();});
    if(!items||!items.length){var empty=document.createElement('div');empty.className='hv2-empty';empty.textContent='目前沒有可顯示的項目。';container.appendChild(empty);}
  }
  // 主卡的總市值、總損益跟著同一批股價走；只更新「今天」會讓兩邊對不起來。有一檔缺價就先不動。
  function updateHoldingTotals(quotes){
    if(window.StockBotFugle&&window.StockBotFugle.active())return;
    var value=0,profit=0,cost=0,ready=true,cards=document.querySelectorAll('#hv2 .hv2-hold[data-code]');
    cards.forEach(function(card){
      var q=quotes[card.dataset.code],close=Number(q&&q.close),amount=close*Number(card.dataset.shares),paid=Number(card.dataset.cost);
      if(!(amount>0)||!(paid>0)){ready=false;return;}
      value+=amount;cost+=paid;profit+=amount*(1-Number(card.dataset.exitRate||0))-paid;
    });
    if(!cards.length||!ready)return;
    var total=document.querySelector('[data-home-privacy-card] .hv2-px[data-home-sensitive]'),gain=document.querySelector('#hv2 .hv2-head-r>b');
    if(total){var shown=Math.round(value).toLocaleString('en-US');total.dataset.homeOriginal=shown;if(window.__stockbotHomePrivacyMasked!==true)setText(total,shown);}
    if(gain)updateQuote(gain,pct(profit/cost*100),true);
  }
  function updateHoldingQuotes(quotes,amounts){
    document.querySelectorAll('#hv2 .hv2-hold[data-code]').forEach(function(card){
      var q=quotes[card.dataset.code];if(!q||q.close==null||!Number.isFinite(Number(q.close))||Number(q.close)<=0)return;
      var price=card.querySelector('[data-home-holding-price]'),day=card.querySelector('[data-home-holding-day]');
      updateQuote(price,Number(q.close).toLocaleString('zh-TW',{minimumFractionDigits:2,maximumFractionDigits:2}).replace(/[.]00$/,''));
      var gain=card.querySelector('[data-home-holding-gain]'),amount=amounts[card.dataset.code];
      if(gain&&amount!=null){var money=(amount>0?'+':'')+Number(amount).toLocaleString('en-US');gain.dataset.homeOriginal=money;gain.classList.toggle('up',amount>0);gain.classList.toggle('down',amount<0);if(window.__stockbotHomePrivacyMasked!==true)setText(gain,money);card.dataset.gain=amount;}
      var total=card.querySelector('[data-home-holding-total]'),cost=Number(card.dataset.cost);
      if(total&&cost>0){var profit=Number(q.close)*Number(card.dataset.shares)*(1-Number(card.dataset.exitRate||0))-cost,share=card.querySelector('[data-home-holding-total-pct]'),shown=(profit>0?'+':'')+Math.round(profit).toLocaleString('en-US');card.dataset.pnl=profit;total.dataset.homeOriginal=shown;if(window.__stockbotHomePrivacyMasked!==true)setText(total,shown);if(share)setText(share,(profit>0?'+':'')+(profit/cost*100).toFixed(2)+'%');[total,share].forEach(function(node){if(node){node.classList.toggle('up',profit>0);node.classList.toggle('down',profit<0);}});}
      if(day&&q.pct!=null){updateQuote(day,pct(q.pct),true);day.dataset.lim=window.sbLimit?window.sbLimit(q.close,q.pct,card.dataset.code):'';}
      var stamp=(q.source||'來源未提供')+' · 行情 '+(q.updated_at||'時間未提供')+' · 讀取 '+(q.fetched_at||'時間未提供');
      if(price)price.title=stamp;
      var source=card.querySelector('[data-home-holding-source]');setText(source,stamp);
    });
  }
  function refreshMarket(){
    var marketUrl='/web/api/taiex/intraday',marketToken=token();
    if(marketToken)marketUrl+='?t='+encodeURIComponent(marketToken);
    fetch(marketUrl,{credentials:'same-origin',cache:'no-store'}).then(function(response){
      if(!response.ok)throw new Error((response.status>=500?'伺服器暫時忙碌，請稍後再試':response.status===401||response.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return response.json();
    }).then(function(data){
      if(!data.market_open)return;
      var market=data.market;
      if(market&&market.pct!=null){
        marketEl.innerHTML=pct(market.pct);
        var freshness=document.querySelector('[data-home-market-freshness]');
        if(freshness)freshness.textContent=(market.stale?'最近有效行情・':'')+(market.source||'TWSE MIS 即時加權指數')+(market.updated_at?'・更新 '+market.updated_at:'');
      }
    }).catch(function(){});
  }
  function quoteViewStamp(value){
    var match=String(value||'').match(/\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?/);
    return match?Date.parse(match[0].replace(' ','T')+'+08:00')||0:0;
  }
  function applyHome(data){
    if(!marketEl.isConnected)return;
      // 即使已收盤，也必須先套用 API 回傳的「今日正式收盤」資料；不能因 market_open=false
      // 就在前端提早 return，讓頁面永久停留在收盤前的「資料不足」。
      if(data.market_open&&stopped){stopped=false;var t0=document.querySelector('[data-home-live-title]');if(t0)t0.textContent='盤中更新中';}
      var market=data.market,portfolio=data.portfolio||{};
      var homeRoot=document.getElementById('hv2'),incomingAt=quoteViewStamp(data.fetched_at);
      if(homeRoot&&Number(homeRoot.dataset.quoteViewAt||0)>incomingAt&&incomingAt>0)return;
      var currentFreshness=document.querySelector('[data-home-market-freshness]'),marketAt=quoteViewStamp(market&&market.updated_at),previousMarketAt=quoteViewStamp(currentFreshness&&currentFreshness.textContent);
      if(market&&market.pct!=null&&marketAt>=previousMarketAt){updateQuote(marketEl,pct(market.pct),true);var freshness=document.querySelector('[data-home-market-freshness]');if(freshness)freshness.textContent=(market.stale?'最近有效行情・更新中・':'')+(market.source||'TWSE MIS 即時加權指數')+(market.updated_at?'・更新 '+market.updated_at:'');}
      else if(!market||market.pct==null){if(!/%/.test(marketEl.textContent)){marketEl.textContent='資料尚未更新';var missing=document.querySelector('[data-home-market-freshness]');if(missing)missing.textContent='即時 TAIEX 暫時無法取得，未使用日K資料';}}
      var quality=document.querySelector('[data-home-quote-quality]');
      if(quality&&data.quote_freshness)quality.textContent=data.quote_freshness.text;
      var liveReady=portfolio.ready!==false&&!(portfolio.pct==null&&Number(portfolio.stale_count||0)>0);
      if(!liveReady){
        var waitingTitle=document.querySelector('[data-home-live-title]'),waitingNote=document.querySelector('[data-home-live-note]');
        if(waitingTitle)waitingTitle.textContent='今天行情同步中';
        if(waitingNote)waitingNote.textContent='等待最新行情';
        return;
      }
      var todayBox=homeRoot&&homeRoot.querySelector('[data-home-today]');
      if(liveReady&&todayBox&&portfolio.base_value){todayBox.dataset.base=portfolio.base_value;todayBox.dataset.pct=portfolio.pct==null?'':portfolio.pct;}
      if(liveReady&&portfolio.pct!=null){
        if(homeRoot&&!data.view_retained)homeRoot.dataset.quoteViewAt=String(Math.max(Number(homeRoot.dataset.quoteViewAt||0),incomingAt));
        var nextPortfolio=Number(portfolio.pct), currentEl=document.querySelector('[data-home-portfolio-pct]');
        var currentText=currentEl?String(currentEl.textContent||'').replace(/[^0-9+\-.]/g,''):'';
        var currentValue=Number(currentText);
        if(!currentText||!Number.isFinite(currentValue)||Math.abs(currentValue-nextPortfolio)>0.00001)updateQuote(currentEl,pct(nextPortfolio),true);
      }else if(liveReady){
        // Loading gaps keep the previous view above; only a missing baseline reaches this branch.
        setHtml('[data-home-portfolio-pct]','資料不足');
      }
      if(liveReady){
        updateQuote(homeRoot.querySelector('[data-home-relative]'),portfolio.relative!=null?pct(portfolio.relative):(portfolio.pct==null?'資料不足':'—'),true);
      }
      if(liveReady){updateHoldingQuotes(data.quotes||{},portfolio.day_amounts||{});updateHoldingTotals(data.quotes||{});}
      var positive=liveReady?(portfolio.positive||[]):null,negative=liveReady?(portfolio.negative||[]):null;
      if(liveReady)queueContributions(positive,negative,portfolio.impact_counts,portfolio.impact_sums);
      // 尚未取得今日報價的檔要說出來，不能讓它們無聲消失——
      // 使用者會以為自己看漏了，或以為那幾檔今天沒動。
      var staleEl=document.querySelector('.impact-stale');
      var staleNames=portfolio.stale_names||[],staleCount=Number(portfolio.stale_count||0);
      if(staleEl&&liveReady){
        if(staleCount){
          staleEl.textContent=staleNames.map(esc).join('、')
            +(staleCount>staleNames.length?(' 等 '+staleCount+' 檔'):'')
            +' 尚未取得足夠新的盤中報價，暫不計入今日貢獻；取得有效行情後會自動補上。';
          staleEl.style.display='';
        }else{
          staleEl.style.display='none';
        }
      }
      var title=document.querySelector('[data-home-live-title]'),note=document.querySelector('[data-home-live-note]');
      if(data.view_retained){setText(title,'行情更新中');setText(note,'等待最新行情');schedule();return;}
      var stamp=String(data.fetched_at||'').match(/\d{2}:\d{2}/);
      setText(note,stamp?stamp[0]+' 更新':'');
      if(!data.market_open){stopped=true;setText(title,'已收盤');schedule();return;}
      setText(title,'盤中行情');
  }
  function finishManual(ok){
    if(!manualTimer)return;
    clearTimeout(manualTimer);manualTimer=null;
    refreshButton.disabled=false;
    setText(refreshButton,ok?'更新行情':'重試行情');
  }
  function accept(data){
    if(disposed)return;
    applyHome(data);
    if(data.portfolio&&data.portfolio.ready!==false&&!data.view_retained)finishManual(true);
  }
  function onFugle(e){if(e.detail&&e.detail.home)accept(e.detail.home);}
  document.addEventListener('stockbot:fuglequotes',onFugle);
  function refresh(){
    // 大盤與持股由同一份績效 payload 回傳，避免每輪再獨立打一次 MIS 指數請求，
    // 減少重複連線與上游競爭；背景更新完成後由同一 API 一次更新兩者。
    // stopped 時仍然要送出請求（間隔已拉長到 5 分鐘），
    // 由伺服器的 market_open 決定要不要恢復——判斷時段的事交給伺服器，
    // 前端自己算時區在 iOS Safari 上出過事（持股頁那個 bug）。
    if(disposed)return;
    if(document.hidden||busy){schedule();return;}
    if(window.StockBotFugle&&window.StockBotFugle.active()){window.StockBotFugle.request();schedule();return;}
    busy=true;
    var url='/web/api/portfolio/intraday',t=token();if(t)url+='?t='+encodeURIComponent(t);
    requestController=window.AbortController?new AbortController():null;
    fetch(url,Object.assign({credentials:'same-origin',cache:'no-store'},requestController?{signal:requestController.signal}:{})).then(function(response){if(!response.ok)throw new Error((response.status>=500?'伺服器暫時忙碌，請稍後再試':response.status===401||response.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return response.json();}).then(function(data){
      if(window.StockBotFugle&&window.StockBotFugle.active())return;
      accept(data);
    }).catch(function(){if(!disposed){setText(homeRoot.querySelector('[data-home-live-note]'),'暫時無法更新行情');finishManual(false);}}).finally(function(){busy=false;requestController=null;schedule();});
  }
  function onVisibility(){if(!document.hidden)refresh();}
  document.addEventListener('visibilitychange',onVisibility);
  if(refreshButton)refreshButton.onclick=function(){
    refreshButton.disabled=true;setText(refreshButton,'更新中…');
    manualTimer=setTimeout(function(){finishManual(false);},12000);
    refresh();
  };
  document.addEventListener('stockbot:pageleaving',function dispose(){
    disposed=true;clearTimeout(timer);clearTimeout(contributionTimer);clearTimeout(manualTimer);
    if(requestController)requestController.abort();
    window.removeEventListener('scroll',onScroll);
    document.removeEventListener('visibilitychange',onVisibility);
    document.removeEventListener('stockbot:fuglequotes',onFugle);
    document.removeEventListener('stockbot:pageleaving',dispose);
  });
  // 完整頁面伺服器端已同步抓完全部持股與大盤；不要立刻再打第二輪，
  // 避免首頁剛顯示就重複佔用 MIS。之後每 5 秒查詢一次完成結果。
  schedule();
})();
</script>'''
    # V284 Home Dashboard: render holdings preview locally inside this function.
    # Keep this strictly display-only; never modify portfolio or contribution calculations.
    _home_preview_rows = []
    _home_preview_total = 0.0
    for _h in (holdings or []):
        try:
            _code = str(_h.get("code") or "").strip()
            _name = str(_h.get("name") or _code or "未命名").strip()
            _shares = float(_h.get("shares") or _h.get("quantity") or _h.get("qty") or 0)
            _quote = price_map.get(_code) if isinstance(price_map, dict) else None
            if isinstance(_quote, dict):
                _price = next((float(_quote[k]) for k in ("price", "close", "last", "current_price") if _quote.get(k) not in (None, "")), None)
            else:
                _price = float(_quote) if _quote not in (None, "") else None
            if _price is None:
                _raw_price = _h.get("current_price", _h.get("market_price", _h.get("price")))
                if isinstance(_raw_price, dict):
                    _price = next((float(_raw_price[k]) for k in ("price", "close", "last", "current_price") if _raw_price.get(k) not in (None, "")), None)
                elif _raw_price not in (None, ""):
                    _price = float(_raw_price)
            _value = max(0.0, _shares * _price) if _price is not None and _shares > 0 else 0.0
            _home_preview_total += _value
            _home_preview_rows.append({"code": _code, "name": _name, "shares": _shares, "price": _price, "value": _value})
        except (TypeError, ValueError, OverflowError):
            continue
    _home_preview_rows.sort(key=lambda _x: _x["value"], reverse=True)
    _home_alloc_colors = ["#1769aa", "#2b9bd8", "#8646c6", "#e64f91", "#f29a26", "#9aa8b7"]
    _home_alloc_parts, _home_alloc_legend = [], []
    _home_alloc_start = 0.0
    _home_alloc_items = list(_home_preview_rows)
    _home_alloc_visible_value = sum(_x["value"] for _x in _home_alloc_items)
    _home_alloc_other = max(0.0, _home_preview_total - _home_alloc_visible_value)
    if _home_alloc_other > 0.5:
        _home_alloc_items.append({"name": "其他持股", "code": "其餘", "value": _home_alloc_other})
    if _home_preview_total > 0:
        for _idx, _row in enumerate(_home_alloc_items):
            _pct = max(0.0, _row["value"] / _home_preview_total * 100.0)
            if _pct <= 0:
                continue
            _color = "#9aa8b7" if _row.get("code") == "其餘" else _home_alloc_colors[_idx % len(_home_alloc_colors)]
            _home_alloc_parts.append(f"{_color} {_home_alloc_start:.2f}% {_home_alloc_start + _pct:.2f}%")
            _home_alloc_start += _pct
            _home_alloc_legend.append(f'<div class="home-allocation-legend-row"><i style="background:{_color}"></i><span>{html.escape(_row["name"])} <small>{html.escape(_row["code"])}</small></span><b>{_pct:.1f}%</b></div>')
    _home_alloc_gradient = ("conic-gradient(" + ", ".join(_home_alloc_parts) + ")") if _home_alloc_parts else "conic-gradient(#d9e3ed 0 100%)"
    _home_holding_rows = []
    _home_cost_by_code = {}
    _home_net_pct = {str(_h.get("code") or "").strip(): _h.get("pl") for _h in (holdings or [])}
    for _h in (holdings or []):
        try:
            _hc = str(_h.get("code") or "").strip()
            _hs = float(_h.get("shares") or _h.get("quantity") or _h.get("qty") or 0)
            _cost_total = next((float(_h[k]) for k in ("total_cost", "cost_total", "cost_basis", "invested_amount") if _h.get(k) not in (None, "")), None)
            _avg_cost = next((float(_h[k]) for k in ("average_cost", "avg_cost", "cost_price", "buy_price", "cost") if _h.get(k) not in (None, "")), None)
            if _cost_total is None and _avg_cost is not None and _hs > 0:
                _cost_total = _avg_cost * _hs
            if _cost_total is not None and _hs > 0:
                _home_cost_by_code[_hc] = _cost_total
        except (TypeError, ValueError, OverflowError):
            pass
    # 占比和持股頁同一個分母：持股市值加現金。
    _home_weight_base = _home_preview_total + (get_portfolio_cash(uid) or 0.0) if _home_preview_total else 0.0
    _home_max_weight = max(((_x["value"] / _home_weight_base * 100.0) for _x in _home_preview_rows), default=0.0) if _home_weight_base else 0.0
    for _row in _home_preview_rows:
        _price_text = f'{_row["price"]:,.2f}'.removesuffix(".00") if _row["price"] is not None else "—"
        _weight = (_row["value"] / _home_weight_base * 100.0) if _home_weight_base else 0.0
        _bar_width = min(100.0, max(0.0, _weight))
        _meta_bar = min(100.0, max(0.0, _weight / _home_max_weight * 100.0)) if _home_max_weight > 0 else 0.0
        _cost = _home_cost_by_code.get(_row["code"])
        # 和持股頁同一種算法：已扣掉賣出手續費與證交稅。
        _net_pct = _home_net_pct.get(_row["code"])
        _pnl = (_cost * _net_pct / 100.0 if _net_pct is not None else _row["value"] - _cost) if _cost is not None and _row["value"] else None
        _exit_rate = (_row["value"] - _cost - _pnl) / _row["value"] if _pnl is not None else 0.0
        _pnl_sort = _pnl if _pnl is not None else -1e30
        _code_attr = html.escape(_row["code"], quote=True)
        _name_attr = html.escape(_row["name"], quote=True)
        _hv2_q = (price_map or {}).get(_row["code"]) or {}
        _hv2_pct = _hv2_q.get("pct")
        _hv2_quote_info = (str(_hv2_q.get("source") or "來源尚待確認") + " · 行情 " +
                           str(_hv2_q.get("updated_at") or _hv2_q.get("trade_at") or "時間未提供") +
                           " · 讀取 " + str(_hv2_q.get("fetched_at") or "時間未提供"))
        _gain = _day_amounts.get(_row["code"])
        _gain_text = f"{_gain:+,.0f}" if _gain is not None else "—"
        _gain_tone = "" if not _gain else "up" if _gain > 0 else "down"
        _total_text = f"{_pnl:+,.0f}" if _pnl is not None else "—"
        _total_pct = f"{_pnl / _cost * 100:+.2f}%" if _pnl is not None and _cost else "—"
        _total_tone = "" if not _pnl else "up" if _pnl > 0 else "down"
        _home_holding_rows.append(
            f'<article class="hv2-hold" data-hv2-item data-code="{_code_attr}" data-shares="{_row["shares"]:.6f}" data-name="{_name_attr}" data-value="{_row["value"]:.2f}" data-weight="{_weight:.4f}" data-pnl="{_pnl_sort:.2f}" data-gain="{_gain if _gain is not None else -1e30:.2f}" data-cost="{_cost or 0:.2f}" data-exit-rate="{_exit_rate:.6f}">'
            f'<button type="button" class="hv2-hold-trigger" aria-expanded="false"><span class="hq-row"><span class="hq-name"><b>{html.escape(_row["name"])}</b><small>占 {_weight:.1f}%</small></span>'
            f'<span class="hq-mid"><span class="hq-quote"><b data-home-holding-price>{_price_text}</b>'
            f'<small data-home-holding-day data-lim="{price_limits.state(_row['price'], _hv2_pct, _row['code'])}">{fmt_pct(_hv2_pct) if _hv2_pct is not None else "—"}</small></span>'
            '<span class="hq-rail" data-home-rail></span></span>'
            f'<span class="hq-cell"><b class="{_gain_tone}" data-home-holding-gain data-home-sensitive data-home-original="{_gain_text}">{_gain_text}</b>'
            f'<small class="{_total_tone}" data-home-holding-total data-home-sensitive data-home-original="{_total_text}">{_total_text}</small></span></span></button>'
            f'<div class="hv2-hold-more" hidden><div class="hv2-facts"><div><small>市值</small><b>{_row["value"]:,.0f}</b></div><div><small>持有股數</small><b>{_row["shares"]:,.0f} 股</b></div><div><small>總報酬率</small><b class="{_total_tone}" data-home-holding-total-pct>{_total_pct}</b></div></div>'
            f'<p class="hv2-sub" data-home-holding-source>{html.escape(_hv2_quote_info)}</p>'
            f'<div class="hv2-acts"><a class="hv2-act" href="/web/stock-analysis?code={html.escape(_row["code"], quote=True)}">分析這檔股票 →</a></div></div></article>')
    _home_holdings_preview_html = (
        '<section class="hv2-sec" aria-label="首頁完整持股明細">'
        '<div class="hv2-st"><span class="hv2-h">我的持股</span><span class="hv2-cnt" data-hv2-sort-note role="status">占比，大到小</span></div>'
        + ('<div class="hv2-finder"><input type="search" data-hold-search autocomplete="off" aria-label="搜尋我的持股" placeholder="多檔搜尋，以空格分隔"><button type="button" data-hold-clear hidden aria-label="清除搜尋">清除</button><span data-hold-count role="status"></span></div>' if _home_holding_rows else '')
        + '<div class="hv2-group" data-hv2-group data-hv2-holdings data-limit="5">'
        + ('<div class="hq-row hq-head" role="group" aria-label="持股排序"><span><button type="button" data-hv2-sort="name" aria-pressed="false">名稱</button><button type="button" data-hv2-sort="weight" data-order="desc" class="is-active" aria-pressed="true">占比</button></span><span>股價・支撐壓力</span><span><button type="button" data-hv2-sort="gain" aria-pressed="false">今天</button><button type="button" data-hv2-sort="pnl" aria-pressed="false">總損益</button></span></div>' if _home_holding_rows else '')
        + '<div data-hv2-list data-hv2-rows>'
        + (''.join(_home_holding_rows) if _home_holding_rows else '<div class="hv2-empty">尚無持股資料。</div>')
        + '</div><button type="button" class="hv2-more" data-hv2-more hidden>查看其餘持股 ▾</button></div></section>')
    # 首頁不再重複顯示圓餅圖；目標配置由原本的配置功能負責。
    _home_allocation_html = ''



    # 記憶體裡有上一份「要注意」就跟著頁面一起給，不為了它多等。
    home_watch_now = _home_watch_view(_HOME_WATCH_CACHE.get((tuple(sorted(str(h.get("code") or "").strip() for h in holdings or [] if h.get("code"))), calendar_today))) or {}
    return f'''<style>
/* 持股互動卡片：明確按鈕、色彩分類、展開狀態與排序控制。 */
.home-holdings-preview{{border:1px solid #C8DDED!important;border-radius:20px!important;box-shadow:0 8px 26px rgba(28,77,119,.09)!important;padding:16px!important}}
.home-holdings-preview .home-dashboard-card-head{{margin-bottom:12px!important}}
.home-holdings-preview .home-dashboard-card-head h2{{font-size:21px!important;color:#123A60!important}}
.home-holdings-sort{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;margin:10px 0 14px}}
.home-holdings-sort button{{appearance:none;border:1px solid #C9D9E8;background:#F3F7FB;color:#315570;border-radius:11px;padding:11px 5px;font-size:12px;font-weight:800;cursor:pointer;box-shadow:0 2px 0 rgba(25,62,95,.04);transition:background .12s,transform .12s,border-color .12s}}
/* iOS Safari 觸控回饋：避免 WebKit 預設按壓濾鏡把卡片壓成深藍黑色。 */
.home-holdings-preview,.home-holdings-preview *{{-webkit-tap-highlight-color:rgba(72,137,174,.10)}}
.home-holdings-sort button:active{{transform:scale(.985);background:#E8F1F6;color:#315570;border-color:#B9CDDA;filter:none}}
.home-holding-trigger{{-webkit-appearance:none;appearance:none;-webkit-tap-highlight-color:rgba(72,137,174,.08);transition:background-color .2s cubic-bezier(.22,.8,.26,1),box-shadow .2s cubic-bezier(.22,.8,.26,1),transform .2s cubic-bezier(.22,.8,.26,1);touch-action:manipulation}}
.home-holdings-preview .home-holding-card .home-holding-trigger:active,
.home-holdings-preview .home-holding-card .home-holding-trigger:focus,
.home-holdings-preview .home-holding-card .home-holding-trigger:focus-visible{{
  transform:scale(.995)!important;background:var(--holding-tint,#F5F8F5)!important;
  background-color:var(--holding-tint,#F5F8F5)!important;color:#17324D!important;
  -webkit-text-fill-color:#17324D!important;filter:none!important;opacity:1!important;
  box-shadow:inset 0 0 0 1px rgba(112,151,177,.12)!important;outline:none;
}}
.home-holdings-preview .home-holding-card:active,
.home-holdings-preview .home-holding-card:focus-within{{background:linear-gradient(100deg,var(--holding-tint),#fff 72%)!important;filter:none!important}}
.home-holdings-preview .home-holding-trigger[aria-expanded="true"]{{background:linear-gradient(100deg,var(--holding-tint),rgba(255,255,255,.96) 72%)!important;color:#17324D!important}}
.home-holdings-preview .home-holding-trigger:active .home-holding-name b,
.home-holdings-preview .home-holding-trigger:active .home-holding-price b,
.home-holdings-preview .home-holding-trigger:active .home-holding-value b,
.home-holdings-preview .home-holding-trigger:active .home-holding-name small,
.home-holdings-preview .home-holding-trigger:active .home-holding-price small,
.home-holdings-preview .home-holding-trigger:active .home-holding-value small{{color:inherit!important;-webkit-text-fill-color:inherit!important}}
.home-holding-card:has(.home-holding-trigger[aria-expanded="true"]){{box-shadow:0 5px 16px rgba(32,66,91,.08);border-color:#D5E2EA}}
.home-holding-trigger[aria-expanded="true"]{{background:rgba(237,244,248,.42)}}
.home-holdings-sort button.is-active{{background:#155D96;color:#fff;border-color:#155D96;box-shadow:0 3px 9px rgba(21,93,150,.22)}}
.home-holding-card{{--holding-accent:#2186C8;--holding-tint:#F0F8FE;border:1px solid #DFE8F0;border-left:5px solid var(--holding-accent);border-radius:14px;background:linear-gradient(100deg,var(--holding-tint),#fff 72%);overflow:hidden;margin:9px 0;box-shadow:0 2px 7px rgba(25,57,87,.035)}}
.home-holding-card:nth-child(6n+2){{--holding-accent:#119779;--holding-tint:#EFFAF6}}.home-holding-card:nth-child(6n+3){{--holding-accent:#E88A12;--holding-tint:#FFF8EC}}.home-holding-card:nth-child(6n+4){{--holding-accent:#8052D6;--holding-tint:#F7F2FF}}.home-holding-card:nth-child(6n+5){{--holding-accent:#D83E83;--holding-tint:#FFF1F7}}.home-holding-card:nth-child(6n+6){{--holding-accent:#C18A08;--holding-tint:#FFFAE9}}
.home-holding-trigger{{width:100%;display:grid;grid-template-columns:27px minmax(0,1.1fr) minmax(70px,.8fr) minmax(86px,.9fr) 18px;gap:8px;align-items:center;text-align:left;padding:13px 9px;background:transparent;border:0;color:#17324D;cursor:pointer;font:inherit}}
.home-holding-trigger:focus-visible,.home-holdings-sort button:focus-visible,.home-holding-action:focus-visible{{outline:3px solid #69B9F3;outline-offset:2px}}
.home-holding-rank{{display:grid;place-items:center;width:25px;height:25px;border-radius:8px;background:var(--holding-accent);color:#fff;font-size:10px;font-weight:900}}
.home-holding-name b{{display:block;font-size:14px;line-height:1.35}}.home-holding-name small{{display:block;margin-top:4px;color:#607B92;font-size:11px;font-weight:700}}
.home-holding-price{{text-align:center;font-variant-numeric:tabular-nums}}.home-holding-price small{{display:block;color:#7A8FA2;font-size:10px;margin-bottom:4px}}.home-holding-price b{{font-size:12px;white-space:nowrap}}
.home-holding-value{{text-align:right;font-variant-numeric:tabular-nums}}.home-holding-value>b{{display:block;font-size:14px}}.home-holding-value>small{{display:block;margin-top:3px;color:var(--holding-accent);font-size:11px;font-weight:900}}
.home-holding-chevron{{display:grid;place-items:center;width:27px;height:27px;border-radius:50%;color:var(--holding-accent);background:rgba(255,255,255,.88);border:1px solid color-mix(in srgb,var(--holding-accent) 28%, white);box-shadow:0 1px 3px rgba(27,52,74,.08);font-size:17px;line-height:1;font-weight:800;transition:transform .2s cubic-bezier(.22,.8,.26,1),background-color .2s cubic-bezier(.22,.8,.26,1),box-shadow .2s cubic-bezier(.22,.8,.26,1)}}
.home-holding-trigger:active .home-holding-chevron{{background:#fff!important;color:var(--holding-accent)!important;box-shadow:0 0 0 3px rgba(95,145,177,.10)!important;transform:scale(.96)}}
.home-holding-trigger[aria-expanded="true"] .home-holding-chevron{{transform:rotate(180deg);background:#F4F8FA}}
.home-weight-track{{display:block;height:5px;margin-top:6px;border-radius:99px;background:#E3EAF0;overflow:hidden}}.home-weight-track>i{{display:block;height:100%;border-radius:99px;background:var(--holding-accent)}}
.home-holding-expanded{{padding:12px;border-top:1px solid #DCE7EF;background:rgba(255,255,255,.88)}}.home-holding-expanded-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}}.home-holding-expanded-grid span{{display:block;padding:10px 8px;border-radius:10px;background:#F3F7FB}}.home-holding-expanded-grid small{{display:block;color:#70869A;font-size:10px}}.home-holding-expanded-grid b{{display:block;margin-top:5px;color:#193B5A;font-size:12px;overflow-wrap:anywhere}}
.home-holding-actions{{display:flex;gap:8px;margin-top:10px}}.home-holding-action{{flex:1;display:flex;align-items:center;justify-content:center;gap:6px;min-height:42px;padding:9px 10px;border:1px solid #BFD5E7;border-radius:10px;background:#F3F8FD;color:#1D5F91;font-size:12px;font-weight:800;text-align:center;text-decoration:none;cursor:pointer}}.home-holding-action.primary{{background:#155D96;border-color:#155D96;color:white}}
@media(max-width:480px){{.home-holding-trigger{{grid-template-columns:23px minmax(0,1fr) minmax(62px,.72fr) minmax(76px,.85fr) 16px;gap:5px;padding:12px 6px}}.home-holding-name b{{font-size:12px}}.home-holding-price b,.home-holding-value>b{{font-size:11px}}.home-holding-rank{{width:22px;height:24px}}.home-holding-expanded-grid{{grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}}.home-holding-expanded-grid span{{padding:8px 5px}}.home-holding-actions{{flex-direction:column}}.home-holding-action{{min-height:40px}}}}

/* 首頁持股直讀版：完整清單、非跳轉列、權重長條取代圓餅圖。 */
.home-holdings-only{{display:block!important;grid-template-columns:1fr!important}}
.home-holdings-only .home-dashboard-card{{width:100%;min-width:0}}
.home-holdings-only .home-holdings-preview{{overflow:hidden}}
.home-holdings-only .home-holdings-table-head,.home-holdings-only .home-holding-row{{display:grid;grid-template-columns:minmax(90px,1.1fr) minmax(70px,.8fr) minmax(105px,1fr);gap:8px;align-items:center}}
.home-holdings-only .home-holding-row{{padding:12px 2px;border-top:1px solid #E8EEF4;color:#253B52}}
.home-holdings-only .home-holding-name b{{display:block;font-size:14px;line-height:1.35}}
.home-holdings-only .home-holding-name small,.home-holdings-only .home-holding-value small{{display:block;margin-top:4px;color:#66809A;font-size:11px}}
.home-holdings-only .home-holding-price{{font-weight:700;text-align:center;font-variant-numeric:tabular-nums}}
.home-holdings-only .home-holding-value{{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}}
.home-weight-track{{display:block;height:4px;margin-top:6px;border-radius:99px;background:#EAF0F5;overflow:hidden}}
.home-weight-track>i{{display:block;height:100%;border-radius:99px;background:#3885D9}}
.home-holdings-count{{font-size:12px;color:#47769D;font-weight:700;white-space:nowrap}}
/* 首頁資訊階層：目標配置預設收合，避免與完整持股清單搶版面。 */
.home-target-collapse{{margin:18px 0 24px;border:1px solid #D9E5F0;border-radius:18px;background:#fff;box-shadow:0 5px 18px rgba(29,67,102,.045);overflow:hidden}}
.home-target-collapse>summary{{list-style:none;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px;cursor:pointer;background:linear-gradient(135deg,#F7FBFF,#FFFFFF)}}
.home-target-collapse>summary::-webkit-details-marker{{display:none}}
.home-target-collapse>summary b{{display:block;color:#173B5D;font-size:17px}}
.home-target-collapse>summary small{{display:block;margin-top:5px;color:#6B8197;font-size:12px;line-height:1.5}}
.home-target-summary-action{{flex:0 0 auto;color:#2876B8;font-size:12px;font-weight:800}}
.home-target-collapse[open]>summary{{border-bottom:1px solid #E5EDF5}}
.home-target-collapse[open] .today-target-section{{margin:0;border:0;border-radius:0;box-shadow:none}}
@media(max-width:480px){{.home-target-collapse>summary{{padding:14px}}.home-target-summary-action{{font-size:11px}}}}
@media(max-width:560px){{.home-holdings-only .home-holdings-table-head,.home-holdings-only .home-holding-row{{grid-template-columns:minmax(80px,1fr) minmax(65px,.72fr) minmax(92px,.95fr);gap:5px}}.home-holdings-only .home-holding-name b{{font-size:12px}}.home-holdings-only .home-holding-price,.home-holdings-only .home-holding-value{{font-size:12px}}}}
/* TODAY 首頁 V27：保留既有資料與操作日報，重做資訊層級與卡片視覺。 */
.daily-home{{max-width:1180px;margin:0 auto;padding:0 4px 92px}}
.daily-complete-sync{{display:flex;gap:10px;align-items:flex-start;background:#F4F8FC;border:1px solid #D8E5F0;border-radius:12px;padding:10px 13px;margin:0 0 12px;box-shadow:0 2px 10px rgba(24,55,88,.04)}}
.daily-complete-sync-dot{{width:9px;height:9px;margin-top:6px;border-radius:50%;background:#1685D6;flex:none;box-shadow:0 0 0 4px rgba(22,133,214,.10)}}
.daily-complete-sync b{{display:block;color:#142B45;font-size:13px;line-height:1.35}}.daily-complete-sync span{{display:block;margin-top:2px;color:#71839A;font-size:11px;line-height:1.5}}
.daily-hero{{position:relative;overflow:hidden;background:linear-gradient(135deg,#0C3B67 0%,#1666A5 58%,#4E91C5 100%);color:#fff;padding:24px 22px 20px;margin:0 0 12px;border-radius:18px;box-shadow:0 8px 24px rgba(17,69,111,.18)}}
.daily-hero:after{{content:"";position:absolute;right:-90px;bottom:-120px;width:330px;height:260px;border-radius:50%;background:rgba(255,255,255,.08)}}
.daily-hero .eyebrow{{position:relative;z-index:1;letter-spacing:.15em;color:#D8EAF8;font-size:11px;font-weight:700}}
.daily-hero h1{{position:relative;z-index:1;font-size:31px;line-height:1.18;margin:8px 0 7px;letter-spacing:.01em}}.daily-hero>p{{position:relative;z-index:1;margin:0;color:#EAF4FC;font-size:14px}}
.market-strip{{position:relative;z-index:1;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:16px}}
.market-strip>span{{display:block;background:rgba(255,255,255,.96);color:#183450;border-radius:11px;padding:11px 12px;box-shadow:0 3px 10px rgba(0,0,0,.08);font-size:12px}}
.market-strip b{{display:block;font-size:22px;line-height:1.15;margin-top:3px}}.market-freshness{{display:block;margin-top:4px;color:#7890A7;font-size:8px;line-height:1.3}}
.daily-card{{background:#fff;border:1px solid #DDE6EF;border-radius:14px;padding:16px;margin:12px 0;box-shadow:0 3px 15px rgba(24,55,88,.055)}}
.daily-section-title{{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:11px}}.daily-section-title h2{{margin:0;color:#132B45;font-size:20px;line-height:1.25}}.daily-section-title a{{font-size:11px;color:#1473BD;white-space:nowrap}}
.home-portfolio-grid{{display:grid;grid-template-columns:1.4fr repeat(3,1fr);gap:8px}}.home-metric{{background:#F7FAFD;border:1px solid #E8EEF4;border-radius:10px;padding:11px}}.home-metric small{{display:block;color:#73869B;font-size:10px}}.home-metric b{{display:block;margin-top:4px;color:#152F4D;font-size:19px;line-height:1.15}}.home-metric em{{display:block;margin-top:3px;color:#8B9CAF;font-size:9px;font-style:normal}}.home-metric-main{{background:#F2F8FD;border-color:#CFE2F2}}.home-metric-main b{{font-size:25px}}
.home-screener-pair{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}.home-screener-pair>.daily-card{{margin:0}}
.home-screener-card .screener-fast-card{{margin:0;border:0;box-shadow:none;padding:0;background:transparent}}.home-screener-card .screener-fast-card h2,.home-screener-card .screener-fast-note,.home-screener-card .screener-fast-state,.home-screener-card .screener-fast-features{{display:none}}.home-screener-card .screener-fast-preview{{margin-top:0;padding-top:0;border-top:0}}.home-screener-card .screener-fast-preview-title{{display:none}}
.home-market-focus .home-us-list{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}}.home-us-list>span{{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:10px 11px;background:#F7FAFD;border:1px solid #E7EEF5;border-radius:9px;font-size:11px}}.home-us-list strong{{font-size:15px}}.home-focus-events{{margin-top:11px;padding-top:11px;border-top:1px solid #E8EEF4}}.home-focus-events>b{{font-size:12px;color:#173653}}
.hero-summary-stack{{position:relative;z-index:1;display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:9px}}.hero-summary-panel,.hero-quote-panel{{min-width:0;padding:10px 12px;border:1px solid rgba(255,255,255,.22);border-radius:10px;background:rgba(255,255,255,.10)}}.hero-summary-panel-head{{display:flex;justify-content:space-between;gap:8px;align-items:center;padding-bottom:6px;border-bottom:1px solid rgba(255,255,255,.16)}}.hero-summary-panel-head b{{font-size:12px}}.hero-summary-panel-head a{{font-size:9px;color:#DCEEFF}}.hero-rank-panel .rank-grid{{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:5px}}.hero-rank-panel .rank-mini{{padding:4px 0;background:transparent;border:0;border-radius:0}}.hero-rank-panel .rank-mini span,.hero-rank-panel .rank-mini small{{display:block;color:#D5E6F5;font-size:9px}}.hero-rank-panel .rank-mini b{{display:block;color:#fff;font-size:18px;margin:2px 0}}.hero-rank-panel .rank-mini em{{font-size:9px;color:#D5E6F5;font-style:normal}}.hero-quote-text{{margin:8px 0 0;color:#fff;font-size:16px;font-weight:700;line-height:1.55;text-align:center;letter-spacing:.08em}}
.position-journal{{background:#fff;border:1px solid #E9B9B2!important;border-radius:14px!important;padding:0!important;margin:12px 0!important;box-shadow:0 3px 15px rgba(180,70,55,.055)!important;overflow:hidden}}.position-journal-head{{padding:14px 15px!important;background:linear-gradient(90deg,#FFF8F6,#fff)!important;border-bottom:1px solid #F0E2DF!important}}.position-journal-title-actions h2{{color:#142B45!important;font-size:20px!important}}.position-journal-note{{padding:10px 15px!important;margin:0!important;background:#FCFCFD!important;color:#687C91!important;font-size:11px!important;line-height:1.55!important}}.position-journal-table-head{{background:#F7FAFD!important;color:#61778E!important;font-size:10px!important}}.position-journal-day{{background:#fff!important}}.position-journal-day-title{{background:#F5F9FD!important;color:#176CB0!important;font-weight:800!important}}.position-journal-row{{background:#fff!important;border-top:1px solid #EDF1F5!important}}.position-journal-foot{{background:#FAFBFC!important;color:#8292A3!important;font-size:9px!important}}
.daily-close-status,.attention-card{{display:none}}
.home-judgement-card{{margin-top:12px}}.home-detail-collapse{{margin:12px 0;border:1px solid #DDE6EF;border-radius:14px;background:#fff;box-shadow:0 3px 15px rgba(24,55,88,.04)}}.home-detail-collapse>summary{{cursor:pointer;padding:13px 15px;color:#1473BD;font-size:12px;font-weight:700}}
.contribution-card{{padding:15px!important;border:0!important;box-shadow:none!important;margin:0!important}}.impact-leads{{display:grid;grid-template-columns:1fr 1fr;gap:9px}}.impact-lead{{padding:12px;border-radius:10px}}.impact-lead h3{{font-size:18px}}.impact-detail-row{{padding:8px 2px}}
.positive,.up{{color:#E53935!important}}.negative,.down{{color:#0A9B63!important}}.flat{{color:#71839A!important}}
@media(max-width:760px){{.daily-home{{padding:0 0 82px}}.daily-hero{{border-radius:0 0 16px 16px;margin-left:-8px;margin-right:-8px;padding:21px 17px 17px}}.daily-hero h1{{font-size:27px}}.market-strip{{grid-template-columns:1fr 1fr 1fr;gap:6px}}.market-strip>span{{padding:9px 8px;font-size:10px}}.market-strip b{{font-size:18px}}.market-freshness{{font-size:7px}}.hero-summary-stack{{grid-template-columns:1fr 1fr}}.hero-summary-panel,.hero-quote-panel{{padding:8px 9px}}.hero-quote-text{{font-size:13px}}.daily-card{{padding:14px;margin:10px 0;border-radius:12px}}.daily-section-title h2{{font-size:18px}}.home-portfolio-grid{{grid-template-columns:1fr 1fr}}.home-metric-main{{grid-column:span 2}}.home-screener-pair{{grid-template-columns:1fr}}.home-market-focus .home-us-list{{grid-template-columns:1fr 1fr}}.home-us-list>span:last-child{{grid-column:span 2}}.impact-leads{{grid-template-columns:1fr}}.position-journal{{margin:10px 0!important;border-radius:12px!important}}.position-journal-table-head,.position-journal-row{{font-size:10px!important}}}}

/* V29 visual polish: Taipei sunset hero + lighter information hierarchy. */
.daily-home{{max-width:760px;margin:0 auto;padding:0 0 96px;background:#F4F7FA}}
.daily-hero{{min-height:390px;margin:0 -1px 0!important;padding:24px 20px 18px!important;border-radius:0 0 26px 26px!important;background:linear-gradient(145deg,#E7B07A 0%,#D98B68 34%,#6D6170 70%,#24384E 100%)!important;box-shadow:0 10px 28px rgba(34,48,65,.20)!important}}
.daily-hero:after{{content:""!important;position:absolute!important;inset:0!important;background:linear-gradient(180deg,rgba(255,244,220,.05),rgba(11,28,47,.58))!important;z-index:0!important}}
.daily-hero:before{{content:""!important;position:absolute!important;z-index:0!important;right:7%!important;bottom:-2px!important;width:112px!important;height:275px!important;background:linear-gradient(90deg,rgba(10,30,48,.96),rgba(27,58,82,.86) 48%,rgba(9,27,44,.98))!important;clip-path:polygon(39% 0,61% 0,61% 7%,68% 7%,68% 15%,62% 15%,66% 23%,61% 23%,65% 31%,59% 31%,63% 39%,57% 39%,61% 47%,55% 47%,59% 55%,53% 55%,57% 63%,51% 63%,55% 71%,49% 71%,49% 100%,25% 100%,25% 71%,19% 71%,23% 63%,17% 63%,21% 55%,15% 55%,19% 47%,13% 47%,17% 39%,11% 39%,15% 31%,9% 31%,13% 23%,8% 23%,12% 15%,6% 15%,6% 7%,39% 7%)!important;filter:drop-shadow(0 5px 10px rgba(0,0,0,.25))}}
.daily-hero>*{{position:relative!important;z-index:2!important}}
.daily-hero h1{{font-size:32px!important;font-weight:800!important;max-width:650px;text-shadow:0 2px 12px rgba(0,0,0,.28)}}
.daily-hero>p{{max-width:620px;font-size:14px!important;text-shadow:0 1px 7px rgba(0,0,0,.28)}}
.market-strip{{margin-top:20px!important;gap:9px!important}}
.market-strip>span{{background:rgba(255,255,255,.94)!important;border:1px solid rgba(255,255,255,.75)!important;box-shadow:0 7px 20px rgba(0,0,0,.13)!important}}
.hero-summary-stack{{margin-top:10px!important}}
.hero-summary-panel,.hero-quote-panel{{background:rgba(7,29,52,.48)!important;border-color:rgba(255,255,255,.22)!important;backdrop-filter:blur(8px)}}
.daily-complete-sync{{margin:10px 12px 2px!important;border:0!important;border-radius:999px!important;background:#FFFFFF!important;box-shadow:0 2px 10px rgba(16,36,62,.06)!important;padding:8px 12px!important}}
.daily-complete-sync-dot{{width:7px!important;height:7px!important;margin-top:5px!important}}
.daily-complete-sync b{{font-size:11px!important}}.daily-complete-sync span{{font-size:9.5px!important}}
.daily-card{{margin:10px 10px!important;border:1px solid #E4EAF0!important;border-radius:18px!important;box-shadow:0 5px 18px rgba(22,49,78,.055)!important;padding:15px!important}}
.daily-section-title{{margin-bottom:12px!important}}.daily-section-title h2{{font-size:19px!important;font-weight:800!important}}.daily-section-title a{{font-size:11px!important}}
.home-portfolio-grid{{grid-template-columns:1.35fr 1fr 1fr 1fr!important}}
.home-metric{{padding:12px!important;background:#F8FAFC!important;border:0!important}}.home-metric-main{{background:#EFF6FC!important}}.home-metric-main b{{font-size:26px!important}}
.portfolio-highlights{{grid-template-columns:1fr 1fr!important;gap:8px!important}}.portfolio-highlights>div{{padding:11px!important;border-radius:11px!important;background:#F7F9FB!important}}.portfolio-highlights>div:last-child{{grid-column:span 2}}
.position-journal{{margin:10px 10px!important;border:1px solid #E3AFA7!important;border-radius:18px!important;box-shadow:0 6px 20px rgba(180,70,55,.07)!important}}
.position-journal-head{{padding:14px 15px!important}}.position-journal-note{{max-height:72px;overflow:auto!important;background:#FCFCFD!important}}
.position-journal-table-head{{font-size:9.5px!important}}.position-journal-row{{padding:13px 12px!important}}.position-journal-name b{{font-size:14px!important}}.position-journal-cell b{{font-size:13px!important}}
.home-screener-pair{{grid-template-columns:1fr 1fr!important;gap:10px!important;margin:0 10px}}.home-screener-pair>.daily-card{{margin:0!important}}.home-screener-card{{min-height:240px}}
.home-screener-card .screener-fast-preview{{font-size:11px}}.home-screener-card .screener-fast-preview-row{{padding:8px 0!important}}
.home-market-focus{{margin-top:10px!important}}.home-market-focus .home-us-list{{grid-template-columns:repeat(3,1fr)!important}}.home-us-list>span{{min-height:54px}}
.home-detail-collapse{{margin:10px!important}}
@media(max-width:640px){{
 .daily-hero{{min-height:0;padding:20px 15px 15px!important;border-radius:0 0 22px 22px!important}}
 .daily-hero h1{{font-size:27px!important;margin-top:7px!important}}
 .market-strip>span{{padding:9px 7px!important}}.market-strip b{{font-size:18px!important}}
 .hero-summary-stack{{grid-template-columns:1fr!important}}.hero-quote-panel{{display:none}}
 .daily-card{{margin:9px 8px!important;padding:13px!important;border-radius:15px!important}}
 .home-portfolio-grid{{grid-template-columns:1fr 1fr!important}}.home-metric-main{{grid-column:span 2}}.home-metric-main b{{font-size:24px!important}}
 .home-screener-pair{{grid-template-columns:1fr!important;margin:0}}.home-screener-pair>.daily-card{{margin:9px 8px!important;min-height:0}}
 .home-market-focus .home-us-list{{grid-template-columns:1fr 1fr!important}}.home-us-list>span:last-child{{grid-column:span 2}}
 .position-journal{{margin:9px 8px!important}}.position-journal-note{{max-height:96px}}
}}

/* V30 typography polish: iOS-native Chinese typography, cleaner hierarchy, less report-like. */
/* V32: 將正／負貢獻直接整合進「我的投資」，沿用既有貢獻明細元件。 */
.daily-home, .daily-home *{{
  font-family:-apple-system,BlinkMacSystemFont,"PingFang TC","PingFang SC","Noto Sans TC","Microsoft JhengHei",sans-serif!important;
  -webkit-font-smoothing:antialiased;
  text-rendering:optimizeLegibility;
}}
.daily-home{{letter-spacing:0!important}}
.daily-home p,.daily-home span,.daily-home small,.daily-home em,.daily-home a{{font-weight:400}}
.daily-section-title h2{{font-weight:700!important;letter-spacing:-.02em!important}}
.daily-section-title span{{font-size:11px!important;color:#8795A5!important}}
.home-metric small,.portfolio-highlights small{{font-weight:500!important;letter-spacing:.01em!important;color:#7B8998!important}}
.home-metric b{{font-weight:700!important;letter-spacing:-.025em!important}}
.home-metric em{{font-weight:400!important}}
/* 最大貢獻／最大拖累：改成「標籤＋標的＋影響」三層，不再把整句塞進粗體。 */
.portfolio-highlights{{display:grid!important;grid-template-columns:1fr 1fr!important;gap:10px!important}}
.portfolio-highlights>div{{min-width:0!important;padding:13px 14px!important;border:1px solid #E7ECF1!important;border-radius:13px!important;background:#FBFCFD!important}}
.portfolio-highlights>div:last-child{{grid-column:span 2!important;background:#F8FAFC!important}}
.portfolio-highlights small{{display:block!important;margin-bottom:5px!important;font-size:10px!important;line-height:1.2!important}}
.portfolio-highlights b{{display:block!important;margin:0!important;font-size:15px!important;line-height:1.45!important;font-weight:700!important;letter-spacing:-.01em!important;word-break:break-word!important}}
/* 把首頁數字與輔助說明拉開，避免字擠在一起。 */
.market-strip b{{font-weight:700!important;letter-spacing:-.03em!important}}
.hero-summary-panel-head b{{font-weight:700!important}}
.hero-rank-panel .rank-mini b{{font-weight:700!important;letter-spacing:-.02em!important}}
.hero-rank-panel .rank-mini em,.hero-rank-panel .rank-mini small{{font-weight:400!important}}
/* 操作日報：保留完整資料，但降低說明文字的視覺噪音。 */
.position-journal-title-actions h2{{font-weight:700!important;letter-spacing:-.025em!important}}
.position-journal-head small{{font-weight:500!important;color:#8290A0!important}}
.position-journal-note{{font-family:-apple-system,BlinkMacSystemFont,"PingFang TC","PingFang SC","Noto Sans TC","Microsoft JhengHei",sans-serif!important;font-weight:400!important;color:#748395!important}}
.position-journal-table-head{{font-weight:600!important;letter-spacing:0!important}}
.position-journal-row,.position-journal-row *{{font-family:inherit!important}}
.position-journal-name b{{font-weight:700!important;letter-spacing:-.015em!important}}
.position-journal-cell b{{font-weight:700!important;letter-spacing:-.015em!important}}
/* 雷達／黑馬：不要用太小、太細的字。 */
.home-screener-card .screener-fast-preview-row{{font-size:12px!important}}
.home-screener-card .screener-fast-preview-row b{{font-weight:650!important}}
.home-screener-card .screener-fast-preview-row small{{font-size:10.5px!important;color:#8290A0!important}}
.home-us-list>span{{font-weight:500!important}}
.home-us-list strong{{font-weight:700!important;letter-spacing:-.02em!important}}
/* V40：今日事件改成「股票 → 事件 → 價格變化」三層閱讀結構。 */
.home-focus-events{{margin-top:14px!important;padding-top:14px!important}}
.home-focus-events>b{{display:block!important;margin-bottom:9px!important;font-size:13px!important;font-weight:800!important;color:#173653!important}}
.home-focus-events .daily-event{{position:relative!important;margin:8px 0!important;padding:11px 12px 12px!important;border:1px solid #E5EBF1!important;border-radius:12px!important;background:#FCFDFE!important;box-shadow:0 2px 8px rgba(25,54,84,.035)!important}}
.home-focus-events .daily-event.timeline-new{{border-left:3px solid #E53935!important}}
.home-focus-events .daily-event.timeline-ongoing{{border-left:3px solid #1685D6!important}}
.home-focus-events .daily-event.timeline-resolved{{border-left:3px solid #8B98A6!important}}
.daily-event-top{{display:flex!important;align-items:center!important;gap:8px!important;min-width:0!important}}
.daily-event-stock{{display:flex!important;align-items:center!important;gap:6px!important;min-width:0!important}}
.daily-event-stock b{{font-size:14px!important;font-weight:800!important;color:#132B45!important;letter-spacing:-.02em!important}}
.daily-event-code{{display:inline-flex!important;align-items:center!important;padding:2px 6px!important;border-radius:5px!important;background:#EEF3F7!important;color:#64788C!important;font-size:9px!important;font-weight:700!important;letter-spacing:.03em!important}}
.event-status{{flex:none!important;font-size:9px!important;font-weight:800!important}}
.event-status-new{{color:#D7352A!important}}
.event-status-ongoing{{color:#1473BD!important}}
.event-status-resolved{{color:#7A8794!important}}
.daily-event-title{{margin:7px 0 5px!important;color:#142B45!important;line-height:1.45!important}}
.daily-event-title strong{{font-size:13px!important;font-weight:800!important;letter-spacing:-.01em!important}}
.daily-event-detail{{color:#586C80!important;font-size:11px!important;line-height:1.75!important;font-weight:400!important}}
.daily-event-line{{display:flex!important;align-items:center!important;flex-wrap:wrap!important;gap:3px!important;min-height:22px!important}}
.daily-level-label{{display:inline-block!important;min-width:30px!important;color:#74869A!important;font-size:10px!important;font-weight:600!important}}
.daily-price-old,.daily-price-flat{{color:#718092!important;font-weight:500!important}}
.daily-price-up{{color:#E53935!important;font-weight:800!important}}
.daily-price-down{{color:#07966A!important;font-weight:800!important}}
.daily-price-new{{font-size:12px!important}}
.daily-level-arrow{{color:#A1ACB7!important;font-weight:500!important;margin:0 2px!important}}
.daily-level-muted{{color:#97A2AD!important;font-weight:400!important}}
.daily-score-change{{margin-left:1px!important;color:#6D7C8C!important;font-size:10px!important}}
.daily-score-up{{color:#E53935!important;font-weight:800!important}}
.daily-score-down{{color:#07966A!important;font-weight:800!important}}
.daily-score-flat{{color:#6D7C8C!important;font-weight:700!important}}
.daily-score-change small{{font-size:9px!important;color:#91A0AF!important;font-weight:500!important}}
@media(max-width:640px){{
  .home-focus-events .daily-event{{padding:10px 10px 11px!important}}
  .daily-event-stock b{{font-size:14px!important}}
  .daily-event-title strong{{font-size:13px!important}}
  .daily-event-detail{{font-size:11px!important;line-height:1.72!important}}
}}

/* 桌面與手機一致的閱讀寬度 */
@media(max-width:640px){{
  .daily-home{{font-size:14px!important}}
  .daily-section-title h2{{font-size:18px!important}}
  .home-metric b{{font-size:22px!important}}
  .portfolio-highlights>div{{padding:12px 13px!important}}
  .portfolio-highlights b{{font-size:14px!important}}
  .position-journal-name b{{font-size:14px!important}}
  .position-journal-cell b{{font-size:12.5px!important}}
}}

/* V36 FINAL: 101 uses the supplied real photo; +/- contribution returns to the original two-card style. */
.portfolio-highlights.contribution-old-cards{{display:grid!important;grid-template-columns:1fr 1fr!important;gap:8px!important;margin-top:12px!important}}
.portfolio-highlights.contribution-old-cards>div{{display:block!important;min-width:0!important;padding:12px 13px!important;border:1px solid #E7ECF1!important;border-radius:11px!important;background:#F7F9FB!important}}
.portfolio-highlights.contribution-old-cards>div:last-child{{grid-column:auto!important;background:#F7F9FB!important}}
.portfolio-highlights.contribution-old-cards small{{display:block!important;margin-bottom:5px!important;color:#7B8998!important;font-size:10px!important;line-height:1.3!important;font-weight:600!important}}
.portfolio-highlights.contribution-old-cards>b{{display:block!important;margin:0!important;font-size:15px!important;line-height:1.45!important;font-weight:750!important;word-break:break-word!important}}
.portfolio-highlights.contribution-old-cards .contribution-note{{display:block!important;margin-top:3px!important;font-size:9.5px!important;line-height:1.4!important;color:#8B99A8!important;font-weight:400!important}}
.portfolio-highlights.contribution-old-cards .contribution-points{{display:block!important;margin-top:7px!important;font-size:18px!important;line-height:1.1!important;font-weight:800!important;letter-spacing:-.02em!important}}
.portfolio-highlights.contribution-old-cards .up{{color:#E53935!important}}
.portfolio-highlights.contribution-old-cards .down{{color:#0A9B63!important}}
@media(max-width:640px){{.portfolio-highlights.contribution-old-cards{{grid-template-columns:1fr 1fr!important;gap:7px!important}}.portfolio-highlights.contribution-old-cards>div{{padding:11px 10px!important}}.portfolio-highlights.contribution-old-cards>b{{font-size:14px!important}}.portfolio-highlights.contribution-old-cards .contribution-points{{font-size:17px!important}}}}

/* V42 contribution: lock the exact reference geometry. */
.impact-leads{{display:grid!important;grid-template-columns:1fr 1fr!important;gap:10px!important;margin:0!important}}
.impact-leads>div{{min-width:0!important}}
.impact-lead{{min-height:166px!important;height:auto!important;padding:16px 14px 14px!important;border-radius:14px!important;box-sizing:border-box!important}}
.impact-lead.impact-up{{background:#FFF4F2!important;border:1px solid #F0D7D3!important}}
.impact-lead.impact-down{{background:#F1F8F4!important;border:1px solid #D8E8DE!important}}
.impact-lead small{{display:block!important;font-size:11px!important;font-weight:700!important;color:#6F7E8E!important;margin-bottom:8px!important}}
.impact-lead h3{{margin:0 0 8px!important;font-size:22px!important;line-height:1.2!important;color:#24364A!important}}
.impact-lead p{{margin:0!important;font-size:12px!important;line-height:1.5!important;color:#6E7C8A!important}}
.impact-lead>strong{{display:block!important;margin-top:17px!important}}
.impact-lead>strong span{{display:block!important;font-size:12px!important;color:#7A8794!important}}
.impact-lead>strong b{{display:block!important;margin-top:4px!important;font-size:21px!important;line-height:1!important;font-weight:800!important}}
.impact-up>strong b{{color:#D74B43!important}}.impact-down>strong b{{color:#159B68!important}}
.impact-details{{margin-top:12px!important;border-top:1px solid #E7EBEF!important;border-bottom:0!important}}
.impact-details>summary{{padding:13px 2px!important;font-size:14px!important;font-weight:700!important;color:#52667A!important;cursor:pointer!important;list-style:none!important}}
.impact-details>summary::-webkit-details-marker{{display:none!important}}
.impact-details>summary:before{{content:'⌄';display:inline-block;margin-right:7px;font-size:12px}}
.impact-detail-row{{display:grid!important;grid-template-columns:32px minmax(0,1fr) auto!important;align-items:center!important;gap:10px!important;padding:13px 2px!important;border-top:1px solid #EDF0F3!important}}
.impact-rank{{width:28px!important;height:28px!important;border-radius:50%!important;background:#F3F4F5!important;color:#77828D!important;display:flex!important;align-items:center!important;justify-content:center!important;font-size:12px!important}}
.impact-detail-name b{{display:block!important;font-size:15px!important;line-height:1.3!important;color:#25384B!important}}
.impact-detail-name small{{display:block!important;margin-top:3px!important;font-size:11.5px!important;line-height:1.45!important;color:#7D8995!important}}
.impact-detail-row>strong{{white-space:nowrap!important;text-align:right!important;font-size:13px!important;font-weight:800!important}}
.impact-detail-row>strong.up{{color:#D74B43!important}}.impact-detail-row>strong.down{{color:#159B68!important}}
.impact-realized{{display:none!important}}
@media(max-width:640px){{.impact-leads{{grid-template-columns:1fr 1fr!important;gap:9px!important}}.impact-lead{{min-height:164px!important;padding:14px 11px 12px!important}}.impact-lead h3{{font-size:20px!important}}.impact-lead p{{font-size:11.5px!important}}.impact-lead>strong{{margin-top:15px!important}}.impact-lead>strong b{{font-size:20px!important}}.impact-detail-row{{grid-template-columns:28px minmax(0,1fr) auto!important;gap:9px!important;padding:12px 1px!important}}.impact-rank{{width:27px!important;height:27px!important}}.impact-detail-name b{{font-size:14px!important}}.impact-detail-name small{{font-size:11px!important}}.impact-detail-row>strong{{font-size:12.5px!important}}}}

/* V153 操作日報展開：明細必須獨立成整列，避免塞進「標的」欄造成手機重疊。 */
.position-journal-row > .position-journal-details{{grid-column:1 / -1!important;grid-row:auto!important;display:block!important;width:100%!important;min-width:0!important;box-sizing:border-box!important;margin:4px 0 0!important}}
.position-journal-row > .position-journal-details > summary{{display:flex!important;align-items:center!important;justify-content:space-between!important;gap:8px!important;padding:8px 10px!important;border-radius:8px!important;background:#F4F7FA!important;color:#48657E!important;font-size:11px!important;font-weight:750!important;box-sizing:border-box!important}}
.position-journal-row > .position-journal-details[open] > summary{{border-radius:8px 8px 0 0!important;background:#EEF4F8!important}}
.position-journal-row > .position-journal-details .position-journal-detail-body{{display:block!important;margin:0!important;padding:4px 10px 7px!important;border:1px solid #E2E9EF!important;border-top:0!important;border-radius:0 0 8px 8px!important;background:#FAFCFD!important;box-sizing:border-box!important}}
.position-journal-row > .position-journal-details .position-journal-detail-row{{display:grid!important;grid-template-columns:54px 76px 108px minmax(0,1fr)!important;gap:8px!important;align-items:center!important;padding:8px 0!important;border-top:1px solid #E8EDF2!important;box-sizing:border-box!important}}
.position-journal-row > .position-journal-details .position-journal-detail-row:first-child{{border-top:0!important}}
.position-journal-row > .position-journal-details .position-journal-detail-row span{{min-width:0!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}}
.position-journal-row > .position-journal-details .position-journal-detail-row span:last-child{{text-align:right!important;white-space:normal!important;overflow:visible!important;text-overflow:clip!important}}
@media(max-width:640px){{
 .position-journal-row > .position-journal-details{{grid-column:1 / -1!important}}
 .position-journal-row > .position-journal-details > summary{{font-size:11px!important;padding:8px 9px!important}}
 .position-journal-row > .position-journal-details .position-journal-detail-body{{padding:3px 9px 6px!important}}
 .position-journal-row > .position-journal-details .position-journal-detail-row{{grid-template-columns:44px 58px 82px minmax(0,1fr)!important;gap:6px!important;padding:7px 0!important;font-size:9.5px!important}}
 .position-journal-row > .position-journal-details .position-journal-detail-row b{{font-size:10px!important}}
}}

/* V279：目標配置直接整合今日持股權重，避免獨立空白面板。 */
.today-target-section{{margin:18px 0 24px;padding:17px 16px 14px;border:1px solid #d7e4ee;border-radius:20px;background:linear-gradient(180deg,#fbfdff,#fff);box-shadow:0 8px 24px rgba(25,62,94,.05);scroll-margin-top:105px}}
.today-target-section-head{{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;padding-bottom:13px;border-bottom:1px solid #e5edf3}}
.today-target-eyebrow{{font-size:9px;letter-spacing:.15em;font-weight:900;color:#3a79a3}}
.today-target-section-head h2{{margin:4px 0 4px;font-size:20px;color:#173b5d;font-weight:900}}
.today-target-section-head p{{margin:0;color:#71859a;font-size:11px;line-height:1.55}}
.today-target-status{{flex:none;padding:7px 9px;border-radius:999px;font-size:10px;font-weight:850}}
.today-target-status.is-ready{{background:#e9f7ef;color:#087443}}.today-target-status.is-pending{{background:#fff4e5;color:#9a651d}}
.today-target-reminder{{display:flex;gap:10px;align-items:center;margin:12px 0;padding:11px 12px;border:1px solid #e0eaf2;border-radius:13px;background:#f3f8fc}}
.today-target-reminder-icon{{display:grid;place-items:center;width:30px;height:30px;border-radius:10px;background:#e1eef8;color:#276b96;font-size:20px;flex:none}}
.today-target-reminder b,.today-target-reminder span{{display:block}}.today-target-reminder b{{font-size:12px;color:#244f70}}.today-target-reminder span{{margin-top:3px;font-size:10px;line-height:1.5;color:#71859a}}
.today-target-list{{display:grid;grid-template-columns:1fr;gap:0}}
.today-target-row{{display:grid;grid-template-columns:minmax(0,1fr) 104px;gap:12px;align-items:center;padding:13px 0;border-bottom:1px solid #e9eff4;min-width:0}}
.today-target-main{{min-width:0}}.today-target-name b{{display:block;font-size:13px;line-height:1.35;color:#244f70;overflow-wrap:anywhere}}.today-target-name small{{display:block;margin-top:3px;font-size:10px;color:#8998a6}}
.today-target-current{{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 7px;margin-top:8px}}.today-target-current span{{font-size:10px;color:#71859a}}.today-target-current b{{font-size:12px;color:#294e6d}}.today-target-current i{{font-size:10px;font-style:normal;font-weight:800}}.target-gap-over{{color:#b45309}}.target-gap-under{{color:#0b6f9e}}.target-gap-ok{{color:#087443}}.target-gap-pending{{color:#8998a6}}
.today-target-track{{height:5px;margin-top:7px;background:#edf2f6;border-radius:99px;overflow:hidden}}.today-target-track span{{display:block;height:100%;background:#7ba8c9;border-radius:99px}}
.today-target-meta{{display:flex;flex-wrap:wrap;gap:4px 10px;margin-top:5px;color:#71859a;font-size:9px}}
.today-target-input{{display:flex;flex-direction:column;gap:5px;min-width:0}}.today-target-input>span:first-child{{font-size:10px;font-weight:800;color:#71859a}}.today-target-input-wrap{{display:flex;align-items:center;gap:4px}}.today-target-input input{{width:100%;min-width:0;box-sizing:border-box;border:1px solid #c9d9e6;border-radius:10px;padding:10px 7px;background:#fff;text-align:right;font:inherit;font-size:15px;font-weight:900;color:#173b5d}}.today-target-input i{{font-style:normal;font-size:11px;color:#71859a}}
.today-target-footer{{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:13px;padding-top:13px;border-top:1px solid #e1eaf1}}.today-target-footer>div{{min-width:0}}.today-target-footer span,.today-target-footer b,.today-target-footer small{{display:block}}.today-target-footer span{{font-size:10px;color:#71859a}}.today-target-footer b{{margin-top:2px;font-size:20px;color:#173b5d}}.today-target-footer small{{margin-top:4px;font-size:10px;line-height:1.45;color:#71859a}}.today-target-footer button{{flex:none;border:0;border-radius:11px;background:#1e5f8a;color:#fff;padding:12px 14px;font-size:11px;font-weight:900}}.today-target-footer button:disabled{{opacity:.42}}.today-target-footnote{{margin:10px 0 0;color:#8998a6;font-size:10px;line-height:1.6}}
.target-allocation-disclosure{{margin:10px 0 16px;border:1px solid #dce7ef;border-radius:14px;background:#f8fbfd;overflow:hidden}}.target-allocation-disclosure>summary{{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:13px 14px;cursor:pointer;list-style:none}}.target-allocation-disclosure>summary::-webkit-details-marker{{display:none}}.target-allocation-disclosure>summary b,.target-allocation-disclosure>summary small{{display:block}}.target-allocation-disclosure>summary b{{font-size:13px;color:#244f70}}.target-allocation-disclosure>summary small{{margin-top:4px;font-size:10px;color:#71859a}}.target-allocation-disclosure .target-allocation-panel{{margin:0;border:0;border-top:1px solid #e1eaf1;border-radius:0;box-shadow:none}}
@media(max-width:520px){{.today-target-section{{padding:14px 12px;border-radius:17px}}.today-target-section-head h2{{font-size:18px}}.today-target-row{{grid-template-columns:minmax(0,1fr) 91px;gap:9px;padding:12px 0}}.today-target-name b{{font-size:12px}}.today-target-input input{{padding:10px 5px;font-size:14px}}.today-target-footer{{align-items:stretch;flex-direction:column}}.today-target-footer button{{width:100%;padding:13px}}.today-target-status{{font-size:9px;padding:6px 7px}}}}

.today-target-top-reminder{{display:flex;align-items:center;gap:10px;margin:0 0 12px;padding:11px 13px;border:1px solid #d5e4ef;border-radius:14px;background:#f7fbff;text-decoration:none;color:#244f70;scroll-margin-top:100px}}
.today-target-top-icon{{display:grid;place-items:center;width:30px;height:30px;flex:none;border-radius:10px;background:#e1eef8;color:#276b96;font-size:19px}}
.today-target-top-copy{{display:block;flex:1;min-width:0}}.today-target-top-copy b,.today-target-top-copy small{{display:block}}.today-target-top-copy b{{font-size:12px;font-weight:900}}.today-target-top-copy small{{margin-top:3px;color:#71859a;font-size:10px;line-height:1.4}}.today-target-top-reminder>strong{{flex:none;color:#276b96;font-size:10px;white-space:nowrap}}


/* V281：持股比例預設收合，展開後比較目前與目標配置。 */
.today-target-column-head{{grid-template-columns:minmax(0,1fr) auto!important}}
.today-target-column-head span:last-child{{text-align:right}}
.today-target-row{{display:block!important;padding:0!important;border-bottom:1px solid #edf1f5}}
.today-target-summary{{display:block;list-style:none;cursor:pointer;padding:13px 0;outline:none}}
.today-target-summary::-webkit-details-marker{{display:none}}
.today-target-summary-head{{display:grid;grid-template-columns:minmax(0,1fr) auto auto 18px;gap:9px;align-items:center}}
.today-target-summary-weight{{font-size:12px;font-weight:900;color:#244c6a;font-variant-numeric:tabular-nums;white-space:nowrap}}
.today-target-day{{font-size:11px;font-weight:850;font-variant-numeric:tabular-nums;white-space:nowrap}}
.today-target-day-up{{color:#d94841}}.today-target-day-down{{color:#16845b}}.today-target-day-flat{{color:#8292a0}}
.today-target-chevron{{color:#8297a8;font-size:17px;transition:transform .2s cubic-bezier(.22,.8,.26,1);text-align:center}}
.today-target-row[open] .today-target-chevron{{transform:rotate(180deg)}}
.today-target-summary-track{{height:6px;margin-top:9px;border-radius:99px;background:#edf3f7;overflow:hidden}}
.today-target-summary-track span{{display:block;height:100%;border-radius:99px;background:#477fd1}}
.today-target-expanded{{padding:0 0 14px}}
.today-target-compare-grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
.today-target-compare{{min-width:0}}
.today-target-bar-label{{display:flex;justify-content:space-between;align-items:baseline;gap:6px;margin-bottom:6px}}
.today-target-bar-label span{{font-size:10px;color:#74899a}}.today-target-bar-label b{{font-size:13px;color:#243f56;font-variant-numeric:tabular-nums}}
.today-target-compare-track{{height:7px;background:#edf2f6;border-radius:99px;overflow:hidden}}
.today-target-compare-track span{{display:block;height:100%;border-radius:99px}}
.today-target-current-fill{{background:#477fd1}}.today-target-target-fill{{background:#e5a34e}}
.today-target-difference{{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:13px 0;padding:11px 12px;background:#f7fafc;border:1px solid #e8eef3;border-radius:12px}}
.today-target-difference span,.today-target-difference b{{display:block}}
.today-target-difference span{{font-size:9px;color:#7c8e9d;line-height:1.5}}
.today-target-difference b{{margin-top:4px;font-size:12px;line-height:1.4;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}}
.today-target-input{{max-width:150px;margin-left:auto}}
@media(max-width:520px){{.today-target-summary{{padding:12px 0}}.today-target-summary-head{{grid-template-columns:minmax(0,1fr) auto auto 15px;gap:6px}}.today-target-summary-weight{{font-size:11px}}.today-target-day{{font-size:10px}}.today-target-compare-grid{{gap:9px}}.today-target-bar-label span{{font-size:9px}}.today-target-bar-label b{{font-size:12px}}.today-target-difference{{gap:8px;padding:10px}}.today-target-difference b{{font-size:11px}}.today-target-input{{max-width:130px}}}}
/* V280：移除今日頁頂部提醒，目標比例採精簡清單呈現。 */
.today-target-section{{margin:18px 0 24px;padding:18px 17px 14px;border:1px solid #d8e4ed;border-radius:18px;background:#fff;box-shadow:0 5px 18px rgba(25,62,94,.035);scroll-margin-top:100px}}
.today-target-section-head{{display:flex;align-items:center;justify-content:space-between;gap:10px;padding-bottom:14px;border-bottom:1px solid #e8eef3}}
.today-target-eyebrow{{font-size:9px;letter-spacing:.12em;font-weight:850;color:#64829a}}
.today-target-section-head h2{{margin:3px 0 4px;font-size:20px;color:#18364e;font-weight:900}}
.today-target-section-head p{{margin:0;color:#75889a;font-size:11px;line-height:1.5}}
.today-target-status{{flex:none;padding:6px 9px;border-radius:999px;font-size:10px;font-weight:850;white-space:nowrap}}
.today-target-status.is-ready{{background:#edf7f1;color:#18784c}}.today-target-status.is-pending{{background:#fff5e7;color:#95651e}}
.today-target-column-head{{display:grid;grid-template-columns:minmax(0,1fr) 94px;gap:12px;padding:12px 0 7px;color:#8a9aaa;font-size:10px;font-weight:800}}
.today-target-column-head span:last-child{{text-align:center}}
.today-target-list{{display:grid;grid-template-columns:1fr;gap:0}}
.today-target-row{{display:grid;grid-template-columns:minmax(0,1fr) 94px;gap:12px;align-items:center;padding:12px 0;border-bottom:1px solid #edf1f5;min-width:0}}
.today-target-main{{min-width:0}}
.today-target-name b{{display:block;font-size:13px;line-height:1.35;color:#263f54;overflow-wrap:anywhere}}
.today-target-name small{{display:block;margin-top:3px;font-size:10px;color:#8a9aaa}}
.today-target-current{{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 7px;margin-top:6px}}
.today-target-current span{{font-size:10px;color:#8798a7}}.today-target-current b{{font-size:12px;color:#294e6d}}.today-target-current i{{font-size:10px;font-style:normal;font-weight:750}}
.target-gap-over{{color:#b45309}}.target-gap-under{{color:#2879a7}}.target-gap-ok{{color:#178052}}.target-gap-pending{{color:#8998a6}}
.today-target-track{{height:4px;margin-top:8px;border-radius:999px;background:#edf3f7;overflow:hidden}}.today-target-track span{{display:block;height:100%;border-radius:999px;background:#8bb4d2}}
.today-target-input{{display:flex;flex-direction:column;gap:5px;align-items:stretch;min-width:0}}.today-target-input>span:first-child{{font-size:10px;color:#8798a7;text-align:center}}
.today-target-input-wrap{{display:flex;align-items:center;gap:3px;padding:0 7px;border:1px solid #d5e1eb;border-radius:10px;background:#fbfdff}}
.today-target-input-wrap:focus-within{{border-color:#5d91b6;box-shadow:0 0 0 2px rgba(93,145,182,.12)}}
.today-target-input input{{width:100%;min-width:0;padding:10px 0;border:0;outline:0;background:transparent;color:#20394e;font-size:14px;font-weight:850;text-align:right}}
.today-target-input-wrap i{{font-size:11px;font-style:normal;color:#8397a9}}
.today-target-footer{{display:flex;align-items:center;justify-content:space-between;gap:12px;padding-top:14px}}
.today-target-footer>div span,.today-target-footer>div small{{display:block;color:#7b8d9d;font-size:10px;line-height:1.45}}
.today-target-footer>div b{{display:block;margin:2px 0;font-size:22px;line-height:1.15;color:#1d4968;font-variant-numeric:tabular-nums}}
.today-target-footer button{{flex:none;padding:11px 17px;border:0;border-radius:11px;background:#245f83;color:#fff;font-size:12px;font-weight:850;box-shadow:0 3px 8px rgba(36,95,131,.14)}}.today-target-footer button:disabled{{opacity:.4;box-shadow:none}}
.today-target-footnote{{margin:11px 0 0;padding-top:10px;border-top:1px solid #edf1f5;color:#8a9aaa;font-size:10px;line-height:1.5}}
.today-target-top-reminder,.today-target-reminder{{display:none!important}}
@media(max-width:520px){{.today-target-section{{padding:15px 12px;border-radius:16px}}.today-target-section-head h2{{font-size:18px}}.today-target-row,.today-target-column-head{{grid-template-columns:minmax(0,1fr) 88px;gap:9px}}.today-target-row{{padding:11px 0}}.today-target-name b{{font-size:12px}}.today-target-current i{{font-size:9px}}.today-target-input-wrap{{padding:0 5px}}.today-target-input input{{font-size:14px}}.today-target-footer{{align-items:stretch;flex-direction:column}}.today-target-footer button{{width:100%;padding:13px}}.today-target-status{{font-size:9px;padding:6px 7px}}}}
/* V282.3：目標配置採用目前比例／可調目標／差距／當日漲跌的清晰表格。 */
.today-target-column-head.redesigned-column-head{{display:grid;grid-template-columns:minmax(120px,1.5fr) minmax(150px,1fr) minmax(105px,.8fr) minmax(80px,.65fr);gap:10px;align-items:center;padding:11px 0;background:#f2f7fb;border-radius:12px;margin:10px 0 0;padding-left:10px;padding-right:10px;color:#5c748a}}
.today-target-column-head.redesigned-column-head span:last-child{{text-align:right}}
.redesigned-target-summary{{display:grid!important;grid-template-columns:minmax(120px,1.5fr) minmax(150px,1fr) minmax(105px,.8fr) minmax(80px,.65fr) 12px;gap:10px;align-items:center;padding:12px 4px!important}}
.redesigned-target-main{{min-width:0}}.redesigned-current{{margin-top:7px;display:grid;grid-template-columns:auto auto;gap:4px 8px;align-items:center}}.redesigned-current>span,.redesigned-col-label{{font-size:10px;color:#8193a2;font-weight:750}}.redesigned-current>b{{font-size:12px;color:#244c6a;text-align:right}}.redesigned-current-track{{grid-column:1/-1;height:5px;background:#edf2f6;border-radius:99px;overflow:hidden}}.redesigned-current-track i{{display:block;height:100%;background:#4383d7;border-radius:99px}}
.redesigned-target-control,.redesigned-gap,.redesigned-day{{min-width:0}}.redesigned-col-label{{display:block;margin-bottom:5px}}.redesigned-stepper{{display:flex;align-items:center;min-width:0;border:1px solid #dce7f1;border-radius:10px;background:#fbfdff;overflow:hidden}}.redesigned-stepper button{{flex:0 0 30px;height:34px;border:0;background:#f2f7fb;color:#1768a6;font-size:18px;font-weight:800;cursor:pointer}}.redesigned-stepper input{{width:100%;min-width:0;box-sizing:border-box;padding:7px 2px;border:0;border-left:1px solid #e2ebf3;border-right:1px solid #e2ebf3;outline:0;background:transparent;text-align:center;color:#173b5d;font-size:13px;font-weight:900;font-variant-numeric:tabular-nums}}.redesigned-stepper>span{{display:none}}.redesigned-stepper button:active{{background:#dcecf8}}.redesigned-gap-value,.redesigned-day b{{display:block;font-size:11px;font-weight:850;font-variant-numeric:tabular-nums;white-space:nowrap}}.redesigned-gap-value{{color:#71859a}}.redesigned-gap-value.gap-over{{color:#d94841}}.redesigned-gap-value.gap-under{{color:#16845b}}.redesigned-gap-value.gap-even{{color:#71859a}}.redesigned-target-row[open] .redesigned-target-summary{{background:#fbfdff}}.redesigned-target-row .today-target-expanded{{padding:0 8px 14px}}.redesigned-target-row .today-target-chevron{{font-size:16px}}
@media(max-width:700px){{.today-target-column-head.redesigned-column-head{{display:none}}.redesigned-target-summary{{grid-template-columns:minmax(0,1fr) minmax(125px,.9fr);gap:10px;padding:13px 2px!important}}.redesigned-target-main{{grid-column:1;grid-row:1}}.redesigned-target-control{{grid-column:2;grid-row:1}}.redesigned-target-control .redesigned-col-label{{text-align:center}}.redesigned-gap{{grid-column:1;grid-row:2;display:flex;align-items:center;gap:7px}}.redesigned-gap .redesigned-col-label{{margin:0}}.redesigned-gap-value{{font-size:10px}}.redesigned-day{{grid-column:2;grid-row:2;display:flex;align-items:center;justify-content:flex-end;gap:6px}}.redesigned-day .redesigned-col-label{{margin:0}}.redesigned-day b{{font-size:10px}}.redesigned-target-summary>.today-target-chevron{{grid-column:2;grid-row:3;justify-self:end;margin-top:-4px}}.redesigned-stepper{{max-width:180px;margin:0 auto}}.redesigned-stepper button{{flex-basis:32px;height:36px}}.redesigned-stepper input{{font-size:14px}}.redesigned-current{{margin-top:5px}}.redesigned-current>span{{font-size:9px}}.redesigned-current>b{{font-size:12px}}}}
@media(max-width:380px){{.redesigned-target-summary{{grid-template-columns:minmax(0,1fr) minmax(112px,.9fr);gap:8px}}.redesigned-stepper button{{flex-basis:27px}}.redesigned-stepper input{{font-size:13px}}.redesigned-day,.redesigned-gap{{flex-wrap:wrap;gap:4px}}}}
/* V281.3：只調整「目標配置／持股比例表」中文字體，走勢區不變。 */
.today-target-section,
.today-target-section *{{
  font-family:-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif!important;
  -webkit-font-smoothing:antialiased;
  text-rendering:optimizeLegibility;
}}
.today-target-section-head h2{{font-size:20px!important;font-weight:750!important;letter-spacing:.01em!important;}}
.today-target-section-head p{{font-size:12px!important;font-weight:400!important;letter-spacing:.01em!important;}}
.today-target-column-head{{font-size:11px!important;font-weight:600!important;letter-spacing:.01em!important;}}
.today-target-name b{{font-size:14px!important;font-weight:650!important;letter-spacing:.005em!important;}}
.today-target-name small{{font-size:11px!important;font-weight:450!important;letter-spacing:.01em!important;}}
.today-target-summary-weight,.today-target-day{{font-size:12px!important;font-weight:650!important;font-variant-numeric:tabular-nums;letter-spacing:0!important;}}
.today-target-bar-label span,.today-target-difference span,.today-target-input>span:first-child{{font-size:11px!important;font-weight:500!important;letter-spacing:.01em!important;}}
.today-target-bar-label b,.today-target-difference b{{font-size:13px!important;font-weight:650!important;letter-spacing:0!important;font-variant-numeric:tabular-nums;}}
.today-target-footer>div b{{font-size:21px!important;font-weight:700!important;letter-spacing:0!important;}}
.today-target-footer button{{font-size:12px!important;font-weight:650!important;letter-spacing:.01em!important;}}
@media(max-width:520px){{
 .today-target-section-head h2{{font-size:19px!important}}
 .today-target-name b{{font-size:13px!important}}
 .today-target-summary-weight,.today-target-day{{font-size:11px!important}}
}}

/* V284 首頁重整：參考投資帳戶 App 的資訊層級，保留原有資料來源與互動。 */
.daily-home{{max-width:1180px!important;margin:0 auto!important}}
.daily-hero{{background:linear-gradient(135deg,#073566,#0b477c)!important;border-radius:20px!important}}
.daily-home .pwa-install-card{{display:none!important}}
.home-portfolio-card{{margin-bottom:12px!important}}
.home-contribution-section,.home-journal-section{{display:block;min-width:0;margin:12px 0}}
.home-contribution-section>.daily-card{{min-width:0;margin:0!important;box-sizing:border-box}}
.home-journal-section>.position-journal{{min-width:0;margin:0!important;background:#fff;border:1px solid #dce6f0;border-radius:18px;box-shadow:0 5px 18px rgba(22,49,78,.055);padding:15px!important;box-sizing:border-box}}
.home-lower-dashboard{{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;align-items:start;margin:12px 0}}
.home-lower-dashboard{{grid-template-columns:minmax(0,1.15fr) minmax(280px,.85fr)}}
.home-dashboard-card{{min-width:0;background:#fff;border:1px solid #dce6f0;border-radius:18px;padding:16px;box-shadow:0 5px 18px rgba(22,49,78,.055);box-sizing:border-box}}
.home-dashboard-card-head{{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px;padding-bottom:11px;border-bottom:1px solid #e7edf4}}
.home-dashboard-card-head h2{{margin:0;color:#173b5d;font-size:19px;font-weight:850}}
.home-dashboard-card-head small{{display:block;margin-top:4px;color:#7b8ea1;font-size:11px;line-height:1.5}}
.home-dashboard-card-head a{{color:#426e98;font-size:11px;font-weight:750;text-decoration:none;white-space:nowrap}}
.home-holdings-table-head,.home-holding-row{{display:grid;grid-template-columns:minmax(0,1fr) 75px minmax(86px,.75fr);gap:8px;align-items:center}}
.home-holdings-table-head{{padding:8px 3px;color:#7d8c9b;font-size:10px;font-weight:750}}
.home-holdings-table-head span:last-child{{text-align:right}}
.home-holding-row{{padding:11px 3px;border-top:1px solid #edf1f5;color:#26394d;text-decoration:none}}
.home-holding-name{{min-width:0;display:flex;flex-direction:column;gap:3px}}
.home-holding-name b{{font-size:13px;font-weight:800;overflow-wrap:anywhere}}
.home-holding-name small,.home-holding-value small{{color:#8291a0;font-size:10px}}
.home-holding-price{{font-size:12px;font-weight:750;font-variant-numeric:tabular-nums}}
.home-holding-value{{text-align:right;font-size:12px;font-weight:850;font-variant-numeric:tabular-nums}}
.home-holding-value small{{display:block;margin-top:3px}}
.home-allocation-body{{display:grid;grid-template-columns:minmax(100px,.9fr) minmax(0,1.1fr);gap:14px;align-items:center}}
.home-allocation-donut{{width:min(100%,190px);aspect-ratio:1;border-radius:50%;display:grid;place-items:center;margin:0 auto;position:relative}}
.home-allocation-donut:before{{content:"";position:absolute;inset:23%;border-radius:50%;background:#fff;box-shadow:inset 0 0 0 1px #edf1f5}}
.home-allocation-donut>div{{z-index:1;text-align:center;max-width:68%;display:flex;flex-direction:column;gap:4px}}
.home-allocation-donut small{{color:#75879a;font-size:10px}}
.home-allocation-donut b{{color:#173b5d;font-size:15px;overflow-wrap:anywhere}}
.home-allocation-legend{{min-width:0}}
.home-allocation-legend-row{{display:grid;grid-template-columns:9px minmax(0,1fr) auto;align-items:center;gap:7px;padding:7px 0;border-bottom:1px solid #eff2f6;font-size:11px}}
.home-allocation-legend-row:last-child{{border-bottom:0}}
.home-allocation-legend-row i{{width:8px;height:8px;border-radius:3px}}
.home-allocation-legend-row span{{min-width:0;overflow-wrap:anywhere;font-weight:700}}
.home-allocation-legend-row span small{{display:block;color:#8b99a7;font-size:9px;font-weight:500}}
.home-allocation-legend-row>b{{font-variant-numeric:tabular-nums}}
.home-dashboard-empty{{padding:18px 6px;color:#8796a5;font-size:12px;line-height:1.7}}
.home-contribution-section .contribution-card{{height:auto;box-sizing:border-box}}
.home-journal-section .position-journal-head h2{{font-size:19px!important}}
@media(max-width:760px){{
 .daily-home{{padding-left:0!important;padding-right:0!important}}
 .daily-hero{{margin-left:0!important;margin-right:0!important;border-radius:0 0 18px 18px!important}}
 .home-contribution-section,.home-journal-section,.home-lower-dashboard{{grid-template-columns:minmax(0,1fr);gap:10px;margin:10px 0}}
 .home-contribution-section>.daily-card,.home-journal-section>.position-journal{{margin:0 8px!important}}
 .home-dashboard-card{{margin:0 8px!important;padding:14px;border-radius:16px}}
 .home-allocation-body{{grid-template-columns:minmax(105px,.8fr) minmax(0,1.2fr);gap:10px}}
 .home-allocation-donut{{max-width:155px}}
 .home-dashboard-card-head h2{{font-size:17px}}
}}
@media(max-width:370px){{
 .home-allocation-body{{grid-template-columns:1fr}}
 .home-allocation-donut{{max-width:165px}}
 .home-allocation-legend{{display:grid;grid-template-columns:1fr 1fr;gap:0 10px}}
 .home-holdings-table-head,.home-holding-row{{grid-template-columns:minmax(0,1fr) 60px minmax(76px,.75fr);gap:5px}}
}}


/* Highest-priority iOS touch-state fix, deliberately last in the homepage stylesheet. */
.home-holdings-preview .home-holding-card > .home-holding-trigger,
.home-holdings-preview .home-holding-card > .home-holding-trigger:active,
.home-holdings-preview .home-holding-card > .home-holding-trigger:focus,
.home-holdings-preview .home-holding-card > .home-holding-trigger:focus-visible,
.home-holdings-preview .home-holding-card > .home-holding-trigger:active:focus {{
  -webkit-appearance:none!important; appearance:none!important;
  background:linear-gradient(100deg,var(--holding-tint,#F5F8F5),rgba(255,255,255,.98) 88%)!important;
  background-color:var(--holding-tint,#F5F8F5)!important; background-image:none!important;
  color:#17324D!important; -webkit-text-fill-color:#17324D!important;
  opacity:1!important; filter:none!important; -webkit-filter:none!important;
  mix-blend-mode:normal!important; outline:none!important;
  -webkit-tap-highlight-color:rgba(72,137,174,.08)!important;
}}
.home-holdings-preview .home-holding-card > .home-holding-trigger:active {{
  transform:scale(.995)!important;
  box-shadow:inset 0 0 0 1px rgba(112,151,177,.16)!important;
}}
.home-holdings-preview .home-holding-card > .home-holding-trigger .home-holding-chevron {{
  background:#fff!important; color:var(--holding-accent,#557b62)!important;
  -webkit-text-fill-color:var(--holding-accent,#557b62)!important;
}}
</style>''' + _render_home_v2({
        "eyebrow": hero_eyebrow, "relative_html": relative_text, "market_html": market_text,
        "market_status": market_status_text, "portfolio_label": portfolio_label, "portfolio_html": portfolio_text,
        "total_value": float(total_value or 0), "total_cost": float(total_cost or 0),
        "pl_html": fmt_pct(pl_total) if pl_total is not None else "—", "holdings_count": len(holdings or []),
        "quote_quality": (f"{closed_label}，顯示 {contribution_target_day:%m/%d} 收盤資料。" if closed_label else
                          quote_freshness({str(h.get("code")): (price_map or {}).get(str(h.get("code"))) for h in holdings}, now=taiwan_now())["text"]),
        "sync_title": home_sync_title, "sync_detail": home_sync_detail,
        "contribution_day_label": _contribution_day_label, "stale_notice": stale_notice,
        "impact_title": f"{contribution_target_day:%m/%d} 組合貢獻" if closed_label else "",
        "impact_basis_notice": basis_notice, "impact_counts": impact_counts, "impact_sums": impact_sums,
        "trend_rows": trend_rows or [], "trend_day": contribution_target_day.isoformat(),
        "day_word": "今天" if contribution_target_day == calendar_today else f"{contribution_target_day:%m/%d} ",
        "day_base": _day_base, "portfolio_pct": portfolio_pct, "relative": relative, "watch": home_watch_now,
        "contribution_groups": contribution_html, "holdings_html": _home_holdings_preview_html,
        "journal_html": position_journal_html,
        "live_script": home_intraday_script, "empty": bool(empty)})


def _homepage_quote_map_seed_realtime_cache(prices):
    """把持久行情快照放回現行 3mo cache；get_realtime_stocks_bulk 可再疊加官方 MIS 即時價。"""
    try:
        cache_day, cache_session = _realtime_cache_period()
        now = time.time()
        # Route through the bounded LRU writer. Directly assigning here used
        # to bypass REALTIME_CACHE_MAX_ITEMS and let persistent per-user quote
        # snapshots grow the process cache without the hotfix's size ceiling.
        for code, item in (prices or {}).items():
            if not isinstance(item, dict) or not item.get("close"):
                continue
            key = f"{code}:3mo:{cache_day}:{cache_session}"
            seeded = dict(item)
            seeded.setdefault("_history_fetched_at", now)
            seeded.setdefault("_history_period", f"{cache_day}:{cache_session}")
            _store_realtime_cache(key, seeded, at=now)
    except Exception as exc:
        print("⚠️ 首頁持久行情快取預熱失敗：%s" % type(exc).__name__, flush=True)


def _render_fast_portfolio_entry(uid, positions, polling_enabled=True):
    # Small first-paint: latest same-day prices first.
    positions = list(positions or [])
    codes = [str(p.get("code") or "").strip() for p in positions if p.get("code")]
    quotes = _same_day_home_quote_map(uid, codes)
    taiex = (fetch_taiex_intraday(stale_while_revalidate=True)
             if _is_taiwan_intraday_window() and polling_enabled else None)
    try:
        idx_pct = float(taiex.get("pct")) if taiex and taiex.get("pct") is not None else None
    except (TypeError, ValueError):
        idx_pct = None
    indexed = {str(code): quote for code, quote in quotes.items() if isinstance(quote, dict)}
    complete = bool(positions) and all(code in indexed for code in codes)
    total_value = sum(float(indexed[code].get("close") or 0) * int(p.get("shares") or 0)
                      for p in positions for code in [str(p.get("code") or "").strip()]
                      if code in indexed) if complete else None
    total_cost = sum(float(p.get("cost") or 0) * int(p.get("shares") or 0) for p in positions)
    total_pl_pct = ((total_value / total_cost - 1) * 100
                    if total_value is not None and total_cost > 0 else None)
    def pct_text(value):
        if value is None:
            return "同步中"
        try:
            return f"{float(value):+.2f}%"
        except (TypeError, ValueError):
            return "同步中"
    row_html = []
    for p in positions:
        code = str(p.get("code") or "").strip()
        quote = indexed.get(code)
        name = stock_display_name(code, {}, None) or code
        if quote:
            try:
                close_text = f"{float(quote.get('close')):,.2f}"
            except (TypeError, ValueError):
                close_text = "同步中"
            change_text = pct_text(quote.get("pct"))
            style = "up" if str(change_text).startswith("+") else ("down" if str(change_text).startswith("-") else "")
            updated = html.escape(str(quote.get("updated_at") or "今日有效行情"))
        else:
            close_text, change_text, style, updated = "同步中", "等待今日報價", "", "尚未取得今日有效報價"
        row_html.append(
            f'<div class="instant-holding" data-code="{html.escape(code, quote=True)}">'
            f'<div><b>{html.escape(str(name))}</b><small>{html.escape(code)} · <span class="instant-updated">{updated}</span></small></div>'
            f'<div class="instant-number"><b class="instant-price">{close_text}</b>'
            f'<span class="instant-pct {style}">{change_text}</span></div></div>')
    current_day = taiwan_today().strftime("%Y/%m/%d")
    market_text = pct_text(idx_pct)
    market_note = (f"TWSE MIS · 更新 {html.escape(str(taiex.get('updated_at') or '今日資料'))}"
                   if idx_pct is not None and taiex else "背景同步今日加權指數；不使用前一交易日資料")
    body = f'''<style>
.instant-home{{max-width:820px;margin:0 auto 22px;color:#172D43}}
.instant-hero{{padding:20px 17px;background:linear-gradient(145deg,#163B5D,#245B84);border-radius:18px;color:#fff;box-shadow:0 8px 24px rgba(20,50,80,.12)}}
.instant-kicker{{font-size:10px;letter-spacing:.17em;color:#BED8EC;font-weight:800}}
.instant-hero h1{{margin:7px 0 4px;font-size:25px;line-height:1.3;color:#fff}}
.instant-note{{font-size:12px;color:#D6E4EF;line-height:1.7}}
.instant-metrics{{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin:12px 0}}
.instant-metric{{padding:14px;border:1px solid #DCE7F0;border-radius:13px;background:#fff}}
.instant-impact-grid{{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin:0 0 12px}}
.instant-impact{{min-width:0;padding:12px;border:1px solid #DCE7F0;border-radius:13px;background:#fff}}
.instant-impact h3{{font-size:13px;margin:0 0 8px;color:#254F70}}
.instant-impact-row{{padding:8px 0;border-top:1px solid #EDF1F5}}
.instant-impact-row:first-child{{border-top:0}}
.instant-impact-row b{{display:block;font-size:12px}}
.instant-impact-row small{{display:block;color:#718397;font-size:10px;line-height:1.5;margin-top:3px}}
.instant-impact-row strong{{display:block;font-size:12px;margin-top:4px}}
.instant-impact-row .up{{color:#D7463A}}.instant-impact-row .down{{color:#078D64}}
.instant-metric small{{display:block;color:#647A8E;font-size:11px;font-weight:700}}
.instant-metric b{{display:block;font-size:23px;margin-top:5px;color:#173C5B}}
.instant-holdings{{border:1px solid #DFE7EF;border-radius:14px;background:#fff;overflow:hidden}}
.instant-holdings-head{{padding:13px 14px;background:#F1F6FA;display:flex;justify-content:space-between;gap:10px;font-weight:800}}
.instant-holding{{display:flex;justify-content:space-between;gap:10px;padding:12px 14px;border-top:1px solid #E9EEF3;align-items:center}}
.instant-holding b{{display:block;font-size:14px}}
.instant-holding small{{display:block;color:#75879A;font-size:10px;margin-top:4px;line-height:1.45}}
.instant-number{{text-align:right;white-space:nowrap}}
.instant-number .instant-price{{font-variant-numeric:tabular-nums}}
.instant-pct{{display:block;margin-top:4px;font-size:12px;font-weight:800;color:#738496}}
.instant-pct.up{{color:#D7463A}}.instant-pct.down{{color:#078D64}}
.instant-foot{{margin-top:10px;color:#63788B;font-size:11px;line-height:1.7}}
@media(max-width:480px){{.instant-hero{{margin:0 -2px;border-radius:16px}}.instant-metric b{{font-size:20px}}}}
</style>
<section class="instant-home" id="instant-home" data-today="{taiwan_today().isoformat()}">
  <div class="instant-hero"><div class="instant-kicker">TAIWAN STOCK BOT · {current_day}</div>
    <h1>今日投資狀態</h1><div class="instant-note">先顯示今天已取得的有效行情；最新資料在背景同步，不使用昨天報價冒充今天。</div>
  </div>
  <div class="instant-metrics">
    <div class="instant-metric"><small>加權指數今日漲跌</small><b id="instant-taiex">{market_text}</b><span class="instant-note" id="instant-taiex-note" style="color:#63788B">{market_note}</span></div>
    <div class="instant-metric"><small>持股總市值</small><b id="instant-total-value">{f"{total_value:,.0f}" if total_value is not None else "同步中"}</b><span class="instant-note" id="instant-total-pct" style="color:#63788B">成本報酬 {pct_text(total_pl_pct)}</span></div>
  </div>
  <div class="instant-impact-grid">
    <section class="instant-impact"><h3>今日正貢獻</h3><div id="instant-positive"><small>正在同步有效行情…</small></div></section>
    <section class="instant-impact"><h3>今日負貢獻</h3><div id="instant-negative"><small>正在同步有效行情…</small></div></section>
  </div>
  <div class="instant-holdings"><div class="instant-holdings-head"><span>我的持股即時行情</span><span id="instant-covered">今日有效 {len(indexed)}/{len(codes)} 檔</span></div>
  {''.join(row_html) if row_html else '<div class="instant-holding">尚未新增持股；行情區塊會在背景更新。</div>'}
  </div>
  <div class="instant-foot" id="instant-foot">今日有效行情會先沿用當天最近一次成功報價；資料刷新後自動更新。完整市場分析正在背景載入。</div>
</section>
<script>
(function(){{
 var root=document.getElementById('instant-home'); if(!root) return;
 var codes={json.dumps(codes, ensure_ascii=False)};
 var positions={json.dumps([{"code": str(p.get("code") or "").strip(), "shares": int(p.get("shares") or 0), "cost": float(p.get("cost") or 0)} for p in positions], ensure_ascii=False)};
 var positionMap={{}}; positions.forEach(function(p){{positionMap[String(p.code)]=p;}});
 var qs=new URLSearchParams(window.location.search); qs.delete('fragment'); qs.delete('fast'); qs.delete('detail'); qs.delete('_nav');
 function url(path){{var q=new URLSearchParams(qs); return path+(q.toString()?'?'+q.toString():'');}}
 function fmtPct(v){{var n=Number(v); return Number.isFinite(n)?((n>0?'+':'')+n.toFixed(2)+'%'):'同步中';}}
 function fmtNum(v){{var n=Number(v); return Number.isFinite(n)?n.toLocaleString('en-US',{{maximumFractionDigits:2,minimumFractionDigits:2}}):'同步中';}}
 function setText(id,value){{var e=document.getElementById(id);if(e)e.textContent=value;}}
 function esc(v){{return String(v==null?'—':v).replace(/[&<>"']/g,function(c){{return ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}})[c];}});}}
 function renderImpact(id,items,positive){{var el=document.getElementById(id);if(!el)return;if(!items||!items.length){{el.innerHTML='<small>目前沒有已驗證的今日貢獻</small>';return;}}el.innerHTML=items.slice(0,5).map(function(item){{var pct=Number(item.pct),con=Number(item.contribution),change=pct>0?'上漲':'下跌',dir=con>0?'增加約':'減少約',cls=con>0?'up':'down';return '<div class="instant-impact-row"><b>'+esc(item.name)+'</b><small>今日'+change+' '+Math.abs(pct).toFixed(2)+'% · '+esc(item.basis_text)+'</small><strong class="'+cls+'">'+dir+' '+Math.abs(con).toFixed(2)+'%</strong></div>';}}).join('');}}
 function applyQuote(code,q){{var row=root.querySelector('.instant-holding[data-code="'+code+'"]');if(!row||!q)return;
   setRow(row,'.instant-price',fmtNum(q.close)); var pct=row.querySelector('.instant-pct'); if(pct){{pct.textContent=fmtPct(q.pct);pct.classList.toggle('up',Number(q.pct)>0);pct.classList.toggle('down',Number(q.pct)<0);}}
   var updated=row.querySelector('.instant-updated'); if(updated)updated.textContent=q.updated_at||'今日有效行情';
 }}
 var started=Date.now(),failures=0;
 function setRow(row,selector,value){{var e=row.querySelector(selector);if(e)e.textContent=value;}}
 async function poll(){{if(!document.getElementById('instant-home'))return;
   try{{var r=await fetch(url('/web/api/portfolio/intraday'),{{credentials:'same-origin',cache:'no-store'}}); if(r.ok){{var d=await r.json(); failures=0;
     if(d.market&&d.market.pct!=null){{setText('instant-taiex',fmtPct(d.market.pct));setText('instant-taiex-note',(d.market.source||'今日加權指數')+' · '+(d.market.updated_at||''));}}
     var q=d.quotes||{{}};Object.keys(q).forEach(function(c){{applyQuote(c,q[c]);}});
     setText('instant-covered','今日有效 '+Object.keys(q).length+'/'+codes.length+' 檔');
     var complete=codes.length>0&&codes.every(function(c){{return !!q[c]&&Number(q[c].close)>0;}});
     if(complete){{
       var v=0,cost=0,valid=true;
       codes.forEach(function(c){{var item=q[c],pos=positionMap[c];if(!pos||!item||!Number.isFinite(Number(item.close))||Number(item.close)<=0){{valid=false;return;}}v+=Number(item.close)*Number(pos.shares||0);cost+=Number(pos.cost||0)*Number(pos.shares||0);}});
       if(valid&&cost>0){{setText('instant-total-value',Math.round(v).toLocaleString('en-US'));setText('instant-total-pct','成本報酬 '+fmtPct((v/cost-1)*100));}}
     }}else{{setText('instant-total-value','同步中');}}
     if(d.portfolio&&d.portfolio.ready){{
       renderImpact('instant-positive',d.portfolio.positive||[],true);
       renderImpact('instant-negative',d.portfolio.negative||[],false);
       if(Number(d.portfolio.stale_count||0)===0){{setText('instant-total-pct','今日組合 '+fmtPct(d.portfolio.pct)+' · 相對大盤 '+fmtPct(d.portfolio.relative));}}
       else{{setText('instant-total-pct','今日貢獻資料不足：尚缺 '+Number(d.portfolio.stale_count)+' 檔有效行情');}}
     }}
     if(d.note)setText('instant-foot',d.note);
   }} }}catch(e){{failures++;}}
   if(document.getElementById('instant-home'))window.setTimeout(poll, failures?5000:5000);
 }}
 poll();
}})();
</script>'''
    if not polling_enabled:
        script_start = body.rfind("<script>")
        if script_start >= 0:
            body = body[:script_start]
    return body


@app.route("/web/portfolio", methods=["GET", "POST"])
@web_login_required
def web_portfolio(uid):
    # 修改首頁問卷／設定後，清掉舊版個人首頁片段。
    if request.method == "POST":
        _web_fragment_cache_clear("portfolio", uid)
        _web_fragment_cache_clear("portfolio-fast", uid)
    # v187：首頁除錯攔截點。每完成一個主要階段就寫入 Render log，
    # 若下一次再 500，可直接知道最後成功到哪一步，不再靠猜。
    def _home_cp(stage, **meta):
        try:
            extra = " ".join(f"{k}={v}" for k, v in meta.items())
            print(f"🧭 HOME_CHECKPOINT stage={stage} {extra}".rstrip(), flush=True)
        except Exception:
            pass

    _home_cp("ENTER", method=request.method, fragment=int(wants_fragment()))
    msg = ""
    if request.method == "POST" and not valid_web_csrf():
        return respond_page("今日", '<div class="msg">安全驗證已過期，請重新整理後再送出。</div>', "portfolio")
    if request.method == "POST":
        updates = {k: (request.form.get(k) or None) for k, _, _, _ in PROFILE_FIELDS}
        missing = [l for k, l, _r, _o in PROFILE_FIELDS if not updates.get(k)]
        if not missing:
            msg = "風險輪廓已儲存。" if update_profile(uid, updates) else "儲存失敗，請稍後再試。"
        else:
            # 明確指出漏了哪幾題，不要只說「有必填未填」讓人自己找
            msg = f"還有 {len(missing)} 題沒選：{'、'.join(missing[:3])}" + (
                " 等" if len(missing) > 3 else "")

    # 首頁完整內容只應由 fragment=1 請求計算；初次完整導覽先回快速載入殼。
    # 舊順序會在顯示載入殼前先查一次 positions，跟後續 fragment 重複查詢，
    # 在 Supabase/Render 慢連線時可能多等數秒，使用者卻看不到進度。
    if request.method == "GET" and not wants_fragment():
        return render_loading_shell(
            "今日", "portfolio",
            [
                "正在連接台股與國際市場資料…",
                "正在整理法人、估值與產業資料…",
                "正在同步你的持股行情與操作紀錄…",
                "正在完成今日市場判讀…",
            ],
            note="資料量較大，請稍候；完成後會直接顯示完整首頁。",
            staged=True,
        )

    # V255：個人首頁片段快取前移到 positions SQL 之前。
    # 因為持股 POST 會主動失效 portfolio-fast，這裡不必每次切回首頁都先查持股清單。
    _home_fast_fragment_key = None
    if request.method == "GET" and wants_fragment() and request.args.get("refresh") != "1":
        _home_fast_fragment_key = (
            str(uid), str(request.args.get("t") or request.cookies.get("stockbot_token") or ""),
            taiwan_today().isoformat(),
            str(request.args.get("trend_period") or "3m"),
            str(request.args.get("trend_benchmark") or "1"),
            tuple(sorted((k, tuple(request.args.getlist(k))) for k in request.args.keys()
                         if k not in {"t", "fragment", "_nav", "refresh", "fast", "detail"})),
            "newbie-card-v1-firstload-performance-v1")
        _home_fast_ttl = 600.0 if _is_taiwan_intraday_window() else 900.0
        _cached_home_fast_body = (None if request.args.get("detail") == "1" else
                                  _web_fragment_cache_get("portfolio-fast", _home_fast_fragment_key, _home_fast_ttl))
        if _cached_home_fast_body is not None and not _is_taiwan_intraday_window():
            print("⚡ 今日首頁命中前置 HTML 快取（非盤中時段）", flush=True)
            return respond_page("今日", _cached_home_fast_body, "portfolio")
        elif _cached_home_fast_body is not None:
            print("↻ 盤中略過前置 HTML 快取，後續完整頁會同步抓取今日行情", flush=True)

    # First paint: never wait for revenue/valuation, institutional data, history charts or MIS.
    # The staged shell displays this fast fragment immediately while detail=1 computes below
    # in a separate request. The browser polls the lightweight intraday API for today's quotes.
    if request.method == "GET" and wants_fragment() and request.args.get("fast") == "1":
        try:
            fast_positions = merge_positions(get_positions(uid))
        except Exception as exc:
            print("⚠️ 首頁即時首屏讀取持股失敗：%s" % type(exc).__name__, flush=True)
            fast_positions = []
        # 快速片段只當載入過場，不另外啟動行情 API／背景抓取；避免它與 detail=1
        # 的完整行情批次同時打 MIS，造成 13 檔只回來 1～2 檔的競爭與限流。
        fast_body = _render_fast_portfolio_entry(uid, fast_positions, polling_enabled=False)
        return respond_page("今日", fast_body, "portfolio")

    # v184：首頁移除風險問卷與「值得注意」入口。
    profile = {}
    positions = merge_positions(get_positions(uid))
    _home_cp("POSITIONS_LOADED", count=len(positions))
    # 位置代號在所有首頁共享資料與即時行情流程都會使用。
    # 必須在進入 shared cache 分支前就建立，否則 shared cache 命中時
    # 會跳過原本的初始化，導致首頁／內部返回首頁出現 NameError。
    position_codes = [str(p.get("code") or "").strip() for p in positions]
    _home_fragment_cache_key = None

    if request.method == "GET" and wants_fragment() and request.args.get("refresh") != "1":
        _home_fragment_cache_key = (
            str(uid), str(request.args.get("t") or request.cookies.get("stockbot_token") or ""),
            taiwan_today().isoformat(),
            tuple(sorted((str(p.get("code") or ""), str(p.get("shares") or ""), str(p.get("cost") or ""))
                         for p in positions)),
            str(request.args.get("trend_period") or "3m"),
            str(request.args.get("trend_benchmark") or "1"),
             "newbie-card-v1-firstload-performance-v1")
        # 首頁已載入完整摘要；短時間內切回先用既有內容，避免重新抓六份共享資料。
        _home_cache_ttl = 600.0 if _is_taiwan_intraday_window() else 900.0
        _cached_home_body = _web_fragment_cache_get(
            "portfolio", _home_fragment_cache_key, _home_cache_ttl)
        if _cached_home_body is not None and not _is_taiwan_intraday_window():
            print("⚡ 今日首頁命中個人 HTML 快取（%s 檔持股；非盤中時段）" % len(positions), flush=True)
            return respond_page("今日", _cached_home_body, "portfolio")
        elif _cached_home_body is not None:
            print("↻ 盤中略過首頁 HTML 快取，重新抓取今日持股行情（%s 檔）" % len(positions), flush=True)

    full_started = time.monotonic()
    home_diag_request = "home-%x-%s" % (int(time.time() * 1000) & 0xfffffff, threading.get_ident() % 10000)
    _db_diag_set(operation="homepage", request_id=home_diag_request)
    # 手續費折扣與最低手續費要和持股頁讀同一份設定，否則兩頁總損益會差一截。
    fee_disc, min_fee = _positions_fee_settings(uid)
    _home_cp("FEES_READY")

    # 這三項只依賴 user_id，與首頁前段的共享資料、持股行情彼此獨立。
    # 提前啟動，讓「走勢／已實現損益／排名」在等待行情與共享資料時就一起跑，
    # 避免原本固定排在最後、額外再增加約 2～3 秒的尾端等待。
    # 首屏組合／相對大盤先算好再輸出 HTML；與走勢、已實現損益、排名及首頁資料並行，
    # 不再等首頁顯示後才由瀏覽器另外等待 10 秒以上的行情 API。
    aux_executor = ThreadPoolExecutor(max_workers=4)
    homepage_intraday_payload_future = None
    if _is_taiwan_intraday_window() or _taiwan_post_close():
        homepage_intraday_payload_future = aux_executor.submit(_build_home_intraday_payload, uid)
    def _load_home_trend_async():
        return portfolio_trend_series_cached(uid).get("1m") or []
    # V247：快照 DB 讀取也移入 worker，與首頁共享資料載入重疊執行。
    aux_trend_future = aux_executor.submit(_load_home_trend_async)
    aux_realized_future = aux_executor.submit(get_realized_trades, uid, 500)
    aux_rank_future = aux_executor.submit(get_fast_rank_summary, uid)

    # 六份共享資料快取 300 秒，避免頁面切換重複打 Supabase；大盤摘要命中時另行刷新。
    # 個股即時價格不走這個共享快取，而是使用帶日期／時段的行情快取並疊加官方報價。
    # 持股內容改變（加碼、減碼、成本調整或賣光）時必須立刻失效，
    # 避免首頁共享快取把變更前的持股相關資料留在首頁。
    position_signature = tuple(sorted(
        (str(p.get("code") or ""), str(p.get("shares") or ""), str(p.get("cost") or ""))
        for p in positions))
    shared_key = (uid, taiwan_today(), position_signature)
    shared_values = None
    shared_cache_hit = False
    shared_cache_stale = False
    with _HOMEPAGE_CACHE_LOCK:
        _shared_entry = _HOMEPAGE_SHARED_CACHE_BY_KEY.get(shared_key)
        if _shared_entry is None and _HOMEPAGE_SHARED_CACHE.get("key") == shared_key:
            _shared_entry = {"ts": _HOMEPAGE_SHARED_CACHE.get("ts", 0.0),
                             "value": _HOMEPAGE_SHARED_CACHE.get("value")}
        if _shared_entry is not None:
            _cache_age = time.monotonic() - _shared_entry.get("ts", 0.0)
            _cached_values = _shared_entry.get("value")
            if _cached_values is not None and _cache_age <= _HOMEPAGE_SHARED_STALE_MAX_AGE:
                shared_values = _cached_values
                shared_cache_hit = True
                shared_cache_stale = _cache_age >= _HOMEPAGE_SHARED_TTL
                if shared_cache_stale:
                    print("⚡ 首頁共享資料使用最後有效快照（背景刷新中，age=%.0fs）" % _cache_age, flush=True)
                    # 將刷新工作交給 after_request，避免在本頁 HTML 組裝前重新爭用 DB pool。
                    request.environ["stockbot_homepage_shared_refresh"] = (shared_key, uid, position_codes)
                else:
                    print("⚡ 首頁共享資料命中個人快取")

    _home_cp("AUX_FUTURES_STARTED")

    if shared_values is None:
        # 這六份共享資料彼此獨立；並行抓取可把等待時間從各次網路延遲總和
        # 降到最慢的一次。每個 loader 失敗只回空資料，不影響其他分析區塊。
        def safe_shared_loader(label, loader):
            loader_started = time.monotonic()
            _db_diag_set(operation="homepage/%s" % label, request_id=home_diag_request)
            try:
                value = loader() or {}
                print("⏱️ 今日共享資料：%s %.0fms" % (
                    label, (time.monotonic() - loader_started) * 1000))
                return value
            except Exception as exc:
                print("⚠️ 今日共享資料載入失敗 %s（%.0fms）：%s" % (
                    label, (time.monotonic() - loader_started) * 1000, exc))
                return {}

        # 重要：不要讓 6 份共享資料一次搶滿 DB pool。
        # 首頁前段另有 3 個 aux DB 工作；舊版 6+3 幾乎會把 10 條
        # connection 吃滿，最後進來的「今日事件」因此會在 getconn()
        # 排隊約 5～9 秒。診斷已證實今日事件 SQL 本身只有約 0.6 秒。
        # 改成 3 個共享 worker，且把今日事件放在第一批，讓它先完成；
        # 第二批再跑其餘共享資料。這不是單純降低並行度，而是避免
        # connection pool 爭用，把 8 秒的「等連線」直接消掉。
        def load_revenue_valuation_industry_bundle():
            bundle_started = time.monotonic()
            # 三項資料原本各自查 shared_data_snapshots；改成一個 ANY(%s) 查詢，
            # 並預熱單筆 loader 的記憶體快取，之後的既有函式不需再各自借 DB connection。
            _load_shared_data_snapshots_bulk(("monthly_revenue", "valuation", "stock_info_map"))
            value = (fetch_monthly_revenue(homepage=True), fetch_valuation(), get_industry_map())
            print("⏱️ 首頁營收／估值／產業快照 bundle %.0fms" % ((time.monotonic()-bundle_started)*1000), flush=True)
            return value

        shared_loaders = [
            ("法人", lambda: fetch_institutional_data(position_codes)),
            ("今日事件", lambda: _get_daily_home_context(uid, taiwan_today(), position_codes)),
            ("營收／估值／產業", load_revenue_valuation_industry_bundle),
            ("大盤", fetch_taiex_summary),
        ]
        # 由 6 個任務縮成 4 個；三份共享快照合併為單次 round-trip，減少 pool 抢線與 SQL 往返。
        with ThreadPoolExecutor(max_workers=4) as ex:
            _shared_parts = list(ex.map(
                lambda item: safe_shared_loader(item[0], item[1]), shared_loaders))
        _core_bundle = _shared_parts[2]
        if not isinstance(_core_bundle, (list, tuple)) or len(_core_bundle) != 3:
            _core_bundle = ({}, {}, {})
        shared_values = [_shared_parts[0], _shared_parts[1],
                         _core_bundle[0] or {}, _core_bundle[1] or {},
                         _core_bundle[2] or {}, _shared_parts[3]]
        with _HOMEPAGE_CACHE_LOCK:
            _shared_cache_now = time.monotonic()
            _HOMEPAGE_SHARED_CACHE_BY_KEY[shared_key] = {
                "ts": _shared_cache_now, "value": shared_values
            }
            if len(_HOMEPAGE_SHARED_CACHE_BY_KEY) > _HOMEPAGE_SHARED_CACHE_BY_KEY_MAX:
                _oldest_shared_keys = sorted(
                    _HOMEPAGE_SHARED_CACHE_BY_KEY.items(),
                    key=lambda item: item[1].get("ts", 0.0)
                )[:len(_HOMEPAGE_SHARED_CACHE_BY_KEY) - _HOMEPAGE_SHARED_CACHE_BY_KEY_MAX]
                for _old_key, _old_entry in _oldest_shared_keys:
                    _HOMEPAGE_SHARED_CACHE_BY_KEY.pop(_old_key, None)
            # Legacy slot retained for older background helpers; page hits use the keyed map above.
            _HOMEPAGE_SHARED_CACHE.update({
                "key": shared_key, "ts": _shared_cache_now, "value": shared_values
            })
    # 快取命中時先用最近一次大盤摘要完成渲染，再背景刷新；不讓指數來源等待卡住首頁。
    if shared_cache_hit:
        shared_values = list(shared_values)
        if not shared_cache_stale:
            _schedule_homepage_taiex_refresh(shared_key)

    # shared_loaders 的順序是「法人、今日事件、月營收、估值、產業、大盤」，
    # 但後續首頁變數維持原本的語意順序，避免其他渲染邏輯跟著改。
    inst, daily_context, revenue, valuation, ind_map, taiex = shared_values
    shared_done = time.monotonic()
    _home_cp("SHARED_DATA_DONE", ms=round((shared_done-full_started)*1000))
    if DB_DIAG_ENABLED:
        print(
            "🔎 首頁DB診斷：共享資料完成 %.0fms | req=%s | pool=%s/%s" %
            ((shared_done - full_started) * 1000, home_diag_request,
             len(getattr(connection_pool, "_used", {})), DB_POOL_MAX),
            flush=True,
        )

    # 日內首頁同時需要目前持股行情與當日操作日誌。兩者互不相依，並行讀取；
    # 若當天已全部賣出某標的，再補抓該代號行情，保留它在日初至減碼前的貢獻。
    with ThreadPoolExecutor(max_workers=2) as exposure_executor:
        price_future = exposure_executor.submit(_get_homepage_render_prices, uid, position_codes)
        journal_key = (uid, taiwan_today())
        with _HOMEPAGE_CACHE_LOCK:
            journal_cached = _HOMEPAGE_JOURNAL_CACHE.get(journal_key)
            journal_fresh = (journal_cached and
                             time.monotonic() - journal_cached[0] < _HOMEPAGE_JOURNAL_TTL)
        journal_future = None if journal_fresh else exposure_executor.submit(get_position_change_logs, uid, 5000)
        price_map = price_future.result()
        if journal_fresh:
            journal_logs = journal_cached[1]
            print("⚡ 首頁操作日誌命中短快取")
        else:
            journal_logs = journal_future.result()
            with _HOMEPAGE_CACHE_LOCK:
                _HOMEPAGE_JOURNAL_CACHE[journal_key] = (time.monotonic(), journal_logs)
    reduced_today_codes = {
        str(log.get("code") or "").strip() for log in journal_logs
        if (_position_change_date(log.get("trade_date")) == taiwan_today() and
            str(log.get("action") or "").strip() == "reduce" and
            int(log.get("shares_delta") or 0) < 0)
    }
    missing_reduced_quotes = sorted(code for code in reduced_today_codes
                                   if code and code not in price_map)
    if missing_reduced_quotes:
        price_map.update(_same_day_home_quote_map(uid, missing_reduced_quotes))
    price_done = time.monotonic()
    _home_cp("PRICE_JOURNAL_DONE", ms=round((price_done-shared_done)*1000), price_count=len(price_map), journal_count=len(journal_logs))
    total_value, total_cost = 0.0, 0.0
    for p in positions:
        pr = price_map.get(p["code"])
        if pr:
            total_value += pr["close"] * p["shares"]
        total_cost += p["cost"] * p["shares"]

    # 產業分類僅保留用於摘要計數，不再渲染產業集中度圖表。
    by_industry, holdings = {}, []
    for p in positions:
        pr = price_map.get(p["code"])
        if not pr:
            continue
        value = pr["close"] * p["shares"]
        weight = value / total_value * 100 if total_value else 0
        ind = ind_map.get(p["code"])
        if ind:
            label = industry_name(ind)
        elif is_active_etf(p["code"]):
            # 主動式ETF由經理人選股，不是追蹤指數的一籃子部位，
            # 風險特性接近集中持股，不能跟被動ETF一樣當成「已分散」
            label = "主動式ETF"
        elif is_etf(p["code"]):
            label = "ETF（一籃子）"   # 被動ETF本身已分散，跟「查不到產業」意義不同
        else:
            label = "未分類"
        by_industry[label] = by_industry.get(label, 0) + weight
        name = stock_display_name(p["code"], inst, pr["name"])
        holdings.append({
            "code": p["code"], "name": name, "weight": weight, "value": value,
            "cost": p["cost"], "shares": int(p.get("shares") or 0), "price": pr,
            "pl": (net_profit(p["code"], p["shares"], p["cost"], pr["close"],
                              p.get("lots"), fee_disc, min_fee)[1]
                   or (pr["close"] - p["cost"]) / p["cost"] * 100),
            "industry": label,
            "lots": p.get("lots"),
            "cum_yoy": revenue.get(p["code"], {}).get("cum_yoy_pct"),
            "pe": valuation.get(p["code"], {}).get("pe"),
        })

    _home_cp("HOLDINGS_CALC_DONE", holdings=len(holdings), total_value=round(total_value,2))

    # v184 hotfix：這些首頁效能計時／總損益變數在 UI 重構時被移掉，
    # 但後面的首頁渲染仍會使用；重新在組合計算完成後建立，避免 fragment 500。
    calc_done = time.monotonic()
    total_fee = 0.0
    for h in holdings:
        try:
            total_fee += float(net_profit(
                h["code"], h["shares"], h["cost"], h["price"]["close"],
                h.get("lots"), fee_disc, min_fee)[2] or 0.0)
        except Exception:
            pass
    pl_total = (((total_value - total_fee - total_cost) / total_cost * 100)
                if total_cost else 0.0)

    _home_cp("ANALYSIS_READY", holdings=len(holdings))

    # 走勢、已實現損益與首頁排名摘要已在前段提前並行；此處只等待結果。
    # 操作日誌已在行情階段讀取並供日初曝險與日報共用，避免同頁重複讀取資料庫。
    aux_started = time.monotonic()
    try:
        try:
            home_trend = aux_trend_future.result()
        except Exception as exc:
            # 組合走勢屬於首頁下半部的非必要視覺區塊；就算快照／畫圖失敗，
            # 也不能讓整個首頁 fragment 變成 HTTP 500。
            print(f"⚠️ 首頁組合走勢載入失敗（不阻塞首頁）: {type(exc).__name__}: {exc}", flush=True)
            home_trend = []
        realized_trades = aux_realized_future.result()
        page_rank_status = aux_rank_future.result()
        homepage_intraday_payload = None
        if homepage_intraday_payload_future is not None:
            try:
                homepage_intraday_payload = homepage_intraday_payload_future.result(timeout=18)
            except Exception as _home_payload_exc:
                print("⚠️ 首頁首屏績效預先計算失敗：%s" % type(_home_payload_exc).__name__, flush=True)
    finally:
        aux_executor.shutdown(wait=True)
    aux_done = time.monotonic()
    _home_cp("AUX_RESULTS_DONE", ms=round((aux_done-calc_done)*1000))
    trend_done = aux_done
    journal_dates = [_position_change_date(log.get("trade_date")) for log in journal_logs]
    today_date = taiwan_today()
    today_journal_logs = [
        log for log in journal_logs
        if _position_change_date(log.get("trade_date")) == today_date
    ]
    previous_journal_date = max(
        (d for d in journal_dates if d and d < today_date),
        default=None,
    )
    if today_journal_logs:
        # 今天有操作：照原本方式直接顯示今天的操作日報。
        journal_html = render_position_change_journal(
            uid, current_positions=positions, price_map=price_map, inst_data=inst,
            logs=today_journal_logs, trade_date=today_date, display_limit=20,
            realized_trades=realized_trades)
    else:
        # 今天沒有操作：首頁預設收合，只露出「今日無操作」。
        # 點開直接看到最近一次有操作的那天。
        history_html = ""
        if previous_journal_date:
            history_logs = [
                log for log in journal_logs
                if _position_change_date(log.get("trade_date")) == previous_journal_date
            ]
            history_inner = render_position_change_journal(
                uid, current_positions=positions, price_map=price_map, inst_data=inst,
                logs=history_logs, trade_date=previous_journal_date, display_limit=20,
                realized_trades=realized_trades)
            history_html = history_inner
        else:
            history_html = '<div class="home-journal-history-empty">目前沒有更早的操作紀錄。</div>'
        journal_html = (
            '<section class="position-journal position-journal-no-trade">'
            '<div class="position-journal-head">'
            '<div class="position-journal-title-actions"><h2>操作日報</h2></div>'
            '<small>今日無操作</small></div>'
            f'{history_html}'
            '</section>'
        )
    journal_open = " open" if today_journal_logs else ""
    journal_status = (f"<small>今天 {len(today_journal_logs)} 筆</small>" if today_journal_logs
                      else f"<small>今天沒買賣・上次 {previous_journal_date.month}/{previous_journal_date.day}</small>"
                      if previous_journal_date else "<small>今天沒買賣</small>")
    journal_html = (
        f'<details class="home-journal-disclosure" data-home-view="journal"{journal_open}>'
        f'<summary><span><b>操作日報</b>{journal_status}</span>'
        '<span class="journal-toggle"><span class="journal-expand-label">展開日報 ⌄</span>'
        '<span class="journal-collapse-label">收合日報 ⌃</span></span></summary>'
        f'{journal_html}</details>'
    )
    daily_pretrade_exposure = _build_daily_pretrade_exposure(
        holdings, price_map, journal_logs, inst)
    realized_by_code = _today_realized_by_code(realized_trades)

    daily_top_started = time.monotonic()
    try:
        daily_top = render_daily_home_top(uid, holdings, total_value, total_cost,
                                          price_map, pl_total, taiex=taiex,
                                          position_journal_html=journal_html,
                                          daily_context=daily_context,
                                          rank_status=page_rank_status,
                                          daily_pretrade_exposure=daily_pretrade_exposure,
                                          realized_by_code=realized_by_code,
                                          intraday_payload=homepage_intraday_payload,
                                          empty=not positions, trend_rows=home_trend)
    except Exception as exc:
        # 首頁上半部渲染失敗時，不要讓整頁回 500。
        # 整頁 500 的話畫面只會顯示「頁面暫時無法切換」，
        # 使用者看不到原因，我也只能靠猜——把例外訊息與位置直接顯示出來，
        # 下半部（持股、日誌、走勢）仍然照常呈現。
        import traceback
        tb = traceback.format_exc()
        print(f"❌ 首頁上半部渲染失敗: {exc}\n{tb}")
        last = [ln.strip() for ln in tb.strip().split("\n")
                if ln.strip().startswith("File ")]
        where = last[-1] if last else "位置不明"
        daily_top = (
            '<div class="msg">首頁上半部暫時無法產生，下方內容仍可使用。<br>'
            f'<span style="font-size:12px">{html.escape(type(exc).__name__)}: '
            f'{html.escape(str(exc))}<br>{html.escape(where)}</span></div>')
    daily_top_done = time.monotonic()
    _home_cp("DAILY_TOP_DONE", ms=round((daily_top_done-daily_top_started)*1000))
    print("⏱️ 今日完整頁：共享 %.0fms、持股行情／日誌 %.0fms、組合計算 %.0fms、走勢／損益／排名並行 %.0fms、首頁判讀 %.0fms、合計 %.0fms" % (
        (shared_done - full_started) * 1000,
        (price_done - shared_done) * 1000,
        (calc_done - price_done) * 1000,
        (aux_done - calc_done) * 1000,
        (daily_top_done - daily_top_started) * 1000,
        (daily_top_done - full_started) * 1000))
    _home_cp("ALLOCATION_SKIPPED")
    body = f"""
{daily_top}
<style>
/* TODAY V34: 保留首頁與日報原有排列，只調整底色、分組標頭色與進場動態。 */
.hv2{{background:linear-gradient(160deg,#F3F6FA 0%,#EDF2F7 55%,#F4F6F8 100%)!important;color:#172B43!important}}
.hv2>.daily-hero{{animation:home-hero-arrive .42s cubic-bezier(.22,.8,.26,1) both}}
.hv2 .daily-card,.hv2 .home-dashboard-card,.hv2 .home-contribution-section{{animation:home-card-arrive .42s cubic-bezier(.22,.8,.26,1) both}}
.hv2 .daily-card:nth-of-type(2),.hv2 .home-contribution-section{{animation-delay:.06s}}
.hv2 .daily-card:nth-of-type(3),.hv2 .home-dashboard-card{{animation-delay:.12s}}
#hv2 .hv2-journal-wrap .position-journal-category.add{{background:#FCE9E7!important;background-color:#FCE9E7!important;color:#B63732!important;border-color:#F1C9C5!important}}
#hv2 .hv2-journal-wrap .position-journal-category.add b,#hv2 .hv2-journal-wrap .position-journal-category.add small{{color:#B63732!important}}
#hv2 .hv2-journal-wrap .position-journal-category.reduce{{background:#E8F2EC!important;background-color:#E8F2EC!important;color:#287257!important;border-color:#CFE2D6!important}}
#hv2 .hv2-journal-wrap .position-journal-category.reduce b,#hv2 .hv2-journal-wrap .position-journal-category.reduce small{{color:#287257!important}}
#hv2 .hv2-journal-wrap .position-journal-category.delete{{background:#ECEFF2!important;background-color:#ECEFF2!important;color:#626C76!important;border-color:#D8DDE2!important}}
#hv2 .hv2-journal-wrap .position-journal-category.delete b,#hv2 .hv2-journal-wrap .position-journal-category.delete small{{color:#626C76!important}}
#hv2 .hv2-journal-wrap .position-journal-category.new{{background:#F8F4E8!important;background-color:#F8F4E8!important;color:#78663B!important;border-color:#E9E0C9!important}}
#hv2 .hv2-journal-wrap .position-journal-category.new b,#hv2 .hv2-journal-wrap .position-journal-category.new small{{color:#78663B!important}}
#hv2 .hv2-journal-wrap .position-journal-row.state-add,#hv2 .hv2-journal-wrap .position-journal-row.state-reduce,#hv2 .hv2-journal-wrap .position-journal-row.state-new,#hv2 .hv2-journal-wrap .position-journal-row.state-delete{{background:transparent!important;background-color:transparent!important}}
.hv2 .position-journal,.hv2 .position-journal-row{{animation:home-journal-arrive .42s cubic-bezier(.22,.8,.26,1) both}}
@keyframes home-journal-arrive{{from{{opacity:0;transform:translateY(10px)}}to{{opacity:1;transform:translateY(0)}}}}
@keyframes home-hero-arrive{{from{{opacity:.5;transform:translateY(-10px)}}to{{opacity:1;transform:translateY(0)}}}}
@keyframes home-card-arrive{{from{{opacity:0;transform:translateY(12px)}}to{{opacity:1;transform:translateY(0)}}}}
@media(max-width:640px){{
#hv2 .hv2-journal-wrap .position-journal-table-head{{display:grid!important;grid-template-columns:minmax(0,1.3fr) .55fr .7fr .76fr .62fr!important;gap:4px!important;padding:8px!important;font-size:9px!important}}
#hv2 .hv2-journal-wrap .position-journal-row{{grid-template-columns:minmax(0,1.3fr) .55fr .7fr .76fr .62fr!important;gap:4px!important;padding:10px 8px!important;align-items:center!important}}
#hv2 .hv2-journal-wrap .position-journal-name{{grid-column:1!important;grid-row:1!important}}
#hv2 .hv2-journal-wrap .position-journal-status{{grid-column:2!important;grid-row:1!important;text-align:center!important}}
#hv2 .hv2-journal-wrap .position-journal-cell:nth-of-type(3){{grid-column:3!important;grid-row:1!important}}
#hv2 .hv2-journal-wrap .position-journal-cell:nth-of-type(4){{grid-column:4!important;grid-row:1!important;text-align:center!important}}
#hv2 .hv2-journal-wrap .position-journal-cell:nth-of-type(5){{grid-column:5!important;grid-row:1!important;text-align:center!important;display:block!important}}
#hv2 .hv2-journal-wrap .position-journal-cell{{padding-top:0!important;border-top:0!important;font-size:9px!important;line-height:1.25!important}}
#hv2 .hv2-journal-wrap .position-journal-cell b{{font-size:10px!important}}
#hv2 .hv2-journal-wrap .position-journal-cell small{{font-size:8px!important}}
}}
@media(prefers-reduced-motion:reduce){{.hv2 .daily-hero,.hv2 .daily-card,.hv2 .home-dashboard-card,.hv2 .home-contribution-section,.hv2 .position-journal,.hv2 .position-journal-row{{animation:none!important;transition:none!important}}}}
</style>
"""
    if request.method == "GET" and wants_fragment():
        if _home_fragment_cache_key is not None:
            _web_fragment_cache_put("portfolio", _home_fragment_cache_key, body)
        if _home_fast_fragment_key is not None:
            _web_fragment_cache_put("portfolio-fast", _home_fast_fragment_key, body)
    return respond_page("今日", body, "portfolio")


@app.route("/web/api/taiex/intraday")
@web_login_required
def web_taiex_intraday(uid):
    """獨立更新大盤，避免等待個股批次時首頁大盤卡在「資料尚未更新」。"""
    now = taiwan_now()
    if not _is_taiwan_intraday_window(now):
        return _workbench_json_response({"ok": True, "market_open": False,
                                         "market": None,
                                         "note": "目前非一般盤中時段。"})
    # Respond from the same-day cache immediately; a missing/outdated value triggers a
    # single background refresh instead of holding the browser on a slow MIS request.
    data = fetch_taiex_intraday(stale_while_revalidate=True)
    try:
        pct_value = float(data.get("pct")) if data and data.get("pct") is not None else None
    except (TypeError, ValueError):
        pct_value = None
    market = ({"pct": pct_value, "source": data.get("source"),
               "updated_at": data.get("updated_at"), "stale": bool(data.get("stale")),
               "cache_age_seconds": data.get("cache_age_seconds")}
              if pct_value is not None else None)
    return _workbench_json_response({"ok": True, "market_open": True, "market": market,
                                     "fetched_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                                     "note": "大盤獨立更新"})


@app.route("/web/api/portfolio/intraday")
@web_login_required
def web_portfolio_intraday(uid):
    """首頁盤中局部行情；不回傳完整頁面、日報或非本人持股資料。"""
    payload = _build_home_intraday_payload(uid)
    payload["quote_freshness"] = quote_freshness(payload.get("quotes"), now=taiwan_now())
    return _workbench_json_response(payload)
