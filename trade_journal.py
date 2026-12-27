"""投資日記：買進時寫一句為什麼買，賣出時拿出來跟結果對照。

不另外存一份：理由就是 positions／position_change_logs 原本的備註欄，
賣出後自己打的「有沒有想對」寫在那筆賣出紀錄的備註（「賣出・想對了」）。
"""
from datetime import date, timedelta
import re

LIMIT = 200  # 跟買進表單一樣
VERDICTS = {"yes": "想對了", "no": "沒想對", "unsure": "說不準"}
SOLD = "賣出"
_SYSTEM = re.compile(r"^(除權調整 |歷史除權補正|\S{1,8}自動調整 )")


def _split(note):
    """備註裡除權之類的調整紀錄是程式接上去的，跟使用者自己寫的分開。"""
    parts = [p.strip() for p in str(note or "").split(" / ") if p.strip()]
    return ([p for p in parts if not _SYSTEM.match(p)], [p for p in parts if _SYSTEM.match(p)])


def own_words(note):
    return " / ".join(_split(note)[0])


def is_system(note):
    """整筆都是程式做的調整（配股之類），不是使用者自己買賣。"""
    words, system = _split(note)
    return bool(system) and not words


def shown(note):
    """畫面上的備註：只留使用者自己寫的；程式接上去的調整紀錄換成一句看得懂的話。"""
    words, system = _split(note)
    return " / ".join(words + (["除權配股，總成本不變"] if system else []))


def with_words(note, words):
    """換掉使用者寫的話，保留程式接上去的調整紀錄。"""
    return " / ".join(([words] if words else []) + _split(note)[1]) or None


def clean(text):
    return " ".join(str(text or "").split())[:LIMIT]


def _day(value):
    return value if isinstance(value, date) or value is None else date.fromisoformat(str(value)[:10])


