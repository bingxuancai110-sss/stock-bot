"""主動問要不要開通知：用 node 跑真的 push-invite.js，看什麼情況該問、多久再問。"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = """
const later = setTimeout;
const cfg = JSON.parse(process.argv[2]), store = {}, def = (k, v) => Object.defineProperty(globalThis, k, {value: v, configurable: true, writable: true});
if (!cfg.owed) store['sb_push_invite_round:u'] = '1';
if (cfg.until) store['sb_push_invite_v1:u'] = JSON.stringify({n: 1, until: Date.now() + cfg.until, soft: cfg.soft});
def('localStorage', {getItem: k => k in store ? store[k] : null, setItem: (k, v) => { store[k] = v; }});
def('navigator', {userAgent: cfg.ua || 'iPhone', standalone: !!cfg.standalone, serviceWorker: {getRegistration: async () => ({pushManager: {getSubscription: async () => cfg.sub ? {} : null}})}});
def('Notification', {permission: cfg.permission || 'default'});
def('window', Object.assign({addEventListener() {}, sbPushKeeper: {declined: () => !!cfg.off, enable: async () => { if (cfg.fail) throw new Error(cfg.fail); }}}, cfg.nopush ? {} : {PushManager: 1, Notification: 1}));
def('location', {pathname: cfg.path || '/web/portfolio'});
def('setTimeout', Object.assign((f, ms) => ms < 100 ? later(f, ms) : 0, {})); def('clearTimeout', () => {});
def('document', {readyState: 'loading', cookie: cfg.fresh ? 'sb_login=1' : '', dispatchEvent() {}, createElement: () => ({addEventListener() {}, remove() {}}), documentElement: {classList: {toggle() {}, add() {}, remove() {}}}, addEventListener() {}, body: {children: [], appendChild() {}, getAttribute: () => cfg.guest ? '' : 'u'}});
const sent = [];
def('fetch', async (url, o) => { if (o && o.body) sent.push(JSON.parse(o.body));
  return {ok: !cfg.http, json: async () => Object.assign({ok: true, publicKey: 'k', devices: cfg.devices || 0, installed: !!cfg.installed}, cfg.prefs)}; });
