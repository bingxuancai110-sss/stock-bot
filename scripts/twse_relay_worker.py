"""替網站抓它連不上的證交所網址 (見 twse_relay.py)。只用標準函式庫。"""
import base64
import json
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

# 與網站端 twse_relay.AUDIENCE 一致；實際連線走 STOCKBOT_BASE_URL。
AUDIENCE = "https://stock-bot-6xct.onrender.com/cron/twse-relay"
BASE = (os.environ.get("STOCKBOT_BASE_URL") or "https://stock-bot-sg.onrender.com").rstrip("/")
HOSTS = {"www.twse.com.tw", "openapi.twse.com.tw"}
# GitHub 的定時排程常晚好幾小時、也常整次略過，所以一次跑很久，結束時由 workflow 接下一棒。
RUN_SECONDS = 340 * 60
IDLE_SECONDS = 60
TAIPEI = timezone(timedelta(hours=8))
PAUSE_SECONDS = 3  # 證交所連續請求太快會擋


def token():
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    url += ("&" if "?" in url else "?") + "audience=" + quote(AUDIENCE, safe="")
    bearer = "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]
    with urlopen(Request(url, headers={"Authorization": bearer}), timeout=20) as response:
        return json.load(response)["value"]


def site(path, data=None, content_type=None):
    headers = {"Authorization": "Bearer " + token()}
    if content_type is not None:
        headers["Content-Type"] = content_type
    with urlopen(Request(BASE + path, data=data, headers=headers), timeout=60) as response:
        return json.load(response)


def fetch(item):
    parts = urlsplit(item["url"])
    if parts.scheme != "https" or parts.hostname not in HOSTS:
        raise ValueError("不代抓這個網址")
    headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
    if item.get("content_type"):
        headers["Content-Type"] = item["content_type"]
    body = base64.b64decode(item.get("body") or "") or None
    with urlopen(Request(item["url"], data=body, headers=headers, method=item["method"]), timeout=40) as response:
        if urlsplit(response.geturl()).hostname not in HOSTS:
            raise ValueError("被導向別的網站")
        return response.read(), response.headers.get("Content-Type", "")


def run_once():
    done = 0
    for item in site("/cron/twse-relay")["wanted"]:
        try:
            content, content_type = fetch(item)
            site("/cron/twse-relay/" + item["key"], content, content_type)
            done += 1
            print("代抓完成", item["url"], len(content), flush=True)
        except Exception as exc:
            print("代抓失敗", item.get("url"), type(exc).__name__, flush=True)
        time.sleep(PAUSE_SECONDS)
    return done


def on_duty(now=None):
    """台北平日 07:30–23:00 要一直有人顧著；其他時間看一次就走。"""
    now = now or datetime.now(TAIPEI)
    return now.weekday() < 5 and (7, 30) <= (now.hour, now.minute) < (23, 0)


def main():
    deadline = time.monotonic() + RUN_SECONDS
    while True:
        try:
            done = run_once()
        except Exception as exc:  # 網站部署中或還沒有這個網址：等一下再試
            done = 0
            print("網站暫時連不上", type(exc).__name__, flush=True)
        if time.monotonic() > deadline or not on_duty():
            break
        if not done:
            time.sleep(IDLE_SECONDS)
    output = os.environ.get("GITHUB_OUTPUT")
    if output and on_duty():
        with open(output, "a") as stream:
            stream.write("relay_next=true\n")


if __name__ == "__main__":
    main()
