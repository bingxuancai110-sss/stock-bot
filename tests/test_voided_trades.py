"""當天加進去又賣掉的誤操作，交易紀錄裡要整組濾掉，同價賣兩次也一樣。"""
from datetime import date

from main_function_loader import functions_tree

DAY = date(2026, 9, 22)


def run(logs, trades):
    ns = dict(get_position_change_logs=lambda *a, **k: logs, _position_change_date=lambda v: v)
    exec(compile(functions_tree({'_same_day_voided_log_ids', '_filter_voided_same_day_realized_trades'}),
                 '<main>', 'exec'), ns)
    return ns['_filter_voided_same_day_realized_trades']('u', trades)


def log(i, action, shares, price, day=DAY):
    return dict(id=i, code='2330', action=action, shares_delta=shares, trade_price=price, trade_date=day)


def trade(cost, price=1112.5, shares=1):
    return dict(code='2330', shares=shares, buy_cost=cost, sell_price=price, sold_on=DAY)


def test_two_voided_sales_at_the_same_price_are_both_hidden():
    logs = [log(1, 'add', 1, 2), log(2, 'add', 1, 2223), log(3, 'reduce', -1, 1112.5), log(4, 'reduce', -1, 1112.5)]
    assert run(logs, [trade(2223), trade(2)]) == []


def test_genuine_sale_at_the_same_price_stays():
    # 前一天就持有的那股是真的賣出；當天加又賣的那股才濾掉。
    logs = [log(1, 'add', 1, 900, date(2026, 9, 21)), log(2, 'add', 1, 1000),
            log(3, 'reduce', -1, 1112.5), log(4, 'reduce', -1, 1112.5)]
    assert len(run(logs, [trade(900), trade(1000)])) == 1
