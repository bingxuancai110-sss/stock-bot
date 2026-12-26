from copy import deepcopy
from datetime import date, datetime
import json
import re
from unittest.mock import MagicMock, Mock

import pytest
from taiex_cycle import change_event
from taiex_morning import summarize, read_brief, html, lines

CALENDAR=lambda day:day.weekday()<5


def state(day='2026-11-12', before=100, after=50, next_day='2026-11-13'):
    row=dict(date=day,close=91.0,a_in=after>=50,b_in=after==100,target_pct=after,a_price=95.5,b_price=90.0)
    event=change_event({**row,'target_pct':before,'a_in':before>=50,'b_in':before==100},row,next_day)
    return dict(rule='ab1',as_of=day,row=row,events=[event] if event else [],source='TWSE official test fixture')

def reduction():return state()


def test_reduction_names_today_close_and_strategy_target_only():
    value=reduction();before=deepcopy(value)
    brief=summarize(value,date(2026,11,13),CALENDAR)
    text='\n'.join(lines(brief))
    assert brief['kind']=='reduce' and '今日收盤策略目標：股票配置降至 50%' in text
    assert 'A 半' in text and 'B 半' in text and value==before


def test_refill_and_quiet_day():
    brief=summarize(state(before=50,after=100),date(2026,11,13),CALENDAR)
    assert brief['kind']=='refill' and '補至 100%' in '\n'.join(lines(brief))
    brief=summarize(state(before=50,after=50),date(2026,11,13),CALENDAR)
    text='\n'.join(lines(brief))
    assert brief['kind']=='neutral' and '策略股票配置 50%' in text and '今日收盤策略目標' not in text


def test_old_rule_state_waits_for_the_new_analysis():
    brief=summarize({'as_of':'2026-11-12','streak':3},date(2026,11,13),CALENDAR)
    assert brief['kind']=='unavailable' and '等待第一筆' in '\n'.join(lines(brief))


def test_stale_or_missing_data_never_claims_no_new_signal_or_today_execution():
    brief=summarize(reduction(),date(2026,11,17),CALENDAR)
    text='\n'.join(lines(brief))
    assert brief['kind']=='unavailable' and '待更新' in text
    assert '今日收盤' not in text and '未有新訊號' not in text
    assert summarize(None,date(2026,11,13),CALENDAR)['kind']=='unavailable'
    value=reduction();value['row']['close']=float('nan')
    assert summarize(value,date(2026,11,13),CALENDAR)['kind']=='unavailable'


def test_weekend_uses_last_trading_close_not_calendar_yesterday():
    value=state(day='2026-11-13',next_day='2026-11-16')
    for today in (date(2026,11,14),date(2026,11,16)):
        assert summarize(value,today,CALENDAR)['kind']=='reduce'


def test_reader_is_approved_enabled_user_scoped_and_read_only():
    conn=MagicMock();cur=conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value=(reduction(),);release=Mock()
    assert read_brief(lambda:conn,release,'owner',date(2026,11,13),CALENDAR)['kind']=='reduce'
    sql,params=cur.execute.call_args.args
    assert params==('owner',) and 'enabled=TRUE' in sql and 'approved=TRUE' in sql
    assert all(not re.search(r'\b(INSERT|UPDATE|DELETE|CREATE)\b',c.args[0]) for c in cur.execute.call_args_list)
    conn.commit.assert_called_once();release.assert_called_once_with(conn)
    cur.fetchone.return_value=None
    assert read_brief(lambda:conn,release,'visitor',date(2026,11,13),CALENDAR) is None


def test_html_is_safe_and_the_line_card_gets_one_short_price_line():
    brief=summarize(reduction(),date(2026,11,13),CALENDAR)
    assert brief['prices']=='跌破 96 減碼　站回 90 加碼'
    brief['source']='<script>bad</script>'
    assert '<script>' not in html(brief) and '&lt;script&gt;' in html(brief)
    assert html(None)==''


def morning_card(brief):
    """盤前卡：回傳 (通知列文字, 卡片 JSON)。"""
    from main_function_loader import functions_tree
    import line_cards
    ns=dict(line_cards=line_cards,_morning_macro_data=lambda:[dict(label='費城半導體',close=7000.0,pct=1.25)],
        fetch_taifex_night_summary=lambda:None,_line_number=lambda value:value,_morning_ma20_brief=Mock(return_value=brief),
        _line_today_events=lambda uid:['21:30　美國 CPI'],_line_us_stocks=lambda:[],taiwan_now=lambda:datetime(2026,11,13,8,0),
        _line_feature_web_url=lambda *args:'https://example.test/premarket',_line_try=lambda label,job,default=None:job(),
        _line_card=lambda alt,card:(alt,json.dumps(card,ensure_ascii=False)))
    exec(compile(functions_tree({'build_morning_push_message'}),'morning','exec'),ns)
    result=ns['build_morning_push_message']('owner')
    ns['_morning_ma20_brief'].assert_called_once_with('owner')
    return result


def test_morning_card_shows_the_strategy_target_only_to_subscribers():
    alt,card=morning_card(summarize(reduction(),date(2026,11,13),CALENDAR))
    assert '減碼到 50%' in card and '站回 90 加碼' in card and '費城半導體' in alt and '21:30　美國 CPI' in card
    assert '大盤加減碼' not in morning_card(None)[1]


def test_morning_card_never_guesses_a_target_when_the_signal_is_missing():
    card=morning_card(summarize(None,date(2026,11,13),CALENDAR))[1]
    assert '待更新' in card and '0%' not in card
