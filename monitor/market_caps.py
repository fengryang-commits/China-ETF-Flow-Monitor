"""CSI 300 constituent total capitalization from the dated official market report."""

import csv
import re
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from .sources import SSE, fetch_bytes, number, payload

INDEX = "000300"
REPORT_ROOT = ("https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/"
               "researches/files/zh_CN/csiindexdailyreport")
SEED = Path(__file__).resolve().parents[1] / "data/csi300-market-caps.csv"
OTHER_SEED = SEED.with_name("index-cap-snapshots.csv")
RECONSTRUCTED_SEED = SEED.with_name("index-cap-reconstructed.csv")
RECONSTRUCTED_INDEXES = {"399006", "000688"}
RECONSTRUCTED_SOURCE = ("https://github.com/fengryang-commits/China-ETF-Flow-Monitor/blob/main/"
                        "SOURCES.md#成分股总市值重建")
CNI_ROOT = "https://www.cnindex.com.cn/"
CNI_SNAPSHOT = CNI_ROOT + "index/indexList"
SSE_FOCUS = "COMMON_SSE_SJ_SZZS_ZDZSJYBBXXX"
STAR_FACTSHEET = ("https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/"
                  "indices/detail/files/zh_CN/000688factsheet.pdf#page=1")
REPORT_ROW = re.compile(
    r"^\s*000300\s+沪深\s*300\s+20041231\s+20050408\s+1,?000\s+"
    r"([\d,]+)\s+([\d,]+)\s+([\d,]+\.\d+)\s", re.MULTILINE,
)


def report_url(day):
    return REPORT_ROOT + day.replace("-", "") + ".pdf"


def parse_report(day, raw, expected_close):
    from pypdf import PdfReader

    pages = PdfReader(BytesIO(raw)).pages
    year, month, date = day.split("-")
    cover = re.sub(r"\s+", "", pages[0].extract_text())
    if not re.search(rf"沪深300指数\({year}年0?{int(month)}月0?{int(date)}日\)", cover):
        raise ValueError("report cover does not match the requested trading date")
    table = pages[1].extract_text(extraction_mode="layout")
    if not re.search(r"总市值\s+自由流通市值\s*收盘点位", table):
        raise ValueError("report does not label the expected market capitalization columns")
    rows = REPORT_ROW.findall(table)
    if len(rows) != 1:
        raise ValueError("expected one CSI 300 row in the market report")
    total, free_float, close = (field.replace(",", "") for field in rows[0])
    if not 0 < int(free_float) <= int(total) or round(float(close), 2) != round(expected_close, 2):
        raise ValueError("report capitalization or closing level does not match the verified series")
    return int(total), float(close)


def report(day, expected_close):
    from pypdf.errors import PdfReadError

    raw, url, stamp = fetch_bytes(report_url(day), "https://www.csindex.com.cn/")
    try:
        total, close = parse_report(day, raw, expected_close)
    except PdfReadError as error:
        raise ValueError("CSI market report could not be read") from error
    return [(day, INDEX, total * 100_000_000, close, url, stamp)]


def seed_rows():
    if SEED.is_file():
        with SEED.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                day = row["date"]
                yield (day, INDEX, int(row["total_cap_100m_cny"]) * 100_000_000,
                       float(row["close"]), report_url(day), row["retrieved_at"])
    if OTHER_SEED.is_file():
        with OTHER_SEED.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                yield (row["date"], row["index"], int(row["total_cap_cny"]),
                       float(row["close"]), row["source"], row["retrieved_at"])
    yield from reconstructed_rows()


def reconstructed_rows():
    if not RECONSTRUCTED_SEED.is_file():
        return
    with RECONSTRUCTED_SEED.open(newline="", encoding="utf-8") as stream:
        seen = set()
        for row in csv.DictReader(stream):
            day, index = row["date"], row["index"]
            value, close = int(row["total_cap_cny"]), float(row["close"])
            if ((day, index) in seen or index not in RECONSTRUCTED_INDEXES
                    or date.fromisoformat(day).isoformat() != day or value <= 0 or not close > 0):
                raise ValueError(f"invalid reconstructed capitalization for {index} on {day}")
            seen.add((day, index))
            yield day, index, value, close, RECONSTRUCTED_SOURCE, row["verified_at"]


def valid_source(index, day, url):
    if index in RECONSTRUCTED_INDEXES and url == RECONSTRUCTED_SOURCE:
        return True
    if index == INDEX:
        return url == report_url(day)
    if index == "399006":
        return url.startswith(CNI_SNAPSHOT + "?")
    return index == "000688" and (url == STAR_FACTSHEET or
                                  url.startswith(SSE + "?") and "sqlId=" + SSE_FOCUS in url)


def star_snapshot(closes):
    data, url, stamp = payload(SSE, "https://www.sse.com.cn/", isPagination="false", sqlId=SSE_FOCUS)
    matches = [row for row in data["result"] if row["INDEX_CODE"] == "000688" and row["KIND_NUM"] == "50"]
    if len(matches) != 1:
        raise ValueError("SSE did not return one STAR 50 constituent market cap snapshot")
    row = matches[0]
    day = date.fromisoformat(row["TRADE_DATE"]).isoformat()
    value = number(row["TOTAL_VALUE"])
    if day not in closes or value is None or value <= 0 or float(row["CLOSE_POINT"]) != round(closes[day], 2):
        raise ValueError("STAR 50 capitalization snapshot does not match the recorded close")
    return [(day, "000688", int(value * 1_000_000_000_000), closes[day], url, stamp)]


def chinext_snapshot(closes):
    trading, _, _ = payload(CNI_ROOT + "index/queryDay", CNI_ROOT)
    if trading["code"] != 200:
        raise ValueError("CNI did not confirm the snapshot trading date")
    day = datetime.fromtimestamp(trading["data"] / 1000, ZoneInfo("Asia/Shanghai")).date().isoformat()
    data, url, stamp = payload(CNI_SNAPSHOT, CNI_ROOT, channelCode=100, rows=100, pageNum=1)
    rows = [row for row in data["data"]["rows"] if row["indexcode"] == "399006" and row["samplesize"] == 100]
    if data["code"] != 200 or len(rows) != 1 or day not in closes:
        raise ValueError("CNI did not return a verified ChiNext market cap snapshot")
    close, value = rows[0]["closeingPoint"], number(rows[0]["totalMarketValue"])
    if value is None or value <= 0 or round(close, 2) != round(closes[day], 2):
        raise ValueError("ChiNext capitalization snapshot does not match the recorded close")
    return [(day, "399006", round(value), closes[day], url, stamp)]
