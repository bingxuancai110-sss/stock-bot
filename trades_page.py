"""交易紀錄頁與加減碼。"""
import html
import requests
import time
from background_jobs import run_in_background
from datetime import timedelta
from db_core import get_db_connection, release_db_connection
from flask import jsonify, redirect, request
from futures_snapshot import _taiex_reduction_store
from home_prices import _get_homepage_prices_cached
from institutional_flows import _t86_cache
from page_shell import fmt_pct, render_loading_shell, respond_page, wants_fragment
from position_history import render_monthly_review, render_position_change_history
from position_ledger import get_trade_filters, summarize_trade_habits
from position_records import (
    _position_change_date, get_position_change_logs, get_realized_trades, summarize_trades,
)
from positions_store import get_positions, merge_positions
from price_history import last_closed_session
from push_pages import _swing_push_users
from push_service import send_web_push
from shared_snapshots import _save_shared_data_snapshot
from stock_quotes import short_company_name, stock_display_name
from trade_charts import render_trade_habits
from tw_calendar import is_twse_trading_day, taiwan_today
from user_accounts import get_portfolio_cash, is_user_quiet_hours
from watch_tags import _SwingStore
from web_app import app, web_login_required



COST_NOTE = (
    '<details style="margin:18px 2px;font-size:13px;line-height:1.85"><summary style="cursor:pointer;font-weight:700">'
    '手續費和證交稅怎麼算？</summary>'
    '<p>買進時填在「新增持股」的手續費欄，賣出時填在賣出面板。照對帳單上的實際金額填最準。</p>'
    '<p>持股頁的「淨損益」是還沒賣出的估計值，用牌價手續費和證交稅試算；賣出後一律以你填的金額為準。</p></details>')


