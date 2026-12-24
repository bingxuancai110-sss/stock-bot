"""清單頁的今日股價：波段和個股概況開著時，每分鐘換成今天的價格。

新加坡主機常連不上證交所即時報價，所以用 Yahoo 的批次端點：一次請求就拿到整頁的股票，約慢 20 分鐘。
只換畫面上的股價和漲跌；選股、排名、買賣訊號一律照收盤算，不讀這裡。
"""
from datetime import datetime, time as clock, timedelta, timezone
import re
import threading
import time

URL = "https://query1.finance.yahoo.com/v7/finance/spark"
BATCH = 20          # 端點一次最多收 20 個代號
KEEP = 50           # 同一檔這麼多秒內不重抓
RETRY_AFTER = 30    # 剛失敗過先別再問
_TZ = timezone(timedelta(hours=8))
_LOCK = threading.Lock()
_CACHE = {}         # 代號 -> (抓取時間, 報價或 None)
_FAILED = {"at": 0.0}


def _symbols(code, market):
    suffixes = {"上市": (".TW",), "上櫃": (".TWO",)}.get(str(market or ""), (".TW", ".TWO"))
    return [code + suffix for suffix in suffixes]


def parse(payload, now):
    """{代號: {price, pct, at, final}}；最後成交不是今天的不算。"""
    found = {}
    for item in ((payload.get("spark") or {}).get("result") or []):
        meta = ((item.get("response") or [{}])[0] or {}).get("meta") or {}
        code = str(meta.get("symbol") or item.get("symbol") or "").split(".")[0]
        try:
            price, before = float(meta["regularMarketPrice"]), float(meta["chartPreviousClose"])
            at = datetime.fromtimestamp(int(meta["regularMarketTime"]), _TZ)
        except (KeyError, TypeError, ValueError):
            continue
        if not code or price <= 0 or before <= 0 or at.date() != now.date():
            continue
        # 冷門股最後一筆可能停在上午；延遲的資料也走完以後，才當成收盤價
        final = at.time() >= clock(13, 30) or now.time() >= clock(14, 0)
        found[code] = {"price": price, "pct": (price / before - 1) * 100, "at": at.strftime("%H:%M"), "final": final}
    return found


def fetch(codes, markets, get, now):
    """今天的報價；抓不到的就不在結果裡，畫面留著原本的收盤價。"""
    codes = list(dict.fromkeys(codes))
    with _LOCK:         # 同時開頁的人等同一次抓取
        clock_now = time.time()
        fresh = lambda code: code in _CACHE and clock_now - _CACHE[code][0] < KEEP
        symbols = [s for code in codes if not fresh(code) for s in _symbols(code, markets.get(code))]
        if clock_now - _FAILED["at"] >= RETRY_AFTER:
            for start in range(0, len(symbols), BATCH):
                part = symbols[start:start + BATCH]
                try:
                    response = get(URL, params={"symbols": ",".join(part), "range": "1d", "interval": "1d"},
                                   headers={"User-Agent": "Mozilla/5.0"}, timeout=(2.5, 5))
                    response.raise_for_status()
                    found = parse(response.json(), now)
                except Exception as exc:
                    print(f"⚠️ 清單今日股價抓不到：{type(exc).__name__}", flush=True)
                    _FAILED["at"] = clock_now
                    break
                if len(_CACHE) > 300:
                    _CACHE.clear()
                for code in {re.sub(r"\..*", "", symbol) for symbol in part}:
                    if code in found or not fresh(code):
                        _CACHE[code] = (clock_now, found.get(code))
        today = now.strftime("%Y%m%d")
        out = {}
        for code in codes:
            at, quote = _CACHE.get(code) or (0, None)
            if quote and datetime.fromtimestamp(at, _TZ).strftime("%Y%m%d") == today:
                out[code] = quote
        return out


