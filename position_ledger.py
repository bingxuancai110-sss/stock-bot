"""買進、賣出、刪除、除權息調整。"""
import hashlib
import html
import json
import math
import re
from datetime import date
from cash_ledger import adjust_cash, pay_for_new_lot, refund_deleted_lot
from db_core import get_db_connection, release_db_connection
from home_quotes import _invalidate_home_intraday_payload_cache
from institutional_flows import fetch_institutional_data
from leaderboard_data import clear_leaderboard_cache
from position_records import (
    _filter_voided_same_day_logs, _position_change_date, get_position_change_logs, get_realized_trades,
)
from positions_store import get_positions, merge_positions
from price_history import _fetch_taiex_history
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import (
    get_industry_map, get_realtime_stock, get_realtime_stocks_bulk, industry_name, stock_display_name,
)
from trade_fees import TAX_RATE_ETF, TAX_RATE_STOCK, broker_fee, get_fee_settings, get_profile, is_etf
from tw_calendar import taiwan_today


# 除權偵測。Yahoo 的 adjclose 是還原權值後的收盤，close 是未還原；
# 平常兩者比值穩定，除權（配股）當天會跳到接近整數倍——
# 1 股變 2 股比值約 2.0、變 3 股約 3.0。
#
# 只在比值很接近整數倍時才提示（誤差 2% 內），寧可漏掉也不亂改：
# 判斷錯會把使用者的股數改壞，而且他不一定馬上發現。
# 而且一律只提示、不自動套用，由使用者對照券商後自己按確認。
EXRIGHT_MIN_RATIO = 1.4          # 低於此視為配息或雜訊，不提示

EXRIGHT_MAX_RATIO = 20.0         # 超過此多半是資料異常，不是配股

EXRIGHT_LOOKBACK_DAYS = 10       # 即時候選偵測窗口；歷史補正需另走核對流程


def _exright_cache_key(user_id):
    return f"exright_found:{str(user_id).strip()}"


def _exright_ignore_key(user_id):
    return f"exright_ignored:{str(user_id).strip()}"


def get_exright_ignored(user_id):
    """讀取使用者按過「忽略」的除權提示，格式 {code: 配股率}。"""
    try:
        snap = _load_shared_data_snapshot(_exright_ignore_key(user_id))
        payload = (snap or {}).get("payload") if isinstance(snap, dict) else None
        data = payload if isinstance(payload, dict) else (snap if isinstance(snap, dict) else None)
        # 存的是配股率（浮點），不是整數倍——台股配股率很少是整數。
        out = {}
        for k, v in (data or {}).items():
            try:
                out[str(k)] = round(float(v), 4)
            except (TypeError, ValueError):
                continue
        return out
    except Exception:
        return {}


def set_exright_ignored(user_id, code, ratio):
    """記下忽略。之後若偵測到不同的配股率會重新提示，不會被永久蓋掉。"""
    try:
        data = get_exright_ignored(user_id)
        data[str(code).strip()] = round(float(ratio), 4)
        _save_shared_data_snapshot(_exright_ignore_key(user_id), data,
                                   data_date=taiwan_today())
        return True
    except Exception as exc:
        print(f"⚠️ 記錄除權忽略失敗: {exc}")
        return False


def detect_exright_adjustments(positions, price_map):
    """
    比對還原價與未還原價，找出可能已除權、但股數還沒更新的持股。

    回傳 [{code, name, ratio, shares, cost, fraction,
           new_shares, new_cost, close, adj_close}]
    找不到就回空清單。這裡只做偵測與試算，不寫入任何資料。
    """
    out = []
    for position in positions or []:
        code = str(position.get("code") or "").strip()
        quote = (price_map or {}).get(code)
        if not quote:
            continue
        closes = quote.get("closes") or []
        adjs = quote.get("adj_closes") or []
        dates = quote.get("close_dates") or []
        if len(closes) < 3 or len(adjs) != len(closes):
            continue

        # 只看最近幾個交易日的比值變化，避免翻出很久以前的除權
        window = min(EXRIGHT_LOOKBACK_DAYS, len(closes) - 1)
        recent, earlier = None, None
        try:
            recent = closes[-1] / adjs[-1] if adjs[-1] else None
            earlier = closes[-1 - window] / adjs[-1 - window] if adjs[-1 - window] else None
        except (TypeError, ZeroDivisionError):
            continue
        if not recent or not earlier or recent <= 0 or earlier <= 0:
            continue

        # 除權後：近期的還原比值會比先前小（adjclose 把舊價往下調），
        # 兩者相除就是這段期間的配股倍數。
        ratio = earlier / recent
        # 配股率不必是整數。緯穎 2026 年是每仟股配 1,984.22578 股，
        # 也就是 1 股變 2.984 股——先前只認整數倍的寫法會直接漏掉這種，
        # 而台股的配股率本來就很少剛好是整數。
        if not (EXRIGHT_MIN_RATIO <= ratio <= EXRIGHT_MAX_RATIO):
            continue

        shares = int(position.get("shares") or 0)
        cost = float(position.get("cost") or 0)
        if shares <= 0 or cost <= 0:
            continue

        # 畸零股不會發，券商是無條件捨去後折現，所以這裡也捨去。
        new_shares = int(shares * ratio)
        if new_shares <= shares:
            continue
        # 總成本不變，只是分攤到更多股上。用總額回推而不是 cost/ratio，
        # 因為捨去畸零股之後股數跟 shares*ratio 不完全相等。
        new_cost = round(shares * cost / new_shares, 2)
        fraction = round(shares * ratio - new_shares, 4)

        out.append({
            "code": code,
            "name": position.get("name") or quote.get("name") or code,
            "ratio": round(ratio, 4),
            "shares": shares,
            "cost": round(cost, 2),
            "new_shares": new_shares,
            "new_cost": new_cost,
            "fraction": fraction,
            "close": quote.get("close"),
            "ex_date": (dates[-1].isoformat() if dates and hasattr(dates[-1], "isoformat")
                        else None),
        })
    return out


