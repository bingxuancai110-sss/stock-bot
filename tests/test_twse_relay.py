import base64

import pytest
import requests
from flask import Flask

import scripts.twse_relay_worker as worker
import twse_relay

app = Flask(__name__)
twse_relay.register(app)

URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
PARAMS = {"date": "20261230", "selectType": "ALL", "response": "json"}


@pytest.fixture(autouse=True)
def relay(monkeypatch, tmp_path):
    monkeypatch.setenv("TWSE_RELAY_DIR", str(tmp_path))
    monkeypatch.delenv("TWSE_RELAY", raising=False)
    monkeypatch.setattr(twse_relay, "_down_until", 0.0)
    calls = []

    def down(adapter, prepared, *args, **kwargs):
        calls.append(prepared.url)
        raise requests.exceptions.ConnectTimeout("timed out")

    monkeypatch.setattr(twse_relay, "_original_send", down)
    return calls


def upload(client, key, body, monkeypatch):
    monkeypatch.setattr("taiex_cron_auth.authorized", lambda *args, **kwargs: True)
    return client.post("/cron/twse-relay/" + key, data=body, content_type="application/json;charset=utf-8")


def test_failed_request_is_queued_then_served_from_relay(relay, monkeypatch):
    with pytest.raises(requests.exceptions.ConnectTimeout):
        requests.get(URL, params=PARAMS, timeout=1)
    [item] = twse_relay.wanted()
    assert item["url"].startswith(URL) and item["method"] == "GET"
    assert upload(app.test_client(), item["key"], '{"stat":"OK","名":"台積電"}'.encode(), monkeypatch).status_code == 200
    response = requests.get(URL, params=PARAMS, timeout=1)
    response.raise_for_status()
    assert response.json() == {"stat": "OK", "名": "台積電"}
    assert len(relay) == 1  # 剛連失敗過，有資料就不再乾等
    assert twse_relay.wanted() == []  # 剛抓過，不必重抓


def test_direct_result_wins_when_twse_is_reachable(relay, monkeypatch):
    with pytest.raises(requests.exceptions.ConnectTimeout):
        requests.get(URL, params=PARAMS, timeout=1)
    upload(app.test_client(), twse_relay.wanted()[0]["key"], b'{"stat":"relay"}', monkeypatch)
    direct = requests.Response()
    direct.status_code, direct._content = 200, b'{"stat":"direct"}'
    monkeypatch.setattr(twse_relay, "_original_send", lambda *args, **kwargs: direct)
    monkeypatch.setattr(twse_relay, "_down_until", 0.0)
    assert requests.get(URL, params=PARAMS, timeout=1).json() == {"stat": "direct"}


def test_other_hosts_are_left_alone(relay):
    with pytest.raises(requests.exceptions.ConnectTimeout):
        requests.get("https://www.tpex.org.tw/x", timeout=1)
    assert twse_relay.wanted() == []


def test_endpoints_refuse_strangers_and_unrequested_urls(monkeypatch):
    client = app.test_client()
    assert client.get("/cron/twse-relay").status_code == 403
    assert client.post("/cron/twse-relay/" + "a" * 64, data=b"x").status_code == 403
    assert upload(client, "a" * 64, b"x", monkeypatch).status_code == 404


def test_worker_refuses_other_hosts():
    with pytest.raises(ValueError):
        worker.fetch({"url": "https://example.com/", "method": "GET", "body": base64.b64encode(b"").decode()})
    assert worker.AUDIENCE == twse_relay.AUDIENCE


def test_worker_hands_over_only_on_duty(monkeypatch, tmp_path):
    from datetime import datetime

    assert worker.on_duty(datetime(2026, 12, 31, 13, 40, tzinfo=worker.TAIPEI))
    assert not worker.on_duty(datetime(2026, 12, 31, 23, 0, tzinfo=worker.TAIPEI))
    assert not worker.on_duty(datetime(2027, 1, 2, 13, 40, tzinfo=worker.TAIPEI))
    output = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(worker, "run_once", lambda: 0)
    monkeypatch.setattr(worker.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(worker, "RUN_SECONDS", -1)
    monkeypatch.setattr(worker, "on_duty", lambda now=None: True)
    worker.main()
    assert output.read_text() == "relay_next=true\n"
