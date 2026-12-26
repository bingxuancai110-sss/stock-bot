import ast
from datetime import date, datetime
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo
import time

import pytest
from main_function_loader import source as main_source


@pytest.fixture(scope='module')
def compiled():
    tree = ast.parse(main_source())
    names = {'_line_fugle_holdings_quotes'}
    return {n.name: compile(ast.Module(body=[n], type_ignores=[]), '<actual-line>', 'exec')
            for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names}


def test_private_collector_is_owner_scoped_and_rejects_old_observations(compiled):
    now = datetime(2026, 11, 10, 10, 42, tzinfo=ZoneInfo('Asia/Taipei'))
    row = dict(code='2330', price=110, previous_close=100,
               time=now.timestamp()*1e6, observed_at=now.timestamp()*1000)
    service = Mock()
    service.enabled_for.side_effect = lambda uid: uid == 'owner'
    service.read.return_value = {'quotes': {'2330': row, 'IX0001': {'code': 'IX0001'}}}
    ns = dict(_fugle_background_service=service, taiwan_now=lambda: now,
              _taiwan_post_close=lambda _: False)
    exec(compiled['_line_fugle_holdings_quotes'], ns)
    get = ns['_line_fugle_holdings_quotes']
    assert get('other', ['2330']) == {}
    service.read.assert_not_called()
    assert get('owner', ['2330'])['2330']['pct'] == 10
    row['observed_at'] -= 181000
    assert get('owner', ['2330']) == {}


TODAY = datetime(2026, 11, 10).date()
NAMES = {'_line_number', '_line_quote_day', '_line_short_day', '_line_day_label', '_line_moves', '_line_previous', '_line_portfolio_quotes',
         'build_line_holdings_message', '_line_public_portfolio', '_line_latest_operations'}


def desk(positions, prices, cash=None, logs=(), notes=()):
    """持股卡要用到的外部資料都換成假的；卡片回傳 (通知列文字, JSON)。"""
    import json
    import re
    import line_cards
    ns = dict(re=re, time=time, json=json, line_cards=line_cards, date=date, datetime=datetime, taiwan_today=lambda: TODAY,
              taiwan_now=lambda: datetime(2026, 11, 10, 10, 42), _is_taiwan_intraday_window=lambda: True,
              merge_positions=lambda rows: rows, get_positions=lambda uid: positions, get_portfolio_cash=lambda uid: cash,
              _positions_fee_settings=lambda uid: (1, 0), net_profit=lambda code, shares, cost, now, lots, *fees: ((now - cost) * shares, (now / cost - 1) * 100, 0),
              _line_stock_name=lambda code, *rest: {'2330': '台積電', '2383': '台光電', '2317': '鴻海'}[code], _line_market_pct=lambda day: 0.5,
              _line_position_notes=lambda uid, rows: notes, _line_feature_web_url=lambda *a, **k: 'https://bot.test/x?t=mine',
              _line_try=lambda label, job, default=None: job(), _filter_voided_same_day_logs=lambda rows: rows,
              get_position_change_logs=lambda *a, **k: list(logs), _position_change_date=lambda value: value,
              _position_change_journal_status=lambda item: ('加碼' if item['action'] == 'add' else '減碼', ''),
              _line_card=lambda alt, card: (alt, json.dumps(card, ensure_ascii=False)))
    from main_function_loader import functions_tree
    exec(compile(functions_tree(NAMES), 'main.py', 'exec'), ns)
    ns['_line_portfolio_quotes'] = lambda uid, rows: prices
    return ns


def quote(close, pct, day='20261110'):
    return dict(close=close, pct=pct, close_date=day)


def test_fresh_fugle_wins_and_mis_only_fetches_missing_symbols():
    from main_function_loader import functions_tree
    fresh, fallback = {'close': 110, 'pct': 10}, {'close': 99, 'pct': -1}
    ns = dict(_load_line_holdings_quote_snapshot=lambda *a: {'2330': {'close': 100, 'pct': 0}},
              _line_fugle_holdings_quotes=lambda *a: {'2330': fresh}, _is_taiwan_intraday_window=lambda: True,
              _home_market_suffix_map=lambda c: {}, _fetch_twse_mis_quotes=Mock(return_value={'2383': fallback}))
    exec(compile(functions_tree({'_line_portfolio_quotes'}), 'main.py', 'exec'), ns)
    prices = ns['_line_portfolio_quotes']('owner', [{'code': '2330'}, {'code': '2383'}])
    assert ns['_fetch_twse_mis_quotes'].call_args.args[0] == ['2383']
    assert prices == {'2330': fresh, '2383': fallback}


def test_card_keeps_real_flat_price_and_never_shows_an_old_change_as_today():
    rows = [dict(code=code, shares=1000, cost=90) for code in ('2330', '2383', '2317')]
    alt, card = desk(rows, {'2330': quote(100, 0), '2383': quote(100, 1.5, '20261109'), '2317': dict(close=100, pct=2.5)})['build_line_holdings_message']('owner')
    assert '0.00%' in card  # 確定平盤的要照寫
    assert '1.50%' not in card and '2.50%' not in card  # 昨天的、不知道哪一天的都不能當今天
    assert '贏大盤' not in card and '輸大盤' not in card  # 少一檔就不比
    assert alt == '我的持股　0 漲 0 跌'


def test_missing_price_hides_every_total():
    rows = [dict(code='2330', shares=1000, cost=90), dict(code='2383', shares=1000, cost=90)]
    alt, card = desk(rows, {'2330': quote(110, 10)})['build_line_holdings_message']('owner')
    assert '110,000' not in card and '台光電' in card


def test_amounts_stay_out_of_the_notification_line():
    alt, card = desk([dict(code='2330', shares=1000, cost=90)], {'2330': quote(110, 10)})['build_line_holdings_message']('owner')
    assert alt == '我的持股　1 漲 0 跌' and '贏大盤 9.50%' in card


def test_public_card_shows_weights_without_shares_cost_or_money():
    rows = [dict(code='2330', shares=1000, cost=91.5), dict(code='2383', shares=1000, cost=17.3)]
    logs = [dict(id=1, code='2330', trade_date=TODAY, action='add', shares_delta=500, shares_before=500, shares_after=1000)]
    alt, card = desk(rows, {'2330': quote(80, 1), '2383': quote(20, -1)}, cash=50000, logs=logs)['_line_public_portfolio']('owner', 'https://bot.test/?t=visitor')
    assert '53.3%' in card and '33.3%' in card and '13.3%' in card
    assert '11/10 加碼' in card and '27% 到 53%' in card
    assert 't=visitor' in card and 't=mine' not in card
    assert not any(secret in card for secret in ('1,000', '80,000', '50,000', '91.5', '17.3', '股數', '成本'))


def test_public_card_without_cash_hides_weights():
    alt, card = desk([dict(code='2330', shares=1000, cost=90)], {'2330': quote(80, 1)})['_line_public_portfolio']('owner')
    assert '100.0%' not in card and '台積電' in card
