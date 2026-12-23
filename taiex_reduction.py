"""Close-only TAIEX position-size reminders. No positions or trading writes."""
from datetime import date, timedelta, timezone
import math
import json
from taiex_line_cards import alert_card
from taiex_cycle import HIGH_DAYS, RULE_LINES, change_event, price_lines, walk
import time
import uuid
from html import escape

SNAPSHOT_KEY = "taiex_rule_ab_v1"
RULE = "ab1"


def render_admin(users, settings, csrf_html, message=""):
    options = "".join(f'<option value="{escape(str(row[0]), quote=True)}">'
                      f'{escape(str(row[1]))}（…{escape(str(row[0])[-5:])}）</option>' for row in users)
    rows = []
    for user in users:
        state = settings.get(str(user[0]), {})
        label = ("已開啟" if state.get("enabled") else "已核准・暫停") if state.get("approved") else "未核准"
        rows.append(f'<li>{escape(str(user[1]))}（…{escape(str(user[0])[-5:])}） — {label}</li>')
    flash = f'<p role="status">{escape(message)}</p>' if message else ""
    return f'''<style>.reduction-admin{{max-width:720px;margin:auto}}.reduction-admin section{{padding:18px 0;border-bottom:1px solid #ddd}}
    .reduction-admin select,.reduction-admin button{{min-height:44px;max-width:100%;margin:6px 0}}
    .reduction-admin select{{display:block;width:100%}}.reduction-admin li{{padding:6px 0}}
    </style><div class="reduction-admin"><h1>大盤加減碼提醒管理</h1>{flash}
    <p>{"".join(line + "<br>" for line in RULE_LINES)}兩半合計的策略股票配置為0%、50%或100%，有變動才通知。</p>
    <section><h2>使用者權限</h2><form method="post" action="/web/admin/taiex-reduction">
    {csrf_html}<input type="hidden" name="action" value="settings">
    <label>使用者<select name="target" required>{options}</select></label>
    <label>提醒權限<select name="mode"><option value="on">核准並開啟</option>
    <option value="allowed">核准，但暫停通知（本人可自行開啟）</option>
    <option value="off">停用並撤銷權限（本人不能自行開啟）</option></select></label>
    <button type="submit">儲存這位使用者的設定</button></form><ul>{''.join(rows)}</ul></section>
    <section><h2>測試 LINE 通知</h2><p>只傳給目前登入的管理員本人。訊息會標示「測試」，不代表市場觸發訊號。可重複手動測試，兩次至少間隔30秒。</p>
    <form method="post" action="/web/admin/taiex-reduction">{csrf_html}
    <input type="hidden" name="action" value="test"><button type="submit">發送測試到我的 LINE</button></form></section>
    <p>正式檢查排定台灣時間13:40，14:10及15:10重試；排程可能延遲。資料不足不發交易訊號。</p>
    <a href="/web/admin">返回管理員後台</a></div>'''


def evaluate(history, as_of, is_trading_day):
    """規則只看收盤；缺日或缺當日收盤就不產生訊號。"""
    prices = {}
    for day, raw in history:
        day = day if isinstance(day, date) else date.fromisoformat(str(day))
        if day > as_of:
            continue
        value = float(raw)
        if day in prices or not math.isfinite(value) or value <= 0:
            raise ValueError("重複日期或無效指數收盤")
        prices[day] = value
    days = sorted(prices)
    if len(days) < HIGH_DAYS + 1 or days[-1] != as_of:
        raise ValueError(f"不足{HIGH_DAYS + 1}個交易日或缺少當日正式收盤")
    # Do not treat two non-adjacent observations as consecutive trading days.
    cursor = days[0]
    expected = []
    while cursor <= as_of:
        if is_trading_day(cursor):
            expected.append(cursor)
        cursor += timedelta(days=1)
    if expected != days:
        raise ValueError("指數歷史有交易日缺漏或非交易日資料")
    previous, row = walk([(day, prices[day]) for day in days])[-2:]
    return {"date": as_of.isoformat(), "previous": previous, "row": row}


def push_text(token, user_id, text, retry_key, post, sleep=time.sleep):
    """Private request headers: never mutate the shared LINE client's headers."""
    payload = {"type": "text", "text": text}
    if isinstance(text, str) and text.startswith('{'):
        try:
            decoded = json.loads(text)
            if isinstance(decoded, dict) and decoded.get("type") == "flex":
                payload = decoded
        except (ValueError, TypeError):
            pass
    body = {"to": user_id, "messages": [payload]}
    for attempt in range(3):
        try:
            response = post("https://api.line.me/v2/bot/message/push", json=body,
                            headers={"Authorization": "Bearer " + token,
                                     "X-Line-Retry-Key": retry_key}, timeout=(3, 8))
            if response.status_code == 200 or (
                    response.status_code == 409 and response.headers.get("x-line-accepted-request-id")):
                return
            if response.status_code != 429 and response.status_code < 500:
                raise ValueError(f"LINE HTTP {response.status_code}")
            response.raise_for_status()
        except ValueError:
            raise
        except Exception:
            if attempt == 2:
                raise
        sleep(0.8 * (2 ** attempt))


