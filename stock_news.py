"""個股新聞與盤前國際新聞。"""
import re
import requests
import threading
from datetime import datetime, timezone
from stock_quotes import STOCK_NAME_MAP, get_name_map, short_company_name
from tw_calendar import taiwan_today
from urllib.parse import urlparse


# --- 個股新聞（Google News RSS，免費、可帶關鍵字查詢） ---
def _news_company_names(extra=None):
    """整理現有 stock_info 名稱，供新聞主體判斷使用；不建立人工公司清單。"""
    names = set()
    try:
        names.update((get_name_map() or {}).values())
    except Exception as exc:
        print(f"⚠️ 讀取新聞公司名稱對照失敗：{exc}")
    names.update((extra or []))
    names.update((STOCK_NAME_MAP or {}).values())
    return tuple(sorted({short_company_name(name).strip() for name in names
                         if str(name or "").strip() and len(short_company_name(name).strip()) >= 2}))


def _news_subject_relevant(title, subject_name, known_names=None):
    """用可解釋的規則判斷標題主體，避免只因提到自選股就收進來。"""
    title = str(title or "").strip()
    subject = short_company_name(subject_name or "").strip()
    if not title or not subject or subject.casefold() not in title.casefold():
        return False

    # 呼叫端未提供公司清單時，仍使用現有 stock_info 的全市場名稱；
    # 這能辨識「群創法說……台積電」這類另一家公司事件。
    known = {short_company_name(name).strip() for name in
             (known_names if known_names is not None else _news_company_names())
             if str(name or "").strip() and len(short_company_name(name).strip()) >= 2}
    others = [name for name in known
              if len(name) >= 2 and name.casefold() != subject.casefold()
              and name.casefold() in title.casefold()]
    if not others:
        return True

    # 「台積電｜群創法說……台積電合作未回應」這類標題即使後段
    # 再次提到台積電，事件主體仍是群創；只要其他公司緊接財經事件詞，排除。
    match = re.search(r"[|｜:：／/—–-]", title)
    if match:
        head, tail = title[:match.start()], title[match.end():]
        if subject.casefold() in head.casefold():
            event_terms = ("法說", "財報", "營收", "股價", "獲利", "展望", "股東會",
                           "公告", "接單", "產能", "配息", "除息", "合作")
            tail_lower = tail.casefold()
            for other in others:
                pos = tail_lower.find(other.casefold())
                if pos >= 0 and any(term in tail[pos:pos + 40] for term in event_terms):
                    return False

    # 另一家公司才是主詞，而目標股只出現在「未回應／提及／供應／影響」等
    # 關係語句後面時，視為延伸提及，不列入該自選股新聞。
    relation_terms = ("未回應", "未提及", "提及", "提到", "談及", "受惠", "供應",
                      "供應鏈", "客戶", "影響", "連帶", "旗下", "比較")
    title_lower = title.casefold()
    subject_lower = subject.casefold()
    start = 0
    while True:
        pos = title_lower.find(subject_lower, start)
        if pos < 0:
            break
        before = title[max(0, pos - 14):pos]
        if any(term.casefold() in before for term in relation_terms):
            return False
        # 目標名稱若只在標題後段出現，且後面緊接合作／供應／受惠等
        # 關係詞，通常是被提及的公司，不是新聞事件主體。
        after = title[pos + len(subject):pos + len(subject) + 24]
        mention_after_terms = ("合作", "效益", "供應", "供應鏈", "客戶", "受惠",
                               "帶動", "影響", "相關", "夥伴", "聯手", "攜手")
        if pos >= max(8, int(len(title) * 0.35)) and any(
                term in after for term in mention_after_terms):
            return False
        start = pos + len(subject_lower)
    return True


