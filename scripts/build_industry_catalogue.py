"""重抓產業分類，寫到 data/industry_catalogue.json。

兩個來源，名單裡有誰就是誰，這支程式不自己加股票、也不分等級：
- 產業鏈：證交所與櫃買中心的「產業價值鏈資訊平台」(ic.tpex.org.tw)
- 熱門題材：MoneyDJ 理財網的概念股名單

用法：python scripts/build_industry_catalogue.py
任何一頁抓不到或解析不到就中止，舊檔案不動。

data/industry_corrections.json 是逐檔對照公司登記「主要經營業務」後的人工修正，
只動熱門題材，重抓時照樣套用。
data/industry_subthemes.json 是按產業環節整理的細分 (每筆附出處)，一個環節只有一類；
parents 裡的題材改成由底下環節合併，不用 MoneyDJ 的整包名單。
"""
import collections
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parents[1] / "data"
OUTPUT = DATA / "industry_catalogue.json"
CORRECTIONS = DATA / "industry_corrections.json"
SUBTHEMES = DATA / "industry_subthemes.json"
# 產業鏈細項的顯示名稱，讓常用簡稱搜得到。
SEGMENT_NAMES = {"銅箔基板": "銅箔基板 CCL"}
IC = "https://ic.tpex.org.tw/"
MDJ = "https://www.moneydj.com/"
THEME_CATEGORY = "熱門題材"
# 這些是指數成分、基金持股、投資地點或節慶清單，不是產業。
NOT_INDUSTRY = re.compile(r"指數|成分股|基金|台商|台幣|ESG|中元節|新上市|資產股|傳產|會員經濟|碳權")
THEME_NAMES = {"矽光": "矽光子／CPO"}

session = requests.Session()
session.headers["User-Agent"] = "Mozilla/5.0"


def fetch(url, encoding):
    for attempt in range(3):
        try:
            response = session.get(url, timeout=40)
            response.raise_for_status()
            if len(response.content) > 2000:
                return response.content.decode(encoding, "replace")
        except requests.RequestException:
            pass
        time.sleep(2 + attempt * 3)
    raise SystemExit(f"抓不到 {url}")


def official_nodes():
    """回傳 [(產業鏈, 上中下游, 細項 id, 細項名稱, {代號: 名稱}, 網址, 上層名稱)]。"""
    index = fetch(IC, "utf-8")
    chains = sorted(set(re.findall(r"introduce\.php\?ic=([A-Z0-9]+)", index)))
    if len(chains) < 30:
        raise SystemExit(f"產業鏈只找到 {len(chains)} 條，網站可能改版")
    link = re.compile(r'stk_code=(\w{4,6})"[^>]*title="([^"]*)"')
    nodes = []
    for chain in chains:
        url = f"{IC}introduce.php?ic={chain}"
        page = fetch(url, "utf-8")
        title = re.search(r"<title>([^<]*)", page).group(1).split(">")[-1]
        title = re.sub(r"(產業)?(價值)?(鏈)?(簡介)?\s*$", "", title.strip()) or title.strip()
        body = page.split("<noscript>")[0]
        stage = {}
        for segment in re.split(r'(?=class="chain-title-panel")', body):
            head = re.match(r'class="chain-title-panel">([^<]*)', segment)
            if head:
                for node in re.findall(r'id="ic_link_(\w+)"', segment):
                    stage[node] = head.group(1).strip()
        before = len(nodes)
        for part in re.split(r'(?=<div id="companyList_)', body)[1:]:
            parent, name = re.match(r'<div id="companyList_(\w+)" title="([^"]*)"', part).groups()
            part = part.split("<script")[0]
            if "sc_company_" in part:
                names = {key: re.sub(r"\s*\(\d+家\)\s*$", "", html.unescape(text).replace("\xa0", " ").strip())
                         for key, text in re.findall(
                             r'id="sc_link_(\w+)"[^>]*><span>[^<]*</span>&nbsp;([^<]*)', part)}
                for table in re.split(r'(?=<table id="sc_company_)', part)[1:]:
                    key = re.match(r'<table id="sc_company_(\w+)"', table).group(1)
                    nodes.append((title, stage.get(parent, ""), key, names[key],
                                  dict(link.findall(table.split("</table>")[0])), url,
                                  html.unescape(name).strip()))
            else:
                nodes.append((title, stage.get(parent, ""), parent, html.unescape(name).strip(),
                              dict(link.findall(part)), url, ""))
        if len(nodes) == before:
            raise SystemExit(f"{url} 解析不到任何公司名單")
    return nodes


def themes():
    """回傳 [(代號, 題材名稱, {股票代號}, 網址, 名單日期)]。"""
    menu = fetch(MDJ + "Z/ZG/ZGE/ZGE_E_E.djhtm", "cp950")
    options = [(code, name.strip().removesuffix("概念股")) for code, name in
               re.findall(r'<option value="(EH\d+)"[^>]*>([^<\r\n]+)', menu)]
    options = [(code, name) for code, name in options if not NOT_INDUSTRY.search(name)]
    if len(options) < 60:
        raise SystemExit(f"題材只找到 {len(options)} 個，網站可能改版")
    stock = re.compile(r"(?:Link2Stk\('AS(\w+)'|GenLink2stk\('AS(\w+)')")

    def one(option):
        code, name = option
        url = f"{MDJ}z/zg/zge_{code}_1.djhtm"
        page = fetch(url, "cp950")
        day = re.search(r"日期：?\s*([\d/]+)", page)
        return (code, THEME_NAMES.get(name, name), {a or b for a, b in stock.findall(page)},
                url, day.group(1) if day else "")

    with ThreadPoolExecutor(4) as pool:
        result = list(pool.map(one, options))
    empty = [name for _, name, codes, _, _ in result if not codes]
    if len(empty) > len(result) // 10:
        raise SystemExit(f"太多題材沒有股票，網站可能改版：{empty[:10]}")
    return result


