"""台灣時間、開休市日曆、盤中/盤後判斷。"""
from datetime import date, datetime, timedelta, timezone


TW_TZ = timezone(timedelta(hours=8))


def taiwan_now():
    return datetime.now(TW_TZ)


def taiwan_today():
    return taiwan_now().date()


def is_twse_trading_day(day=None):
    """以管理員台股日曆（TWSE 官方開休市表）判斷是否為集中市場交易日。
    不只判斷週末，也會排除國定假日、春節前後僅結算交割等無交易日。
    """
    d = day if isinstance(day, date) else (taiwan_today() if day is None else date.fromisoformat(str(day)))
    # 日曆函式定義在後方；Python 執行時函式已完成載入，因此可直接共用。
    return bool(_twse_calendar_day_info(d).get("open"))


def as_taiwan_datetime(value):
    """將 PostgreSQL 回傳的 aware 或舊版 naive 時間統一成台灣時區。"""
    if not value:
        return None
    if getattr(value, "tzinfo", None):
        return value.astimezone(TW_TZ)
    # 舊欄位是 TIMESTAMP WITHOUT TIME ZONE；migration 以前的值按既有 UTC 資料處理。
    return value.replace(tzinfo=timezone.utc).astimezone(TW_TZ)


def _taiwan_post_close(now=None):
    """13:30 後才可把官方 MIS 的最後成交價視為當日正式收盤口徑。"""
    current = now if now is not None else taiwan_now()
    return is_twse_trading_day(current.date()) and (current.hour > 13 or
                                                    (current.hour == 13 and current.minute >= 30))

# 管理員後台：台股交易日曆（以 TWSE 官方市場開休市日期為準）
# =========================
_TWSE_MARKET_CALENDAR = {
    2026: {
        "2026-01-01": "中華民國開國紀念日", "2026-02-12": "春節前休市（僅結算交割）", "2026-02-13": "春節前休市（僅結算交割）",
        "2026-02-15": "農曆除夕及春節", "2026-02-16": "農曆除夕及春節", "2026-02-17": "農曆除夕及春節", "2026-02-18": "農曆除夕及春節", "2026-02-19": "農曆除夕及春節", "2026-02-20": "春節補假",
        "2026-02-27": "和平紀念日補假", "2026-02-28": "和平紀念日", "2026-04-03": "兒童節及民族掃墓節補假", "2026-04-04": "兒童節及民族掃墓節", "2026-04-05": "民族掃墓節", "2026-04-06": "民族掃墓節補假",
        "2026-05-01": "勞動節", "2026-06-19": "端午節", "2026-09-25": "中秋節", "2026-09-28": "孔子誕辰紀念日／教師節", "2026-10-09": "國慶日補假", "2026-10-10": "國慶日", "2026-10-23": "薔琵颱風休市", "2026-10-25": "臺灣光復暨金門古寧頭大捷紀念日", "2026-10-26": "臺灣光復暨金門古寧頭大捷紀念日補假", "2026-12-25": "行憲紀念日",
    },
    # 證交所「116 年市場開休市日期」；每年 12 月要補上下一年，少了就會把假日當成交易日。
    2027: {
        "2027-01-01": "中華民國開國紀念日", "2027-02-02": "春節前休市（僅結算交割）", "2027-02-03": "春節前休市（僅結算交割）",
        "2027-02-04": "農曆除夕及春節", "2027-02-05": "農曆除夕及春節", "2027-02-06": "農曆除夕及春節", "2027-02-07": "農曆除夕及春節", "2027-02-08": "農曆除夕及春節", "2027-02-09": "春節補假", "2027-02-10": "春節補假",
        "2027-02-28": "和平紀念日", "2027-03-01": "和平紀念日補假", "2027-04-04": "兒童節及民族掃墓節", "2027-04-05": "兒童節及民族掃墓節", "2027-04-06": "兒童節補假",
        "2027-04-30": "勞動節補假", "2027-05-01": "勞動節", "2027-06-09": "端午節", "2027-09-15": "中秋節", "2027-09-28": "孔子誕辰紀念日／教師節", "2027-10-10": "國慶日", "2027-10-11": "國慶日補假",
        "2027-10-25": "臺灣光復暨金門古寧頭大捷紀念日", "2027-12-24": "行憲紀念日補假", "2027-12-25": "行憲紀念日", "2027-12-31": "開國紀念日補假",
    },
}


def _twse_calendar_day_info(day):
    d = day if isinstance(day, date) else date.fromisoformat(str(day)); key = d.isoformat(); holiday = _TWSE_MARKET_CALENDAR.get(d.year, {}).get(key)
    if d.weekday() >= 5: return {"date": key, "open": False, "kind": "weekend", "note": "市場休市"}
    if holiday: return {"date": key, "open": False, "kind": "holiday", "note": holiday}
    return {"date": key, "open": True, "kind": "open", "note": "正常交易日"}


def closed_day_label(day=None):
    """休市日回「今天元旦休市」這類一句話；開盤日回空字串。"""
    d = day or taiwan_today()
    info = _twse_calendar_day_info(d)
    if info.get("open"):
        return ""
    # 假日剛好落在週末也叫它的名字；日曆裡查不到名字的週末才寫「週末」。
    name = _TWSE_MARKET_CALENDAR.get(d.year, {}).get(d.isoformat())
    if not name:
        return "今天週末休市"
    # 官方名稱太長或少人這樣叫的，換成平常講的節日名。
    name = name.split("（")[0]
    if "掃墓節" in name or name == "兒童節補假":
        name = "清明連假"
    for official, common in (("中華民國開國紀念日", "元旦"), ("開國紀念日", "元旦"), ("農曆除夕及春節", "春節"),
                             ("臺灣光復暨金門古寧頭大捷紀念日", "光復節"), ("孔子誕辰紀念日／教師節", "教師節"),
                             ("行憲紀念日", "聖誕節")):
        name = name.replace(official, common)
    return "今天%s%s" % (name, "" if name.endswith("休市") else "休市")


def _is_taiwan_intraday_window(now=None):
    """判斷台股開盤日的一般盤中時段；休市日與盤前／盤後走收盤快照。"""
    now = now or taiwan_now()
    minutes = now.hour * 60 + now.minute
    return 9 * 60 <= minutes <= 13 * 60 + 30 and is_twse_trading_day(now.date())