def fetch_stock_news(keyword, max_items=2, within_hours=30, subject_name=None,
                     known_names=None):
    """
    抓取最新新聞，只保留標題、來源、連結與發布時間。

    這裡不抓新聞內文、不自行解讀，也不把網址直接塞進 LINE 文字；
    呼叫端可以把標題做成可點擊的 URI。查詢同時加入股票／財經主題詞，
    並對標題做關鍵字、財經語境與重複過濾，降低無關結果。
    """
    import xml.etree.ElementTree as ET
    from urllib.parse import quote

    keyword_text = str(keyword or "").strip()
    query_terms = [part.strip() for part in keyword_text.split(" OR ")
                   if part.strip()]
    finance_terms = (
        "股價", "營收", "法人", "財報", "法說", "業績", "獲利", "展望",
        "訂單", "產能", "供應鏈", "股利", "配息", "除息", "投資", "併購",
        "增資", "減資", "公告", "買超", "賣超", "漲停", "跌停", "新高", "新低",
    )
    if len(query_terms) > 1:
        query_text = (f"({' OR '.join(query_terms)}) "
                      f"({' OR '.join(finance_terms[:16])})")
    else:
        one_term = query_terms[0] if query_terms else keyword_text
        query_text = f'"{one_term}" ({" OR ".join(finance_terms[:16])})'
    query = quote(query_text)
    url = (f"https://news.google.com/rss/search?q={query}"
           f"&hl=zh-TW&gl=TW&ceid=TW:zh-Hant")
    try:
        res = requests.get(url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
        root = ET.fromstring(res.content)
    except Exception as e:
        print(f"❌ 抓取新聞失敗（{keyword}）: {e}")
        return []

    now = datetime.now(timezone.utc)
    items = []
    seen_titles = set()
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
        pub = item.findtext("pubDate")
        if not title:
            continue

        # Google News 常把媒體名放在標題末端；只在 source 欄位空白時切出來。
        if " - " in title and not source:
            title, source = title.rsplit(" - ", 1)
        title = title.strip()
        title_key = title.casefold()
        if title_key in seen_titles:
            continue

        # 股票查詢至少要在標題中出現股票名稱；OR 查詢則至少命中一個主題詞。
        title_lower = title.casefold()
        if query_terms and not any(term.casefold() in title_lower
                                   for term in query_terms):
            continue
        if len(query_terms) == 1 and not any(term in title for term in finance_terms):
            continue
        if subject_name and not _news_subject_relevant(title, subject_name, known_names):
            continue

        ago = ""
        if pub:
            try:
                pub_dt = datetime.strptime(
                    pub, "%a, %d %b %Y %H:%M:%S %Z"
                ).replace(tzinfo=timezone.utc)
                age_seconds = (now - pub_dt).total_seconds()
                if age_seconds < -7200 or age_seconds > within_hours * 3600:
                    continue
                hours = int(age_seconds // 3600)
                ago = "剛剛" if hours < 1 else f"{hours} 小時前" if hours < 24 else f"{hours // 24} 天前"
            except ValueError:
                pass

        seen_titles.add(title_key)
        items.append({"title": title, "source": source.strip(), "link": link, "ago": ago})
        if len(items) >= max_items:
            break
    return items

_morning_macro_cache = {"date": None, "lines": [], "data": None, "news": None}

_morning_macro_cache_lock = threading.Lock()


def _morning_macro_news():
    """取得最多兩則近期總經新聞；沒有真實新聞就不顯示新聞區塊。"""
    today = taiwan_today()
    with _morning_macro_cache_lock:
        if (_morning_macro_cache.get("date") == today
                and _morning_macro_cache.get("news") is not None):
            return list(_morning_macro_cache["news"])
    try:
        items = fetch_stock_news(
            "CPI OR 非農 OR 聯準會 OR 美債殖利率",
            max_items=2, within_hours=36
        ) or []
    except Exception as exc:
        print(f"⚠️ 盤前總經新聞抓取失敗：{exc}")
        items = []
    news = []
    for item in items[:2]:
        if not item.get("title"):
            continue
        news.append({"title": str(item.get("title")),
                     "source": str(item.get("source") or ""),
                     "link": str(item.get("link") or "")})
    with _morning_macro_cache_lock:
        _morning_macro_cache["date"] = today
        _morning_macro_cache["news"] = list(news)
    return news


def _valid_news_uri(value):
    """只允許新聞原文的 HTTP／HTTPS 網址進入 LINE URI action。"""
    try:
        parsed = urlparse(str(value or "").strip())
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return None
        return parsed.geturl()
    except Exception:
        return None