class ReductionAlerts:
    def __init__(self, *, connect, release, load, save, history, official,
                 calendar, now, send, quiet, enabled, official_history=None):
        self.connect, self.release = connect, release
        self.load, self.save, self.history, self.official = load, save, history, official
        self.calendar, self.now, self.send = calendar, now, send
        self.quiet, self.enabled = quiet, enabled
        self.official_history = official_history
        self._verified_sessions = set()

    @staticmethod
    def ensure(cur):
        cur.execute("""CREATE TABLE IF NOT EXISTS taiex_reduction_subscriptions (
            user_id TEXT PRIMARY KEY, enabled BOOLEAN NOT NULL,
            approved BOOLEAN NOT NULL DEFAULT FALSE, approved_by TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        cur.execute("""CREATE TABLE IF NOT EXISTS taiex_reduction_deliveries (
            signal_date DATE NOT NULL, user_id TEXT NOT NULL, level INTEGER NOT NULL,
            retry_key TEXT NOT NULL, message TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), sent_at TIMESTAMPTZ,
            PRIMARY KEY(signal_date, user_id, level))""")
        cur.execute("""CREATE TABLE IF NOT EXISTS taiex_reduction_user_state (
            user_id TEXT PRIMARY KEY, payload JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        cur.execute("""CREATE TABLE IF NOT EXISTS taiex_reduction_job_lock (
            id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL)""")

    def _next_day(self, day):
        cursor = day + timedelta(days=1)
        for _ in range(30):
            known_end = max(self._verified_sessions) if self._verified_sessions else None
            if ((cursor in self._verified_sessions) if known_end and cursor <= known_end else self.calendar(cursor)):
                return cursor
            cursor += timedelta(days=1)
        raise ValueError("無法確認下一交易日")

    def _user_events(self, conn, user_id, result):
        with conn.cursor() as cur:
            cur.execute("""SELECT s.payload,u.updated_at FROM taiex_reduction_subscriptions u
                LEFT JOIN taiex_reduction_user_state s ON s.user_id=u.user_id
                WHERE u.user_id=%s AND u.enabled=TRUE AND u.approved=TRUE""", (user_id,))
            found = cur.fetchone()
        if not found:
            conn.commit()
            return []
        saved, activated_at = found
        if isinstance(saved, str):
            saved = json.loads(saved)
        today = date.fromisoformat(result["date"])
        row = result["row"]
        if saved and saved.get("rule") == RULE and saved["as_of"] == result["date"]:
            events = saved.get("events", [])  # Same-day retry keeps the same events.
        else:
            previous = result["previous"]
            if saved and saved.get("rule") == RULE and (today - date.fromisoformat(saved["as_of"])).days <= 14:
                previous = saved["row"]  # A missed run still reports the net change.
            event = change_event(previous, row, self._next_day(today).isoformat())
            if not saved:
                # Enabling after today's close never replays today's signal.
                local = activated_at.astimezone(self.now().tzinfo or timezone.utc)
                if (local.date(), local.hour, local.minute) >= (today, 13, 30):
                    event = None
            events = [{**event, "source": result.get("source")}] if event else []
        state = {"rule": RULE, "as_of": result["date"], "row": row, "events": events,
                 "source": result.get("source")}
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO taiex_reduction_user_state(user_id,payload,updated_at)
                VALUES (%s,%s::jsonb,NOW()) ON CONFLICT(user_id) DO UPDATE
                SET payload=EXCLUDED.payload,updated_at=NOW()""",
                        (user_id, json.dumps(state, ensure_ascii=False, separators=(",", ":"))))
        conn.commit()  # State and current-day events survive a restart before LINE accepts.
        return events

    def command(self, user_id, command):
        conn = self.connect()
        try:
            with conn.cursor() as cur:
                self.ensure(cur)
                if command in ("減碼提醒開啟", "減碼提醒關閉"):
                    cur.execute("""UPDATE taiex_reduction_subscriptions
                        SET enabled=%s,updated_at=NOW() WHERE user_id=%s AND approved=TRUE""",
                                (command == "減碼提醒開啟", user_id))
                cur.execute("SELECT enabled,approved FROM taiex_reduction_subscriptions WHERE user_id=%s", (user_id,))
                row = cur.fetchone()
            conn.commit()
            if not row or not row[1]:
                return "大盤加減碼提醒尚未獲管理員核准。請由管理員在「大盤加減碼提醒管理」開啟你的權限。"
            state = "已開啟" if row and row[0] else "未開啟"
            saved = self.load(SNAPSHOT_KEY, max_age_seconds=7 * 86400)
            result = (saved or {}).get("payload") or {}
            latest = "尚無完整的收盤檢查結果。"
            if result.get("row"):
                latest = "\n".join([f"最近檢查：{result['date']}，策略股票配置 {result['row']['target_pct']}%。"]
                                   + price_lines(result["row"]))
            return ("\n".join([f"大盤加減碼提醒：{state}", ""] + RULE_LINES + ["", latest, "",
                    "開啟：減碼提醒開啟", "關閉：減碼提醒關閉", "僅通知本人，不會自動交易。"]))
        except Exception:
            conn.rollback()
            raise
        finally:
            self.release(conn)

    def admin_settings(self, admin_id, target=None, mode=None):
        """Caller must validate admin identity and CSRF before invoking a write."""
        conn = self.connect()
        try:
            with conn.cursor() as cur:
                self.ensure(cur)
                if target is not None:
                    if mode not in ("on", "allowed", "off"):
                        raise ValueError("無效提醒權限")
                    cur.execute("""INSERT INTO taiex_reduction_subscriptions
                        (user_id,enabled,approved,approved_by) VALUES (%s,%s,%s,%s)
                        ON CONFLICT(user_id) DO UPDATE SET enabled=EXCLUDED.enabled,
                        approved=EXCLUDED.approved,approved_by=EXCLUDED.approved_by,updated_at=NOW()""",
                                (target, mode == "on", mode != "off", admin_id))
                cur.execute("SELECT user_id,enabled,approved FROM taiex_reduction_subscriptions")
                rows = cur.fetchall()
            conn.commit()
            return {str(row[0]): {"enabled": row[1], "approved": row[2]} for row in rows}
        except Exception:
            conn.rollback()
            raise
        finally:
            self.release(conn)

    def send_test(self, admin_id):
        """Manual tests may repeat after 30s; pending outcomes keep the same key."""
        conn = self.connect()
        today = self.now().date()
        try:
            with conn.cursor() as cur:
                self.ensure(cur)
                cur.execute("""INSERT INTO taiex_reduction_deliveries
                    (signal_date,user_id,level,retry_key,message) VALUES (%s,%s,10,%s,%s)
                    ON CONFLICT(signal_date,user_id,level) DO UPDATE SET
                    retry_key=EXCLUDED.retry_key,message=EXCLUDED.message,
                    created_at=NOW(),sent_at=NULL
                    WHERE taiex_reduction_deliveries.sent_at IS NOT NULL
                    AND taiex_reduction_deliveries.created_at < NOW()-INTERVAL '30 seconds'""", (today, admin_id, str(uuid.uuid4()),
                    json.dumps(alert_card(test_date=today.isoformat()), ensure_ascii=False, separators=(",", ":"))))
                cur.execute("""SELECT retry_key,message,sent_at,
                    created_at > NOW() - INTERVAL '23 hours' FROM taiex_reduction_deliveries
                    WHERE signal_date=%s AND user_id=%s AND level=10""", (today, admin_id))
                key, text, sent_at, safe = cur.fetchone()
            conn.commit()
            if sent_at:
                return "30秒內的測試已獲LINE接受，為避免連點未再次發送。請間隔30秒後再測試。"
            if not safe:
                return "測試結果未確認且已超過安全重試期限，未重送。"
            self.send(admin_id, text, key)
            with conn.cursor() as cur:
                cur.execute("""UPDATE taiex_reduction_deliveries SET sent_at=NOW()
                    WHERE signal_date=%s AND user_id=%s AND level=10 AND retry_key=%s""", (today, admin_id, key))
            conn.commit()
            return "測試訊息已獲LINE接受，請查看你本人的LINE。"
        except Exception:
            conn.rollback()
            raise
        finally:
            self.release(conn)

    def run(self):
        now = self.now()
        today = now.date()
        if (now.hour, now.minute) < (13, 40) or not self.calendar(today):
            return "加減碼提醒略過：非交易日或未到13:40。"
        if not self.enabled():
            return "加減碼提醒略過：LINE每日推播已關閉。"
        conn = self.connect()
        locked = False
        owner = str(uuid.uuid4())
        try:
            with conn.cursor() as cur:
                self.ensure(cur)
                # Durable leases also work through Supabase transaction pooling;
                # session-level advisory locks would leak across pooled sessions.
                cur.execute("""INSERT INTO taiex_reduction_job_lock(id,owner,expires_at)
                    VALUES (1,%s,NOW()+INTERVAL '10 minutes')
                    ON CONFLICT(id) DO UPDATE SET owner=EXCLUDED.owner,
                    expires_at=EXCLUDED.expires_at
                    WHERE taiex_reduction_job_lock.expires_at <= NOW()
                    RETURNING owner""", (owner,))
                locked = cur.fetchone() is not None
                if not locked:
                    conn.commit()
                    return "加減碼提醒已有其他實例執行。"
                cur.execute("SELECT user_id FROM taiex_reduction_subscriptions WHERE enabled=TRUE AND approved=TRUE ORDER BY user_id")
                users = [row[0] for row in cur.fetchall()]
            conn.commit()
            if not users:
                return "加減碼提醒：尚無訂閱者；請在LINE輸入「減碼提醒開啟」。"
            saved = self.load(SNAPSHOT_KEY, max_age_seconds=86400)
            result = (saved or {}).get("payload") or {}
            if result.get("date") != today.isoformat() or not result.get("row") or (self.official_history and result.get("source") != "TWSE 加權指數官方月收盤"):
                if self.official_history:
                    history = self.official_history()
                    sessions = {d for d, _ in history}
                    result = evaluate(history, today, lambda d: d in sessions)
                    result["source"] = "TWSE 加權指數官方月收盤"
                    result["trading_dates"] = [d.isoformat() for d in sorted(sessions)]
                else:
                    official = self.official() or {}
                    if (not official.get("close_is_final") or
                            str(official.get("date") or "").replace("-", "") != today.strftime("%Y%m%d")):
                        raise ValueError("尚無當日TWSE正式收盤，等待後續排程重試")
                    history = [(d, v) for d, v in self.history() if d < today]
                    history.append((today, float(str(official["close"]).replace(",", ""))))
                    result = evaluate(history, today, self.calendar)
                    result["source"] = "Yahoo Finance ^TWII + " + str(official.get("source") or "TWSE")
                if not self.save(SNAPSHOT_KEY, result, data_date=today,
                                 source_meta={"source": result["source"]}):
                    raise RuntimeError("提醒快照未保存，不發送無法追溯的訊號")
            self._verified_sessions = {date.fromisoformat(d) for d in result.get("trading_dates", [])}
            sent = failed = signal_count = 0
            for uid in users:
                with conn.cursor() as cur:
                    cur.execute("""UPDATE taiex_reduction_job_lock
                        SET expires_at=NOW()+INTERVAL '10 minutes'
                        WHERE id=1 AND owner=%s AND expires_at>NOW() RETURNING owner""", (owner,))
                    if cur.fetchone() is None:
                        raise RuntimeError("提醒工作鎖已逾時，停止本次批次")
                conn.commit()
                events = self._user_events(conn, uid, result)
                signal_count += len(events)
                if self.quiet(uid):
                    continue
                for event in events:
                    level = event["level"]
                    card = alert_card(event, date.fromisoformat(event["next_day"]))
                    message = json.dumps(card, ensure_ascii=False, separators=(",", ":"))
                    with conn.cursor() as cur:
                        cur.execute("SELECT enabled AND approved FROM taiex_reduction_subscriptions WHERE user_id=%s", (uid,))
                        active = cur.fetchone()
                        if not active or not active[0]:
                            conn.commit()
                            break
                        cur.execute("""INSERT INTO taiex_reduction_deliveries
                            (signal_date,user_id,level,retry_key,message) VALUES (%s,%s,%s,%s,%s)
                            ON CONFLICT DO NOTHING""", (today, uid, level, str(uuid.uuid4()), message))
                        cur.execute("""SELECT retry_key,message,sent_at,
                            created_at > NOW() - INTERVAL '23 hours'
                            FROM taiex_reduction_deliveries
                            WHERE signal_date=%s AND user_id=%s AND level=%s""", (today, uid, level))
                        key, original_message, sent_at, retry_safe = cur.fetchone()
                    conn.commit()
                    if sent_at or not retry_safe:
                        continue
                    try:
                        self.send(uid, original_message, key)
                        with conn.cursor() as cur:
                            cur.execute("""UPDATE taiex_reduction_deliveries SET sent_at=NOW()
                                WHERE signal_date=%s AND user_id=%s AND level=%s""", (today, uid, level))
                        conn.commit()
                        sent += 1
                    except Exception as exc:
                        conn.rollback()
                        failed += 1
                        print("加減碼提醒推播未確認：" + type(exc).__name__, flush=True)
            return (f"大盤加減碼提醒：{today}；資料日{result['date']}；檢查{len(users)}人、"
                    f"新增訊號{signal_count}則；LINE接受{sent}則、未確認{failed}則。")
        except Exception:
            conn.rollback()
            raise
        finally:
            try:
                if locked:
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM taiex_reduction_job_lock WHERE id=1 AND owner=%s", (owner,))
                    conn.commit()
            finally:
                self.release(conn)