def render_exright_cards(items, csrf_html=""):
    """
    除權提示卡。刻意把「目前」與「建議」並排顯示——
    使用者要能對照券商庫存頁的數字，確認無誤才按套用。
    程式不會自己動手改，按了才改。
    """
    if not items:
        return ""
    cards = []
    for it in items:
        cards.append(f"""
<div class="exright-card">
  <div class="exright-head">
    <b>{html.escape(str(it['name']))}</b>
    <span class="code">{html.escape(str(it['code']))}</span>
    <span class="badge">1 股變 {it['ratio']:.3f} 股</span>
  </div>
  <div class="exright-cmp">
    <div><small>目前</small><b>{it['shares']:,} 股</b>
         <span>成本 {it['cost']:,.2f}</span></div>
    <div class="exright-arrow">→</div>
    <div><small>調整後</small><b>{it['new_shares']:,} 股</b>
         <span>成本 {it['new_cost']:,.2f}</span></div>
  </div>
  <div class="sub">請先對照券商庫存頁的股數與成本，確認一致再套用。
    {f"畸零股 {it['fraction']:.3f} 股不會發放，券商會折現，這裡一併捨去。" if it.get('fraction') else ""}
  </div>
  <form method="post" action="/web/positions" style="display:inline"
        onsubmit="return confirm('確定將 {html.escape(str(it['name']))}（{html.escape(str(it['code']))}）調整為 {it['new_shares']:,} 股、成本 {it['new_cost']:,.2f}？');">
    {csrf_html}
    <input type="hidden" name="action" value="exright_apply">
    <input type="hidden" name="code" value="{html.escape(str(it['code']), quote=True)}">
    <input type="hidden" name="ratio" value="{it['ratio']}">
    <button type="submit">套用調整</button>
  </form>
  <form method="post" action="/web/positions" style="display:inline;margin-left:8px">
    {csrf_html}
    <input type="hidden" name="action" value="exright_ignore">
    <input type="hidden" name="code" value="{html.escape(str(it['code']), quote=True)}">
    <input type="hidden" name="ratio" value="{it['ratio']}">
    <button class="del" type="submit">忽略</button>
  </form>
</div>""")
    return f"""
<section class="exright-wrap">
  <div class="section-head"><h2>⚠️ 偵測到可能已除權</h2>
    <span class="section-note">{len(items)} 檔・需要你確認</span></div>
  <div class="mode-note">
    這是依還原價與未還原價差異找出的候選事件，並非官方公告核驗結果。
    請先核對除權日期、配股比例與券商實際股數；確認無誤再手動套用。不套用就不會改動持股。
  </div>
  {''.join(cards)}
</section>"""


def apply_exright_adjustment(user_id, code, ratio):
    """
    套用除權調整：依配股率放大股數、同步稀釋成本。

    配股率不必是整數（台股很少剛好是整數，例如緯穎 2026 年是 1 股變 2.984 股），
    所以這裡吃浮點數。畸零股不會發，一律無條件捨去，跟券商的作法一致。

    先算總股數再分攤回各筆，而不是逐筆各自捨去——逐筆捨去會讓總數
    比券商少（每一筆都掉一點畸零），對不起來。

    刻意保留分批買進的筆數，不合併成一筆：使用者的「分 9 筆買進」
    那些歷史合併掉就沒了。

    寫一筆操作日誌，原始數字寫進備註，之後對得回來。
    """
    try:
        ratio = float(ratio)
    except (TypeError, ValueError):
        return False, "配股率格式不正確"
    if not (1.0 < ratio <= 20.0):
        return False, "配股率超出合理範圍"

    code = str(code).strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, shares, cost FROM positions WHERE user_id = %s AND code = %s "
            "ORDER BY shares DESC, id",
            (str(user_id).strip(), code))
        rows = [(r[0], int(r[1] or 0), float(r[2] or 0)) for r in cursor.fetchall()]
        rows = [r for r in rows if r[1] > 0 and r[2] > 0]
        if not rows:
            cursor.close()
            return False, "找不到這檔持股"

        total_before = sum(r[1] for r in rows)
        total_after = int(total_before * ratio)
        if total_after <= total_before:
            cursor.close()
            return False, "配股率過低，調整後股數沒有增加"

        # 依原持股比例分配新股數，餘數給最大的一筆（已依股數排序）
        assigned, allocated = [], 0
        for idx, (pid, shares, cost) in enumerate(rows):
            if idx == len(rows) - 1:
                new_shares = total_after - allocated
            else:
                new_shares = int(total_after * shares / total_before)
                allocated += new_shares
            assigned.append((pid, shares, cost, max(new_shares, 0)))

        for pid, shares, cost, new_shares in assigned:
            if new_shares <= 0:
                continue
            # 總成本不變，只是攤到更多股上
            new_cost = round(shares * cost / new_shares, 4)
            cursor.execute(
                "UPDATE positions SET shares = %s, cost = %s, "
                "note = COALESCE(note || ' / ', '') || %s WHERE id = %s",
                (new_shares, new_cost,
                 f"除權調整 {shares}股@{cost:.2f}→{new_shares}股@{new_cost:.2f}",
                 pid))

        cursor.execute(
            """
            INSERT INTO position_change_logs
                (user_id, code, action, shares_delta, trade_price, trade_date, note, source)
            VALUES (%s, %s, 'add', %s, NULL, %s, %s, 'exright')
            """,
            (str(user_id).strip(), code, total_after - total_before, taiwan_today(),
             f"除權調整：1 股變 {ratio:.3f} 股"
             f"（{total_before:,} → {total_after:,} 股，畸零股捨去）"))
        conn.commit()
        cursor.close()
        clear_leaderboard_cache(refresh=False)
        return True, {"ratio": ratio, "before": total_before, "after": total_after}
    except Exception as exc:
        conn.rollback()
        print(f"❌ 除權調整失敗 {code}: {exc}")
        return False, "調整失敗，持股未變更"
    finally:
        release_db_connection(conn)


