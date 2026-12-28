"""「秉軒持股／操作日報」合併長圖卡（改版前的版面）。"""
import ast
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo
import time

import pytest

from line_holdings_layout import render_holdings


@pytest.fixture(scope='module')
def compiled():
    tree = ast.parse((Path(__file__).parents[1] / 'line_shared_card.py').read_text(encoding='utf-8'))
    return {n.name: compile(ast.Module(body=[n], type_ignores=[]), '<actual-line>', 'exec')
            for n in tree.body if isinstance(n, ast.FunctionDef)}


def test_combined_card_uses_the_shared_quote_path_for_both_halves(compiled):
    prices, holdings, report = {'2330': {'close': 110}}, Mock(return_value=SimpleNamespace(contents={})), Mock(return_value=SimpleNamespace(contents={}))
    quotes = Mock(return_value=prices)
    ns = dict(time=time, merge_positions=lambda x: x, get_positions=lambda _: [{'code': '2330'}], _line_portfolio_quotes=quotes,
              _line_hidden_holdings_flex=holdings, _line_hidden_operation_report=report,
              get_portfolio_cash=lambda uid: 120.0, FlexSendMessage=lambda **kw: kw)
    exec(compiled['_line_hidden_combined_portfolio_flex'], ns)
    ns['_line_hidden_combined_portfolio_flex']('owner')
    quotes.assert_called_once()
    assert holdings.call_args.kwargs['prices'] == report.call_args.kwargs['price_map'] == prices
    assert report.call_args.kwargs['cash_amount'] == 120.0


def test_card_keeps_real_flat_price_and_dates_old_quote_without_calling_it_today(compiled):
    ns = dict(render_holdings=render_holdings, FlexSendMessage=lambda **kw: kw, taiwan_today=lambda: datetime(2026,11,10).date(),
              stock_display_name=lambda c, *a: c, short_company_name=lambda n: n)
    exec(compiled['_line_hidden_holdings_flex'], ns)
    result = ns['_line_hidden_holdings_flex']('owner',
        positions=[{'code': '2330', 'shares': 1}, {'code': '2383', 'shares': 1},
                   {'code': '2317', 'shares': 1}],
        prices={'2330': dict(close=100, pct=0, close_date='20261110', has_live_trade_price=True,
                             updated_at='2026-11-10 10:42:00', source='富果'),
                '2383': dict(close=100, pct=1.5, close_date='20261109', has_live_trade_price=True),
                '2317': dict(close=100, pct=2.5)})
    import json
    text = json.dumps(result, ensure_ascii=False)
    cards = result['contents']['body']['contents'][2]['contents']
    card = {code: json.dumps(next(c for c in cards if code in json.dumps(c, ensure_ascii=False)),
                             ensure_ascii=False) for code in ('2330', '2383', '2317')}
    assert '今日漲跌' in card['2330'] and '+0.00%' in card['2330']  # A confirmed flat quote is valid.
    # Yesterday's change stays visible, but is dated and never presented as today's.
    assert '最近交易日漲跌' in card['2383'] and '+1.50%' in card['2383']
    assert '資料截至 2026-11-09 收盤' in card['2383'] and '今日漲跌' not in card['2383']
    # A change without a known trading day cannot be shown at all.
    assert '待更新' in card['2317'] and '2.50%' not in card['2317']
    assert '行情時間 2026-11-09–2026-11-10 10:42:00' in text and '00:00:00' not in text
    assert '富果' in text


def test_cash_is_sorted_with_stocks_and_omitted_from_report(compiled):
    ns = dict(render_holdings=render_holdings, FlexSendMessage=lambda **kw: kw, taiwan_today=lambda: datetime(2026,11,10).date(),
              stock_display_name=lambda c, *a: c, short_company_name=lambda n: n,
              get_position_change_logs=lambda *a, **k: [], _filter_voided_same_day_logs=lambda logs: logs)
    exec(compiled['_line_hidden_holdings_flex'], ns)
    exec(compiled['_line_hidden_operation_report'], ns)
    positions = [{'code': '2330', 'shares': 1}, {'code': '2383', 'shares': 1}]
    prices = {'2330': {'close': 80}, '2383': {'close': 20}}
    card = ns['_line_hidden_holdings_flex']('owner', positions, prices, cash_amount=50)
    allocation = card['contents']['body']['contents'][2]['contents']
    labels = [row['contents'][0]['contents'][:2] for row in allocation]
    assert [(name['text'], weight['text']) for name, weight in labels] == [
        ('2330（2330）', '53.3%'), ('現金', '33.3%'), ('2383（2383）', '13.3%')]
    report = ns['_line_hidden_operation_report']('owner', positions, prices, cash_amount=50)
    assert [row['text'] for row in report['contents']['body']['contents']] == [
        '操作日報', '目前沒有操作紀錄。']
    log = dict(id=1, code='2330', trade_date=datetime(2026,11,10).date(),
               action='add', shares_delta=1)
    enrich = Mock(return_value=[dict(log, shares_before=1, shares_after=2,
                                    event_weight=10, current_weight=80/150*100)])
    ns.update(get_position_change_logs=lambda *a, **k: [log],
              _position_change_date=lambda value: value,
              _position_change_journal_status=lambda item: ('加碼', ''),
              enrich_position_change_logs=enrich)
    report = ns['_line_hidden_operation_report']('owner', positions, prices, cash_amount=50)
    assert '現金' not in str(report)
    assert '53.33%' in str(report)
    enrich.assert_called_once_with([log], positions, prices, 150)

@pytest.mark.parametrize('price,expected', [(109.5, '漲停'), (89.6, '跌停'), (105, None)])
def test_official_limits_survive_collector_and_render_distinct_badges(compiled, price, expected):
    from fugle_background import quote_row
    from fugle_live import normalize_quotes
    now = datetime(2026,11,10,10,42,tzinfo=ZoneInfo('Asia/Taipei'))
    raw = quote_row('2330', dict(symbol='2330', date='2026-11-10', referencePrice=100,
        lastTrade={'price': price, 'time': int(now.timestamp()*1e6)},
        limitUpPrice=109.5, limitDownPrice=89.6), now)
    quote = normalize_quotes([raw], {'2330'}, now)['2330']
    ns = dict(render_holdings=render_holdings, FlexSendMessage=lambda **kw: kw, taiwan_today=lambda: now.date(),
              stock_display_name=lambda c,*a: c, short_company_name=lambda n:n)
    exec(compiled['_line_hidden_holdings_flex'], ns)
    card = ns['_line_hidden_holdings_flex']('owner', positions=[{'code':'2330','shares':1}], prices={'2330':quote})
    def boxes(value):
        if isinstance(value,dict):
            yield value
            for child in value.values():
                yield from boxes(child)
        elif isinstance(value,list):
            for child in value:
                yield from boxes(child)
    badges = [v for v in boxes(card) if v.get('text') in ('漲停','跌停')]
    assert [v['text'] for v in badges] == ([expected] if expected else [])
    if expected:
        assert badges[0]['color'] == '#FFFFFF'
        color = '#BC2936' if expected == '漲停' else '#10704E'
        assert any(v.get('backgroundColor') == color for v in boxes(card))
