"""漲停、跌停判斷：由現價和漲跌幅回推昨收，再照交易所的升降單位算出當天的漲跌停價。"""
from math import ceil, floor

_TICKS = ((10, .01), (50, .05), (100, .1), (500, .5), (1000, 1), (float("inf"), 5))


def _tick(price):
    return next(step for top, step in _TICKS if price < top)


def state(price, pct, code=""):
    """'up' 漲停、'down' 跌停、'' 都不是。ETF 有的沒有漲跌幅限制、單位也不同，不推算。"""
    if price is None or pct is None or str(code).startswith("00") or not 8 < abs(pct) < 10.01 or price <= 0:
        return ""
    prev = price / (1 + pct / 100)
    prev = round(prev / _tick(prev)) * _tick(prev)
    raw = prev * (1.1 if pct > 0 else .9)
    step = _tick(raw)
    limit = (floor(raw / step + 1e-6) if pct > 0 else ceil(raw / step - 1e-6)) * step
    return ("up" if pct > 0 else "down") if abs(price - limit) < step / 2 else ""


# 瀏覽器裡重畫的地方用同一套算法
JS = """<script>window.sbLimit=function(price,pct,code){price=Number(price);pct=Number(pct);var a=Math.abs(pct);
if(!(price>0)||!(a>8&&a<10.01)||String(code||'').slice(0,2)==='00')return '';
function tick(p){return p<10?.01:p<50?.05:p<100?.1:p<500?.5:p<1000?1:5}
var prev=price/(1+pct/100);prev=Math.round(prev/tick(prev))*tick(prev);var raw=prev*(pct>0?1.1:.9),step=tick(raw);
var limit=(pct>0?Math.floor(raw/step+1e-6):Math.ceil(raw/step-1e-6))*step;return Math.abs(price-limit)<step/2?(pct>0?'up':'down'):'';};</script>"""
