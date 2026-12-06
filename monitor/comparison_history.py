"""Build the separately loaded archive used by the five- and fifteen-year comparison."""

import csv
import gzip
import json
from collections import defaultdict
from math import isfinite
from pathlib import Path

SEED = Path(__file__).resolve().parents[1] / "data/comparison-history.json.gz"
SIZE_ARCHIVE = SEED.with_name("monitored-etf-history.csv.gz")


def load_sizes(data):
    """Keep the backfill scoped to the original, verified list of monitored ETFs."""
    index_by_code = {fund["code"]: data.get("groups", {}).get(fund["group"]) for fund in data.get("funds", [])}
    output = defaultdict(list)
    if SIZE_ARCHIVE.is_file():
        with gzip.open(SIZE_ARCHIVE, "rt", encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if index := index_by_code.get(row["fund_code"]):
                    output[index].append(row)
    return output


def build_history(data, previous=None):
    with gzip.open(SEED, "rt", encoding="utf-8") as stream:
        seed = json.load(stream)
    prior = (previous or {}).get("comparisonHistory", data.get("comparisonHistory", {}))
    through = data["days"][data["latest"]]
    comparison = data.get("comparison", {})
    extra_aum = comparison.get("aum", {})
    archived_sizes = load_sizes(data)
    output = {}
    for index, initial in seed.items():
        old = prior.get(index, {})
        quotes = dict(initial["quotes"])
        quotes.update(old.get("quotes", ()))
        snapshots = {**initial.get("snapshots", {}), **old.get("snapshots", {})}
        catalog = comparison.get("indexes", {}).get(index, {})
        listed = {fund["code"]: fund["listed_on"] for fund in data.get("funds", [])
                  if data.get("groups", {}).get(fund["group"]) == index}
        seeded_days = set()
        for row in archived_sizes[index]:
            day, code = row["date"], row["fund_code"]
            if day not in quotes or not listed[code] <= day < data["days"][0]:
                continue
            value = float(row["aum_cny"])
            if not isfinite(value) or value <= 0:
                raise ValueError(f"invalid archived ETF scale for {code} on {day}")
            if day not in seeded_days:
                prior_snapshot = snapshots.get(day, {"members": []})
                snapshots[day] = {**prior_snapshot, "aums": dict(prior_snapshot.get("aums", {})),
                                  "aumSources": dict(prior_snapshot.get("aumSources", {})),
                                  "monthlyAum": list(prior_snapshot.get("monthlyAum", []))}
                seeded_days.add(day)
            snapshot = snapshots[day]
            snapshot["aums"][code] = value
            snapshot["aumSources"][code] = [row["share_url"], row["nav_url"]]
            monthly = snapshot["monthlyAum"]
            if code in monthly:
                monthly.remove(code)
            if row["frequency"] == "monthly":
                monthly.append(code)
        cap_rows = data.get("indexMarketCaps", {}).get(index, [])
        for i, (day, (price, _)) in enumerate(zip(data["days"], data["quotes"][index])):
            if day > through:
                break
            if price is None:
                continue
            old_snapshot = snapshots.get(day, {}) if quotes.get(day) == price else {}
            quotes[day] = price
            cap, cap_provenance = cap_rows[i] if i < len(cap_rows) and cap_rows[i] else (None, None)
            funds = [fund["code"] for fund in catalog.get("funds", [])
                     if day >= fund.get("listed_on", "") and day <= fund.get("ended_on", "9999-12-31")]
            aums = {}
            for code in funds:
                if code in data["flows"]:
                    amount = data["flows"][code][i][3]
                else:
                    amount = extra_aum[code][i]
                if amount is not None:
                    aums[code] = amount
            cutoff = (catalog.get("checkedAt") or comparison.get("asOf", ""))[:10]
            members = funds if not catalog.get("catalogChanged") or day <= cutoff else []
            snapshot = {"aums": aums, "members": members}
            if cap_provenance:
                snapshot.update(cap=cap, source=data["sources"][cap_provenance[0]])
            elif old_snapshot.get("cap") is not None:
                snapshot.update(cap=old_snapshot["cap"], source=old_snapshot["source"])
            if aums or "cap" in snapshot:
                snapshots[day] = snapshot
            else:
                snapshots.pop(day, None)
        output[index] = {"source": initial["source"], "listed": listed,
                         "quotes": sorted((day, value) for day, value in quotes.items() if day <= through),
                         "snapshots": {day: record for day, record in sorted(snapshots.items()) if day <= through}}
    return output