# window.sbLive(root)：root 裡有 data-live=代號 的列，每分鐘更新一次。
# 列裡：data-live-price 股價、data-live-pct 漲跌、data-live-gain 這筆賺賠、data-live-room 離出場價多遠。
# data-live-cap 是說明股價時間的那行字，data-live-cap 的值是抓不到今天股價時沿用的那天。
JS = """<script>window.sbLive=window.sbLive||function(root,url){
  if(!root)return;clearInterval(root._sbLive);
  var last=0,busy=false,open=true;
  function rows(){return Array.prototype.slice.call(root.querySelectorAll('[data-live]'))}
  /* 個股清單千元以下兩位小數、以上不帶小數；波段百元以下才兩位，和伺服器畫的一致 */
  function num(v,mark){var few=v<(mark?1000:100);return Number(v).toLocaleString('en-US',{minimumFractionDigits:few?2:0,maximumFractionDigits:few?2:mark?0:1})}
  function pct(v,mark){v=Math.abs(v)<0.005?0:v;var c=v>0?'up':v<0?'down':'flat';
    return '<span class="'+c+'">'+(mark?(v>0?'▲':v<0?'▼':'')+Math.abs(v).toFixed(2):(v>0?'+':'')+v.toFixed(1))+'%</span>'}
  function put(row,q){
    var box=row.querySelector('[data-live-box]'),price=row.querySelector('[data-live-price]'),change=row.querySelector('[data-live-pct]');
    if(!box||!price||!change)return;
    var mark=change.dataset.livePct==='mark',word={up:'漲停 ',down:'跌停 '}[q.lim]||'';
    price.textContent=num(q.price,mark);if(price.tagName==='DATA')price.value=q.price;
    change.innerHTML=(mark?'':word)+pct(q.pct,mark);box.dataset.lim=q.lim;row.dataset.liveDone='1';
    var gain=row.querySelector('[data-live-gain]');
    if(gain)gain.innerHTML=pct(((1+Number(gain.dataset.liveGain))*q.price/Number(gain.dataset.liveClose)-1)*100);
    var room=row.querySelector('[data-live-room]');
    if(room){var exit=Number(room.dataset.liveRoom),left=1-exit/q.price;
      room.textContent=left<=0?(q.final?'已碰到出場價':'盤中低於出場價，等收盤確認'):'再跌 '+(left*100).toFixed(0)+'% '+room.dataset.word}
  }
  function apply(d){
    var quotes=d.quotes||{},times=[],final=true,left=0;
    rows().forEach(function(row){var q=quotes[row.dataset.live];if(q){put(row,q);times.push(q.at);final=final&&q.final}else if(!row.dataset.liveDone)left++});
    if(!times.length)return;
    times.sort();
    root.querySelectorAll('[data-live-cap]').forEach(function(cap){
      cap.textContent=(final?'今天收盤價':'盤中 '+times[times.length-1]+'，約慢 20 分鐘')+(left?'；標日期的還是舊價':'')});
    root.querySelectorAll('[data-live-old]').forEach(function(el){var row=el.closest('[data-live]');el.hidden=!!(row&&row.dataset.liveDone)});
  }
  function load(){
    var codes=rows().map(function(r){return r.dataset.live}).filter(function(c,i,a){return a.indexOf(c)===i}).slice(0,60);
    if(!codes.length||busy)return;
    busy=true;last=Date.now();
    var path='/web/api/live-quotes?codes='+encodeURIComponent(codes.join(','));
    fetch(url?url(path):path,{credentials:'same-origin',cache:'no-store'}).then(function(r){if(!r.ok)throw 0;return r.json()})
      .then(function(d){open=d.open;apply(d)}).catch(function(){}).finally(function(){busy=false});
  }
  /* 手機切出去再回來時計時器會停，所以每 5 秒看一次離上次多久 */
  root._sbLive=setInterval(function(){
    if(!root.isConnected||!open){clearInterval(root._sbLive);return}
    if(!document.hidden&&Date.now()-last>=60000)load();
  },5000);
  load();
};</script>"""
