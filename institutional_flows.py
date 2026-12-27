"""三大法人買賣超：抓取、存檔、連續買賣天數，以及籌碼與轉折名單。"""
import inst_store
import requests
import threading
import time
from datetime import date, datetime, timedelta
from db_core import get_db_connection, release_db_connection
from flask import has_request_context, request
from industry_data import TPEX_BASE, _get_json, _pick
from psycopg2.extras import execute_values
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import _realtime_cache_lock, get_realtime_stocks_bulk, stock_display_name
from stock_scores import _breakout_label, _turning_reason_details
from tw_calendar import is_twse_trading_day, taiwan_now, taiwan_today



def _leaderboard_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if text:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None

# --- 三大法人買賣超（TWSE T86，全市場，一天快取一次） ---
# 快取用「今天日期」當 key，但實際資料可能是往前找到的最近一個交易日
_t86_cache = {"cache_date": None, "data_date": None, "data": {},
              "last_attempt": 0}

_T86_REFRESH_LOCK = threading.Lock()


def shares_to_lots(shares):
    """
    股數轉張數。必須用截斷（向零取整）而不是 Python 的 //——
    // 對負數是向下取整，-287,500 股會變成 -288 張而不是 -287，
    每一個賣超的日子都會多算一張，累積十天就是系統性偏差。
    券商與看盤軟體顯示的都是截斷值，要對得起來就得一致。
    """
    return int(shares / 1000)


# 證交所偶爾回一次空白或壞掉的內容，馬上再要多半就正常；依序等 2、5 秒。
T86_RETRY_SECONDS = (2, 5)
T86_RETRY_PAUSE = 900  # 重試完還是不通，就是真的連不上：15 分鐘內每天只試一次，不再等


def _t86_retry_waits():
    """這次可以等幾回；使用者正在等頁面，或剛確定連不上時，都不等。"""
    if time.monotonic() < _t86_cache.get("no_retry_until", float("-inf")):
        return ()
    if has_request_context() and not request.path.startswith("/cron/"):
        return ()
    return T86_RETRY_SECONDS


def _request_t86(query_date):
    """要一次 T86；內容壞掉或斷線就重試，逾時不重試（已經等了 10 秒）。最後仍失敗會丟出例外。"""
    url = "https://www.twse.com.tw/rwd/zh/fund/T86"
    params = {"date": query_date, "selectType": "ALL", "response": "json"}
    waits = _t86_retry_waits()
    for wait in (*waits, None):
        try:
            return requests.get(url, params=params, timeout=10, headers={'User-Agent': 'Mozilla/5.0'}).json()
        except requests.exceptions.Timeout:
            raise
        except (ValueError, requests.exceptions.ConnectionError) as exc:
            if wait is None:
                if waits:
                    _t86_cache["no_retry_until"] = time.monotonic() + T86_RETRY_PAUSE
                raise
            print(f"⚠️ 三大法人回應異常（{query_date}），{wait} 秒後重試：{type(exc).__name__}")
            time.sleep(wait)


def _fetch_t86_for_date(query_date):
    """向 TWSE 抓取指定日期的 T86 資料，成功回傳 dict，查無資料或抓取失敗回傳 None。

    抓取失敗（不是「還沒公布」）會記在 _t86_cache["failed_date"]，之後才知道要再試。
    """
    try:
        res = _request_t86(query_date)

        if res.get("stat") != "OK":
            return None

        fields = res.get("fields", [])
        rows = res.get("data", [])

        def col(name, default=None):
            return fields.index(name) if name in fields else default

        code_i = col("證券代號")
        name_i = col("證券名稱")
        foreign_i = col("外陸資買賣超股數(不含外資自營商)")
        trust_i = col("投信買賣超股數")
        dealer_i = col("自營商買賣超股數")
        total_i = col("三大法人買賣超股數")

        def to_int(s):
            try:
                return int(str(s).replace(",", ""))
            except (ValueError, TypeError):
                return 0

        result = {}
        for row in rows:
            code = row[code_i].strip()
            if _is_warrant_code(code):
                continue
            name = row[name_i].strip()
            foreign_net = to_int(row[foreign_i]) if foreign_i is not None else 0
            trust_net = to_int(row[trust_i]) if trust_i is not None else 0
            dealer_net = to_int(row[dealer_i]) if dealer_i is not None else 0
            total_net = to_int(row[total_i]) if total_i is not None else (foreign_net + trust_net + dealer_net)

            result[code] = {
                "name": name,
                "foreign_net_lots": shares_to_lots(foreign_net),
                "trust_net_lots": shares_to_lots(trust_net),
                "dealer_net_lots": shares_to_lots(dealer_net),
                "total_net_lots": shares_to_lots(total_net),
            }

        if not result:
            return None

        print(f"✅ T86 抓取成功（{query_date}），共 {len(rows)} 筆")
        return result
    except Exception as e:
        print(f"❌ 抓取三大法人資料錯誤（{query_date}）: {e}")
        _t86_cache["failed_date"] = query_date
        return None


def _is_warrant_code(code):
    """權證：六位純數字且不是 00 開頭（006201 這類是 ETF，要保留）。不蒐集也不存。"""
    code = str(code or "").strip()
    return len(code) == 6 and code.isdigit() and not code.startswith("00")


def save_t86_history(query_date, data):
    """
    把某一天的 T86 資料整批寫進 inst_history。
    query_date 格式 YYYYMMDD。同一天重複寫入會覆蓋（保持最新）。
    """
    if not data:
        return
    try:
        trade_date = datetime.strptime(query_date, "%Y%m%d").date()
    except ValueError:
        print(f"❌ save_t86_history 日期格式錯誤: {query_date}")
        return

    rows = [
        (
            code,
            trade_date,
            info.get("name", ""),
            info.get("foreign_net_lots", 0),
            info.get("trust_net_lots", 0),
            info.get("dealer_net_lots", 0),
            info.get("total_net_lots", 0),
        )
        for code, info in data.items()
        if not _is_warrant_code(code)
    ]

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        execute_values(
            cursor,
            """
            INSERT INTO inst_history
                (code, trade_date, name, foreign_net_lots,
                 trust_net_lots, dealer_net_lots, total_net_lots)
            VALUES %s
            ON CONFLICT (code, trade_date) DO UPDATE SET
                name = EXCLUDED.name,
                foreign_net_lots = EXCLUDED.foreign_net_lots,
                trust_net_lots = EXCLUDED.trust_net_lots,
                dealer_net_lots = EXCLUDED.dealer_net_lots,
                total_net_lots = EXCLUDED.total_net_lots
            """,
            rows,
            page_size=500,
        )
        conn.commit()
        cursor.close()
        _INST_STORE.changed()
        print(f"💾 已存入 T86 歷史（{query_date}），共 {len(rows)} 檔")
    except Exception as e:
        try:
            conn.rollback()
        except Exception as rollback_error:
            print(f"⚠️ T86 連線已中斷，略過 rollback（{type(rollback_error).__name__}）")
        print(f"❌ 寫入 T86 歷史失敗（{query_date}）: {e}")
    finally:
        release_db_connection(conn)

_T86_REVISION_KEY = "t86_revision:v1"

_T86_REVISION_JOB = {"at": 0.0, "running": False, "done": set()}


def _t86_revision_slot(now):
    """這個時間該做哪一次更正：晚上 20 點後、或隔天早上 7–9 點；其他時間回 None。"""
    if now.weekday() < 5 and now.hour >= 20:
        return "%s:pm" % now.date().isoformat()
    if 1 <= now.weekday() <= 5 and 7 <= now.hour < 9:
        return "%s:am" % now.date().isoformat()
    return None


def _inst_query(sql, params):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(sql, params or None)
        rows = cur.fetchall()
        conn.rollback()
        cur.close()
        return rows
    finally:
        release_db_connection(conn)

_INST_STORE = inst_store.InstStore(_inst_query, lambda: taiwan_today())


