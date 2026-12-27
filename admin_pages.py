"""管理員後台。"""
import admin_console as _admin_console
import app_installs
import calendar
import html
import json
import os
import threading
import time
from background_jobs import RENDER_MEMORY_LIMIT_MB, _current_process_rss_bytes
from datetime import date, datetime, timedelta, timezone
from db_core import get_db_connection, release_db_connection
from flask import make_response, redirect, request
from institutional_flows import fetch_institutional_data
from leaderboard_data import clear_leaderboard_cache
from page_shell import render_page
from push_pages import _admin_app_installs
from site_switches import (
    _admin_feature_flags, _maintenance_state, _parse_admin_datetime, _set_admin_feature_flag,
    _set_maintenance,
)
from stock_quotes import stock_display_name
from tw_calendar import _TWSE_MARKET_CALENDAR, _twse_calendar_day_info, taiwan_today
from urllib.parse import quote
from user_accounts import (
    _activity_feature_label, _admin_format_time, _admin_system_data_status_report, _admin_user_rows,
    csrf_hidden_input, current_web_user, is_admin, safe_html_text, set_push_flags, valid_web_csrf,
)
from web_app import app, web_login_required



def build_usage_stats_report():
    """
    使用狀況統計。

    刻意只給聚合數字，不顯示任何個別使用者的持股明細——
    使用者輸入持股時預設「作者不會看我買了什麼」，那是個人財務資料。
    要判斷「這個工具有沒有人在用」，聚合數字已經足夠；
    看個別持股不會讓判斷更準，只會踩到不該踩的線。

    「最多人持有」列的是被幾個人持有，不是誰持有——
    3 人以上才顯示，避免只有一個人持有時等於指名道姓。
    """
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        stats = {}

        cur.execute("SELECT COUNT(*) FROM users")
        stats["users"] = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE last_seen >= NOW() - INTERVAL '7 days'")
        stats["active7"] = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE last_seen >= NOW() - INTERVAL '30 days'")
        stats["active30"] = cur.fetchone()[0]

        cur.execute("SELECT COUNT(DISTINCT user_id), COUNT(*) FROM positions")
        stats["pos_users"], stats["pos_rows"] = cur.fetchone()
        cur.execute("SELECT COUNT(DISTINCT user_id), COUNT(*) FROM watchlists")
        stats["wl_users"], stats["wl_rows"] = cur.fetchone()
        cur.execute("SELECT COUNT(*) FROM user_profile")
        stats["profiles"] = cur.fetchone()[0]
        cur.execute("SELECT COUNT(DISTINCT user_id), COUNT(*) FROM realized_trades")
        stats["tr_users"], stats["tr_rows"] = cur.fetchone()

        # 熱門標的：只算「多少人持有」，不記錄是誰、也不看金額
        cur.execute("""
            SELECT code, COUNT(DISTINCT user_id) AS n FROM positions
            GROUP BY code HAVING COUNT(DISTINCT user_id) >= 3
            ORDER BY n DESC, code LIMIT 8
        """)
        stats["hot_pos"] = cur.fetchall()
        cur.execute("""
            SELECT code, COUNT(DISTINCT user_id) AS n FROM watchlists
            GROUP BY code HAVING COUNT(DISTINCT user_id) >= 3
            ORDER BY n DESC, code LIMIT 8
        """)
        stats["hot_wl"] = cur.fetchall()
        cur.close()
    except Exception as e:
        print(f"❌ 讀取使用統計失敗: {e}")
        return f"❌ 統計查詢失敗，請看 Render Logs。"
    finally:
        release_db_connection(conn)

    inst = fetch_institutional_data() or {}
    lines = ["📈 使用狀況統計", "─" * 14]
    lines.append(f"👥 使用者　{stats['users']} 人")
    lines.append(f"　近 7 天活躍　{stats['active7']} 人")
    lines.append(f"　近 30 天活躍　{stats['active30']} 人")

    lines.append("")
    lines.append("📦 功能使用")
    avg_pos = (stats["pos_rows"] / stats["pos_users"]) if stats["pos_users"] else 0
    avg_wl = (stats["wl_rows"] / stats["wl_users"]) if stats["wl_users"] else 0
    lines.append(f"　建立持股　{stats['pos_users']} 人"
                 + (f"（平均 {avg_pos:.1f} 筆）" if stats["pos_users"] else ""))
    lines.append(f"　自選清單　{stats['wl_users']} 人"
                 + (f"（平均 {avg_wl:.1f} 檔）" if stats["wl_users"] else ""))
    lines.append(f"　填過問卷　{stats['profiles']} 人")
    lines.append(f"　有賣出紀錄　{stats['tr_users']} 人（共 {stats['tr_rows']} 筆）")

    # 轉換率：註冊了但沒建持股的比例，是判斷「卡在哪一步」的關鍵
    if stats["users"]:
        rate = stats["pos_users"] / stats["users"] * 100
        lines.append(f"　→ {rate:.0f}% 的使用者建立過持股")

    if stats["hot_pos"]:
        lines.append("")
        lines.append("🔥 最多人持有（3 人以上才顯示）")
        for code, n in stats["hot_pos"]:
            lines.append(f"　{stock_display_name(code, inst)} {code}　{n} 人")
    if stats["hot_wl"]:
        lines.append("")
        lines.append("👀 最多人自選（3 人以上才顯示）")
        for code, n in stats["hot_wl"]:
            lines.append(f"　{stock_display_name(code, inst)} {code}　{n} 人")

    lines += [
        "",
        "─" * 14,
        "※ 只顯示聚合數字。個別使用者的持股內容、",
        "　 股數與金額不會出現在這裡，也不應該去查。",
    ]
    return "\n".join(lines)

HEALTH_SAMPLE_INTERVAL = 300

_last_health_sample_at = 0.0

_health_sample_lock = threading.Lock()


def _ensure_system_health_table():
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS system_health_samples (id BIGSERIAL PRIMARY KEY, sampled_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), worker_pid INTEGER, rss_bytes BIGINT NOT NULL DEFAULT 0, db_bytes BIGINT NOT NULL DEFAULT 0)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_system_health_samples_time ON system_health_samples(sampled_at DESC)")
        conn.commit(); cur.close(); return True
    except Exception as exc:
        try: conn.rollback()
        except Exception: pass
        print(f"⚠️ 系統健康表初始化失敗：{exc}"); return False
    finally:
        release_db_connection(conn)


def _record_system_health_sample(force=False):
    global _last_health_sample_at
    now = time.time()
    with _health_sample_lock:
        if not force and now - _last_health_sample_at < HEALTH_SAMPLE_INTERVAL:
            return
        _last_health_sample_at = now
    if not _ensure_system_health_table(): return
    conn = None
    try:
        rss = _current_process_rss_bytes()
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("SELECT pg_database_size(current_database())")
        db_bytes = int(cur.fetchone()[0] or 0)
        cur.execute("INSERT INTO system_health_samples(worker_pid,rss_bytes,db_bytes) VALUES (%s,%s,%s)", (os.getpid(), rss, db_bytes))
        conn.commit(); cur.close()
    except Exception as exc:
        try: conn.rollback()
        except Exception: pass
        print(f"⚠️ 寫入系統健康樣本失敗：{exc}")
    finally:
        if conn is not None:
            try: release_db_connection(conn)
            except Exception: pass


def _system_health_summary():
    _record_system_health_sample()
    rss = _current_process_rss_bytes()
    limit = int(RENDER_MEMORY_LIMIT_MB * 1024 * 1024)
    result = {"rss":rss,"limit":limit,"rss_pct":(rss/limit*100) if limit else 0,"peak_24h":rss,"peak_24h_pct":(rss/limit*100) if limit else 0,"db_bytes":0,"db_growth_per_day":None,"db_days_to_limit":None}
    conn = None
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("SELECT pg_database_size(current_database())"); result["db_bytes"] = int(cur.fetchone()[0] or 0)
        cur.execute("SELECT COALESCE(MAX(rss_bytes),0) FROM system_health_samples WHERE sampled_at >= NOW() - INTERVAL '24 hours'")
        peak = int(cur.fetchone()[0] or 0)
        if peak:
            result["peak_24h"] = peak; result["peak_24h_pct"] = peak/limit*100 if limit else 0
        cur.execute("SELECT sampled_at, db_bytes FROM system_health_samples WHERE sampled_at >= NOW() - INTERVAL '7 days' ORDER BY sampled_at ASC LIMIT 1")
        first = cur.fetchone()
        cur.execute("SELECT sampled_at, db_bytes FROM system_health_samples ORDER BY sampled_at DESC LIMIT 1")
        last = cur.fetchone()
        if first and last and last[1] > first[1] and last[0] > first[0]:
            days=max((last[0]-first[0]).total_seconds()/86400, 1/24)
            growth=(last[1]-first[1])/days
            result["db_growth_per_day"] = growth
            if growth > 0:
                result["db_days_to_limit"] = max(500*1024*1024-result["db_bytes"],0)/growth
        cur.close()
    except Exception as exc:
        try: conn.rollback()
        except Exception: pass
        print(f"⚠️ 系統健康摘要失敗：{exc}")
    finally:
        if conn is not None:
            try: release_db_connection(conn)
            except Exception: pass
    return result


def _fmt_mb_bytes(value):
    return f"{float(value or 0)/1024/1024:.1f} MB"


def _cleanup_candidates():
    rows=[]
    stats,_=get_db_stats(); size_map={str(name):int(size or 0) for name,_n,size in stats}
    conn=get_db_connection()
    try:
        cur=conn.cursor()
        for table,(col,days) in RETENTION_DAYS.items():
            if table not in size_map: continue
            if days:
                cur.execute(f"SELECT COUNT(*), MIN({col}), MAX({col}) FROM {table} WHERE {col} < CURRENT_DATE - %s", (days,))
            else:
                cur.execute(f"SELECT COUNT(*), MIN({col}), MAX({col}) FROM {table} WHERE {col} < NOW()")
            count,oldest,newest=cur.fetchone() or (0,None,None)
            cur.execute(f"SELECT COUNT(*) FROM {table}"); total=int(cur.fetchone()[0] or 0)
            size=size_map.get(table,0); estimated=int(size*(int(count or 0)/total)) if total else 0
            rows.append({"table":table,"column":col,"days":days,"count":int(count or 0),"oldest":oldest,"newest":newest,"total":total,"size":size,"estimated_bytes":estimated})
        cur.close()
    except Exception as exc:
        try: conn.rollback()
        except Exception: pass
        print(f"⚠️ 可清理資料預覽失敗：{exc}")
    finally: release_db_connection(conn)
    return rows

# ── 資料保留期限 ──
# Supabase 免費方案 500MB。inst_history 每天約 2,000 筆、一年約 60MB，
# 單靠它可以撐好幾年；真正會隨使用者數線性成長的是 watchlist_scores
# （使用者數 × 自選檔數 × 天數），開放給多人使用後必須設上限。
#
# 期限訂在「遠大於實際查詢範圍」而不是「剛好夠用」：
# 程式只查 inst_history 最近 20 天，但保留兩年，
# 留著是為了日後想做回測時有東西可用——資料刪掉就再也回不來了
# （TWSE T86 可以回補，但 TPEx 上櫃那個端點只給最新一日，刪了就沒了）。
RETENTION_DAYS = {
    "inst_history": ("trade_date", 730),        # 2 年，保留回測空間
    "watchlist_scores": ("snapshot_date", 400),  # 約 1 年多，只用於比對變化
    "portfolio_snapshots": ("snapshot_date", 1095),  # 3 年，每人每天才一筆
    "pick_history": ("pick_date", 1095),         # 3 年，量極小且是成效追蹤的依據
    "industry_momentum_history": ("snapshot_date", 1095),
    "web_sessions": ("expires_at", 0),           # 過期即可刪
    "oauth_login_states": ("expires_at", 0),      # OAuth state 短效且一次性
    "web_login_handoffs": ("expires_at", 0),      # 換網址轉換碼，60 秒即過期
    "leaderboard_rank_snapshots": ("snapshot_date", 1095),
    "activity_log": ("occurred_at", 730),
    "line_event_dedup": ("received_at", 14),
    "premarket_events": ("created_at", 730),
    "premarket_snapshots": ("snapshot_date", 730),
}


