"""景氣對策信號（國發會每月公布）：大盤多空卡下方的一小條。

資料來源：data.gov.tw 資料集 6099「景氣指標及燈號」（ZIP 內的 景氣指標與燈號.csv）。
下載連結會隨更新改變，所以每次先問資料集 API 現在的連結，問不到就用上次成功的連結。
只當背景參考：每月一次、約晚一個月，不是買賣訊號。
"""
from __future__ import annotations

import csv
import html
import io
import zipfile

DATASET_API = "https://data.gov.tw/api/v2/rest/dataset/6099"
FALLBACK_URL = ("https://ws.ndc.gov.tw/Download.ashx?u=LzAwMS9hZG1pbmlzdHJhdG9yLzEwL3JlbGZpbGUvNTc4MS82MzkyL2VhMjM1YmQ5"
                "LWQwNTItNGE2OS1hYmZjLWQ1Yzc4NWQzZDBlMi56aXA%3d&n=5pmv5rCj5oyH5qiZ5Y%2bK54eI6JmfLnppcA%3d%3d&icon=.zip")
CSV_NAME = "景氣指標與燈號.csv"
_HEADERS = {"User-Agent": "Mozilla/5.0"}
_last_url = [FALLBACK_URL]

# (最低分, 燈名, 顏色, 一句白話)
LAMPS = [
    (38, "紅燈", "#D93025", "景氣過熱，通常是榮景的後段；不代表馬上下跌，但別把好消息看得太理所當然。"),
    (32, "黃紅燈", "#E8731A", "景氣轉熱、有點過熱的跡象，要留意熱度會不會退。"),
    (23, "綠燈", "#2E9B5B", "景氣穩定，不冷不熱。"),
    (17, "黃藍燈", "#4C8FD6", "景氣轉弱，有轉冷的跡象。"),
    (0, "藍燈", "#2A55B8", "景氣低迷；歷史上常是接近谷底的階段，但還要觀察。"),
]


def lamp_for(score):
    for low, name, color, line in LAMPS:
        if score >= low:
            return name, color, line
    return LAMPS[-1][1:]


def parse_csv(text):
    """回傳 [(YYYYMM, 分數)]（只留有分數的月份，舊→新）。"""
    rows = []
    for rec in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        raw = (rec.get("景氣對策信號綜合分數") or "").strip()
        month = (rec.get("Date") or "").strip()
        try:
            rows.append((month, int(float(raw))))
        except ValueError:
            continue
    return rows


def _resource_url(http):
    try:
        data = http.get(DATASET_API, headers=_HEADERS, timeout=12).json()
        for item in data["result"]["distribution"]:
            url = item.get("resourceDownloadUrl")
            if url and str(item.get("resourceFormat", "")).upper() == "ZIP":
                _last_url[0] = url
                return url
    except Exception:
        pass
    return _last_url[0]


def fetch_cycle(http, months=12):
    """最近 months 個月的 [(YYYYMM, 分數)]；抓不到回 None。"""
    resp = http.get(_resource_url(http), headers=_HEADERS, timeout=25)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        name = next((n for n in zf.namelist() if n == CSV_NAME), None)
        if not name:
            return None
        rows = parse_csv(zf.read(name).decode("utf-8-sig"))
    return rows[-months:] or None


def render(rows):
    if not rows:
        return ""
    month, score = rows[-1]
    name, color, line = lamp_for(score)
    try:
        label = f"{int(month[:4])} 年 {int(month[4:6])} 月"
    except ValueError:
        label = month
    dots = "".join(
        f'<i style="background:{lamp_for(s)[1]}" title="{html.escape(m[:4] + "/" + m[4:6])}：{s} 分"></i>'
        for m, s in rows)
    trend = ""
    if len(rows) >= 4:
        diff = score - rows[-4][1]
        trend = "近三個月分數上升" if diff >= 3 else "近三個月分數下降" if diff <= -3 else "近三個月大致持平"
    return (
        '<div class="mp2-cycle">'
        f'<div class="mp2-cyh"><b>景氣燈號</b><small>國發會・{label}</small></div>'
        f'<div class="mp2-cyr"><span class="mp2-lamp" style="background:{color}"></span>'
        f'<div class="mp2-cyt"><b style="color:{color}">{name}</b><span>{score} 分（滿分 45）</span></div>'
        f'<div class="mp2-dots" aria-label="近 {len(rows)} 個月燈號">{dots}</div></div>'
        f'<p class="mp2-cyn">{html.escape(line)}{(trend + "。") if trend else ""}'
        '每月只公布一次、約晚一個月，當背景參考，不當買賣訊號。</p></div>')


CSS = """
#hv2 .mp2-cycle{margin-top:12px;padding:10px 12px;border-radius:12px;background:var(--st-soft,#f3f6f9)}
#hv2 .mp2-cyh{display:flex;justify-content:space-between;align-items:baseline}
#hv2 .mp2-cyh b{font-size:13px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mp2-cyh small{font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-cyr{display:flex;align-items:center;gap:10px;margin-top:8px}
#hv2 .mp2-lamp{flex:none;width:26px;height:26px;border-radius:50%;box-shadow:0 0 0 4px rgba(128,128,128,.12)}
#hv2 .mp2-cyt{display:flex;flex-direction:column;min-width:0}
#hv2 .mp2-cyt b{font-size:16px;font-weight:900;white-space:nowrap}
#hv2 .mp2-cyt span{font-size:11px;font-weight:700;color:var(--st-ink-faint,#8b9bab);white-space:nowrap}
#hv2 .mp2-dots{display:flex;gap:4px;margin-left:auto;align-items:center}
#hv2 .mp2-dots i{display:block;width:9px;height:9px;border-radius:50%}
#hv2 .mp2-dots i:last-child{width:12px;height:12px;box-shadow:0 0 0 2px var(--st-surface,#fff),0 0 0 3.5px currentColor}
#hv2 .mp2-cyn{margin:8px 0 0;font-size:11.5px;line-height:1.55;font-weight:600;color:var(--st-ink-soft,#4d6074)}
"""