def group_id(*parts):
    return "t_" + sha256("|".join(parts).encode()).hexdigest()[:12]


def short(name):
    return re.sub(r"[（(]如.*[）)]$", "", name).strip()


def correct(memberships, stocks, corrections):
    """套用逐檔核對的刪除與補入；名單已經沒有的題材就略過。"""
    removed = {(code, name) for code, names in corrections["remove"].items() for name in names}
    rows = [row for row in memberships
            if row[3] != THEME_CATEGORY or (row[0], row[2]) not in removed]
    gids = {row[2]: row[1] for row in memberships if row[3] == THEME_CATEGORY}
    have = {(row[0], row[2]) for row in rows}
    known = {row[0] for row in stocks}
    for code, names in corrections["add"].items():
        for name in names:
            if code in known and name in gids and (code, name) not in have:
                rows.append([code, gids[name], name, THEME_CATEGORY, "公司登記主要經營業務",
                             f"{IC}company_basic.php?stk_code={code}", corrections["date"]])
    return rows


def add_subthemes(memberships, stocks, subthemes):
    """環節細分排在最前面；父題材的成分改成底下環節的聯集。重跑不會疊加。"""
    day = subthemes["date"]
    known = {row[0] for row in stocks}
    own = {group["name"] for group in subthemes["groups"]}
    parents = {row[2]: row[1] for row in memberships if row[2] in subthemes["parents"]}
    rows = []
    for group in subthemes["groups"]:
        gid = group_id("sub", group["name"])
        rows += [[code, gid, group["name"], group["category"], f"產業環節整理｜{group['name']}",
                  url, day] for code, url in group["members"].items() if code in known]
    for name, children in subthemes["parents"].items():
        links = {}
        for group in subthemes["groups"]:
            if group["name"] in children:
                for code, url in group["members"].items():
                    links.setdefault(code, url)
        gid = parents.get(name) or group_id("theme", name)
        rows += [[code, gid, name, THEME_CATEGORY, f"產業環節整理｜{name}", url, day]
                 for code, url in sorted(links.items()) if code in known]
    replaced = own | set(subthemes["parents"])
    removed = {tuple(pair) for pair in subthemes.get("removals", [])}
    kept = [row for row in memberships
            if row[2] not in replaced and (row[0], row[2]) not in removed]
    # 原有細分漏掉的公司：依公司登記業務補進去。
    present = {(row[0], row[2]) for row in kept}
    existing = {row[2]: (row[1], row[3]) for row in kept if row[3] != THEME_CATEGORY}
    for name, members in subthemes.get("additions", {}).items():
        gid, category = existing[name]
        kept += [[code, gid, name, category, f"產業環節整理｜{name}", url, day]
                 for code, url in sorted(members.items()) if code in known and (code, name) not in present]
    return rows + kept


def build(stocks, nodes, theme_rows, today):
    known = {row[0] for row in stocks}
    same_name = collections.Counter(short(node[3]) for node in nodes)
    same_in_chain = collections.Counter((node[0], short(node[3])) for node in nodes)
    memberships = []
    names = []
    for chain, stage, _key, raw_name, _members, _url, _parent in nodes:
        name = SEGMENT_NAMES.get(short(raw_name), short(raw_name))
        if same_name[name] > 1 or name.startswith("其他"):
            name = f"{chain}－{name}"
        if same_in_chain[chain, short(raw_name)] > 1 and stage:
            name += f"（{stage}）"
        names.append(name)
    repeated = collections.Counter(names)
    for (chain, stage, key, raw_name, members, url, parent), name in zip(nodes, names):
        if repeated[name] > 1 and parent:
            name = f"{chain}－{short(parent)}－{short(raw_name)}"
        gid = group_id("chain", key)
        source = f"產業價值鏈資訊平台｜{chain}{'｜' + stage if stage else ''}"
        memberships += [[code, gid, name, chain, source, url, today]
                        for code in sorted(members) if code in known]
    for code, name, members, url, day in theme_rows:
        gid = group_id("theme", code)
        if name in repeated:  # 和產業鏈細項同名
            name += "題材"
        source = f"MoneyDJ 概念股｜{name}" + (f"｜名單日期 {day}" if day else "")
        memberships += [[stock, gid, name, THEME_CATEGORY, source, url, today]
                        for stock in sorted(members) if stock in known]
    owners = {}
    for row in memberships:
        if owners.setdefault(row[2], row[1]) != row[1]:
            raise SystemExit(f"兩個分類同名：{row[2]}")
    return {"version": f"{today}-official", "stocks": stocks, "memberships": memberships}


def main():
    stocks = json.loads(OUTPUT.read_text(encoding="utf-8"))["stocks"]
    result = build(stocks, official_nodes(), themes(), date.today().isoformat())
    result["memberships"] = correct(result["memberships"], stocks,
                                    json.loads(CORRECTIONS.read_text(encoding="utf-8")))
    result["memberships"] = add_subthemes(result["memberships"], stocks,
                                          json.loads(SUBTHEMES.read_text(encoding="utf-8")))
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n",
                      encoding="utf-8")
    groups = {row[1] for row in result["memberships"]}
    tagged = {row[0] for row in result["memberships"]}
    print(f"{len(groups)} 個分類，{len(result['memberships'])} 筆，{len(tagged)}/{len(stocks)} 檔有細分類")


if __name__ == "__main__":
    main()