def get_db_stats():
    """
    各表的筆數與磁碟用量。開放使用後要能一眼看出哪張表在暴衝，
    而不是等到寫入開始失敗才發現額度用完。
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        # 只看 public schema。Supabase 內建的 auth／storage 等 schema 有幾十張
        # 系統表（oauth_clients、sso_domains…），全列出來會把自己的資料表淹沒，
        # 而那些也不是你能控制或需要清理的。
        cursor.execute("""
            SELECT relname,
                   n_live_tup,
                   pg_total_relation_size(relid)
            FROM pg_stat_user_tables
            WHERE schemaname = 'public'
            ORDER BY pg_total_relation_size(relid) DESC
        """)
        rows = cursor.fetchall()
        cursor.execute("SELECT pg_database_size(current_database())")
        total = cursor.fetchone()[0]
        cursor.close()
        return rows, total
    except Exception as e:
        print(f"❌ 讀取資料庫統計失敗: {e}")
        return [], 0
    finally:
        release_db_connection(conn)


def _admin_history_candidates(limit=100):
    """找真正可疑的「孤兒新增」紀錄，避免把正常買進後賣出的交易誤判成異常。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            WITH d AS (
                SELECT user_id, code, trade_date,
                       SUM(CASE WHEN action='add' AND COALESCE(shares_delta,0)>0
                                THEN shares_delta ELSE 0 END) AS add_shares,
                       BOOL_AND(action='add' AND COALESCE(shares_delta,0)>0) AS all_adds
                FROM position_change_logs
                GROUP BY user_id, code, trade_date
            ),
            cp AS (
                SELECT user_id, code, COALESCE(SUM(shares),0) AS shares
                FROM positions
                GROUP BY user_id, code
            )
            SELECT d.user_id, COALESCE(u.display_name,'(未知)'), d.code, d.trade_date,
                   d.add_shares, COALESCE(cp.shares,0),
                   COALESCE((SELECT SUM(COALESCE(x.shares_delta,0))
                             FROM position_change_logs x
                             WHERE x.user_id=d.user_id AND x.code=d.code
                               AND x.trade_date<d.trade_date),0)
            FROM d
            LEFT JOIN cp ON cp.user_id=d.user_id AND cp.code=d.code
            LEFT JOIN users u ON u.user_id=d.user_id
            WHERE d.all_adds
              AND d.add_shares>0
              AND COALESCE(cp.shares,0)=0
              AND COALESCE((SELECT SUM(COALESCE(x.shares_delta,0))
                            FROM position_change_logs x
                            WHERE x.user_id=d.user_id AND x.code=d.code
                              AND x.trade_date<d.trade_date),0)<=0
              AND NOT EXISTS (
                  SELECT 1 FROM position_change_logs x
                  WHERE x.user_id=d.user_id AND x.code=d.code
                    AND x.trade_date>d.trade_date AND x.action='reduce'
              )
              AND NOT EXISTS (
                  SELECT 1 FROM realized_trades r
                  WHERE r.user_id=d.user_id AND r.code=d.code
                    AND r.sold_on>d.trade_date
              )
            ORDER BY d.trade_date DESC
            LIMIT %s
        """, (int(limit),))
        rows=cur.fetchall(); cur.close(); return rows
    except Exception as exc:
        print(f"❌ 管理異常排查失敗：{exc}"); return []
    finally:
        release_db_connection(conn)


def _admin_dashboard_data():
    conn=get_db_connection()
    try:
        cur=conn.cursor(); d={}
        queries={'users':'SELECT COUNT(*) FROM users','active_today':'SELECT COUNT(*) FROM users WHERE last_seen >= CURRENT_DATE','positions':'SELECT COUNT(*) FROM positions','trades':'SELECT COUNT(*) FROM realized_trades','logs':'SELECT COUNT(*) FROM position_change_logs','activity_today':'SELECT COUNT(*) FROM activity_log WHERE occurred_at >= CURRENT_DATE'}
        for k,q in queries.items():
            try: cur.execute(q); d[k]=int(cur.fetchone()[0] or 0)
            except Exception:
                d[k]=0
                try: conn.rollback()
                except Exception: pass
        cur.close(); return d
    except Exception as exc:
        print(f'⚠️ 管理首頁統計失敗：{exc}'); return {k:0 for k in ['users','active_today','positions','trades','logs','activity_today']}
    finally:
        release_db_connection(conn)


def _admin_recent_activity(limit=12):
    conn=get_db_connection()
    try:
        cur=conn.cursor(); cur.execute('SELECT a.occurred_at, COALESCE(u.display_name, a.user_id), a.feature, a.action FROM activity_log a LEFT JOIN users u ON u.user_id=a.user_id ORDER BY a.occurred_at DESC LIMIT %s',(int(limit),))
        rows=cur.fetchall(); cur.close(); return rows
    except Exception as exc:
        print(f'⚠️ 讀取管理操作紀錄失敗：{exc}'); return []
    finally:
        release_db_connection(conn)


def _admin_transaction_rows(limit=200, user_id=None, code=None):
    """真正的歷史交易：買進/加碼看 position_change_logs；賣出以 realized_trades 為準。"""
    conn=get_db_connection()
    try:
        cur=conn.cursor(); params=[]; clauses=[]
        if user_id: clauses += ['p.user_id=%s']; params += [str(user_id).strip()]
        if code: clauses += ['p.code=%s']; params += [str(code).strip()]
        where=('WHERE '+ ' AND '.join(clauses)) if clauses else ''
        cur.execute(f'''SELECT p.id,p.user_id,p.code,p.trade_date,p.action,p.shares_delta,p.trade_price,p.note,u.display_name FROM position_change_logs p LEFT JOIN users u ON u.user_id=p.user_id {where} ORDER BY p.trade_date DESC,p.id DESC LIMIT %s''',tuple(params+[int(limit)]))
        logs=cur.fetchall()
        rparams=[]; rclauses=[]
        if user_id: rclauses += ['r.user_id=%s']; rparams += [str(user_id).strip()]
        if code: rclauses += ['r.code=%s']; rparams += [str(code).strip()]
        rwhere=('WHERE '+ ' AND '.join(rclauses)) if rclauses else ''
        cur.execute(f'''SELECT r.user_id,r.code,r.sold_on,r.shares,r.buy_cost,r.sell_price,r.realized_pl,r.realized_pct,r.fee,r.tax,r.sell_reason,u.display_name FROM realized_trades r LEFT JOIN users u ON u.user_id=r.user_id {rwhere} ORDER BY r.sold_on DESC,r.id DESC LIMIT %s''',tuple(rparams+[int(limit)]))
        sells=cur.fetchall(); cur.close()
        rows=[]
        # 先依照既有的「同日完全配對」規則，把誤加後撤回的 add 排除。
        grouped={}
        for r in logs:
            rid,ruid,rcode,rdate,raction,rdelta=r[0],r[1],r[2],r[3],str(r[4]).strip(),int(r[5] or 0)
            grouped.setdefault((ruid,rcode,rdate),[]).append((rid,raction,rdelta))
        voided=set()
        for items in grouped.values():
            adds={}; reduces={}
            for rid,action,delta in sorted(items,key=lambda x:x[0] or 0):
                if action=='add' and delta>0: adds.setdefault(delta,[]).append(rid)
                elif action in {'reduce','delete'} and delta<0: reduces.setdefault(abs(delta),[]).append(rid)
            for qty in set(adds)&set(reduces):
                for rid in adds[qty][:min(len(adds[qty]),len(reduces[qty]))]: voided.add(rid)
                for rid in reduces[qty][:min(len(adds[qty]),len(reduces[qty]))]: voided.add(rid)
        for r in logs:
            if r[0] in voided: continue
            if str(r[4]).strip()=='add':
                rows.append({'user_id':r[1],'code':r[2],'date':r[3],'type':'buy','shares':r[5],'price':r[6],'note':r[7],'name':r[8]})
        for r in sells:
            rows.append({'user_id':r[0],'code':r[1],'date':r[2],'type':'sell','shares':r[3],'buy_cost':r[4],'price':r[5],'realized_pl':r[6],'realized_pct':r[7],'fee':r[8],'tax':r[9],'reason':r[10],'name':r[11]})
        rows.sort(key=lambda x:(x.get('date') or date.min), reverse=True)
        return rows[:int(limit)]
    except Exception as exc:
        print(f'⚠️ 管理歷史交易查詢失敗：{exc}'); return []
    finally:
        release_db_connection(conn)


def _admin_tx_html(rows):
    if not rows: return '<div class="more-note">目前沒有正式買賣紀錄。</div>'
    parts=[]
    for r in rows:
        code=html.escape(str(r.get('code') or '')); name=html.escape(str(stock_display_name(r.get('code'), {}) or r.get('code') or '')); who=html.escape(str(r.get('name') or r.get('user_id') or '')); day=html.escape(str(r.get('date') or ''))
        if r.get('type')=='buy':
            shares=int(r.get('shares') or 0); price=r.get('price'); ptxt=f'{float(price):,.2f}' if price is not None else '待確認'
            parts.append(f'<div class="tx-card"><div class="tx-top"><b>{name} <small>{code}</small></b><span class="tx-buy">🟢 買進／加碼</span></div><div class="tx-meta">{day} · {who}</div><div class="tx-grid"><div><b>{shares:,}</b><small>股數</small></div><div><b>{ptxt}</b><small>成本／成交價</small></div><div><b>—</b><small>已實現損益</small></div></div></div>')
        else:
            shares=int(r.get('shares') or 0); price=r.get('price'); pl=r.get('realized_pl'); pct=r.get('realized_pct'); ptxt=f'{float(price):,.2f}' if price is not None else '待確認'; pltxt=f'{float(pl):+,.0f}' if pl is not None else '待確認'; pcttxt=f'{float(pct):+.2f}%' if pct is not None else '—'; cls='up' if pl is not None and float(pl)>=0 else 'down' if pl is not None else 'flat'; reason=html.escape(str(r.get('reason') or '')); reason_html=f'<small>理由：{reason}</small>' if reason else ''
            parts.append(f'<div class="tx-card"><div class="tx-top"><b>{name} <small>{code}</small></b><span class="tx-sell">🔴 賣出</span></div><div class="tx-meta">{day} · {who}</div><div class="tx-grid"><div><b>{shares:,}</b><small>股數</small></div><div><b>{ptxt}</b><small>賣出價</small></div><div><b class="{cls}">{pltxt}</b><small>已實現損益 {pcttxt}</small></div></div>{reason_html}</div>')
    return ''.join(parts)


@app.route('/web/admin')
@web_login_required
def web_admin(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    state=_maintenance_state(); on=bool(state.get('active'))
    return render_page('管理員後台',_admin_console.hub_html('🟠 維護中' if on else '🟢 正常',on),'more')


def _leaderboard_periods_for_admin(target_date):
    d = target_date if isinstance(target_date, date) else date.fromisoformat(str(target_date))
    q = (d.month - 1) // 3 + 1
    return [("month", f"{d.year}-{d.month:02d}", f"{d.year}/{d.month:02d} 月榜"), ("season", f"{d.year}Q{q}", f"{d.year} 第 {q} 季")]


def _leaderboard_admin_members():
    conn = get_db_connection()
    try:
        cur = conn.cursor(); cur.execute("SELECT m.user_id, m.nickname FROM leaderboard_members m ORDER BY m.nickname, m.user_id")
        rows = cur.fetchall(); cur.close(); return [(str(r[0]), str(r[1] or r[0])) for r in rows]
    except Exception as exc:
        print(f"⚠️ 讀取排行榜成員失敗：{exc}"); return []
    finally: release_db_connection(conn)


@app.route('/web/admin/data-cleanup', methods=['GET','POST'])
@web_login_required
def web_admin_data_cleanup(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    if request.method=='POST':
        if not valid_web_csrf(): return make_response('CSRF validation failed',403)
        action=str(request.form.get('action') or '').strip(); table=str(request.form.get('table') or '').strip()
        if action!='cleanup' or table not in RETENTION_DAYS: return make_response('未知清理操作',400)
        col,days=RETENTION_DAYS[table]; conn=get_db_connection(); deleted=0
        try:
            cur=conn.cursor()
            if days: cur.execute(f"DELETE FROM {table} WHERE {col} < CURRENT_DATE - %s",(days,))
            else: cur.execute(f"DELETE FROM {table} WHERE {col} < NOW()")
            deleted=cur.rowcount; conn.commit(); cur.close()
        except Exception as exc:
            try: conn.rollback()
            except Exception: pass
            print(f"❌ 管理員清理 {table} 失敗：{exc}"); return make_response('清理失敗：'+html.escape(str(exc)),500)
        finally: release_db_connection(conn)
        print(f"🧹 管理員 {uid} 清理 {table}: {deleted:,} 筆")
        return redirect('/web/admin/data-cleanup?cleaned='+quote(f'{table}｜{deleted:,} 筆'))
    health=_system_health_summary(); candidates=_cleanup_candidates(); cleaned=request.args.get('cleaned')
    rss_pct=health['rss_pct']; peak_pct=health['peak_24h_pct']
    def level(p): return '🟢 正常' if p<70 else ('🟡 注意' if p<85 else ('🟠 高風險' if p<95 else '🔴 接近上限'))
    db_days=health.get('db_days_to_limit'); growth=health.get('db_growth_per_day')
    forecast=(f'依最近 7 天樣本估算，約 {db_days:.0f} 天後達 500 MB' if db_days else '尚無足夠歷史樣本，持續收集後才會估算')
    preview=[]
    for item in candidates:
        table=item['table']; count=item['count']; est=_fmt_mb_bytes(item['estimated_bytes']); oldest=html.escape(str(item['oldest'] or '—'))
        if count:
            table_q=html.escape(table,quote=True)
            btn=f'''<form method="post" onsubmit="return confirm('確定刪除 {table} 中超過保留期限的 {count:,} 筆資料？此動作無法復原。')">{csrf_hidden_input()}<input type="hidden" name="action" value="cleanup"><input type="hidden" name="table" value="{table_q}"><button class="danger-btn">🗑️ 刪除 {count:,} 筆（約 {est}）</button></form>'''
            status=f'<b style="color:#b42318">可清理 {count:,} 筆</b> · 最舊 {oldest} · 約 {est}'
        else:
            btn='<span class="clean-ok">目前沒有符合條件的舊資料</span>'; status=f'<span class="clean-ok">目前沒有符合條件的舊資料</span> · 最舊 {oldest}'
        preview.append(f'<div class="clean-row"><div><h3>{html.escape(table)}</h3><small>欄位：{html.escape(item["column"])} · 保留 {item["days"]} 天 · 總筆數 {item["total"]:,} · 表大小 {_fmt_mb_bytes(item["size"])}</small><p>{status}</p></div><div>{btn}</div></div>')
    flash=f'<div class="clean-flash">✅ {html.escape(cleaned)}</div>' if cleaned else ''
    growth_text=f' · 最近樣本約 +{_fmt_mb_bytes(growth)}/天' if growth else ''
    body=f'''<style>.clean-wrap{{max-width:900px;margin:auto}}.health-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}}.health-card,.clean-panel{{background:#fff;border:1px solid #e4e8ee;border-radius:18px;padding:16px;margin:10px 0}}.health-card b{{font-size:24px;display:block;margin:4px 0}}.health-card small,.clean-row small{{color:#667085;line-height:1.6}}.health-meter{{height:9px;background:#edf0f4;border-radius:99px;overflow:hidden;margin:10px 0}}.health-meter i{{display:block;height:100%;width:{min(max(rss_pct,0),100):.1f}%;background:#111;border-radius:99px}}.clean-row{{padding:15px 0;border-bottom:1px solid #edf0f4;display:flex;justify-content:space-between;gap:15px;align-items:center}}.clean-row:last-child{{border-bottom:0}}.clean-row h3{{margin:0 0 4px}}.clean-row p{{margin:8px 0 0}}.danger-btn{{border:0;background:#b42318;color:#fff;border-radius:11px;padding:10px 14px;font-weight:800;white-space:nowrap}}.clean-ok{{color:#16803c;font-weight:700}}.clean-flash{{background:#ecfdf3;color:#067647;border:1px solid #abefc6;border-radius:14px;padding:12px;margin:12px 0}}@media(max-width:700px){{.health-grid{{grid-template-columns:1fr}}.clean-row{{display:block}}.danger-btn{{margin-top:10px;width:100%}}}}</style><div class="clean-wrap"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>🗄️ 資料清理 & 系統健康</h1><p>先看實際可清理數量，再決定要刪多少。核心資料不提供一鍵清空。</p></div>{flash}<div class="health-grid"><div class="health-card"><small>目前 Worker RSS</small><b>{_fmt_mb_bytes(health['rss'])} / {RENDER_MEMORY_LIMIT_MB:.0f} MB</b><div class="health-meter"><i></i></div><span>{level(rss_pct)} · {rss_pct:.1f}%</span></div><div class="health-card"><small>24 小時已記錄峰值</small><b>{_fmt_mb_bytes(health['peak_24h'])}</b><span>{level(peak_pct)} · {peak_pct:.1f}%</span><br><small>⚠️ 這是單一 Gunicorn worker RSS，不代表 Render 整個服務總 RAM。</small></div><div class="health-card"><small>Supabase 資料庫</small><b>{_fmt_mb_bytes(health['db_bytes'])} / 500 MB</b><span>{health['db_bytes']/(500*1024*1024)*100:.1f}%</span><br><small>{forecast}{growth_text}</small></div></div><div class="clean-panel"><h2>📊 可清理資料預覽</h2>{''.join(preview) or '<div class="more-note">目前沒有可清理資料表。</div>'}</div><div class="clean-panel"><b>安全規則</b><p class="more-note">刪除只依程式內建白名單與保留期限執行；不接受前端任意 SQL。刪除前會再次確認，不會碰 users、positions、realized_trades、position_change_logs。</p></div></div>'''
    return render_page('資料清理',body,'more')


@app.route('/web/admin/transactions')
@web_login_required
def web_admin_transactions(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    rows=_admin_transaction_rows(300)
    body=f'''<style>.tx-wrap{{max-width:860px;margin:auto}}.tx-filter,.tx-card{{background:#fff;border:1px solid #e4e8ee;border-radius:18px;padding:15px;margin:10px 0}}.tx-top,.tx-meta{{display:flex;justify-content:space-between;gap:10px;align-items:center}}.tx-meta{{font-size:13px;color:#667085;margin-top:5px}}.tx-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:14px}}.tx-grid small{{display:block;color:#667085;margin-top:5px}}.tx-buy{{color:#16794c;font-weight:700}}.tx-sell{{color:#b42318;font-weight:700}}.up{{color:#b42318!important}}.down{{color:#16794c!important}}.flat{{color:#667085!important}}</style><div class="tx-wrap"><div class="more-hero"><div class="eyebrow">READ ONLY</div><h1>📋 歷史交易</h1><p>這裡才是真正的買進／加碼／賣出紀錄，不再顯示難懂的「此前累計」盤點數字。</p></div><div class="tx-filter"><b>最近 {len(rows)} 筆正式交易</b><small>買進／加碼來自操作帳本；賣出以已實現損益紀錄為準。</small></div>{_admin_tx_html(rows)}</div>'''
    return render_page('歷史交易',body,'more')


@app.route('/web/admin/history')
@web_login_required
def web_admin_history(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    cs=_admin_history_candidates(200); items=''.join(f'<div class="more-item"><span><b>{html.escape(str(r[2]))}｜{html.escape(str(r[1]))}</b><small>日期 {r[3]}｜新增 {r[4]} 股｜目前持股 {r[5]} 股｜此前累計 {r[6]} 股</small></span></div>' for r in cs) or '<div class="more-note">沒有符合高信心條件的候選。</div>'
    body=f'<div class="more-hero"><div class="eyebrow">READ ONLY</div><h1>🔍 紀錄異常檢查</h1><p>這裡專門找疑似「誤新增後撤回」的舊資料，不是正常的歷史交易頁。</p></div><div class="more-group">{items}</div><div class="more-note">只讀安全檢查，不會自動刪除資料。</div>'
    return render_page('紀錄異常檢查',body,'more')

# 管理員工具：歷史除權息人工核對與補正。不根據股價變化猜測事件，也不自動改寫持股。
def _admin_exright_users_with_positions():
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT DISTINCT p.user_id,
                    COALESCE(NULLIF(u.display_name, ''), p.user_id) AS label
                    FROM positions p LEFT JOIN users u ON u.user_id=p.user_id
                    WHERE COALESCE(p.shares, 0) > 0
                    ORDER BY label, p.user_id""")
        rows = [(str(r[0]).strip(), str(r[1] or r[0])) for r in cur.fetchall()]
        cur.close()
        return rows
    except Exception as exc:
        print(f"⚠️ 讀取除權息補正使用者失敗：{exc}")
        return []
    finally:
        release_db_connection(conn)


