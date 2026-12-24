"""體檢頁「崩盤重播」：把 2020 疫情、2022 空頭當時每天的漲跌，套在現在的持股上。

歷史不會再變，所以整理成一個檔案 (data/crash_history.bin)，不連網也不讀資料庫。
日收盤來自 Yahoo，除權息與減資用證交所、櫃買中心公告的參考價校正，再拿起點、低點、
終點的官方收盤核對；對不上的不收。配息都算在內，大盤用報酬指數。

檔案格式：4 位元組標頭長度、JSON 標頭、每檔一列 uint16（相對起點 × 2000）。
"""
from array import array
from functools import lru_cache
import json
from pathlib import Path
import struct
import sys

from risk_check import etf_group

PATH = Path(__file__).resolve().parent / "data" / "crash_history.bin"
SCALE = 2000
MIN_PEERS = 5  # 同業太少就改用大盤

# 圖上的事件只放查得到日期的大事；日期是台股反應的那一天
SCENES = (
    {"key": "2020", "title": "2020 疫情", "notes": (
        ("2020-01-14", "疫情前的高點"), ("2020-01-30", "年後開盤，大盤一天跌 5.8%"), ("2020-03-09", "油價崩跌，全球股市重挫"),
        ("2020-03-12", "世衛宣布全球大流行"), ("2020-03-19", "大盤跌到最低"),
        ("2020-03-20", "國安基金進場"), ("2020-03-24", "美國宣布無限量印鈔救市"), ("2020-07-06", "大盤漲回原點"))},
    {"key": "2022", "title": "2022 空頭", "notes": (
        ("2022-01-04", "大盤的高點"), ("2022-02-24", "俄羅斯攻打烏克蘭"), ("2022-03-17", "美國開始升息"),
        ("2022-06-16", "美國一次升息 3 碼"), ("2022-07-13", "國安基金進場"), ("2022-08-03", "台海情勢緊張"),
        ("2022-10-11", "美國限制晶片出口，大盤跌 4.4%"), ("2022-10-25", "大盤跌到最低"),
        ("2023-05-26", "AI 股帶頭大漲"), ("2023-07-14", "大盤漲回原點"))},
)


@lru_cache(maxsize=1)
def _head():
    with open(PATH, "rb") as file:
        size = struct.unpack("<I", file.read(4))[0]
        windows = json.loads(file.read(size))["windows"]
    for window in windows:
        window["at"] = {code: i for i, code in enumerate(window.pop("codes"))}
        window["offset"] += 4 + size
    return windows


def _line(file, window, code):
    width = len(window["days"])
    file.seek(window["offset"] + window["at"][code] * width * 2)
    row = array("H")
    row.frombytes(file.read(width * 2))
    if sys.byteorder == "big":
        row.byteswap()
    return [value / SCALE for value in row]


def _middle(file, window, codes):
    """一群股票每天的中位數。"""
    out = []
    for values in zip(*(_line(file, window, code) for code in codes)):
        values, half = sorted(values), len(values) // 2
        out.append(values[half] if len(values) % 2 else (values[half - 1] + values[half]) / 2)
    return out


def _stand_in(file, window, code, group, groups):
    """當時沒有這一檔時，用誰代替：回 (說明, 走勢)。"""
    kind = etf_group(code)
    twin = {"槓桿 ETF": "00631L", "反向 ETF": "00632R"}.get(kind)
    if twin in window["at"]:
        return ("台灣 50 正 2" if kind == "槓桿 ETF" else "台灣 50 反 1"), _line(file, window, twin)
    if kind == "債券 ETF":
        peers, name = [c for c in window["at"] if etf_group(c) == kind], "一般債券 ETF"
    elif kind or not group or group == "未分類":
        return "大盤", list(window["market"])
    else:
        peers, name = [c for c in window["at"] if groups.get(c) == group and not etf_group(c)], f"一般{group}股"
    if len(peers) < MIN_PEERS:
        return "大盤", list(window["market"])
    return name, _middle(file, window, peers)


def replay(holdings, groups):
    """holdings: [{code, group}]；groups: {代號: 產業短名}。回傳兩段歷史，走勢是起點的千分之幾。"""
    scenes = []
    with open(PATH, "rb") as file:
        for scene, window in zip(SCENES, _head()):
            made, rows = {}, []
            for item in holdings:
                code, group = item["code"], item.get("group")
                if code in window["at"]:
                    how, line = None, _line(file, window, code)
                else:
                    key = (etf_group(code), group)
                    if key not in made:
                        made[key] = _stand_in(file, window, code, group, groups)
                    how, line = made[key]
                rows.append({"code": code, "how": how, "p": [round(v * 1000) for v in line]})
            scenes.append({"key": scene["key"], "title": scene["title"], "notes": scene["notes"],
                           "d": window["days"], "m": [round(v * 1000) for v in window["market"]], "rows": rows})
    return scenes