@app.route("/web/trades")
@web_login_required
def web_trades(uid):
    """
    交易紀錄。組合分析頁只露出最近 10 筆，這裡看全部並可依月份、股票篩選。
    重點在統計摘要——單看一筆一筆的損益看不出自己的做法有沒有問題，
    勝率、盈虧比、平均持有天數合起來才說得出「這套打法能不能持續」。
    """
    if not wants_fragment():
        return render_loading_shell(
            "交易紀錄", "trades",
            ["正在讀取交易紀錄…", "正在計算統計…"],
            note="只統計已賣出並留下損益數字的交易。")

    month = request.args.get("month", "")
    code = request.args.get("code", "")
    review_month = request.args.get("review_month", "") or taiwan_today().strftime("%Y-%m")
    journal_date = request.args.get("journal_date", "")
    journal_start = request.args.get("journal_start", "") or journal_date
    journal_end = request.args.get("journal_end", "") or journal_date
    months, codes = get_trade_filters(uid)
    trades = get_realized_trades(uid, limit=500,
                                 code=code or None, month=month or None)
    journal_logs = get_position_change_logs(uid, limit=5000, code=code or None)
    # 同日加入後又完整撤回（加入 23 股、當天又賣回 23 股）視為輸入錯誤，
    # 不列入已實現交易、勝率、盈虧比與交易紀錄明細。
    voided_keys = set()
    by_key = {}
    for lg in journal_logs:
        d = _position_change_date(lg.get("trade_date"))
        c = str(lg.get("code") or "").strip()
        by_key.setdefault((d, c), []).append(lg)
    for key, items in by_key.items():
        actions = {str(x.get("action") or "").strip() for x in items}
        net = sum(int(x.get("shares_delta") or 0) for x in items)
        if net == 0 and "add" in actions and (actions & {"reduce", "delete"}):
            voided_keys.add(key)
    if voided_keys:
        trades = [t for t in trades
                  if (_position_change_date(t.get("sold_on")),
                      str(t.get("code") or "").strip()) not in voided_keys]
    # 交易紀錄是互動頁面，不能在請求中觸發全市場 T86 抓取／寫入（約兩萬筆）。
    # 只使用已完成的程序快取；尚未完成時讓法人欄位依既有缺值呈現，不阻塞交易頁。
    inst = dict(_t86_cache.get("data") or {})
    current_positions = merge_positions(get_positions(uid))
    # 交易紀錄只顯示已保存的操作與成交資料；不應為了未顯示的目前權重，
    # 把所有歷史操作代號重新送去抓行情。長期累積的代號會讓這個頁面卡數分鐘，
    # 而且不會改變下面顯示的操作明細。缺少即時權重時由既有 renderer 留空即可。
    journal_prices = {}
    journal_html = render_position_change_history(
        uid, current_positions=current_positions, price_map=journal_prices,
        inst_data=inst, logs=journal_logs, start_date=journal_start or None,
        end_date=journal_end or None)
    monthly_review_html = render_monthly_review(uid, review_month)

    # 操作習慣改成伺服器端直接算好，跟頁面一起送出。
    #
    # 原本做成「前端 fetch 才載入」，但實測在 LINE WebView 裡那段內嵌腳本
    # 始終沒有執行，畫面永遠停在靜態文字。前後修了三版（補 token、預設展開、
    # 殼層備援）都沒解決，代表問題不在腳本內容本身。
    #
    # 這個統計只查資料庫（realized_trades 與 position_change_logs），
    # 不抓任何報價，本來就是毫秒級——沒有理由為了它承擔前端載入的風險。
    # 只有「賣出後走勢」要另外抓報價，那個維持勾選才算。
    # 「賣出後走勢」要另外打報價 API，所以維持按下去才算。
    # 做成連結而不是 JS 按鈕：這個環境的內嵌腳本不執行（前面修過三版都沒用），
    # 連結不需要 JS，按下去伺服器直接算好再送回來。
    # 賣出後走勢要多打一次報價 API，維持按下去才算，不拖慢頁面載入。
    habits_started = time.monotonic()
    try:
        habits_html = render_trade_habits(summarize_trade_habits(uid))
        print("⏱️ 操作習慣（伺服器端）%.0fms" %
              ((time.monotonic() - habits_started) * 1000))
    except Exception as exc:
        print(f"❌ 操作習慣統計失敗: {exc}")
        habits_html = ('<div class="sub">統計暫時無法計算：'
                       + html.escape(type(exc).__name__) + '</div>')


    if not trades and not months and not journal_logs:
        return respond_page("交易紀錄", """
<div class="empty">還沒有任何交易或操作日誌。<br><br>
<span style="font-size:12.5px">在持股頁新增持股會記錄加碼；按「賣出」並填入賣價後，
會同時記錄減碼與已實現損益。</span><br><br>
<a href="/web/positions" style="color:var(--brass)">前往持股 →</a></div>""",
                            "trades")

    st = summarize_trades(trades)

    def opt(v, t, cur):
        return f'<option value="{v}"{" selected" if str(cur) == str(v) else ""}>{t}</option>'

    # 篩選器改成前端切換：原本每個 onchange 都 this.form.submit()，
    # 換一個月份就整頁重載，等於把月度回顧、操作歷程、報價全部重跑一次。
    # 改成只抓 fragment 換掉內容區，速度差很多。
    controls = f"""
<form method="get" class="controls" id="tradeFilters">
  <div class="fields">
    <div><label>月份</label><select name="month">
      {opt('', '全部', month)}
      {''.join(opt(m, m.replace('-', ' / '), month) for m in months)}
    </select></div>
    <div><label>股票</label><select name="code">
      {opt('', '全部', code)}
      {''.join(opt(c, f"{stock_display_name(c, inst)} {c}", code) for c in codes)}
    </select></div>
    <div><label>操作起日</label>
      <input type="date" name="journal_start" value="{html.escape(journal_start)}"></div>
    <div><label>操作迄日</label>
      <input type="date" name="journal_end" value="{html.escape(journal_end)}"></div>
    <div><label>回顧月份</label>
      <input type="month" name="review_month" value="{html.escape(review_month)}"></div>
  </div>
  <noscript><button type="submit">套用篩選</button></noscript>
</form>
<script>
(function () {{
  var form = document.getElementById('tradeFilters');
  if (!form) return;
  function apply() {{
    var params = new URLSearchParams(new FormData(form));
    Array.from(params.keys()).forEach(function (name) {{ if (!params.get(name)) params.delete(name); }});
    var here = new URLSearchParams(window.location.search).get('t');
    if (here) params.set('t', here);
    var query = params.toString(), href = window.location.pathname + (query ? '?' + query : '');
    if (!window.stockBotSwitchPage) {{ form.submit(); return; }}
    // 換掉網址但不留下一堆歷史紀錄，返回鍵才不會卡在篩選之間；內容交給共用的換頁程式，不整頁重載。
    window.history.replaceState(window.history.state, '', href);
    window.stockBotSwitchPage(href, false);
  }}
  form.addEventListener('change', function (e) {{
    if (e.target && e.target.name) apply();
  }});
}})();
</script>"""

    if not st:
        body = controls + monthly_review_html + journal_html + '<div class="empty">這個範圍內沒有已實現損益紀錄；若有加碼／減碼，請查看上方完整操作歷程。</div>' + COST_NOTE
        return respond_page("交易紀錄", body, "trades")

    payoff_txt = f"{st['payoff']:.2f}" if st["payoff"] else "—"
    # 勝率與盈虧比要一起判讀：只有其中一個好不代表這套做法站得住腳
    if st["payoff"] and st["win_rate"]:
        expectancy = (st["win_rate"] / 100 * st["avg_win"]
                      - (1 - st["win_rate"] / 100) * st["avg_loss"])
        exp_txt = (f"以目前的勝率與盈虧比推算，每筆交易的期望值約 "
                   f"<b>{expectancy:+,.0f}</b> 元。")
    else:
        exp_txt = "獲利或虧損的樣本還不夠，暫時算不出期望值。"

    best, worst = st["best"], st["worst"]

    def trade_row(t):
        name = stock_display_name(t["code"], inst)
        pl = t["realized_pl"]
        cls = "" if pl is None else ("up" if pl >= 0 else "down")
        held = ((t["sold_on"] - t["bought_on"]).days
                if t["bought_on"] and t["sold_on"] else None)
        costs = (t.get("fee") or 0) + (t.get("tax") or 0)
        return f"""
<div class="row">
  <div><span class="name">{name}</span><span class="code">{t['code']}</span></div>
  <div class="price num {cls}">{pl:+,.0f}</div>
  <div class="meta">
    <span><em>報酬</em> {fmt_pct(t['realized_pct'])}</span>
    <span><em>股數</em> <span class="num">{t['shares']:,}</span></span>
    <span><em>成本</em> <span class="num">{t['buy_cost']:,.2f}</span></span>
    <span><em>賣價</em> <span class="num">{t['sell_price']:,.2f}</span></span>
    <span><em>費用稅</em> <span class="num">{costs:,.0f}</span></span>
    {f'<span><em>持有</em> {held} 天</span>' if held is not None else ''}
    <span><em>賣出</em> {t['sold_on'].strftime('%Y/%m/%d') if t['sold_on'] else '—'}</span>
  </div>
</div>"""

    # 勝負比例橫帶：一眼看出賺賠筆數的分布
    w, l = st["wins"], st["losses"]
    flat = st["count"] - w - l
    band = []
    for n, color, fg, label in [(w, "var(--up)", "#FFF", f"賺 {w}"),
                                (l, "var(--down)", "#FFF", f"賠 {l}"),
                                (flat, "var(--rule)", "#3B2F1C", f"平 {flat}")]:
        if n:
            band.append(f'<span style="flex:{n};background:{color};color:{fg}">'
                        f'{label if n / st["count"] >= 0.12 else ""}</span>')

    body = f"""
{controls}
{monthly_review_html}
{journal_html}
<div class="totals">
  <div><div class="total-label">已實現損益</div>
       <div class="total-value num {'up' if st['total_pl'] >= 0 else 'down'}">
         {st['total_pl']:+,.0f}</div>
       <div class="total-sub" style="color:var(--ink-faint)">
         {st['count']} 筆・已扣成本 <span class="num">{st['costs']:,.0f}</span></div></div>
  <div><div class="total-label">勝率</div>
       <div class="total-value num">{st['win_rate']:.0f}%</div>
       <div class="total-sub" style="color:var(--ink-faint)">
         {st['wins']} 賺 / {st['losses']} 賠</div></div>
  <div><div class="total-label">盈虧比</div>
       <div class="total-value num">{payoff_txt}</div>
       <div class="total-sub" style="color:var(--ink-faint)">
         平均賺 {st['avg_win']:,.0f} / 賠 {st['avg_loss']:,.0f}</div></div>
  <div><div class="total-label">平均持有</div>
       <div class="total-value num">
         {f"{st['avg_hold']:.0f} 天" if st['avg_hold'] is not None else '—'}</div></div>
</div>

<div class="band" style="height:34px">{''.join(band)}</div>

<section class="disclosure" id="habits" style="margin-top:14px">
  <h2 style="font-size:15px;margin-bottom:8px">我的操作習慣</h2>
  <div id="habitsBox">{habits_html}</div>
  <button type="button" class="habits-after-btn" id="habitsAfterBtn"
          onclick="window.loadTradeHabitsAfter(this)">計算「賣出後的走勢」</button>
  <div id="habitsAfterBox"></div>
</section>

<div class="callout">
  {exp_txt}<br>
  <span style="font-size:12.5px;color:var(--ink-faint)">
  勝率與盈虧比要一起看：勝率七成但每次小賺、輸一次全吐回去，長期仍是虧的；
  勝率四成但賺的時候賺得夠多，反而站得住腳。</span>
</div>

<div class="section-head"><h2>最好與最差</h2>
  <span class="section-note">這個範圍內</span></div>
<div class="rows">
{trade_row(best)}
{trade_row(worst) if worst is not best else ''}
</div>

<div class="section-head"><h2>全部交易</h2>
  <span class="section-note">依賣出日期排序・{len(trades)} 筆</span></div>
<div class="rows">{''.join(trade_row(t) for t in trades)}</div>
"""
    return respond_page("交易紀錄", body + COST_NOTE, "trades")


