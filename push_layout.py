"""手機通知的共用排版：鎖定畫面標題只有一行、內文四行，每一行都要能自己看懂、不能斷在半路。"""
import unicodedata

LINE = 16        # 內文一行約放得下的中文字數（用使用者 iPhone 的截圖量的；標題下面還有一行系統加的 from App 名）
TITLE = 14       # 標題是粗體，右邊還有時間
ROWS = 4         # 沒展開時看得到的內文行數


def width(text):
    """以中文字為 1；英數半形約佔 0.55。"""
    return sum(1 if unicodedata.east_asian_width(ch) in "WFA" else .55 for ch in text)


def lines(*bits):
    """放得下就用逗號接成一行，放不下就換行。"""
    out = []
    for bit in filter(None, bits):
        if out and width(f"{out[-1]}，{bit}") <= LINE:
            out[-1] += "，" + bit
        else:
            out.append(bit)
    return "\n".join(out)


def rows(items, unit):
    """一件事一行；超過四行就留前三行，最後一行寫還有幾件。"""
    items = list(items)
    return "\n".join(items if len(items) <= ROWS else items[:ROWS - 1] + [f"還有 {len(items) - ROWS + 1} {unit}"])


def who(names, tail, unit="檔"):
    """標題直接寫股名；放不下就寫「聯發科、旺矽等 5 檔」。"""
    names = list(dict.fromkeys(names))
    for shown in range(len(names), 0, -1):
        title = "、".join(names[:shown]) + (f" {tail}" if shown == len(names) else f"等 {len(names)} {unit}{tail}")
        if width(title) <= TITLE:
            return title
    return f"{len(names)} {unit}持股{tail}" if len(names) > 1 else f"{names[0]} {tail}"
