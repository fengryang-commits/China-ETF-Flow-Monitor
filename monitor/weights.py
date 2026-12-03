"""Dated shares of fund NAV from actual periodic fund reports."""

import json
import re
from datetime import date
from html.parser import HTMLParser

from .sources import F10, FUND, fetch, number, payload

PORTFOLIO_QUARTERS = {
    "1季度": (3, 31), "2季度": (6, 30), "3季度": (9, 30),
    "4季度": (12, 31), "中期报告": (6, 30), "年度报告": (12, 31),
}


class HoldingsTables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.as_of = ""
        self.heading = None
        self.cell = None
        self.row = None
        self.columns = []
        self.results = {}

    def handle_starttag(self, tag, attrs):
        if tag == "h4":
            self.heading = []
        if tag == "tr":
            self.row = []
        if tag in {"td", "th"}:
            self.cell = []
        if tag == "table":
            self.columns = []

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "h4" and self.heading is not None:
            match = re.search(r"截止至[：:]\s*(\d{4}-\d{2}-\d{2})", "".join(self.heading))
            self.as_of = match.group(1) if match else ""
            self.heading = None
        if tag in {"td", "th"} and self.row is not None and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        if tag != "tr" or not self.row or not self.as_of:
            return
        if "股票代码" in self.row:
            self.columns = self.row
        if not self.columns or len(self.row) != len(self.columns):
            return
        fields = dict(zip(self.columns, self.row))
        code, name = fields["股票代码"], fields["股票名称"]
        column = next((field for field in fields if "占净值" in field), "")
        raw_weight = fields.get(column, "").removesuffix("%")
        weight = number(raw_weight)
        if re.fullmatch(r"[036]\d{5}", code) and weight is not None and 0 < weight <= 100:
            market = "SH" if code.startswith("6") else "SZ"
            self.results.setdefault(self.as_of, []).append(
                [f"{code}.{market}", name, float(weight / 100)]
            )


def report_dates(code):
    response, source, _ = payload(
        FUND + "JJGG", F10, fundcode=code, pageIndex=1, pageSize=20, type=3,
    )
    if response.get("ErrCode") != 0:
        raise ValueError("fund announcements unavailable")
    dates = {}
    for row in response["Data"]:
        if row["FUNDCODE"] != code or "摘要" in row["TITLE"]:
            continue
        title = row["TITLE"]
        match = re.search(r"(\d{4})\s*年(?:度报告|中期报告|第\s*[1-4]\s*季度报告)", title)
        if not match:
            continue
        period = next((key for key in PORTFOLIO_QUARTERS if key in title), None)
        if not period:
            continue
        as_of = date(int(match.group(1)), *PORTFOLIO_QUARTERS[period]).isoformat()
        published = row["PUBLISHDATEDesc"]
        if published > as_of and (as_of not in dates or published < dates[as_of][0]):
            dates[as_of] = (published, source)
    return dates


def holdings(code, year):
    raw, source, stamp = fetch(
        F10 + "FundArchivesDatas.aspx", F10, type="jjcc", code=code, topline=10, year=year,
    )
    match = re.search(r'\bcontent\s*:\s*("(?:[^"\\]|\\.)*")', raw, flags=re.S)
    if not match:
        raise ValueError("holdings response had no tables")
    parser = HoldingsTables()
    parser.feed(json.loads(match.group(1)))
    return parser.results, source, stamp


def industries(code, year):
    body, source, stamp = payload(FUND + "HYPZ/", F10, fundCode=code, year=year)
    if body.get("ErrCode") != 0 or body["Data"]["FundCode"] != code:
        raise ValueError("wrong industry portfolio")
    results = {}
    for quarter in body["Data"]["QuarterInfos"]:
        as_of = quarter["JZRQ"]
        results[as_of] = []
        for row in quarter["HYPZInfo"]:
            weight = number(row["ZJZBL"])
            if (row["BZDM"] == code and row["FSRQ"] == as_of
                    and re.fullmatch("[A-S]", row["HYDM"] or "")
                    and weight is not None and 0 < weight <= 100):
                results[as_of].append([row["HYDM"], row["HYMC"], float(weight / 100)])
    return results, source, stamp


def fund_weights(code, year):
    announcements = report_dates(code)
    results = []
    for kind, read in (("stocks", holdings), ("industries", industries)):
        sets, source, stamp = read(code, year)
        for as_of, rows in sets.items():
            if as_of not in announcements or not rows:
                continue
            keys = {row[0] for row in rows}
            if len(keys) != len(rows) or sum(row[2] for row in rows) > 1.02:
                raise ValueError(f"invalid or overlapping {kind} weights on {as_of}")
            published, disclosure = announcements[as_of]
            results.append((code, kind, as_of, published, source, disclosure, stamp,
                            json.dumps(rows, ensure_ascii=False, separators=(",", ":"))))
    return results
