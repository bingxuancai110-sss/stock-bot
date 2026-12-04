"""Leaderboard presentation for public member and strategy details."""
from html import escape
from math import isfinite


def _text(value):
    return escape(str(value if value is not None else "—"))


def _number(value, spec, suffix=""):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return "—"
    return format(number, spec) + suffix if isfinite(number) else "—"


def _performance(value, places=1):
    label = _number(value, f"+.{places}f", "%")
    tone = {"-": "negative", "+": "positive"}.get(label[0], "")
    if label in ("+0.0%", "+0.00%", "-0.0%", "-0.00%"):
        tone = ""
    return f'<strong class="lb-performance {tone}">{label}</strong>'


def _weight_bar(value, label):
    width = max(0.0, min(100.0, float(value)))
    return f'<span class="lb-weight-track" role="img" aria-label="{label}"><i style="width:{width:.2f}%"></i></span>'


def render_member_holdings(detail):
    if not detail:
        return '<p class="lb-muted lb-private">持股明細未公開</p>'

    biggest = detail["biggest"]
    weight = float(biggest.get("weight") or 0)
    profile = [f'''
      <div class="lb-profile-row">
        <div><span class="lb-muted">最大持股</span><b>{_text(biggest["name"])} <small>{_text(biggest["code"])}</small></b></div>
        <strong>{weight:.0f}%</strong>
        {_weight_bar(weight, f"持股權重 {weight:.0f}%")}
      </div>''']
    industry = detail.get("top_industry")
    if industry:
        name, weight = industry
        profile.append(f'''
          <div class="lb-profile-row">
            <div><span class="lb-muted">最大產業</span><b>{_text(name)}</b></div>
            <strong>{float(weight):.0f}%</strong>
            {_weight_bar(weight, f"產業權重 {float(weight):.0f}%")}
          </div>''')

    best = detail.get("best_two")
    if not isinstance(best, list):
        best = detail.get("best_three")
    if not isinstance(best, list):
        best = [detail["best"]] if detail.get("best") else []
    performers = []
    for rank, holding in enumerate(best[:2], 1):
        if not isinstance(holding, dict) or holding.get("ret") is None:
            continue
        performers.append(f'''
          <li><span class="lb-place">{rank}</span>
            <b>{_text(holding["name"])} <small>{_text(holding["code"])}</small></b>
            {_performance(holding["ret"])}
          </li>''')
    best_html = (f'<h4>加入後表現最佳</h4><ol class="lb-performers">{"".join(performers)}</ol>'
                 if performers else "")
    return f'''<section class="lb-detail-section"><h3>持股分析</h3>
      <div class="lb-profile">{"".join(profile)}</div>{best_html}</section>'''


def _trade_row(trade):
    sell_date = _text(trade.get("sell_date"))
    buy_date = _text(trade.get("buy_date"))
    buy_meta = []
    for key, label, spec in (("buy_rank", "排名 #", ".0f"), ("buy_score", "分數 ", ".1f")):
        value = _number(trade.get(key), spec)
        if value != "—":
            buy_meta.append(label + value)
    buy_reason = "・".join([_text(trade.get("buy_reason") or "—"), *buy_meta])
    stock = _text(trade.get("name") or trade.get("code") or "—")
    code = _text(trade.get("code") or "")
    return f'''
      <details class="lb-trade">
        <summary class="lb-trade-summary">
          <span><b>{stock} <small>{code}</small></b><small>賣出 {sell_date}</small></span>
          {_performance(trade.get("return_pct"), 2)}<span class="lb-chevron" aria-hidden="true"></span>
        </summary>
        <div class="lb-trade-body">
          <div class="lb-trade-prices">
            <div><small>買入 · {buy_date}</small><b>{_number(trade.get("buy_price"), ",.2f")}</b></div>
            <div><small>賣出 · {sell_date}</small><b>{_number(trade.get("sell_price"), ",.2f")}</b></div>
          </div>
          <p class="lb-muted">持有 {int(trade.get("hold_days") or 0)} 日</p>
          <dl class="lb-trade-reasons"><dt>買入原因</dt><dd>{buy_reason}</dd>
            <dt>換股／賣出原因</dt><dd>{_text(trade.get("exit_reason") or "—")}</dd></dl>
        </div>
      </details>'''