@app.route("/web/trim-planner")
@web_login_required
def web_trim_planner(uid):
    """舊的獨立頁併進持股頁的「加減碼」分頁；留著讓舊書籤和連結能用。"""
    return redirect("/web/positions?view=trim")

_TRIM_MARKET = {"at": 0.0, "day": None, "data": None}


def _trim_user_plan(uid, target_pct):
    """這個人照建議持股比例，每檔要賣或買幾股；沒填現金回 None。"""
    import trim_plan
    import watch_groups
    positions = merge_positions(get_positions(uid))
    cash = get_portfolio_cash(uid)
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            tags = watch_groups.tags(cur, uid)
    finally:
        release_db_connection(conn)
    codes = [str(p["code"]) for p in positions]
    prices = _get_homepage_prices_cached(uid, codes, refresh_official=False) if codes else {}
    holdings = [{"code": code, "name": short_company_name(stock_display_name(code, fallback=(prices.get(code) or {}).get("name"))), "shares": int(p["shares"]),
                 "price": float((prices.get(code) or {}).get("close") or 0), "monthly": tags.get(code) == "month"}
                for code, p in zip(codes, positions)]
    return trim_plan.plan(holdings, cash, target_pct) if cash is not None else None

_TRIM_STATE_KEY = "trim_signal:state"

