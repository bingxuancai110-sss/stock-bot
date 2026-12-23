"""「加入主畫面」的真實狀態。

網頁沒辦法直接查手機桌面有沒有圖示，所以只認兩種訊號：
- opened：用這個帳號從主畫面圖示打開過（全螢幕 App 模式）。iPhone 只有這一種。
- installed：Android Chrome 安裝完成時送出的 appinstalled 事件。
看過教學頁不算。iPhone 主畫面 App 和 Safari 的瀏覽器記錄是分開的，所以要存在伺服器。
"""

EVENTS = ("opened", "installed")
PLATFORMS = {"ios": "iPhone", "android": "Android", "other": "電腦／其他"}

CREATE_SQL = """
    CREATE TABLE IF NOT EXISTS web_app_installs (
        user_id TEXT PRIMARY KEY,
        platform TEXT NOT NULL DEFAULT 'other',
        installed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        last_opened_at TIMESTAMPTZ
    )
"""


def platform_of(user_agent):
    ua = str(user_agent or "")
    if any(name in ua for name in ("iPhone", "iPad", "iPod")):
        return "ios"
    return "android" if "Android" in ua else "other"


def record(conn, user_id, event, platform):
    if event not in EVENTS:
        raise ValueError("unknown install event")
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO web_app_installs (user_id, platform, last_opened_at) "
        "VALUES (%s, %s, CASE WHEN %s THEN NOW() END) "
        "ON CONFLICT (user_id) DO UPDATE SET platform = EXCLUDED.platform, "
        "last_opened_at = COALESCE(EXCLUDED.last_opened_at, web_app_installs.last_opened_at)",
        (str(user_id), platform if platform in PLATFORMS else "other", event == "opened"))
    conn.commit()
    cur.close()


def is_installed(conn, user_id):
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM web_app_installs WHERE user_id = %s", (str(user_id),))
    found = cur.fetchone() is not None
    cur.close()
    return found


def all_installs(conn):
    """{user_id: (platform, installed_at, last_opened_at)}，給管理員名單用。"""
    cur = conn.cursor()
    cur.execute("SELECT user_id, platform, installed_at, last_opened_at FROM web_app_installs")
    result = {str(row[0]): tuple(row[1:]) for row in cur.fetchall()}
    cur.close()
    return result
