"""CSI 300 constituent total capitalization from the dated official market report."""

import csv
import re
from io import BytesIO
from pathlib import Path

from .sources import fetch_bytes

INDEX = "000300"
REPORT_ROOT = ("https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/"
               "researches/files/zh_CN/csiindexdailyreport")
SEED = Path(__file__).resolve().parents[1] / "data/csi300-market-caps.csv"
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
