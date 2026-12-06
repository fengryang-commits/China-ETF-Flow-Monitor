"""Read the exchange session calendar, collect keyed observations, then export."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import database, market_caps, sources, weights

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
    funds = universe()
    run_at = sources.utc_now()
    index_jobs = [(code, sources.trading_index, (code, start, end))
                  for code in sources.INDEXES.values()]
    quote_success = run_feed(db, "quotes", index_jobs, run_at)
    if "000300" not in quote_success:
        raise RuntimeError("official trading calendar unavailable; keep the published snapshot")
    sessions = database.trading_sessions(db, end, start)
    if not sessions:
        raise RuntimeError("no verified trading calendar in requested range")
    sse_codes = {fund["code"] for fund in funds if not fund["code"].startswith("15")}
    szse_codes = {fund["code"] for fund in funds if fund["code"].startswith("15")}
    refresh_since = (datetime.fromisoformat(end).date() - timedelta(days=12)).isoformat()
    stored_shares = {(r["day"], r["code"]) for r in db.execute("SELECT day,code FROM shares")}
    stored_nav = {(r["day"], r["code"]) for r in db.execute("SELECT day,code FROM nav")}

    def required_days(code, stored):
        return [day for day in sessions if refresh_all or day >= refresh_since
                or (day, code) not in stored]

    missing_sse = {day for code in sse_codes for day in required_days(code, stored_shares)}
    run_feed(db, "shares", [(day, sources.sse_shares, (day, sse_codes))
                            for day in sorted(missing_sse)], run_at, workers=3)
    szse_jobs = [(f"{code}/{lo}/{hi}", sources.szse_shares, (code, lo, hi))
                 for code in sorted(szse_codes)
                 for lo, hi in sources.date_windows(start, end)
                 if any(lo <= day <= hi for day in required_days(code, stored_shares))]
    run_feed(db, "shares", szse_jobs, run_at, workers=2)

    nav_jobs = []
    for fund in funds:
        code = fund["code"]
        days = required_days(code, stored_nav)
        for lo, hi in sources.date_windows(start, end, days=90):
            requested = [day for day in days if lo <= day <= hi]
            if requested:
                nav_jobs.append((f"{code}/{lo}/{hi}", sources.nav_history,
                                 (code, requested[0], requested[-1])))
    run_feed(db, "nav", nav_jobs, run_at)

    closes = {row["day"]: row["close"] for row in db.execute(
        "SELECT day, close FROM quotes WHERE code=? AND day BETWEEN ? AND ?",
        (market_caps.INDEX, start, end),
    )}
    stored_caps = {row["day"]: row["report_close"] for row in db.execute(
        "SELECT day, report_close FROM index_caps WHERE code=?", (market_caps.INDEX,),
    )}
    seeds = [row for row in market_caps.seed_rows()
             if row[0] not in stored_caps and closes.get(row[0]) == row[3]]
    database.store(db, "index_caps", seeds)
    stored_caps.update((row[0], row[3]) for row in seeds)
    cap_jobs = [(day, market_caps.report, (day, closes[day])) for day in sessions
                if day in closes and (refresh_all or stored_caps.get(day) != closes[day])]
    run_feed(db, "index_caps", cap_jobs, run_at, workers=3)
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
