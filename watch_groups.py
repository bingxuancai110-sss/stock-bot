"""持股頁的「自選股」：自選股分群組、選股名單一鍵匯入，以及持股的買法標籤。

- 自選股本身仍是 watchlists 一列一檔（LINE、通知都讀它）；群組只記「哪幾檔」。
  群組裡的股票一定也在 watchlists，從別的地方移除自選，群組就看不到它。
- 每週換、每月換匯進同名的群組。匯入時替使用者加進自選的會記下來（a=1），
  名單換掉後只收回這些，他自己加的不動。
- 只匯進自選股，不碰持股。買了要自己記；照這套買的、名單卻已經掉出去的，留在群組最下面寫「該賣了」。

群組一列：{"c": 代號, "a": 匯入時才加進自選, "l": 規則真的進場過, "o": 掉出名單但還抱著}
"""
import json
import re
import secrets

NAMES = {"week": "每週換", "month": "每月換"}
SIZES = {"week": (3, 5, 10), "month": (10,)}
MAX_GROUPS = 12
MAX_STOCKS = 200
NAME_LENGTH = 10
TAG_LENGTH = 4  # 庫存最左邊直式放得下的字數

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS watch_groups (
           user_id TEXT NOT NULL,
           id TEXT NOT NULL,
           name TEXT NOT NULL,
           size INTEGER,
           stocks JSONB NOT NULL DEFAULT '[]',
           created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
           PRIMARY KEY (user_id, id)
       )""",
    """CREATE TABLE IF NOT EXISTS position_tags (
           user_id TEXT NOT NULL,
           code TEXT NOT NULL,
           tag TEXT NOT NULL,
           PRIMARY KEY (user_id, code)
       )""",
    # 不讓 Supabase 對外 API 讀到或改到
    "ALTER TABLE watch_groups ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE position_tags ENABLE ROW LEVEL SECURITY",
)


class Refused(ValueError):
    """給使用者看的原因。"""


# ── 選股名單 ──

def picks(source, state, size=None):
    """現在的名單：([(代號, 名次)], 規則是不是進場中)。沒進場時是「目前前幾名・先不買」。"""
    state = state or {}
    if source == "week":
        book = (state.get("books") or {}).get(str(size)) or {}
        watch, buying = book.get("watch") or [], book.get("buy") or []
    else:
        import monthly_list
        book, watch = state.get("book") or {}, state.get("watch") or []
        if state.get("watch") is not None:
            book = {}
        buying = monthly_list.to_buy(book) if book else []
    held = [(code, h.get("place") or 999) for code, h in (book.get("holdings") or {}).items() if code not in (book.get("sell") or {})]
    live = held + [(p["code"], p["place"]) for p in buying]
    return sorted(live or [(p["code"], p["place"]) for p in watch], key=lambda item: item[1]), bool(live)


def sync(rows, listed, live, held):
    """名單和持股變了之後的群組：標出進場過的，賣掉的「該賣了」拿走。"""
    codes, out = {code for code, _ in listed}, []
    for row in rows:
        row = dict(row)
        if live and row["c"] in codes:
            row["l"] = 1
            row.pop("o", None)
        if row.get("o") and row["c"] not in held:
            continue
        out.append(row)
    return out


def due(row, listed, live, held):
    """照這套買的還抱著，規則已經不抱了。held：followed()。"""
    return bool(row.get("l")) and row["c"] in held and not (live and row["c"] in {code for code, _ in listed})


def imported(rows, listed, live, held, added):
    """按「一鍵匯入」後的群組。added：這次才加進自選的代號。"""
    old, out = {row["c"]: row for row in rows}, []
    for code, _ in listed:
        row = {"c": code}
        if code in added or old.get(code, {}).get("a"):
            row["a"] = 1
        if live or old.get(code, {}).get("l"):
            row["l"] = 1
        out.append(row)
    codes = {code for code, _ in listed}
    return out + [{**row, "o": 1} for row in rows if row["c"] not in codes and row.get("l") and row["c"] in held]


def news(rows, listed, live, held):
    """群組和現在的名單差在哪：(新進, 掉出)；一樣就是兩個空的。"""
    have, now = {row["c"] for row in rows}, [code for code, _ in listed]
    return ([code for code in now if code not in have],
            [row["c"] for row in rows if row["c"] not in now and not row.get("o") and not due(row, listed, live, held)])


# ── 資料庫（都由呼叫端開交易）──

def _codes(cur, uid):
    cur.execute("SELECT code FROM watchlists WHERE user_id = %s ORDER BY code", (uid,))
    return [str(row[0]) for row in cur.fetchall()]


def held_codes(cur, uid):
    cur.execute("SELECT DISTINCT code FROM positions WHERE user_id = %s AND COALESCE(shares, 0) > 0", (uid,))
    return {str(row[0]) for row in cur.fetchall()}


def followed(cur, uid, source):
    """照這套規則買的持股。原本就抱著、只是剛好也在名單上的不算，掉出名單不會叫他賣。"""
    tagged = tags(cur, uid)
    return {code for code in held_codes(cur, uid) if tagged.get(code) == source}


def tags(cur, uid):
    cur.execute("SELECT code, tag FROM position_tags WHERE user_id = %s", (uid,))
    return {str(code): tag for code, tag in cur.fetchall() if tag}


def holding_groups(cur, uid):
    """庫存頁要的：({代號: 組別}, {每週換／每月換: 匯入過的代號}, {自己取名的組別 id: 名字})。"""
    every = groups(cur, uid)
    own = {group["id"]: group["name"] for group in every if group["id"] not in NAMES}
    lists = {group["id"]: [row["c"] for row in group["stocks"]] for group in every if group["id"] in NAMES}
    return {code: tag for code, tag in tags(cur, uid).items() if tag in NAMES or tag in own}, lists, own


def new_tag(cur, uid, name):
    """庫存裡自己取名的組別，跟自選股的群組是同一份；已經有同名的就用那個。"""
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if len(name) > TAG_LENGTH:
        raise Refused(f"名字最多 {TAG_LENGTH} 個字")
    if name == "其他":
        raise Refused("已經有「其他」了")
    ready = {title: key for key, title in NAMES.items()}
    ready.update({group["name"]: group["id"] for group in groups(cur, uid)})
    return ready.get(name) or do_save(cur, uid, "", name, [], [])


def groups(cur, uid, lock=False):
    cur.execute("SELECT id, name, size, stocks FROM watch_groups WHERE user_id = %s ORDER BY created_at, id" + (" FOR UPDATE" if lock else ""), (uid,))
    return [{"id": row[0], "name": row[1], "size": row[2], "stocks": row[3] or []} for row in cur.fetchall()]


def _save(cur, uid, group):
    cur.execute("""INSERT INTO watch_groups (user_id, id, name, size, stocks) VALUES (%s, %s, %s, %s, CAST(%s AS JSONB))
                   ON CONFLICT (user_id, id) DO UPDATE SET name = EXCLUDED.name, size = EXCLUDED.size, stocks = EXCLUDED.stocks""",
                (uid, group["id"], group["name"], group["size"], json.dumps(group["stocks"], separators=(",", ":"))))


def _add(cur, uid, codes):
    """加進自選，回傳這次才加的。"""
    cur.execute("SELECT COUNT(*) FROM watchlists WHERE user_id = %s", (uid,))
    if cur.fetchone()[0] + len(codes) > MAX_STOCKS:
        raise Refused(f"自選股最多 {MAX_STOCKS} 檔，先移掉幾檔")
    added = set()
    for code in codes:
        cur.execute("INSERT INTO watchlists (user_id, code) VALUES (%s, %s) ON CONFLICT (user_id, code) DO NOTHING RETURNING code", (uid, code))
        if cur.fetchone():
            added.add(code)
    return added


def _take_back(cur, uid, rows, others):
    """匯入時才加進自選、別的群組也沒有的，一起移出自選。"""
    kept = {row["c"] for group in others for row in group["stocks"]}
    codes = [row["c"] for row in rows if row.get("a") and row["c"] not in kept]
    if codes:
        cur.execute("DELETE FROM watchlists WHERE user_id = %s AND code = ANY(%s)", (uid, codes))


def _find(all_groups, group_id):
    for group in all_groups:
        if group["id"] == group_id:
            return group
    raise Refused("這個群組已經不在了")


def _lock(cur, uid):
    """同一個人連按兩下時排隊。"""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("watch_groups:" + uid,))


def do_import(cur, uid, source, size, state):
    if source not in NAMES or size not in SIZES[source]:
        raise Refused("找不到這份名單")
    listed, live = picks(source, state, size)
    if not listed:
        raise Refused("現在還沒有名單")
    _lock(cur, uid)
    every = groups(cur, uid, lock=True)
    old = next((g for g in every if g["id"] == source), None)
    if old is None and len(every) >= MAX_GROUPS:
        raise Refused(f"群組最多 {MAX_GROUPS} 個，先刪掉一個")
    rows, held = (old or {}).get("stocks") or [], followed(cur, uid, source)
    # 從別的地方移除過自選的，群組裡已經看不到，不算原本就有
    watched = set(_codes(cur, uid))
    rows = [row for row in rows if row["c"] in watched]
    fresh = imported(rows, listed, live, held, _add(cur, uid, [code for code, _ in listed]))
    kept = {row["c"] for row in fresh}
    _take_back(cur, uid, [row for row in rows if row["c"] not in kept], [g for g in every if g["id"] != source])
    _save(cur, uid, {"id": source, "name": NAMES[source], "size": size, "stocks": fresh})
    return source


def do_save(cur, uid, group_id, name, put, drop):
    """自己建的群組：改名、放進去、拿出來。group_id 空的就是新群組。"""
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:NAME_LENGTH]
    if not name:
        raise Refused("幫群組取個名字")
    _lock(cur, uid)
    every = groups(cur, uid, lock=True)
    if group_id in NAMES or (not group_id and name in NAMES.values()):
        raise Refused("這個名字留給一鍵匯入用")
    if any(g["name"] == name and g["id"] != group_id for g in every):
        raise Refused("已經有同名的群組")
    if group_id:
        group = _find(every, group_id)
    elif len(every) >= MAX_GROUPS:
        raise Refused(f"群組最多 {MAX_GROUPS} 個，先刪掉一個")
    else:
        group = {"id": "g" + secrets.token_hex(4), "size": None, "stocks": []}
    watched = set(_codes(cur, uid))
    rows = [row for row in group["stocks"] if row["c"] not in drop]
    have = {row["c"] for row in rows}
    group.update(name=name, stocks=rows + [{"c": code} for code in put if code in watched and code not in have])
    _save(cur, uid, group)
    return group["id"]


def do_add(cur, uid, group_id, code):
    """加一檔自選；在自己建的群組裡加，就順便放進那一組。"""
    _lock(cur, uid)
    every = groups(cur, uid, lock=True)
    _add(cur, uid, [code])
    if group_id and group_id not in NAMES:
        group = _find(every, group_id)
        if code not in {row["c"] for row in group["stocks"]}:
            group["stocks"].append({"c": code})
            _save(cur, uid, group)


def do_remove(cur, uid, codes):
    """從自選股整個移除，每個群組也一起拿掉。"""
    _lock(cur, uid)
    for group in groups(cur, uid, lock=True):
        rows = [row for row in group["stocks"] if row["c"] not in codes]
        if len(rows) != len(group["stocks"]):
            group["stocks"] = rows
            _save(cur, uid, group)
    cur.execute("DELETE FROM watchlists WHERE user_id = %s AND code = ANY(%s)", (uid, list(codes)))


def do_delete(cur, uid, group_id):
    """刪群組。匯入的那兩組，當初替他加進自選的也收回；自己建的群組，股票留在自選股。"""
    _lock(cur, uid)
    every = groups(cur, uid, lock=True)
    group = _find(every, group_id)
    if group_id in NAMES:
        _take_back(cur, uid, group["stocks"], [g for g in every if g["id"] != group_id])
    else:
        cur.execute("DELETE FROM position_tags WHERE user_id = %s AND tag = %s", (uid, group_id))
    cur.execute("DELETE FROM watch_groups WHERE user_id = %s AND id = %s", (uid, group_id))


def _known(cur, uid, tag):
    return tag in NAMES or (bool(tag) and any(group["id"] == tag for group in groups(cur, uid)))


def set_tag(cur, uid, code, tag):
    """tag：week、month、自己取名的組別 id；空的就是「其他」。"""
    if tag and not _known(cur, uid, tag):
        raise Refused("找不到這一組，重新整理再試一次")
    if tag:
        cur.execute("""INSERT INTO position_tags (user_id, code, tag) VALUES (%s, %s, %s)
                       ON CONFLICT (user_id, code) DO UPDATE SET tag = EXCLUDED.tag""", (uid, code, tag))
    else:
        cur.execute("DELETE FROM position_tags WHERE user_id = %s AND code = %s", (uid, code))


def bought(cur, uid, code, tag):
    """記了一筆買進之後：選了哪一組就標哪一組，選「其他」(none) 就拿掉。
    沒帶選擇的 (舊畫面)，加碼維持原樣；以前賣光的舊標籤不能留給這次。"""
    if tag == "none":
        return set_tag(cur, uid, code, "")
    tag = tag if _known(cur, uid, tag) else ""
    cur.execute("SELECT COUNT(*) FROM positions WHERE user_id = %s AND code = %s AND COALESCE(shares, 0) > 0", (uid, code))
    if tag or cur.fetchone()[0] <= 1:
        set_tag(cur, uid, code, tag)


def view(cur, uid, states):
    """自選股那一面要的資料；股價由呼叫端補。states：{"week": 狀態, "month": 狀態}。"""
    watched, held, tagged = _codes(cur, uid), held_codes(cur, uid), tags(cur, uid)
    every, out = groups(cur, uid), []
    for group in every:
        source = group["id"] if group["id"] in NAMES else None
        mine = {code for code in held if source and tagged.get(code) == source}
        listed, live = picks(source, states.get(source), group["size"]) if source else ([], False)
        if source:
            rows = sync(group["stocks"], listed, live, mine)
            if rows != group["stocks"]:
                left = {row["c"] for row in rows}
                gone = [row for row in group["stocks"] if row["c"] not in left]
                group["stocks"] = rows
                _save(cur, uid, group)
                _take_back(cur, uid, gone, [g for g in every if g is not group])
                watched = _codes(cur, uid)
        place, rows = dict(listed), []
        for row in group["stocks"]:
            if row["c"] not in watched:
                continue
            is_due = due(row, listed, live, mine) if source else False
            rows.append({"c": row["c"], "place": place.get(row["c"]), "due": is_due})
        rows.sort(key=lambda row: (row["due"], row["place"] or 999) if source else 0)
        come, leave = news([row for row in group["stocks"] if row["c"] in watched], listed, live, mine) if source and listed else ([], [])
        out.append({"id": group["id"], "name": group["name"], "source": source, "size": group["size"], "live": live,
                    "rows": rows, "come": come, "leave": leave})
    return {"all": watched, "groups": out, "held": {code: tagged.get(code, "") for code in sorted(held)}}


def button(source, size, state, group):
    """選股頁名單下面的按鈕。group：這個人現在的同名群組，沒有就是 None。"""
    listed, live = picks(source, state, size)
    if not listed:
        return ""
    if group and group["size"] == size and not any(news(group["stocks"], listed, live, set())):
        return (f'<a class="wg-go" href="/web/positions?view=watch&amp;g={source}" data-app-nav="1" data-size="{size}">已在自選股「{NAMES[source]}」，去看</a>')
    word = "自選股換成新名單" if group and group["size"] == size else "一鍵匯入自選股"
    return f'<button type="button" class="wg-go" data-watch-import="{source}" data-size="{size}">{word}</button>'


# 庫存股名旁邊的「週 25.7%」；寫在屬性裡，別的程式讀股名不會多出字
HOLDING_CSS = """
@media(max-width:699px){#portfolio-v2 [data-wg-top],#portfolio-v2 [data-wg-view],#portfolio-v2 [data-wg-mix]{margin:0 -16px}}
@layer sbstyle{html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .p4-name[data-share]{display:grid!important;grid-template-columns:minmax(0,max-content) 1fr;column-gap:6px;align-items:baseline}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .p4-name[data-share]>small{grid-column:1/-1;width:0!important;min-width:100%!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .p4-name[data-share]::after{content:attr(data-share);grid-area:1/2;font-size:12px;font-weight:600;white-space:nowrap;color:var(--st-ink-soft)!important;-webkit-text-fill-color:var(--st-ink-soft)!important}
html[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #portfolio-v2.wg-on :is(.p4-cols,.p3-card>.position-more>summary.p4-row){grid-template-columns:26px minmax(0,1fr) 44px 70px 76px!important;gap:6px!important}
html[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #portfolio-v2.wg-on .p4-name small::before{display:none}
html[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #portfolio-v2.wg-on .p4-cols>[data-p3-sort=name]{text-align:left!important;justify-self:start}
html[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #portfolio-v2.wg-on .p4-name[data-share]{grid-template-columns:minmax(0,1fr) max-content;column-gap:4px}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-tag{position:relative;justify-self:start;align-self:center;width:1em;font-size:17px;font-weight:800;line-height:1.16;text-align:center;overflow-wrap:anywhere;white-space:normal;cursor:pointer;touch-action:manipulation;color:var(--c)!important;-webkit-text-fill-color:currentColor!important;transition:transform .12s cubic-bezier(.22,.8,.26,1)}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-tag::before{content:"";position:absolute;inset:-12px -9px -12px -16px}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-tag:active{transform:scale(.88)}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-tag[data-wg-chip=""]{color:var(--st-ink-faint)!important;font-weight:600}
html:is([data-ui-theme=night],[data-ui-theme=neon]) body #app-page-content#app-page-content #portfolio-v2 .wg-tag:not([data-wg-chip=""]){color:color-mix(in srgb,var(--c) 58%,#fff)!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-tag[data-len="3"]{font-size:14.5px}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-tag[data-len="4"]{width:2em;font-size:13px;line-height:1.3}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-tag[data-len=abc]{width:26px;font-size:11.5px;overflow-wrap:normal}
html[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #portfolio-v2.wg-on .p4-cols>[data-p3-sort=group]::after{margin-left:1px!important}
html[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #portfolio-v2.wg-on .p4-cols>[data-p3-sort=name]{padding-left:6px!important}
@media(max-width:380px){html[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #portfolio-v2.wg-on :is(.p4-cols,.p3-card>.position-more>summary.p4-row){grid-template-columns:26px minmax(0,1fr) 36px 68px 74px!important;gap:4px!important}}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick{grid-column:1/-1;display:grid;grid-template-columns:repeat(3,1fr);gap:8px;min-width:0;margin:0;padding:0;border:0}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick legend{padding:0;margin-bottom:6px;font-size:13px;color:var(--st-ink-soft)!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick label{position:relative;display:block;margin:0!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick input{position:absolute;inset:0;width:100%!important;height:100%!important;min-height:0!important;margin:0;opacity:0}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick label span{display:block;height:42px;padding:0 6px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border-radius:12px;font-size:15px;font-weight:700;line-height:42px;text-align:center;color:var(--st-ink-soft)!important;-webkit-text-fill-color:currentColor!important;background:color-mix(in srgb,var(--st-ink) 7%,transparent);transition:transform .12s cubic-bezier(.22,.8,.26,1),background-color .2s cubic-bezier(.22,.8,.26,1)}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick label:active span{transform:scale(.95)}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick input:checked+span{background:#1C5A86;color:#fff!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick input[value=month]:checked+span{background:#7A4B94}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick label[style]>input:checked+span{background:var(--c)}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick input:focus-visible+span{outline:2px solid var(--st-accent);outline-offset:2px}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick .wg-new{height:42px;min-height:0!important;width:auto!important;margin:0!important;padding:0!important;border:1.5px dashed color-mix(in srgb,var(--st-ink) 25%,transparent)!important;border-radius:12px!important;background:none!important;color:var(--st-accent)!important;-webkit-text-fill-color:currentColor!important;font-size:15px!important;font-weight:700!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick .wg-name{grid-column:1/-1;display:grid;grid-template-columns:1fr 84px;gap:8px}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick .wg-name[hidden]{display:none!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick .wg-name input{position:static;height:44px!important;padding:0 13px!important;opacity:1;font-size:16px!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick .wg-name button{width:auto!important;min-height:44px!important;margin:0!important;border:0!important;border-radius:12px!important;background:var(--st-accent)!important;color:var(--st-on-accent)!important;-webkit-text-fill-color:currentColor!important;font-size:15px!important;font-weight:700!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .wg-pick p{grid-column:1/-1;margin:0!important;font-size:13px!important;color:var(--st-ink-soft)!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2 .p3-card[hidden]{display:none!important}
html[data-ui-theme] body #app-page-content#app-page-content #portfolio-v2.is-watch>:not([data-wg-top]):not([data-wg-view]):not(dialog){display:none!important}}
"""

BUTTON_CSS = """
#swing-list .wg-go{display:flex;align-items:center;justify-content:center;width:100%;min-height:48px;margin:12px 0 2px;padding:0 14px;border:0;border-radius:14px;background:#1C5A86;color:#fff!important;-webkit-text-fill-color:#fff!important;font-size:16px;font-weight:700;line-height:1.3;font-family:inherit;text-decoration:none;cursor:pointer;touch-action:manipulation;transition:transform .12s cubic-bezier(.22,.8,.26,1)}
#swing-list .wg-go:active{transform:scale(.97)}#swing-list a.wg-go{background:rgba(28,90,134,.12);color:#1C5A86!important;-webkit-text-fill-color:#1C5A86!important}#swing-list .wg-go[disabled]{opacity:.6}
:root:is([data-ui-theme=night],[data-ui-theme=neon]) #swing-list a.wg-go{background:rgba(143,211,240,.14);color:#8FD3F0!important;-webkit-text-fill-color:#8FD3F0!important}
"""
