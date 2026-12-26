import hmac
import os
import re

SRC = open(os.path.join(os.path.dirname(__file__), "..", "main.py"), encoding="utf-8").read()


def _helper(env):
    start = SRC.index("_CRON_SECRET_WARNED = False")
    end = SRC.index("def set_push_flags(")
    ns = {"os": type("O", (), {"environ": env}), "hmac": hmac}
    exec(SRC[start:end], ns)
    return ns["_cron_secret_ok"]


def test_unset_secret_rejects_everything(capsys):
    ok = _helper({})
    assert not ok(None) and not ok("") and not ok("x")
    assert "CRON_SECRET 沒有設定" in capsys.readouterr().out


def test_set_secret_requires_exact_match():
    ok = _helper({"CRON_SECRET": "s3"})
    assert ok("s3") and not ok("s4") and not ok(None) and not ok("")


def test_no_route_compares_token_directly_to_env():
    assert not re.search(r'!= os\.environ\.get\("CRON_SECRET"\)', SRC)
