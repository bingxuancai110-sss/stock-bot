"""打開 App 時自動補通知登記：用 node 跑真的 push-keeper.js，瀏覽器和伺服器是假的。"""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.main_function_loader import functions_tree

ROOT = Path(__file__).resolve().parents[1]
HARNESS = """
const cfg = JSON.parse(process.argv[2]), store = Object.assign({}, cfg.store), calls = [];
let sub = cfg.sub ? mk(cfg.sub) : null, load;
function mk(e) { return {endpoint: e, toJSON: () => ({endpoint: e}), unsubscribe: async () => { calls.push('unsubscribe ' + e); sub = null; return true; }}; }
const reg = {pushManager: {getSubscription: async () => sub, subscribe: async () => { calls.push('subscribe'); if (cfg.refuse) throw new Error('no'); return sub = mk('new'); }}};
const def = (k, v) => Object.defineProperty(globalThis, k, {value: v, configurable: true, writable: true});
def('localStorage', {getItem: k => k in store ? store[k] : null, setItem: (k, v) => { store[k] = v; }});
def('navigator', {serviceWorker: {getRegistration: async () => cfg.noWorker ? undefined : reg, register: async () => { calls.push('register'); }, ready: Promise.resolve(reg)}});
def('Notification', {permission: cfg.permission || 'granted', requestPermission: async () => cfg.answer});
def('window', {PushManager: 1, Notification: 1, addEventListener: (n, f) => { load = f; }});
def('document', {readyState: 'loading', addEventListener() {}, dispatchEvent: e => calls.push('event ' + e.type)});
def('CustomEvent', class { constructor(t) { this.type = t; } });
def('fetch', async (url, o) => { const b = JSON.parse(o.body); calls.push(url.split('/').pop() + (b.replaces !== undefined ? ' replaces ' + b.replaces : ''));
  if (cfg.http) return {ok: false}; return {ok: true, json: async () => url.endsWith('check') ? {ok: true, state: cfg.state || 'missing', publicKey: 'QUJD'} : {ok: true}}; });
require(process.argv[1]); if (cfg.answer) window.sbPushKeeper.enable('QUJD').then(() => calls.push('on'), e => calls.push(e.message)); else load(); setTimeout(() => { if (cfg.twice) load(); setTimeout(() => console.log(JSON.stringify({calls, store})), 20); }, 20);
"""
ON = {"stockbot-push-want": "1", "stockbot-push-endpoint": "old"}


def run(**cfg):
    if not shutil.which("node"):
        pytest.skip("沒有 node")
    out = subprocess.run(["node", "-e", HARNESS, str(ROOT / "static/push-keeper.js"), json.dumps(cfg)], capture_output=True, text=True, timeout=20, check=True)
    result = json.loads(out.stdout)
    return result["calls"], result["store"]


def test_lost_registration_is_renewed_and_the_old_one_replaced():
    calls, store = run(store=ON)
    assert calls == ["check", "subscribe", "subscribe replaces old", "event sb-push-renewed"]
    assert store["stockbot-push-endpoint"] == "new" and store["stockbot-push-want"] == "1"
    assert run(store=ON, noWorker=True)[0][:2] == ["register", "check"]


def test_registration_the_server_dropped_is_swapped_for_a_fresh_one():
    assert run(store=ON, sub="old", state="missing")[0] == ["check", "unsubscribe old", "subscribe", "subscribe replaces old", "event sb-push-renewed"]
    assert run(store=ON, sub="old", state="other")[0] == ["check"]


def test_healthy_phone_is_remembered_and_asked_once_a_day():
    calls, store = run(store={}, sub="a", state="known", twice=True)
    assert calls == ["check"] and store["stockbot-push-want"] == "1" and store["stockbot-push-endpoint"] == "a"


def test_never_turns_on_what_the_person_did_not_ask_for():
    assert run(store={**ON, "stockbot-push-want": "0"})[0] == []
    assert run(store={})[0] == [] and run(store={}, sub="a", state="missing")[0] == ["check"]
    assert run(store=ON, permission="default")[0] == [] and run(store=ON, permission="denied")[0] == []


def test_failures_wait_before_trying_again():
    assert run(store=ON, refuse=True, twice=True)[0] == ["check", "subscribe"]
    assert run(store=ON, http=True)[0] == ["check"]


def test_server_only_says_known_to_the_owner():
    row = {"value": ("U1",)}
    cur = SimpleNamespace(execute=lambda *a: None, fetchone=lambda: row["value"], close=lambda: None)
    body = {"endpoint": "https://web.push.apple.com/x"}
    scope = {"_same_origin_json_post": lambda: True, "request": SimpleNamespace(get_json=lambda silent=True: body), "_web_push_private_key": lambda: 1,
             "_web_push": SimpleNamespace(vapid_public_key_b64=lambda key: "KEY"), "release_db_connection": lambda conn: None,
             "get_db_connection": lambda: SimpleNamespace(cursor=lambda: cur, rollback=lambda: None), "_push_json": lambda data, status=200: data}
    exec(compile(functions_tree({"web_push_check"}), "main.py", "exec"), scope)
    assert scope["web_push_check"]("U1") == {"ok": True, "state": "known", "publicKey": "KEY"}
    assert scope["web_push_check"]("U2")["state"] == "other"
    row["value"] = None
    assert scope["web_push_check"]("U1")["state"] == "missing"


def test_keeper_is_on_every_page_and_the_switch_tells_it():
    assert "/static/push-keeper.js?v=2" in (ROOT / "page_shell.py").read_text(encoding="utf-8")
    settings = (ROOT / "static/push-settings.js").read_text(encoding="utf-8")
    assert "sbPushKeeper.off()" in settings and "sbPushKeeper.enable(publicKey)" in settings and "sb-push-renewed" in settings


def test_enable_is_shared_and_remembers_a_blocked_phone():
    calls, store = run(store={"stockbot-push-endpoint": "old"}, answer="granted")
    assert calls == ["register", "subscribe", "subscribe replaces old", "on"] and store["stockbot-push-want"] == "1"
    # 系統擋住：記得他想開，之後到手機設定改成允許就會自動補上；只是關掉視窗的不算。
    assert run(store={}, answer="denied") == (["denied"], {"stockbot-push-want": "1"})
    assert run(store={}, answer="default") == (["dismissed"], {})
