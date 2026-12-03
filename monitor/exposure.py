"""Compute report-weighted approximations without publishing source weight tables."""

from collections import defaultdict
from datetime import date, timedelta


def daily_contributions(days, flows, funds, weights, scope, kind, report_ids):
    per_day = [([], 0, 0) for _ in days]
    for fund in funds:
        code = fund["code"]
        if scope not in ("all", fund["group"]):
            continue
        reports = weights.get(code, {}).get(kind, [])
        for i, day in enumerate(days):
            flow = flows[code][i][0]
            if flow is None:
                continue
            earliest = (date.fromisoformat(day) - timedelta(days=220)).isoformat()
            prior = next((report for report in reversed(reports)
                          if report["published"] < day and report["asOf"] >= earliest), None)
            components, known, gross = per_day[i]
            if prior:
                report_id = report_ids[code, kind, prior["asOf"]]
                components.append((flow, report_id, prior["rows"]))
            per_day[i] = (components, known + 1, gross + abs(flow))
    return per_day


def rank_period(contributions, from_index, end_index, pool_flow):
    totals = defaultdict(float)
    weighted = 0
    gross = 0
    known = 0
    allocated = 0
    report_ids = set()
    names = {}
    for components, count, denominator in contributions[from_index:end_index + 1]:
        gross += denominator
        known += count
        weighted += len(components)
        for flow, report_id, rows in components:
            report_ids.add(report_id)
            for identifier, name, weight in rows:
                names[identifier] = name
                totals[identifier] += flow * weight
                allocated += abs(flow) * weight
    order = sorted(totals, key=totals.get)
    outflow = [key for key in order if totals[key] < 0][:5]
    inflow = [key for key in reversed(order) if totals[key] > 0][:5]

    def serialize(keys):
        return [[key, names[key], round(totals[key], 2)] for key in keys]

    return [serialize(inflow), serialize(outflow), round(allocated / gross, 6) if gross else None,
            round(pool_flow - sum(totals.values()), 2), weighted, known, sorted(report_ids)]


def calculate(days, flows, funds, weights, groups):
    reports, keys = [], {}
    for code, kinds in weights.items():
        for kind, sets in kinds.items():
            for report in sets:
                keys[code, kind, report["asOf"]] = len(reports)
                reports.append([code, kind, report["asOf"], report["published"],
                                report["source"], report["disclosure"]])
    scopes = {}
    ytd_indexes = {}
    for i, day in enumerate(days):
        ytd_indexes.setdefault(day[:4], i)
    for scope in ["all", *groups]:
        codes = [fund["code"] for fund in funds if scope in ("all", fund["group"])]
        daily_flow = [sum(flows[code][i][0] or 0 for code in codes) for i in range(len(days))]
        kinds = [daily_contributions(days, flows, funds, weights, scope, kind, keys)
                 for kind in ("industries", "stocks")]
        scopes[scope] = {}
        for period in ("1", "5", "20", "ytd"):
            values = []
            for i, day in enumerate(days):
                start = ytd_indexes[day[:4]] if period == "ytd" else max(0, i + 1 - int(period))
                total = sum(daily_flow[start:i + 1])
                values.append([rank_period(kind, start, i, total) for kind in kinds])
            scopes[scope][period] = values
    return {"disclosures": reports, "ranks": scopes}
