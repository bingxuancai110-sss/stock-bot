"""LINE 公開指令「秉軒持股／操作日報」的合併長圖卡（持股配置在上、操作日報在下）。

版面是 PR 509 改版前的樣子；報價沿用 line_messages._line_portfolio_quotes。
"""
import time
from line_holdings_layout import render_holdings
from line_messages import _line_portfolio_quotes
from linebot.models import FlexSendMessage
from position_history import _position_change_journal_status
from position_records import (
    _filter_voided_same_day_logs, _position_change_date, enrich_position_change_logs, get_position_change_logs,
)
from positions_store import get_positions, merge_positions
from stock_quotes import get_realtime_stocks_bulk, short_company_name, stock_display_name
from tw_calendar import taiwan_today
from user_accounts import get_portfolio_cash


def _line_hidden_holdings_flex(user_id, positions=None, prices=None, cash_amount=0.0):
    """隱藏指令：依持股比例由高到低顯示配置長條與最近交易日漲幅；不顯示金額。"""
    positions = (merge_positions(get_positions(user_id)) if positions is None else positions)
    if not positions and not cash_amount:
        return FlexSendMessage(alt_text="秉軒持股", contents={"type":"bubble","body":{"type":"box","layout":"vertical","contents":[{"type":"text","text":"目前沒有持股資料","weight":"bold","size":"lg"},{"type":"text","text":"請先在網頁持股頁新增持股。","size":"sm","color":"#667085","wrap":True,"margin":"md"}]}})
    codes=[str(x.get("code") or "").strip() for x in positions if x.get("code")]
    # This is a LINE report on the small single-instance Render service; cap
    # its fan-out so a holdings query does not open eight concurrent fetches.
    if prices is None:
        prices=get_realtime_stocks_bulk(codes,workers=3,rng="1d",request_timeout=5) or {}
    staged=[]; total_market=0.0; priced_position_count=0
    for pos in positions:
        code=str(pos.get("code") or "").strip(); shares=float(pos.get("shares") or 0); q=prices.get(code) or {}
        try: price=float(q.get("close") or q.get("price") or 0)
        except (TypeError,ValueError): price=0
        market=price*shares if shares > 0 and 0 < price < float("inf") else 0
        if market > 0:
            priced_position_count += 1
            total_market += market
        staged.append((pos,price,market,q))
    positive_positions = sum(1 for pos in positions if float(pos.get("shares") or 0) > 0)
    total_assets = total_market + (cash_amount or 0)
    weights_complete = cash_amount is not None and positive_positions == priced_position_count and total_assets > 0
    rows=[]
    for pos,price,market,q in staged:
        code=str(pos.get("code") or "").strip()
        weight=market/total_assets*100 if weights_complete else None
        # 休市時沿用最新交易日的日漲跌，並把資料日期標出來，不冒稱為今日變化。
        today_pct=None
        for key in ("pct","change_pct","pct_change","changePercent","percent","regularMarketChangePercent","today_change_pct","daily_change_pct"):
            try:
                if q.get(key) is not None:
                    today_pct=float(q.get(key)); break
            except (TypeError,ValueError):
                pass
        observed_raw = str(q.get("close_date") or "").strip()
        observed_day = observed_raw.replace("-", "").replace("/", "")[:8]
        current_day = taiwan_today().strftime("%Y%m%d")
        if len(observed_day) != 8 or not observed_day.isdigit() or observed_day > current_day:
            today_pct = None
            observed_day = ""
        pct_label = "今日漲跌" if observed_day == current_day else "最近交易日漲跌"
        pct_date = (f"{observed_day[:4]}-{observed_day[4:6]}-{observed_day[6:8]}"
                    if observed_day and observed_day != current_day and today_pct is not None else None)
        name=short_company_name(stock_display_name(code,None,q.get("name")))
        quote_note = str(q.get("updated_at") or q.get("trade_at") or
                         (f"{observed_day[:4]}-{observed_day[4:6]}-{observed_day[6:8]}" if observed_day else "行情時間未提供"))
        quote_note += " · " + str(q.get("source") or "最近可用行情")
        limit_state = None
        if today_pct is not None:
            try:
                upper = float(q.get("limit_up") or 0)
                lower = float(q.get("limit_down") or 0)
                if 0 < lower < upper:
                    if abs(price - upper) < 0.001:
                        limit_state = "漲停"
                    elif abs(price - lower) < 0.001:
                        limit_state = "跌停"
            except (TypeError, ValueError):
                pass
        rows.append((name,code,weight,today_pct,quote_note,limit_state,pct_label,pct_date))
    rows.append(("現金", "cash", cash_amount / total_assets * 100 if weights_complete else None,
                 None, "", None))
    rows.sort(key=lambda r:(r[2] is not None, r[2] or 0), reverse=True)
    contents = render_holdings(rows)
    return FlexSendMessage(alt_text="秉軒持股配置比例",contents={"type":"bubble","size":"mega","body":{"type":"box","layout":"vertical","paddingAll":"18px","contents":contents[:48]}})


