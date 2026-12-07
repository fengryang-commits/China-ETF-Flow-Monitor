"""Prepare a portable static site, and optionally check an existing snapshot."""

import argparse
import hashlib
import json
import shutil
from datetime import date
from math import isfinite
from pathlib import Path

from .comparison import configuration, seed_aums
from .comparison_history import build_history
from .market_caps import reconstructed_rows, valid_source
from .update import ROOT, universe


def validate(path):
    data = json.loads(Path(path).read_text())
    days = data["days"]
    funds = universe()
    codes = {fund["code"] for fund in funds}
    if (data["schema"] != 1 or set(data["flows"]) != codes or len(data["groups"]) != 8
            or days != sorted(set(days)) or not days
            or any(date.fromisoformat(day).weekday() >= 5 for day in days)):
        raise ValueError("dashboard snapshot does not match the fixed universe and calendar")
    latest = data["latest"]
    if latest < 0 or latest >= len(days):
        raise ValueError("missing latest verified flow date")
    if not any(series[latest][0] is not None for series in data["flows"].values()):
        raise ValueError("no actual observations on the displayed date")
    for dataset in (data["flows"], data["quotes"]):
        if any(len(series) != len(days) for series in dataset.values()):
            raise ValueError("dataset not aligned to the trading calendar")
    if "shareLevels" in data:
        levels = data["shareLevels"]
        if set(levels) != codes or any(len(series) != len(days) for series in levels.values()):
            raise ValueError("ETF share levels not aligned to the trading calendar")
        for code, series in levels.items():
            for i, value in enumerate(series):
                if value is not None and (
                    type(value) is not int or value <= 0 or not data["flows"][code][i][5]
                ):
                    raise ValueError("invalid ETF share observation or missing source")
    for periods in data["exposure"]["ranks"].values():
        if any(len(series) != len(days) for series in periods.values()):
            raise ValueError("exposure series not aligned to trading calendar")
    comparison_indexes = set(configuration()["indexes"])
    for code, series in data.get("indexMarketCaps", {}).items():
        if code not in comparison_indexes or len(series) != len(days):
            raise ValueError("index market caps not aligned to the trading calendar")
        for i, value in enumerate(series):
            if value is None:
                continue
            amount, source = value
            if (type(amount) is not int or amount <= 0
                    or not data["quotes"][code][i][0]
                    or not source or not valid_source(code, days[i], data["sources"][source[0]])):
                raise ValueError("invalid total market capitalization or missing dated report")
    if "comparison" in data:
        comparison = data["comparison"]
        extra = {fund["code"] for entry in comparison["indexes"].values() for fund in entry["funds"]} - codes
        if set(comparison["indexes"]) != comparison_indexes or set(comparison["aum"]) != extra:
            raise ValueError("comparison AUM does not match the ETF catalog")
        for series in comparison["aum"].values():
            if len(series) != len(days) or any(value is not None and (not isfinite(value) or value <= 0)
                                               for value in series):
                raise ValueError("invalid or unaligned comparison AUM")
    return data


def fingerprint(data):
    content = {k: v for k, v in data.items() if k not in {"builtAt", "checkedAt", "sources", "publicationStatus"}}
    content["flows"] = {code: [r[:5] for r in rows] for code, rows in data["flows"].items()}
    content["quotes"] = {code: [r[0] for r in rows] for code, rows in data["quotes"].items()}
    if "indexMarketCaps" in data:
        content["indexMarketCaps"] = {code: [row[0] if row else None for row in rows]
                                       for code, rows in data["indexMarketCaps"].items()}
    if "comparison" in data:
        content["comparison"] = {**data["comparison"], "indexes": {
            code: {key: value for key, value in entry.items() if key != "checkedAt"}
            for code, entry in data["comparison"]["indexes"].items()
        }}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def prevent_regression(previous, current):
    if current["days"][current["latest"]] < previous["days"][previous["latest"]]:
        raise ValueError("refusing to replace a later verified trading date")
    previous_indexes = {day: i for i, day in enumerate(previous["days"])}
    for code, rows in previous["flows"].items():
        for i, day in enumerate(current["days"]):
            j = previous_indexes.get(day)
            old = rows[j][0] if j is not None else None
            new = current["flows"][code][i]
            if old is not None and new[0] is None and new[4] == "missing_input":
                raise ValueError(f"refusing to lose published history for {code} on {day}")
            if ("shareLevels" in previous and j is not None
                    and previous["shareLevels"][code][j] is not None
                    and ("shareLevels" not in current or current["shareLevels"][code][i] is None)):
                raise ValueError(f"refusing to lose published share levels for {code} on {day}")


