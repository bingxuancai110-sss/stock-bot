"""損益圖、買賣習慣、手續費與風險卡。"""
import html
import math
import os
import requests
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from db_core import get_db_connection, release_db_connection
from institutional_flows import fetch_institutional_data
from leaderboard_data import (
    PORTFOLIO_ONE_MONTH_DAYS, _portfolio_chain_rows, _portfolio_raw_rows, get_portfolio_snapshots,
    portfolio_return_curve,
)
from page_caches import (
    _PORTFOLIO_TREND_HTML_CACHE, _PORTFOLIO_TREND_HTML_CACHE_LOCK, _PORTFOLIO_TREND_SERIES_CACHE,
)
from page_shell import fmt_pct
from position_records import get_realized_trades
from price_history import _cached_mis_quotes
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import get_realtime_stocks_bulk, stock_display_name
from trade_fees import (
    DEFAULT_FEE_DISCOUNT, DEFAULT_MIN_FEE, TAX_RATE_ETF, TAX_RATE_STOCK, broker_fee, get_fee_settings,
    get_profile, is_etf,
)
from tw_calendar import _is_taiwan_intraday_window, taiwan_today


_POSITIONS_FEE_SETTINGS_CACHE = {}

_POSITIONS_FEE_SETTINGS_CACHE_LOCK = threading.RLock()

_PORTFOLIO_TREND_HTML_CACHE_TTL = max(30.0, float(os.environ.get("PORTFOLIO_TREND_HTML_CACHE_TTL_SECONDS", "180")))

_PORTFOLIO_TREND_HTML_CACHE_MAX = 64

# ── 問卷與門檻設定 ──
# 全部必填。
# 這些答案不是拿來裝飾的：組合分析的提醒要靠「交叉比對」才有價值——
# 例如自述資金年期 3–10 年、實際卻只抱幾週，這個矛盾只有兩題都答了才看得出來；
# 「曾在虧損時加碼」也要對照實際的分批進場紀錄才能點名。
# 少一題就少一組比對，所以不留可略過的選項。
PROFILE_FIELDS = [
    ("age_band", "你的年齡區間", True,
     ["未滿 30 歲", "30–39 歲", "40–49 歲", "50–59 歲", "60 歲以上"]),
    ("horizon", "這筆錢預計多久之後可能會用到？", True,
     ["1 年內", "1–3 年", "3–10 年", "10 年以上", "沒有特定用途"]),
    ("asset_share", "這筆投資佔你可動用資產的比重大約是？", True,
     ["不到四分之一", "約四分之一到一半", "約一半以上", "幾乎全部"]),
    ("income_type", "你的收入穩定度", True,
     ["固定薪資", "固定薪資 + 變動獎金", "接案或營業收入", "目前無固定收入"]),
    ("drawdown_experience", "過去實際經歷過最大的帳面虧損？當時做了什麼？", True,
     ["沒有經歷過明顯虧損", "虧損 10% 以內就減碼了", "撐過 20–30% 沒有動作",
      "撐過 30% 以上沒有動作", "曾經在虧損時加碼"]),
    ("check_frequency", "你多久會看一次帳戶？", True,
     ["一天多次", "每天一次", "每週", "每月或更少"]),
    ("holding_period", "你的持股平均會抱多久？", True,
     ["幾天", "幾週", "幾個月", "一年以上", "不一定"]),
    ("other_assets", "除了台股，你還有哪些部位？", True,
     ["美股", "ETF", "債券", "房地產", "定存或現金", "幾乎只有台股"]),
]

DEFAULT_LOSS_ALERT = 20

DEFAULT_POSITION_ALERT = 30

CONSERVATIVE_LOSS_ALERT = 15

CONSERVATIVE_POSITION_ALERT = 25


