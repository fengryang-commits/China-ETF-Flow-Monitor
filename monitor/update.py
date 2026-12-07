"""Read the exchange session calendar, collect keyed observations, then export."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import comparison, database, market_caps, sources, weights

ROOT = Path(__file__).resolve().parents[1]
MARKET_ZONE = ZoneInfo("Asia/Shanghai")


def universe():
    return json.loads((ROOT / "data/funds.json").read_text())


def run_feed(db, name, jobs, run_at, workers=6):
    succeeded = set()
    for i, (key, rows, error) in enumerate(sources.run_jobs(jobs, workers=workers), 1):
        if name in database.FEEDS:
            database.store(db, name, rows)
        else:
            db.executemany(
                """INSERT INTO weight_sets VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(fund_code,kind,as_of) DO UPDATE SET
                    disclosure_date=excluded.disclosure_date, source=excluded.source,
                    disclosure_source=excluded.disclosure_source, retrieved_at=excluded.retrieved_at,
                    weights=excluded.weights
                WHERE weight_sets.weights IS NOT excluded.weights OR
                      weight_sets.disclosure_date IS NOT excluded.disclosure_date""", rows)
        db.execute(
            "INSERT INTO audits VALUES (?,?,?,?,?)",
            (run_at, name, key, len(rows), error),
        )
        if rows and not error:
            succeeded.add(key)
        if error or not rows:
            print(f"{name} {key}: {error or '0 observations'}", flush=True)
        if i % 20 == 0:
            db.commit()
            print(f"{name}: {i}/{len(jobs)} requests processed", flush=True)
    db.commit()
    return succeeded


def collect(db, start, end, *, refresh_all=False):
    primary = {fund["code"]: fund for fund in universe()}
    indexes = comparison.configuration()["indexes"]
    funds = {fund["code"]: fund for index in indexes.values() for fund in index["funds"]}
    funds.update(primary)
    run_at = sources.utc_now()
    index_jobs = [(code, sources.trading_index, (code, start, end))
                  for code in sources.INDEXES.values()]
    quote_success = run_feed(db, "quotes", index_jobs, run_at)
    if "000300" not in quote_success:
        raise RuntimeError("official trading calendar unavailable; keep the published snapshot")
    sessions = database.trading_sessions(db, end, start)
    if not sessions:
        raise RuntimeError("no verified trading calendar in requested range")
    sse_codes = {code for code in funds if not code.startswith("15")}
    szse_codes = set(funds) - sse_codes
    refresh_since = (datetime.fromisoformat(end).date() - timedelta(days=12)).isoformat()
    stored_shares = {(r["day"], r["code"]) for r in db.execute("SELECT day,code FROM shares")}
    stored_nav = {(r["day"], r["code"]) for r in db.execute("SELECT day,code FROM nav")}

    def required_days(code, stored):
        return [day for day in sessions if day >= funds[code].get("listed_on", "")
                and (refresh_all or day >= refresh_since or (code in primary and (day, code) not in stored))]

    missing_sse = {day for code in sse_codes for day in required_days(code, stored_shares)}
    run_feed(db, "shares", [(day, sources.sse_shares, (day, sse_codes))
                            for day in sorted(missing_sse)], run_at, workers=3)
    szse_jobs = []
    for code in sorted(szse_codes):
        needed = required_days(code, stored_shares)
        for lo, hi in sources.date_windows(start, end):
            requested = [day for day in needed if lo <= day <= hi]
            if requested:
                szse_jobs.append((f"{code}/{lo}/{hi}", sources.szse_shares, (code, requested[0], requested[-1])))
    run_feed(db, "shares", szse_jobs, run_at, workers=2)
    latest_day = sessions[-1]
    observed_latest = {row["code"] for row in db.execute("SELECT code FROM shares WHERE day=?", (latest_day,))}
    retry = [(f"{code}/{latest_day}", sources.szse_shares, (code, latest_day, latest_day, True))
             for code in sorted(szse_codes - observed_latest) if latest_day >= funds[code].get("listed_on", "")]
    run_feed(db, "shares", retry, run_at, workers=3)

    nav_jobs = []
    for code in funds:
        days = required_days(code, stored_nav)
        for lo, hi in sources.date_windows(start, end, days=90):
            requested = [day for day in days if lo <= day <= hi]
            if requested:
                nav_jobs.append((f"{code}/{lo}/{hi}", sources.nav_history,
                                 (code, requested[0], requested[-1])))
    run_feed(db, "nav", nav_jobs, run_at)

    closes = {index: {} for index in indexes}
    for row in db.execute("SELECT day, code, close FROM quotes WHERE day BETWEEN ? AND ?", (start, end)):
        if row["code"] in closes:
            closes[row["code"]][row["day"]] = row["close"]
    stored_caps = {(row["day"], row["code"]): row["report_close"] for row in db.execute(
        "SELECT day, code, report_close FROM index_caps",
    )}
    seeds = [row for row in market_caps.seed_rows()
             if (row[0], row[1]) not in stored_caps and closes[row[1]].get(row[0]) == row[3]]
    database.store(db, "index_caps", seeds)
    stored_caps.update(((row[0], row[1]), row[3]) for row in seeds)
    csi_closes = closes[market_caps.INDEX]
    cap_jobs = [(day, market_caps.report, (day, csi_closes[day])) for day in sessions
                if day in csi_closes and (refresh_all or stored_caps.get((day, market_caps.INDEX)) != csi_closes[day])]
    cap_jobs += [(index, fetch, (closes[index],)) for index, fetch in
                 (("000688", market_caps.star_snapshot), ("399006", market_caps.chinext_snapshot))]
    run_feed(db, "index_caps", cap_jobs, run_at, workers=3)
    comparison.review_catalogs(db, run_at, indexes)
    return sessions


def collect_weights(db, start, end, refresh_all=False):
    from datetime import date
    first = date.fromisoformat(start) - timedelta(days=220)
    final = date.fromisoformat(end)
    last_success = {row["target"]: row["last"] for row in db.execute(
        "SELECT target, MAX(run_at) AS last FROM audits WHERE feed='weights' "
        "AND error IS NULL AND row_count>0 GROUP BY target"
    )}
    now = datetime.now(MARKET_ZONE)
    refresh_cutoff = (now - timedelta(days=6)).date().isoformat()
    jobs = []
    for fund in universe():
        code = fund["code"]
        for year in range(first.year, final.year + 1):
            target = f"{code}/{year}"
            if refresh_all or last_success.get(target, "") < refresh_cutoff:
                jobs.append((target, weights.fund_weights, (code, year)))
    run_feed(db, "weights", jobs, sources.utc_now())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--db", default=str(ROOT / "state/observations.sqlite"))
    parser.add_argument("--export", default=str(ROOT / "dist/market.json"))
    parser.add_argument("--refresh-all", action="store_true")
    parser.add_argument("--collect-only", action="store_true")
    parser.add_argument("--export-only", action="store_true")
    parser.add_argument("--weights-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(MARKET_ZONE)
    end = args.end or (now.date() - timedelta(days=now.hour < 17)).isoformat()
    start = args.start or (datetime.fromisoformat(end).date() - timedelta(days=390)).isoformat()
    if start >= end or sum((args.collect_only, args.export_only, args.weights_only)) > 1:
        parser.error("use start before end and choose at most one collection/export mode")
    db = database.connect(args.db)
    if not (args.export_only or args.weights_only):
        sessions = collect(db, start, end, refresh_all=args.refresh_all)
        print(f"Verified CSI calendar: {len(sessions)} sessions, {sessions[0]} to {sessions[-1]}")
    if not (args.export_only or args.collect_only):
        collect_weights(db, start, end, refresh_all=args.refresh_all)
    if not (args.collect_only or args.weights_only):
        from .export import publish
        publish(db, args.export, start, end)


if __name__ == "__main__":
    main()
