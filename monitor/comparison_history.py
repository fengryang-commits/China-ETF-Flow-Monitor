"""Build the separately loaded archive used by the five- and fifteen-year comparison."""

import gzip
import json
from pathlib import Path

SEED = Path(__file__).resolve().parents[1] / "data/comparison-history.json.gz"


def build_history(data, previous=None):
    with gzip.open(SEED, "rt", encoding="utf-8") as stream:
        seed = json.load(stream)
    prior = (previous or {}).get("comparisonHistory", data.get("comparisonHistory", {}))
    through = data["days"][data["latest"]]
    indexes = data.get("comparison", {})
    extra_aum = indexes.get("aum", {})
    output = {}
    for index, initial in seed.items():
        old = prior.get(index, {})
        quotes = dict(initial["quotes"])
        quotes.update(old.get("quotes", ()))
        snapshots = {**initial.get("snapshots", {}), **old.get("snapshots", {})}
        catalog = indexes.get("indexes", {}).get(index, {})
        cap_rows = data.get("indexMarketCaps", {}).get(index, [])
        for i, (day, (price, _)) in enumerate(zip(data["days"], data["quotes"][index])):
            if day > through:
                break
            if price is None:
                continue
            quotes[day] = price
            if i >= len(cap_rows) or cap_rows[i] is None:
                continue
            cap, (source, _, _) = cap_rows[i]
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
            cutoff = (catalog.get("checkedAt") or indexes.get("asOf", ""))[:10]
            members = funds if not catalog.get("catalogChanged") or day <= cutoff else []
            snapshots[day] = {"cap": cap, "source": data["sources"][source], "aums": aums, "members": members}
        output[index] = {"source": initial["source"],
                         "quotes": sorted((day, value) for day, value in quotes.items() if day <= through),
                         "snapshots": {day: record for day, record in sorted(snapshots.items()) if day <= through}}
    return output
