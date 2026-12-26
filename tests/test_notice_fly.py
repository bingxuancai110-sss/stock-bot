"""會讓消息出現在通知台的按鈕，都用同一支飄入動畫。"""
from pathlib import Path
import re

import active_etf_intelligence_ui as ui
import active_etf_lookup
import stock_page
import zone_alerts
from main_function_loader import source as main_source

STATIC = Path(__file__).parents[1] / "static"


def test_every_button_loads_the_same_version():
    fly = {version for name in ("zone-alert.js", "active-etf-lookup-v2.js") for version in re.findall(r"notice-fly\.js\?v=(\d+)", (STATIC / name).read_text(encoding="utf-8"))}
    fly |= set(re.findall(r"notice-fly\.js\?v=(\d+)", stock_page.SCRIPT)) | set(re.findall(r"notice-fly\.js\?v=(\d+)", Path(ui.__file__).read_text(encoding="utf-8")))
    assert len(fly) == 1
    main = main_source()
    shell = re.findall(r"active-etf-lookup-v2\.js\?v=(\d+)", main)
    assert set(shell) == set(re.findall(r"active-etf-lookup-v2\.js\?v=(\d+)", Path(active_etf_lookup.__file__).read_text(encoding="utf-8")))


def test_buttons_carry_the_name_that_flies():
    assert 'data-name="緯創"' in stock_page.watch_button("3231", False, "x", "緯創")
    assert 'data-name="3231"' in stock_page.watch_button("3231", False, "x")
    html = ui.render_research("anomaly", "00981A", "2330", {"00981A": {"name": "主動統一台股增長"}}, {}, {}, names={}, target="", window=60, back="", alerts=False, csrf="x")
    assert 'data-name="主動統一台股增長"' in html and "m.etfAlert(b)" in html and "尚未訂閱此 ETF" in html
    assert "zone-alert.js" in zone_alerts.button("3231", "緯創", False, True)
