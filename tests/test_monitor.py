import gzip
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from monitor import database
from monitor.build import fill_comparison_aums, fill_reconstructed_caps, retain_published_caps
from monitor.comparison_history import build_history
from monitor.exposure import calculate
from monitor.export import convert, estimate
from monitor.sources import SZSE, SZSE_MARKET, normalize_shares, szse_shares
from monitor.update import universe


class ObservationsTest(unittest.TestCase):
    def test_share_units_and_missing(self):
        source = "https://example.com/research"
        day = "2026-10-15"
        row = {"date": day, "code": " 159919 ", "size": "2,345.67"}
        actual = normalize_shares([row], ("date", "code", "size"), source, "ts",
                                  day, day, {"159919"})
        self.assertEqual(actual, [(day, "159919", 23_456_700, source, "ts")])
        row["size"] = "-"
        self.assertEqual(normalize_shares([row], ("date", "code", "size"), source, "ts",
                                         day, day, {"159919"}), [])

    def test_latest_szse_retry_uses_a_fresh_request_and_official_alternate(self):
        day = "2026-12-07"
        meta = {"catalogid": "fund_jjgm", "pageno": 1, "pagecount": 1}
        rows = [{"size_date": day, "fund_code": "159915 ", "current_size": "123.45"}]
        replies = [([{"metadata": meta, "data": []}], SZSE, "time"),
                   ([{"metadata": meta, "data": rows}], SZSE_MARKET, "time")]
        with patch("monitor.sources.payload", side_effect=replies) as request:
            self.assertEqual(szse_shares("159915", day, day, fresh=True),
                             [(day, "159915", 1234500, SZSE_MARKET, "time")])
        self.assertEqual([call.args[0] for call in request.call_args_list], [SZSE, SZSE_MARKET])
        self.assertTrue(all(call.kwargs["random"] > 0 for call in request.call_args_list))

    def test_adjacent_nav_for_unchanged_and_changed_shares(self):
        close = {"nav": 4.40, "event": ""}
        prev = {"nav": 4.34, "event": ""}
        shares = {"units": 100_000}
        self.assertEqual(estimate(shares, shares, close, prev)[0], 0)
        result = estimate({"units": 110_000}, shares, close, prev)
        self.assertEqual(result[:4], [43_400, 10_000, 434_000, 484_000])
        self.assertIsNone(estimate(shares, None, close, prev)[0])
        self.assertIsNone(estimate(shares, shares, None, prev)[0])

    def test_share_conversion_is_blocked_or_adjusted(self):
        close = {"nav": 2.1, "event": "份额折算"}
        prev = {"nav": 4.0, "event": ""}
        post, prior = {"units": 210_000}, {"units": 100_000}
        self.assertEqual(estimate(post, prior, close, prev)[4], "unverified_share_conversion")
        self.assertEqual(estimate(post, prior, close, prev, 2)[:2], [20_000, 10_000])
        self.assertIsNone(estimate(post, prior, close, prev, -2)[0])

    def test_revision_and_idempotency(self):
        with tempfile.TemporaryDirectory() as folder:
            db = database.connect(Path(folder) / "test.sqlite")
            original = ("2026-02-03", "510300", 20, "https://example.com", "ts")
            revised = (*original[:2], 25, original[3], "later")
            database.store(db, "shares", [original, original, revised, revised])
            self.assertEqual(db.execute("SELECT units FROM shares").fetchone()[0], 25)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM revisions").fetchone()[0], 1)
            db.close()

    def test_fixed_universe_and_listing_dates(self):
        funds = universe()
        self.assertEqual(len({fund["code"] for fund in funds}), 14)
        self.assertEqual(len({fund["group"] for fund in funds}), 8)
        self.assertEqual(next(fund for fund in funds if fund["code"] == "563360")["listed_on"],
                         "2024-10-15")

    def test_export_preserves_observed_share_levels_without_nav(self):
        with tempfile.TemporaryDirectory() as folder:
            db = database.connect(Path(folder) / "test.sqlite")
            days = ["2026-02-02", "2026-02-03", "2026-02-04"]
            source = "https://example.com"
            database.store(db, "quotes", [(day, "000300", 100, source, "ts") for day in days])
            database.store(db, "shares", [(day, "510300", 100, source, "ts") for day in days])
            database.store(db, "nav", [(day, "510300", 1.0, "", source, "ts") for day in days[:2]])
            fund = next(fund for fund in universe() if fund["code"] == "510300")
            output = convert(db, [fund], days[0], days[-1])
            self.assertEqual(output["shareLevels"]["510300"], [100, 100])
            self.assertIsNone(output["flows"]["510300"][1][0])
            self.assertEqual(output["sources"][output["flows"]["510300"][1][5][0]], source)
            db.close()

    def test_weekend_quote_does_not_replace_previous_session(self):
        with tempfile.TemporaryDirectory() as folder:
            db = database.connect(Path(folder) / "test.sqlite")
            days = ["2025-11-07", "2025-11-08", "2025-11-10"]
            source = "https://example.com"
            database.store(db, "quotes", [(day, "000300", 100, source, "ts") for day in days])
            database.store(db, "shares", [(day, "510300", 100, source, "ts") for day in days[::2]])
            database.store(db, "nav", [(day, "510300", 1.0, "", source, "ts") for day in days[::2]])
            fund = next(fund for fund in universe() if fund["code"] == "510300")
            output = convert(db, [fund], days[1], days[-1])
            self.assertEqual(output["previousDate"], days[0])
            self.assertEqual(output["days"], days[2:])
            self.assertEqual(output["flows"]["510300"][0][0], 0)
            db.close()

    def test_keeps_dated_snapshot_on_cache_miss_only_when_close_agrees(self):
        old = {"days": ["2026-12-03", "2026-12-04"], "sources": ["cap-source"],
               "quotes": {"399006": [[2400], [2300]]},
               "indexMarketCaps": {"399006": [[740000, [0, "retrieved", None]],
                                              [700000, [0, "retrieved", None]]]}}
        snapshot = {"days": old["days"], "sources": ["quote-source"],
                    "quotes": {"399006": [[2400], [2310]]},
                    "indexMarketCaps": {"399006": [None, None]}}
        self.assertTrue(retain_published_caps(old, snapshot))
        self.assertEqual(snapshot["sources"], ["quote-source", "cap-source"])
        self.assertEqual(snapshot["indexMarketCaps"]["399006"], [[740000, [1, "retrieved", None]], None])
        self.assertFalse(retain_published_caps(old, snapshot))

    def test_fill_reconstructed_calendars_preserves_official_caps_and_checks_the_date(self):
        days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
        data = {"days": days, "latest": 2, "sources": ["official"],
                "quotes": {"399006": [[2470], [2480], [2460], [2354]]},
                "indexMarketCaps": {"399006": [None, [730000, [0, "official", None]], None, None]}}
        observations = [(day, "399006", 700000, level, "reconstruction", "verified")
                        for day, level in zip(days, [2470, 2480, 2461, 2354])]
        fill_reconstructed_caps(data, observations)
        self.assertEqual(data["sources"], ["official", "reconstruction"])
        self.assertEqual(data["indexMarketCaps"]["399006"],
                         [[700000, [1, "verified", None]], [730000, [0, "official", None]], None, None])

    def test_comparison_archive_fills_only_missing_sizes_in_the_published_range(self):
        days = ["2026-12-01", "2026-12-02", "2026-12-03"]
        data = {"days": days, "latest": 1, "comparison": {"aum": {"159205": [None, 500, None]}}}
        fill_comparison_aums(data, {(day, "159205"): 400 for day in days})
        self.assertEqual(data["comparison"]["aum"]["159205"], [400, 500, None])

    def test_archives_etf_scale_independently_of_constituent_market_cap(self):
        days = ["2026-12-03", "2026-12-04"]
        snapshot = {"days": days, "latest": 1, "sources": ["cap-source"],
                    "quotes": {code: [[2400, None], [2300, None]] for code in ("000300", "399006", "000688")},
                    "indexMarketCaps": {"399006": [None, [700000, [0, "retrieved", None]]]},
                    "comparison": {"indexes": {"399006": {"funds": [{"code": "159915"}]}}},
                    "flows": {"159915": [[None, None, None, 1500], [None, None, None, 1600]]}}
        archive = build_history(snapshot)
        records = archive["399006"]["snapshots"]
        self.assertEqual(records[days[0]], {"aums": {"159915": 1500}, "members": ["159915"]})
        self.assertEqual(records[days[1]]["cap"], 700000)
        snapshot["days"], snapshot["latest"] = days[1:], 0
        snapshot["quotes"] = {code: rows[1:] for code, rows in snapshot["quotes"].items()}
        snapshot["flows"]["159915"] = snapshot["flows"]["159915"][1:]
        snapshot["indexMarketCaps"] = {}
        retained = build_history(snapshot, {"comparisonHistory": archive})
        self.assertEqual(retained["399006"]["snapshots"], records)


    def test_imports_only_dated_backfill_for_listed_monitored_funds(self):
        data = {"days": ["2026-12-04"], "latest": 0,
                "quotes": {code: [[2300, None]] for code in ("000300", "399006", "000688")},
                "groups": {"创业板指": "399006"},
                "funds": [{"code": "159915", "group": "创业板指", "listed_on": "2011-12-09"}]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "backfill.csv.gz"
            with gzip.open(path, "wt", encoding="utf-8") as stream:
                stream.write("date,fund_code,aum_cny,share_url,nav_url,retrieved_at,frequency\n"
                             "2011-12-08,159915,200,shares,nav,retrieved,monthly\n"
                             "2011-12-29,159915,300,shares,nav,retrieved,monthly\n"
                             "2011-12-29,159919,400,shares,nav,retrieved,monthly\n")
            with patch("monitor.comparison_history.SIZE_ARCHIVE", path):
                archive = build_history(data)["399006"]
        self.assertNotIn("2011-12-08", archive["snapshots"])
        self.assertEqual(archive["snapshots"]["2011-12-29"], {
            "members": [], "aums": {"159915": 300}, "aumSources": {"159915": ["shares", "nav"]},
            "monthlyAum": ["159915"],
        })


class ExposureTest(unittest.TestCase):
    def test_published_after_date_and_overlapping_stocks(self):
        days = ["2026-02-02", "2026-02-03", "2026-02-04"]
        funds = [{"code": code, "group": "group"} for code in ("A", "B")]
        flows = {"A": [[100], [100], [100]], "B": [[-20], [-20], [-20]]}
        report = {"asOf": "2025-12-31", "published": "2026-02-02", "source": "source",
                  "disclosure": "filing", "rows": [["000001.SZ", "Stock", 0.5]]}
        weights = {code: {"stocks": [report]} for code in flows}
        result = calculate(days, flows, funds, weights, ["group"])["ranks"]["all"]
        self.assertEqual(result["1"][0][1][:6], [[], [], 0, 80, 0, 2])
        self.assertEqual(result["1"][1][1][:6], [[["000001.SZ", "Stock", 40]], [], 0.5, 40, 2, 2])
        self.assertEqual(result["ytd"][2][1][0][0][2], 80)
        self.assertEqual(result["ytd"][2][1][3], 160)
