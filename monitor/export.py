"""Derive adjacent-session estimates and write an atomic browser snapshot."""

import json
import os
import tempfile
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import isfinite
from pathlib import Path

from .comparison import export_aums
from .database import trading_sessions
from .exposure import calculate
from .sources import GROUPS, INDEXES, utc_now

FLOW_METHOD = "exchange_share_delta_times_previous_session_unit_nav"


def detect_split(previous, current):
    event = current["event"]
    return ("拆分" in event or "折算" in event or "合并" in event
            or not 0.8 <= current["nav"] / previous["nav"] <= 1.2)


def estimate(current_shares, prior_shares, current_nav, prior_nav, split_ratio=None):
    aum = (round(current_shares["units"] * current_nav["nav"], 2)
           if current_shares and current_nav else None)
    prior_aum = (round(prior_shares["units"] * prior_nav["nav"], 2)
                 if prior_shares and prior_nav else None)
    if not all((current_shares, prior_shares, current_nav, prior_nav)):
        return [None, None, prior_aum, aum, "missing_input"]
    if detect_split(prior_nav, current_nav) and split_ratio is None:
        return [None, None, prior_aum, aum, "unverified_share_conversion"]
    ratio = Decimal(str(split_ratio)) if split_ratio is not None else Decimal(1)
    if not ratio.is_finite() or ratio <= 0:
        return [None, None, prior_aum, aum, "unverified_share_conversion"]
    previous_units = Decimal(prior_shares["units"]) * ratio
    delta = Decimal(current_shares["units"]) - previous_units
    if delta != delta.to_integral_value():
        return [None, None, prior_aum, aum, "unverified_share_conversion"]
    comparable_nav = Decimal(str(prior_nav["nav"])) / ratio
    return [float(round(delta * comparable_nav, 2)), int(delta), prior_aum, aum,
            "estimated" if ratio == 1 else "confirmed_split_adjusted"]


def active(fund, day):
    return day >= fund.get("listed_on", "") and (
        not fund.get("ended_on") or day <= fund["ended_on"]
    )


def convert(db, funds, start, end):
    records = {name: {(row["day"], row["code"]): row for row in db.execute(f"SELECT * FROM {name}")}
               for name in ("shares", "nav", "quotes", "index_caps")}
    all_days = trading_sessions(db, end)
    if len(all_days) < 2:
        raise RuntimeError("need at least two verified adjacent sessions")
    first = next((i for i, day in enumerate(all_days) if day >= start), len(all_days))
    first = max(1, first)
    days = all_days[first:]
    if not days:
        raise RuntimeError("no sessions in export range")
    sources = {}

    def provenance(row):
        if row is None:
            return None
        url = row["source"]
        if url not in sources:
            sources[url] = len(sources)
        return [sources[url], row["retrieved_at"], row["published_at"]]

    flows = {fund["code"]: [] for fund in funds}
    share_levels = {code: [] for code in flows}
    quotes = {code: [] for code in INDEXES.values()}
    comparison = export_aums(db, days, records, set(flows))
    caps = {code: [] for code in comparison["indexes"]}
    for i, day in enumerate(days, first):
        previous = all_days[i - 1]
        for fund in funds:
            code = fund["code"]
            shares, nav = records["shares"], records["nav"]
            current_shares, previous_shares = shares.get((day, code)), shares.get((previous, code))
            current_nav, previous_nav = nav.get((day, code)), nav.get((previous, code))
            current_member = active(fund, day)
            share_levels[code].append(
                current_shares["units"] if current_member and current_shares else None
            )
            metrics = (
                estimate(current_shares, previous_shares, current_nav, previous_nav,
                         fund.get("share_conversions", {}).get(day))
                if current_member and active(fund, previous)
                else [None, None, None, None, "outside_membership"]
            )
            flows[code].append(metrics + [provenance(row) for row in
                (current_shares, previous_shares, current_nav, previous_nav)])
        for code in INDEXES.values():
            row = records["quotes"].get((day, code))
            close = row["close"] if row and isfinite(row["close"]) and row["close"] > 0 else None
            quotes[code].append([close, provenance(row)])
        for code, values in caps.items():
            cap = records["index_caps"].get((day, code))
            values.append([cap["total_cny"], provenance(cap)]
                          if cap and cap["report_close"] == quotes[code][-1][0] else None)
    baselines = {}
    for code in INDEXES.values():
        row = records["quotes"].get((all_days[first - 1], code))
        baselines[code] = row["close"] if row and row["close"] > 0 else None
    weights = defaultdict(lambda: defaultdict(list))
    oldest = (date.fromisoformat(days[0]) - timedelta(days=220)).isoformat()
    for row in db.execute("SELECT * FROM weight_sets WHERE as_of >= ? ORDER BY as_of", (oldest,)):
        weights[row["fund_code"]][row["kind"]].append({
            "asOf": row["as_of"], "published": row["disclosure_date"],
            "source": row["source"], "disclosure": row["disclosure_source"],
            "retrievedAt": row["retrieved_at"], "rows": json.loads(row["weights"]),
        })
    latest_audit = db.execute("SELECT MAX(run_at) FROM audits WHERE feed != 'weights'").fetchone()[0]
    last_fresh = [i for i in range(len(days)) if any(
        entries[i][0] is not None for entries in flows.values()
    )]
    if not last_fresh:
        raise RuntimeError("no verified ETF flows to publish")
    latest = max(last_fresh)
    coverage = Counter(entries[latest][4] for entries in flows.values())
    print(f"Flow history {days[min(last_fresh)]} to {days[latest]}; latest coverage {dict(coverage)}")
    return {
        "schema": 1, "builtAt": utc_now(), "checkedAt": latest_audit, "latest": latest,
        "latestIndex": len(days) - 1, "days": days, "previousDate": all_days[first - 1],
        "funds": funds, "groups": GROUPS, "indexes": INDEXES, "sources": list(sources),
        "flows": flows, "shareLevels": share_levels, "quotes": quotes, "baseline": baselines,
        "indexMarketCaps": caps, "comparison": comparison,
        "exposure": calculate(days, flows, funds, weights, GROUPS),
        "denominators": {}, "method": FLOW_METHOD, "coverage": dict(coverage),
    }


def publish(db, path, start, end, *, allow_stale=False):
    from .update import universe

    snapshot = convert(db, universe(), start, end)
    latest, last = snapshot["latest"], snapshot["latestIndex"]
    found = sum(rows[latest][0] is not None for rows in snapshot["flows"].values())
    if not allow_stale and (latest != last or found == 0 or
                            (date.fromisoformat(end) - date.fromisoformat(snapshot["days"][last])).days > 10):
        raise RuntimeError("latest session has no verified ETF flows; keep the prior deployment")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as dest:
        json.dump(snapshot, dest, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    os.replace(dest.name, path)
    return snapshot