def _admin_exright_position_codes(user_id):
    if not user_id:
        return []
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT code, SUM(shares)::BIGINT, COUNT(*)
                    FROM positions WHERE user_id=%s AND COALESCE(shares,0)>0
                    GROUP BY code ORDER BY code""", (str(user_id).strip(),))
        rows = [(str(r[0]).strip(), int(r[1] or 0), int(r[2] or 0)) for r in cur.fetchall()]
        cur.close()
        return rows
    except Exception as exc:
        print(f"⚠️ 讀取除權息補正持股失敗：{exc}")
        return []
    finally:
        release_db_connection(conn)


def _admin_exright_batch_preview(user_id, code, target_shares, ex_date, allow_missing_dates=False):
    """Preview historical correction; missing buy dates need explicit one-time admin override."""
    try:
        exday = date.fromisoformat(str(ex_date))
        target_shares = int(target_shares)
    except (TypeError, ValueError):
        return None, "請檢查除權日期與券商核對後的總股數。"
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        # Earlier sell/reduce records mean current lots alone cannot safely reconstruct the event.
        cur.execute("""SELECT 1 FROM position_change_logs
                    WHERE user_id=%s AND code=%s AND trade_date>%s AND action='reduce'
                    AND COALESCE(source,'') <> 'exright' LIMIT 1""",
                    (str(user_id).strip(), str(code).strip(), exday))
        if cur.fetchone():
            cur.close()
            return None, "這檔股票在除權日後有減碼／賣出紀錄，單靠目前持股批次無法安全回推。請先人工重建交易順序，暫勿套用。"
        cur.execute("""SELECT 1 FROM realized_trades
                    WHERE user_id=%s AND code=%s AND sold_on>%s LIMIT 1""",
                    (str(user_id).strip(), str(code).strip(), exday))
        if cur.fetchone():
            cur.close()
            return None, "這檔股票在除權日後已有正式賣出紀錄，為避免損益與股數錯帳，本工具先停止補正。"
        cur.execute("""SELECT id, shares, cost, bought_on FROM positions
                    WHERE user_id=%s AND code=%s AND COALESCE(shares,0)>0
                    ORDER BY bought_on NULLS LAST, id""", (str(user_id).strip(), str(code).strip()))
        rows = cur.fetchall()
        cur.close()
    except Exception as exc:
        print(f"⚠️ 歷史除權息預覽失敗：{exc}")
        return None, "讀取持股或交易紀錄失敗，請稍後重試。"
    finally:
        release_db_connection(conn)

    batches = []
    for r in rows:
        try:
            shares, cost = int(r[1] or 0), float(r[2] or 0)
        except (TypeError, ValueError):
            return None, "持股批次的股數或成本資料異常，請先修正資料再補正。"
        if shares <= 0:
            continue
        if cost <= 0:
            return None, "有持股批次的每股成本為 0 或無效值；為避免成本錯帳，請先檢查該批資料。"
        bought_on = r[3]
        assumed_pre_exdate = False
        if bought_on is None:
            if not allow_missing_dates:
                return None, "有持股批次缺少買進日期。若你已核對該批在除權日前持有，可勾選「本次管理員例外」繼續；此例外只適用這次補正。"
            # Explicit one-time override: treat undated lot as pre-ex-date, and disclose this assumption in preview/audit.
            bought_on = exday.fromordinal(exday.toordinal() - 1)
            assumed_pre_exdate = True
        if isinstance(bought_on, str):
            try:
                bought_on = date.fromisoformat(bought_on)
            except ValueError:
                return None, "有持股批次的買進日期格式異常，請先修正。"
        batches.append({"id": int(r[0]), "shares": shares, "cost": cost, "bought_on": bought_on,
                        "eligible": bought_on < exday, "assumed_pre_exdate": assumed_pre_exdate})
    if not batches:
        return None, "這位使用者目前沒有可補正的有效持股批次。"

    before = sum(b["shares"] for b in batches)
    eligible = [b for b in batches if b["eligible"]]
    post_event = [b for b in batches if not b["eligible"]]
    pre_before = sum(b["shares"] for b in eligible)
    post_shares = sum(b["shares"] for b in post_event)
    target_pre = target_shares - post_shares
    if not eligible:
        return None, "找不到除權日前買進的持股批次，無可調整的配股基礎。"
    if target_shares <= before or target_pre <= pre_before:
        return None, f"輸入的券商總股數需高於目前資料庫的 {before:,} 股，且除權日前批次需由 {pre_before:,} 股增加；請核對是否已調整或是否有賣出。"
    cost_before = sum(b["shares"] * b["cost"] for b in batches)
    allocated = 0
    for idx, b in enumerate(eligible):
        if idx == len(eligible) - 1:
            after_shares = target_pre - allocated
        else:
            after_shares = (target_pre * b["shares"]) // pre_before
            allocated += after_shares
        if after_shares <= 0:
            return None, "目標股數太小，無法合理分配到全部除權前批次；請核對資料。"
        b["after_shares"] = int(after_shares)
        b["after_cost"] = round((b["shares"] * b["cost"]) / after_shares, 4)
    for b in post_event:
        b["after_shares"] = b["shares"]
        b["after_cost"] = b["cost"]
    cost_after = sum(b["after_shares"] * b["after_cost"] for b in batches)
    return {"batches": batches, "before": before, "after": target_shares,
            "pre_before": pre_before, "pre_after": target_pre, "post_shares": post_shares,
            "cost_before": cost_before, "cost_after": cost_after,
            "batch_count": len(batches)}, None


def _admin_apply_historical_exright(user_id, code, ex_date, ratio, target_shares, admin_uid, note="", allow_missing_dates=False):
    """Apply a reviewed historical correction in one DB transaction; duplicate ex-date is blocked."""
    try:
        exday = date.fromisoformat(str(ex_date))
        rate = float(ratio)
        target_shares = int(target_shares)
    except (TypeError, ValueError):
        return False, "除權日期、配股倍率或股數格式不正確。"
    if exday > taiwan_today():
        return False, "除權日期不可是未來日期。"
    if not (1.0 < rate <= 20.0):
        return False, "配股後倍率必須大於 1 且不超過 20。"
    user_id, code = str(user_id).strip(), str(code).strip()
    if not user_id or not code or target_shares <= 0:
        return False, "請確認使用者、股票與股數。"
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT 1 FROM exright_manual_adjustments
                    WHERE user_id=%s AND code=%s AND ex_date=%s""", (user_id, code, exday))
        if cur.fetchone():
            conn.rollback(); cur.close()
            return False, "這檔股票在該除權日已經補正過，系統已阻止重複套用。"
        # Old versions might already have auto-applied this suspected event; never layer another adjustment on it.
        cur.execute("""SELECT 1 FROM exright_auto_applied
                    WHERE user_id=%s AND code=%s AND ex_date=%s LIMIT 1""", (user_id, code, exday))
        if cur.fetchone():
            conn.rollback(); cur.close()
            return False, "舊版已有這個除權日的自動套用紀錄。為避免重複加股，請先人工核對目前持股，不能直接再補正。"
        cur.execute("""SELECT 1 FROM position_change_logs
                    WHERE user_id=%s AND code=%s AND trade_date>%s AND action='reduce'
                    AND COALESCE(source,'') <> 'exright' LIMIT 1""", (user_id, code, exday))
        if cur.fetchone():
            conn.rollback(); cur.close()
            return False, "除權日後有減碼／賣出紀錄，需先重建交易順序，這次未修改持股。"
        cur.execute("""SELECT 1 FROM realized_trades
                    WHERE user_id=%s AND code=%s AND sold_on>%s LIMIT 1""", (user_id, code, exday))
        if cur.fetchone():
            conn.rollback(); cur.close()
            return False, "除權日後已有正式賣出紀錄，為避免損益錯帳，這次未修改持股。"
        cur.execute("""SELECT id, shares, cost, bought_on, note FROM positions
                    WHERE user_id=%s AND code=%s AND COALESCE(shares,0)>0
                    ORDER BY bought_on NULLS LAST, id FOR UPDATE""", (user_id, code))
        fetched = cur.fetchall()
        rows = []
        for r in fetched:
            shares, cost = int(r[1] or 0), float(r[2] or 0)
            if shares <= 0:
                continue
            if cost <= 0:
                conn.rollback(); cur.close()
                return False, "有持股批次的每股成本為 0 或無效值，已停止補正。"
            assumed_pre_exdate = False
            if r[3] is None:
                if not allow_missing_dates:
                    conn.rollback(); cur.close()
                    return False, "有持股批次缺少買進日期。若已核對該批於除權日前持有，請勾選本次管理員例外後重新預覽。"
                bought_on = exday.fromordinal(exday.toordinal() - 1)
                assumed_pre_exdate = True
            else:
                bought_on = r[3] if not isinstance(r[3], str) else date.fromisoformat(r[3])
            rows.append((int(r[0]), shares, cost, bought_on, r[4] or "", assumed_pre_exdate))
        if not rows:
            conn.rollback(); cur.close()
            return False, "找不到可補正的持股批次。"
        before_total = sum(r[1] for r in rows)
        eligible = [r for r in rows if r[3] < exday]
        post_event = [r for r in rows if r[3] >= exday]
        pre_before = sum(r[1] for r in eligible)
        post_shares = sum(r[1] for r in post_event)
        target_pre = target_shares - post_shares
        if not eligible:
            conn.rollback(); cur.close()
            return False, "找不到除權日前買進的持股批次，已停止補正。"
        if target_shares <= before_total or target_pre <= pre_before:
            conn.rollback(); cur.close()
            return False, f"資料庫目前總股數 {before_total:,}、除權前批次 {pre_before:,} 股；輸入的券商總股數不符合增加條件，已停止。"
        cost_before = sum(r[1] * r[2] for r in rows)
        eligible_total = sum(r[1] for r in eligible)
        allocated = 0
        cost_after = 0.0
        eligible_ids = {r[0] for r in eligible}
        eligible_index_by_id = {row[0]: i for i, row in enumerate(eligible)}
        for pid, old_shares, old_cost, bought_on, old_note, assumed_pre_exdate in rows:
            # Allocate only pre-ex-date lots; missing-date lots enter only through explicit one-time admin override.
            if pid in eligible_ids:
                eidx = eligible_index_by_id[pid]
                if eidx == len(eligible) - 1:
                    new_shares = target_pre - allocated
                else:
                    new_shares = (target_pre * old_shares) // pre_before
                    allocated += new_shares
                if new_shares <= 0:
                    conn.rollback(); cur.close()
                    return False, "目標股數無法合理分配到全部除權前批次，已停止。"
                new_cost = round(old_shares * old_cost / new_shares, 4)
                detail = f"歷史除權補正 {exday.isoformat()}｜倍率 {rate:.6f}｜{old_shares}股@{old_cost:.4f}→{new_shares}股@{new_cost:.4f}"
                if assumed_pre_exdate:
                    detail += "｜管理員本次例外：缺少買進日期，經人工確認按除權前批次處理"
                merged_note = (str(old_note).strip() + " / " + detail).strip(" /")
                cur.execute("UPDATE positions SET shares=%s, cost=%s, note=%s WHERE id=%s", (new_shares, new_cost, merged_note, pid))
            else:
                new_cost = old_cost
                new_shares = old_shares
            cost_after += new_shares * new_cost
        cur.execute("""INSERT INTO exright_manual_adjustments
                    (user_id, code, ex_date, ratio, shares_before, shares_after,
                     cost_before, cost_after, applied_by, note)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (user_id, code, exday, rate, before_total, target_shares,
                     cost_before, cost_after, str(admin_uid).strip(), str(note or "")[:500]))
        cur.execute("""INSERT INTO position_change_logs
                    (user_id, code, action, shares_delta, trade_price, trade_date, note, source)
                    VALUES (%s,%s,'add',%s,NULL,%s,%s,'exright')""",
                    (user_id, code, target_shares - before_total, exday,
                     f"歷史除權補正（管理員核對券商股數）｜{before_total:,}→{target_shares:,} 股｜倍率 {rate:.6f}"))
        conn.commit(); cur.close()
        clear_leaderboard_cache()
        return True, {"before": before_total, "after": target_shares,
                      "cost_before": cost_before, "cost_after": cost_after}
    except Exception as exc:
        try: conn.rollback()
        except Exception: pass
        print(f"❌ 歷史除權息補正失敗 {code}: {exc}")
        return False, "資料庫更新失敗，本次交易已回復，持股沒有部分套用。"
    finally:
        release_db_connection(conn)


@app.route('/web/admin/exright-correction', methods=['GET', 'POST'])
@web_login_required
def web_admin_exright_correction(uid):
    if not is_admin(uid):
        return make_response('Forbidden', 403)
    users = _admin_exright_users_with_positions()
    valid_users = {u for u, _ in users}
    selected_user = str(request.values.get('target_user') or '').strip()
    if selected_user not in valid_users:
        selected_user = users[0][0] if users else ''
    codes = _admin_exright_position_codes(selected_user)
    valid_codes = {c for c, _, _ in codes}
    selected_code = str(request.values.get('code') or '').strip()
    if selected_code not in valid_codes:
        selected_code = codes[0][0] if codes else ''
    action = str(request.form.get('action') or '').strip() if request.method == 'POST' else ''
    message = str(request.args.get('status') or '').strip()
    preview = None
    values = {
        'ex_date': str(request.values.get('ex_date') or taiwan_today().isoformat()).strip(),
        'ratio': str(request.values.get('ratio') or '').strip(),
        'target_shares': str(request.values.get('target_shares') or '').strip(),
        'note': str(request.values.get('note') or '').strip(),
        'allow_missing_dates': request.values.get('allow_missing_dates') == '1',
    }
    if request.method == 'POST':
        if not valid_web_csrf():
            return make_response('安全驗證已過期，請重新整理頁面再試。', 400)
        if selected_user not in valid_users or selected_code not in valid_codes:
            message = '請先選擇有持股的使用者與股票。'
        elif request.form.get('broker_confirmed') != '1':
            message = '請先勾選已核對券商庫存與官方除權公告。'
        else:
            try:
                exday = date.fromisoformat(values['ex_date'])
                ratio = float(values['ratio'])
                target_shares = int(values['target_shares'])
                if exday > taiwan_today():
                    raise ValueError('除權日期不可是未來日期。')
                if not (1.0 < ratio <= 20.0):
                    raise ValueError('配股後倍率必須大於 1 且不超過 20。')
                if target_shares <= 0:
                    raise ValueError('除權後總股數必須是正整數。')
                if action == 'preview':
                    preview, err = _admin_exright_batch_preview(selected_user, selected_code, target_shares, exday, values['allow_missing_dates'])
                    if err:
                        message = err
                    else:
                        message = '這只是預覽，尚未修改任何持股。請核對預覽後再按「確認套用」。'
                elif action == 'apply':
                    ok, result = _admin_apply_historical_exright(
                        selected_user, selected_code, exday, ratio, target_shares, uid, values['note'], values['allow_missing_dates'])
                    if ok:
                        status_text = f"補正完成：{selected_code} 股數 {result['before']:,} → {result['after']:,}。"
                        return redirect('/web/admin/exright-correction?target_user=' + quote(selected_user, safe='')
                                        + '&code=' + quote(selected_code, safe='') + '&status=' + quote(status_text))
                    message = str(result)
                else:
                    message = '未知操作，請重新整理後再試。'
            except (TypeError, ValueError) as exc:
                message = str(exc) or '日期、倍率或股數格式不正確。'

    def esc(v):
        return html.escape(str(v if v is not None else ''), quote=True)
    user_options = ''.join(
        f'<option value="{esc(u)}"{" selected" if u == selected_user else ""}>{esc(label)}（ID…{esc(u[-5:])}）</option>'
        for u, label in users) or '<option value="">目前沒有持股使用者</option>'
    code_options = ''.join(
        f'<option value="{esc(code)}"{" selected" if code == selected_code else ""}>{esc(code)}｜目前 {shares:,} 股｜{count} 批</option>'
        for code, shares, count in codes) or '<option value="">目前沒有持股</option>'
    batch_rows = []
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        if selected_user and selected_code:
            cur.execute("""SELECT id, shares, cost, bought_on FROM positions
                        WHERE user_id=%s AND code=%s AND COALESCE(shares,0)>0
                        ORDER BY bought_on NULLS LAST, id""", (selected_user, selected_code))
            for r in cur.fetchall():
                batch_rows.append(f'<tr><td>{esc(r[3] or "未記錄")}</td><td>{int(r[1] or 0):,}</td><td>{float(r[2] or 0):,.4f}</td><td>{int(r[1] or 0)*float(r[2] or 0):,.2f}</td></tr>')
        cur.execute("""SELECT a.user_id, a.code, a.ex_date, a.ratio, a.shares_before, a.shares_after, a.applied_at,
                            COALESCE(NULLIF(u.display_name,''), a.user_id)
                    FROM exright_manual_adjustments a LEFT JOIN users u ON u.user_id=a.user_id
                    ORDER BY a.applied_at DESC LIMIT 30""")
        applied_rows = cur.fetchall()
        cur.close()
    except Exception as exc:
        print(f"⚠️ 歷史除權息補正頁面查詢失敗：{exc}")
        applied_rows = []
    finally:
        release_db_connection(conn)
    batch_table = (f'<div class="erc-table-wrap"><table class="erc-table"><thead><tr><th>買進日期</th><th>目前股數</th><th>每股成本</th><th>批次總成本</th></tr></thead><tbody>{"".join(batch_rows)}</tbody></table></div>'
                   if batch_rows else '<p class="erc-muted">此使用者／股票目前沒有有效持股批次。</p>')
    preview_html = ''
    if preview:
        p_rows = ''.join(
            f'<tr><td>{esc("未記錄（本次例外按除權前處理）" if b.get("assumed_pre_exdate") else (b["bought_on"] or "未記錄"))}</td><td>{'除權前調整' if b['eligible'] else '除權日後不變'}</td><td>{b["shares"]:,}</td><td>{b["after_shares"]:,}</td><td>{b["cost"]:,.4f}</td><td>{b["after_cost"]:,.4f}</td></tr>'
            for b in preview['batches'])
        try:
            ratio_expected_shares = int(preview['pre_before'] * float(values['ratio'])) + preview['post_shares']
        except (TypeError, ValueError):
            ratio_expected_shares = preview['before']
        ratio_check_html = (f'<p class="erc-note">倍率試算的整數股數約 {ratio_expected_shares:,} 股；你輸入的券商實際股數為 {preview["after"]:,} 股。若兩者不同，請再次核對官方配股率與券商庫存。</p>')
        preview_html = f'''<section class="erc-panel erc-preview"><h2>🔎 補正預覽（尚未寫入）</h2>
        <div class="erc-stats"><div><small>目前股數</small><b>{preview['before']:,}</b></div><div><small>券商確認股數</small><b>{preview['after']:,}</b></div><div><small>批次數</small><b>{preview['batch_count']}</b></div><div><small>調整前總成本</small><b>{preview['cost_before']:,.2f}</b></div></div>
        {ratio_check_html}
        <div class="erc-table-wrap"><table class="erc-table"><thead><tr><th>買進日期</th><th>處理方式</th><th>原股數</th><th>預計股數</th><th>原每股成本</th><th>調整後每股成本</th></tr></thead><tbody>{p_rows}</tbody></table></div>
        <p class="erc-warn">每個買進批次會保留；只調整除權日前的買進批次，除權日當天及之後買入的批次不變。成本以各批總取得成本不變為目標，實際總股數以券商紀錄為準。若使用本次管理員例外，缺少買進日期的批次會被視為除權前持有，請務必確認該批確實在除權日前買進。除權日後若有賣出紀錄，仍會停止補正。此工具不會自動連接券商帳戶。</p>
        <form method="post" action="/web/admin/exright-correction" onsubmit="return confirm('最後確認：這會立即改寫持股股數與每股成本，並留下歷史除權紀錄。請確定券商實際股數、官方除權日期與配股倍率都已核對。');">
          {csrf_hidden_input()}<input type="hidden" name="action" value="apply"><input type="hidden" name="target_user" value="{esc(selected_user)}"><input type="hidden" name="code" value="{esc(selected_code)}"><input type="hidden" name="ex_date" value="{esc(values['ex_date'])}"><input type="hidden" name="ratio" value="{esc(values['ratio'])}"><input type="hidden" name="target_shares" value="{esc(values['target_shares'])}"><input type="hidden" name="note" value="{esc(values['note'])}"><input type="hidden" name="broker_confirmed" value="1"><input type="hidden" name="allow_missing_dates" value="{'1' if values['allow_missing_dates'] else '0'}"><button class="erc-primary" type="submit">✅ 確認套用這次歷史補正</button>
        </form></section>'''
    msg_html = f'<div class="erc-flash">{esc(message)}</div>' if message else ''
    applied_html = ''.join(
        f'<tr><td>{esc(r[2])}</td><td>{esc(r[1])}</td><td>{esc(r[7])}</td><td>{int(r[4]):,} → {int(r[5]):,}</td><td>{esc(r[6])}</td></tr>'
        for r in applied_rows) or '<tr><td colspan="5">尚無補正紀錄。</td></tr>'
    body = f'''<style>
.erc-wrap{{max-width:900px;margin:auto;color:#17324a}}.erc-panel{{background:#fff;border:1px solid #dce6ef;border-radius:18px;padding:16px;margin:12px 0;box-sizing:border-box}}.erc-panel h2{{font-size:17px;margin:0 0 12px}}.erc-note{{font-size:13px;line-height:1.8;color:#5d7488}}.erc-form-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}}.erc-field label{{display:block;font-size:12px;font-weight:800;color:#566e82;margin-bottom:6px}}.erc-field select,.erc-field input{{width:100%;box-sizing:border-box;padding:12px;border:1px solid #cbd9e5;border-radius:11px;background:#fff;font-size:15px;color:#17324a}}.erc-table-wrap{{overflow-x:auto}}.erc-table{{width:100%;border-collapse:collapse;font-size:13px;white-space:nowrap}}.erc-table th,.erc-table td{{padding:10px 9px;border-bottom:1px solid #edf1f5;text-align:left}}.erc-table th{{color:#637b8f;font-size:11px}}.erc-muted{{color:#6c8193;font-size:13px}}.erc-warn{{font-size:12px;line-height:1.8;background:#fff8e7;color:#845c13;border-radius:10px;padding:11px}}.erc-primary{{width:100%;border:0;border-radius:12px;padding:14px;background:#24648b;color:#fff;font-weight:800;font-size:15px;margin-top:10px}}.erc-secondary{{border:0;border-radius:12px;padding:13px 16px;background:#e5f0f8;color:#1f5275;font-weight:800;width:100%;margin-top:14px}}.erc-flash{{margin:12px 0;padding:12px 14px;border-radius:12px;background:#eef6fc;color:#1c587d;line-height:1.6}}.erc-preview{{border-color:#87b5d7}}.erc-stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:10px 0 14px}}.erc-stats div{{background:#f3f7fa;border-radius:11px;padding:10px}}.erc-stats small{{display:block;color:#667f93;font-size:11px}}.erc-stats b{{display:block;font-size:16px;margin-top:5px;overflow-wrap:anywhere}}.erc-check{{display:flex;gap:9px;align-items:flex-start;font-size:13px;line-height:1.6;margin-top:14px;color:#425d72}}.erc-check input{{margin-top:4px}}.erc-toplinks{{margin:12px 0;font-size:13px}}@media(max-width:600px){{.erc-form-grid{{grid-template-columns:1fr}}.erc-stats{{grid-template-columns:repeat(2,1fr)}}.erc-panel{{padding:13px}}}}
</style><div class="erc-wrap"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>🧾 歷史除權息補正</h1><p>針對已完成除權、但系統股數仍未更新的資料進行人工核對。補正前先預覽，確認後才會修改。</p></div>
{msg_html}<section class="erc-panel"><h2>① 選擇帳號與股票</h2><form method="get" action="/web/admin/exright-correction"><div class="erc-form-grid"><div class="erc-field"><label>使用者</label><select name="target_user" onchange="this.form.submit()">{user_options}</select></div><div class="erc-field"><label>股票</label><select name="code" onchange="this.form.submit()">{code_options}</select></div></div><noscript><button class="erc-secondary">載入選擇</button></noscript></form><p class="erc-note">目前只列出資料庫中有持股的帳號與股票。此頁是經管理員核對後的歷史補正工具，不會自動掃描／猜測官方事件；只調整除權日前買進批次。若除權後有賣出紀錄，會停止操作避免改錯帳。</p></section>
<section class="erc-panel"><h2>② 目前買進批次</h2>{batch_table}</section>
<section class="erc-panel"><h2>③ 輸入已核對的歷史事件</h2><form method="post" action="/web/admin/exright-correction">{csrf_hidden_input()}<input type="hidden" name="action" value="preview"><input type="hidden" name="target_user" value="{esc(selected_user)}"><input type="hidden" name="code" value="{esc(selected_code)}"><div class="erc-form-grid"><div class="erc-field"><label>除權日期（依官方公告）</label><input name="ex_date" type="date" value="{esc(values['ex_date'])}" required></div><div class="erc-field"><label>配股後倍率（例：1 股變 2.984 股）</label><input name="ratio" type="number" step="0.000001" min="1.000001" max="20" placeholder="例如 2.984226" value="{esc(values['ratio'])}" required></div><div class="erc-field"><label>券商核對後的目前持有總股數</label><input name="target_shares" type="number" step="1" min="1" placeholder="輸入券商目前實際總股數" value="{esc(values['target_shares'])}" required></div><div class="erc-field"><label>備註（選填）</label><input name="note" maxlength="500" placeholder="例如：已對照券商庫存" value="{esc(values['note'])}"></div></div><label class="erc-check"><input type="checkbox" name="broker_confirmed" value="1" required><span>我已核對官方除權公告及券商實際持股股數；以上倍率與日期不是由股價變化推測。</span></label><label class="erc-check"><input type="checkbox" name="allow_missing_dates" value="1" {'checked' if values['allow_missing_dates'] else ''}><span><b>本次管理員例外：</b>若有批次缺少買進日期，我已另外核對並確認該批在除權日前持有，允許這次暫按除權前批次計算。只適用本次，不會修改買進日期，也不會改變全站規則。</span></label><button class="erc-secondary" type="submit">🔎 先試算，不修改資料</button></form></section>
{preview_html}<section class="erc-panel"><h2>最近 30 筆補正紀錄</h2><div class="erc-table-wrap"><table class="erc-table"><thead><tr><th>除權日期</th><th>股票</th><th>使用者</th><th>股數變化</th><th>補正時間</th></tr></thead><tbody>{applied_html}</tbody></table></div></section><p class="erc-toplinks"><a href="/web/admin">← 返回管理員後台</a></p></div>'''
    return render_page('歷史除權息補正', body, 'more')


@app.route('/web/admin/users', methods=['GET', 'POST'])
@web_login_required
def web_admin_users(uid):
    # 僅管理 LINE 通知與靜音設定，不讀取個別持股內容。
    if not is_admin(uid):
        return make_response('Forbidden', 403)

    users = _admin_user_rows(status='all', limit=500, offset=0)
    valid_ids = {str(r[0]).strip() for r in users}
    msg = str(request.args.get('status') or '').strip()
    target = str(request.values.get('target') or '').strip()
    if target not in valid_ids:
        target = str(users[0][0]).strip() if users else ''

    if request.method == 'POST':
        if not valid_web_csrf():
            return make_response('安全驗證已過期，請重新整理頁面再試。', 400)
        submitted_target = str(request.form.get('target') or '').strip()
        if submitted_target not in valid_ids:
            return make_response('找不到這位使用者，請重新選擇。', 400)
        try:
            daily_limit = int(request.form.get('anomaly_daily_limit', '5'))
            cooldown = int(request.form.get('anomaly_cooldown_minutes', '60'))
            quiet_start = int(request.form.get('quiet_start', '23'))
            quiet_end = int(request.form.get('quiet_end', '7'))
        except (TypeError, ValueError):
            return make_response('設定格式不正確，請檢查數字欄位。', 400)

        ok = set_push_flags(
            submitted_target,
            notify=request.form.get('notify') == '1',
            requested=request.form.get('requested') == '1',
            anomaly_notify=request.form.get('anomaly_notify') == '1',
            anomaly_daily_limit=daily_limit,
            anomaly_cooldown_minutes=cooldown,
            anomaly_s_bypass_limit=request.form.get('anomaly_s_bypass_limit') == '1',
            quiet_hours_enabled=request.form.get('quiet_hours_enabled') == '1',
            quiet_start=quiet_start,
            quiet_end=quiet_end,
        )
        message = '設定已儲存。' if ok else '儲存失敗：資料庫沒有更新這筆使用者設定。'
        if ok: _admin_console.audit(uid,'user.settings',submitted_target,{'notify':request.form.get('notify')=='1','anomaly':request.form.get('anomaly_notify')=='1'})
        return redirect('/web/admin/users?target=' + quote(submitted_target, safe='') + '&status=' + quote(message, safe=''))

    chosen = next((r for r in users if str(r[0]).strip() == target), None)
    def esc(value):
        return html.escape(str(value if value is not None else ''), quote=True)
    def option_list(name, current, options):
        return ''.join(
            f'<option value="{esc(value)}"{" selected" if str(current) == str(value) else ""}>{esc(label)}</option>'
            for value, label in options
        )
    def bool_select(current, yes_label='開啟', no_label='關閉'):
        return option_list('', '1' if bool(current) else '0', [('1', yes_label), ('0', no_label)])

    user_options = ''.join(
        f'<option value="{esc(r[0])}"{" selected" if str(r[0]).strip() == target else ""}>{esc(r[1])}（ID…{esc(str(r[0])[-5:])}）</option>'
        for r in users
    ) or '<option value="">尚無使用者資料</option>'

    installs = _admin_app_installs()
    def install_text(user_id):
        row = (installs or {}).get(str(user_id))
        if not row:
            return '尚未加入'
        platform, installed_at, opened_at = row
        when = f'最近打開 {_admin_format_time(opened_at)}' if opened_at else f'{_admin_format_time(installed_at)} 安裝，還沒打開過'
        return f'{app_installs.PLATFORMS.get(platform, platform)}・{when}'
    if installs is None:
        install_html = '<section class="user-settings-panel"><b>加入主畫面</b><p class="user-settings-note">暫時讀不到資料，請稍後重新整理。</p></section>'
    else:
        done_rows = [r for r in users if str(r[0]) in installs]
        todo_rows = [r for r in users if str(r[0]) not in installs]
        install_html = (
            f'<section class="user-settings-panel"><b>加入主畫面：{len(done_rows)}／{len(users)} 人</b>'
            '<p class="user-settings-note">從主畫面圖示打開過才算；只看過教學不算。這個功能上線前就加好的人，下次從圖示打開時會補上。</p>'
            '<details><summary>看每個人的狀態</summary>'
            + ''.join(f'<div class="user-install-row"><span>{esc(r[1])}</span><small>{esc(install_text(r[0]))}</small></div>'
                      for r in done_rows + todo_rows)
            + '</details></section>')

    status_html = f'<div class="user-settings-flash">{esc(msg)}</div>' if msg else ''
    selected_html = '<div class="user-settings-panel">目前沒有可以管理的使用者。</div>'
    if chosen:
        user_id, display_name, last_seen, last_feature, notify, requested, anomaly_notify, limit, cooldown, bypass, quiet, quiet_start, quiet_end, activity_count = chosen
        last_seen_text = _admin_format_time(last_seen) if last_seen else '尚無紀錄'
        last_feature_text = _activity_feature_label(last_feature) if last_feature else '—'
        selected_html = f'''<section class="user-settings-panel">
  <div class="user-settings-kicker">使用者設定</div>
  <h2>{esc(display_name)}</h2>
  <div class="user-settings-meta">最近使用：{esc(last_seen_text)}　·　最近功能：{esc(last_feature_text)}　·　操作次數：{int(activity_count or 0)}</div>
  <form method="post" action="/web/admin/users" class="user-settings-form">
    {csrf_hidden_input()}
    <input type="hidden" name="target" value="{esc(user_id)}">
    <div class="user-setting-row"><div><b>盤前推播</b><small>每日盤前摘要是否推送給這位使用者</small></div><select name="notify">{bool_select(notify)}</select></div>
    <div class="user-setting-row"><div><b>推播申請狀態</b><small>標記是否已提出推播申請</small></div><select name="requested">{bool_select(requested, '已申請', '未申請')}</select></div>
    <div class="user-setting-row"><div><b>異常提醒</b><small>是否接收個股或市場異常通知</small></div><select name="anomaly_notify">{bool_select(anomaly_notify)}</select></div>
    <div class="user-setting-row"><div><b>每日異常提醒上限</b><small>0 代表不發送；其餘最多 50 則</small></div><select name="anomaly_daily_limit">{option_list('anomaly_daily_limit', limit, [(0,'0 則'),(1,'1 則'),(3,'3 則'),(5,'5 則'),(8,'8 則'),(10,'10 則'),(15,'15 則'),(20,'20 則'),(30,'30 則'),(50,'50 則')])}</select></div>
    <div class="user-setting-row"><div><b>異常提醒冷卻</b><small>同類提醒再次發送前至少間隔</small></div><select name="anomaly_cooldown_minutes">{option_list('anomaly_cooldown_minutes', cooldown, [(0,'0 分鐘'),(15,'15 分鐘'),(30,'30 分鐘'),(60,'1 小時'),(120,'2 小時'),(240,'4 小時'),(480,'8 小時'),(1440,'24 小時')])}</select></div>
    <div class="user-setting-row"><div><b>S 級訊號不受額度限制</b><small>重要突破訊號是否略過每日額度限制</small></div><select name="anomaly_s_bypass_limit">{bool_select(bypass)}</select></div>
    <div class="user-setting-row"><div><b>靜音時段</b><small>啟用後，安靜時間內不發送一般推播</small></div><select name="quiet_hours_enabled">{bool_select(quiet)}</select></div>
    <div class="user-setting-row"><div><b>靜音開始時間</b><small>以台灣時間計算</small></div><select name="quiet_start">{option_list('quiet_start', quiet_start, [(h, f'{h:02d}:00') for h in range(24)])}</select></div>
    <div class="user-setting-row"><div><b>靜音結束時間</b><small>到達此時間後恢復通知</small></div><select name="quiet_end">{option_list('quiet_end', quiet_end, [(h, f'{h:02d}:00') for h in range(24)])}</select></div>
    <button type="submit" class="user-settings-save">儲存這位使用者的設定</button>
  </form>
</section>'''

    body = f'''<style>
.user-settings-wrap{{max-width:800px;margin:0 auto;color:var(--ink,#29372f)}}
.user-settings-panel{{margin:12px 0;padding:17px;border:1px solid var(--rule,#ded8cd);border-radius:12px;background:var(--paper,#fffefa)}}
.user-settings-kicker{{font-size:10px;letter-spacing:.1em;font-weight:800;color:#916b54;margin-bottom:7px}}
.user-settings-panel h2{{margin:0 0 5px;font-size:19px}}
.user-settings-meta{{font-size:12px;line-height:1.7;color:var(--ink-soft,#667067);padding-bottom:12px;border-bottom:1px solid var(--rule,#e6e0d6)}}
.user-settings-flash{{margin:12px 0;padding:11px 13px;border:1px solid #d9ded1;border-radius:8px;background:#f1f4ec;color:#3e5943;font-size:13px}}
.user-settings-form{{margin-top:4px}}
.user-setting-row{{display:grid;grid-template-columns:minmax(0,1fr) minmax(130px,190px);gap:12px;align-items:center;padding:13px 0;border-bottom:1px solid #ece7df}}
.user-setting-row:last-of-type{{border-bottom:0}}
.user-setting-row b{{display:block;font-size:13px;font-weight:800}}
.user-setting-row small{{display:block;margin-top:4px;font-size:11.5px;line-height:1.6;color:var(--ink-soft,#667067)}}
.user-setting-row select,.user-settings-filter select{{width:100%;box-sizing:border-box;padding:10px 11px;border:1px solid #d6d2c8;border-radius:8px;background:#fffefa;color:var(--ink,#29372f);font-size:14px}}
.user-settings-panel summary{{padding:8px 0;font-size:13px;font-weight:700;cursor:pointer}}
.user-install-row{{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-top:1px solid var(--rule,#e6e0d6);font-size:13px}}
.user-install-row span{{min-width:0;overflow-wrap:anywhere}}
.user-install-row small{{flex:none;max-width:58%;text-align:right;font-size:12px;color:var(--ink-soft,#667067)}}
.user-settings-filter{{display:flex;gap:10px;align-items:end}}
.user-settings-filter label{{flex:1;font-size:12px;font-weight:750;color:var(--ink-soft,#667067)}}
.user-settings-filter button,.user-settings-save{{border:0;border-radius:8px;padding:11px 15px;background:#315E9B;color:#fff;font-weight:800;font-size:13px}}
.user-settings-save{{width:100%;margin-top:16px;padding:13px}}
.user-settings-note{{font-size:12px;line-height:1.8;color:var(--ink-soft,#667067);margin:10px 0}}
@media(max-width:520px){{.user-settings-panel{{padding:14px}}.user-settings-filter{{align-items:stretch;flex-direction:column}}.user-settings-filter button{{width:100%}}.user-setting-row{{grid-template-columns:minmax(0,1fr) 130px;gap:8px}}.user-setting-row select{{font-size:13px;padding:9px 6px}}}}
</style>
<div class="user-settings-wrap">
  <div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>使用者設定管理</h1><p>調整每位使用者的 LINE 推播與靜音設定。基於個人資料隱私，這裡不顯示任何人的持股明細。</p></div>
  {status_html}
  {install_html}
  <section class="user-settings-panel"><form class="user-settings-filter" method="get" action="/web/admin/users"><label>選擇使用者<select name="target">{user_options}</select></label><button type="submit">載入設定</button></form><p class="user-settings-note">名單依最近使用時間排列；同名使用者以 ID 尾碼區分。修改後只會影響選取的這個帳號。</p></section>
  {selected_html}
  <p class="user-settings-note"><a href="/web/admin">← 返回管理員後台</a></p>
</div>'''
    return render_page('使用者管理', body, 'more')


@app.route('/web/admin/notifications')
@web_login_required
def web_admin_notifications(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    report=build_usage_stats_report()
    return render_page('LINE 通知管理','<div class="more-hero"><h1>📢 LINE 推播中心</h1><p>集中查看使用狀況與推播相關設定。</p></div><pre style="white-space:pre-wrap">'+html.escape(str(report))+'</pre>','more')


_FUGLE_STATUS_TEXT = {
    "ready": "正常", "partial": "有幾檔沒抓到", "outside_session": "非盤中，沒有抓",
    "rate_limited": "富果限流，稍後自動重試", "credential_or_permission_error": "金鑰或權限有問題",
    "storage_unavailable": "資料庫暫時讀不到", "waiting": "還沒抓過",
}


def _admin_fugle_card():
    """富果背景行情的狀態與換金鑰說明只放在後台，一般頁面不顯示。"""
    from fugle_quotes import _fugle_background_service
    if not _fugle_background_service:
        return '<div class="more-group"><div class="more-note">富果背景行情：沒有啟用。</div></div>'
    try:
        snap = _fugle_background_service.status()
    except Exception:
        snap = {"status": "storage_unavailable"}
    status = str(snap.get("status") or "waiting")
    checked = str(snap.get("checked_at") or "尚未抓過").replace("T", " ")[:19]
    return ('<div class="more-group"><div class="more-note">富果背景行情</div>'
            f'<div class="more-item"><span><b>{html.escape(_FUGLE_STATUS_TEXT.get(status, status))}</b>'
            f'<small>最近抓取 {html.escape(checked)}・有資料 {len(snap.get("quotes") or {})} 檔</small>'
            '<small>要換金鑰：到 Render 後台更新 FUGLE_BACKGROUND_API_KEY，再重新部署。</small></span></div></div>')


@app.route('/web/admin/system')
@web_login_required
def web_admin_system(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    d=_admin_dashboard_data(); report=_admin_system_data_status_report(); recent=_admin_recent_activity(12); health=_system_health_summary()
    rows=''.join(f'<div class="more-item"><span><b>{html.escape(str(r[1]))}</b><small>{html.escape(str(r[0]))} · {html.escape(str(r[2]))} · {html.escape(str(r[3]))}</small></span></div>' for r in recent) or '<div class="more-note">近期沒有操作紀錄。</div>'
    body=f'<div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>📊 資料更新中心</h1><p>快速看資料有沒有更新；單一項目失敗不代表整個資料系統壞掉。</p></div><div class="more-group"><div class="more-note">使用者 {d["users"]} · 今日活躍 {d["active_today"]} · 持股筆數 {d["positions"]} · 正式賣出 {d["trades"]}</div><div class="more-note">🧠 Worker RSS {_fmt_mb_bytes(health["rss"])} / {RENDER_MEMORY_LIMIT_MB:.0f} MB（{health["rss_pct"]:.1f}%） · 24H 峰值 {_fmt_mb_bytes(health["peak_24h"])} · <a href="/web/admin/data-cleanup">資料清理／健康監控</a></div><pre style="white-space:pre-wrap">{html.escape(str(report))}</pre></div><div class="more-group"><div class="more-group-title">最近系統操作</div>{rows}</div>'
    return render_page('資料更新中心',body+_admin_fugle_card(),'more')

# =========================
# =========================
# 國際經濟行事曆＋LINE 大行事曆
# =========================
# 美國數據和聯準會日程（日期是台灣看到的那天）；每年 12 月補下一年，來源 BLS、BEA、Federal Reserve。
_INTERNATIONAL_EVENTS = [
    *[dict(date=d, title='美國 非農就業／失業率', category='🇺🇸 非農', source='BLS') for d in ['2026-01-09','2026-02-11','2026-03-06','2026-04-03','2026-05-08','2026-06-05','2026-07-02','2026-08-07','2026-09-04','2026-10-02','2026-11-06','2026-12-04']],
    *[dict(date=d, title='美國 CPI 消費者物價指數', category='🇺🇸 CPI', source='BLS') for d in ['2026-01-13','2026-02-13','2026-03-11','2026-04-10','2026-05-12','2026-06-10','2026-07-14','2026-08-12','2026-09-11','2026-10-14','2026-11-10','2026-12-10']],
    *[dict(date=d, title='美國 PPI 生產者物價指數', category='🇺🇸 PPI', source='BLS') for d in ['2026-02-27','2026-03-18','2026-04-14','2026-05-13','2026-06-11','2026-07-15','2026-08-13','2026-09-10','2026-10-15','2026-11-13']],
    *[dict(date=d, title=t, category='🇺🇸 BEA', source='BEA') for d,t in [
        ('2026-01-22','美國 GDP 更新估計＋個人所得與支出'),('2026-02-20','美國 GDP 初值＋個人所得與支出'),
        ('2026-03-13','美國 GDP 第二估＋個人所得與支出'),('2026-04-09','美國 GDP 第三估＋個人所得與支出'),
        ('2026-04-30','美國 GDP 第一季初值＋個人所得與支出'),('2026-05-28','美國 GDP 第一季第二估＋個人所得與支出'),
        ('2026-06-25','美國 GDP 第一季第三估＋個人所得與支出'),('2026-07-30','美國 GDP 第二季初值＋個人所得與支出'),
        ('2026-08-26','美國 GDP 第二季第二估＋個人所得與支出'),('2026-09-30','美國 GDP 第二季第三估＋個人所得與支出'),
        ('2026-10-29','美國 GDP 第三季初值＋個人所得與支出'),('2026-11-25','美國 GDP 第三季第二估＋個人所得與支出'),
        ('2026-12-23','美國 GDP 第三季第三估＋個人所得與支出')]],
    *[dict(date=d, title='FOMC 利率決策／會議', category='🏦 FOMC', source='Federal Reserve') for d in ['2026-01-29','2026-03-19','2026-04-30','2026-06-18','2026-07-30','2026-09-17','2026-10-29','2026-12-10']],
    *[dict(date=d, title='美國 非農就業／失業率', category='🇺🇸 非農', source='BLS') for d in ['2027-01-08','2027-02-05','2027-03-05','2027-04-02','2027-05-07','2027-06-04','2027-07-02','2027-08-06','2027-09-03','2027-10-08','2027-11-05','2027-12-03']],
    *[dict(date=d, title='美國 CPI 消費者物價指數', category='🇺🇸 CPI', source='BLS') for d in ['2027-01-13','2027-02-11','2027-03-10','2027-04-13','2027-05-12','2027-06-10','2027-07-14','2027-08-11','2027-09-14','2027-10-14','2027-11-10','2027-12-10']],
    *[dict(date=d, title='美國 PPI 生產者物價指數', category='🇺🇸 PPI', source='BLS') for d in ['2027-01-14','2027-02-12','2027-03-12','2027-04-14','2027-05-13','2027-06-11','2027-07-15','2027-08-10','2027-09-10','2027-10-15','2027-11-12','2027-12-15']],
    *[dict(date=d, title=f'美國 GDP {t}＋個人所得與支出', category='🇺🇸 BEA', source='BEA') for d,t in [
        ('2027-01-28','第四季初值'),('2027-02-25','第四季第二估'),('2027-03-31','第四季第三估'),('2027-04-29','第一季初值'),
        ('2027-05-27','第一季第二估'),('2027-06-25','第一季第三估'),('2027-07-29','第二季初值'),('2027-08-25','第二季第二估'),
        ('2027-09-30','第二季第三估'),('2027-10-28','第三季初值'),('2027-11-24','第三季第二估'),('2027-12-22','第三季第三估')]],
    # 2027 年 10 月的會議只談長期策略，不宣布利率，所以不列。
    *[dict(date=d, title='FOMC 利率決策／會議', category='🏦 FOMC', source='Federal Reserve') for d in ['2027-01-28','2027-03-18','2027-04-29','2027-06-10','2027-07-29','2027-09-16','2027-11-18']],
]


def _us_release_tw_time(iso_date, et_time='08:30'):
    try:
        d=date.fromisoformat(str(iso_date)); h,m=[int(x) for x in str(et_time).split(':')[:2]]
        # 美國夏令時間：三月第二個星期日到十一月第一個星期日。
        first=lambda month: date(d.year,month,1)+timedelta(days=(6-date(d.year,month,1).weekday())%7)
        offset=12 if first(3)+timedelta(days=7) <= d < first(11) else 13
        return f'{(h+offset)%24:02d}:{m:02d}'
    except Exception:
        return str(et_time)


def _international_calendar_events(year, month):
    out=[]
    for e in _INTERNATIONAL_EVENTS:
        d=date.fromisoformat(e['date'])
        if d.year==int(year) and d.month==int(month):
            item=dict(e); item['display_date']=d.strftime('%m/%d')
            item['display_time']=_us_release_tw_time(e['date'], '14:00' if e['source']=='Federal Reserve' else '08:30')
            out.append(item)
    return sorted(out,key=lambda x:(x['date'],x['display_time'],x['title']))


@app.route('/web/install')
@web_login_required
def web_install(uid):
    import install_guide
    body = install_guide.render()
    return render_page('加入主畫面教學',body,'more')


@app.route('/web/admin/international-calendar')
def web_admin_international_calendar():
    uid=current_web_user()
    if not uid or not is_admin(uid): return make_response('Forbidden',403)
    today=taiwan_today(); year=today.year; month=max(1,min(12,int(request.args.get('month',today.month) or today.month))); intl=_international_calendar_events(year,month)
    rows=''.join(f'<div class="ical-event" style="{'opacity:.58;' if date.fromisoformat(e['date']) < today else ''}"><b>{'✓ 已公布 · ' if date.fromisoformat(e['date']) < today else '待公布 · '}{html.escape(e["display_date"])} {html.escape(e["display_time"])}</b><span>{html.escape(e["title"])}</span><small>{html.escape(e["source"])}</small></div>' for e in intl)
    months=''.join(f'<a class="ical-month {"active" if m==month else ""}" href="/web/admin/international-calendar?month={m}">{m}月</a>' for m in range(1,13))
    empty='<div class="more-note">本月沒有已納入的重要事件。</div>'
    body=('<style>.ical-wrap{max-width:980px;margin:auto}.ical-panel{background:#fff;border:1px solid #e4e8ee;border-radius:18px;padding:16px;margin:12px 0}.ical-months{display:grid;grid-template-columns:repeat(6,1fr);gap:8px}.ical-month{display:block;text-align:center;padding:9px;border:1px solid #e4e8ee;border-radius:10px;text-decoration:none;color:#344054;background:#fafbfc}.ical-month.active{background:#172033;color:#fff;border-color:#172033}.ical-event{display:grid;grid-template-columns:110px 1fr 110px;gap:12px;align-items:center;padding:12px 0;border-bottom:1px solid #edf0f4}.ical-event:last-child{border-bottom:0}.ical-event b{font-family:ui-monospace,monospace}.ical-event small{color:#667085}.ical-source{color:#667085;line-height:1.6}@media(max-width:650px){.ical-months{grid-template-columns:repeat(4,1fr)}.ical-event{grid-template-columns:80px 1fr;gap:6px}.ical-event small{grid-column:2}}</style>'
           +f'<div class="ical-wrap"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>🌎 國際行事曆</h1><p>重要美國總經與 FOMC，時間換算為台灣時間。</p></div><div class="ical-panel"><h3>選擇月份</h3><div class="ical-months">{months}</div></div><div class="ical-panel"><h2>{year} 年 {month} 月</h2><p class="ical-source">來源：BLS、BEA、Federal Reserve。官方排程可能更新。</p>{rows or empty}</div><div class="ical-panel"><a href="/web/admin/market-calendar">← 查看台股行事曆</a></div></div>')
    return render_page('國際行事曆',body,'more')


def _twse_calendar_month_html(year, month):
    weeks = calendar.monthcalendar(year, month); names=['一','二','三','四','五','六','日']; cells=[]
    for week in weeks:
        for num in week:
            if not num: cells.append('<div class="mcal-cell empty"></div>'); continue
            d=date(year,month,num); info=_twse_calendar_day_info(d); cls=info['kind']+(' today' if d==taiwan_today() else ''); badge='開' if info['open'] else ('休' if info['kind']=='holiday' else '末')
            cells.append(f'<div class="mcal-cell {cls}" title="{html.escape(info["note"])}"><b>{num}</b><span>{badge}</span></div>')
    head=''.join(f'<div class="mcal-head">{x}</div>' for x in names)
    return f'<div class="mcal-grid mcal-week">{head}</div><div class="mcal-grid">{"".join(cells)}</div>'


@app.route('/web/admin/market-calendar')
def web_admin_market_calendar():
    uid=current_web_user()
    if not uid or not is_admin(uid): return make_response('Forbidden',403)
    year=int(request.args.get('year',taiwan_today().year) or taiwan_today().year); year=year if year in _TWSE_MARKET_CALENDAR else max(_TWSE_MARKET_CALENDAR)
    today=taiwan_today(); info=_twse_calendar_day_info(today); status='🟢 今日開市' if info['open'] else '🔴 今日休市'
    events=''.join(f'<div class="mcal-event"><b>{html.escape(k)}</b><span>🔴 {html.escape(v)}</span></div>' for k,v in sorted(_TWSE_MARKET_CALENDAR[year].items()))
    months=''.join(f'<section class="mcal-month"><h3>{m} 月</h3>{_twse_calendar_month_html(year,m)}</section>' for m in range(1,13))
    body=f'''<style>.mcal-wrap{{max-width:980px;margin:auto}}.mcal-note,.mcal-status,.mcal-month,.mcal-events{{background:#fff;border:1px solid #e4e8ee;border-radius:18px;padding:16px;margin:12px 0}}.mcal-note{{background:#f7f8fa;color:#475467;line-height:1.6}}.mcal-status b{{font-size:20px}}.mcal-grid{{display:grid;grid-template-columns:repeat(7,1fr);gap:5px}}.mcal-head{{font-size:12px;text-align:center;color:#667085;font-weight:700;padding:5px}}.mcal-cell{{min-height:54px;border-radius:10px;background:#f6fbf7;padding:7px;box-sizing:border-box;display:flex;justify-content:space-between;border:1px solid #e5eee7}}.mcal-cell.holiday{{background:#fff5f3;border-color:#f5d2cc}}.mcal-cell.weekend{{background:#fff0f0;color:#c62828;border-color:#f2c8c8}}.mcal-cell.empty{{background:transparent;border:0}}.mcal-cell.today{{outline:3px solid #111;outline-offset:-2px}}.mcal-cell span{{font-size:10px;font-weight:800;color:#667085}}.mcal-cell.open span{{color:#16803c}}.mcal-cell.holiday span{{color:#b42318}}.mcal-event{{display:flex;gap:18px;padding:9px 0;border-bottom:1px solid #edf0f4}}.mcal-event:last-child{{border-bottom:0}}@media(max-width:650px){{.mcal-cell{{min-height:45px;padding:5px;font-size:13px}}.mcal-event{{display:block}}.mcal-event span{{display:block;margin-top:3px}}}}</style><div class="mcal-wrap"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>📅 台股交易日曆</h1><p>依臺灣證券交易所（TWSE）公告的市場開休市日期整理，方便檢查 Bot 的交易日判斷。</p></div><div class="mcal-status"><b>{status}</b><p>{today.isoformat()}｜{html.escape(info['note'])}</p></div><div class="mcal-note">🟢 開＝正常交易日　🔴 休＝市場休市／假日　（週末也以紅色顯示）。<br>目前資料以 TWSE {year} 年市場開休市公告為基準。</div>{months}<div class="mcal-events"><h3>{year} 休市／特殊日期</h3>{events}</div><div class="mcal-note">官方來源：<a href="https://www.twse.com.tw/holidaySchedule/holidaySchedule?response=html" target="_blank" rel="noopener">TWSE 市場開休市日期</a></div></div>'''
    return render_page('台股交易日曆',body,'more')


@app.route('/web/admin/features', methods=['GET','POST'])
@web_login_required
def web_admin_features(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    if request.method=='POST':
        if not valid_web_csrf(): return make_response('CSRF validation failed',400)
        key=str(request.form.get('feature_key') or '').strip(); enabled=str(request.form.get('enabled') or '0')=='1'
        if _set_admin_feature_flag(key,enabled,uid):
            _admin_console.audit(uid,'feature.toggle',key,{'enabled':enabled})
            return redirect('/web/admin/features')
        return make_response('更新失敗',400)
    flags=_admin_feature_flags(); rows=[]
    for key,info in flags.items():
        on=bool(info.get('enabled'))
        bg='#eaf7ef' if on else '#fcebea'; fg='#16794c' if on else '#b42318'; label='🟢 開啟' if on else '🔴 關閉'
        extra=' · 與選股工作台共用頁面' if key == 'backtest_lab' else ''
        rows.append(f'<div class="flag-row"><div><b>{html.escape(info["label"])}</b><small>{"目前開啟" if on else "目前關閉"}{extra} · 變更：{html.escape(str(info.get("updated_at") or "尚未變更"))}</small></div><form method="post">{csrf_hidden_input()}<input type="hidden" name="feature_key" value="{html.escape(key)}"><input type="hidden" name="enabled" value="{0 if on else 1}"><button class="flag-btn" style="background:{bg};color:{fg}">{label}</button></form></div>')
    body='<style>.flag-row{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:14px 0;border-bottom:1px solid #edf0f4}.flag-row:last-child{border-bottom:0}.flag-row small{display:block;color:#667085;margin-top:4px;line-height:1.45}.flag-btn{border:0;border-radius:999px;padding:8px 13px;font-weight:700;white-space:nowrap}.more-group{background:#fff;border:1px solid #e4e8ee;border-radius:18px;padding:16px;margin:12px 0}</style><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>🔧 功能開關</h1><p>這裡的開關會實際影響對應功能。關閉後一般使用者無法進入該功能；資料不會被刪除。</p></div><div class="more-group">'+''.join(rows)+'</div>'
    return render_page('功能開關',body,'more')


@app.route("/web/maintenance")
def web_maintenance():
    state=_maintenance_state()
    if not state.get("active"):
        uid=current_web_user()
        if uid: return redirect("/web/portfolio")
        return render_page("維護模式",'<div class="more-hero"><h1>系統已恢復</h1><p>網站目前可以正常使用。</p></div>')
    reason=safe_html_text(state.get("reason") or "系統例行維護"); end=safe_html_text(state.get("estimated_end") or ""); end_js=json.dumps(state.get("estimated_end") or "",ensure_ascii=False)
    body=f'''<style>.maint-wrap{{max-width:620px;margin:10vh auto;padding:28px 20px;text-align:center}}.maint-card{{background:#fff;border:1px solid #e6e8eb;border-radius:24px;padding:28px;box-shadow:0 12px 35px rgba(0,0,0,.06)}}.maint-icon{{font-size:52px}}.maint-time{{font-size:30px;font-weight:800;margin:18px 0 6px}}.maint-sub{{font-size:13px;color:#8a919b}}.maint-btn{{display:inline-block;margin-top:20px;padding:12px 20px;border-radius:12px;background:#111;color:#fff;text-decoration:none}}</style><div class="maint-wrap"><div class="maint-card"><div class="maint-icon">🛠️</div><h1>網站維護中</h1><p>{reason}</p><div class="maint-time" id="maint-countdown">維護中</div><div class="maint-sub">{('預計結束：'+end) if end else '目前尚未設定預計結束時間'}</div><a class="maint-btn" href="/web/maintenance">重新整理</a></div></div><script>(function(){{var end={end_js};function tick(){{if(!end)return;var ms=new Date(end).getTime()-Date.now();if(ms<=0){{location.reload();return;}}var x=Math.floor(ms/1000),h=Math.floor(x/3600),m=Math.floor(x%3600/60),s=x%60;document.getElementById('maint-countdown').textContent='預計剩餘 '+String(h).padStart(2,'0')+':'+String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');}}tick();setInterval(tick,1000);setTimeout(function(){{location.reload()}},60000);}})();</script>'''
    return render_page("網站維護中",body,"more")


@app.route("/web/admin/maintenance",methods=["GET","POST"])
def web_admin_maintenance(uid=None):
    uid=current_web_user()
    if not uid or not is_admin(uid): return make_response("Forbidden",403)
    if request.method=="POST":
        if not valid_web_csrf(): return make_response("CSRF validation failed",403)
        action=request.form.get("action","").strip(); reason=request.form.get("reason","").strip(); end=_parse_admin_datetime(request.form.get("estimated_end")); start=_parse_admin_datetime(request.form.get("scheduled_start")); now=datetime.now(timezone.utc)
        if action=="start":
            if end is not None and end<=now: return make_response("預計結束時間必須晚於現在",400)
            ok=_set_maintenance(True,None,end,reason,uid)
        elif action=="schedule":
            if start is None or start<=now: return make_response("預定開始時間必須晚於現在",400)
            if end is not None and end<=start: return make_response("預計結束時間必須晚於開始時間",400)
            ok=_set_maintenance(True,start,end,reason,uid)
        elif action=="stop": ok=_set_maintenance(False,None,None,"",uid)
        else: return make_response("未知操作",400)
        if not ok: return make_response("更新失敗",500)
        _admin_console.audit(uid,'maintenance.change',action,{'reason':reason[:80],'end':str(end or '')})
        return redirect("/web/admin/maintenance")
    state=_maintenance_state(); status='維護中' if state.get('active') else ('已排程' if state.get('enabled') else '正常運作')
    body=f'''<style>.maint-admin{{max-width:760px;margin:auto}}.maint-status{{padding:18px;border-radius:18px;background:#f7f8fa;margin-bottom:16px}}.maint-status.active{{background:#fff3f0;border:1px solid #ffd4cc}}.maint-form{{background:#fff;border:1px solid #e6e8eb;border-radius:20px;padding:20px;margin-bottom:14px}}.maint-form label{{display:block;font-weight:700;margin:12px 0 6px}}.maint-form input,.maint-form textarea{{width:100%;box-sizing:border-box;padding:11px;border:1px solid #d9dde3;border-radius:10px;font-size:16px}}.maint-form button{{margin-top:14px;padding:11px 16px;border:0;border-radius:10px;background:#111;color:#fff;font-weight:700}}.maint-stop button{{background:#b42318}}</style><div class="maint-admin"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>🛠️ 維護模式</h1><p>後端攔截一般使用者；管理員仍可正常進入網站與後台。</p></div><div class="maint-status {'active' if state.get('active') else ''}"><b>目前狀態：{status}</b><br><small>開始：{safe_html_text(state.get('scheduled_start') or '立即／未設定')}<br>結束：{safe_html_text(state.get('estimated_end') or '未設定')}<br>原因：{safe_html_text(state.get('reason') or '—')}</small></div><form class="maint-form" method="post">{csrf_hidden_input()}<input type="hidden" name="action" value="start"><h3>立即開始</h3><label>預計結束</label><input type="datetime-local" name="estimated_end"><label>原因（選填）</label><textarea name="reason" rows="3" placeholder="例如：資料庫升級"></textarea><button>立即開始維護</button></form><form class="maint-form" method="post">{csrf_hidden_input()}<input type="hidden" name="action" value="schedule"><h3>排程維護</h3><label>開始時間</label><input type="datetime-local" name="scheduled_start" required><label>預計結束</label><input type="datetime-local" name="estimated_end"><label>原因（選填）</label><textarea name="reason" rows="3" placeholder="例如：系統更新"></textarea><button>建立維護排程</button></form><form class="maint-form maint-stop" method="post">{csrf_hidden_input()}<input type="hidden" name="action" value="stop"><h3>結束維護</h3><p>立即恢復一般使用者存取。</p><button>立即結束維護</button></form></div>'''
    return render_page("維護模式",body,"more")


@app.route("/web/api/admin/maintenance",methods=["GET"])
def web_admin_maintenance_api():
    uid=current_web_user()
    if not uid or not is_admin(uid): return make_response(json.dumps({"error":"forbidden"}),403,{"Content-Type":"application/json"})
    return make_response(json.dumps(_maintenance_state(),ensure_ascii=False),200,{"Content-Type":"application/json; charset=utf-8"})
