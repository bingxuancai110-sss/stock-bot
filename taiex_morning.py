"""Read-only premarket recap of the existing per-user position-size reminder state."""
from datetime import date, timedelta
from html import escape
import json
import math

from taiex_cycle import price_lines

COLORS = {"reduce":"#B53535", "refill":"#167451",
          "neutral":"#214B5B", "unavailable":"#7A6544"}


def unavailable(detail="最近收盤的加減碼訊號尚未確認，不能判定為無訊號。"):
    return {"kind":"unavailable", "title":"加減碼資料待更新", "lines":[detail]}


def summarize(state, today, calendar):
    if not isinstance(state, dict) or state.get("rule") != "ab1":
        return unavailable("提醒已開啟，等待第一筆完成的收盤分析；不補發舊走勢。")
    day = date.fromisoformat(state["as_of"])
    expected = today - timedelta(days=1)
    for _ in range(30):
        if calendar(expected):break
        expected -= timedelta(days=1)
    else:
        return unavailable("交易日資訊不足，尚未確認最近收盤訊號。")
    row = state.get("row") or {}
    if day < expected or day > today or row.get("date") != day.isoformat():
        return unavailable(f"目前僅有 {day.isoformat()} 的紀錄；最近交易日狀態尚待確認。")
    numbers = [row.get(k) for k in ("close", "a_price", "b_price")]
    if any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or v<=0 for v in numbers):
        return unavailable("收盤資料不足，未產生推測訊號。")
    if row.get("target_pct") not in {0,50,100}:
        return unavailable("策略資料不完整，未推測配置比例。")
    result = {"kind":"neutral", "title":"大盤加減碼｜未有新訊號", "as_of":day.isoformat(),
              "close":row["close"], "target_pct":row["target_pct"],
              "lines":[f"加權收盤 {row['close']:,.2f} · 策略股票配置 {row['target_pct']}%"]}
    event = next((e for e in state.get("events", []) if e.get("date") == day.isoformat()), None)
    if event:
        if event.get("kind") not in {"reduce","refill"} or not event.get("next_day"):
            return unavailable("策略事件資料不完整，未推測執行比例或日期。")
        down = event["kind"] == "reduce"
        result.update(kind=event["kind"], title="大盤加減碼｜" + ("減碼" if down else "加碼"))
        target_day = str(event["next_day"])
        when = "今日收盤" if target_day==today.isoformat() and calendar(today) else target_day+" 收盤"
        result["lines"].append(f"{when}策略目標：股票配置{'降至' if down else '補至'} {row['target_pct']}%。")
    result["lines"].extend(price_lines(row))
    result["source"] = state.get("source") or "已保存的收盤分析"
    return result


def read_brief(connect, release, user_id, today, calendar):
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout=5000")
            cur.execute("""SELECT s.payload FROM taiex_reduction_subscriptions u
                LEFT JOIN taiex_reduction_user_state s ON s.user_id=u.user_id
                WHERE u.user_id=%s AND u.enabled=TRUE AND u.approved=TRUE""", (user_id,))
            row=cur.fetchone()
        conn.commit()
        if not row:return None
        state=json.loads(row[0]) if isinstance(row[0],str) else row[0]
        return summarize(state,today,calendar)
    except Exception:
        conn.rollback()
        raise
    finally:
        release(conn)


def lines(brief):
    if not brief:return []
    return [brief["title"]] + (["資料日："+brief["as_of"]] if brief.get("as_of") else []) + brief["lines"] + (["來源："+brief["source"]] if brief.get("source") else []) + ["收盤訊號摘要；僅提醒，不會自動交易。"]


def flex(brief):
    if not brief:return None
    color=COLORS[brief["kind"]]
    kind=brief["kind"]
    status={"neutral":"無新訊號", "reduce":"減碼", "refill":"加碼", "unavailable":"待更新"}[kind]
    def text(value,size="xs",tone="#68747F",bold=False,**extra):
        return dict(type="text",text=value,size=size,color=tone,wrap=True,
                    weight="bold" if bold else "regular",**extra)
    content=[{"type":"box","layout":"horizontal","alignItems":"center","spacing":"sm",
              "contents":[text("大盤加減碼","xxs","#7D8790",False,flex=1),
                          text(brief.get("as_of", "收盤資料未確認"),"xxs","#7D8790",align="end",flex=1)]},
             text(status,"lg",color,True,margin="sm")]
    has_metrics=(isinstance(brief.get("close"),(int,float)) and math.isfinite(brief["close"])
                 and brief["close"]>0 and brief.get("target_pct") in {0,50,100})
    if has_metrics:
        content.append({"type":"box","layout":"horizontal","margin":"md","spacing":"md",
                        "contents":[{"type":"box","layout":"vertical","flex":1,"spacing":"xs",
                                     "contents":[text(label,"xxs"),text(value,"sm","#40515E",True)]}
                                    for label,value in (("加權收盤",f"{brief['close']:,.2f}"),
                                                        ("策略股票配置",f"{brief['target_pct']}%"))]})
    # The close and allocation live above in two columns; keep the action and trigger prices.
    details=brief["lines"][1:] if has_metrics else brief["lines"]
    for i,line in enumerate(details):
        content.append(text(line,"sm" if kind in {"reduce","refill"} else "xs",color if kind in {"reduce","refill"} else "#68747F",
                            kind in {"reduce","refill"} and i==0,margin="md" if i==0 else "sm"))
    source=brief.get("source","")
    source="TWSE 官方收盤" if "TWSE" in source else source
    footer=(source+" · " if source else "")+"僅提醒，不自動交易"
    content.append(text(footer,"xxs","#87919A",margin="sm"))
    content.append({"type":"separator","margin":"lg","color":"#E9ECEF"})
    return {"type":"box","layout":"vertical","margin":"lg",
            "paddingTop":"4px","paddingBottom":"4px","contents":content}


def html(brief):
    if not brief:return ""
    content=lines(brief);color=COLORS[brief["kind"]]
    return (f'<section class="card premarket-ma20" aria-label="大盤加減碼摘要" style="border-left:4px solid {color}">'
            f'<h2 style="color:{color}">{escape(content[0])}</h2>'
            +''.join('<p>'+escape(line)+'</p>' for line in content[1:])+'</section>')
