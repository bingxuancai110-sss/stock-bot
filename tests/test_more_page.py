"""更多頁：帳號卡＋只放底部五格沒有的去處，分成常用、工具、設定、說明。"""
from pathlib import Path
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
SRC = main_source()
CSS = (ROOT / "static" / "more-page.css").read_text(encoding="utf-8")
THEME = (ROOT / "static" / "theme-styles.css").read_text(encoding="utf-8")
FUGLE = (ROOT / "static" / "fugle-live.js").read_text(encoding="utf-8")


def render(admin):
    start = SRC.index("def web_more(uid):")
    end = SRC.index('@app.route("/web/trim-planner")')
    import html
    namespace = {"respond_page": lambda title, body, nav_active=None: body, "is_admin": lambda uid: admin,
                 "html": html, "WEB_UI_THEMES": {"mist": {"label": "霧藍"}}, "get_web_ui_theme": lambda uid: "mist"}
    exec(SRC[start:end], namespace)
    return namespace["web_more"](1)


def test_groups_are_tools_settings_help_and_admin_only_for_admins():
    page = render(admin=False)
    assert [part.split("</h2>")[0] for part in page.split("<h2>")[1:]] == ["常用", "工具", "說明"]
    assert "管理員後台" not in page
    assert "管理員後台" in render(admin=True)


def test_no_entries_that_the_bottom_tabs_already_have():
    page = render(admin=True)
    for href in ('href="/web/workbench"', 'href="/web/active-etf"',
                 'href="/web/positions"', 'href="/web/portfolio"'):
        assert href not in page, href


def test_every_row_has_one_icon_title_and_hint():
    page = render(admin=True)
    rows = page.count('class="mp-row')
    assert rows == 9
    assert page.count('class="mp-icon"') == rows
    assert page.count("<small>") == rows + 1  # 帳號卡也有一行說明
    # 舊的符號圖示不再出現
    for glyph in ("◫", "▤", "⌕", "▦", "✦", "⚙"):
        assert glyph not in page


def test_settings_link_to_notifications_and_hide_install_in_the_app():
    page = render(admin=False)
    assert 'href="/web/settings"' in page  # 帳號與設定入口；通知等在設定首頁分類
    assert 'data-mp-install="1"' in page
    assert "@media (display-mode:standalone){#app-page-content .mp-row[data-mp-install]{display:none}}" in CSS


def test_quote_panel_moved_to_settings_advanced_page():
    assert "<div data-fugle-slot></div>" not in render(admin=False)
    assert "<div data-fugle-slot></div>" in SRC[SRC.index("def web_settings(uid):"):]
    assert "host.querySelector('[data-fugle-slot]')" in FUGLE or "slotHere=host.querySelector('[data-fugle-slot]')" in FUGLE
    assert "/static/fugle-live.js?v=20261221-2" in SRC


def test_rows_keep_plain_text_colours_in_dark_themes():
    assert "#app-page-content a.mp-row { color:var(--st-ink) !important; }" in THEME
    assert "html body#stockbot-app #app-page-content .mp-page .mp-group>h2{" in CSS


def test_leaderboard_history_links_to_the_rules():
    assert '<a href="/web/leaderboard#rules" data-app-nav="1">排行榜計分規則 ›</a>' in SRC


def test_account_card_and_frequent_pages_moved_off_the_bottom_bar():
    page = render(admin=False)
    assert page.index('class="mp-account"') < page.index("<h2>常用</h2>")
    frequent = page[page.index("<h2>常用</h2>"):page.index("<h2>工具</h2>")]
    for href in ("/web/leaderboard", "/web/industry-map"):
        assert f'href="{href}"' in frequent
    for gone in ("/web/compare", "/web/hot-rank", "/web/watchlist"):
        assert gone not in page
    assert "目前風格 霧藍" in page
