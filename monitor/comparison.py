"""ETF membership and historical AUM for the index comparison panel."""

import csv
import gzip
import json
from math import isfinite
from pathlib import Path

from .sources import payload, run_jobs

ROOT = Path(__file__).resolve().parents[1] / "data"


def configuration():
    return json.loads((ROOT / "comparison-funds.json").read_text())


def seed_aums():
    values = {}
    for name in ("comparison-aum.csv.gz", "comparison-aum-backfill.csv.gz"):
        path = ROOT / name
        if not path.is_file():
            continue
        with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                amount = float(row["aum_cny"])
                if not isfinite(amount) or amount <= 0:
                    raise ValueError(f"invalid archived ETF scale for {row['code']} on {row['date']}")
                values[row["date"], row["code"]] = amount
    return values


def catalog_codes(index, source):
    response, _, _ = payload(source, "https://www.cnindex.com.cn/" if index == "399006"
                             else "https://www.csindex.com.cn/")
    if str(response["code"]) != "200":
        raise ValueError("index provider did not return a tracking product list")
    data = response["data"]
    if index == "399006":
        if len(data["rows"]) != data["total"]:
            raise ValueError("incomplete CNI tracking product page")
        return {row["fundCode"] for row in data["rows"] if row["fundType"] == "ETF"
                and row["fundIndexCode"] == index + ".SZ" and "增强" not in row["fundName"]
                and row["foundLocation"] == "深圳证券交易所"}
    return {row["productCode"] for row in data if row["fundType"] == "ETF"
            and row["indexCode"] == index and row["coverage"] == "境内"
            and row["exchange"] in {"上海证券交易所", "深圳证券交易所"}}


def review_catalogs(db, run_at, indexes):
    jobs = [(index, catalog_codes, (index, entry["source"])) for index, entry in indexes.items()]
    for index, codes, error in run_jobs(jobs, workers=3):
        expected = {fund["code"] for fund in indexes[index]["funds"]}
        if not error and codes != expected:
            error = f"catalog changed: additions {sorted(codes - expected)}, removals {sorted(expected - codes)}"
        if error:
            print(f"comparison catalog {index}: {error}", flush=True)
        db.execute("INSERT INTO audits VALUES (?,?,?,?,?)",
                   (run_at, "comparison_catalog", index, len(codes), error))
    db.commit()


def export_aums(db, dates, records, monitored_codes):
    config = configuration()
    indexes = config["indexes"]
    aums = {}
    seed = seed_aums()
    shares, nav = records["shares"], records["nav"]
    for index, entry in indexes.items():
        checks = db.execute("SELECT run_at, error FROM audits WHERE feed='comparison_catalog' "
                            "AND target=? ORDER BY run_at DESC", (index,)).fetchall()
        latest = next((row for row in checks if row["error"] is None
                       or row["error"].startswith("catalog changed:")), None)
        valid = next((row for row in checks if row["error"] is None), None)
        entry["checkedAt"] = valid["run_at"] if valid else None
        entry["catalogChanged"] = bool(latest and latest["error"])
        for fund in entry["funds"]:
            code = fund["code"]
            if code in monitored_codes:
                continue
            values = []
            for day in dates:
                key = (day, code)
                data = shares.get(key), nav.get(key)
                if day < fund.get("listed_on", ""):
                    values.append(None)
                elif all(data):
                    units, net_value = data
                    values.append(round(units["units"] * net_value["nav"], 2))
                else:
                    values.append(seed.get(key))
            aums[code] = values
    return {"asOf": config["verified_as_of"], "indexes": indexes, "aum": aums}
