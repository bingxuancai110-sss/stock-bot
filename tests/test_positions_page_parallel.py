"""The positions page must not wait on its independent DB reads one after another."""
import re

from tests.main_function_loader import source


def _web_positions_source():
    match = re.search(r'(?ms)^def web_positions\(uid\):.*?(?=^@app\.route|^def )', source())
    assert match
    return match[0]


def test_slow_reads_run_in_parallel_with_quotes():
    body = _web_positions_source()
    for call in ("_aux_pool.submit(get_portfolio_target_weights",
                 "_aux_pool.submit(portfolio_trend_series_cached, uid)",
                 "_aux_pool.submit(get_realized_trades",
                 "get_portfolio_cash(uid), get_exright_ignored(uid)"):
        assert call in body.replace("\r\n", "\n"), call
    # The futures start before the quote fetch, so they overlap it.
    assert body.index("_trend_future = _aux_pool.submit") < body.index("price_map = _get_homepage_prices_cached")


def test_no_serial_duplicates_left_behind():
    body = _web_positions_source()
    assert "portfolio_trend_series_cached(uid)" not in body.replace("_aux_pool.submit(portfolio_trend_series_cached, uid)", "")
    assert "get_realized_trades(uid, limit=5000)" not in body
    assert "ignored = get_exright_ignored(uid)" not in body
    assert "_save_shared_data_snapshot(_exright_cache_key(uid)," not in body
