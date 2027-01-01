"""Versioned concept catalogue and analytics over shared, completed market snapshots."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite, prod
from pathlib import Path

DATA = Path(__file__).with_name("data")
WINDOWS = (1, 5, 10, 20, 60)
ARCHIVE_PREFIX = "industry-map:close:v1:"
ROSTER_KEY = "industry-map:official-roster:v1"
QUADRANTS = ("領先", "改善", "轉弱", "落後")
def number(value):
    try:
        value = float(str(value).replace(",", "").replace("%", ""))
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None


def industry_id(label):
    return "i_" + sha256(label.encode()).hexdigest()[:12]


@dataclass
class Group:
    name: str
    category: str
    kind: str
    members: dict


class Catalogue:
    """分類名冊。名單裡的股票就是成分股，沒有「待驗證」或「不排名」這種第二等。"""

    def __init__(self, raw, roster=None):
        self.version = raw["version"]
        self.stocks = {code: (name, market, industry)
                       for code, name, market, industry in raw["stocks"]}
        if roster:
            self.stocks = {code: tuple(values[:3]) for code, values in roster.items()}
        self.groups = {}
        self.stock_tags = defaultdict(list)
        self.official_codes = set(self.stocks)
        for code in self.official_codes:
            _, _, label = self.stocks[code]
            key = industry_id(label)
            self.groups.setdefault(key, Group(label, label, "industry", {})).members[code] = None
        # 檔案裡的順序就是顯示順序：先產業鏈細項，再熱門題材。
        for code, key, name, category, source, url, checked in raw["memberships"]:
            if code not in self.stocks:
                continue
            group = self.groups.setdefault(key, Group(name, category, "concept", {}))
            if code not in group.members:
                group.members[code] = (source, url, checked)
                self.stock_tags[code].append((key, name))
        self.pending = sorted(set(self.stocks) - self.stock_tags.keys())

    def codes(self, keys):
        result = set()
        for key in keys:
            result.update(self.groups[key].members)
        return result


@lru_cache(maxsize=1)
def catalogue_source():
    """scripts/build_industry_catalogue.py 抓回來的分類。"""
    return json.loads((DATA / "industry_catalogue.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def base_catalogue():
    return Catalogue(catalogue_source())


def stock_labels(code):
    """一檔股票的細分與題材：([(分類 id, 名稱)], [(分類 id, 名稱)])。大類另看官方產業別。"""
    catalogue = base_catalogue()
    segments, themes = [], []
    for key, name in catalogue.stock_tags.get(code, ()):
        (themes if catalogue.groups[key].category == "熱門題材" else segments).append((key, name))
    return segments, themes


def pack_market(quotes, *, session, issued):
    """Compact only validated closing observations. All market groups share these rows."""
    packed = {}
    for code, q in quotes.items():
        pct, close = number(q.get("pct")), number(q.get("close"))
        if (str(q.get("close_date")).replace("-", "") != session.replace("-", "")
                or not q.get("close_is_final") or close is None or close <= 0 or pct is None or pct <= -100):
            continue
        packed[code] = [round(pct, 7), close, number(q.get("volume")),
                        number(q.get("turnover")), number(q.get("issued_shares")) or issued.get(code)]
    return packed


def period_metrics(days, codes, window, weight="equal"):
    """One observation per trading session. A missing point excludes the stock."""
    if len(days) < window:
        return {}
    recent = days[-window:]
    current = recent[-1]["quotes"]
    before = days[-window - 1]["quotes"] if len(days) > window else {}
    result = {}
    for code in set(codes).intersection(current):
        observations = [daily["quotes"].get(code) for daily in recent]
        if any(row is None for row in observations):
            continue
        prior = before.get(code)
        cap = prior[1] * prior[4] if prior and prior[4] and prior[1] else None
        if weight == "cap" and not cap:
            continue
        result[code] = {
            "return": 100 * (prod(1 + row[0] / 100 for row in observations) - 1),
            "weight": cap if weight == "cap" else 1,
            "turnover": sum(row[3] for row in observations)
            if all(row[3] is not None for row in observations) else None,
        }
    return result


def optional_sum(values):
    values = [v for v in values if v is not None]
    return sum(values) if values else None


def summarize(members, metrics, benchmark):
    total = len(members)
    sample = [metrics[code] for code in members if code in metrics]
    if not sample:
        return {"count": total, "valid": 0, "return": None, "relative": None,
                "up_ratio": None, "turnover": None, "up": None, "down": None, "flat": None}
    weight = sum(row["weight"] for row in sample)
    change = sum(row["return"] * row["weight"] for row in sample) / weight
    up = sum(row["return"] > 1e-8 for row in sample)
    down = sum(row["return"] < -1e-8 for row in sample)
    return {"count": total, "valid": len(sample), "return": change,
            "relative": change - benchmark if benchmark is not None else None,
            "up": up, "down": down, "flat": len(sample) - up - down,
            "up_ratio": 100 * up / len(sample),
            "turnover": optional_sum(row["turnover"] for row in sample)}


def benchmark_return(days, window):
    if len(days) < window:
        return None
    points = [row.get("benchmark") for row in days[-window:]]
    return 100 * (prod(1 + point / 100 for point in points) - 1) if all(
        isinstance(point, (int, float)) for point in points) else None


def quadrant(relative, momentum):
    if relative is None or momentum is None:
        return None
    return QUADRANTS[(0 if relative >= 0 and momentum >= 0 else
                      1 if momentum >= 0 else 2 if relative >= 0 else 3)]


def daily_industry_rotation(stocks, days):
    """Summarize close-to-close returns and changes in the lead over TAIEX."""
    if len(days) < 2:
        return None
    previous, current = days[-2:]
    if previous["benchmark"] is None or current["benchmark"] is None:
        return None
    groups = {}
    for code, record in stocks.items():
        groups.setdefault(record[2], []).append(code)
    metrics = [period_metrics([day], stocks, 1) for day in (previous, current)]
    changes = []
    returns = []
    for name, codes in groups.items():
        before = summarize(codes, metrics[0], previous["benchmark"])["relative"]
        summary = summarize(codes, metrics[1], current["benchmark"])
        now = summary["relative"]
        if summary["return"] is not None:
            returns.append({"name": name, "return": round(summary["return"], 2)})
        if before is not None and now is not None:
            before, now = round(before, 2) or 0, round(now, 2) or 0
            changes.append({"name": name, "delta": round(now - before, 2), "before": before, "current": now})
    if not changes:
        return None
    better = sorted((row for row in changes if row["delta"] > 0), key=lambda row: (-row["delta"], row["name"]))
    worse = sorted((row for row in changes if row["delta"] < 0), key=lambda row: (row["delta"], row["name"]))
    gainers = sorted((row for row in returns if row["return"] > 0), key=lambda row: (-row["return"], row["name"]))
    losers = sorted((row for row in returns if row["return"] < 0), key=lambda row: (row["return"], row["name"]))
    cross_up = [row for row in better if row["before"] < 0 < row["current"]]
    cross_down = [row for row in worse if row["current"] < 0 < row["before"]]
    return {"day": current["day"], "improving": better[:1], "weakening": worse[:2],
            "gainers": gainers[:3], "losers": losers[:3],
            "cross_up": cross_up[:3], "cross_down": cross_down[:3],
            "cross_up_count": len(cross_up), "cross_down_count": len(cross_down),
            "improving_count": len(better), "weakening_count": len(worse),
            "flat_count": len(changes) - len(better) - len(worse)}


def daily_concept_rotation(catalogue, days, min_valid=3):
    """Rank fine-grained concepts from two completed daily snapshots."""
    if len(days) < 2:
        return None
    previous, current = days[-2:]
    if previous["benchmark"] is None or current["benchmark"] is None:
        return None
    metrics = [period_metrics([day], catalogue.stocks, 1) for day in (previous, current)]
    returns, changes = [], []
    for key, group in catalogue.groups.items():
        if group.kind != "concept":
            continue
        members = catalogue.codes([key])
        if len(members) < min_valid:
            continue
        before = summarize(members, metrics[0], previous["benchmark"])
        now = summarize(members, metrics[1], current["benchmark"])
        if now["valid"] < min_valid or now["return"] is None:
            continue
        returns.append({
            "key": key, "name": group.name, "category": group.category,
            "return": round(now["return"], 2), "relative": round(now["relative"], 2),
            "valid": now["valid"], "count": now["count"], "up": now["up"],
        })
        if before["valid"] < min_valid or before["relative"] is None or now["relative"] is None:
            continue
        before_relative = round(before["relative"], 2) or 0
        current_relative = round(now["relative"], 2) or 0
        changes.append({
            "key": key, "name": group.name, "category": group.category,
            "delta": round(current_relative - before_relative, 2),
            "before": before_relative, "current": current_relative,
            "valid_before": before["valid"], "valid_current": now["valid"],
            "count": now["count"],
        })
    better = sorted((row for row in changes if row["delta"] > 0),
                    key=lambda row: (-row["delta"], row["name"]))
    worse = sorted((row for row in changes if row["delta"] < 0),
                   key=lambda row: (row["delta"], row["name"]))
    gainers = sorted((row for row in returns if row["return"] > 0),
                     key=lambda row: (-row["return"], row["name"]))
    losers = sorted((row for row in returns if row["return"] < 0),
                    key=lambda row: (row["return"], row["name"]))
    cross_up = [row for row in better if row["before"] < 0 < row["current"]]
    cross_down = [row for row in worse if row["current"] < 0 < row["before"]]
    return {
        "day": current["day"], "min_valid": min_valid,
        "benchmark": current["benchmark"],
        "outperforming_count": sum(row["relative"] > 0 for row in returns),
        "sampled_count": len(returns), "compared_count": len(changes),
        "gainers": gainers[:3], "losers": losers[:3],
        "cross_up": cross_up[:3], "cross_down": cross_down[:3],
        "cross_up_count": len(cross_up), "cross_down_count": len(cross_down),
        "improving_count": len(better), "weakening_count": len(worse),
        "flat_count": len(changes) - len(better) - len(worse),
    }


def contiguous_days(rows, trading_day):
    """Stop at a missing whole-trading-day snapshot; never shrink a return window."""
    rows = {str(day): payload for day, payload in rows}
    if not rows:
        return []
    latest = date.fromisoformat(max(rows))
    picked = []
    while len(picked) < 70:
        if trading_day(latest):
            row = rows.get(latest.isoformat())
            if row is None:
                break
            picked.append(row)
        latest -= timedelta(days=1)
    return list(reversed(picked))


def stock_volume_ratio(days, code):
    """Compare a completed session with the previous 20 completed sessions."""
    if len(days) < 21 or any(day.get("intraday") for day in days[-21:]):
        return None
    quotes = [day["quotes"].get(code) for day in days[-21:]]
    volumes = [quote[2] if quote else None for quote in quotes]
    if any(volume is None or volume < 0 for volume in volumes):
        return None
    baseline = sum(volumes[:-1])
    return 20 * volumes[-1] / baseline if baseline > 0 else None


def stock_indicators(days, code):
    if not days or code not in days[-1]["quotes"]:
        return {}
    points = [row["quotes"].get(code) for row in days]
    last = points[-1]
    result = {}
    for n in (5, 20, 60):
        sample = points[-n:]
        if len(sample) == n and all(sample):
            # Rebuild an adjusted price series anchored at the latest close,
            # using the daily exchange reference-return chain.
            value, values = last[1], [last[1]]
            for item in reversed(sample[1:]):
                value /= 1 + item[0] / 100
                values.append(value)
            result[n] = last[1] > sum(values) / n
    volume_ratio = stock_volume_ratio(days, code)
    if volume_ratio is not None:
        result["volume_ratio"] = volume_ratio
    return result