def render_strategy_details(row, default_capital, stop_loss):
    holdings = row.get("bot_holdings") or []
    if row.get("bot_mode") == "yaochi_00981a":
        price = _number(holdings[0].get("etf_latest_price") if holdings else None, ",.2f")
        return f'''<section class="lb-detail-section">
          <h3>00981A 績效對照</h3>
          <div class="lb-profile-row"><div><span class="lb-muted">配置</span><b>主動統一台股增長</b></div><strong>100%</strong>{_weight_bar(100, "配置 100%")}</div>
          <p class="lb-muted">最新可得價格 {price} · 績效採 ETF 還原價格計算，與經理人個人交易無關。</p>
        </section>'''

    cash = float(row.get("cash_pct") or 0)
    invested = float(row.get("invested_pct") or 0)
    asset = _number(row.get("virtual_asset"), ",.0f")
    capital = _number(row.get("initial_capital") or default_capital, ",.0f")
    held = []
    for holding in holdings:
        code = _text(holding["code"])
        name = _text(holding.get("name") or holding["code"])
        left = int(holding.get("days_left") or 0)
        term = f"還有 {left} 個交易日" if left > 0 else "已到期"
        purchases = int(holding.get("lots") or 1)
        held.append(f'''<tr><th scope="row"><b>{name} <small>{code}</small></b>
          <small>{purchases} 次買進 · {term}</small></th>
          <td>{_number(holding.get("weight"), ".1f", "%")}</td>
          <td>{_performance(holding.get("pct"))}</td></tr>''')
    if cash > 0.05:
        held.append(f'<tr><th scope="row">現金</th><td>{cash:.1f}%</td><td>—</td></tr>')
    holdings_html = (f'''<table class="lb-holdings"><thead><tr>
      <th scope="col">標的</th><th scope="col">權重</th><th scope="col">報酬</th>
      </tr></thead><tbody>{"".join(held)}</tbody></table>'''
        if held else '<p class="lb-muted">目前無持倉</p>')

    trades = sorted(row.get("bot_history") or [], key=lambda trade: tuple(
        str(trade.get(key) or "") for key in ("sell_date", "buy_date", "code")), reverse=True)
    recent = "".join(_trade_row(trade) for trade in trades[:5])
    earlier = "".join(_trade_row(trade) for trade in trades[5:])
    if earlier:
        recent += (f'<details class="lb-subsection"><summary>查看較早的 {len(trades)-5} 筆</summary>'
                   f'{earlier}</details>')
    return f'''
      <section class="lb-detail-section lb-strategy">
        <h3>策略實驗 · D 方案</h3>
        <div class="lb-asset-line"><div><small>目前虛擬資產</small><b>NT$ {asset}</b></div>
          <div><small>累積報酬</small>{_performance(row.get("ret"), 2)}</div></div>
        <p class="lb-muted">固定虛擬本金 NT$ {capital}</p>
        {_weight_bar(invested, f"股票 {invested:.0f}%，現金 {cash:.0f}%")}
        <div class="lb-allocation-label"><span>股票 {invested:.0f}%</span><span>現金 {cash:.0f}%</span></div>
        <details class="lb-subsection"><summary>查看策略規則</summary>
          <p>{_text(row.get("bot_rule") or "")}</p>
          <p>虛擬本金固定。跌幅達 {stop_loss:.0f}% 停損。5 檔時每檔 20%，6～10 檔等權配置，不足 5 檔時保留現金。模擬未包含滑價與零股限制。</p>
        </details>
      </section>
      <section class="lb-detail-section lb-holdings-section"><h3>目前持股 <small>{len(holdings)} 檔</small></h3>{holdings_html}</section>
      <section class="lb-detail-section">
        <details class="lb-subsection lb-history"><summary>歷史操作 <small>{len(trades)} 筆</small></summary>
          {recent or '<p class="lb-muted">尚無已完成的交易</p>'}
        </details>
      </section>'''
