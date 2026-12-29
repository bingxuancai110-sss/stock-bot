"""清單頁的今日股價：波段和個股概況開著時，每分鐘換成今天的價格。

帳號有富果背景金鑰的，用富果的即時價（fugle_background.quotes），其餘和抓不到的才用 Yahoo。
新加坡主機常連不上證交所即時報價；Yahoo 的批次端點一次請求就拿到整頁的股票，約慢 20 分鐘，但偶爾會限流 (429)。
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
OLD = 180           # 超過這麼多秒沒抓到新的，就老實說是舊價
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


def from_fugle(row):
    """富果的一列轉成同一種格式；漲跌停價有給就直接比對。"""
    price, before = row["price"], row["reference_price"]
    quote = {"price": price, "pct": (price / before - 1) * 100, "final": row.get("closed") is True,
             "kind": "old" if row.get("stale") else "now",
             "at": datetime.fromtimestamp(row["time"] / 1_000_000, _TZ).strftime("%H:%M")}
    up, down = row.get("limit_up"), row.get("limit_down")
    if up and down:
        quote["lim"] = "up" if abs(price - up) < .001 else "down" if abs(price - down) < .001 else ""
    return quote


def fetch(codes, markets, get, now):
    """今天的報價；抓不到新的先回上一次的，標成 old；從沒抓到的不在結果裡，畫面留著原本的收盤價。"""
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
                    status = getattr(getattr(exc, "response", None), "status_code", "")
                    print(f"⚠️ 清單今日股價抓不到：{type(exc).__name__} {status}", flush=True)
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
                old = clock_now - at > OLD and not quote["final"]
                out[code] = {**quote, "kind": "old" if old else "delay"}
        return out


# window.sbLive(root)：root 裡有 data-live=代號 的列，每分鐘更新一次。
# 列裡：data-live-price 股價、data-live-pct 漲跌、data-live-gain 這筆賺賠、data-live-room 離出場價多遠。
# data-live-cap 是說明股價時間的那行字，data-live-old 是單獨標這列日期或時間的小字。
# 報價的 kind：now 即時、delay 約慢 20 分鐘、old 抓不到新的，還是上一次的價格。
JS = """<script>window.sbLive=window.sbLive||(function(){
  var watched=[],memory={};
  function num(v,mark){var few=v<(mark?1000:100);return Number(v).toLocaleString('en-US',{minimumFractionDigits:few?2:0,maximumFractionDigits:few?2:mark?0:1})}
  function pct(v,mark){v=Math.abs(v)<0.005?0:v;var c=v>0?'up':v<0?'down':'flat';
    return '<span class="'+c+'">'+(mark?(v>0?'▲':v<0?'▼':'')+Math.abs(v).toFixed(2):(v>0?'+':'')+v.toFixed(1))+'%</span>'}
  function put(row,q,old){
    var box=row.querySelector('[data-live-box]'),price=row.querySelector('[data-live-price]'),change=row.querySelector('[data-live-pct]');
    if(!box||!price||!change)return;
    var mark=change.dataset.livePct==='mark',word={up:'漲停 ',down:'跌停 '}[q.lim]||'',day=row.querySelector('[data-live-old]');
    /* 自選股的股價跟著外框的顏色走，換價格時顏色也要一起換 */
    if(box.matches('.up,.down,.flat')){var v=Math.abs(q.pct)<0.005?0:q.pct;box.classList.toggle('up',v>0);box.classList.toggle('down',v<0);box.classList.toggle('flat',v===0)}
    price.textContent=num(q.price,mark);if(price.tagName==='DATA')price.value=q.price;
    change.innerHTML=(mark?'':(old?q.at+' ':'')+word)+pct(q.pct,mark);box.dataset.lim=q.lim;row.dataset.liveDone='1';
    if(day){day.hidden=!old;if(old)day.textContent=q.at}
    var gain=row.querySelector('[data-live-gain]');
    if(gain)gain.innerHTML=pct(((1+Number(gain.dataset.liveGain))*q.price/Number(gain.dataset.liveClose)-1)*100);
    var room=row.querySelector('[data-live-room]');
    if(room){var exit=Number(room.dataset.liveRoom),left=1-exit/q.price;
      room.textContent=left<=0?(q.final?'已碰到出場價':'盤中低於出場價，等收盤確認'):'再跌 '+(left*100).toFixed(0)+'% '+room.dataset.word}
  }
  function watch(root,url){
    var last=0,good=0,busy=0,open=true,seen='';
    function rows(){return Array.prototype.slice.call(root.querySelectorAll('[data-live]'))}
    function caption(text){root.querySelectorAll('[data-live-cap]').forEach(function(cap){cap.textContent=text})}
    function apply(quotes){
      var list=rows().map(function(row){return [row,quotes[row.dataset.live]]}),got=list.filter(function(x){return x[1]});
      if(!got.length)return;
      var is=function(kind){return got.filter(function(x){return x[1].kind===kind&&!x[1].final}).length};
      var old=is('old'),slow=is('delay'),allOld=old===got.length,final=got.every(function(x){return x[1].final});
      var time=function(list){return list.map(function(x){return x[1].at}).sort().pop()};
      got.forEach(function(x){put(x[0],x[1],!allOld&&x[1].kind==='old'&&!x[1].final)});
      var missing=0;
      list.forEach(function(x){if(x[1])return;missing++;var day=x[0].querySelector('[data-live-old]');if(day)day.hidden=false});
      seen=time(got);
      caption(allOld?seen+' 的舊價，暫時抓不到新的':
        final?'今天收盤價':
        '盤中 '+time(got.filter(function(x){return x[1].kind!=='old'}))+(slow===got.length-old?'，約慢 20 分鐘':slow?'，部分約慢 20 分鐘':'')+(old||missing?'；有標時間的是舊價':''));
    }
    function late(word){if(seen&&Date.now()-good>150000&&open)caption(seen+' 的舊價，'+word)}
    function load(){
      var codes=rows().map(function(r){return r.dataset.live}).filter(function(c,i,a){return a.indexOf(c)===i}).slice(0,60);
      if(!codes.length||(busy&&Date.now()-busy<20000))return;
      var mine=busy=last=Date.now(),path='/web/api/live-quotes?codes='+encodeURIComponent(codes.join(','));
      late('更新中…');
      fetch(url?url(path):path,{credentials:'same-origin',cache:'no-store'}).then(function(r){if(!r.ok)throw 0;return r.json()})
        .then(function(d){if(mine!==busy)return;open=d.open;good=Date.now();memory={at:good,quotes:Object.assign({},Date.now()-(memory.at||0)<150000?memory.quotes:{},d.quotes)};apply(d.quotes||{})})
        .catch(function(){if(mine===busy)late('暫時更新不到，會再試')}).finally(function(){if(mine===busy)busy=0});
    }
    /* 換分頁重畫時先放回剛剛的價格，不要閃一下昨天的 */
    if(Date.now()-(memory.at||0)<150000){good=memory.at;apply(memory.quotes)}
    load();
    /* 離開的頁面可能只是被通知頁暫時收起來，接回來要繼續更新，所以不在這裡就只是跳過 */
    return {root:root,tick:function(back){
      if(document.hidden||!root.isConnected)return;
      if(back&&busy)busy=1;       /* 背景時斷掉的請求不會回來，不要等它 */
      var wait=Date.now()-last;if(wait>=(open?60000:600000)||(back&&wait>=5000))load();
    }};
  }
  function all(back){watched.forEach(function(w){var here=w.root.isConnected;w.tick(back||(here&&w.away));w.away=!here})}
  setInterval(function(){all(false)},2000);
  document.addEventListener('visibilitychange',function(){if(!document.hidden)all(true)});
  /* 一般開頁也會發 pageshow，那時第一次請求還在路上，不能當成斷掉的丟掉；只有從快取回來才算 */
  window.addEventListener('pageshow',function(e){if(e.persisted)all(true)});window.addEventListener('online',function(){all(true)});
  return function(root,url){
    if(!root)return;
    watched=watched.filter(function(w){return w.root!==root}).slice(-3);watched.push(watch(root,url));
  };
})();</script>"""
