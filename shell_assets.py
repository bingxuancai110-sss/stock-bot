"""每一頁都一樣的樣式和腳本：從頁面外框拿出來，改成瀏覽器可以一直留著的檔案。

外框原本有四十多萬字是每頁都相同的樣式和腳本，每次打開 App 都整包重送。
page_shell 用 <!--shell:css:名稱--> … <!--/shell--> 把它們圈起來，這裡換成帶內容代碼的
連結；內容一改，代碼跟著變，手機就會拿新的，不用人工加版本號。
"""
import gzip
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

START, END = "<!--shell:", "<!--/shell-->"
STATIC_ROOT = Path(__file__).resolve().parent / "static"
_TYPES = {"css": "text/css; charset=utf-8", "js": "application/javascript; charset=utf-8"}
_TAGS = re.compile(r"</?(?:style|script)\b[^>]*>")
_ready = {}


def link_shell_blocks(page):
    """把圈起來的區塊換成連結；沒有圈的內容一個字都不動。"""
    out, at = [], 0
    while True:
        start = page.find(START, at)
        if start < 0:
            out.append(page[at:])
            return "".join(out)
        label = page.index("-->", start)
        end = page.index(END, label)
        kind, name = page[start + len(START):label].split(":")
        block = page[label + 3:end]
        version = hashlib.sha1(block.encode("utf-8")).hexdigest()[:10]
        if _ready.get(f"{name}.{kind}", ("",))[0] != version:
            body = _TAGS.sub("\n", block).encode("utf-8")
            _ready[f"{name}.{kind}"] = (version, gzip.compress(body, 6, mtime=0))
        source = f"/assets/shell-{name}.{kind}?v={version}"
        out += [page[at:start], f'<link rel="stylesheet" href="{source}">' if kind == "css"
                else f'<script src="{source}"></script>']
        at = end + len(END)


def shell_asset(filename):
    """(版本, 壓縮後內容, 類型)；還沒有人開過頁面就回 None。"""
    found = _ready.get(filename)
    return found and (*found, _TYPES[filename.rsplit(".", 1)[1]])


@lru_cache(maxsize=None)
def static_hash(path):
    """/static/ 底下樣式和腳本的內容代碼；正式站上檔案不會變，算一次就好。"""
    file = (STATIC_ROOT / path).resolve()
    if file.suffix not in (".js", ".css") or STATIC_ROOT not in file.parents or not file.is_file():
        return None
    return hashlib.sha1(file.read_bytes()).hexdigest()[:8]


@lru_cache(maxsize=1)
def static_manifest():
    """給 Service Worker 的清單：手機上存的檔案跟這裡對得上就直接用，不必再問主機。"""
    files = sorted(p for pattern in ("*.js", "*.css") for p in STATIC_ROOT.rglob(pattern))
    names = [p.relative_to(STATIC_ROOT).as_posix() for p in files]
    return json.dumps({name: static_hash(name) for name in names if name != "sw.js"}, separators=(",", ":"))