def save_profile(user_id, data):
    cols = ["age_band", "horizon", "asset_share", "income_type",
            "drawdown_experience", "loss_alert_pct", "position_alert_pct",
            "check_frequency", "holding_period", "other_assets",
            "fee_discount", "min_fee"]
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            INSERT INTO user_profile (user_id, {', '.join(cols)}, updated_at)
            VALUES (%s, {', '.join(['%s'] * len(cols))}, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                {', '.join(f'{c} = EXCLUDED.{c}' for c in cols)},
                updated_at = NOW()
        """, (str(user_id).strip(), *[data.get(c) for c in cols]))
        conn.commit()
        cursor.close()
        with _POSITIONS_FEE_SETTINGS_CACHE_LOCK:
            _POSITIONS_FEE_SETTINGS_CACHE.pop(str(user_id or "").strip(), None)
        return True
    except Exception as e:
        conn.rollback()
        print(f"❌ 儲存設定失敗: {e}")
        return False
    finally:
        release_db_connection(conn)


def update_profile(user_id, updates):
    """
    只更新傳入的欄位，其餘沿用現有設定。
    問卷（組合分析頁）跟門檻／手續費（設定頁）現在是兩個不同表單各自送出，
    不這樣做的話後送出的表單會把先送出那邊的值覆蓋成空白。
    """
    current = get_profile(user_id)
    merged = {**current, **updates}
    return save_profile(user_id, merged)


def net_profit(code, shares, avg_cost, price, lots=None,
               discount=DEFAULT_FEE_DISCOUNT, min_fee=DEFAULT_MIN_FEE,
               cost_includes_fee=True):
    """
    扣掉交易成本後的損益：假設現在依現價全部賣出。

    預設 cost_includes_fee=True，因為多數人是直接從券商庫存頁抄「成本價」，
    而券商的成本價已把買進手續費攤進去了（例如成交均價 11.36、成本價 11.38），
    再加一次買進費用會重複計算。若填的是純成交價，把這個參數設為 False。

    算法對齊券商：預估損益 = （市值 − 賣出手續費 − 證交稅） − 成本
    回傳 (淨損益金額, 淨報酬率%, 賣出成本合計)
    """
    if not price or shares <= 0:
        return None, None, 0.0

    buy_fee = 0.0
    if not cost_includes_fee:
        if lots:
            for l in lots:
                buy_fee += broker_fee(l["shares"] * l["cost"], discount, min_fee)
        else:
            buy_fee = broker_fee(shares * avg_cost, discount, min_fee)

    gross_value = shares * price
    sell_fee = broker_fee(gross_value, discount, min_fee)
    tax = gross_value * (TAX_RATE_ETF if is_etf(code) else TAX_RATE_STOCK)

    total_cost = shares * avg_cost + buy_fee
    profit = (gross_value - sell_fee - tax) - total_cost
    pct = (profit / total_cost * 100) if total_cost else None
    return profit, pct, buy_fee + sell_fee + tax


def _positions_fee_settings(user_id):
    """Cache per-user fee preferences so live quote polling does not query profiles every few seconds."""
    key = str(user_id or "").strip()
    now = time.monotonic()
    with _POSITIONS_FEE_SETTINGS_CACHE_LOCK:
        cached = _POSITIONS_FEE_SETTINGS_CACHE.get(key)
        if cached and now - cached[0] < 900:
            return cached[1]
    value = get_fee_settings(get_profile(key))
    with _POSITIONS_FEE_SETTINGS_CACHE_LOCK:
        _POSITIONS_FEE_SETTINGS_CACHE[key] = (now, value)
        if len(_POSITIONS_FEE_SETTINGS_CACHE) > 256:
            oldest = sorted(_POSITIONS_FEE_SETTINGS_CACHE.items(), key=lambda item: item[1][0])
            for old_key, _ in oldest[:len(_POSITIONS_FEE_SETTINGS_CACHE) - 192]:
                _POSITIONS_FEE_SETTINGS_CACHE.pop(old_key, None)
    return value


def get_thresholds(profile):
    """
    取得提醒門檻。使用者沒自訂時給預設值；
    若他表示「沒有經歷過明顯虧損」，預設改保守一點——
    沒真的痛過的人普遍高估自己的承受度。
    """
    never = profile.get("drawdown_experience") == "沒有經歷過明顯虧損"
    loss = profile.get("loss_alert_pct")
    pos = profile.get("position_alert_pct")
    conservative = never and loss is None and pos is None
    return {
        "loss": loss or (CONSERVATIVE_LOSS_ALERT if never else DEFAULT_LOSS_ALERT),
        "position": pos or (CONSERVATIVE_POSITION_ALERT if never else DEFAULT_POSITION_ALERT),
        "conservative": conservative,
    }


def is_profile_complete(profile):
    """問卷全部答完才算完成。任何一題沒答，交叉比對就少一組。"""
    return bool(profile) and all(profile.get(k) for k, _l, _r, _o in PROFILE_FIELDS)


def radio_group(profile, key, label, required, options):
    opts = "".join(
        f'<label class="opt"><input type="radio" name="{key}" value="{o}"'
        f'{" checked" if profile.get(key) == o else ""}'
        f'{" required" if required else ""}> {o}</label>'
        for o in options
    )
    req = '<span class="req">必填</span>' if required else '<span class="opt-tag">可略過</span>'
    return f'<div class="q"><div class="q-title">{label} {req}</div>{opts}</div>'


def render_risk_card(profile, msg=None):
    """
    風險輪廓卡片，嵌在組合分析頁最上方而非獨立頁面——
    填了答案要馬上看到下面的提醒跟著變，兩者在同一頁使用者才看得出關聯。
    全部題目都必填；填完後收成摘要＋可展開編輯。
    """
    complete = is_profile_complete(profile)
    msg_html = f'<div class="msg">{msg}</div>' if msg else ""
    form_html = "".join(radio_group(profile, k, l, r, o) for k, l, r, o in PROFILE_FIELDS)

    if complete:
        pf_items = [
            ("年齡", profile.get("age_band")),
            ("資金年期", profile.get("horizon")),
            ("資產比重", profile.get("asset_share")),
            ("收入型態", profile.get("income_type")),
            ("回檔經驗", profile.get("drawdown_experience")),
            ("看盤頻率", profile.get("check_frequency")),
            ("平均持有", profile.get("holding_period")),
            ("其他部位", profile.get("other_assets")),
        ]
        summary_html = "".join(
            f'<div class="pf"><span class="pf-k">{k}</span>'
            f'<span class="pf-v">{v}</span></div>'
            for k, v in pf_items)
        return f"""
<div class="section-head"><h2>你的風險輪廓</h2>
  <span class="section-note">上方提醒依此判讀</span></div>
{msg_html}
<div class="profile-grid">{summary_html}</div>
<details class="disclosure">
  <summary>編輯風險輪廓</summary>
  <form method="post" action="/web/portfolio" style="margin-top:10px">
    {form_html}
    <button type="submit">儲存</button>
  </form>
</details>"""

    # 未填完：說明為什麼要問，以及不填會少掉什麼
    return f"""
<div class="section-head"><h2>先完成風險輪廓</h2>
  <span class="section-note">{len(PROFILE_FIELDS)} 題，全部必填</span></div>
{msg_html}
<div class="hint">
  <b>為什麼要問這些</b><br>
  這些答案不會改變數據本身，而是決定「什麼該提醒你」。<br><br>
  同樣 60% 集中在半導體：資金一年內要用、且這是全部身家的人，
  會看到強烈警示；十年不動用的人看到的是不同的說明。<br><br>
  更重要的是<b>交叉比對</b>——自述資金 3–10 年不動用、實際卻只抱幾週，
  這種矛盾只有兩題都答了才看得出來；「曾在虧損時加碼」也要對照
  你實際的分批進場紀錄，才能指出你現在是不是又在做同一件事。<br><br>
  少一題就少一組比對，所以沒有可略過的選項。
</div>
<form method="post" action="/web/portfolio">
  {form_html}
  <button type="submit" style="margin-top:14px">儲存並開始分析</button>
</form>"""

# ============================================================
# 已實現損益
# ============================================================
def render_stock_sparkline(price, cost, shares, lots=None):
    """
    單檔的損益走勢。用 get_realtime_stock 已經回傳的近 60 日收盤序列來畫——
    那份資料本來就是為了算相關係數而抓的，等於免費多得到一張圖，
    而且今天就有 60 天可看，不必等每日快照累積一兩週。

    畫的是「這筆持股的損益金額」而不是股價，因為你關心的是賺賠多少錢，
    不是這檔漲到幾元。

    圖上標三樣券商 App 看不到的東西：
      ・買進點——你買在相對高點還是低點，這是這張圖獨有的價值
      ・起訖日期——沒有時間軸的話，看不出低點是上週還是上個月
      ・最大回檔——從波段高點到低點的落差，那是你實際承受過的帳面痛感
    """
    closes = (price or {}).get("closes") or []
    dates = (price or {}).get("close_dates") or []
    if len(closes) < 5 or not cost or not shares:
        return '<div class="sub">走勢資料不足</div>'

    # 從最早的買進日開始畫。買進之前的「損益」是虛構的——
    # 那段期間你根本沒持有，畫出來只會讓人誤判自己抱了多久、
    # 也會把買進前的波動算進最大回檔。
    first_buy = None
    if lots:
        buy_dates = [l["bought_on"] for l in lots if l.get("bought_on")]
        first_buy = min(buy_dates) if buy_dates else None
    if first_buy and dates:
        start = next((i for i, d in enumerate(dates) if d >= first_buy), None)
        # 留幾根買進前的 K 棒當作視覺參考，但不要多到喧賓奪主
        if start is not None and len(dates) - start >= 5:
            start = max(0, start - 3)
            closes, dates = closes[start:], dates[start:]

    pls = [(c - cost) * shares for c in closes]
    lo, hi = min(pls), max(pls)
    if hi - lo < 1:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.12
    lo, hi = lo - pad, hi + pad

    W, H = 600, 96
    n = len(pls)
    x = lambda i: (i / (n - 1)) * W
    y = lambda v: (1 - (v - lo) / (hi - lo)) * H
    path = "M " + " L ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(pls))

    # 損益 0 的位置：在範圍內才畫，否則那條線會貼在邊緣造成誤解
    zero = (f'<line x1="0" y1="{y(0):.1f}" x2="{W}" y2="{y(0):.1f}" '
            f'stroke="var(--rule)" stroke-width="1" stroke-dasharray="3,3"/>'
            if lo <= 0 <= hi else "")
    color = "var(--up)" if pls[-1] >= 0 else "var(--down)"

    # ── 買進點 ──
    # 把買進日對應到序列位置。買進日可能落在區間之前（早就買了），
    # 那就不標——硬標在最左邊會讓人以為那天才買。
    marks, mark_notes = [], []
    if dates and lots:
        for l in lots:
            bd = l.get("bought_on")
            if not bd or bd < dates[0] or bd > dates[-1]:
                continue
            # 找最接近的交易日（買進日可能是非交易日或資料缺該日）
            idx = min(range(len(dates)), key=lambda i: abs((dates[i] - bd).days))
            marks.append(f'<circle cx="{x(idx):.1f}" cy="{y(pls[idx]):.1f}" '
                         f'r="3.5" fill="var(--paper)" stroke="var(--brass)" '
                         f'stroke-width="2"/>')
            mark_notes.append((bd, int(l["shares"]), float(l["cost"])))

    # ── 最大回檔 ──
    # 從歷史高點往後找最低，取最大落差。這是實際承受過的帳面痛感，
    # 比單純的「區間」更有意義——區間的高低點可能根本不同時序。
    peak, max_dd, dd_from, dd_to = pls[0], 0.0, 0, 0
    peak_i = 0
    for i, v in enumerate(pls):
        if v > peak:
            peak, peak_i = v, i
        elif peak - v > max_dd:
            max_dd, dd_from, dd_to = peak - v, peak_i, i

    dd_html = ""
    if max_dd > 0:
        dd_html = (f'<rect x="{x(dd_from):.1f}" y="0" '
                   f'width="{max(1, x(dd_to) - x(dd_from)):.1f}" height="{H}" '
                   f'fill="var(--brass)" opacity="0.07"/>')

    # 一年的圖頭尾會是同一個月日，跨年時要寫出年份。
    day_text = "%Y/%m/%d" if dates and dates[0].year != dates[-1].year else "%m/%d"
    d0 = dates[0].strftime(day_text) if dates else ""
    d1 = dates[-1].strftime(day_text) if dates else ""
    # 買進紀錄排成表格，不要用「　」串成一長串。
    # 串在一起時換行會斷在奇怪的位置（例如「@1,709.00 08/17」黏在一起），
    # 分批買了六七次就完全看不出斷點。
    if mark_notes:
        rows = []
        for bd, sh, cost in sorted(mark_notes):
            rows.append(f'<div class="lotmark">'
                        f'<span class="lotmark-date">{bd.strftime("%m/%d")}</span>'
                        f'<span class="lotmark-sh">{sh:,} 股</span>'
                        f'<span class="lotmark-px">@{cost:,.2f}</span></div>')
        marks_line = f'<div class="lotmarks">{"".join(rows)}</div>'
    elif lots:
        marks_line = '<div class="sub">買進日不在此區間內</div>'
    else:
        marks_line = ""

    return f"""
<svg viewBox="0 0 {W} {H}" width="100%" height="{H}" preserveAspectRatio="none"
     style="display:block;margin-top:8px">
  {dd_html}
  {zero}
  <path d="{path}" fill="none" stroke="{color}" stroke-width="1.8"/>
  {''.join(marks)}
</svg>
<div class="sub" style="display:flex;justify-content:space-between;margin-top:5px">
  <span>{d0} – {d1}（{n} 個交易日）</span>
  <span>最大回檔 <span class="num">-{max_dd:,.0f}</span></span>
</div>
{marks_line}"""


def render_trade_habits(h):
    """把操作習慣統計畫成 HTML。只描述已經發生的事，不給任何建議或評分。"""
    if not h or h.get("n", 0) == 0:
        return ('<div class="sub">還沒有已實現損益紀錄。'
                '賣出並填入賣價後就會開始累積。</div>')

    parts = []

    # 持有天數
    hd = h["hold"]
    if hd["win_avg"] is not None or hd["lose_avg"] is not None:
        w = f'{hd["win_avg"]:.0f} 天' if hd["win_avg"] is not None else "—"
        l = f'{hd["lose_avg"]:.0f} 天' if hd["lose_avg"] is not None else "—"
        note = ""
        if hd["win_avg"] is not None and hd["lose_avg"] is not None:
            if hd["lose_avg"] > hd["win_avg"] * 1.5:
                note = ("　賠錢的抱得比賺錢的久很多——"
                        "這是常見的型態，值得想想是不是捨不得認賠。")
            elif hd["win_avg"] > hd["lose_avg"] * 1.5:
                note = "　賺錢的抱得比賠錢的久。"
        parts.append(f"""
<div class="row">
  <div><span class="name">持有天數</span></div>
  <div class="price"></div>
  <div class="meta">
    <span><em>賺錢</em> <span class="num up">{w}</span>（{hd["win_n"]} 筆）</span>
    <span><em>賠錢</em> <span class="num down">{l}</span>（{hd["lose_n"]} 筆）</span>
  </div>
  <div class="meta"><span class="sub">{note}</span></div>
</div>""")

    # 賣出理由
    if h["reasons"]:
        items = "".join(
            f'<span><em>{r}</em> {b["n"]} 筆'
            + (f'　平均 <span class="num {"up" if b["avg_pct"] >= 0 else "down"}">'
               f'{b["avg_pct"]:+.1f}%</span>' if b["avg_pct"] is not None else "")
            + (f'　勝率 {b["win_rate"]:.0f}%' if b["win_rate"] is not None else "")
            + "</span>"
            for r, b in h["reasons"])
        parts.append(f"""
<div class="row">
  <div><span class="name">賣出理由</span></div>
  <div class="price"></div>
  <div class="meta">{items}</div>
  <div class="meta"><span class="sub">
    賣出時可選填。累積之後就看得出哪一種理由的賣出事後看是對的。</span></div>
</div>""")

    # 加碼行為
    ad = h["adds"]
    if ad["up"] or ad["down"]:
        extra = ""
        if ad.get("closed_n"):
            pl = ad["closed_pl"]
            cls = "up" if pl >= 0 else "down"
            extra = (f'<span><em>攤平過並已賣出</em> {ad["closed_n"]} 筆　'
                     f'合計 <span class="num {cls}">{pl:+,.0f}</span></span>')
        parts.append(f"""
<div class="row">
  <div><span class="name">加碼方式</span></div>
  <div class="price"></div>
  <div class="meta">
    <span><em>往上加碼</em> {ad["up"]} 次</span>
    <span><em>往下攤平</em> {ad["down"]} 次</span>
    {extra}
  </div>
  <div class="meta"><span class="sub">
    比較同一檔前後兩次加碼的成交價，後買較便宜即計為往下攤平。
    攤平本身沒有好壞，只是把實際做法列出來。</span></div>
</div>""")

    # 產業分布
    if h["industries"]:
        items = "".join(
            f'<span><em>{nm}</em> {b["n"]} 筆　'
            f'<span class="num {"up" if b["pl"] >= 0 else "down"}">{b["pl"]:+,.0f}</span></span>'
            for nm, b in h["industries"])
        parts.append(f"""
<div class="row">
  <div><span class="name">最常交易的產業</span></div>
  <div class="price"></div>
  <div class="meta">{items}</div>
</div>""")

    return f'<div class="rows">{"".join(parts)}</div>'


def render_trade_habits_after(h):
    """
    賣出後的走勢，依賣出理由分組。

    為什麼要分組：整體「賣完還漲 14 筆」說明不了什麼——
    停利之後還漲代表賣太早，停損之後繼續跌反而代表賣對了，
    兩者混在一起看不出任何可以改進的地方。

    為什麼要扣大盤：那段期間大盤若本來就在漲，不賣它也會跟著漲。
    判斷賣得對不對要看「相對大盤」，不是絕對漲跌。

    每組只列前 5 檔（依相對大盤絕對值排序），其餘收合——
    交易累積上千筆時整頁會捲不完，而中間接近 0 的那些看了也不會改變判斷。
    """
    af = h.get("after")
    if not af or not af.get("n"):
        return ('<div class="sub" style="margin-top:8px">'
                "沒有可比較的已賣出紀錄（需要有賣出價才能算）。</div>")

    groups = af.get("by_reason") or []
    has_market = af.get("has_market")

    # 結論句：只在停利與停損都有樣本時才下判斷，
    # 樣本太少就不要講得像結論——那會誤導。
    verdict = ""
    g_by = {g["reason"]: g for g in groups}
    tp, sl = g_by.get("停利"), g_by.get("停損")
    if (has_market and tp and sl and tp["n"] >= 3 and sl["n"] >= 3
            and tp.get("avg_excess") is not None
            and sl.get("avg_excess") is not None):
        lines = []
        if tp["avg_excess"] > 3:
            lines.append(f"停利後平均還漲 {tp['avg_excess']:+.1f}%（相對大盤），"
                         "可能賣得太早")
        if sl["avg_excess"] < -3:
            lines.append(f"停損後平均再跌 {sl['avg_excess']:+.1f}%（相對大盤），"
                         "這幾筆停損是對的")
        if lines:
            verdict = (f'<div class="after-verdict">'
                       f'<b>{"；".join(lines)}。</b></div>')

    blocks = []
    for g in groups:
        exc = g.get("avg_excess")
        exc_html = (f'<span class="after-g-main {"up" if exc >= 0 else "down"}">'
                    f'{exc:+.1f}%</span><small>相對大盤</small>'
                    if exc is not None else
                    '<span class="after-g-main">—</span><small>缺大盤基準</small>')
        sub = f"賣後 {g['avg_chg']:+.1f}%"
        if g.get("avg_market") is not None:
            sub += f"　同期大盤 {g['avg_market']:+.1f}%"

        items = g["items"]
        def row(r):
            e = r.get("excess")
            e_html = (f'<span class="after-i-exc {"up" if e >= 0 else "down"}">'
                      f'{e:+.1f}%</span>' if e is not None else
                      '<span class="after-i-exc">—</span>')
            sold = (r["sold_on"].strftime("%m/%d")
                    if hasattr(r.get("sold_on"), "strftime") else "—")
            # 同一檔分多次賣出時標明次數，否則會誤以為只賣過一次
            lots = int(r.get("lots") or 1)
            when = f"{sold} 賣" + (f"·{lots}次" if lots > 1 else "")
            return (f'<div class="after-item">'
                    f'<span class="after-i-name">{html.escape(str(r["name"]))}'
                    f'<small>{html.escape(str(r["code"]))}</small></span>'
                    f'<span class="after-i-date">{when}</span>'
                    f'<span class="after-i-chg '
                    f'{"up" if r["chg"] >= 0 else "down"}">{r["chg"]:+.1f}%</span>'
                    f'{e_html}</div>')

        shown = "".join(row(r) for r in items[:5])
        rest = ""
        if len(items) > 5:
            rest = (f'<details class="after-more"><summary>還有 '
                    f'{len(items) - 5} 檔</summary>'
                    f'{"".join(row(r) for r in items[5:])}</details>')

        blocks.append(
            f'<div class="after-group">'
            f'<div class="after-g-head">'
            f'<span class="after-g-title">{html.escape(g["reason"])}'
            f'<small>{g["n"]} 筆</small></span>'
            f'<span class="after-g-val">{exc_html}</span></div>'
            f'<div class="after-g-sub">{sub}</div>'
            f'{shown}{rest}</div>')

    note = ("以目前價格與當初賣價比較，並扣掉同期大盤。"
            "停利後仍上漲代表可能賣早了；停損後繼續下跌代表那次停損是對的。"
            if has_market else
            "以目前價格與當初賣價比較。大盤基準暫時取不到，"
            "只能看絕對漲跌，無法判斷是不是大盤帶動的。")

    return f"""
<div class="after-wrap">
  {verdict}
  <div class="after-cols"><span>賣後</span><span>相對大盤</span></div>
  {''.join(blocks)}
  <div class="sub" style="margin-top:10px;line-height:1.6">{note}</div>
</div>"""

_COST_CACHE = {}

_COST_LOCK = threading.Lock()

_OUTSTANDING = {"at": 0.0, "shares": {}}

_OUTSTANDING_LOCK = threading.Lock()


def _outstanding_shares(code):
    """總股數（集保股權分散表合計，上市、上櫃、ETF 都有）；一週更新一次，存一份共享快照。"""
    import chip_data
    with _OUTSTANDING_LOCK:
        if not _OUTSTANDING["shares"] or time.time() - _OUTSTANDING["at"] > 86400:
            key = "tdcc_outstanding"
            saved = _load_shared_data_snapshot(key, 60 * 86400) or {}
            shares, day = saved.get("payload") or {}, str(saved.get("data_date") or "")[:10]
            if day < (taiwan_today() - timedelta(days=8)).isoformat():
                try:
                    fresh_day, fresh = chip_data.fetch_outstanding(requests)
                    if fresh:
                        shares = fresh
                        _save_shared_data_snapshot(key, fresh, data_date=datetime.strptime(fresh_day, "%Y%m%d").date())
                except Exception as exc:
                    print(f"⚠️ 集保總股數抓取失敗：{type(exc).__name__}", flush=True)
            if shares:
                _OUTSTANDING.update(at=time.time(), shares=shares)
        return _OUTSTANDING["shares"].get(code)


def _cost_card(code, max_age=None):
    """(內容, 支撐壓力, 股名)；算一次大家共用。抓不到行情時支撐壓力給 False，和「日線太短」的 None 分開。"""
    import cost_basis
    with _COST_LOCK:
        hit = _COST_CACHE.get(code)
    if hit and time.time() - hit[0] < (max_age or (60 if _is_taiwan_intraday_window() else 600)):
        return hit[1]
    # 往回十年：換手慢的股票（台積電一年只換手兩三成）只看一年，會漏掉大部分股東。
    with ThreadPoolExecutor(max_workers=1) as pool:
        waiting = pool.submit(_outstanding_shares, code)
        quote = (get_realtime_stocks_bulk([code], rng="10y", skip_mis=True, cache_result=False,
                                          quote_overrides=_cached_mis_quotes([code])) or {}).get(code)
        shares = waiting.result()
    if not quote:
        return '<div class="sub">暫時查不到這檔的行情，請稍後再試。</div>', False, code
    data = cost_basis.compute(quote, shares, cost_basis.day_trade_ratios(code))
    name = stock_display_name(code, fetch_institutional_data(wait=False) or {}, quote.get("name"))
    card = (cost_basis.render(code, name, data), data["pressure"] if data else False, name)
    if data:
        with _COST_LOCK:
            if len(_COST_CACHE) >= 60:
                _COST_CACHE.pop(next(iter(_COST_CACHE)))
            _COST_CACHE[code] = (time.time(), card)
    return card


def render_realized_summary(user_id, inst_data, summary_label="已實現損益",
                            trades=None):
    """
    已實現損益摘要＋最近交易明細。沒有任何賣出紀錄時回傳空字串，
    組合分析頁就不會多出一個空蕩蕩的區塊。
    """
    trades = (list(trades) if trades is not None
              else get_realized_trades(user_id, limit=100))
    if not trades:
        return ""

    priced = [t for t in trades if t["realized_pl"] is not None]
    total_pl = sum(t["realized_pl"] for t in priced)
    wins = len([t for t in priced if t["realized_pl"] > 0])
    win_rate = (wins / len(priced) * 100) if priced else None
    hold_days = [(t["sold_on"] - t["bought_on"]).days
                 for t in trades if t["bought_on"] and t["sold_on"]]
    avg_hold = (sum(hold_days) / len(hold_days)) if hold_days else None

    def trade_row(t):
        name = stock_display_name(t["code"], inst_data)
        pl_cls = "" if t["realized_pl"] is None else (
            "up" if t["realized_pl"] >= 0 else "down")
        pl_txt = (f'<span class="num {pl_cls}">{t["realized_pl"]:+,.0f}</span>'
                  if t["realized_pl"] is not None else '<span class="flat">—</span>')
        costs = (t.get("fee") or 0) + (t.get("tax") or 0)
        return f"""
<div class="row">
  <div><span class="name">{name}</span><span class="code">{t['code']}</span></div>
  <div class="price">{fmt_pct(t['realized_pct'])}</div>
  <div class="meta">
    <span><em>股數</em> <span class="num">{t['shares']:,}</span></span>
    <span><em>成本</em> <span class="num">{t['buy_cost']:,.2f}</span></span>
    <span><em>賣價</em> <span class="num">{t['sell_price']:,.2f}</span></span>
    <span><em>損益</em> {pl_txt}</span>
    <span><em>費用稅</em> <span class="num">{costs:,.0f}</span></span>
    <span><em>賣出日</em> {t['sold_on'].strftime('%Y/%m/%d') if t['sold_on'] else '—'}</span>
  </div>
</div>"""

    return f"""
<details class="realized-collapse">
  <summary><span>{html.escape(summary_label)}</span><small>共 {len(trades)} 筆交易・點開查看</small></summary>
  <div class="realized-body">
    <div class="totals">
      <div><div class="total-label">累計已實現損益</div>
           <div class="total-value num {'up' if total_pl >= 0 else 'down'}">{total_pl:+,.0f}</div>
           <div class="total-sub" style="color:var(--ink-faint)">已扣交易成本</div></div>
      <div><div class="total-label">勝率</div>
           <div class="total-value num">{f"{win_rate:.0f}%" if win_rate is not None else '—'}</div>
           <div class="total-sub" style="color:var(--ink-faint)">{len(priced)} 筆有損益資料</div></div>
      <div><div class="total-label">平均持有天數</div>
           <div class="total-value num">{f"{avg_hold:.0f} 天" if avg_hold is not None else '—'}</div></div>
    </div>
    <div class="rows">{''.join(trade_row(t) for t in trades[:10])}</div>
    {f'<div class="section-note" style="margin-top:8px">僅顯示最近 10 筆</div>' if len(trades) > 10 else ''}
  </div>
</details>
"""

# ============================================================
# 組合走勢：每日快照 vs 大盤
# ============================================================
def render_portfolio_allocation_chart(holdings):
    '個股組合熱力地圖：面積＝持股權重、顏色＝今日漲跌。'
    valid=[]
    for holding in holdings or []:
        try: value=float(holding.get("value"))
        except (TypeError,ValueError): continue
        if value<=0 or not math.isfinite(value): continue
        try:
            pct=float((holding.get("price") or {}).get("pct"))
            if not math.isfinite(pct): pct=None
        except (TypeError,ValueError): pct=None
        valid.append((holding,value,pct))
    if not valid:
        return '<section class="portfolio-chart-card" id="portfolio-allocation"><div class="section-head"><h2>組合配置</h2><span class="section-note">面積＝權重・顏色＝今日漲跌</span></div><div class="empty">目前沒有足夠的有效價格資料，暫時無法繪製配置圖。</div></section>'
    valid.sort(key=lambda x:x[1],reverse=True)
    total=sum(v for _,v,_ in valid)
    items=valid[:8]
    if len(valid)>8:
        items.append(({"name":"其他持股","code":"__other__"},sum(v for _,v,_ in valid[8:]),None))
    entries=[{"idx":i,"item":item,"value":value,"pct":pct,"area":(value/total)*10000} for i,(item,value,pct) in enumerate(items)]
    rects=[]
    def worst(row,side):
        if not row or side<=0:return float("inf")
        a=[z["area"] for z in row]; total_a=sum(a)
        return max((side*side*max(a))/(total_a*total_a),(total_a*total_a)/(side*side*min(a)))
    def layout_row(row,x,y,w,h):
        area=sum(z["area"] for z in row)
        if w>=h:
            rh=area/w if w else 0;cur=x
            for z in row:
                rw=z["area"]/rh if rh else 0
                rects.append((z["idx"],z["item"],z["value"],z["pct"],cur,y,rw,rh));cur+=rw
            return x,y+rh,w,max(0,h-rh)
        rw=area/h if h else 0;cur=y
        for z in row:
            rh=z["area"]/rw if rw else 0
            rects.append((z["idx"],z["item"],z["value"],z["pct"],x,cur,rw,rh));cur+=rh
        return x+rw,y,max(0,w-rw),h
    def squarify(pool,x,y,w,h):
        if not pool or w<=0 or h<=0:return
        side=min(w,h);row=[];rest=list(pool)
        while rest:
            c=rest[0]
            if not row or worst(row+[c],side)<=worst(row,side):
                row.append(c);rest.pop(0)
            else:
                x,y,w,h=layout_row(row,x,y,w,h);side=min(w,h);row=[]
        if row:layout_row(row,x,y,w,h)
    squarify(entries,0,0,100,100)
    rects.sort(key=lambda z:z[0])
    def tile_color(pct,is_other=False):
        if is_other or pct is None:return "#AEB7BD"
        strength=min(1.0,abs(pct)/8.0)
        if pct>0:return "#D84A45" if strength<.35 else "#C92F2F" if strength<.7 else "#B82024"
        if pct<0:return "#73BE83" if strength<.35 else "#52A968" if strength<.7 else "#359455"
        return "#AEB7BD"
    svg=[]
    for i,item,value,pct,x,y,w,h in rects:
        weight=value/total*100 if total else 0
        code=str(item.get("code") or "")
        name=str(item.get("name") or code or "其他持股")
        label=(name+" "+code).strip()
        is_other=code=="__other__";fill=tile_color(pct,is_other)
        pct_text=f"{pct:+.2f}%" if pct is not None else "—"
        show_name=w>=15 and h>=10;show_weight=w>=20 and h>=16;show_change=w>=24 and h>=24
        safe_name=html.escape(name if len(name)<=8 else name[:7]+"…")
        text_parts=[]
        if show_name:text_parts.append(f'<text x="{x+2:.2f}" y="{y+6.5:.2f}" class="allocation-tile-name">{safe_name}</text>')
        if show_weight:text_parts.append(f'<text x="{x+2:.2f}" y="{y+13:.2f}" class="allocation-tile-weight">{weight:.1f}%</text>')
        if show_change:text_parts.append(f'<text x="{x+2:.2f}" y="{y+19.8:.2f}" class="allocation-tile-change">{html.escape(pct_text)}</text>')
        svg.append(f'<g class="allocation-tile" data-alloc-index="{i}" tabindex="0" role="button" aria-label="{html.escape(label)}，權重 {weight:.1f}%，今日 {html.escape(pct_text)}"><rect x="{x+.45:.2f}" y="{y+.45:.2f}" width="{max(0,w-.9):.2f}" height="{max(0,h-.9):.2f}" rx="2" fill="{fill}"/>{"".join(text_parts)}</g>')
    css='''<style>
.portfolio-chart-card{background:#fff;border:1px solid #dce6ee;border-radius:22px;padding:18px 14px;margin:16px 0;box-shadow:0 8px 24px rgba(39,76,119,.06)}
.portfolio-chart-card .section-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:5px}
.portfolio-chart-card h2{margin:0;font-size:24px;color:#162b42}
.portfolio-chart-note{margin:7px 0 13px;color:#64788d;font-size:12px;line-height:1.6}
.portfolio-allocation-visual{background:#f3f6f7;border:1px solid #dbe2e5;border-radius:20px;padding:6px;overflow:hidden}
.portfolio-allocation-svg{width:100%;height:auto;aspect-ratio:1.12;display:block}
.allocation-tile{cursor:pointer;outline:none}
.allocation-tile rect{stroke:#fff;stroke-width:1.45;transition:opacity .12s,filter .12s,stroke-width .12s}
.allocation-tile:hover rect,.allocation-tile.active rect,.allocation-tile:focus rect{filter:brightness(1.03);stroke:#F0C36A;stroke-width:2.2}
.allocation-tile.dim{opacity:.22}
.allocation-tile-name{font-size:5px;font-weight:900;fill:#fff;pointer-events:none;paint-order:stroke;stroke:rgba(0,0,0,.16);stroke-width:.65}
.allocation-tile-weight{font-size:4px;font-weight:850;fill:#fff;pointer-events:none}
.allocation-tile-change{font-size:3.8px;font-weight:850;fill:#fff;pointer-events:none}
.portfolio-allocation-hover{margin-top:9px;padding:9px 11px;border:1px solid #e0e7ec;border-radius:11px;background:#f8fafb;color:#536b80;font-size:11px;display:flex;justify-content:space-between;gap:10px}
.portfolio-allocation-hover b{color:#9B6D24;font-size:13px}
.portfolio-chart-footnote{margin-top:8px;color:#8292a1;font-size:12px;line-height:1.5}
@media(max-width:700px){.portfolio-chart-card{padding:15px 10px;border-radius:18px}.portfolio-chart-card h2{font-size:22px}.portfolio-allocation-visual{padding:5px;border-radius:16px}.portfolio-allocation-svg{aspect-ratio:1.05}}
</style>'''
    js='''<script>
(function(){
  var root=document.getElementById('portfolio-allocation');
  if(!root||root.dataset.bound==='1')return;
  root.dataset.bound='1';
  var tiles=[].slice.call(root.querySelectorAll('.allocation-tile'));
  var hn=root.querySelector('#allocation-hover-name'),hv=root.querySelector('#allocation-hover-value');
  function clear(){tiles.forEach(function(x){x.classList.remove('active','dim')});if(hn)hn.textContent='全部持股';if(hv)hv.textContent='點擊個股查看'}
  function focus(i){
    tiles.forEach(function(x,n){x.classList.toggle('active',n===i);x.classList.toggle('dim',n!==i)});
    var el=tiles[i];if(!el)return;var label=el.getAttribute('aria-label')||'個股';
    if(hn)hn.textContent=label.split('，')[0]||'個股';
    if(hv)hv.textContent=label.split('，').slice(1).join('，')||'';
  }
  function bind(el){
    el.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();var i=Number(el.dataset.allocIndex);if(el.classList.contains('active'))clear();else focus(i)});
    el.addEventListener('mouseenter',function(){focus(Number(el.dataset.allocIndex))});
    el.addEventListener('mouseleave',clear);
    el.addEventListener('focus',function(){focus(Number(el.dataset.allocIndex))});
    el.addEventListener('blur',clear);
  }
  tiles.forEach(bind);
})();
</script>'''
    return css+f'''<section class="portfolio-chart-card" id="portfolio-allocation">
<div class="section-head"><h2>組合配置</h2><span class="section-note">面積＝持股權重・顏色＝今日漲跌</span></div>
<p class="portfolio-chart-note">區塊越大代表持股越重；紅色代表上漲、綠色代表下跌。點擊個股只會高亮，不會跳頁。</p>
<div class="portfolio-allocation-visual"><svg class="portfolio-allocation-svg" viewBox="0 0 100 100" role="img" aria-label="個股組合熱力地圖">{''.join(svg)}</svg></div>
<div class="portfolio-allocation-hover"><span id="allocation-hover-name">全部持股</span><b id="allocation-hover-value">點擊個股查看</b></div>
<div class="portfolio-chart-footnote">面積代表目前組合權重；顏色代表今日股價變化。</div>
</section>{js}'''


def render_trend_chart(snapshots, requested_period="3m", show_benchmark=True, auth_token="", return_curve=None, *, verified_segments=None):
    """CSS-only 互動式組合 vs 加權指數走勢。

    五種期間與 benchmark 都在伺服器端一次算好；前端只用原生 radio/checkbox + CSS。
    因此不會 reload，也不依賴 JavaScript。圖上的點用同頁錨點查看每日精確資料。
    """
    pts = [s for s in snapshots if s.get("value") and s["value"] > 0]
    if len(pts) < 2:
        return '<div class="empty">資料還在累積中，至少需要 2 天以上的資料才能畫出走勢。</div>'

    by_date = {day: (index, value)
               for index, segment in enumerate(verified_segments or [return_curve or []])
               for day, value in segment}
    raw_data = []
    for session, point in enumerate(pts):
        day = point["date"]
        if day not in by_date:
            continue
        segment, value = by_date[day]
        raw_data.append({"date": day.isoformat(), "port": value, "taiex": point.get("taiex") or None,
                         "segment": segment, "session": session})
    if len(raw_data) < 2:
        return '<div class="empty">收盤紀錄或交易紀錄不足，暫時無法確認組合報酬。</div>'

    def parse_date(v):
        try:
            return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
        except Exception:
            return None

    requested_period = str(requested_period or "3m").lower()
    if requested_period not in {"1w", "1m", "3m", "1y", "all"}:
        requested_period = "3m"
    period_labels = {"1w": "1 週", "1m": "1 個月", "3m": "3 個月", "1y": "1 年", "all": "全部"}
    period_order = ["1w", "1m", "3m", "1y", "all"]
    def period_rows(key):
        if key == "all":
            return raw_data
        if key == "1m":
            # 與持股頁「1 月」、排行榜「近 30 天」同一個區間（近 30 個日曆天）
            cutoff_day = (taiwan_today() - timedelta(days=PORTFOLIO_ONE_MONTH_DAYS)).isoformat()
            return [row for row in raw_data if row["date"] >= cutoff_day]
        trading_sessions = {"1w": 5, "3m": 63, "1y": 252}
        cutoff = len(pts) - trading_sessions[key]
        return [row for row in raw_data if row["session"] >= cutoff]

    def nice_step(span):
        if not math.isfinite(span) or span <= 0:
            return 1.0
        raw = span / 4.0
        p10 = 10 ** math.floor(math.log10(raw))
        q = raw / p10
        return (1 if q <= 1 else 2 if q <= 2 else 5 if q <= 5 else 10) * p10

    def fmt_pct(v):
        return "—" if v is None else f"{v:+.2f}%"

    def fmt_date_full(v):
        d = parse_date(v)
        return d.strftime("%Y/%m/%d") if d else str(v)

    panels = []
    for key in period_order:
        rows = period_rows(key)
        if len(rows) < 2:
            panels.append(f'<section class="portfolio-trend-panel panel-{key}"><div class="empty">{period_labels[key]}資料不足。</div></section>')
            continue

        norm = []
        groups = []
        for row in rows:
            if not groups or row["segment"] != groups[-1][0]["segment"]:
                groups.append([])
            groups[-1].append(row)
        portfolio_growth = market_growth = 1.0
        for group in groups:
            pbase = 1 + group[0]["port"] / 100
            tbase = next((r["taiex"] for r in group if r["taiex"]), None)
            group_start = len(norm)
            for row in group:
                port = (portfolio_growth * ((1 + row["port"] / 100) / pbase) - 1) * 100
                market = None
                if tbase and row["taiex"] is not None:
                    market = (market_growth * (row["taiex"] / tbase) - 1) * 100
                norm.append({**row, "port": port, "taiex": market})
            portfolio_growth = 1 + norm[-1]["port"] / 100
            last_market = next((n["taiex"] for n in reversed(norm[group_start:])
                                if n["taiex"] is not None), None)
            if last_market is not None:
                market_growth = 1 + last_market / 100

        vals = [r["port"] for r in norm] + [r["taiex"] for r in norm if r["taiex"] is not None] + [0]
        vmin, vmax = min(vals), max(vals)
        span = max(2.0, vmax - vmin)
        step = nice_step(span)
        lo = math.floor(vmin / step) * step
        hi = math.ceil(vmax / step) * step
        if hi - lo < step * 3:
            mid = (hi + lo) / 2
            lo = math.floor((mid - step * 1.5) / step) * step
            hi = math.ceil((mid + step * 1.5) / step) * step

        # V218：保留左右滑動，但不要再把短週期放到過度誇張。
        # 交易日越多，每日可用寬度會逐步縮小；一年／全部仍可左右滑動。
        point_px = {"1w": 58, "1m": 24, "3m": 19, "1y": 13, "all": 11}.get(key, 16)
        min_width = {"1w": 650, "1m": 650, "3m": 850, "1y": 1400, "all": 1550}.get(key, 850)
        fit_history = len(groups) > 1 and len(norm) <= 120
        W = 660 if fit_history else max(min_width, 110 + len(norm) * point_px)
        H, ML, MR, MT, MB = 510, 76, 22, 28, 56  # V281.5：整體縮短約15%，保留足夠繪圖高度
        PW, PH = W - ML - MR, H - MT - MB
        session_start = norm[0]["session"]
        session_span = max(1, norm[-1]["session"] - session_start)
        def x(i): return ML + (norm[i]["session"] - session_start) / session_span * PW
        def y(v): return MT + (1 - (v - lo) / max(1e-9, hi - lo)) * PH

        grid = []
        gv = lo
        guard = 0
        while gv <= hi + step / 2 and guard < 10:
            gy = y(gv)
            cls = "zero" if abs(gv) < 1e-9 else "grid"
            lab = f"{gv:+.0f}%" if abs(gv - round(gv)) < 1e-9 else f"{gv:+.1f}%"
            grid.append(
                f'<line class="{cls}" x1="{ML}" x2="{W-MR}" y1="{gy:.1f}" y2="{gy:.1f}"/>'
                f'<text class="tick" x="{ML-12}" y="{gy+4:.1f}" text-anchor="end">{html.escape(lab)}</text>'
            )
            gv += step
            guard += 1

        def path_for(k):
            out = []
            started = False
            for i, r in enumerate(norm):
                v = r.get(k)
                if v is None:
                    started = False
                    continue
                out.append(("L" if started else "M") + f" {x(i):.1f},{y(v):.1f}")
                started = True
            return " ".join(out)

        label_count = 5 if len(norm) > 20 else min(5, len(norm))
        idxs = sorted(set(round(i * (len(norm) - 1) / max(1, label_count - 1)) for i in range(label_count)))
        dates = []
        for i in idxs:
            d = parse_date(norm[i]["date"])
            txt = f"{d.month}/{d.day:02d}" if d else str(norm[i]["date"])[:10]
            dates.append(f'<text class="date" x="{x(i):.1f}" y="{H-14}" text-anchor="middle">{html.escape(txt)}</text>')


        point_circles = []
        for i, r in enumerate(norm):
            px, py = x(i), y(r["port"])
            date_txt = fmt_date_full(r["date"])
            attrs = (
                f'data-index="{i}" data-date="{html.escape(date_txt, quote=True)}" '
                f'data-port="{fmt_pct(r["port"])}" data-market="{fmt_pct(r["taiex"])}"'
            )
            point_circles.append(
                f'<circle class="trend-hit-point" {attrs} cx="{px:.1f}" cy="{py:.1f}" r="13" fill="transparent" stroke="transparent" pointer-events="all" tabindex="0" role="button" aria-label="{html.escape(date_txt, quote=True)}" onclick="window.openPortfolioTrendPoint(this)"></circle>'
                f'<circle class="port-point neutral" cx="{px:.1f}" cy="{py:.1f}" r="6" data-index="{i}" pointer-events="none"/>'
            )

        svg = (
            f'<svg class="portfolio-trend-svg" viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="{period_labels[key]}組合報酬與加權指數比較圖">'
            f'{"".join(grid)}'
            f'<path class="port-line" d="{path_for("port")}"/>'
            f'<path class="market-layer market-line" d="{path_for("taiex")}"/>'
            f'<line class="trend-crosshair" x1="{ML}" x2="{ML}" y1="{MT}" y2="{H-MB}"/>'
            f'{"".join(point_circles)}{"".join(dates)}</svg>'
        )
        chart_style = ("width:100%;height:clamp(220px,60vw,370px)" if fit_history
                       else f"width:{W}px;height:{H}px;min-width:{W}px")
        chart_inner = f'<div class="trend-chart-inner" style="{chart_style}">{svg}</div>'

        latest = norm[-1]
        market_latest = latest["taiex"]
        relative_return = '<p class="portfolio-trend-relative">相對報酬暫缺</p>'
        if market_latest is not None:
            difference = round(latest["port"] - market_latest, 2)
            if difference > 0:
                relative_return = f'<p class="portfolio-trend-relative" data-tone="up"><span class="trend-relative-label"><span aria-hidden="true">↑</span> 超額報酬</span><strong>+{difference:.2f} <small>個百分點</small></strong></p>'
            elif difference < 0:
                relative_return = f'<p class="portfolio-trend-relative" data-tone="down"><span class="trend-relative-label"><span aria-hidden="true">↓</span> 落後加權</span><strong>{abs(difference):.2f} <small>個百分點</small></strong></p>'
            else:
                relative_return = '<p class="portfolio-trend-relative">與加權指數持平</p>'
        panels.append(
            f'''<section class="portfolio-trend-panel panel-{key}">
  <div class="portfolio-trend-range"><span>資料期間</span><b>{html.escape(fmt_date_full(norm[0]["date"]))} → {html.escape(fmt_date_full(norm[-1]["date"]))}</b></div>
  <div class="portfolio-trend-plot">{chart_inner}<div class="trend-modal-overlay" aria-hidden="true"></div><div class="trend-modal" role="dialog" aria-modal="true" aria-hidden="true"><div class="trend-modal-card"><div class="trend-modal-head"><div><span class="trend-modal-kicker">交易日</span><strong class="trend-modal-date"></strong></div><button type="button" class="trend-modal-close" aria-label="關閉">關閉</button></div><div class="trend-modal-metrics"><div><span>組合報酬</span><b class="trend-modal-port"></b></div><div><span>加權指數</span><b class="trend-modal-market"></b></div></div></div></div></div>
  <div class="portfolio-trend-summary">
    <div class="portfolio-trend-stat portfolio-stat"><small>組合報酬</small><strong class="port">{html.escape(fmt_pct(latest["port"]))}</strong></div>
    <div class="portfolio-trend-stat market-stat"><small>加權指數</small><strong class="market">{html.escape(fmt_pct(market_latest))}</strong></div>
  </div>
  {relative_return}
</section>'''
        )

    css = r'''
<style>
.portfolio-trend-card{position:relative;margin:20px 0;padding:24px 20px 22px;border:1px solid #d9e3ea;border-radius:28px;background:radial-gradient(circle at 100% 0%,rgba(180,145,82,.10),transparent 32%),linear-gradient(180deg,#fff 0%,#f8fbfd 100%);box-shadow:0 18px 45px rgba(30,57,82,.10);overflow:hidden}
.portfolio-trend-card:before{content:"";position:absolute;left:0;right:0;top:0;height:5px;background:linear-gradient(90deg,#315f80,#b18a4b,#315f80)}
.portfolio-trend-header{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;margin:4px 0 20px}
.portfolio-trend-title h2{margin:0;color:#173b59;font-family:-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif;font-size:30px;line-height:1.2;letter-spacing:.015em;font-weight:800}
.portfolio-trend-title p{margin:7px 0 0;color:#74899b;font-family:-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif;font-size:15px;line-height:1.55;font-weight:600;letter-spacing:.01em}
.portfolio-trend-status{flex:0 0 auto;padding:9px 13px;border:1px solid #d6e2ea;border-radius:999px;background:#f8fbfd;color:#587085;font-size:13px;font-weight:950;white-space:nowrap}
.trend-period-radio,.trend-benchmark-toggle{position:absolute;opacity:0;pointer-events:none;width:1px;height:1px}
.portfolio-trend-tabs{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:7px;padding:4px 0 16px}
.portfolio-trend-tab{display:flex;align-items:center;justify-content:center;min-height:48px;border:1px solid #d0dce5;background:#f7fafc;color:#63778a;border-radius:16px;padding:8px 3px;font-size:17px;line-height:1;font-weight:950;cursor:pointer;-webkit-tap-highlight-color:transparent;user-select:none}
#trend-period-1w:checked ~ .portfolio-trend-tabs label[for="trend-period-1w"],#trend-period-1m:checked ~ .portfolio-trend-tabs label[for="trend-period-1m"],#trend-period-3m:checked ~ .portfolio-trend-tabs label[for="trend-period-3m"],#trend-period-1y:checked ~ .portfolio-trend-tabs label[for="trend-period-1y"],#trend-period-all:checked ~ .portfolio-trend-tabs label[for="trend-period-all"]{background:#fff;border-color:#b18a4b;color:#8b6934;box-shadow:inset 0 -4px 0 #b18a4b,0 7px 18px rgba(80,65,40,.08)}
.portfolio-trend-toolbar{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:1px 0 12px}
.portfolio-trend-current{display:flex;align-items:baseline;gap:7px;flex-wrap:wrap;color:#8292a0;font-size:15px;font-weight:750}
.portfolio-trend-current b{color:#8b6934;font-size:25px;font-weight:950}.portfolio-trend-current .period-current-label{display:none}
#trend-period-1w:checked ~ .portfolio-trend-toolbar .period-label-1w,#trend-period-1m:checked ~ .portfolio-trend-toolbar .period-label-1m,#trend-period-3m:checked ~ .portfolio-trend-toolbar .period-label-3m,#trend-period-1y:checked ~ .portfolio-trend-toolbar .period-label-1y,#trend-period-all:checked ~ .portfolio-trend-toolbar .period-label-all{display:inline}
.portfolio-trend-benchmark-label{display:inline-flex;align-items:center;justify-content:center;min-height:46px;padding:9px 13px;border:1px solid #ccdbe5;background:#fff;border-radius:15px;color:#536b7f;font-size:14px;font-weight:950;cursor:pointer;box-shadow:0 5px 15px rgba(42,69,91,.06)}
.portfolio-trend-benchmark-label .show-text{display:none}
#trend-benchmark:checked ~ .portfolio-trend-toolbar .portfolio-trend-benchmark-label .hide-text{display:none}#trend-benchmark:checked ~ .portfolio-trend-toolbar .portfolio-trend-benchmark-label .show-text{display:inline}#trend-benchmark:checked ~ .portfolio-trend-panels .market-layer{display:none}
.portfolio-trend-panel{display:none}
#trend-period-1w:checked ~ .portfolio-trend-panels .panel-1w,#trend-period-1m:checked ~ .portfolio-trend-panels .panel-1m,#trend-period-3m:checked ~ .portfolio-trend-panels .panel-3m,#trend-period-1y:checked ~ .portfolio-trend-panels .panel-1y,#trend-period-all:checked ~ .portfolio-trend-panels .panel-all{display:block}
.portfolio-trend-range{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap;margin:2px 3px 11px;color:#8292a0;font-size:15px;font-weight:750}.portfolio-trend-range b{color:#5f7487;font-size:18px;font-weight:950}
.portfolio-trend-plot{position:relative;border:0;border-radius:0;background:transparent;box-shadow:none;overflow-x:auto;overflow-y:hidden;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain;touch-action:pan-x pan-y;scrollbar-width:thin}
.trend-chart-inner{position:relative;flex:0 0 auto}.portfolio-trend-svg{display:block;width:100%;height:100%;touch-action:auto}
.portfolio-trend-svg .grid{stroke:#dfe8ee;stroke-width:1}.portfolio-trend-svg .zero{stroke:#8498a8;stroke-width:1.5}
.portfolio-trend-svg .tick{fill:#5d7285;font-size:23px;font-weight:900}.portfolio-trend-svg .date{fill:#5d7285;font-size:20px;font-weight:900}
.portfolio-trend-svg .port-line{fill:none;stroke:#8b6934;stroke-width:6;stroke-linecap:round;stroke-linejoin:round;filter:none}
.portfolio-trend-svg .market-line{fill:none;stroke:#9aa29f;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}
.portfolio-trend-svg .port-point{stroke:#fff;stroke-width:2.4;vector-effect:non-scaling-stroke;paint-order:stroke fill}.portfolio-trend-svg .port-point-core{stroke:#fff;stroke-width:1.1;vector-effect:non-scaling-stroke}
.portfolio-trend-svg .port-point.up.intensity-1{fill:#ef6a66}.portfolio-trend-svg .port-point.up.intensity-2{fill:#e53935}.portfolio-trend-svg .port-point.up.intensity-3{fill:#c91f1f}.portfolio-trend-svg .port-point.up.intensity-4{fill:#a90f0f}
.portfolio-trend-svg .port-point.down.intensity-1{fill:#44b884}.portfolio-trend-svg .port-point.down.intensity-2{fill:#159a62}.portfolio-trend-svg .port-point.down.intensity-3{fill:#0d7c4e}.portfolio-trend-svg .port-point.down.intensity-4{fill:#075e3b}
.portfolio-trend-svg .port-point.neutral{fill:#5d8099}.portfolio-trend-svg .port-point-core.up{fill:#fff}.portfolio-trend-svg .port-point-core.down{fill:#fff}.portfolio-trend-svg .port-point-core.neutral{fill:#fff}
.portfolio-trend-svg .endpoint rect{stroke:#fff;stroke-width:2}.portfolio-trend-svg .endpoint text{font-size:17px;font-weight:950}.portfolio-trend-svg .port-end rect{fill:#8b6934}.portfolio-trend-svg .port-end text{fill:#fff}.portfolio-trend-svg .market-end rect{fill:#697572}.portfolio-trend-svg .market-end text{fill:#fff}
.trend-hit-point{cursor:pointer;touch-action:manipulation}.trend-crosshair{display:none;stroke:#718797;stroke-width:2;opacity:.62;pointer-events:none}.trend-selected-point{stroke-width:4!important}
.trend-point-hidden-data,.trend-point-tooltip-data{display:none}
.trend-modal-overlay{display:none;position:fixed;inset:0;z-index:9998;background:rgba(18,35,50,.10);pointer-events:none;will-change:auto}
.trend-modal{display:none;position:fixed;z-index:9999;left:50%;top:50%;width:min(88vw,370px);transform:translate3d(-50%,-50%,0);box-sizing:border-box;contain:layout paint;pointer-events:auto}.trend-modal.open{display:block}
.trend-modal-card{padding:20px 18px 18px;border:1px solid #d6e2ea;border-radius:22px;background:rgba(255,255,255,.985);box-shadow:0 24px 70px rgba(18,39,57,.25)}
.trend-modal-head{display:flex;justify-content:space-between;align-items:center;gap:14px}.trend-modal-kicker{display:block;color:#8494a0;font-size:12px;font-weight:850;margin-bottom:2px}.trend-modal-head strong{display:block;color:#162b40;font-size:23px;font-weight:950}.trend-modal-close{border:0;border-radius:999px;padding:9px 13px;background:#eef3f6;color:#577087;font-size:14px;font-weight:900;cursor:pointer}
.trend-modal-metrics{margin-top:12px;border-top:1px solid #e6edf1}.trend-modal-metrics>div{display:flex;justify-content:space-between;gap:12px;padding:11px 0;border-bottom:1px solid #edf1f3;color:#718494;font-size:14px;font-weight:800}.trend-modal-metrics b{font-size:20px;font-weight:950;font-variant-numeric:tabular-nums}.trend-modal-port{color:#8b6934}.trend-modal-market{color:#6d7977}
.trend-point-hint{margin:11px 3px 0;color:#7a8d9d;font-size:14px;line-height:1.5;font-weight:750}
.portfolio-trend-summary{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:14px}
.portfolio-trend-stat{position:relative;min-width:0;padding:14px 13px 13px;border:1px solid #dbe5eb;border-radius:18px;background:rgba(255,255,255,.94);box-shadow:0 7px 18px rgba(38,65,88,.045)}
.portfolio-trend-stat small{display:block;color:#83929f;font-size:14px;font-weight:900}.portfolio-trend-stat strong{display:block;margin-top:6px;font-size:28px;line-height:1.03;font-variant-numeric:tabular-nums;font-weight:950}
.portfolio-trend-stat strong.port{color:#8b6934}.portfolio-trend-stat.market-stat{color:#6d7977;background:#fbfcfc}.portfolio-trend-stat strong.market{color:#6d7977}
.portfolio-trend-legend{display:flex;align-items:center;gap:17px;flex-wrap:wrap;margin:13px 3px 0;color:#6e8090;font-size:12px;font-weight:850}.portfolio-trend-legend span{display:inline-flex;align-items:center;gap:6px}.portfolio-trend-legend i{display:inline-block;width:22px;height:4px;border-radius:4px;background:#8b6934}.portfolio-trend-legend i.market{height:3px;background:#949c98}.portfolio-trend-legend i.point-up{width:9px;height:9px;border-radius:50%;background:#d64a45}.portfolio-trend-legend i.point-down{width:9px;height:9px;border-radius:50%;background:#159a62}.portfolio-trend-legend i.point-neutral{width:9px;height:9px;border-radius:50%;background:#6f8799}
.portfolio-trend-note{margin:9px 3px 0;color:#8796a2;font-size:12px;line-height:1.55;font-weight:700}.portfolio-trend-plot:before{content:"← 左右滑動查看完整走勢 →";display:block;position:sticky;left:0;z-index:3;width:max-content;margin:8px auto -34px;padding:6px 10px;border-radius:999px;background:rgba(255,255,255,.92);border:1px solid #dce6ec;color:#718493;font-size:12px;font-weight:850;pointer-events:none}.trend-hit-point{cursor:pointer;touch-action:manipulation}
@media(max-width:640px){
.portfolio-trend-card{padding:19px 11px 17px;border-radius:23px;margin:16px 0}.portfolio-trend-header{gap:8px;margin-bottom:15px}.portfolio-trend-title h2{font-size:28px;letter-spacing:.015em}.portfolio-trend-title p{font-size:14px}.portfolio-trend-status{font-size:11px;padding:8px 9px}
.portfolio-trend-tabs{gap:5px;padding-bottom:15px}.portfolio-trend-tab{min-height:47px;padding:8px 1px;font-size:16px;border-radius:15px}.portfolio-trend-current{font-size:14px}.portfolio-trend-current b{font-size:24px}.portfolio-trend-benchmark-label{min-height:46px;font-size:13px;padding:8px 10px}
.portfolio-trend-range{font-size:14px}.portfolio-trend-range b{font-size:17px}.portfolio-trend-svg .tick{font-size:22px}.portfolio-trend-svg .date{font-size:19px}
.portfolio-trend-summary{gap:8px;margin-top:12px}.portfolio-trend-stat{padding:13px 12px;border-radius:16px}.portfolio-trend-stat small{font-size:13px}.portfolio-trend-stat strong{font-size:27px}
}
/* Include the component styles in fragments as well as full-page responses. */
.portfolio-trend-frame{min-width:0;margin:12px 0 18px}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-summary{
  display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:12px!important;margin:14px 0 0!important;
}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-summary .portfolio-trend-stat{
  min-width:0!important;padding:10px 8px!important;border:0!important;border-inline-start:2px solid #397dba!important;
}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-summary .market-stat{border-inline-start-color:#94a3b8!important}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-summary small::before{content:none!important}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-summary .portfolio-trend-stat strong{
  font-size:clamp(17px,5vw,23px)!important;font-variant-numeric:tabular-nums;
  white-space:nowrap!important;overflow-wrap:normal!important;word-break:normal!important;
}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-relative{
  --trend-tone:#526674;--trend-tint:#526674;
  display:flex!important;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:4px 10px;
  margin:10px 0 0!important;padding:11px 12px!important;border-radius:12px;
  border:1px solid color-mix(in srgb,var(--trend-tint) 22%,transparent)!important;
  background:color-mix(in srgb,var(--trend-tint) 8%,transparent)!important;
  font-size:14px!important;font-weight:680;line-height:1.4;
}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-relative[data-tone="up"]{--trend-tone:var(--up,#b5303c);--trend-tint:#d83b45}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-relative[data-tone="down"]{--trend-tone:var(--down,#08745c);--trend-tint:#008f70}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-relative,
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-relative :is(span,strong,small){
  color:var(--trend-tone)!important;-webkit-text-fill-color:currentColor!important;
}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-relative strong{
  font-size:clamp(16px,4.2vw,20px)!important;white-space:nowrap!important;font-variant-numeric:tabular-nums;
}
:is(#stockbot-app #app-page-content #portfolio-trend,#portfolio-trend) .portfolio-trend-relative small{font-size:12px!important;font-weight:600}
</style>
'''


    radios = "".join(
        f'<input class="trend-period-radio" type="radio" name="trend_period_ui" id="trend-period-{k}" {"checked" if k == requested_period else ""} aria-label="{period_labels[k]}">' 
        for k in period_order
    )
    trend_js = """
<script>
(function(){
  var trendRoot=document.getElementById('portfolio-trend');
  function revealLatestPoint(smooth){
    if(!trendRoot)return;
    var panel=Array.from(trendRoot.querySelectorAll('.portfolio-trend-panel')).find(function(item){return item.getClientRects().length>0;});
    var plot=panel&&panel.querySelector('.portfolio-trend-plot');
    if(!plot||plot.scrollWidth<=plot.clientWidth+2)return;
    plot.scrollTo({left:plot.scrollWidth,behavior:smooth?'smooth':'auto'});
  }
  if(trendRoot){
    trendRoot.addEventListener('change',function(event){if(event.target.matches('.trend-period-radio'))requestAnimationFrame(function(){requestAnimationFrame(function(){revealLatestPoint(true);});});});
    requestAnimationFrame(function(){requestAnimationFrame(function(){revealLatestPoint(false);});});
  }
  function closeTrendModal(panel){
    if(!panel)return;
    var modal=panel.querySelector('.trend-modal');
    var overlay=panel.querySelector('.trend-modal-overlay');
    // modal/overlay 會在開啟時移到 body；因此不能再靠 closest(panel) 找回父層。
    if(!modal && panel.__trendModal) modal=panel.__trendModal;
    if(!overlay && panel.__trendOverlay) overlay=panel.__trendOverlay;
    if(modal){modal.classList.remove('open');modal.setAttribute('aria-hidden','true');}
    if(overlay){overlay.style.display='none';overlay.setAttribute('aria-hidden','true');}
    panel.querySelectorAll('.trend-selected-point').forEach(function(x){x.classList.remove('trend-selected-point');});
    var guide=panel.querySelector('.trend-crosshair'); if(guide)guide.style.display='none';
  }
  window.closePortfolioTrendModal=function(elOrPanel){
    var panel=null;
    if(elOrPanel && elOrPanel.classList && elOrPanel.classList.contains('portfolio-trend-panel')) panel=elOrPanel;
    else if(elOrPanel && elOrPanel.closest) panel=elOrPanel.closest('.portfolio-trend-panel');
    if(!panel && elOrPanel && elOrPanel.__trendPanel) panel=elOrPanel.__trendPanel;
    if(!panel){
      var openModal=document.querySelector('.trend-modal.open');
      panel=openModal && openModal.__trendPanel;
    }
    if(panel)closeTrendModal(panel);
  };
  window.openPortfolioTrendPoint=function(el){
    if(!el)return;
    var panel=el.closest('.portfolio-trend-panel');
    if(!panel)return;
    // 第一次開啟後 modal/overlay 會被移到 body；之後再次點其他圓點時，
    // panel.querySelector() 已經找不到它們，這正是「只能點一次」的原因。
    var modal=panel.querySelector('.trend-modal') || panel.__trendModal;
    var overlay=panel.querySelector('.trend-modal-overlay') || panel.__trendOverlay;
    if(!modal)return;
    // 真正移到 body，避免 Safari 被任何 overflow/transform 父層影響。
    // 同時保留原 panel 參照，讓移到 body 後的「關閉」按鈕仍然找得到來源 panel。
    panel.__trendModal=modal;
    modal.__trendPanel=panel;
    if(overlay){panel.__trendOverlay=overlay;overlay.__trendPanel=panel;}
    if(modal.parentNode!==document.body)document.body.appendChild(modal);
    if(overlay && overlay.parentNode!==document.body)document.body.appendChild(overlay);
    modal.querySelector('.trend-modal-date').textContent=el.dataset.date||'';
    modal.querySelector('.trend-modal-port').textContent=el.dataset.port||'—';
    modal.querySelector('.trend-modal-market').textContent=el.dataset.market||'—';
    var svg=panel.querySelector('.portfolio-trend-svg');
    if(svg){
      svg.querySelectorAll('.port-point').forEach(function(c){c.classList.remove('trend-selected-point');});
      var selected=svg.querySelector('.port-point[data-index="'+el.dataset.index+'"]');
      if(selected){selected.classList.add('trend-selected-point');}
      var guide=svg.querySelector('.trend-crosshair');
      if(guide && selected){guide.setAttribute('x1',selected.getAttribute('cx'));guide.setAttribute('x2',selected.getAttribute('cx'));guide.style.display='block';}
    }
    modal.classList.add('open'); modal.setAttribute('aria-hidden','false');
    if(overlay){overlay.style.display='block';overlay.setAttribute('aria-hidden','false');}
  };
  // Safari/LINE 都走同一個關閉邏輯。使用 capture，避免其他全域 click handler 把事件吃掉。
  document.addEventListener('click',function(e){
    var close=e.target.closest && e.target.closest('.trend-modal-close');
    if(close){e.preventDefault();e.stopPropagation();window.closePortfolioTrendModal(close);return;}
    if(e.target.classList && e.target.classList.contains('trend-modal-overlay')){
      window.closePortfolioTrendModal(e.target);
    }
  },true);
  document.addEventListener('touchend',function(e){
    var close=e.target.closest && e.target.closest('.trend-modal-close');
    if(close){e.preventDefault();e.stopPropagation();window.closePortfolioTrendModal(close);}
  },{capture:true,passive:false});
  document.addEventListener('keydown',function(e){if(e.key==='Escape'){document.querySelectorAll('.portfolio-trend-panel').forEach(closeTrendModal);}});
})();
</script>
"""

    checked = "" if show_benchmark else "checked"
    return f'''<section class="portfolio-trend-card" id="portfolio-trend">
{css}
  <div class="portfolio-trend-header"><div class="portfolio-trend-title"><h2>組合走勢</h2><p>股票部位報酬估算・相對大盤</p></div><div class="portfolio-trend-status">TWR</div></div>
  {radios}
  <div class="portfolio-trend-tabs" role="tablist" aria-label="績效期間"><label class="portfolio-trend-tab" for="trend-period-1w">1 週</label><label class="portfolio-trend-tab" for="trend-period-1m">1 個月</label><label class="portfolio-trend-tab" for="trend-period-3m">3 個月</label><label class="portfolio-trend-tab" for="trend-period-1y">1 年</label><label class="portfolio-trend-tab" for="trend-period-all">全部</label></div>
  <input class="trend-benchmark-toggle" type="checkbox" id="trend-benchmark" {checked}>
 <div class="portfolio-trend-toolbar"><div class="portfolio-trend-current"><span>目前顯示</span> <b class="period-current-label period-label-1w">1 週</b><b class="period-current-label period-label-1m">1 個月</b><b class="period-current-label period-label-3m">3 個月</b><b class="period-current-label period-label-1y">1 年</b><b class="period-current-label period-label-all">全部</b></div><label class="portfolio-trend-benchmark-label" for="trend-benchmark"><span class="hide-text">隱藏加權指數</span><span class="show-text">顯示加權指數</span></label></div>
  <div class="portfolio-trend-panels">{"".join(panels)}</div>
  <div class="portfolio-trend-legend"><span><i></i>我的組合</span><span><i class="market"></i>加權指數</span><span>點擊圓點查看該日累計績效</span></div>
  {trend_js}
</section>'''


def render_portfolio_trend_chart_cached(user_id, requested_period="3m", show_benchmark=True, auth_token=""):
    """同一使用者今日／持股共用已繪製的走勢圖；快取過期後才重新查快照並組 SVG。"""
    period = str(requested_period or "3m").lower()
    if period not in {"1w", "1m", "3m", "1y", "all", "auto"}:
        period = "3m"
    uid_key = str(user_id).strip()
    key = (uid_key, taiwan_today().isoformat(), period, bool(show_benchmark), str(auth_token or ""))
    now = time.monotonic()
    with _PORTFOLIO_TREND_HTML_CACHE_LOCK:
        entry = _PORTFOLIO_TREND_HTML_CACHE.get(key)
        if entry and now - entry.get("at", 0.0) < _PORTFOLIO_TREND_HTML_CACHE_TTL:
            print("⚡ 組合走勢命中跨頁 HTML 快取", flush=True)
            return entry.get("html") or ""
        if entry:
            _PORTFOLIO_TREND_HTML_CACHE.pop(key, None)
    started = time.monotonic()

    snapshots = get_portfolio_snapshots(uid_key, days=1095)
    segments = []
    curve = portfolio_return_curve(uid_key, snapshots, segments=segments)
    selected_period = ("all" if len(segments) > 1 else "3m") if period == "auto" else period
    rendered = render_trend_chart(snapshots, requested_period=selected_period,
                                  show_benchmark=bool(show_benchmark), auth_token=str(auth_token or ""),
                                  return_curve=curve, verified_segments=segments)
    with _PORTFOLIO_TREND_HTML_CACHE_LOCK:
        _PORTFOLIO_TREND_HTML_CACHE[key] = {"at": time.monotonic(), "html": rendered}
        if len(_PORTFOLIO_TREND_HTML_CACHE) > _PORTFOLIO_TREND_HTML_CACHE_MAX:
            oldest = sorted(_PORTFOLIO_TREND_HTML_CACHE.items(),
                            key=lambda item: item[1].get("at", 0.0))[:16]
            for old_key, _entry in oldest:
                _PORTFOLIO_TREND_HTML_CACHE.pop(old_key, None)
    print("⏱️ 組合走勢快取未命中：快照／SVG %.0fms" % ((time.monotonic() - started) * 1000), flush=True)
    return rendered


def portfolio_trend_series(snapshots, return_curve=None, verified_segments=None):
    """持股頁主卡走勢：和組合 vs 加權指數圖同一套報酬（同樣的分段串接），只輸出數列給前端畫。

    回傳 {期間: [[日期, 組合%, 加權%或None], ...]}；期間 1m/3m/1y 依交易日數，ytd 從今年第一個交易日起。
    """
    pts = [s for s in snapshots if s.get("value") and s["value"] > 0]
    if len(pts) < 2:
        return {}
    raw = _portfolio_raw_rows(pts, return_curve, verified_segments)
    if len(raw) < 2:
        return {}

    out = {}
    last_year = raw[-1]["date"].year
    for key in ("1m", "3m", "ytd", "1y", "all"):
        if key == "all":
            rows = raw
        elif key == "ytd":
            rows = [row for row in raw if row["date"].year == last_year]
        elif key == "1m":
            # 「1 月」＝近 30 個日曆天，和排行榜短線榜的「近 30 天」同一個區間。
            cutoff_day = taiwan_today() - timedelta(days=PORTFOLIO_ONE_MONTH_DAYS)
            rows = [row for row in raw if row["date"] >= cutoff_day]
        else:
            cutoff = len(pts) - {"3m": 63, "1y": 252}[key]
            rows = [row for row in raw if row["session"] >= cutoff]
        if len(rows) >= 2:
            out[key] = [[r[0].isoformat(), r[1], r[2]] for r in _portfolio_chain_rows(rows)]
    return out


def portfolio_trend_series_cached(user_id):
    """持股頁主卡用；與組合走勢圖共用快照與清除時機。"""
    uid_key = str(user_id).strip()
    key = (uid_key, taiwan_today().isoformat())
    now = time.monotonic()
    with _PORTFOLIO_TREND_HTML_CACHE_LOCK:
        entry = _PORTFOLIO_TREND_SERIES_CACHE.get(key)
        if entry and now - entry.get("at", 0.0) < _PORTFOLIO_TREND_HTML_CACHE_TTL:
            return entry.get("data") or {}
    snapshots = get_portfolio_snapshots(uid_key, days=1095)
    segments = []
    curve = portfolio_return_curve(uid_key, snapshots, segments=segments)
    data = portfolio_trend_series(snapshots, curve, segments)
    with _PORTFOLIO_TREND_HTML_CACHE_LOCK:
        _PORTFOLIO_TREND_SERIES_CACHE[key] = {"at": time.monotonic(), "data": data}
        if len(_PORTFOLIO_TREND_SERIES_CACHE) > _PORTFOLIO_TREND_HTML_CACHE_MAX:
            for old_key, _entry in sorted(_PORTFOLIO_TREND_SERIES_CACHE.items(),
                                          key=lambda item: item[1].get("at", 0.0))[:16]:
                _PORTFOLIO_TREND_SERIES_CACHE.pop(old_key, None)
    return data
