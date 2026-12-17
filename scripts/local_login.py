"""產生本機用的網頁登入連結（只給 run_local.ps1 使用）。

讀 DATABASE_URL 與 LOCAL_LOGIN_USER_ID（沒有則用 ADMIN_USER_ID 第一位），
在 web_sessions 新增一筆 1 天有效的權杖，印出 http://localhost:<PORT>/web?t=...。
權杖和 LINE Bot「網頁」指令發出的是同一種，只是效期短。
不會印出資料庫密碼；找不到使用者時什麼都不寫，只回傳 exit code 2。
"""
import os
import secrets
import sys
from urllib.parse import quote, urlparse

import psycopg2


def main():
    user_id = (os.environ.get("LOCAL_LOGIN_USER_ID") or "").strip()
    if not user_id:
        user_id = (os.environ.get("ADMIN_USER_ID") or "").split(",")[0].strip()
    if not user_id:
        print("未設定 LOCAL_LOGIN_USER_ID / ADMIN_USER_ID，略過自動登入。", file=sys.stderr)
        return 2
    url = urlparse(os.environ["DATABASE_URL"])
    local_host = url.hostname in ("localhost", "127.0.0.1", "::1")
    conn = psycopg2.connect(
        dbname=url.path[1:], user=url.username, password=url.password,
        host=url.hostname, port=url.port or 5432,
        sslmode="prefer" if local_host else "require", connect_timeout=10,
    )
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.web_sessions')")
            if cur.fetchone()[0] is None:
                print("資料庫還沒有 web_sessions 表，請先啟動一次 main.py。", file=sys.stderr)
                return 3
            token = secrets.token_urlsafe(24)
            cur.execute(
                "INSERT INTO web_sessions (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL '1 day')",
                (token, user_id),
            )
    finally:
        conn.close()
    port = os.environ.get("PORT") or "10000"
    print(f"http://localhost:{port}/web?t={quote(token, safe='')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
