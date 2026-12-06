"""Backfill listed-ETF scale using matched exchange shares and dated unit NAV."""

import argparse
import csv
import gzip
import json
import re
import sqlite3
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from . import sources
from .comparison_history import SEED

ROOT = SEED.parents[1]
SZSE_REPORTS = "https://www.szse.cn/market/periodical/month/index.html"
NAV_ROOT = "https://fund.eastmoney.com/pingzhongdata/"
COMPARISON_GROUPS = {"沪深300", "创业板指", "科创50"}
OUTPUT_COLUMNS = ("date", "fund_code", "aum_cny", "share_url", "nav_url", "retrieved_at", "frequency")


class ReportTable(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in {"th", "td"} and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"th", "td"} and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def monthly_szse_shares(report_url, day, nav):
    listing, _, _ = sources.fetch(report_url, SZSE_REPORTS)
    link = re.search(r'<a\b[^>]*href="([^"]+)"[^>]*>\s*ETFs?(?:证券)?成交统计', listing)
    if not link:
        raise ValueError("SZSE monthly report has no ETF trading table")
    raw, url, stamp = sources.fetch_bytes(urljoin(report_url, link[1]), report_url)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
    year, month = day[:7].split("-")
    if not re.search(rf"TRADING SUMMARY OF EXCHANGE TRADED FUNDS\s*-\s*[（(]\s*{year}\s*[.．年]\s*0?{int(month)}", text, re.I):
        raise ValueError("SZSE ETF table does not match the requested report month")
    table = ReportTable()
    table.feed(text)
    if not any(len(row) >= 4 and "Fund Size" in row[2] and "NAV" in row[3].upper() for row in table.rows):
        raise ValueError("SZSE ETF table has no labeled unit-count and NAV columns")
    rows = []
    for row in table.rows:
        if not row or row[0] not in nav or not row[2].replace(",", "").isdigit():
            continue
        code = row[0]
        if sources.number(row[3]) != nav[code][0].get(day):
            print(f"{day} {code}: monthly table NAV does not match the reference date", flush=True)
            continue
        rows.append((day, code, int(row[2].replace(",", "")), url, stamp))
    return rows