_TRIM_JOB = {"at": 0.0, "done": ""}


def _queue_trim_signal(now):
    """收盤後看一次大盤加減碼有沒有變；有變就放進通知台並推到手機。"""
    today = now.date()
    day = today.isoformat()
    if (now.hour, now.minute) < (13, 45) or not is_twse_trading_day(today):
        return
    if _TRIM_JOB["done"] == day or time.time() - _TRIM_JOB["at"] < 240:
        return
    _TRIM_JOB["at"] = time.time()

    def job():
        import trim_plan
        store = _SwingStore()
        state = store.load(_TRIM_STATE_KEY) or {}
        if state.get("checked") == day:
            _TRIM_JOB["done"] = day
            return "加減碼訊號 今天看過了"
        market = trim_plan.market(trim_plan.load_bars(today, _taiex_reduction_store().load_many, _save_shared_data_snapshot, requests.get))
        if not market or market["as_of"] != day:
            return "加減碼訊號 還沒有今天的收盤"
        item = trim_plan.news(market, state.get("checked"))
        since = (today - timedelta(days=30)).isoformat()
        news = [n for n in state.get("news") or [] if n["day"] >= since] + ([item] if item else [])
        # 先存再推：存不起來就下一輪重來，不會推了卻在通知台找不到。
        store.save(_TRIM_STATE_KEY, {"checked": day, "news": news})
        _TRIM_JOB["done"] = day
        if item:
            _push_trim_news(item)
        return "加減碼訊號 " + (item["title"] if item else "沒有變化")

    run_in_background("加減碼訊號", job)