def auto_apply_verified_exrights(user_id, items):
    """對近期偵測到的除權事件自動套用一次；使用資料庫唯一鍵避免重複處理。

    只接受近期事件日期與合理配股率。每筆調整仍沿用 apply_exright_adjustment，
    保留分批持股並寫入既有 position_change_logs。若日期／比率不可靠則不自動改動。
    """
    results = []
    today = taiwan_today()
    for item in items or []:
        code = str(item.get('code') or '').strip()
        ex_date = item.get('ex_date')
        try:
            ratio = round(float(item.get('ratio')), 4)
            from datetime import date, datetime, timedelta
            if isinstance(ex_date, str):
                ex_date = date.fromisoformat(ex_date[:10])
            elif isinstance(ex_date, datetime):
                ex_date = ex_date.date()
            if not isinstance(ex_date, date):
                continue
            if (today - ex_date).days < 0 or (today - ex_date).days > 5:
                continue
            if not (1.4 <= ratio <= 20.0) or not code:
                continue
        except Exception:
            continue

        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "SELECT 1 FROM exright_auto_applied WHERE user_id=%s AND code=%s AND ex_date=%s AND ratio=%s",
                (str(user_id).strip(), code, ex_date, ratio))
            already = cur.fetchone()
            cur.close()
            release_db_connection(conn)
            conn = None
            if already:
                continue

            # 先套用既有批次保留邏輯；成功後再寫入唯一事件鍵。
            ok, info = apply_exright_adjustment(user_id, code, ratio)
            if not ok:
                continue
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO exright_auto_applied (user_id, code, ex_date, ratio) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (str(user_id).strip(), code, ex_date, ratio))
            conn.commit()
            cur.close()
            results.append({"code": code, "ratio": ratio, "info": info})
        except Exception as exc:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            print(f"⚠️ 自動除權調整未完成 {code}: {exc}")
        finally:
            if conn is not None:
                release_db_connection(conn)
    return results