def _line_hidden_combined_portfolio_flex(user_id):
    """單一隱藏指令：上半部顯示持股配置，下半部接續最近交易日操作日報。"""
    started = time.monotonic()
    print("🧭 LINE 持股報告階段=開始", flush=True)
    positions = merge_positions(get_positions(user_id))
    print("🧭 LINE 持股報告階段=持股讀取完成 檔數=%s" % len(positions), flush=True)
    prices = _line_portfolio_quotes(user_id, positions) if positions else {}
    print("🧭 LINE 持股報告階段=持股行情完成 耗時=%.1fs" % (time.monotonic()-started), flush=True)
    cash_amount = get_portfolio_cash(user_id)
    holdings_msg = _line_hidden_holdings_flex(user_id, positions=positions, prices=prices, cash_amount=cash_amount)
    report_msg = _line_hidden_operation_report(user_id, positions=positions, price_map=prices, cash_amount=cash_amount)
    print("🧭 LINE 持股報告階段=日報完成 總耗時=%.1fs" % (time.monotonic()-started), flush=True)
    # line-bot-sdk v3 的 FlexSendMessage.contents 通常是 FlexContainer 物件，
    # 不是 dict。先轉成 JSON dict 再合併；否則 isinstance(dict) 判斷失敗，
    # 持股與日報內容都會被丟掉，最後只剩「近期操作日報」標題。
    def _flex_container_to_dict(value):
        if isinstance(value, dict):
            return value
        if value is None:
            return {}
        for method_name in ("as_json_dict", "to_dict"):
            method = getattr(value, method_name, None)
            if callable(method):
                try:
                    converted = method()
                    if isinstance(converted, dict):
                        return converted
                except Exception:
                    pass
        try:
            import json
            if hasattr(value, "model_dump"):
                converted = value.model_dump(mode="json", exclude_none=True)
                if isinstance(converted, dict):
                    return converted
            if hasattr(value, "dict"):
                converted = value.dict(exclude_none=True)
                if isinstance(converted, dict):
                    return converted
            converted = json.loads(json.dumps(value, default=lambda obj: obj.as_json_dict()))
            return converted if isinstance(converted, dict) else {}
        except Exception as exc:
            print(f"⚠️ Flex 合併內容轉換失敗：{type(value).__name__}: {exc}")
            return {}

    holdings_bubble = _flex_container_to_dict(getattr(holdings_msg, "contents", None))
    report_bubble = _flex_container_to_dict(getattr(report_msg, "contents", None))
    holdings_body = holdings_bubble.get("body", {}) if isinstance(holdings_bubble, dict) else {}
    report_body = report_bubble.get("body", {}) if isinstance(report_bubble, dict) else {}
    holdings_contents = list(holdings_body.get("contents", []) or [])
    report_contents = list(report_body.get("contents", []) or [])

    # 組成一張長圖卡：先持股、再操作日報，不再分兩次輸入指令。
    # Flex body 的 contents 有數量限制，因此優先保留持股摘要與日報標題/欄位，
    # 若內容過長則截斷日報最末端，不影響前面的持股配置。
    contents = holdings_contents + [
        {"type": "separator", "margin": "xl", "color": "#DDE5ED"},
        {"type": "text", "text": "近期操作日報", "size": "xl", "weight": "bold", "color": "#203449", "margin": "xl"},
    ]
    # 日報本身已包含標題與日期；避免重複標題，只保留日期及下方表格內容。
    report_contents = [x for x in report_contents if not (x.get("type") == "text" and x.get("text") == "操作日報")]
    contents.extend(report_contents)
    contents = contents[:48]
    return FlexSendMessage(
        alt_text="高雄許光漢持股與操作日報",
        contents={"type": "bubble", "size": "giga", "body": {"type": "box", "layout": "vertical", "paddingAll": "14px", "spacing": "none", "contents": contents}},
    )