def _t86_stored_days(limit):
    """資料庫裡最近幾個法人交易日，以及各日每檔的數字（用來比對有沒有被更正）。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT trade_date FROM inst_history "
                       "ORDER BY trade_date DESC LIMIT %s", (limit,))
        days = [row[0] for row in cursor.fetchall()]
        stored = {}
        for day in days:
            cursor.execute("SELECT code, foreign_net_lots, trust_net_lots, dealer_net_lots, "
                           "total_net_lots FROM inst_history WHERE trade_date = %s", (day,))
            stored[day.strftime("%Y%m%d")] = {row[0]: tuple(row[1:]) for row in cursor.fetchall()}
        cursor.close()
        return stored
    finally:
        release_db_connection(conn)


def _t86_changed_rows(data, before):
    """官方現在的數字跟已存的不一樣（或原本沒有）的那幾檔。"""
    fields = ("foreign_net_lots", "trust_net_lots", "dealer_net_lots", "total_net_lots")
    return {code: info for code, info in (data or {}).items()
            if before.get(code) != tuple(info.get(key, 0) for key in fields)}


def _revise_t86_history(limit=2):
    """證交所晚間會回頭修正 T86，下午抓到的不一定是最後版本：重抓最近幾天、只寫有變的列。

    上櫃只更正最新一天。
    回傳 (更正列數, 抓不到的日期清單)。
    """
    stored = _t86_stored_days(limit)
    changed_total, failed = 0, []
    for index, (day, before) in enumerate(sorted(stored.items(), reverse=True)):
        if index:
            time.sleep(3)  # 證交所連續請求太快會擋
        data = _fetch_t86_for_date(day)
        if not data:
            failed.append(day)
            continue
        if index == 0:
            data.update(fetch_tpex_for_day(day) or {})
        changed = _t86_changed_rows(data, before)
        if changed:
            save_t86_history(day, changed)
            changed_total += len(changed)
            print("🔁 法人資料更正（%s）：%s 檔" % (day, len(changed)), flush=True)
    return changed_total, failed


def _run_t86_revision(slot):
    saved = _load_shared_data_snapshot(_T86_REVISION_KEY, max_age_seconds=400 * 86400)
    payload = (saved or {}).get("payload") or {}
    if payload.get("slot") == slot:
        return True
    # 第一次上線時把近 10 個交易日整批對過一次，之後每次只看最近 2 天
    changed, failed = _revise_t86_history(2 if payload.get("backfilled") else 10)
    if changed:
        _t86_cache["cache_date"] = None  # 下次讀取改用資料庫裡的新數字
        _start_chips_background_refresh()
        _start_turning_background_refresh()
    if failed:
        return False
    _save_shared_data_snapshot(_T86_REVISION_KEY, {"slot": slot, "backfilled": True, "changed": changed},
                               data_date=None, source_meta={"source": "TWSE T86 更正"})
    return True

_OTC_FILL = {"at": 0.0, "running": False, "done": None}


def _otc_institutional_rows(day):
    """某交易日已存的法人檔數 (上市, 上櫃)；用公司基本資料的市場別分。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""SELECT COUNT(*) FILTER (WHERE s.market = '上市'), COUNT(*) FILTER (WHERE s.market = '上櫃')
                          FROM inst_history h JOIN stock_info s ON s.code = h.code WHERE h.trade_date = %s""", (day,))
        listed, otc = cursor.fetchone()
        conn.rollback()
        cursor.close()
        return int(listed or 0), int(otc or 0)
    finally:
        release_db_connection(conn)

_INST_GAP = {"at": 0.0, "note": ""}


def _institutional_gap_note():
    """法人資料沒到齊時給畫面看的一句話；齊全就是空字串。快取 2 分鐘。"""
    if time.time() - _INST_GAP["at"] < 120:
        return _INST_GAP["note"]
    note = ""
    try:
        now, latest = taiwan_now(), _latest_inst_history_date()
        if latest:
            listed, otc = _otc_institutional_rows(latest)
            if listed and otc < 300:
                note = f"上櫃股票 {latest.month}/{latest.day} 的法人還沒到，到了會自動補"
            elif latest < now.date() and now.hour >= 17 and is_twse_trading_day(now.date()):
                note = "今天的法人還沒到，到了會自動補"
    except Exception as exc:
        print("⚠️ 檢查法人是否到齊失敗：%s" % type(exc).__name__, flush=True)
    _INST_GAP.update(at=time.time(), note=note)
    return note


def _fill_missing_otc(day):
    """上市已進來、上櫃卻沒跟上時補抓；回傳是否已齊全。"""
    listed, otc = _otc_institutional_rows(day)
    if not listed:
        return False  # 上市都還沒公布，等一般排程
    if otc >= 300:
        return True
    data = fetch_tpex_for_day(day.strftime("%Y%m%d"))
    if not data:
        return False
    save_t86_history(day.strftime("%Y%m%d"), data)
    if _otc_institutional_rows(day)[1] < 300:
        return False
    print("🔁 上櫃法人補齊（%s）：%s 檔" % (day, len(data)), flush=True)
    _t86_cache["cache_date"] = None
    _start_chips_background_refresh()
    _start_turning_background_refresh()
    return True


def _queue_otc_fill(now):
    """收盤後 15:30 起每 10 分鐘看一次，上櫃法人缺了就補，不必等晚上 20 點的更正。"""
    day, job = now.date(), _OTC_FILL
    if (now.weekday() >= 5 or not (15, 30) <= (now.hour, now.minute) <= (23, 50) or job["running"]
            or job["done"] == day or time.time() - job["at"] < 600 or not is_twse_trading_day(day)):
        return
    job.update(at=time.time(), running=True)

    def run():
        try:
            with _T86_REFRESH_LOCK:
                if _fill_missing_otc(day):
                    job["done"] = day
        except Exception as exc:
            print("⚠️ 上櫃法人補抓失敗：%s" % type(exc).__name__, flush=True)
        finally:
            job["running"] = False

    threading.Thread(target=run, name="otc-fill", daemon=True).start()


def _queue_t86_revision(now):
    """背景排程呼叫：每個時段成功一次；抓不到就 30 分鐘後再試。"""
    slot = _t86_revision_slot(now)
    job = _T86_REVISION_JOB
    if not slot or job["running"] or slot in job["done"] or time.time() - job["at"] < 30 * 60:
        return
    job.update(at=time.time(), running=True)

    def run():
        try:
            # 跟一般抓取共用一把鎖，避免同時各抓一份兩萬列
            with _T86_REFRESH_LOCK:
                ok = _run_t86_revision(slot)
            if ok:
                job["done"].add(slot)
        except Exception as exc:
            print("⚠️ 法人資料更正失敗：%s" % type(exc).__name__, flush=True)
        finally:
            job["running"] = False

    threading.Thread(target=run, name="t86-revision", daemon=True).start()


def get_consecutive_days(code, direction="buy", max_days=20):
    """
    從 inst_history 算「三大法人連續買超（或賣超）天數」。
    direction: "buy" 看連續買超，"sell" 看連續賣超。
    只算最近 max_days 個有紀錄的交易日；資料不足就回傳目前算得出的天數。
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT total_net_lots FROM inst_history
            WHERE code = %s
            ORDER BY trade_date DESC
            LIMIT %s
            """,
            (str(code).strip(), max_days),
        )
        rows = cursor.fetchall()
        cursor.close()
    except Exception as e:
        print(f"❌ 查詢連續買賣超失敗（{code}）: {e}")
        return 0
    finally:
        release_db_connection(conn)

    streak = 0
    for (lots,) in rows:
        lots = lots or 0
        if direction == "buy" and lots > 0:
            streak += 1
        elif direction == "sell" and lots < 0:
            streak += 1
        else:
            break
    return streak


def get_investor_breakdown(codes, days=10):
    """
    分別取外資、投信、自營商的近 N 日累計買超與連續買超天數。

    為什麼要拆開看：三大法人合計是三種完全不同的人加在一起，
    同樣「合計買超 3,000 張」可能是投信在建倉，也可能只是自營商的
    權證避險部位，訊號價值差很多。
      外資　量最大，但常是 MSCI 調權重、ETF 被動調整，未必代表看好
      投信　要對基金績效負責，通常做過研究才買，連續買最有參考價值
      自營　很大一部分是發行權證後的避險，今天買明天沖是常態

    回傳 {code: {"foreign": {...}, "trust": {...}, "dealer": {...}}}
    每個內含 cum（累計張數）與 streak（連續買超天數）。
    """
    codes = [str(c).strip() for c in codes if c]
    if not codes:
        return {}

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT code, trade_date, foreign_net_lots, trust_net_lots, dealer_net_lots
            FROM inst_history
            WHERE code = ANY(%s) AND trade_date >= (
                SELECT MIN(d) FROM (
                    SELECT DISTINCT trade_date AS d FROM inst_history
                    ORDER BY d DESC LIMIT %s
                ) recent
            )
            ORDER BY code, trade_date DESC
            """,
            (codes, days),
        )
        rows = cursor.fetchall()
        cursor.close()
    except Exception as e:
        print(f"❌ 查詢法人分項失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)

    series = {}
    for code, _d, f, t, dl in rows:
        series.setdefault(code, []).append((f or 0, t or 0, dl or 0))

    result = {}
    for code in codes:
        hist = series.get(code, [])
        entry = {}
        for idx, key in enumerate(("foreign", "trust", "dealer")):
            vals = [h[idx] for h in hist]
            streak = 0
            for v in vals:                 # 已是日期新到舊
                if v > 0:
                    streak += 1
                else:
                    break
            entry[key] = {"cum": sum(vals), "streak": streak,
                          "today": vals[0] if vals else 0}
        result[code] = entry
    return result


def describe_investor_breakdown(bd, compact=False):
    """
    把三方拆解講成人看得懂的樣子，並點出誰是主導方。

    只在訊號夠明確時才下註解。判斷門檻用「相對比例」而非固定張數：
    200 張對中小型股是大事，對台積電只是零頭，用固定值會讓大型股
    每天都觸發同一句話，那行字就完全沒有資訊量了。
    """
    if not bd:
        return None
    f, t, d = bd["foreign"], bd["trust"], bd["dealer"]

    def line(icon, label, x):
        streak = f"　連買 {x['streak']} 日" if x["streak"] >= 2 else ""
        return f"{icon} {label} {x['cum']:+,} 張{streak}"

    lines = [line("🌐", "外資", f), line("🏦", "投信", t), line("🏭", "自營", d)]

    mags = {"外資": abs(f["cum"]), "投信": abs(t["cum"]), "自營": abs(d["cum"])}
    activity = sum(mags.values())
    note = None

    # 整體量太小就不解讀——三方各買幾十張是雜訊，不是訊號
    if activity >= 300:
        top = max(mags, key=mags.get)
        others = sorted((v for k, v in mags.items() if k != top), reverse=True)
        vals = {"外資": f, "投信": t, "自營": d}[top]

        # 主導方：要明顯超過第二名（兩倍以上），否則只是三方都有在動
        if mags[top] >= others[0] * 2 and mags[top] >= activity * 0.5:
            side = "買超" if vals["cum"] > 0 else "賣超"
            if top == "投信":
                note = (f"投信主導{side}"
                        + ("，且連續買進，通常代表有研究支撐"
                           if vals["streak"] >= 3 and vals["cum"] > 0 else ""))
            elif top == "自營":
                note = "自營主導，可能含權證避險部位，訊號價值較低"
            else:
                note = f"外資主導{side}，留意是否為指數成分調整所致"

        # 分歧：投信與外資方向相反，且「兩邊力道相當」才算真的分歧。
        # 一邊幾千張、另一邊幾百張不是分歧，那是其中一方在主導、
        # 另一方只是小幅調節——用比例判斷才分得出這兩種情況。
        lo, hi = sorted([abs(t["cum"]), abs(f["cum"])])
        if (t["cum"] * f["cum"] < 0 and hi >= activity * 0.3
                and lo >= hi * 0.5 and lo >= 500):
            buyer, seller = (("投信", t), ("外資", f)) if t["cum"] > 0 else (("外資", f), ("投信", t))
            note = (f"{buyer[0]}買 {buyer[1]['cum']:+,} 張、{seller[0]}賣 {seller[1]['cum']:+,} 張，"
                    "力道相當，看法分歧")

    if note:
        lines.append(f"　→ {note}")
    return ("　".join(lines[:3]) if compact else "\n".join(lines))


def get_consecutive_days_batch(codes, direction="buy", max_days=20):
    """
    一次查多檔股票的連續買（賣）超天數，只打一次資料庫。
    回傳 {code: streak}。黑馬／雷達要掃幾十檔，用這個比逐檔查快很多。
    """
    codes = list(dict.fromkeys(str(c).strip() for c in codes))
    if not codes:
        return {}
    max_days = max(0, int(max_days))
    if not max_days:
        return {code: 0 for code in codes}

    keep = "> 0" if direction == "buy" else "< 0"
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        # 連續天數在資料庫裡數完，每檔只回一列，不把 20 天明細整批搬回來。
        cursor.execute(
            f"""
            SELECT wanted.code,
                   COALESCE(MIN(h.nth) FILTER (WHERE NOT COALESCE(h.total_net_lots, 0) {keep}) - 1, COUNT(h.nth))
            FROM unnest(%s::text[]) AS wanted(code)
            LEFT JOIN LATERAL (
                SELECT total_net_lots, ROW_NUMBER() OVER (ORDER BY trade_date DESC) AS nth
                FROM inst_history
                WHERE code = wanted.code
                ORDER BY trade_date DESC LIMIT %s
            ) h ON TRUE
            GROUP BY wanted.code
            """,
            (codes, max_days),
        )
        rows = cursor.fetchall()
        cursor.close()
    except Exception as e:
        print(f"❌ 批次查詢連續買賣超失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)

    return {**{code: 0 for code in codes}, **{code: int(days) for code, days in rows}}


def get_top_by_investor(investor="trust", direction="buy", days=10, top_n=10,
                        min_days=None):
    """
    依「單一法人」的近 N 日累計買賣超排名，而不是三大法人合計。

    合計會把三種完全不同的人加在一起：外資常是指數被動調整、
    自營多為權證避險、投信才是做過研究的主動買盤。
    要看「誰在認養」就必須分開排，合計排行看不出來。

    「認養」的定義不只是量大，還要有持續性——連續幾天小買，
    比單日大買更像在建倉。所以同時要求累計量與買超天數。

    investor: foreign / trust / dealer
    direction: buy（買超）/ sell（賣超）
    min_days: 至少要有幾天站在該方向；None 表示不限
    回傳 [(code, name, 累計張數, 該方向天數, 總天數), ...]
    """
    col = {"foreign": "foreign_net_lots",
           "trust": "trust_net_lots",
           "dealer": "dealer_net_lots"}.get(investor, "trust_net_lots")
    sign = ">" if direction == "buy" else "<"
    order = "DESC" if direction == "buy" else "ASC"
    having = f"SUM(h.{col}) {sign} 0"
    if min_days:
        having += f" AND COUNT(*) FILTER (WHERE h.{col} {sign} 0) >= {int(min_days)}"

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            WITH recent AS (
                SELECT DISTINCT trade_date FROM inst_history
                ORDER BY trade_date DESC LIMIT %s
            )
            SELECT h.code,
                   MAX(h.name) AS name,
                   SUM(h.{col}) AS cum,
                   COUNT(*) FILTER (WHERE h.{col} {sign} 0) AS hit_days,
                   COUNT(*) AS total_days
            FROM inst_history h
            JOIN recent r ON h.trade_date = r.trade_date
            WHERE length(h.code) = 4 AND h.code ~ '^[0-9]+$'
              AND h.code NOT LIKE '00%%'
            GROUP BY h.code
            HAVING {having}
            ORDER BY SUM(h.{col}) {order}
            LIMIT %s
            """,
            (days, top_n),
        )
        rows = cursor.fetchall()
        cursor.close()
        return [(r[0], r[1], r[2] or 0, r[3] or 0, r[4] or 0) for r in rows]
    except Exception as e:
        print(f"❌ 查詢 {investor} 排行失敗: {e}")
        return []
    finally:
        release_db_connection(conn)


def get_both_side_codes(direction="buy", days=10, top_n=10, min_days=6):
    """
    外資與投信「同方向」的標的。

    兩者立場不同卻同時站在同一邊，比單一法人的動作更值得注意——
    外資的被動調整與投信的主動研究同時指向同一檔，
    巧合的機率比較低。
    回傳 [(code, name, 外資張數, 投信張數, 合計), ...]
    """
    sign = ">" if direction == "buy" else "<"
    order = "DESC" if direction == "buy" else "ASC"
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            WITH recent AS (
                SELECT DISTINCT trade_date FROM inst_history
                ORDER BY trade_date DESC LIMIT %s
            )
            SELECT h.code, MAX(h.name),
                   SUM(h.foreign_net_lots) AS f,
                   SUM(h.trust_net_lots) AS t,
                   COUNT(*) FILTER (
                       WHERE h.foreign_net_lots {sign} 0
                         AND h.trust_net_lots {sign} 0) AS both_days
            FROM inst_history h
            JOIN recent r ON h.trade_date = r.trade_date
            WHERE length(h.code) = 4 AND h.code ~ '^[0-9]+$'
              AND h.code NOT LIKE '00%%'
            GROUP BY h.code
            HAVING SUM(h.foreign_net_lots) {sign} 0
               AND SUM(h.trust_net_lots) {sign} 0
               AND COUNT(*) FILTER (
                       WHERE h.foreign_net_lots {sign} 0
                         AND h.trust_net_lots {sign} 0) >= %s
            ORDER BY (SUM(h.foreign_net_lots) + SUM(h.trust_net_lots)) {order}
            LIMIT %s
            """,
            (days, min_days, top_n),
        )
        rows = cursor.fetchall()
        cursor.close()
        return [(r[0], r[1], r[2] or 0, r[3] or 0, (r[2] or 0) + (r[3] or 0))
                for r in rows]
    except Exception as e:
        print(f"❌ 查詢雙方同向失敗: {e}")
        return []
    finally:
        release_db_connection(conn)


def get_institutional_shift_candidates(prior_days=5, top_n=12):
    """找出近幾日法人方向反轉或異常放大的標的；只使用已保存的 T86 歷史。"""
    try:
        prior_days = max(3, int(prior_days))
        top_n = max(1, int(top_n))
    except (TypeError, ValueError):
        prior_days, top_n = 5, 12
    try:
        window = _INST_STORE.window()
    except Exception as exc:
        print(f"❌ 查詢法人方向突變失敗: {exc}")
        return []
    dates = sorted({row[1] for row in window}, reverse=True)[:prior_days + 1]
    if len(dates) < prior_days + 1:
        return []
    latest_date = dates[0]
    wanted = set(dates)
    rows = [(code, name, day, foreign, trust, dealer, total)
            for code, day, name, foreign, trust, dealer, total in window if day in wanted]

    by_code = {}
    for code, name, trade_date, foreign, trust, dealer, total in rows:
        item = by_code.setdefault(str(code), {"name": name or code, "rows": {}})
        item["rows"][trade_date] = {
            "foreign": int(foreign or 0),
            "trust": int(trust or 0),
            "dealer": int(dealer or 0),
            "total": int(total or 0),
        }

    investor_names = {"foreign": "外資", "trust": "投信", "dealer": "自營商"}
    candidates = []
    for code, item in by_code.items():
        latest = item["rows"].get(latest_date)
        prior = [item["rows"][d] for d in dates[1:] if d in item["rows"]]
        if not latest or len(prior) < prior_days:
            continue

        prior_avg = {
            key: sum(row[key] for row in prior) / len(prior)
            for key in ("foreign", "trust", "dealer", "total")
        }
        current_total = latest["total"]
        prior_total = prior_avg["total"]
        changed = []
        for key in ("foreign", "trust", "dealer"):
            current = latest[key]
            before = prior_avg[key]
            if current > 0 and before < 0:
                changed.append(f"{investor_names[key]}轉買")
            elif current < 0 and before > 0:
                changed.append(f"{investor_names[key]}轉賣")

        total_reversal = ((current_total > 0 and prior_total < 0) or
                          (current_total < 0 and prior_total > 0))
        avg_abs_total = sum(abs(row["total"]) for row in prior) / len(prior)
        magnitude_ratio = (abs(current_total) / avg_abs_total
                           if avg_abs_total > 0 else 0.0)
        magnitude_spike = (current_total != 0 and avg_abs_total > 0 and
                           magnitude_ratio >= 2.5)
        if not total_reversal and not changed and not magnitude_spike:
            continue

        current_signs = [latest[key] > 0 for key in ("foreign", "trust", "dealer")]
        current_neg_signs = [latest[key] < 0 for key in ("foreign", "trust", "dealer")]
        if all(current_signs):
            consensus = "三方同步買超"
        elif all(current_neg_signs):
            consensus = "三方同步賣超"
        elif ((latest["foreign"] > 0 and latest["trust"] > 0) or
              (latest["foreign"] < 0 and latest["trust"] < 0)):
            consensus = "外資、投信同向"
        else:
            consensus = "法人分歧"

        if total_reversal:
            event_type = "賣轉買" if current_total > 0 else "買轉賣"
            priority = 3
        elif changed:
            event_type = "單一法人轉向"
            priority = 2
        else:
            event_type = "買超放大" if current_total > 0 else "賣超放大"
            priority = 1
        priority += min(len(changed), 2)
        if magnitude_spike:
            priority += 1

        candidates.append({
            "code": code,
            "name": str(item["name"] or code),
            "event_type": event_type,
            "current_total_lots": current_total,
            "prior_avg_total_lots": round(prior_total, 1),
            "magnitude_ratio": round(magnitude_ratio, 2),
            "investor_changes": changed[:3],
            "consensus": consensus,
            "current": {key: latest[key] for key in ("foreign", "trust", "dealer", "total")},
            "prior_avg": {key: round(prior_avg[key], 1) for key in ("foreign", "trust", "dealer", "total")},
            "prior_days": len(prior),
            "data_date": str(latest_date),
            "priority": priority,
        })

    candidates.sort(key=lambda x: (x["priority"], abs(x["current_total_lots"]), x["code"]),
                    reverse=True)
    for item in candidates:
        item.pop("priority", None)
    return candidates[:top_n]

_TURNING_OBSERVATION_CACHE = {"at": 0, "data": None}

# 轉折頁需要比一般即時報價更穩定的批次快取；T86 與收盤資料更新後由 warmup 重建。
TURNING_OBSERVATION_CACHE_SECONDS = 900

TURNING_OBSERVATION_SHARED_MAX_AGE = 900

TURNING_OBSERVATION_SNAPSHOT_KEY = "turning_observation"

# 3：轉折項目新增 breakout（價格突破狀態）欄位。
# 版本要往上加，否則舊快照（沒有該欄位）會通過驗證被直接沿用，
# 畫面就永遠看不到新標示，而且不會有任何錯誤訊息。
TURNING_OBSERVATION_SCHEMA_VERSION = 4  # 4: 方向只依三大法人合計買賣超；新增 price_date／turnover

_OFFICIAL_DAY_CACHE = {"at": 0.0, "day": None, "rows": {}}


def _official_day_rows():
    """證交所＋櫃買最新一個交易日的正式收盤資料：(日期, {代號: {close, change, volume, value}})。
    成交金額是官方「成交金額」，不是收盤價×成交股數（兩者會差好幾個百分點）。"""
    now = time.time()
    cache = _OFFICIAL_DAY_CACHE
    if cache["rows"] and now - cache["at"] < 600:
        return cache["day"], cache["rows"]
    try:
        import hot_rank
        days = hot_rank.collect_days(taiwan_now().replace(tzinfo=None), requests,
                                     _HotRankDayStore(), need=1)
    except Exception as exc:
        print(f"⚠️ 讀取官方當日收盤失敗: {type(exc).__name__}", flush=True)
        return cache["day"], cache["rows"]
    if days:
        cache.update({"at": now, "day": days[0][0], "rows": days[0][1]})
    return cache["day"], cache["rows"]


def _official_turnover_billion(code, day_text):
    """該檔在 day_text（YYYY-MM-DD）那天的官方成交金額（億元）；日期對不上或查不到回 None。"""
    day, rows = _official_day_rows()
    if not day or str(day_text or "")[:10] != day.isoformat():
        return None
    row = rows.get(str(code))
    value = (row or {}).get("value")
    return round(float(value) / 100_000_000, 2) if value else None

_LATEST_INST_DATE_CACHE = {"at": 0.0, "date": None}


def _latest_inst_history_date():
    """inst_history 最新交易日；快取 5 分鐘。轉折用它判斷快照是不是最新。"""
    now = time.time()
    if now - _LATEST_INST_DATE_CACHE["at"] < 300 and _LATEST_INST_DATE_CACHE["date"]:
        return _LATEST_INST_DATE_CACHE["date"]
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT MAX(trade_date) FROM inst_history")
        row = cur.fetchone()
        cur.close()
        latest = row[0] if row else None
    except Exception as exc:
        print(f"⚠️ 讀取法人最新日期失敗: {exc}")
        return _LATEST_INST_DATE_CACHE["date"]
    finally:
        release_db_connection(conn)
    if latest:
        _LATEST_INST_DATE_CACHE.update({"at": now, "date": latest})
    return latest


def _turning_payload_is_current(payload):
    """轉折快照的法人資料日，要等於資料庫裡最新的法人交易日才算最新。"""
    if not isinstance(payload, dict):
        return False
    data_date = _leaderboard_date(payload.get("data_date"))
    latest = _latest_inst_history_date()
    if not data_date or not latest:
        return False
    try:
        return data_date >= latest
    except TypeError:
        return False


def build_turning_observation(limit=60, prior_days=5, force_refresh=False):
    """以真實法人轉向搭配價格、均線與量能，建立轉折觀察三狀態。"""
    try:
        limit = max(10, min(int(limit), 120))
        prior_days = max(3, min(int(prior_days), 10))
    except (TypeError, ValueError):
        limit, prior_days = 60, 5
    now = time.time()
    with _realtime_cache_lock:
        cached = _TURNING_OBSERVATION_CACHE.get("data")
        if (not force_refresh and cached is not None and
                now - _TURNING_OBSERVATION_CACHE.get("at", 0) < TURNING_OBSERVATION_CACHE_SECONDS
                and _turning_payload_is_current(cached)):
            return cached

    # 多 worker／重啟後先讀共享快照；這一步避免每個使用者重新並行抓數十檔 3mo 行情。
    try:
        shared = (None if force_refresh else _load_shared_data_snapshot(
            TURNING_OBSERVATION_SNAPSHOT_KEY,
            max_age_seconds=TURNING_OBSERVATION_SHARED_MAX_AGE))
        shared_payload = (shared.get("payload") if shared else None) or {}
        if (isinstance(shared_payload, dict) and isinstance(shared_payload.get("items"), list)
                and int(shared_payload.get("schema_version") or 0) >= TURNING_OBSERVATION_SCHEMA_VERSION
                and _turning_payload_is_current(shared_payload)
                and all(isinstance(item, dict) and item.get("reason_details")
                        for item in shared_payload.get("items") or [])):
            with _realtime_cache_lock:
                _TURNING_OBSERVATION_CACHE.update({"at": now, "data": shared_payload})
            return shared_payload
    except Exception as exc:
        print(f"⚠️ 讀取轉折觀察共享快照失敗: {exc}")

    institutional = get_institutional_shift_candidates(prior_days=prior_days, top_n=limit)
    if not institutional:
        result = {"data_date": None, "prior_days": prior_days, "items": []}
        with _realtime_cache_lock:
            _TURNING_OBSERVATION_CACHE["at"] = time.time()
            _TURNING_OBSERVATION_CACHE["data"] = result
        try:
            _save_shared_data_snapshot(
                TURNING_OBSERVATION_SNAPSHOT_KEY, result,
                data_date=taiwan_today(),
                source_meta={"source": "turning_observation", "item_count": 0})
        except Exception as exc:
            print(f"⚠️ 保存轉折觀察空快照失敗: {exc}")
        return result

    codes = [item.get("code") for item in institutional if item.get("code")]
    # 1mo 已涵蓋 20 日均線與近期位階；只有少數新上市／資料缺口標的才回補 3mo。
    # 抓 3mo 而不是 1mo：壓力位要用近 60 日高點判斷，
    # 只抓 20 根日K 時 high_60d 永遠是 None，程式就會走到
    # 「無壓力位」那條分支——但那不是真的沒有壓力，是根本沒看到。
    #
    # 實際發生過：良維 6290 收 270、頭上 6 月有 375、7 月有 320 的套牢區，
    # 畫面卻寫「無壓力位」。20 日的視野看不到三個月前的高點。
    #
    # 同時也讓 20/60 均線交叉與 MACD 算得出來（都需要 60 根以上）。
    prices = get_realtime_stocks_bulk(codes, workers=8, rng="3mo")
    fallback_codes = [code for code in codes
                      if len((prices.get(code) or {}).get("closes") or []) < 20]
    if fallback_codes:
        prices.update(get_realtime_stocks_bulk(fallback_codes, workers=12, rng="3mo"))
    items = []
    state_order = {"confirmed": 3, "observing": 2, "invalid": 1}
    for inst_item in institutional:
        code = str(inst_item.get("code") or "")
        stock = prices.get(code) or {}
        close = stock.get("close")
        if close is None:
            continue
        series = [float(x) for x in (stock.get("closes") or []) if x not in (None, 0)]
        if len(series) < 3:
            continue
        prev_close = series[-2]
        ma20 = stock.get("ma20")
        prev_window = series[:-1][-20:]
        prev_ma20 = sum(prev_window) / len(prev_window) if prev_window else None
        cross_up = bool(prev_ma20 and ma20 and prev_close < prev_ma20 <= close)
        cross_down = bool(prev_ma20 and ma20 and prev_close > prev_ma20 >= close)
        up_streak = int(stock.get("up_streak") or 0)
        down_streak = int(stock.get("down_streak") or 0)
        vol_ratio = float(stock.get("vol_ratio") or 0)
        broke_support = bool(stock.get("broke_support"))
        current_total = int(inst_item.get("current_total_lots") or 0)
        changes = inst_item.get("investor_changes") or []
        inst_up = current_total > 0 and (
            inst_item.get("event_type") == "賣轉買" or any("轉買" in str(x) for x in changes))
        inst_down = current_total < 0 and (
            inst_item.get("event_type") == "買轉賣" or any("轉賣" in str(x) for x in changes))
        direction = "up" if current_total > 0 else "down" if current_total < 0 else "neutral"
        if direction == "neutral":
            continue

        reasons = []
        score = 0
        if inst_up or inst_down:
            reasons.append("法人方向反轉")
            score += 1
        # 穿越月線要和法人同方向才算數；法人賣、股價卻站回月線是反證，不能加分
        if (direction == "up" and cross_up) or (direction == "down" and cross_down):
            reasons.append("站回20日均線" if cross_up else "跌破20日均線")
            score += 1
        if (direction == "up" and up_streak >= 2) or (direction == "down" and down_streak >= 2):
            reasons.append(f"連續{'上漲' if direction == 'up' else '下跌'} {up_streak if direction == 'up' else down_streak} 天")
            score += 1
        if vol_ratio >= 1.3:
            reasons.append(f"量能約20日均量 {vol_ratio:.1f} 倍")
            score += 1
        if (direction == "up" and not broke_support and close > (stock.get("low_20d") or close)):
            reasons.append("價格未跌破近期支撐")
            score += 1
        if direction == "down" and broke_support:
            reasons.append("近期支撐已跌破")
            score += 1

        invalid_reasons = []
        if direction == "up" and broke_support:
            support_reference = (stock.get("low_20d") or stock.get("low_60d")
                                 or stock.get("support"))
            try:
                if support_reference is not None and float(support_reference) >= float(close):
                    invalid_reasons.append(
                        f"現價 {float(close):,.2f} 已跌破近期支撐參考 {float(support_reference):,.2f}")
                else:
                    invalid_reasons.append(
                        f"現價 {float(close):,.2f} 下方未找到有效的近期支撐，支撐條件已失效")
            except (TypeError, ValueError):
                invalid_reasons.append(
                    f"現價 {float(close):,.2f} 已跌破近期支撐，支撐數值資料不足")
        if direction == "up" and down_streak >= 3:
            invalid_reasons.append(f"法人仍偏買方，但價格已連續下跌 {down_streak} 天")
        if direction == "down" and cross_up and up_streak >= 3:
            invalid_reasons.append(
                f"原本偏空，但收盤 {float(close):,.2f} 已站回20日均線 {float(ma20):,.2f}，且連續上漲 {up_streak} 天")
        if direction == "down" and cross_up and up_streak < 3:
            invalid_reasons.append(
                f"原本偏空，但收盤 {float(close):,.2f} 站回20日均線 {float(ma20):,.2f}")
        invalid = bool(invalid_reasons)
        reason_details = _turning_reason_details(
            inst_item, stock, direction, cross_up, cross_down,
            up_streak, down_streak, vol_ratio, broke_support, prior_days)
        if invalid:
            state = "invalid"
            state_label = "已失效"
            direction_label = "狀態已失效"
            state_reason = "；".join(invalid_reasons)
        elif score >= 3:
            state = "confirmed"
            state_label = "已確認"
            direction_label = "轉強" if direction == "up" else "轉弱"
            state_reason = "；".join(reason_details[:3]) or "已符合轉折確認條件"
        else:
            state = "observing"
            state_label = "觀察中"
            direction_label = "轉強" if direction == "up" else "轉弱"
            state_reason = "；".join(reason_details[:3]) or "目前資料不足以形成完整判讀"
        if invalid_reasons:
            reason_details = invalid_reasons + reason_details

        # 把「法人方向反轉」轉成使用者一眼可辨識的買賣流程；
        # event_type 與各法人 investor_changes 都來自已保存的 T86，不自行推測。
        # 方向只看三大法人「合計」買賣超的正負：合計賣超就不可能標「賣轉買」。
        # 單一法人（例如只有外資）轉買不改變合計方向，只放進說明文字。
        event_type = str(inst_item.get("event_type") or "")
        if current_total > 0:
            if event_type == "賣轉買":
                direction_flow, direction_flow_label = "sell_to_buy", "賣轉買"
            else:
                direction_flow, direction_flow_label = "buying_strength", "法人買超"
        elif current_total < 0:
            if event_type == "買轉賣":
                direction_flow, direction_flow_label = "buy_to_sell", "買轉賣"
            else:
                direction_flow, direction_flow_label = "selling_strength", "法人賣超"
        else:
            direction_flow, direction_flow_label = "unknown", "方向不明"

        items.append({
            "code": code,
            "name": inst_item.get("name") or stock_display_name(code, fallback=code),
            "direction": direction,
            "direction_label": direction_label,
            "direction_flow": direction_flow,
            "direction_flow_label": direction_flow_label,
            "state": state,
            "state_label": state_label,
            "state_reason": state_reason,
            "invalid_reasons": invalid_reasons,
            "event_type": inst_item.get("event_type") or "法人方向變化",
            "consensus": inst_item.get("consensus") or "法人分歧",
            "current_total_lots": current_total,
            "magnitude_ratio": inst_item.get("magnitude_ratio"),
            "reasons": reason_details[:4] or ["轉折細節資料不足，請以原始行情與法人明細核對"],
            "reason_details": reason_details[:10],
            "close": close,
            "pct": stock.get("pct"),
            "price_date": str(stock.get("close_date") or ""),
            "investor_changes": list(changes)[:3],
            "current": inst_item.get("current") or {},
            "prior_avg": inst_item.get("prior_avg") or {},
            "support": stock.get("support"),
            "resistance": stock.get("resistance"),
            "vol_ratio": vol_ratio,
            "data_date": inst_item.get("data_date"),
            "score": score,
            # 價格突破狀態。轉折本身只看法人方向，價格是否同步突破是另一回事——
            # 標出來讓人看得到「法人轉買而且價格也站上新高」跟
            # 「法人轉買但價格還在原地」的差別。
            # 只描述既有的位階事實，不新增篩選條件、不影響排序。
            "breakout": _breakout_label(stock),
        })
    items.sort(key=lambda x: (state_order.get(x["state"], 0), x["score"], abs(x["current_total_lots"])), reverse=True)
    result = {"schema_version": TURNING_OBSERVATION_SCHEMA_VERSION,
              "data_date": next((x.get("data_date") for x in items if x.get("data_date")), None),
              "prior_days": prior_days, "items": items[:limit]}
    with _realtime_cache_lock:
        _TURNING_OBSERVATION_CACHE["at"] = time.time()
        _TURNING_OBSERVATION_CACHE["data"] = result
    try:
        _save_shared_data_snapshot(
            TURNING_OBSERVATION_SNAPSHOT_KEY, result,
            data_date=result.get("data_date") or taiwan_today(),
            source_meta={"source": "turning_observation", "schema_version": TURNING_OBSERVATION_SCHEMA_VERSION,
                         "item_count": len(items),
                         "limit": limit, "prior_days": prior_days})
    except Exception as exc:
        print(f"⚠️ 保存轉折觀察共享快照失敗: {exc}")
    return result

_TURNING_REFRESH_LOCK = threading.Lock()

_TURNING_REFRESH_RUNNING = False

TURNING_STALE_SNAPSHOT_MAX_AGE_SECONDS = 7 * 86400


def _turning_snapshot_status(payload):
    """回傳轉折快照與是否為近三日資料；過舊資料只作暫存畫面並明示日期。"""
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        return False
    # 以資料庫裡最新的法人交易日為準：快照落後就不是最新，要重新整理。
    return _turning_payload_is_current(payload)


def _get_turning_web_snapshot():
    """網頁先取可用快照，不在 request 內執行完整轉折計算。"""
    now = time.time()
    with _realtime_cache_lock:
        cached = _TURNING_OBSERVATION_CACHE.get("data")
        cached_at = _TURNING_OBSERVATION_CACHE.get("at", 0)
        if cached is not None and now - cached_at < TURNING_OBSERVATION_CACHE_SECONDS:
            return cached, _turning_snapshot_status(cached), "記憶體快取"
    try:
        shared = _load_shared_data_snapshot(
            TURNING_OBSERVATION_SNAPSHOT_KEY,
            max_age_seconds=TURNING_STALE_SNAPSHOT_MAX_AGE_SECONDS)
        payload = (shared.get("payload") if shared else None) or {}
        if (isinstance(payload, dict) and isinstance(payload.get("items"), list)
                and int(payload.get("schema_version") or 0) >= TURNING_OBSERVATION_SCHEMA_VERSION
                and all(isinstance(item, dict) and item.get("reason_details")
                        for item in payload.get("items") or [])):
            with _realtime_cache_lock:
                _TURNING_OBSERVATION_CACHE.update({"at": now, "data": payload})
            return payload, _turning_snapshot_status(payload), "共享資料"
        if isinstance(payload, dict) and payload:
            return None, False, "舊版轉折資料"
    except Exception as exc:
        print(f"⚠️ 讀取轉折網頁快照失敗: {exc}")
    return None, False, "尚未建立資料"


def _start_turning_background_refresh():
    """每個 process 最多同時執行一個轉折刷新，避免多個使用者重複打外部行情。"""
    global _TURNING_REFRESH_RUNNING
    with _TURNING_REFRESH_LOCK:
        if _TURNING_REFRESH_RUNNING:
            return False
        _TURNING_REFRESH_RUNNING = True

    def worker():
        global _TURNING_REFRESH_RUNNING
        try:
            build_turning_observation(limit=60, prior_days=5, force_refresh=True)
        except Exception as exc:
            print(f"⚠️ 背景刷新轉折觀察失敗: {exc}")
        finally:
            with _TURNING_REFRESH_LOCK:
                _TURNING_REFRESH_RUNNING = False

    threading.Thread(target=worker, name="turning-refresh", daemon=True).start()
    return True


def build_chips_report(days=10):
    """
    籌碼超人：依「誰在買」分開列出，而不是把三大法人加在一起。

    排名用「金額」不是「張數」。用張數排會讓低價股整片霸榜——
    15 元的金融股買 10 萬張只要 15 億，1500 元的股票同樣金額只有 1,000 張。

    排版有兩個為了 LINE 而做的調整：
    1. 代號包在全形括號裡。「6805　116」這種「數字 空格 數字」會被 LINE
       判斷成電話號碼而變成藍色超連結，點下去還會跳出撥號——
       包起來就不會觸發偵測。
    2. 每區只給 3 檔、區塊間空行。LINE 沒有表格也不等寬，
       一檔佔兩行、每區五檔的話整則超過 50 行，滑到後面就忘了前面在看什麼。
    """
    hist_days = get_history_days_count()
    if hist_days < 3:
        return ("❌ 法人歷史還不夠\n\n"
                "籌碼超人要看「近 10 日誰在持續買賣」，"
                "至少需要幾個交易日的累積。\n"
                "資料每天由排程自動累積，過幾天再試。")

    inst = fetch_institutional_data() or {}
    actual = min(days, hist_days)
    TOP = 3

    raw = {
        "trust_buy": get_top_by_investor("trust", "buy", actual, 20, min_days=6),
        "foreign_buy": get_top_by_investor("foreign", "buy", actual, 20, min_days=6),
        "trust_sell": get_top_by_investor("trust", "sell", actual, 20, min_days=6),
    }
    both_buy = get_both_side_codes("buy", actual, 20, min_days=5)
    both_sell = get_both_side_codes("sell", actual, 20, min_days=5)

    all_codes = {c for rows in raw.values() for c, *_ in rows}
    all_codes |= {c for c, *_ in both_buy} | {c for c, *_ in both_sell}
    prices = get_realtime_stocks_bulk(list(all_codes), workers=16)

    def amount(code, lots):
        pr = prices.get(code)
        return (abs(lots) * 1000 * pr["close"] / 100_000_000) if pr else None

    def line(code, name, amt, hit=None, total=None):
        # 代號用全形括號包住，避免被當成電話號碼
        nm = (name or stock_display_name(code, inst))[:5]
        tail = f"・{hit}/{total}天" if hit is not None else ""
        return f"{nm}（{code}）{amt:,.0f}億{tail}"

    def block(title, note, rows, top_n=TOP):
        scored = []
        for code, name, cum, hit, total in rows:
            amt = amount(code, cum)
            if amt is not None:
                scored.append((amt, code, name, hit, total))
        scored.sort(reverse=True)
        out = [title, note] if note else [title]
        if not scored:
            out.append("近期無符合標的")
        out += [line(c, n, a, h, t) for a, c, n, h, t in scored[:top_n]]
        out.append("")
        return out

    def block_both(title, note, rows, top_n=TOP):
        scored = []
        for code, name, f_lots, t_lots, tot in rows:
            amt = amount(code, tot)
            if amt is not None:
                scored.append((amt, code, name))
        scored.sort(reverse=True)
        out = [title, note]
        if not scored:
            out.append("近期無符合標的")
        out += [line(c, n, a) for a, c, n in scored[:top_n]]
        out.append("")
        return out

    lines = [f"🦸 籌碼超人　近{actual}日", "把三大法人拆開看誰在買", ""]
    lines += block("🏦 投信認養",
                   "國內基金。要對績效負責，通常做過研究才買，連續買最有參考價值",
                   raw["trust_buy"])
    lines += block("🌐 外資認養",
                   "量最大，但常是指數調整或 ETF 被動買進，未必代表看好",
                   raw["foreign_buy"])
    lines += block_both("🔥 外資投信同買",
                        "兩種立場不同的資金同時站買方，巧合機率較低",
                        both_buy)
    lines += block("📉 投信調節",
                   "做研究的那批人正在減碼",
                   raw["trust_sell"])
    lines += block_both("❄️ 外資投信同賣",
                        "兩邊同時撤退，通常不是巧合",
                        both_sell)

    lines += [
        "─" * 12,
        "億＝該法人近10日買賣金額",
        "天數＝10日內幾天站同方向",
        "",
        "為什麼要拆開看：同樣「三大法人買超3千張」，",
        "可能是投信在建倉，也可能只是自營商的",
        "權證避險部位，兩者意義差很多。",
        "",
        "認養需 6/10 天以上持續同向，",
        "單日爆量隔天就跑的不算。",
        "只看籌碼，不含基本面與估值——",
        "法人買不代表便宜，法人賣不代表變壞。",
        "※ 上市＋上櫃，非投資建議",
    ]
    report = "\n".join(lines)
    return report[:4750] + "\n…（已截斷）" if len(report) > 4800 else report

_CHIPS_CACHE_SECONDS = 300

_chips_cache = {"at": 0, "result": None}

_chips_cache_lock = threading.Lock()

_CHIPS_REFRESH_LOCK = threading.Lock()

_CHIPS_REFRESH_RUNNING = False


def _start_chips_background_refresh():
    """籌碼網頁沒有快照時，背景執行一次完整整理，不讓 HTTP request 卡住。"""
    global _CHIPS_REFRESH_RUNNING
    with _CHIPS_REFRESH_LOCK:
        if _CHIPS_REFRESH_RUNNING:
            return False
        _CHIPS_REFRESH_RUNNING = True

    def worker():
        global _CHIPS_REFRESH_RUNNING
        try:
            build_chips_payload(force_refresh=True, persist=True)
            print("✅ 籌碼超人背景刷新完成")
        except Exception as exc:
            print("⚠️ 籌碼超人背景刷新失敗: %s" % exc)
        finally:
            with _CHIPS_REFRESH_LOCK:
                _CHIPS_REFRESH_RUNNING = False

    threading.Thread(target=worker, name="chips-refresh", daemon=True).start()
    return True


def _chips_data_date(value):
    """把法人資料日統一成 ISO 日期字串；無法確認時回傳 None。"""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        try:
            return date(int(text[:4]), int(text[4:6]), int(text[6:8])).isoformat()
        except ValueError:
            return None
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return None


def _chips_amount(price, lots):
    """沿用原本籌碼超人的換算：以整理當下股價將張數換算成億元。"""
    if not price or lots is None:
        return None
    try:
        return abs(float(lots)) * 1000 * float(price) / 100_000_000
    except (TypeError, ValueError):
        return None


def _chips_group_rows(rows, prices, both=False):
    """將法人 SQL 結果轉成可保存、可供 LINE／網頁共用的純 JSON 資料。"""
    scored = []
    for row in rows or []:
        if both:
            code, name, foreign_lots, trust_lots, total_lots = row
            lots = total_lots
            extra = {
                "foreign_lots": int(foreign_lots or 0),
                "trust_lots": int(trust_lots or 0),
            }
        else:
            code, name, lots, hit_days, total_days = row
            extra = {"hit_days": int(hit_days or 0),
                     "total_days": int(total_days or 0)}
        price = (prices.get(code) or {}).get("close")
        amount = _chips_amount(price, lots)
        if amount is None:
            continue
        item = {"code": str(code), "name": str(name or code),
                "lots": int(lots or 0), "amount_billion": round(amount, 4),
                "snapshot_price": float(price) if price is not None else None,
                **extra}
        scored.append(item)
    scored.sort(key=lambda x: (x["amount_billion"], x["code"]), reverse=True)
    return scored


def _chips_result_from_persisted():
    snapshot = _load_shared_data_snapshot("chips_superman")
    if not snapshot:
        return None
    payload = snapshot.get("payload")
    if not isinstance(payload, dict) or not payload.get("available"):
        return None
    groups = payload.get("groups")
    if not isinstance(groups, dict):
        return None
    # 法人突變必須保存當日外資／投信／自營商拆分；舊快照只有總張數時不可冒充完整資料。
    shifts = payload.get("institutional_shifts")
    if not isinstance(shifts, list):
        return None
    if any(not isinstance(item, dict) or not isinstance(item.get("current"), dict)
           for item in shifts):
        return None
    return {"payload": payload, "source": "持久化資料",
            "data_date": _chips_data_date(snapshot.get("data_date") or payload.get("data_date")),
            "computed_at": snapshot.get("computed_at")}


def build_chips_payload(days=10, force_refresh=False, persist=True,
                        allow_compute=True):
    """建立籌碼超人共同 payload；快照命中時不重跑五組法人查詢。"""
    now = time.time()
    if not force_refresh:
        cached = _chips_cache.get("result")
        if cached and now - _chips_cache.get("at", 0) < _CHIPS_CACHE_SECONDS:
            return cached
        persisted = _chips_result_from_persisted()
        if persisted:
            with _chips_cache_lock:
                _chips_cache.update({"at": now, "result": persisted})
            print("⚡ 籌碼超人改讀 Supabase 快照（資料日 %s）" %
                  (persisted.get("data_date") or "未標日期"))
            return persisted

    if not allow_compute:
        return {"payload": {"available": False, "building": True,
                             "history_days": None, "groups": {},
                             "institutional_shifts": []},
                "source": "整理中", "data_date": None,
                "computed_at": None}

    with _chips_cache_lock:
        if not force_refresh:
            cached = _chips_cache.get("result")
            if cached and time.time() - _chips_cache.get("at", 0) < _CHIPS_CACHE_SECONDS:
                return cached
        hist_days = get_history_days_count()
        if hist_days < 3:
            result = {"payload": {"available": False, "history_days": hist_days,
                                  "groups": {}},
                      "source": "資料不足", "data_date": None,
                      "computed_at": None}
            _chips_cache.update({"at": time.time(), "result": result})
            return result

        inst = dict(_t86_cache.get("data") or {})
        actual = min(int(days), hist_days)
        raw = {
            "trust_buy": get_top_by_investor("trust", "buy", actual, 20, min_days=6),
            "foreign_buy": get_top_by_investor("foreign", "buy", actual, 20, min_days=6),
            "trust_sell": get_top_by_investor("trust", "sell", actual, 20, min_days=6),
        }
        both_buy = get_both_side_codes("buy", actual, 20, min_days=5)
        both_sell = get_both_side_codes("sell", actual, 20, min_days=5)
        institutional_shifts = get_institutional_shift_candidates(
            prior_days=min(5, max(3, actual - 1)), top_n=12)
        all_codes = {c for rows in raw.values() for c, *_ in rows}
        all_codes |= {c for c, *_ in both_buy} | {c for c, *_ in both_sell}
        prices = get_realtime_stocks_bulk(list(all_codes), workers=16) if all_codes else {}
        groups = {
            "trust_buy": _chips_group_rows(raw["trust_buy"], prices),
            "foreign_buy": _chips_group_rows(raw["foreign_buy"], prices),
            "both_buy": _chips_group_rows(both_buy, prices, both=True),
            "trust_sell": _chips_group_rows(raw["trust_sell"], prices),
            "both_sell": _chips_group_rows(both_sell, prices, both=True),
        }
        # 排名是用資料庫的法人歷史算的，日期也以它為準；只看記憶體的話，
        # 剛重新啟動的程序沒有日期，整理好的結果就存不進快照，畫面一直停在舊資料。
        data_date = _chips_data_date(_latest_inst_history_date() or _t86_cache.get("data_date"))
        payload = {
            "available": True, "actual_days": actual,
            "history_days": hist_days,             "data_date": data_date,
            "groups": groups,
            "institutional_shifts": institutional_shifts,
            "shift_prior_days": min(5, max(3, actual - 1)),
            "amount_note": "金額以整理當下可取得的真實股價換算",

        }
        result = {"payload": payload, "source": "本次完整整理",
                  "data_date": data_date, "computed_at": taiwan_now().isoformat()}
        _chips_cache.update({"at": time.time(), "result": result})
        if persist and data_date:
            saved = _save_shared_data_snapshot(
                "chips_superman", payload, data_date=data_date,
                source_meta={"source": "chips_superman", "days": actual,
                             "group_count": len(groups),
                             "shift_count": len(institutional_shifts)},
            )
            print("💾 籌碼超人快照%s" % ("已保存" if saved else "保存失敗"))
        return result


def _refresh_chips_if_behind(result):
    """籌碼還沒整理好，或資料日落後最新法人交易日時，在背景補算一次；回傳是否需要補。"""
    payload = result.get("payload") if isinstance(result, dict) else None
    if not isinstance(payload, dict):
        return False
    try:
        if payload.get("available"):
            shown = _leaderboard_date(result.get("data_date") or payload.get("data_date"))
            latest = _latest_inst_history_date()
            if not latest or (shown and shown >= latest):
                return False
        elif not payload.get("building"):
            return False
        _start_chips_background_refresh()
        return True
    except Exception as exc:
        print(f"⚠️ 檢查籌碼資料日期失敗: {exc}")
        return False


def get_cumulative_net_buy_for_codes(codes, days=10, *, breakdown=False):
    """查指定股票近 N 個交易日的累計買超與買超天數。回傳 {code: (累計張數, 買超天數)}。"""
    codes = [str(c).strip() for c in codes]
    if not codes:
        return {}
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        extra = """
            , COUNT(h.total_net_lots), MIN(h.trade_date), MAX(h.trade_date),
              COUNT(h.foreign_net_lots), SUM(h.foreign_net_lots),
              COUNT(h.trust_net_lots), SUM(h.trust_net_lots),
              COUNT(h.dealer_net_lots), SUM(h.dealer_net_lots),
              json_agg(json_build_array(h.trade_date,h.total_net_lots,h.foreign_net_lots,
                        h.trust_net_lots,h.dealer_net_lots) ORDER BY h.trade_date DESC)
        """ if breakdown else ""
        cursor.execute(
            """
            WITH recent AS (
                SELECT DISTINCT trade_date FROM inst_history
                ORDER BY trade_date DESC LIMIT %s
            )
            SELECT h.code,
                   SUM(h.total_net_lots),
                   COUNT(*) FILTER (WHERE h.total_net_lots > 0)
            """ + extra + """
            FROM inst_history h
            JOIN recent r ON h.trade_date = r.trade_date
            WHERE h.code = ANY(%s)
            GROUP BY h.code
            """,
            (days, codes),
        )
        rows = cursor.fetchall()
        cursor.close()
        if breakdown:
            return {r[0]: (r[1], r[2] if r[3] else None, r[4:]) for r in rows}
        return {r[0]: (r[1] or 0, r[2] or 0) for r in rows}
    except Exception as e:
        print(f"❌ 查詢自選股累計買超失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)


def get_cumulative_net_buy(days=10, top_n=80, codes=None):
    """
    從 inst_history 撈「近 N 個交易日累計買超」前 top_n 名。
    這是黑馬候選池的來源——長線佈局往往是「量小但持續」，
    看單日買超排行會漏掉那種每天買 800 張、連買 15 天的股票。
    codes 若給定，只在該清單內排名——這對「依類股分別選股」很重要：
    全市場共用一份排行時，電子股的買超量遠大於傳產與金融，
    傳產股會被擠到幾百名之外，篩選後就整頁空白。
    回傳 [(code, name, 累計張數, 有買超的天數), ...]
    """
    # 不用「%s IS NULL OR ...」這種寫法：psycopg2 無法推斷該參數的型別，
    # 會直接丟型別錯誤，而錯誤被 except 吃掉後只會回傳空清單，
    # 表面上看起來像「這個類股沒有標的」，實際上是查詢從沒成功過。
    code_clause = ""
    params = [days]
    if codes is not None:
        if not codes:
            return []
        code_clause = "AND h.code = ANY(%s)"
        params.append(list(codes))
    params.append(top_n)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            WITH recent AS (
                SELECT DISTINCT trade_date FROM inst_history
                ORDER BY trade_date DESC LIMIT %s
            )
            SELECT h.code,
                   MAX(h.name) AS name,
                   SUM(h.total_net_lots) AS cum_lots,
                   COUNT(*) FILTER (WHERE h.total_net_lots > 0) AS buy_days
            FROM inst_history h
            JOIN recent r ON h.trade_date = r.trade_date
            WHERE length(h.code) = 4 AND h.code ~ '^[0-9]+$'
              AND h.code NOT LIKE '00%%'
              {code_clause}
            GROUP BY h.code
            HAVING SUM(h.total_net_lots) > 0
            ORDER BY cum_lots DESC
            LIMIT %s
            """,
            tuple(params),
        )
        rows = cursor.fetchall()
        cursor.close()
        return [(r[0], r[1], r[2] or 0, r[3] or 0) for r in rows]
    except Exception as e:
        print(f"❌ 查詢累計買超失敗: {e}")
        return []
    finally:
        release_db_connection(conn)


def check_data_integrity(days=30):
    """
    檢查法人歷史有沒有缺交易日。

    為什麼需要這個：缺資料不會報錯。「近 N 個交易日」是用
    SELECT DISTINCT trade_date ... LIMIT N 取的，少了一天它就默默
    往前多抓一天，統計照樣算得出來、數字也看起來合理，
    只有拿去跟券商對帳才會發現。這種錯誤在正式環境可以躺很久。

    判斷方式：把資料庫裡的日期序列跟「該區間內的工作日」比對。
    國定假日無法從程式判斷（每年不同），所以只回報「疑似」缺漏，
    由人自己確認那天是不是真的休市。

    回傳 (實際天數, 疑似缺漏的日期清單, 最新日期)
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT trade_date FROM inst_history
            WHERE trade_date >= CURRENT_DATE - %s
            ORDER BY trade_date DESC
            """, (days,))
        dates = [r[0] for r in cursor.fetchall()]
        cursor.close()
    except Exception as e:
        print(f"❌ 檢查資料完整性失敗: {e}")
        return 0, [], None
    finally:
        release_db_connection(conn)

    if not dates:
        return 0, [], None

    have = set(dates)
    newest, oldest = dates[0], dates[-1]

    # 只檢查有資料的區間內部，不往未來或更早推——
    # 區間外沒資料是正常的（還沒抓 / 超出保留期限），不該報成缺漏
    missing, d = [], oldest
    while d <= newest:
        if d.weekday() < 5 and d not in have:   # 平日卻沒資料
            missing.append(d)
        d += timedelta(days=1)

    return len(dates), missing, newest


def get_history_days_count():
    """目前資料庫累積了幾個交易日的法人歷史（用來判斷連續指標可不可信）。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(DISTINCT trade_date) FROM inst_history")
        n = cursor.fetchone()[0]
        cursor.close()
        return n or 0
    except Exception as e:
        print(f"❌ 查詢歷史天數失敗: {e}")
        return 0
    finally:
        release_db_connection(conn)


def _fetch_tpex_institutional_for_date(day):
    """櫃買中心網站版的三大法人（可指定日期 YYYYMMDD）；openapi 沒更新或連不上時的第二來源。

    欄位固定 24 欄：外資（不含自營）、外資自營、外資合計、投信、自營（自行）、自營（避險）、
    自營合計各三欄，最後是三大法人合計。格式不符就當作沒有，不猜。
    """
    response = requests.get(
        "https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade",
        params={"type": "Daily", "sect": "AL", "date": f"{day[:4]}/{day[4:6]}/{day[6:]}", "id": "", "response": "json"},
        timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    payload = response.json()
    tables = payload.get("tables") or []
    if payload.get("date") != day or not tables:
        return None
    fields = tables[0].get("fields") or []
    if len(fields) != 24 or fields[0] != "代號" or "合計" not in fields[23]:
        return None

    def lots(value):
        try:
            return shares_to_lots(int(str(value).replace(",", "").strip()))
        except (TypeError, ValueError):
            return 0

    result = {}
    for row in tables[0].get("data") or []:
        code = str(row[0]).strip() if len(row) == 24 else ""
        if not code or _is_warrant_code(code):
            continue
        result[code] = {
            "name": str(row[1]).strip() or code,
            "foreign_net_lots": lots(row[4]),
            "trust_net_lots": lots(row[13]),
            "dealer_net_lots": lots(int(str(row[22]).replace(",", "")) + int(str(row[7]).replace(",", ""))),
            "total_net_lots": lots(row[23]),
        }
    if result:
        print(f"✅ 上櫃法人改由櫃買網站取得（{day}），共 {len(result)} 檔", flush=True)
    return result or None


def fetch_tpex_for_day(day):
    """指定交易日（YYYYMMDD）的上櫃法人：openapi 日期對得上就用，否則改抓可指定日期的網站版。"""
    try:
        data, data_date = fetch_tpex_institutional()
        if data and data_date == day:
            return data
    except Exception as exc:
        print("⚠️ 上櫃 openapi 失敗：%s" % type(exc).__name__, flush=True)
    try:
        return _fetch_tpex_institutional_for_date(day)
    except Exception as exc:
        print("⚠️ 上櫃網站版失敗（%s）：%s" % (day, type(exc).__name__), flush=True)
        return None


def fetch_tpex_institutional():
    """
    抓上櫃三大法人買賣超（TPEx openapi）。TWSE 的 T86 只含上市，
    少了這塊，上櫃股在籌碼相關的功能裡等於一片空白——
    連買天數永遠是 0、黑馬候選池也永遠不會出現上櫃股。

    這個端點只給「最新一個交易日」，不接受日期參數，
    所以歷史只能每天靠 cron 往前累積，無法像 T86 那樣回補。

    欄位名稱有兩個坑：
    1. JSON key 帶有多餘空格且命名不一致（例如
       'ForeignInvestorsInclude MainlandAreaInvestors-Difference' 中間有空格），
       所以用 _pick() 依序嘗試多個候選名稱，不能寫死一個。
    2. 「外資」有兩種口徑：含與不含外資自營商。這裡取「不含」的那個，
       跟 TWSE T86 的「外陸資買賣超股數(不含外資自營商)」對齊，
       否則兩個市場的外資數字定義不同，混在一起比較沒有意義。

    回傳 (資料 dict, 資料日期 YYYYMMDD) ；失敗回傳 (None, None)。
    """
    rows = _get_json(f"{TPEX_BASE}/tpex_3insti_daily_trading", timeout=20)
    if not rows:
        return None, None

    def to_int(s):
        try:
            return int(str(s).replace(",", "").strip())
        except (ValueError, TypeError):
            return 0

    # 民國年轉西元：1150814 → 20260814
    data_date = None
    raw_date = _pick(rows[0], "Date")
    if len(raw_date) == 7 and raw_date.isdigit():
        data_date = f"{int(raw_date[:3]) + 1911}{raw_date[3:]}"

    result = {}
    for row in rows:
        code = _pick(row, "SecuritiesCompanyCode", "Code")
        if not code or _is_warrant_code(code):
            continue
        name = _pick(row, "CompanyName", "Name")

        foreign = to_int(_pick(
            row,
            "Foreign Investors include Mainland Area Investors (Foreign Dealers excluded)-Difference",
            "ForeignInvestorsIncludeMainlandAreaInvestors(ForeignDealersexcluded)-Difference"))
        foreign_dealer = to_int(_pick(row, "ForeignDealers-Difference",
                                      "Foreign Dealers-Difference"))
        trust = to_int(_pick(row, "SecuritiesInvestmentTrustCompanies-Difference"))
        dealer = to_int(_pick(row, "Dealers-Difference"))
        total = to_int(_pick(row, "TotalDifference"))

        # 沒有合計欄位時自行加總（外資不含自營，所以要另外把外資自營加回來）
        if not total:
            total = foreign + foreign_dealer + trust + dealer

        result[code] = {
            "name": name or code,
            "foreign_net_lots": shares_to_lots(foreign),
            "trust_net_lots": shares_to_lots(trust),
            "dealer_net_lots": shares_to_lots(dealer + foreign_dealer),
            "total_net_lots": shares_to_lots(total),
        }

    if not result:
        return None, None
    print(f"✅ 上櫃法人買賣超抓取成功（{data_date}），共 {len(result)} 檔")
    return result, data_date


def _load_latest_institutional_history():
    """最近一個已保存的真實法人交易日；資料沒更新就不重讀資料庫。"""
    try:
        latest = _INST_STORE.latest_day()
        rows = _INST_STORE.day(latest) if latest else []
    except Exception as exc:
        print(f"⚠️ 讀取最新法人歷史快照失敗: {exc}")
        return {}, None

    if not rows:
        return {}, None
    data_date = rows[0][1].strftime("%Y%m%d") if rows[0][1] else None
    data = {
        row[0]: {
            "name": row[2] or row[0],
            "foreign_net_lots": row[3] or 0,
            "trust_net_lots": row[4] or 0,
            "dealer_net_lots": row[5] or 0,
            "total_net_lots": row[6] or 0,
        }
        for row in rows
    }
    return data, data_date

_T86_REFRESH_LOCK = threading.Lock()


def _fetch_institutional_data_impl(codes=None):
    """
    抓當日三大法人買賣超，涵蓋上市（TWSE T86）與上櫃（TPEx）。

    上市的部分若今天還沒公布（盤中、假日），會自動往前找最近一個
    有資料的交易日，最多往前找 5 天。上櫃端點只給最新一日，不能指定日期。
    一天只需成功抓取一次，之後直接用快取。
    """
    tw_now = taiwan_now()
    today = tw_now.strftime("%Y%m%d")
    requested_codes = sorted({str(c).strip() for c in (codes or []) if str(c).strip()})

    # 首頁只需要自己的持股法人資料；不要為 12 檔持股讀完整 1.8 萬筆，
    # 更不要在首頁查不到快照時再打外部 T86/TPEx API。
    if requested_codes:
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT h.code, h.trade_date, h.name,
                       h.foreign_net_lots, h.trust_net_lots,
                       h.dealer_net_lots, h.total_net_lots
                FROM inst_history h
                WHERE h.trade_date = (SELECT MAX(trade_date) FROM inst_history)
                  AND h.code = ANY(%s)
                ORDER BY h.code
            """, (requested_codes,))
            rows = cur.fetchall()
        except Exception as exc:
            print(f"⚠️ 首頁持股法人快照讀取失敗: {exc}")
            return {}
        finally:
            release_db_connection(conn)
        result = {}
        for row in rows:
            result[str(row[0]).strip()] = {
                "name": row[2] or row[0],
                "source_date": str(row[1]) if row[1] else None,
                "foreign_net_lots": row[3] or 0,
                "trust_net_lots": row[4] or 0,
                "dealer_net_lots": row[5] or 0,
                "total_net_lots": row[6] or 0,
            }
        print(f"⚡ 首頁法人只讀持股快照：{len(result)}/{len(requested_codes)} 檔")
        return result

    # 快取判斷不能只看「今天抓過了嗎」。
    # 早上抓的時候今天的 T86 還沒公布，往前找會拿到昨天的資料，
    # 然後這份昨天的資料就被當成「今天抓過了」而沿用一整天——
    # 即使下午三點半後今天的資料已經出來也不會更新。
    # 所以還要看「快取裡的資料是不是今天的」：不是的話，
    # 過了公布時間就定期重試，而不是等隔天。
    cached = _t86_cache.get("data")
    cache_fresh = _t86_cache.get("cache_date") == today and cached
    data_is_today = _t86_cache.get("data_date") == today
    last_try = _t86_cache.get("last_attempt", 0)

    # T86 約在收盤後陸續公布，15:00 前不必重試
    past_publish = tw_now.hour >= 15
    should_retry = (cache_fresh and not data_is_today and (past_publish or _t86_day_missed())
                    and time.time() - last_try > 900)   # 每 15 分鐘重試一次

    # 同一程序已命中且尚未進入重試窗口時直接返回，不多做資料庫查詢。
    if cache_fresh and not should_retry:
        return cached

    # warmup 可能在另一個 Render worker 完成；若 DB 已有最新真實快照，
    # 不必因為程序記憶體是空的就再次打 TWSE／TPEx。週末更不應重試外部端點，
    # 因為資料不會在週末變成新的交易日。
    history_data, history_date = _load_latest_institutional_history()
    if history_data and (tw_now.weekday() >= 5 or history_date == today):
        _t86_cache["cache_date"] = today
        _t86_cache["data_date"] = history_date
        _t86_cache["data"] = history_data
        print(f"⚡ 法人改讀資料庫最新快照（{history_date}），共 {len(history_data)} 檔")
        return history_data

    _t86_cache["last_attempt"] = time.time()
    _t86_cache["failed_date"] = None
    merged, data_date = {}, None
    for days_back in range(0, 6):
        query_date = (taiwan_now() - timedelta(days=days_back)).strftime("%Y%m%d")
        if query_date == history_date and len(history_data) >= 1000:
            # 這天已經存好了：不必再抓一次，也不會因為證交所逾時退回更早的日子
            merged.update(history_data)
            data_date = query_date
            break
        data = _fetch_t86_for_date(query_date)
        if data:
            merged.update(data)
            data_date = query_date
            save_t86_history(query_date, data)
            break

    # 上櫃：即使上市那邊抓失敗也照抓，兩個市場互相獨立，
    # 沒理由因為一邊沒資料就讓另一邊也一起沒有。
    try:
        tpex, tpex_date = (fetch_tpex_for_day(data_date), data_date) if data_date else fetch_tpex_institutional()
        if tpex:
            merged.update(tpex)
            # 只有在「上櫃日期跟上市同一天」時才存歷史。
            # 兩邊日期不同時（例如上市今天還沒公布、上櫃已經有了）若照存，
            # 資料庫會多出一個「只有上櫃股票」的交易日，
            # 而「近 N 個交易日」是用全市場的 DISTINCT trade_date 去數的——
            # 那一天會佔掉一個名額卻對上市股票貢獻 0，
            # 等於讓上市股票的統計區間悄悄少了一天，數字全部對不上。
            if tpex_date and tpex_date == data_date:
                save_t86_history(tpex_date, tpex)
            elif tpex_date and not data_date:
                # 上市完全沒資料時才單獨存上櫃，此時不會造成混合窗口問題
                save_t86_history(tpex_date, tpex)
                data_date = tpex_date
            elif tpex_date != data_date:
                print(f"⚠️ 上櫃資料日期（{tpex_date}）與上市（{data_date}）不同，"
                      f"本次不寫入歷史以免造成單一市場的交易日")
    except Exception as e:
        print(f"❌ 上櫃法人資料抓取失敗: {e}")

    if merged:
        _t86_cache["cache_date"] = today
        _t86_cache["data_date"] = data_date
        _t86_cache["data"] = merged
        return merged

    print("⚠️ 上市往前找了 5 天、上櫃也無資料")
    return _t86_cache["data"]


def _t86_day_missed():
    """手上的資料比「抓失敗的那天」還舊：那天可能其實有資料，不必等到 15:00 才再試。"""
    failed = _t86_cache.get("failed_date")
    return bool(failed) and str(failed) > str(_t86_cache.get("data_date") or "")


def _t86_refresh_due():
    """記憶體裡的法人該不該更新；剛試過就先不試，免得證交所沒回應時每開一頁都再抓一次。"""
    now = taiwan_now()
    today = now.strftime("%Y%m%d")
    if _t86_cache.get("cache_date") == today and _t86_cache.get("data") and (
            _t86_cache.get("data_date") == today or (now.hour < 15 and not _t86_day_missed())):
        return False
    return time.time() - _t86_cache.get("last_attempt", 0) > 900


def _saved_institutional_data():
    """開頁用：先給存好的最新一天，要更新就在背景抓；完全沒有存過才回空的。"""
    cached = _t86_cache.get("data") or {}
    if not _t86_refresh_due() and _t86_cache.get("cache_date"):
        return cached
    saved, day = _load_latest_institutional_history()
    if _t86_refresh_due():
        _refresh_in_thread(fetch_institutional_data)
    return saved if saved and str(day or "") >= str(_t86_cache.get("data_date") or "") else cached


def fetch_institutional_data(codes=None, wait=True):
    """讀法人資料；全市場更新只允許單一背景請求執行，互動頁不可排隊等待。

    wait=False 給開頁用：先回存好的資料，不在使用者的請求裡連證交所。
    """
    requested_codes = {str(c).strip() for c in (codes or []) if str(c).strip()}
    if requested_codes:
        return _fetch_institutional_data_impl(requested_codes)
    if not wait:
        saved = _saved_institutional_data()
        if saved:
            return saved

    # 頁面請求若遇上背景 T86 更新，立即回傳已完成快取，避免同時抓取
    # 兩萬筆資料、寫入資料庫並佔住 Gunicorn worker。無快取時明確降級為空資料。
    if not _T86_REFRESH_LOCK.acquire(blocking=False):
        cached = _t86_cache.get("data")
        print("⚡ T86 更新進行中；互動請求改用已完成快取")
        return dict(cached) if isinstance(cached, dict) else {}
    try:
        return _fetch_institutional_data_impl()
    finally:
        _T86_REFRESH_LOCK.release()


def _refresh_in_thread(fn, delay=0):
    """delay 秒後在背景跑；畫面已經有內容可看時，等使用者的請求先跑完。"""
    t = threading.Timer(delay, fn) if delay else threading.Thread(target=fn)
    t.daemon = True
    t.start()


class _HotRankDayStore:
    """每個交易日的全市場收盤存一份共享快照，重啟後不用重抓。"""
    def load(self, day_key):
        try:
            snap = _load_shared_data_snapshot("hot_rank_day:" + day_key, max_age_seconds=14 * 86400)
            return (snap or {}).get("payload") or None
        except Exception:
            return None

    def save(self, day_key, rows, day):
        _save_shared_data_snapshot("hot_rank_day:" + day_key, rows, data_date=day,
                                   source_meta={"source": "TWSE MI_INDEX + TPEx otc", "day": day_key})