def _push_trim_news(item):
    """大盤加減碼訊號推到手機，內文帶這個人自己要賣或買多少。"""
    import trim_plan
    sent = 0
    for user in _swing_push_users(column="trim"):
        try:
            if is_user_quiet_hours(user) or not get_positions(user):
                continue
            try:
                result = _trim_user_plan(user, item["target_pct"])
            except Exception as exc:
                print(f"⚠️ 加減碼通知試算失敗：{type(exc).__name__}", flush=True)
                result = None
            sent += send_web_push(user, item["title"], trim_plan.push_body(item, result), "/web/positions?view=trim",
                                  tag=item["event_key"], urgency="high")
        except Exception as exc:
            print(f"⚠️ 加減碼通知失敗：{type(exc).__name__}", flush=True)
    print(f"🔔 加減碼通知送到 {sent} 台裝置", flush=True)
    return sent


def _trim_market():
    """大盤 K 線和兩份規則的現況；大家共用一份，已有最近一次收盤就留到下次收盤，否則十分鐘。"""
    import trim_plan
    today, closed = taiwan_today(), last_closed_session(ready=(13, 30))
    if _TRIM_MARKET["day"] == today and (_TRIM_MARKET["data"]["as_of"] >= closed.isoformat()
                                         or time.time() - _TRIM_MARKET["at"] < 600):
        return _TRIM_MARKET["data"]
    store = _taiex_reduction_store()
    data = trim_plan.market(trim_plan.load_bars(today, store.load_many, store.save, requests.get,
                                                closed_through=closed))
    if data:
        _TRIM_MARKET.update(at=time.time(), day=today, data=data)
    return data


@app.get("/web/api/positions/trim")
@web_login_required
def web_positions_trim(uid):
    """持股頁「加減碼」分頁：點開才算。"""
    headers = {"Cache-Control": "no-store"}
    try:
        market = _trim_market()
    except Exception as exc:
        print("⚠️ 加減碼大盤資料讀取失敗：" + type(exc).__name__, flush=True)
        market = None
    if not market:
        return jsonify({"market": None, "note": "現在讀不到大盤資料，等一下再試。"}), 200, headers
    plan = None
    try:
        plan = _trim_user_plan(uid, market["target_pct"])
    except Exception as exc:
        print("⚠️ 加減碼持股試算失敗：" + type(exc).__name__, flush=True)
    return jsonify({"market": market, "plan": plan}), 200, headers