def add_position(user_id, code, shares, cost, bought_on=None, note=None,
                 request_key=None, from_cash=False):
    try:
        shares = int(shares)
        cost = float(cost)
    except (TypeError, ValueError):
        return False
    if shares <= 0 or cost <= 0 or not math.isfinite(cost):
        return False
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        request_key = str(request_key or "").strip()
        if request_key:
            if len(request_key) > 100 or not re.fullmatch(r"[A-Za-z0-9_-]{16,100}", request_key):
                conn.rollback()
                cursor.close()
                return False
            payload_hash = hashlib.sha256(json.dumps(
                [str(code).strip(), shares, cost, str(bought_on or taiwan_today()), note or None],
                ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()
            cursor.execute(
                "INSERT INTO position_submission_dedup (user_id, request_key, payload_hash) "
                "VALUES (%s, %s, %s) ON CONFLICT (user_id, request_key) DO NOTHING "
                "RETURNING request_key",
                (str(user_id).strip(), request_key, payload_hash),
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    "SELECT payload_hash FROM position_submission_dedup "
                    "WHERE user_id=%s AND request_key=%s",
                    (str(user_id).strip(), request_key))
                existing = cursor.fetchone()
                if not existing or existing[0] != payload_hash:
                    conn.rollback()
                    cursor.close()
                    return "conflict"
                # 上一個同 key 的請求已完成或正在同一交易中提交；安全地回報已處理。
                conn.commit()
                cursor.close()
                return "duplicate"
        cursor.execute(
            """
            INSERT INTO positions (user_id, code, shares, cost, bought_on, note)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (str(user_id).strip(), str(code).strip(), int(shares),
             float(cost), bought_on or None, note or None),
        )
        if from_cash:
            pay_for_new_lot(cursor, user_id, shares * cost, shares)
        cursor.execute(
            """
            INSERT INTO position_change_logs
                (user_id, code, action, shares_delta, trade_price, trade_date, note, source)
            VALUES (%s, %s, 'add', %s, %s, %s, %s, 'web')
            """,
            (str(user_id).strip(), str(code).strip(), int(shares), float(cost),
             bought_on or taiwan_today(), note or None),
        )
        conn.commit()
        cursor.close()
        clear_leaderboard_cache(refresh=False)
        try: _invalidate_home_intraday_payload_cache(user_id)
        except Exception: pass
        return True
    except Exception as e:
        try:
            conn.rollback()
        except Exception as rollback_error:
            print(f"⚠️ 新增持股連線已中斷，略過 rollback（{type(rollback_error).__name__}）")
        print(f"❌ 新增持股失敗: {e}")
        return False
    finally:
        release_db_connection(conn)


def _void_same_day_correction_logs(cursor, user_id, code, today):
    """刪除今天才建立、且之後整檔被資料修正清空的錯誤操作日誌。

    規則：刪除後該檔已無任何持股、今天的操作全部是 add，且今天以前沒有
    正股數未歸零的歷史基準；這代表「今天誤新增 → 今天全部刪掉」的資料修正，
    應從操作日報與交易紀錄消失。真正跨日的刪股不會被這條規則清掉。
    """
    uid = str(user_id).strip()
    code = str(code).strip()
    cursor.execute(
        "SELECT id, action, shares_delta FROM position_change_logs "
        "WHERE user_id=%s AND code=%s AND trade_date=%s ORDER BY id",
        (uid, code, today))
    today_logs = cursor.fetchall()
    if not today_logs:
        return 0
    if any(str(r[1]).strip() != "add" or int(r[2] or 0) <= 0 for r in today_logs):
        return 0
    cursor.execute(
        "SELECT COALESCE(SUM(shares_delta),0) FROM position_change_logs "
        "WHERE user_id=%s AND code=%s AND trade_date < %s",
        (uid, code, today))
    historical_delta = int(cursor.fetchone()[0] or 0)
    if historical_delta > 0:
        return 0
    ids = [int(r[0]) for r in today_logs if r[0] is not None]
    if not ids:
        return 0
    cursor.execute(
        "DELETE FROM position_change_logs WHERE user_id=%s AND code=%s "
        "AND trade_date=%s AND action='add' AND id = ANY(%s)",
        (uid, code, today, ids))
    return int(cursor.rowcount or 0)


def _remove_matching_add_log_for_deleted_lot(cursor, user_id, code, shares, cost,
                                             bought_on=None):
    """刪除「這一筆被資料修正刪掉的 lot」對應的新增日誌。

    刪除持股不是交易，不應在操作日報留下「待確認」的殘影。
    只處理 source=web 的 add 日誌，並優先用買進日期與股數／成本精確配對；
    同日有多筆完全相同 lot 時取最新一筆，避免誤刪其他歷史操作。
    """
    uid = str(user_id).strip()
    code = str(code).strip()
    try:
        shares = int(shares)
        cost = float(cost)
    except (TypeError, ValueError):
        return 0
    if shares <= 0 or not math.isfinite(cost) or cost <= 0:
        return 0

    where = [
        "user_id=%s", "code=%s", "action='add'",
        "shares_delta=%s", "trade_price IS NOT NULL",
        "ABS(trade_price - %s) < 0.01", "source='web'"
    ]
    params = [uid, code, shares, cost]

    bought_date = _position_change_date(bought_on)
    if bought_date:
        where.append("trade_date=%s")
        params.append(bought_date)

    cursor.execute(
        f"""SELECT id FROM position_change_logs
            WHERE {' AND '.join(where)}
            ORDER BY id DESC
            LIMIT 1""",
        tuple(params),
    )
    match = cursor.fetchone()
    if not match:
        return 0
    cursor.execute("DELETE FROM position_change_logs WHERE id=%s", (int(match[0]),))
    return int(cursor.rowcount or 0)


def delete_position_exact_id(user_id, pos_id):
    """用 positions.id 直接刪除唯一的一筆 lot，避免任何模糊匹配。"""
    try:
        pos_id = int(str(pos_id).strip())
    except (TypeError, ValueError):
        return False, "無效的持股 ID"
    uid = str(user_id).strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, code, shares, cost, bought_on FROM positions WHERE id = %s AND user_id = %s",
            (pos_id, uid),
        )
        row = cursor.fetchone()
        if row is None:
            conn.rollback(); cursor.close()
            return False, f"找不到這筆持股（ID {pos_id}）"
        actual_id, code_raw, shares_raw, cost_raw, bought_on_raw = row
        refund_deleted_lot(cursor, uid, actual_id)
        cursor.execute(
            "DELETE FROM positions WHERE id = %s AND user_id = %s",
            (int(actual_id), uid),
        )
        deleted = cursor.rowcount
        if deleted != 1:
            conn.rollback(); cursor.close()
            return False, f"刪除筆數異常（ID {pos_id}）"
        # 刪除是「資料清理」，不是交易：不應在操作日報留下「待確認」。
        # 以前只有「整檔歸零」才清理 add 日誌；若同一檔還有其他 lot，
        # 被刪掉的那一筆就會殘留，最後被重建成「待確認」。
        # 現在直接用被刪除 lot 的股數／成本／買進日配對其原始 add 日誌。
        voided_logs = _remove_matching_add_log_for_deleted_lot(
            cursor, uid, str(code_raw).strip(), int(shares_raw or 0),
            float(cost_raw or 0), bought_on_raw)
        # 舊版「整檔歸零」資料再補一次清理，處理歷史殘留。
        if not voided_logs:
            cursor.execute(
                "SELECT COALESCE(SUM(shares),0) FROM positions WHERE user_id=%s AND code=%s",
                (uid, str(code_raw).strip()))
            remaining_shares = int(cursor.fetchone()[0] or 0)
            if remaining_shares == 0:
                voided_logs = _void_same_day_correction_logs(
                    cursor, uid, str(code_raw).strip(), taiwan_today())
        if voided_logs:
            print(f"🧹 已清除被刪除 lot 對應的操作日誌：{uid} {str(code_raw).strip()} {voided_logs} 筆")
        conn.commit(); cursor.close(); clear_leaderboard_cache(refresh=False)
        try: _invalidate_home_intraday_payload_cache(uid)
        except Exception: pass
        return True, "ok"
    except Exception as exc:
        try: conn.rollback()
        except Exception: pass
        print(f"❌ 精確刪除持股失敗 ID={pos_id}: {exc}")
        return False, f"資料庫刪除失敗：{exc}"
    finally:
        release_db_connection(conn)


def delete_position(user_id, pos_id, fallback_code=None, fallback_shares=None,
                    fallback_cost=None, fallback_bought_on=None, fallback_note=None,
                    fallback_created_at=None):
    """刪除單筆持股。

    先用資料庫唯一 id 刪除；若手機舊 fragment 的 id 失效，
    再用「代號＋股數＋成本＋日期＋備註＋建立時間」精確找回同一筆 lot。
    若仍無法唯一定位，寧可不刪，避免誤刪。
    """
    try:
        pos_id = int(pos_id)
    except (TypeError, ValueError):
        pos_id = None

    uid = str(user_id).strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        row = None

        # 第一優先：資料庫唯一主鍵。
        if pos_id is not None:
            cursor.execute(
                "SELECT id, code, shares, cost FROM positions "
                "WHERE id = %s AND user_id = %s",
                (pos_id, uid),
            )
            row = cursor.fetchone()

        # 第二優先：完整 lot 指紋。created_at 可把「同代號、同股數、同成本」
        # 的重複 lot 明確分開，避免手機舊頁面造成刪錯筆。
        if row is None and fallback_code and fallback_shares is not None and fallback_cost is not None:
            try:
                f_shares = int(fallback_shares)
                f_cost = float(fallback_cost)
            except (TypeError, ValueError):
                f_shares, f_cost = 0, None

            if f_shares > 0 and f_cost is not None and math.isfinite(f_cost):
                query = (
                    "SELECT id, code, shares, cost, bought_on FROM positions "
                    "WHERE user_id = %s AND code = %s AND shares = %s "
                    "AND ABS(cost - %s) < 0.01"
                )
                params = [uid, str(fallback_code).strip(), f_shares, f_cost]

                if fallback_bought_on:
                    query += " AND bought_on = %s"
                    params.append(str(fallback_bought_on).strip())
                if fallback_note is not None:
                    query += " AND COALESCE(note, '') = %s"
                    params.append(str(fallback_note))

                # 若有建立時間，再用它做最後一層精確辨識。
                if fallback_created_at:
                    query += " AND created_at = %s"
                    params.append(str(fallback_created_at).strip())

                query += " ORDER BY id"
                cursor.execute(query, tuple(params))
                matches = cursor.fetchall()

                if len(matches) == 1:
                    row = matches[0]
                elif len(matches) > 1 and not fallback_created_at:
                    # 舊頁面沒有 created_at 時，只有在「完整欄位」唯一時才刪。
                    # 不再用 LIMIT 2 猜最新一筆。
                    row = None

        if row is None:
            conn.rollback()
            cursor.close()
            return False

        actual_id, code_raw, shares_raw, cost_raw, bought_on_raw = row
        code = str(code_raw).strip()
        shares = int(shares_raw or 0)
        cost = cost_raw

        refund_deleted_lot(cursor, uid, actual_id)
        cursor.execute(
            "DELETE FROM positions WHERE id = %s AND user_id = %s",
            (int(actual_id), uid),
        )
        deleted = cursor.rowcount

        voided_logs = 0
        if deleted > 0:
            # 「刪除持股」本身是資料修正，不是交易。
            # 直接移除被刪除 lot 對應的 web add 日誌，避免日報出現「待確認」。
            try:
                voided_logs = _remove_matching_add_log_for_deleted_lot(
                    cursor, uid, code, shares, float(cost), bought_on_raw)
            except Exception as log_exc:
                print(f"⚠️ 刪除持股後清除對應操作日誌失敗：{log_exc}")

            if voided_logs:
                print(f"🧹 已清除被刪除 lot 對應的誤新增操作日誌：{uid} {code} {voided_logs} 筆")

        # 刪除永遠不寫入 position_change_logs：它是資料修正，不是交易。
        conn.commit()
        cursor.close()

        if deleted > 0:
            try: _invalidate_home_intraday_payload_cache(uid)
            except Exception: pass
            clear_leaderboard_cache(refresh=False)
        return deleted > 0

    except Exception as e:
        conn.rollback()
        print(f"❌ 刪除持股失敗: {e}")
        return False
    finally:
        release_db_connection(conn)

# 賣出理由。刻意做成固定選項而非自由輸入——
# 自由輸入會變成「停利／獲利了結／停利出場」三種寫法指同一件事，
# 之後根本沒辦法分組統計。選填，不填就是未填。
SELL_REASONS = ["停利", "停損", "換股", "需要用錢", "看法改變", "其他"]


def sell_position_all(user_id, code, sell_price=None, fee=None, tax=None,
                      sell_reason=None, sell_shares=None):
    """
    依 FIFO（最早買進優先）賣出同一檔指定股數；未指定股數時才賣光。

    為什麼需要：分批買進的股票會拆成多筆，原本每一筆都要各自展開賣出面板
    再送一次表單——9 筆就要操作 9 次，而實際上券商是一次賣掉的。

    刻意逐筆呼叫既有的 sell_position，而不是另寫一套結算：
    已實現損益要用「各筆自己的成本」計算，合併成一筆平均成本會算錯，
    而且分批的歷史紀錄也會消失。

    手續費與證交稅依各筆的賣出金額比例分攤，總額仍等於使用者填的數字。
    任何一筆失敗就中止，並回報已完成幾筆——不會讓部分成功卻無聲無息。
    """
    code = str(code or "").strip()
    if not code:
        return False, "股票代號不正確"

    lots = [l for p in merge_positions(get_positions(user_id))
            if str(p.get("code")).strip() == code
            for l in (p.get("lots") or [])
            if int(l.get("shares") or 0) > 0]
    if not lots:
        return False, "找不到這檔持股"

    # FIFO：先賣最早買進的 lot；同日則以建立時間作穩定排序。
    lots.sort(key=lambda l: (l.get("bought_on") or date.max,
                             str(l.get("created_at") or ""), str(l.get("id") or "")))
    available_shares = sum(int(l["shares"]) for l in lots)
    if available_shares <= 0:
        return False, "持股股數為 0"
    try:
        requested_shares = available_shares if sell_shares in (None, "") else int(sell_shares)
    except (TypeError, ValueError):
        return False, "賣出股數必須是整數"
    if requested_shares <= 0:
        return False, "賣出股數必須大於 0"
    if requested_shares > available_shares:
        return False, f"賣出股數不能超過持有股數（{available_shares:,} 股）"

    # 只處理實際會用到的 lot，手續費與稅依本次賣出股數比例分攤。
    plan = []
    remaining = requested_shares
    for lot in lots:
        if remaining <= 0:
            break
        lot_sell_shares = min(int(lot["shares"]), remaining)
        plan.append((lot, lot_sell_shares))
        remaining -= lot_sell_shares

    # 同一次賣出只取一個成交價、算一次最低手續費。
    try:
        sell_price = _optional_trade_amount(sell_price, "賣出價格")
        fee = _optional_trade_amount(fee, "手續費")
        tax = _optional_trade_amount(tax, "證交稅")
    except ValueError as exc:
        return False, str(exc)
    if sell_price is None:
        sell_price = _estimate_sale_price(code)
    if sell_price is None or sell_price <= 0:
        return False, "請輸入有效成交價，目前無法取得預估賣價"
    gross = sell_price * requested_shares
    if fee is None:
        fee = broker_fee(gross, *get_fee_settings(get_profile(user_id)))
    if tax is None:
        tax = gross * (TAX_RATE_ETF if is_etf(code) else TAX_RATE_STOCK)

    done, results = 0, []
    allocated_fee = allocated_tax = 0.0
    allocated_shares = 0
    for lot, shares in plan:
        allocated_shares += shares
        fraction = allocated_shares / requested_shares
        fee_through_lot = fee if allocated_shares == requested_shares else min(fee, round(fee * fraction, 2))
        tax_through_lot = tax if allocated_shares == requested_shares else min(tax, round(tax * fraction, 2))
        lot_fee = fee_through_lot - allocated_fee
        lot_tax = tax_through_lot - allocated_tax
        allocated_fee, allocated_tax = fee_through_lot, tax_through_lot

        ok, err, summary = sell_position(
            user_id, lot["id"], shares, sell_price=sell_price,
            fee=lot_fee, tax=lot_tax, sell_reason=sell_reason)
        if not ok:
            return False, (f"已完成 {done} 筆後中止：{err}"
                           if done else (err or "賣出失敗"))
        done += 1
        if summary:
            results.append(summary)

    # sell_position 的 summary 用的鍵是 pl（不是 realized_pl）
    total_pl = sum(float(r.get("pl") or 0) for r in results)
    cash_change = sum(r.get("cash_change") or 0 for r in results) or None
    return True, {"lots": done, "shares": requested_shares, "realized_pl": total_pl,
                  "cash_change": cash_change}


def normalize_sell_reason(raw):
    """只接受清單內的值，其餘一律視為未填，避免髒資料進資料庫。"""
    v = str(raw or "").strip()
    return v if v in SELL_REASONS else None


def _optional_trade_amount(value, label):
    if value in (None, ""):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label}必須是有效數字")
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"{label}必須是有效的非負數字")
    return parsed


def _estimate_sale_price(code):
    try:
        quote = get_realtime_stock(code)
        price = _optional_trade_amount((quote or {}).get("close"), "賣出價格")
        return price if price and price > 0 else None
    except Exception as exc:
        print(f"⚠️ 取得賣出市價失敗 {code}: {type(exc).__name__}")
        return None


def sell_position(user_id, pos_id, sell_shares,
                  sell_price=None, fee=None, tax=None, sell_reason=None):
    """原子化賣出：持股更新與已實現損益必須同時成功或同時回滾。

    賣價、手續費與證交稅由使用者提供時以實際對帳單為準；留空賣價才
    使用即時市價，留空費用／稅才使用既有估算公式。資料庫交易內會以
    FOR UPDATE 鎖定持股，避免同一筆持股被並行賣出兩次。
    """
    try:
        pos_id = int(pos_id)
        sell_shares = int(sell_shares)
    except (TypeError, ValueError):
        return False, "賣出資料格式不正確", None
    if pos_id <= 0:
        return False, "找不到這筆持股", None
    if sell_shares <= 0:
        return False, "賣出股數必須大於 0", None

    try:
        sell_price = _optional_trade_amount(sell_price, "賣出價格")
        fee = _optional_trade_amount(fee, "手續費")
        tax = _optional_trade_amount(tax, "證交稅")
    except ValueError as exc:
        return False, str(exc), None
    if sell_price is not None and sell_price <= 0:
        return False, "賣出價格必須大於 0", None

    uid = str(user_id).strip()
    # 先只讀取代號再抓市價；真正扣股與寫入紀錄時會重新 FOR UPDATE 驗證。
    code = None
    if sell_price is None:
        lookup_conn = get_db_connection()
        try:
            lookup_cur = lookup_conn.cursor()
            lookup_cur.execute(
                "SELECT code FROM positions WHERE id = %s AND user_id = %s",
                (pos_id, uid))
            lookup_row = lookup_cur.fetchone()
            lookup_cur.close()
            lookup_conn.rollback()
            if not lookup_row:
                return False, "找不到這筆持股", None
            code = str(lookup_row[0]).strip()
        except Exception as exc:
            lookup_conn.rollback()
            print(f"❌ 讀取賣出股票失敗: {exc}")
            return False, "系統錯誤，請稍後再試", None
        finally:
            release_db_connection(lookup_conn)

        sell_price = _estimate_sale_price(code)
        if sell_price is None or not math.isfinite(sell_price) or sell_price <= 0:
            return False, "目前查不到有效賣價，持股未變更；請稍後再試或手動輸入成交價", None

    if not math.isfinite(float(sell_price)) or float(sell_price) <= 0:
        return False, "賣出價格必須是有效且大於 0 的數字", None
    sell_price = float(sell_price)
    fee_settings = get_fee_settings(get_profile(uid)) if fee is None else None

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT code, shares, cost, bought_on FROM positions "
            "WHERE id = %s AND user_id = %s FOR UPDATE",
            (pos_id, uid))
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return False, "找不到這筆持股", None

        code, current_shares, lot_cost, bought_on = row
        try:
            current_shares = int(current_shares)
            lot_cost = float(lot_cost)
        except (TypeError, ValueError):
            conn.rollback()
            return False, "持股資料格式錯誤，未執行賣出", None
        if current_shares <= 0 or not math.isfinite(lot_cost) or lot_cost <= 0:
            conn.rollback()
            return False, "持股成本或股數資料異常，未執行賣出", None
        if sell_shares > current_shares:
            conn.rollback()
            return False, f"賣出股數不能超過持有股數（{current_shares:,} 股）", None

        gross = sell_shares * sell_price
        if fee is None:
            fee = broker_fee(gross, *fee_settings)
        if tax is None:
            tax = float(gross * (TAX_RATE_ETF if is_etf(code) else TAX_RATE_STOCK))
        if (not math.isfinite(fee) or fee < 0 or
                not math.isfinite(tax) or tax < 0):
            conn.rollback()
            return False, "手續費或證交稅計算結果異常，未執行賣出", None

        cost_total = sell_shares * lot_cost
        realized_pl = (gross - fee - tax) - cost_total
        realized_pct = (realized_pl / cost_total * 100) if cost_total else None
        if not math.isfinite(realized_pl) or (realized_pct is not None and not math.isfinite(realized_pct)):
            conn.rollback()
            return False, "損益計算結果異常，未執行賣出", None

        if sell_shares == current_shares:
            cursor.execute(
                "DELETE FROM positions WHERE id = %s AND user_id = %s",
                (pos_id, uid))
        else:
            cursor.execute(
                "UPDATE positions SET shares = shares - %s "
                "WHERE id = %s AND user_id = %s AND shares >= %s",
                (sell_shares, pos_id, uid, sell_shares))
        if cursor.rowcount != 1:
            conn.rollback()
            return False, "持股在處理期間已變更，請重新整理後再試", None

        # 與 positions 更新共用同一個 cursor／transaction，不能只成功一半。
        cursor.execute(
            """
            INSERT INTO realized_trades
                (user_id, code, shares, buy_cost, sell_price,
                 realized_pl, realized_pct, bought_on, sold_on, fee, tax,
                 sell_reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (uid, str(code).strip(), sell_shares, lot_cost, sell_price,
             realized_pl, realized_pct, bought_on or None, taiwan_today(), fee, tax,
             normalize_sell_reason(sell_reason)),
        )
        cursor.execute(
            """
            INSERT INTO position_change_logs
                (user_id, code, action, shares_delta, trade_price, trade_date, note, source)
            VALUES (%s, %s, 'reduce', %s, %s, %s, %s, 'web')
            """,
            (uid, str(code).strip(), -int(sell_shares), float(sell_price),
             taiwan_today(), "賣出"),
        )
        cash_change = adjust_cash(cursor, uid, gross - fee - tax)
        conn.commit()
        cursor.close()
        try: _invalidate_home_intraday_payload_cache(uid)
        except Exception: pass
        clear_leaderboard_cache(refresh=False)
        return True, None, {
            "code": str(code).strip(), "shares": sell_shares,
            "sell_price": sell_price, "cost": lot_cost,
            "pl": realized_pl, "pct": realized_pct,
            "fee": fee, "tax": tax, "cash_change": cash_change,
            "held_days": ((taiwan_today() - bought_on).days if bought_on else None),
        }
    except Exception as exc:
        conn.rollback()
        print(f"❌ 賣出持股與已實現損益交易失敗: {exc}")
        return False, "賣出未完成，持股與已實現損益均未變更", None
    finally:
        release_db_connection(conn)


def record_realized_trade(user_id, code, shares, buy_cost, sell_price,
                          realized_pl, realized_pct, bought_on, fee=None, tax=None):
    """記一筆已實現損益。賣出時連市價都查不到就不會呼叫這裡。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO realized_trades
                (user_id, code, shares, buy_cost, sell_price,
                 realized_pl, realized_pct, bought_on, sold_on, fee, tax)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CURRENT_DATE, %s, %s)
            """,
            (str(user_id).strip(), str(code).strip(), int(shares), float(buy_cost),
             float(sell_price), realized_pl, realized_pct, bought_on or None,
             fee, tax),
        )
        conn.commit()
        cursor.close()
        return True
    except Exception as e:
        conn.rollback()
        print(f"❌ 記錄已實現損益失敗: {e}")
        return False
    finally:
        release_db_connection(conn)


def summarize_trade_habits(uid, with_after=False):
    """
    操作習慣統計。全部由既有的 realized_trades 與 position_change_logs 算出，
    不產生任何新的訊號、分數或建議——只是把「你實際做了什麼」攤開來。

    刻意分成兩段：預設只跑資料庫查詢（毫秒級），
    with_after=True 時才另外抓報價算「賣出後走勢」。
    交易紀錄頁本來就慢，這一塊做成點開才算，不影響原本的載入時間。
    """
    trades = get_realized_trades(uid, limit=1000)
    scored = [t for t in trades if t.get("realized_pl") is not None]
    logs = get_position_change_logs(uid, limit=5000)
    logs = _filter_voided_same_day_logs(logs)
    out = {"n": len(scored), "n_logs": len(logs)}

    # ── 1. 賺錢與賠錢的持有天數 ──
    # 多數人賺一點就跑、賠了拗很久。這兩個數字擺在一起會直接顯示出來。
    win_days, lose_days = [], []
    for t in scored:
        if not (t.get("bought_on") and t.get("sold_on")):
            continue
        d = (t["sold_on"] - t["bought_on"]).days
        (win_days if t["realized_pl"] >= 0 else lose_days).append(d)
    out["hold"] = {
        "win_avg": (sum(win_days) / len(win_days)) if win_days else None,
        "lose_avg": (sum(lose_days) / len(lose_days)) if lose_days else None,
        "win_n": len(win_days), "lose_n": len(lose_days),
    }

    # ── 2. 賣出理由分布與各自的結果 ──
    by_reason = {}
    for t in scored:
        r = t.get("sell_reason") or "未填"
        b = by_reason.setdefault(r, {"n": 0, "pl": 0.0, "pcts": []})
        b["n"] += 1
        b["pl"] += t["realized_pl"]
        if t.get("realized_pct") is not None:
            b["pcts"].append(t["realized_pct"])
    for b in by_reason.values():
        b["avg_pct"] = (sum(b["pcts"]) / len(b["pcts"])) if b["pcts"] else None
        b["win_rate"] = None
    for r, b in by_reason.items():
        wins = len([t for t in scored
                    if (t.get("sell_reason") or "未填") == r and t["realized_pl"] > 0])
        b["win_rate"] = wins / b["n"] * 100 if b["n"] else None
    out["reasons"] = sorted(by_reason.items(), key=lambda x: x[1]["n"], reverse=True)

    # ── 3. 往上加碼 vs 往下攤平 ──
    # 用同一檔前後兩次「加碼」的成交價比較：後買的比較便宜就是往下攤平。
    # 這只是描述行為，不判斷對錯——攤平本身沒有好壞，
    # 但「說自己不攤平卻一直在攤平」值得自己知道。
    adds = {}
    for lg in sorted(logs, key=lambda x: (x.get("trade_date") or date.min,
                                          x.get("id") or 0)):
        if lg.get("action") != "add" or not lg.get("trade_price"):
            continue
        adds.setdefault(str(lg["code"]).strip(), []).append(float(lg["trade_price"]))
    up, down = 0, 0
    down_codes = set()
    for code, prices in adds.items():
        for prev, cur in zip(prices, prices[1:]):
            if cur < prev:
                down += 1
                down_codes.add(code)
            elif cur > prev:
                up += 1
    out["adds"] = {"up": up, "down": down, "codes": sorted(down_codes)}

    # 往下攤平過的標的，最後賣出的結果如何
    if down_codes:
        rel = [t for t in scored if str(t["code"]).strip() in down_codes]
        out["adds"]["closed_n"] = len(rel)
        out["adds"]["closed_pl"] = sum(t["realized_pl"] for t in rel) if rel else None

    # ── 4. 最常交易的產業 ──
    ind_map = get_industry_map() or {}
    by_ind = {}
    for t in scored:
        raw = ind_map.get(str(t["code"]).strip())
        if not raw:
            continue
        nm = industry_name(raw)
        b = by_ind.setdefault(nm, {"n": 0, "pl": 0.0})
        b["n"] += 1
        b["pl"] += t["realized_pl"]
    out["industries"] = sorted(by_ind.items(), key=lambda x: x[1]["n"], reverse=True)[:5]

    # ── 5. 賣出後走勢（需要抓報價，只有明確要求時才算）──
    if with_after and scored:
        codes = sorted({str(t["code"]).strip() for t in scored})
        prices = get_realtime_stocks_bulk(codes, rng="1d")
        higher, lower, rows = 0, 0, []
        for t in scored:
            pr = prices.get(str(t["code"]).strip())
            if not pr or not t.get("sell_price"):
                continue
            chg = (pr["close"] - t["sell_price"]) / t["sell_price"] * 100
            rows.append((t, chg))
            if chg > 0:
                higher += 1
            elif chg < 0:
                lower += 1
        rows.sort(key=lambda x: x[1], reverse=True)

        # 扣掉同期大盤。
        #
        # 「賣完還漲 14 筆」本身說明不了什麼——如果那段期間大盤漲 10%，
        # 你不賣它也只是跟著大盤走。要判斷賣得對不對，得看「相對大盤」。
        taiex_hist = {}
        try:
            for d, close in (_fetch_taiex_history("1y") or []):
                if close:
                    taiex_hist[d] = float(close)
        except Exception as exc:
            print(f"⚠️ 賣出後走勢取大盤基準失敗: {exc}")
        taiex_now = None
        if taiex_hist:
            taiex_now = taiex_hist[max(taiex_hist)]

        def market_change_since(sold_on):
            """從賣出日到現在的大盤漲跌幅；查不到當天就往前找最近的交易日。"""
            if not sold_on or not taiex_hist or not taiex_now:
                return None
            base = taiex_hist.get(sold_on)
            if base is None:
                earlier = [d for d in taiex_hist if d <= sold_on]
                if not earlier:
                    return None
                base = taiex_hist[max(earlier)]
            if not base:
                return None
            return (taiex_now - base) / base * 100

        # 同一檔可能分好幾次賣出，逐筆列會變成同一個名字出現十次。
        # 依「代號＋賣出理由」合併成一列：理由不同代表是不同的決策，
        # 混在一起就看不出哪個理由賣得準，所以理由不合併。
        #
        # 合併時用股數加權：賣 1000 股和賣 1 股不該算同樣的份量。
        merged = {}
        for t, chg in rows:
            code = str(t["code"]).strip()
            reason = str(t.get("sell_reason") or "").strip() or "未填理由"
            key = (code, reason)
            mkt = market_change_since(t.get("sold_on"))
            sh = abs(int(t.get("shares") or 0)) or 1
            m = merged.setdefault(key, {
                "code": code, "reason": reason, "lots": 0, "shares": 0,
                "chg_w": 0.0, "mkt_w": 0.0, "mkt_shares": 0,
                "first_sold": None, "last_sold": None,
            })
            m["lots"] += 1
            m["shares"] += sh
            m["chg_w"] += chg * sh
            if mkt is not None:
                m["mkt_w"] += mkt * sh
                m["mkt_shares"] += sh
            sold = t.get("sold_on")
            if sold:
                if m["first_sold"] is None or sold < m["first_sold"]:
                    m["first_sold"] = sold
                if m["last_sold"] is None or sold > m["last_sold"]:
                    m["last_sold"] = sold

        # 名稱要另外查：realized_trades 沒有存 name 欄位，
        # 先前寫 t.get("name") 永遠是 None，畫面上就只剩一排數字代號。
        inst_for_name = fetch_institutional_data() or {}

        detail = []
        for (code, reason), m in merged.items():
            chg = m["chg_w"] / m["shares"]
            mkt = (m["mkt_w"] / m["mkt_shares"]) if m["mkt_shares"] else None
            detail.append({
                "code": code,
                "name": str(stock_display_name(code, inst_for_name)),
                "sold_on": m["last_sold"],
                "first_sold": m["first_sold"],
                "lots": m["lots"],
                "shares": m["shares"],
                "chg": chg,
                "market": mkt,
                "excess": (chg - mkt) if mkt is not None else None,
                "reason": reason,
            })
        detail.sort(key=lambda x: x["chg"], reverse=True)

        # 依理由分組。這是這個統計真正的用途：
        # 停利組若「賣後相對大盤還漲很多」＝賣太早；
        # 停損組若「賣後相對大盤繼續跌」＝賣對了。
        groups = {}
        for r in detail:
            groups.setdefault(r["reason"], []).append(r)
        by_reason = []
        for reason, items in groups.items():
            withm = [x for x in items if x["excess"] is not None]
            by_reason.append({
                "reason": reason,
                "n": len(items),
                "avg_chg": sum(x["chg"] for x in items) / len(items),
                "avg_market": (sum(x["market"] for x in withm) / len(withm)
                               if withm else None),
                "avg_excess": (sum(x["excess"] for x in withm) / len(withm)
                               if withm else None),
                # 每組只列前 5 檔，其餘收合——一千筆的話整頁會捲不完。
                # 依「相對大盤」絕對值排序：最極端的那幾筆才有參考價值，
                # 中間接近 0 的看了也不會改變任何判斷。
                "items": sorted(items,
                                key=lambda x: abs(x["excess"] or 0),
                                reverse=True),
            })
        by_reason.sort(key=lambda g: g["n"], reverse=True)

        out["after"] = {
            "higher": higher, "lower": lower, "n": len(rows),
            "best": rows[0] if rows else None,
            "worst": rows[-1] if rows else None,
            "rows": detail,
            "by_reason": by_reason,
            "has_market": bool(taiex_hist),
        }
    return out


def get_trade_filters(user_id):
    """回傳這位使用者交易紀錄裡出現過的月份與股票代號，用來產生篩選選項。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT to_char(sold_on, 'YYYY-MM') AS m
            FROM realized_trades WHERE user_id = %s AND sold_on IS NOT NULL
            ORDER BY m DESC
            """,
            (str(user_id).strip(),))
        months = [r[0] for r in cursor.fetchall()]
        cursor.execute(
            """
            SELECT code FROM realized_trades WHERE user_id = %s
            UNION
            SELECT code FROM position_change_logs WHERE user_id = %s
            ORDER BY code
            """,
            (str(user_id).strip(), str(user_id).strip()))
        codes = [r[0] for r in cursor.fetchall()]
        cursor.close()
        return months, codes
    except Exception as e:
        print(f"❌ 讀取交易篩選選項失敗: {e}")
        return [], []
    finally:
        release_db_connection(conn)