require(process.argv[1]);
(async () => {
  const mode = await window.sbPushInvite.ready(), waits = [];
  const button = {textContent: '', disabled: false}, host = {addEventListener() {}, removeEventListener() {}, setAttribute() {}, querySelector: () => button, classList: {add() {}, remove() {}}};
  const tap = act => host.onclick({target: {closest: q => (q === '[data-kind]') === act.startsWith('+') ? {getAttribute: () => act.replace('+', ''), setAttribute() {}} : null}});
  for (const act of cfg.taps || []) {
    window.sbPushInvite.mount(host, 'ask', () => {}); button.disabled = false; tap(act); await new Promise(r => setTimeout(r, 5));
    const s = JSON.parse(store['sb_push_invite_v1:u']); waits.push(Math.round((s.until - Date.now()) / 864e5));
  }
  if (cfg.pick) {
    window.sbPushInvite.mount(host, 'ask', () => {}); cfg.pick.forEach(tap); waits.push(button.disabled);
    if (!button.disabled) tap('yes');
    await new Promise(r => setTimeout(r, 9));
  }
  console.log(JSON.stringify([mode, waits, sent, store['sb_push_invite_round:u'] || '']));
})();
"""


def run(**cfg):
    if not shutil.which("node"):
        pytest.skip("沒有 node")
    out = subprocess.run(["node", "-e", HARNESS, str(ROOT / "static/push-invite.js"), json.dumps(cfg)], capture_output=True, text=True, timeout=20, check=True)
    return json.loads(out.stdout)


def test_asks_only_when_this_phone_can_and_has_not_decided():
    assert run()[0] == "ask" and run(devices=1)[0] == "ask"          # 換了新手機也會問
    assert run(sub=True, devices=1)[0] == ""                         # 已經開著
    assert run(off=True)[0] == "" and run(permission="denied")[0] == ""
    assert run(guest=True)[0] == "" and run(http=500)[0] == "" and run(until=60000)[0] == ""
    assert run(ua="Windows")[0] == "ask" and run(ua="Windows", devices=1)[0] == ""


def test_iphone_browser_is_told_to_install_first():
    assert run(nopush=True)[0] == "install"
    assert run(nopush=True, installed=True)[0] == "" and run(nopush=True, standalone=True)[0] == ""
    assert run(nopush=True, ua="Windows")[0] == ""


def test_signing_in_always_asks_unless_this_phone_is_already_on():
    assert run(fresh=True, until=60000)[0] == "ask" and run(fresh=True, off=True)[0] == "ask"
    assert run(fresh=True, sub=True, devices=1)[0] == "" and run(fresh=True, permission="denied")[0] == ""
    assert run(fresh=True, nopush=True, installed=True)[0] == "home"
    assert run(fresh=True, nopush=True, installed=True, devices=1)[0] == ""


def test_new_round_shows_once_on_every_phone_even_if_already_on():
    here = dict(owed=True, sub=True, devices=1, prefs={"chosen": True, "anomaly": True})
    assert run(**here)[0] == "ask" and run(owed=True, off=True)[0] == "ask" and run(owed=True, until=60000)[0] == "ask"
    assert run(owed=True, permission="denied")[0] == "" and run(owed=True, devices=1, ua="Windows")[0] == ""
    assert all(run(**here, pick=[])[2][0].values())                          # 也是八種都勾，按同意才改
    assert run(**here, taps=["no"])[2:] == [[], "1"]                         # 不同意：原本的設定一個都不動，也不再問
    assert run(owed=True)[3] == ""                                           # 沒回答過就下次再問


def test_notice_center_asks_once_more_only_if_the_card_was_ignored():
    bell = "/web/notifications"
    assert run(until=60000, soft=1, path=bell)[0] == "ask" and run(until=60000, soft=1)[0] == ""
    assert run(until=60000, path=bell)[0] == ""


def test_sign_in_marks_the_browser_and_notice_center_has_the_row():
    login = (ROOT / "login_pages.py").read_text(encoding="utf-8")
    assert login.count("    _mark_fresh_login(resp)") == 2                      # LINE 和 Google
    assert "data-push-open" in (ROOT / "notification_center.py").read_text(encoding="utf-8")


def test_not_now_waits_longer_each_time_then_stops():
    assert run(taps=["no", "close", "no"])[1] == [7, 30, 36500]
    assert run(taps=["yes"], fail="dismissed")[1] == [7]              # 關掉系統視窗＝先不要


def test_only_the_ticked_kinds_are_turned_on():
    def on(**cfg):
        return {kind for kind, ticked in run(**cfg)[2][0].items() if ticked}

    every = {"anomaly", "evExdiv", "evConference", "evMaterial", "evInsider", "swing", "monthly", "trim"}
    assert on(pick=[]) == every                                              # 八種都先勾好
    assert on(pick=["+evConference", "+swing"]) == every - {"evConference", "swing"}
    assert on(pick=["+trim"], prefs={"chosen": True, "anomaly": True}) == {"anomaly", "trim"}    # 以前選過的照舊
    assert on(pick=["+anomaly"], fail="denied") == every - {"anomaly"}       # 之後在手機打開，也照這次勾的收
    assert run(pick=["+anomaly"], prefs={"chosen": True, "anomaly": True})[1:3] == [[True], []]   # 一個都沒勾不能按


def test_tour_asks_and_every_page_has_it():
    assert "/static/push-invite.js?v=3" in (ROOT / "page_shell.py").read_text(encoding="utf-8")
    tour = (ROOT / "static/onboarding-tour.js").read_text(encoding="utf-8")
    assert "if (i >= STEPS.length) { askNotify(); return; }" in tour and "sb-tour-closed" in tour
