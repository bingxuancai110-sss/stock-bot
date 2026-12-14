"""Versioned concept catalogue and analytics over shared, completed market snapshots."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from hashlib import sha256
import csv
import json
from math import isfinite, prod
from pathlib import Path
import re

DATA = Path(__file__).with_name("data")
WINDOWS = (1, 5, 10, 20, 60)
ARCHIVE_PREFIX = "industry-map:close:v1:"
ROSTER_KEY = "industry-map:official-roster:v1"
STATES = {
    "candidate_unverified": "初步分類",
    "business_draft_unverified": "初步分類",
    "watch_unverified": "待驗證",
    "production_verified": "已驗證",
}
QUADRANTS = ("領先", "改善", "轉弱", "落後")
V3_CATEGORY = {
    "asic": "半導體", "biotech": "生技醫療", "client": "供應鏈觀察",
    "cooling": "AI基礎建設", "defense": "國防航太", "ev": "汽車與移動", "fab": "半導體",
    "grid": "能源與電網", "leo": "高速光網通", "machine": "機器人與工業",
    "memory": "記憶體儲存", "optical": "高速光網通", "passive": "被動與機電元件",
    "pcb": "PCB電子材料", "power": "AI基礎建設", "robot": "機器人與工業",
    "semi": "半導體", "server": "AI基礎建設", "software": "AI軟體與消費電子",
    "test": "半導體", "theme": "其他新興",
    "5g": "高速光網通", "datacenter": "AI基礎建設", "litho": "半導體",
    "network": "高速光網通", "optics": "高速光網通", "packaging": "半導體",
    "substrate": "PCB電子材料", "thermal": "AI基礎建設",
}
V3_EXCLUDED = {
    "excluded", "excluded_indirect", "excluded_insufficient_evidence",
    "excluded_no_theme_product_evidence", "excluded_scope_mismatch",
}
V3_IMPORTED_AT = "2026-12-12"
V3_DISTINCT_TOPIC_IDS = {
    ("leo.supply", "低軌衛星／衛星通訊供應鏈"): "leo.supply.orbit",
    ("software.game", "遊戲開發／線上娛樂內容"): "software.game.development",
    ("leisure.hotel", "飯店／住宿／旅館服務"): "leisure.hotel.lodging",
}
# This former V3 label is absent from the replacement and also exists in V2.
V3_RETIRED_LABELS = {"人形機器人"}
V3_HTTPS_SOURCE = re.compile(r"""https://[^\s；，、。｜【】<>"']+""")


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
    def __init__(self, raw, roster=None, edits=()):
        change_sig = sha256(json.dumps(edits, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8]
        self.version = raw["version"] + ("+" + change_sig if edits else "")
        self.review = tuple(raw["review"])
        self.stocks = {code: (name, market, industry)
                       for code, name, market, industry in raw["stocks"]}
        if roster:
            self.stocks = {code: tuple(values[:3]) for code, values in roster.items()}
        self.groups = {}
        self.group_aliases = {}
        self.group_alias_names = defaultdict(set)
        self.v3_groups = set()
        self.stock_tags = defaultdict(list)
        self.rank_eligible = {}
        self.reasons = {}
        self.official_codes = set(self.stocks)
        edges = {(item[0], item[1]): item[2:] for item in raw["memberships"]}
        for edit in edits:
            action = edit["action"]
            if action == "alias":
                target = edit["theme_id"]
                self.group_alias_names[target].add(edit["name"].casefold())
                self.group_aliases.update((key, target) for key in edit["legacy_ids"])
            elif action == "merge":
                source, target = edit["from"], edit["to"]
                names = {key[1]: value[:2] for key, value in edges.items()}
                if source == target or source not in names or target not in names:
                    raise ValueError("invalid concept merge")
                for (code, group), edge in list(edges.items()):
                    if group == source:
                        edges.setdefault((code, target), [*names[target], *edge[2:]])
                        del edges[code, source]
            elif action == "rename":
                key = edit["theme_id"]
                targets = [item for item in edges if item[1] == key]
                if not targets:
                    raise ValueError("unknown concept ID")
                for item in targets:
                    edges[item] = [edit["theme"], edit["category"], *edges[item][2:]]
            elif action == "remove":
                key = edit["theme_id"]
                for item in list(edges):
                    if item[1] == key and ("ticker" not in edit or item[0] == edit["ticker"]):
                        del edges[item]
            elif action == "upsert":
                code, key = edit["ticker"], edit["theme_id"]
                if edit.get("v3"):
                    self.v3_groups.add(key)
                status = edit["status"]
                evidence, verified_at = edit.get("evidence_url", ""), edit.get("verified_at", "")
                if (status not in STATES or len(key) != 14 or not key.startswith("t_")
                        or any(c not in "0123456789abcdef" for c in key[2:])):
                    raise ValueError("invalid concept membership")
                if status == "production_verified":
                    date.fromisoformat(verified_at)
                    if not evidence.startswith("https://"):
                        raise ValueError("verified membership requires source and verification date")
                rank_eligible = edit.get("rank_eligible", True)
                if not isinstance(rank_eligible, bool):
                    raise ValueError("rank eligibility must be boolean")
                if code not in self.stocks and edit.get("company_name"):
                    self.stocks[code] = (edit["company_name"], "題材名冊", "產業分類待確認")
                edges[code, key] = [edit["theme"], edit["category"], status,
                                    edit["source"], evidence, verified_at, rank_eligible,
                                    edit.get("reason", "")]
            else:
                raise ValueError("unknown concept edit")
        for code in self.official_codes:
            _, _, label = self.stocks[code]
            key = industry_id(label)
            self.groups.setdefault(key, Group(label, label, "industry", {})).members[code] = None
        for (code, key), values in edges.items():
            if code not in self.stocks:
                continue
            name, category, status, source, evidence, checked = values[:6]
            rank_eligible = values[6] if len(values) > 6 else True
            reason = values[7] if len(values) > 7 else ""
            group = self.groups.setdefault(key, Group(name, category, "concept", {}))
            if (name, category) != (group.name, group.category):
                # The import can contain source categories that differ for a shared
                # concept. Group identity is the stable ID and the exact theme name.
                if group.name != name:
                    raise ValueError("one concept ID has multiple names")
            group.members[code] = (status, source, evidence, checked)
            if not rank_eligible:
                self.rank_eligible[code, key] = False
            if reason:
                self.reasons[code, key] = reason
            self.stock_tags[code].append((key, name, status))
        self.pending = sorted(set(self.stocks) - self.stock_tags.keys())

    def codes(self, keys, mode):
        result = set()
        for key in keys:
            group = self.groups[key]
            result.update(code for code, edge in group.members.items()
                          if self.rank_eligible.get((code, key), True) and (
                              edge is None or edge[0] == "production_verified" or (
                                  mode == "candidate" and edge[0] != "watch_unverified")))
        return result


@lru_cache(maxsize=1)
def catalogue_source():
    return json.loads((DATA / "industry_concepts_v2.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def base_catalogue():
    return Catalogue(catalogue_source(), edits=catalogue_edits())


def catalogue_edits():
    """Apply reviewed maintainer edits, then the authoritative V3 topic rows."""
    override = DATA / "industry_concept_edits.json"
    edits = json.loads(override.read_text(encoding="utf-8-sig")) if override.exists() else []
    path = DATA / "industry_concepts_v3.csv"
    if not path.exists():
        return edits

    raw = catalogue_source()
    existing_by_name = {}
    for item in raw["memberships"]:
        existing_by_name.setdefault(item[2], set()).add(item[1])
    overrides_by_name = {}
    for edit in edits:
        if edit["action"] in {"upsert", "rename"}:
            overrides_by_name.setdefault(edit["theme"], set()).add(edit["theme_id"])
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    # Preserve established links when the source reuses an ID for a distinct label.
    for row in rows:
        topic = row["題材ID"].strip()
        row["題材ID"] = V3_DISTINCT_TOPIC_IDS.get((topic, row["題材名稱"].strip()), topic)
    topic_ids = {}
    topic_names = {}
    categories_by_name = defaultdict(set)
    for row in rows:
        topic, name = row["題材ID"].strip(), row["題材名稱"].strip()
        topic_ids.setdefault(topic, set()).add(name)
        topic_names.setdefault(name, set()).add(topic)
        category = (row.get("上層產業") or "").strip()
        if category:
            categories_by_name[name].add(category)
    if any(len(names) != 1 for names in topic_ids.values()):
        raise ValueError("A V3 concept ID must have one name")
    if any(len(categories) > 1 for categories in categories_by_name.values()):
        raise ValueError("A V3 concept must have one parent category")
    memberships = {(row["題材名稱"].strip(), row["股票代號"].strip()) for row in rows}
    if len(memberships) != len(rows):
        raise ValueError("Duplicate stock membership for a V3 concept")

    consolidation_path = DATA / "industry_concept_consolidation.json"
    consolidation = (json.loads(consolidation_path.read_text(encoding="utf-8"))
                     if consolidation_path.exists() else [])
    retired_names = V3_RETIRED_LABELS | {item["from"] for item in consolidation}
    for name in sorted(retired_names - topic_names.keys()):
        for key in sorted(existing_by_name.get(name, set()) | overrides_by_name.get(name, set())):
            edits.append({"action": "remove", "theme_id": key})

    # The V3 list is complete for these exact labels, so replace stale rows for
    # matching catalogue groups rather than showing a duplicate or obsolete list.
    v3_to_key = {}
    keys_by_name = {}
    for name, ids in topic_names.items():
        old_ids = existing_by_name.get(name, set())
        if len(old_ids) > 1:
            raise ValueError("V3 concept name maps to multiple existing IDs")
        # Retain established theme.* IDs when the source adds another ID for the same label.
        topic = min(ids, key=lambda value: (not value.startswith("theme."), value))
        key = next(iter(old_ids)) if old_ids else "t_" + sha256(topic.encode()).hexdigest()[:12]
        keys_by_name[name] = key
        category = V3_CATEGORY.get(topic.partition(".")[0], "其他新興")
        category = next(iter(categories_by_name[name]), category)
        for alias in ids:
            v3_to_key[alias] = key, category
        for old_key in sorted(old_ids | overrides_by_name.get(name, set())):
            edits.append({"action": "remove", "theme_id": old_key})

    for row in rows:
        topic = row["題材ID"].strip()
        name = row["題材名稱"].strip()
        code = row["股票代號"].strip()
        judgement = row["查核判定"].strip()
        grade = row["證據級別"].strip()
        eligibility = row["排名資格"].strip() == "是"
        if judgement in V3_EXCLUDED:
            continue

        source_text = row["來源"].strip()
        match = V3_HTTPS_SOURCE.search(source_text)
        source_url = match.group() if match else ""
        if grade in {"P", "W", "U"} and not eligibility:
            status = "watch_unverified"
        elif judgement == "verified_in_scope" and source_url:
            status = "production_verified"
        elif judgement == "promote_candidate" or (judgement == "verified_in_scope" and eligibility):
            status = "candidate_unverified"
        else:
            status = "watch_unverified"
        key, category = v3_to_key[topic]
        source = f"V3｜證據 {grade}｜{judgement}"
        if source_text and source_text != source_url:
            source += f"｜原始來源 {source_text}"
        notes = []
        for column in ("公司關聯角色", "資料覆核狀態", "排名狀態"):
            value = (row.get(column) or "").strip()
            if value:
                notes.append(f"{column}：{value}")
        reason = "。".join([*notes, row["判定理由"].strip()])
        checked = (row.get("查核日期") or "").strip()
        edit = {
            "action": "upsert", "ticker": code, "theme_id": key,
            "theme": name, "category": category, "status": status,
            "source": source, "evidence_url": source_url,
            "verified_at": (checked if checked and checked != "未標註" else V3_IMPORTED_AT)
                           if status == "production_verified" else "",
            "rank_eligible": eligibility, "reason": reason,
            "company_name": row["公司名稱"].strip(),
            "v3": True,
        }
        edits.append(edit)

    for item in consolidation:
        name, target = item["from"], keys_by_name.get(item["to"])
        if not target or name in keys_by_name:
            continue
        legacy_ids = (set(item["legacy_ids"]) | existing_by_name.get(name, set())
                      | overrides_by_name.get(name, set()))
        edits.append({"action": "alias", "name": name, "theme_id": target,
                      "legacy_ids": sorted(legacy_ids)})
    return edits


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
    """Rank verified fine-grained concepts from two completed daily snapshots."""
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
        if catalogue.v3_groups and key not in catalogue.v3_groups:
            continue
        members = catalogue.codes([key], "verified")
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