def archive_nav(code, checks):
    raw, url, stamp = sources.fetch(NAV_ROOT + code + ".js", "https://fund.eastmoney.com/")
    match = re.search(r"var\s+Data_netWorthTrend\s*=\s*(\[.*?\])\s*;", raw, re.S)
    if not match or not re.search(rf'var\s+fS_code\s*=\s*["\']{code}["\']', raw):
        raise ValueError("NAV history does not identify the requested fund")
    values = {}
    for row in json.loads(match[1], parse_float=Decimal):
        day = datetime.fromtimestamp(row["x"] / 1000, ZoneInfo("Asia/Shanghai")).date().isoformat()
        if day in values or row["y"] <= 0:
            raise ValueError("duplicate date or invalid NAV in archive")
        values[day] = Decimal(row["y"])
    for day in checks:
        reference = sources.nav_history(code, day, day)
        if len(reference) != 1 or Decimal(str(reference[0][2])) != values.get(day):
            raise ValueError(f"historical unit NAV failed to match reference on {day}")
    return [(values, url, stamp)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--through", default="2025-11-10")
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--shanghai-monthly", action="store_true",
                        help="sample month-end and listing dates in the Shanghai archive")
    args = parser.parse_args()
    funds = [row for row in json.loads((ROOT / "data/funds.json").read_text(encoding="utf-8"))
             if row["group"] in COMPARISON_GROUPS]
    listings = {row["code"]: row["listed_on"] for row in funds}
    with gzip.open(SEED, "rt") as stream:
        quotes = json.load(stream)
    calendar = [day for day, _ in quotes["000300"]["quotes"] if day <= args.through]
    # The SZSE monthly table's current shares and NAV matched the penultimate session.
    month_ends = {day[:7]: day for day in calendar}
    prior_sessions = dict(zip(calendar[1:], calendar))
    monthly_dates = {month: prior_sessions[day] for month, day in month_ends.items()}
    nav = {}
    jobs = [(code, archive_nav, (code, [listings[code], "2025-10-31"])) for code in sorted(listings)]
    for code, rows, error in sources.run_jobs(jobs, args.workers):
        if error:
            raise RuntimeError(f"{code}: {error}")
        nav[code], = rows

    directory, _, _ = sources.fetch(SZSE_REPORTS, SZSE_REPORTS)
    reports = dict((month, urljoin(SZSE_REPORTS, path)) for path, month in re.findall(
        r"value:'([^']+)',\s*text:'(\d{4}-\d{2})'", directory))
    shenzhen = {row["code"] for row in funds if row["exchange"] == "SZSE"}
    shanghai = set(listings) - shenzhen
    jobs = [(f"sz-day:{code}:{lo}:{hi}", sources.szse_shares, (code, lo, hi))
            for code in sorted(shenzhen) for lo, hi in sources.date_windows("2016-08-01", args.through)]
    szse_nav = {code: nav[code] for code in shenzhen}
    jobs += [("sz-month-v2:" + month, monthly_szse_shares, (url, monthly_dates[month], szse_nav))
             for month, url in sorted(reports.items()) if month in monthly_dates and month <= "2016-12"]
    shanghai_days = set(calendar)
    if args.shanghai_monthly:
        shanghai_days = set(month_ends.values()) | set(listings.values())
        shanghai_days.update(day for month, day in monthly_dates.items() if month <= "2016-12")
    jobs += [("sh-day:" + day, sources.sse_shares, (day, shanghai))
             for day in calendar if day in shanghai_days and day >= min(listings[code] for code in shanghai)]
    wanted = {key for key, _, _ in jobs}
    with sqlite3.connect(args.cache) as db:
        db.execute("CREATE TABLE IF NOT EXISTS fetched (key PRIMARY KEY, rows TEXT NOT NULL)")
        known = {key for key, in db.execute("SELECT key FROM fetched")}
        pending = [job for job in jobs if job[0] not in known]
        print(f"Collecting {len(pending)} exchange queries with {len(known)} already cached", flush=True)
        errors = 0
        batch = []
        for count, (key, rows, error) in enumerate(sources.run_jobs(pending, args.workers), 1):
            if error:
                print(f"{key}: {error}", flush=True)
                errors += 1
            else:
                batch.append((key, json.dumps(rows)))
            if count % 100 == 0 or count == len(pending):
                db.executemany("INSERT INTO fetched VALUES (?, ?)", batch)
                db.commit()
                batch.clear()
                print(f"Checked {count}/{len(pending)} queries ({errors} failed)", flush=True)

        observations = {}
        for key, raw in db.execute("SELECT key, rows FROM fetched ORDER BY key"):
            if key not in wanted:
                continue
            monthly = key.startswith("sz-month-v2:") or (args.shanghai_monthly and key.startswith("sh-day:"))
            frequency = "monthly" if monthly else "daily"
            for day, code, units, share_url, share_stamp in json.loads(raw):
                if day < listings[code] or day > args.through:
                    continue
                if (day, code) in observations and frequency == "monthly":
                    if abs(observations[day, code][1] - units) > 100:
                        raise ValueError(f"monthly and daily exchange shares disagree for {code} on {day}")
                    continue
                observations[day, code] = (frequency, units, share_url, share_stamp)
    trading = set(calendar)
    with gzip.open(args.output, "wt", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(OUTPUT_COLUMNS)
        for (day, code), (frequency, units, url, stamp) in sorted(observations.items()):
            values, nav_url, nav_stamp = nav[code]
            if day in trading and day in values and units > 0:
                writer.writerow((day, code, round(values[day] * units, 2), url, nav_url,
                                 max(stamp, nav_stamp), frequency))


if __name__ == "__main__":
    main()
