"""Extract only tested top-level functions; avoid parsing the app's 8MB UI templates."""
import ast
from functools import lru_cache
from pathlib import Path
import re

# 從 main.py 搬出去的檔案，搬一個加一個。
SPLIT_FILES = ('install_images.py', 'shell_styles.py', 'workbench_styles.py', 'home_assets.py', 'static_pages.py', 'tw_calendar.py', 'db_core.py', 'db_schema.py', 'background_jobs.py', 'shared_snapshots.py', 'stock_quotes.py', 'user_accounts.py', 'push_service.py', 'positions_store.py', 'industry_data.py', 'market_index.py', 'monthly_revenue.py', 'stock_valuation.py', 'world_quotes.py', 'stock_scores.py', 'institutional_flows.py', 'page_caches.py', 'trade_fees.py', 'price_history.py', 'etf_info.py', 'position_records.py', 'pick_records.py', 'leaderboard_data.py', 'home_quotes.py', 'position_ledger.py', 'cum_revenue_repair.py', 'watchlist_scores.py', 'page_shell.py', 'site_switches.py', 'daily_home_context.py', 'web_app.py', 'public_pages.py', 'login_pages.py', 'push_pages.py', 'admin_pages.py', 'line_links.py', 'stock_news.py', 'futures_snapshot.py', 'today_changes.py', 'company_stores.py', 'home_cards.py', 'watch_tags.py', 'review_store.py', 'home_prices.py', 'position_history.py', 'trade_charts.py', 'zone_notices.py', 'positions_page.py', 'home_page.py', 'fugle_quotes.py', 'price_alert_service.py', 'etf_rankings.py', 'industry_pages.py', 'corporate_actions.py', 'stock_pages.py', 'active_etf_pages.py', 'medal_pages.py', 'leaderboard_page.py', 'trades_page.py', 'account_pages.py', 'fugle_setup.py', 'review_pages.py', 'premarket_changes.py', 'screener_engine.py', 'swing_jobs.py', 'strength_list.py', 'workbench_pages.py', 'line_messages.py', 'line_shared_card.py', 'push_jobs.py', 'daily_jobs.py', 'check_pages.py', 'line_bot.py', 'main_pages.py', 'revenue_backfill.py', 'revenue_feed.py', 'twse_relay.py', 'shell_assets.py')


@lru_cache(maxsize=1)
def source():
    """main.py 加上從它搬出去的檔案；測試不必知道某個函式現在住在哪一檔。"""
    root = Path(__file__).parents[1]
    return '\n'.join(f'# ── {name} ──\n' + (root/name).read_text(encoding='utf-8-sig') for name in ('main.py',) + SPLIT_FILES)


def functions_tree(names):
    nodes=[]
    for name in sorted(names):
        match=re.search(r'(?ms)^def '+re.escape(name)+r'\b.*?(?=^def |^@(?!media|keyframes|supports|layer)|^class |\Z)',source())
        if not match:raise AssertionError('Production function missing: '+name)
        nodes.append(next(n for n in ast.parse(match[0]).body if isinstance(n,ast.FunctionDef) and n.name==name))
    return ast.Module(body=nodes,type_ignores=[])
