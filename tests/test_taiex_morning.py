import ast
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from taiex_cycle import change_event
from taiex_morning import summarize, read_brief, flex, html, lines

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


def test_card_and_html_are_safe_and_clearly_identify_summary():
    brief=summarize(reduction(),date(2026,11,13),CALENDAR)
    brief['source']='<script>bad</script>'
    card=flex(brief)
    assert card['type']=='box' and '僅提醒，不自動交易' in json.dumps(card,ensure_ascii=False)
    assert '<script>' not in html(brief) and '&lt;script&gt;' in html(brief)
    assert flex(None) is None and html(None)==''


def test_compact_card_separates_status_metrics_and_action():
    card=flex(summarize(reduction(),date(2026,11,13),CALENDAR))
    header=card['contents'][0]
    assert header['layout']=='horizontal'
    assert header['contents'][0]['text']=='大盤加減碼'
    assert header['contents'][1]['text']=='2026-11-12'
    assert card['contents'][1]['text']=='減碼' and card['contents'][1]['size']=='lg'
    assert not any(k in card for k in ('borderWidth','backgroundColor','cornerRadius','paddingAll'))
    metrics=card['contents'][2]
    assert metrics['layout']=='horizontal' and len(metrics['contents'])==2
    raw=json.dumps(card,ensure_ascii=False)
    assert '今日收盤策略目標：股票配置降至 50%' in raw and raw.count('91.00')==1
    assert 'TWSE 官方收盤' in raw


def test_compact_unavailable_card_never_renders_zero_prices_or_a_clear_status():
    brief=summarize(None,date(2026,11,13),CALENDAR)
    raw=json.dumps(flex(brief),ensure_ascii=False)
    assert '待更新' in raw and '等待第一筆' in raw
    assert '加權收盤' not in raw and '0.00' not in raw and '無新訊號' not in raw


def load_morning_builder(brief,url=True):
    source=Path('main.py').read_text(encoding='utf-8-sig')
    match=re.search(r'(?ms)^def build_morning_push_message\b.*?(?=^def |\Z)',source)
    fn=next(n for n in ast.parse(match[0]).body if isinstance(n,ast.FunctionDef))
    ns=dict(_morning_ma20_brief=Mock(return_value=brief),merge_change_events=Mock(return_value=[]),
        _morning_macro_news_lines=lambda:[],build_today_attention_push=lambda uid:'原有盤前事件',
        _morning_macro_lines=lambda:['原有市場摘要'],_morning_macro_news=lambda:[],
        _line_feature_web_url=lambda *args:'https://example.test/premarket' if url else None,
        _macro_metric_rows=lambda group:[],FlexSendMessage=lambda **kw:SimpleNamespace(**kw),
        TextSendMessage=lambda **kw:SimpleNamespace(**kw))
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'morning','exec'),ns)
    return ns


def test_same_brief_in_daily_push_and_manual_premarket_without_new_alert_send():
    ns=load_morning_builder(summarize(reduction(),date(2026,11,13),CALENDAR))
    result=ns['build_morning_push_message']('owner')
    raw=json.dumps(result.contents,ensure_ascii=False)
    assert '減碼' in raw and '查看完整盤前分析' in raw and len(result.alt_text)<=400
    ns['_morning_ma20_brief'].assert_called_once_with('owner')


def test_text_fallback_keeps_warning_and_non_subscriber_has_no_new_card():
    brief=summarize(reduction(),date(2026,11,13),CALENDAR)
    result=load_morning_builder(brief,url=False)['build_morning_push_message']('owner')
    assert '減碼' in result.text and '原有盤前事件' in result.text
    result=load_morning_builder(None)['build_morning_push_message']('visitor')
    assert '大盤加減碼' not in json.dumps(result.contents,ensure_ascii=False)