def retain_published_caps(previous, current):
    """Keep dated snapshots already published even when rebuilding with a cold cache."""
    if not previous.get("indexMarketCaps"):
        return False
    old_days = {day: i for i, day in enumerate(previous["days"])}
    caps = current.setdefault("indexMarketCaps", {})
    sources = {url: i for i, url in enumerate(current["sources"])}
    merged = False
    for code, old_series in previous["indexMarketCaps"].items():
        series = caps.setdefault(code, [None] * len(current["days"]))
        for i, day in enumerate(current["days"]):
            old = old_days.get(day)
            if (series[i] is not None or old is None or old_series[old] is None
                    or current["quotes"][code][i][0] != previous["quotes"][code][old][0]):
                continue
            value, (source_id, retrieved, published) = old_series[old]
            url = previous["sources"][source_id]
            if url not in sources:
                sources[url] = len(current["sources"])
                current["sources"].append(url)
            series[i] = [value, [sources[url], retrieved, published]]
            merged = True
    return merged


def fill_reconstructed_caps(data, observations):
    """Fill dated gaps after checking official levels and preserving published observations."""
    days = data["days"]
    positions = {day: i for i, day in enumerate(days[:data["latest"] + 1])}
    caps = data.setdefault("indexMarketCaps", {})
    sources = {url: i for i, url in enumerate(data["sources"])}
    for day, code, value, close, url, verified in observations:
        i = positions.get(day)
        if i is None or data["quotes"][code][i][0] != close:
            continue
        series = caps.setdefault(code, [None] * len(days))
        if series[i] is not None:
            continue
        if url not in sources:
            sources[url] = len(data["sources"])
            data["sources"].append(url)
        series[i] = [value, [sources[url], verified, None]]


def fill_comparison_aums(data, observations):
    """Use verified archived sizes to fill gaps in the published comparison catalog."""
    for code, series in data.get("comparison", {}).get("aum", {}).items():
        for i, day in enumerate(data["days"][:data["latest"] + 1]):
            if series[i] is None and (day, code) in observations:
                series[i] = observations[day, code]


def split_for_viewer(data, dist):
    metadata = data.copy()
    exposure = metadata.pop("exposure")
    history = metadata.pop("comparisonHistory", None)
    if history is not None:
        (dist / "comparison-history.json").write_text(
            json.dumps(history, ensure_ascii=False, separators=(",", ":")), encoding="utf-8",
        )
        metadata["hasComparisonHistory"] = True
    metadata["exposureDisclosures"] = exposure["disclosures"]
    (dist / "dashboard.json").write_text(
        json.dumps(metadata, ensure_ascii=False, separators=(",", ":")), encoding="utf-8",
    )
    output = dist / "exposure"
    output.mkdir(exist_ok=True)
    for i, day in enumerate(data["days"]):
        ranks = {scope: {period: series[i] for period, series in periods.items()}
                 for scope, periods in exposure["ranks"].items()}
        (output / f"{day}.json").write_text(
            json.dumps(ranks, ensure_ascii=False, separators=(",", ":")), encoding="utf-8",
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--stale", action="store_true")
    args = parser.parse_args()
    shutil.copytree(ROOT / "web", args.dist, dirs_exist_ok=True)
    if args.check:
        data = validate(args.dist / "market.json")
        previous = None
        if args.previous and args.previous.is_file():
            previous = validate(args.previous)
            prevent_regression(previous, data)
            retain_published_caps(previous, data)
        if args.stale:
            data["publicationStatus"] = "delayed"
        fill_reconstructed_caps(data, reconstructed_rows())
        fill_comparison_aums(data, seed_aums())
        data["comparisonHistory"] = build_history(data, previous)
        (args.dist / "market.json").write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8",
        )
        split_for_viewer(data, args.dist)
        version = {"date": data["days"][data["latest"]], "fingerprint": fingerprint(data)}
        if data.get("publicationStatus") == "delayed":
            version["state"] = "delayed"
        (args.dist / "version.json").write_text(json.dumps(version) + "\n")
        print(f"Validated static site with {len(data['days'])} trading dates")


if __name__ == "__main__":
    main()
