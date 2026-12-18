"""國泰投信官網持股：以淨資產 API 的資料日確認，未來平日回傳的舊持股不可被標成新日期。"""
from datetime import date

import etf_issuer_holdings as h


class Reply:
    def __init__(self, data, url="https://cwapi.cathaysite.com.tw/x"):
        self.data, self.url = data, url


def fake_site(latest):
    calls = []

    def request(url, params=None, **kw):
        calls.append((url.rsplit("/", 1)[-1], params and params.get("SearchDate")))
        if url.endswith("/GetETFList"):
            return Reply({"result": [{"stockCode": "00400A", "fundCode": "EA"}]})
        asked = params["SearchDate"]
        held = min(asked, latest)  # 網站對未來平日回最近一份
        if url.endswith("/GetETFAssets"):
            return Reply({"result": {"preDate": held.replace("-", "/"), "fundNav": "27,405,258,976"}})
        return Reply({"result": [
            {"stockCode": "2330", "stockName": "台積電", "volumn": "1,378,000", "weights": "60.5"},
            {"stockCode": "5274", "stockName": "信  驊", "volumn": "76,400", "weights": "34.4"},
        ]})
    return request, calls


def setup(monkeypatch, latest):
    h.directory.cache_clear()
    request, calls = fake_site(latest)
    monkeypatch.setattr(h, "request", request)
    monkeypatch.setattr(h, "decode", lambda reply: reply.data)
    return calls


def test_cathay_reads_official_daily_holdings(monkeypatch):
    setup(monkeypatch, "2026-12-18")
    snap = h.fetch_issuer("00400A", "主動國泰動能高息", date(2026, 12, 18))
    assert snap["day"] == "2026-12-18"
    assert snap["rows"]["2330"]["shares"] == 1_378_000
    assert snap["rows"]["2330"]["weight"] == 60.5
    assert snap["net_assets"] == 27_405_258_976
    assert not snap["source"].startswith(h.PUBLIC_HOLDINGS)


def test_cathay_never_relabels_older_holdings(monkeypatch):
    setup(monkeypatch, "2026-12-17")
    assert h.fetch_dated_holdings("00400A", "主動國泰動能高息", "2026-12-18") is None
    snap = h.cathay("00400A", "主動國泰動能高息", date(2026, 12, 18))
    assert snap["day"] == "2026-12-17"


def test_cathay_is_a_dated_reader():
    assert h.issuer_for("主動國泰動能高息") == "國泰"
    assert "國泰" in h.DATED_ISSUERS and h.has_reader("主動國泰動能高息")