def _line_hidden_operation_report(user_id, positions=None, price_map=None, cash_amount=0.0):
    """隱藏指令：以網站操作日報下半部為模板，只顯示最近一個交易日，不顯示金額與說明文字；狀態標籤使用合法 Flex box 容器。"""
    positions = merge_positions(get_positions(user_id)) if positions is None else positions
    price_map = dict(price_map or {})
    held_value = 0.0
    weights_complete = cash_amount is not None
    for position in positions:
        shares = float(position.get("shares") or 0)
        if shares <= 0:
            continue
        quote = price_map.get(position.get("code")) or {}
        try:
            price = float(quote.get("close") or quote.get("price") or 0)
        except (TypeError, ValueError):
            price = 0
        if not 0 < price < float("inf"):
            weights_complete = False
            break
        held_value += price * shares
    total_assets = held_value + (cash_amount or 0) if weights_complete else 0.0
    logs = _filter_voided_same_day_logs(get_position_change_logs(user_id, limit=100) or [])
    if not logs:
        return FlexSendMessage(alt_text="秉軒操作日報", contents={"type":"bubble","size":"mega","body":{"type":"box","layout":"vertical","paddingAll":"16px","contents":[{"type":"text","text":"操作日報","size":"xl","weight":"bold","color":"#203449"},{"type":"text","text":"目前沒有操作紀錄。","size":"sm","color":"#667085","margin":"md"}]}})

    # 日報只取「最近一個確實有有效操作」的日期：若今天沒有任何有效操作，
    # 自動往前找上一個有操作的交易日，不顯示空白的當日區塊，也不硬顯示今天日期。
    # 過濾掉日期無效、股數變動為 0、或不是加減碼的殘留日誌後，再挑最新日期。
    dated = []
    for item in logs:
        trade_day = _position_change_date(item.get("trade_date"))
        action = str(item.get("action") or "").strip()
        try:
            delta = int(float(item.get("shares_delta") or 0))
        except (TypeError, ValueError):
            delta = 0
        if trade_day is None or delta == 0 or action not in {"add", "reduce"}:
            continue
        dated.append((trade_day, item))
    valid_dates = [trade_day for trade_day, _ in dated]
    latest_day = max(valid_dates) if valid_dates else None
    logs = [item for trade_day, item in dated if trade_day == latest_day] if latest_day else []
    if not logs:
        return FlexSendMessage(
            alt_text="近期操作日報",
            contents={"type":"bubble","size":"mega","body":{"type":"box","layout":"vertical","paddingAll":"16px","contents":[
                {"type":"text","text":"近期操作日報","size":"xl","weight":"bold","color":"#203449"},
                {"type":"text","text":"目前沒有有效的持股操作紀錄。","size":"sm","color":"#667085","margin":"md","wrap":True}
            ]}}
        )

    try:
        codes = sorted({str(x.get("code") or "").strip() for x in positions + logs if x.get("code")})
        def _has_close(quote):
            try:
                return isinstance(quote, dict) and float(quote.get("close") or quote.get("price") or 0) > 0
            except (TypeError, ValueError):
                return False
        missing_codes = [code for code in codes if not _has_close(price_map.get(code))]
        if missing_codes:
            print("⚠️ LINE 操作日報行情快照缺漏 %s 檔；略過逐檔補抓" % (
                len(missing_codes)), flush=True)
        enriched = enrich_position_change_logs(logs, positions, price_map, total_assets)
        # LINE 日報與網頁一致：同一交易日、同一股票的多筆原始操作合併成一列。
        # 例如同一天「新增 +1」和「加碼 +1」合併為「新增」一列，而不是重複顯示。
        merged_by_code = {}
        for entry in sorted(enriched, key=lambda x: int(x.get("id") or 0)):
            code = str(entry.get("code") or "").strip()
            if not code:
                continue
            delta = int(float(entry.get("shares_delta") or 0))
            if code not in merged_by_code:
                merged = dict(entry)
                merged["shares_delta"] = delta
                merged["_first_before"] = entry.get("shares_before")
                merged["_last_after"] = entry.get("shares_after")
                merged["_first_id"] = int(entry.get("id") or 0)
                merged["_event_weight_known"] = entry.get("event_weight") is not None
                merged["_event_weight_sum"] = float(entry.get("event_weight")) if entry.get("event_weight") is not None else 0.0
                merged_by_code[code] = merged
            else:
                merged = merged_by_code[code]
                merged["shares_delta"] = int(merged.get("shares_delta") or 0) + delta
                merged["_last_after"] = entry.get("shares_after", merged.get("_last_after"))
                if entry.get("event_weight") is None:
                    merged["_event_weight_known"] = False
                else:
                    merged["_event_weight_sum"] += float(entry.get("event_weight"))
                # 同一股票合併後的變動幅度，以當日第一筆操作前持股為基準。
                merged["trade_price"] = entry.get("trade_price", merged.get("trade_price"))
        merged_enriched = []
        for code, merged in merged_by_code.items():
            net_delta = int(merged.get("shares_delta") or 0)
            before = int(merged.get("_first_before") or 0)
            after = max(0, int(merged.get("_last_after") or 0))
            merged["shares_before"] = before
            merged["shares_after"] = after
            merged["change_pct"] = (net_delta / before * 100) if before > 0 else None
            merged["event_weight"] = (merged.get("_event_weight_sum")
                                       if merged.get("_event_weight_known") else None)
            merged["action"] = "add" if net_delta > 0 else "reduce" if net_delta < 0 else merged.get("action")
            merged["id"] = merged.get("_first_id")
            for internal_key in ("_first_before", "_last_after", "_first_id", "_event_weight_sum", "_event_weight_known"):
                merged.pop(internal_key, None)
            if net_delta != 0:
                merged_enriched.append(merged)
        enriched = merged_enriched
    except Exception as exc:
        print(f"⚠️ 隱藏操作日報整理失敗：{exc}")
        enriched, price_map = logs, {}

    palette = {"加碼": ("#D93025", "#FDECEA"), "減碼": ("#18845B", "#E7F5EE"), "刪除": ("#667085", "#EEF1F5"), "新增": ("#376A9B", "#EAF2F8")}
    day_text = latest_day.strftime("%Y/%m/%d") if latest_day else "最近交易日"
    navy, muted, line, pale = "#203449", "#5B7085", "#DDE5ED", "#F4F7FB"
    body = [
        {"type":"text","text":"操作日報","size":"xl","weight":"bold","color":navy},
        {"type":"text","text":day_text,"size":"md","weight":"bold","color":"#2D6F9F","margin":"sm"},
        {"type":"separator","margin":"md","color":"#E5EAF0"},
        {"type":"box","layout":"horizontal","paddingAll":"9px","backgroundColor":"#F7F9FC","contents":[
            {"type":"text","text":"標的","size":"xs","weight":"bold","color":muted,"flex":3,"wrap":True},
            {"type":"text","text":"狀態","size":"xs","weight":"bold","color":muted,"align":"center","flex":1,"wrap":True},
            {"type":"text","text":"持股變動","size":"xs","weight":"bold","color":muted,"align":"center","flex":2,"wrap":True},
            {"type":"text","text":"持股變動幅度","size":"xs","weight":"bold","color":muted,"align":"center","flex":2,"wrap":True},
            {"type":"text","text":"目前權重\n權重變動","size":"xs","weight":"bold","color":muted,"align":"end","flex":2,"wrap":True}
        ]},
        {"type":"separator","color":"#E5EAF0"}
    ]

    # 和網站一樣依操作狀態分組，分組標題帶筆數；不顯示成交價、成本或任何金額。
    grouped = []
    for label in ("加碼", "減碼", "刪除", "新增"):
        group_items = []
        for item in enriched:
            status, _ = _position_change_journal_status(item)
            if status == label:
                group_items.append(item)
        if group_items:
            grouped.append((label, group_items))

    for label, group_items in grouped:
        state_color, state_bg = palette.get(label, ("#376A9B", "#EAF2F8"))
        # 四種操作分類都使用各自狀態色的淡底：加碼淡紅、減碼淡綠、刪除淡灰、新增淡藍。
        # 與下方狀態標籤共用同一組 palette，避免只有加碼有底色。
        group_bg = state_bg
        body.append({"type":"box","layout":"horizontal","paddingAll":"10px","backgroundColor":group_bg,"margin":"none","contents":[
            {"type":"text","text":label,"size":"md","weight":"bold","color":state_color,"flex":0},
            {"type":"text","text":f"{len(group_items)} 檔","size":"sm","weight":"bold","color":muted,"margin":"md","flex":1}
        ]})
        body.append({"type":"separator","color":"#E1E7EE"})
        for item in sorted(group_items, key=lambda row: row.get("current_weight") or 0, reverse=True):
            code = str(item.get("code") or "").strip()
            status, _ = _position_change_journal_status(item)
            delta = item.get("shares_delta")
            try:
                delta_num = int(delta)
                delta_text = "…"
            except (TypeError, ValueError):
                delta_num, delta_text = None, "…"
            # LINE 操作日報依使用者要求不顯示實際股數，也不顯示操作前後股數。
            share_detail = ""
            ratio = item.get("change_pct")
            try:
                ratio_text = ("100.00%" if status == "新增" else f"{float(ratio):+.2f}%") if ratio is not None or status == "新增" else "—"
            except (TypeError, ValueError):
                ratio_text = "—"
            weight = item.get("current_weight")
            try:
                weight_text = f"{float(weight):.2f}%" if weight is not None else "待確認"
            except (TypeError, ValueError):
                weight_text = "待確認"
            event_weight = item.get("event_weight")
            try:
                event_weight_num = float(event_weight) if event_weight is not None else None
                event_weight_text = f"{event_weight_num:+.2f}%" if event_weight_num is not None else "待確認"
            except (TypeError, ValueError):
                event_weight_num, event_weight_text = None, "待確認"
            name = short_company_name(stock_display_name(code, None, (price_map.get(code) or {}).get("name")))
            delta_color = "#D93025" if delta_num is not None and delta_num > 0 else "#18845B" if delta_num is not None and delta_num < 0 else navy
            event_color = "#D93025" if event_weight_num is not None and event_weight_num > 0 else "#18845B" if event_weight_num is not None and event_weight_num < 0 else muted
            left_contents = [
                {"type":"text","text":name,"size":"sm","weight":"bold","color":navy,"wrap":True},
                {"type":"text","text":code,"size":"xs","color":muted,"margin":"xs"}
            ]
            # LINE Flex Message 的 text 元件不支援 backgroundColor / paddingAll / cornerRadius。
            # 將狀態文字包在 box 容器，避免整張 Flex 因不合法屬性被 LINE API 拒絕。
            status_cell = {"type":"box","layout":"vertical","backgroundColor":state_bg,"cornerRadius":"8px","paddingAll":"4px","contents":[{"type":"text","text":status,"size":"xs","weight":"bold","color":state_color,"align":"center","wrap":True}]}
            delta_contents = [{"type":"text","text":delta_text,"size":"sm","weight":"bold","color":delta_color,"align":"center","wrap":True}]
            if share_detail:
                delta_contents.append({"type":"text","text":share_detail,"size":"xxs","color":muted,"align":"center","wrap":True,"margin":"xs"})
            body.append({"type":"box","layout":"horizontal","paddingAll":"10px","spacing":"xs","backgroundColor":"#FFFFFF","contents":[
                {"type":"box","layout":"vertical","flex":3,"contents":left_contents},
                {"type":"box","layout":"vertical","flex":1,"contents":[status_cell]},
                {"type":"box","layout":"vertical","flex":2,"contents":delta_contents},
                {"type":"box","layout":"vertical","flex":2,"contents":[{"type":"text","text":ratio_text,"size":"sm","weight":"bold","color":navy,"align":"center","wrap":True}]},
                {"type":"box","layout":"vertical","flex":2,"contents":[
                    {"type":"text","text":weight_text,"size":"sm","weight":"bold","color":navy,"align":"end","wrap":True},
                    {"type":"text","text":event_weight_text,"size":"xs","weight":"bold","color":event_color,"align":"end","wrap":True,"margin":"xs"}
                ]}
            ]})
            body.append({"type":"separator","color":line})

    return FlexSendMessage(alt_text="秉軒操作日報", contents={"type":"bubble","size":"giga","body":{"type":"box","layout":"vertical","paddingAll":"12px","spacing":"none","contents":body[:48]}})
