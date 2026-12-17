"""為本機開發資料庫產生網頁登入連結，由 scripts/run_local.ps1 在伺服器啟動後呼叫。"""
import os
import secrets
import sys

import psycopg2


def main():
    if os.environ.get("STOCKBOT_LOCAL") != "1":
        sys.exit("請改用 scripts\\run_local.ps1 執行，避免對正式資料庫建立登入權杖。")
    user_id = (os.environ.get("LOCAL_DEV_USER_ID") or "local-dev").strip()
    base = os.environ["WEB_BASE_URL"].rstrip("/")
    token = secrets.token_urlsafe(24)
    conn = psycopg2.connect(os.environ["DATABASE_URL"], sslmode="require", connect_timeout=10)
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO web_sessions (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL '30 days')",
                (token, user_id),
            )
    finally:
        conn.close()
    print(f"{base}/web/login?t={token}")


if __name__ == "__main__":
    main()