def _near(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= max(.01, float(b) * 1e-4)


def matching_logs(logs, bought_on, price):
    """這筆持股當初的買進紀錄；除權會改成本，所以價格對不上時退回同一天的。"""
    same_day = [log for log in logs if bought_on is None or log["day"] == bought_on]
    exact = [log for log in same_day if _near(log["price"], price)]
    return exact or (same_day if bought_on else [])


def reasons(rows, logs):
    """賣掉的這幾筆，當初各寫了什麼；同一句只列一次，照日期排。"""
    found = {}
    for row in rows:
        for log in matching_logs([x for x in logs if x["day"] <= row["sold_on"]], row["bought_on"], row["cost"]):
            words = own_words(log["note"])
            if words:
                found.setdefault(words, log["day"])
    return [{"text": text, "date": day.isoformat()} for text, day in sorted(found.items(), key=lambda x: x[1])]


def noted_buys(logs):
    """有寫理由的買進，依代號分好；交易紀錄用來判斷哪幾筆賣出可以對照。"""
    out = {}
    for log in logs:
        if log.get("action") == "add" and own_words(log.get("note")):
            out.setdefault(str(log["code"]), []).append({"day": _day(log["trade_date"]), "price": log["trade_price"]})
    return out


def has_reason(trade, noted):
    bought, sold = _day(trade.get("bought_on")), _day(trade.get("sold_on"))
    if not sold or bought == sold:
        return False
    return bool(matching_logs([x for x in noted.get(str(trade["code"]).strip(), []) if x["day"] < sold], bought, trade["buy_cost"]))


def one_sale(rows, price=None):
    """rows 新的在前。同一次按下賣出會拆成好幾筆批次，合起來看。"""
    if price is not None:
        return [r for r in rows if _near(r["price"], price)]
    if not rows:
        return []
    first = rows[0]
    return [r for r in rows if _near(r["price"], first["price"])
            and abs((first["at"] - r["at"]).total_seconds()) < 90]


def summary(rows, logs):
    """對照卡要的數字；當天買當天賣沒有什麼好對照的，回 None。"""
    if not rows:
        return None
    sold_on = rows[0]["sold_on"]
    buys = {}
    for row in rows:
        day = row["bought_on"]
        if day is None:
            hits = matching_logs(logs, None, row["cost"])
            day = min((x["day"] for x in hits), default=None)
        if day:
            slot = buys.setdefault(day, [0, 0.0])
            slot[0] += row["shares"]
            slot[1] += row["shares"] * row["cost"]
    start = min(buys, default=None)
    if start is not None and start >= sold_on:
        return None
    shares = sum(r["shares"] for r in rows)
    spent = sum(r["shares"] * r["cost"] for r in rows)
    known = all(r["pl"] is not None for r in rows)
    pl = sum(r["pl"] for r in rows) if known else None
    return {
        "shares": shares, "cost": spent / shares, "price": rows[0]["price"], "pl": pl,
        "pct": pl / spent * 100 if known and spent else None,
        "days": (sold_on - start).days if start else None, "sold_on": sold_on.isoformat(),
        "buys": [{"date": d.isoformat(), "price": total / n} for d, (n, total) in sorted(buys.items())],
        "why_sell": next((r["why"] for r in rows if r["why"]), ""), "reasons": reasons(rows, logs)}


def path(bars, start, end, cost, keep=120):
    """抱著的那段收盤價。資料只到一年，前面缺的由畫面用虛線接；價格對不起來（分割）就不畫。"""
    rows = [(d, float(c)) for d, c in zip(bars.get("close_dates") or [], bars.get("closes") or [])
            if c and start <= _day(d) <= end]
    if len(rows) < 2 or not .5 < rows[0][1] / cost < 2 and (_day(rows[0][0]) - start).days < 10:
        return []
    step = max(1, -(-len(rows) // keep))
    picked = rows[::step] + ([rows[-1]] if (len(rows) - 1) % step else [])
    return [[_day(d).isoformat(), round(c, 2)] for d, c in picked]


def verdict_of(note):
    word = str(note or "").partition(SOLD + "・")[2]
    return next((k for k, v in VERDICTS.items() if v == word), None)


def strip(code, lots):
    """持股面板上的便條要用的資料。"""
    return {"code": str(code), "lots": [
        {"id": lot["id"], "date": str(lot.get("bought_on") or "")[:10], "text": own_words(lot.get("note"))} for lot in lots]}


# ── 資料庫 ──

def _buy_logs(cur, uid, code):
    cur.execute("SELECT id, trade_price, trade_date, note FROM position_change_logs "
                "WHERE user_id=%s AND code=%s AND action='add' AND source='web' ORDER BY id", (uid, code))
    return [{"id": r[0], "price": r[1], "day": _day(r[2]), "note": r[3]} for r in cur.fetchall()]


def load_sale(cur, uid, code, day, price=None):
    cur.execute("SELECT shares, buy_cost, sell_price, realized_pl, bought_on, sold_on, sell_reason, created_at "
                "FROM realized_trades WHERE user_id=%s AND code=%s AND sold_on=%s ORDER BY id DESC", (uid, code, day))
    rows = one_sale([{"shares": int(r[0]), "cost": float(r[1]), "price": float(r[2]), "pl": r[3], "bought_on": _day(r[4]),
                      "sold_on": _day(r[5]), "why": r[6], "at": r[7]} for r in cur.fetchall()], price)
    found = summary(rows, _buy_logs(cur, uid, code)) if rows else None
    if found:
        cur.execute("SELECT trade_price, note FROM position_change_logs WHERE user_id=%s AND code=%s "
                    "AND trade_date=%s AND action='reduce' ORDER BY id DESC", (uid, code, day))
        found["verdict"] = next((verdict_of(r[1]) for r in cur.fetchall() if _near(r[0], found["price"])), None)
    return found


def tally(cur, uid):
    """打過分的賣出，由舊到新；一次賣出拆成幾筆批次只算一次。"""
    cur.execute("SELECT code, trade_date, trade_price, note FROM position_change_logs "
                "WHERE user_id=%s AND action='reduce' AND note LIKE %s ORDER BY id", (uid, SOLD + "・%"))
    marks = {(r[0], str(r[1]), r[2]): verdict_of(r[3]) for r in cur.fetchall()}
    return [m for m in marks.values() if m]


def save_verdict(cur, uid, code, day, price, verdict):
    cur.execute("SELECT id, trade_price FROM position_change_logs WHERE user_id=%s AND code=%s AND trade_date=%s "
                "AND action='reduce' AND source='web' AND note LIKE %s", (uid, code, day, SOLD + "%"))
    ids = [r[0] for r in cur.fetchall() if _near(r[1], price)]
    for log_id in ids:
        cur.execute("UPDATE position_change_logs SET note=%s WHERE id=%s AND user_id=%s",
                    (SOLD + "・" + VERDICTS[verdict], log_id, uid))
    return bool(ids)


def save_reason(cur, uid, lot_ids, words):
    """改持股的理由，買進紀錄那句一起改；回傳改到幾筆持股。"""
    done, used = 0, set()
    for lot_id in lot_ids:
        cur.execute("SELECT code, cost, bought_on, note, created_at FROM positions WHERE id=%s AND user_id=%s", (lot_id, uid))
        row = cur.fetchone()
        if not row:
            continue
        code, cost, bought_on, note, created_at = row
        cur.execute("UPDATE positions SET note=%s WHERE id=%s AND user_id=%s", (with_words(note, words), lot_id, uid))
        done += 1
        # 沒填買進日的，紀錄上的日期是記帳那天 (created_at 是 UTC)
        day = _day(bought_on) or (created_at + timedelta(hours=8)).date()
        before = own_words(note)
        hits = [x for x in matching_logs(_buy_logs(cur, uid, str(code).strip()), day, cost)
                if x["id"] not in used and own_words(x["note"]) == before]
        if hits:
            used.add(hits[0]["id"])
            cur.execute("UPDATE position_change_logs SET note=%s WHERE id=%s AND user_id=%s",
                        (with_words(hits[0]["note"], words), hits[0]["id"], uid))
    return done


# ── 路由 ──

def register(app, *, request, login_required, connect, release, today, csrf_ok, reply, name_of, bars, changed):
    def with_db(work):
        conn = connect()
        try:
            cur = conn.cursor()
            out = work(cur)
            conn.commit()
            cur.close()
            return out
        except Exception:
            conn.rollback()
            raise
        finally:
            release(conn)

    def guarded(work):
        try:
            return work()
        except (TypeError, ValueError):
            return reply({"ok": False, "note": "資料格式不正確"}, 400)
        except Exception as exc:
            print("⚠️ 投資日記處理失敗：%s" % type(exc).__name__, flush=True)
            return reply({"ok": False, "note": "暫時存不起來，請再試一次"}, 503)

    @app.route("/web/api/journal/review")
    @login_required
    def web_journal_review(uid):
        def work():
            code = str(request.args.get("code") or "").strip()
            day = _day(request.args.get("date") or today())
            price = float(request.args["price"]) if request.args.get("price") else None
            found = with_db(lambda cur: load_sale(cur, uid, code, day, price))
            if found:
                found.update(code=code, name=name_of(code))
            return reply({"ok": True, "review": found})
        return guarded(work)

    @app.route("/web/api/journal/path")
    @login_required
    def web_journal_path(uid):
        def work():
            code = str(request.args.get("code") or "").strip()
            if not re.fullmatch(r"[0-9A-Z]{4,7}", code):
                raise ValueError(code)
            return reply({"ok": True, "path": path(bars(code) or {}, _day(request.args["from"]), _day(request.args["to"]),
                                                   float(request.args["cost"]))})
        return guarded(work)

    @app.route("/web/api/journal/verdict", methods=["POST"])
    @login_required
    def web_journal_verdict(uid):
        if not csrf_ok(uid):
            return reply({"ok": False, "note": "頁面放太久了，請重新整理"}, 403)

        def work():
            form = request.form
            if form.get("verdict") not in VERDICTS:
                raise ValueError("verdict")

            def save(cur):
                ok = save_verdict(cur, uid, str(form.get("code") or "").strip(), _day(form["date"]), float(form["price"]), form["verdict"])
                return ok, tally(cur, uid)
            ok, marks = with_db(save)
            return reply({"ok": ok, "tally": marks}, 200 if ok else 404)
        return guarded(work)

    @app.route("/web/api/journal/reason", methods=["POST"])
    @login_required
    def web_journal_reason(uid):
        if not csrf_ok(uid):
            return reply({"ok": False, "note": "頁面放太久了，請重新整理"}, 403)

        def work():
            ids = [int(x) for x in str(request.form.get("ids") or "").split(",")][:60]
            words = clean(request.form.get("text"))
            done = with_db(lambda cur: save_reason(cur, uid, ids, words))
            changed(uid)
            return reply({"ok": bool(done), "text": words}, 200 if done else 404)
        return guarded(work)
