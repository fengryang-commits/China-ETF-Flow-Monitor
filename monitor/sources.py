"""Public exchange and fund observations. Never treat an empty response as zero."""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SSE = "https://query.sse.com.cn/commonQuery.do"
SZSE = "https://fund.szse.cn/api/report/ShowReport/data"
SZSE_MARKET = "https://www.szse.cn/api/report/ShowReport/data"
CSI = "https://www.csindex.com.cn/csindex-home/perf/index-perf"
CNI = "https://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat"
QQ = "https://web.ifzq.gtimg.cn/appstock/app/kline/kline"
SINA = "https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_data=/CN_MarketDataService.getKLineData"
FUND = "https://api.fund.eastmoney.com/f10/"
F10 = "https://fundf10.eastmoney.com/"

GROUPS = {
    "上证50": "000016", "上证180": "000010", "沪深300": "000300",
    "中证A500": "000510", "中证500": "000905", "中证1000": "000852",
    "创业板指": "399006", "科创50": "000688",
}
INDEXES = {**GROUPS, "上证综指": "000001", "深证成指": "399001"}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def number(value):
    try:
        parsed = Decimal(str(value).replace(",", "").strip())
        return parsed if parsed.is_finite() else None
    except InvalidOperation:
        return None


def fetch_bytes(url, referer, **params):
    if params:
        url += "?" + urlencode(params)
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; China ETF Flow Monitor)",
        "Referer": referer,
        "Accept": "application/json, text/html, */*",
    })
    for attempt in range(4):
        try:
            with urlopen(request, timeout=12) as response:
                return response.read(), url, utc_now()
        except OSError as error:
            if getattr(error, "code", None) in {400, 401, 403, 404}:
                raise
            if attempt == 3:
                raise
            time.sleep(0.6 * 2 ** attempt)


def fetch(url, referer, **params):
    raw, source, stamp = fetch_bytes(url, referer, **params)
    return raw.decode("utf-8-sig"), source, stamp


def payload(url, referer, **params):
    raw, source, stamp = fetch(url, referer, **params)
    return json.loads(raw), source, stamp


def trading_index(code, start, end):
    if not code.startswith("399"):
        data, source, stamp = payload(
            CSI, "https://www.csindex.com.cn/", indexCode=code,
            startDate=start.replace("-", ""), endDate=end.replace("-", ""),
        )
        if str(data["code"]) != "200":
            raise ValueError("CSI response did not succeed")
        return [
            (date.fromisoformat(row["tradeDate"]).isoformat(), code, float(row["close"]),
             source, stamp)
            for row in data["data"] if str(row["indexCode"]) == code
        ]
    try:
        data, source, stamp = payload(
            CNI, "https://www.cnindex.com.cn/", indexCode=code,
            startDate=start, endDate=end, frequency="day",
        )
        content = data["data"]
        if data["code"] != 200 or content["indexCode"] != code or not content["data"]:
            raise ValueError("no verified CNI history")
        return [(row[0], code, float(row[5]), source, stamp) for row in content["data"]]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return shenzhen_quote_fallback(code, start, end)


def shenzhen_quote_fallback(code, start, end):
    symbol = "sz" + code
    try:
        data, source, stamp = payload(
            QQ, "https://gu.qq.com/", param=f"{symbol},day,{start},{end},640",
        )
        rows = data["data"][symbol]["day"]
        if not rows:
            raise ValueError("empty Tencent history")
        return [(row[0], code, float(row[2]), source, stamp) for row in rows]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        raw, source, stamp = fetch(
            SINA, "https://finance.sina.com.cn/", symbol=symbol, scale=240, ma="no", datalen=640,
        )
        rows = json.loads(raw[raw.index("[{"):raw.rindex("}]") + 2])
        return [(row["day"], code, float(row["close"]), source, stamp)
                for row in rows if start <= row["day"] <= end]


def sse_shares(day, codes):
    data, source, stamp = payload(
        SSE, "https://www.sse.com.cn/", **{
            "isPagination": "true", "pageHelp.pageSize": 10000, "pageHelp.pageNo": 1,
            "pageHelp.beginPage": 1, "pageHelp.cacheSize": 1, "pageHelp.endPage": 1,
            "sqlId": "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L", "STAT_DATE": day,
        },
    )
    return normalize_shares(data["result"], ("STAT_DATE", "SEC_CODE", "TOT_VOL"),
                            source, stamp, day, day, codes)


def normalize_shares(rows, fields, source, stamp, start, end, codes):
    day_field, code_field, size_field = fields
    observations = []
    for row in rows:
        day, code = row[day_field].strip(), row[code_field].strip()
        size = number(row[size_field])
        if code in codes and start <= day <= end and size is not None and size > 0:
            units = size * 10_000
            if units != units.to_integral_value():
                raise ValueError("exchange share quantity is fractional")
            observations.append((day, code, int(units), source, stamp))
    return observations


def szse_shares(code, start, end, fresh=False):
    page = 1
    observations = []
    while True:
        params = {"SHOWTYPE": "JSON", "CATALOGID": "fund_jjgm", "TABKEY": "tab1",
                  "txtDm": code, "txtStart": start, "txtEnd": end, "PAGENO": page}
        if fresh:
            params["random"] = int(time.time() * 1000)
        try:
            data, source, stamp = payload(SZSE, "https://fund.szse.cn/", **params)
            if fresh and not data[0]["data"]:
                raise ValueError("SZSE fund portal returned no observations on retry")
        except (OSError, ValueError, IndexError, KeyError, TypeError):
            data, source, stamp = payload(SZSE_MARKET, "https://www.szse.cn/", **params)
        report = data[0]
        meta = report["metadata"]
        if meta["catalogid"] != "fund_jjgm" or int(meta["pageno"]) != page:
            raise ValueError("unexpected SZSE report page")
        observations.extend(normalize_shares(
            report["data"], ("size_date", "fund_code", "current_size"),
            source, stamp, start, end, {code},
        ))
        if page >= int(meta["pagecount"] or 1):
            return observations
        page += 1


def nav_history(code, start, end):
    page = 1
    observations = []
    while True:
        data, source, stamp = payload(
            FUND + "lsjz", F10, fundCode=code, pageIndex=page, pageSize=20,
            startDate=start, endDate=end,
        )
        if data.get("ErrCode") != 0:
            raise ValueError("NAV endpoint reported an error")
        count = int(data["TotalCount"])
        rows = (data["Data"] or {}).get("LSJZList", [])
        if count and not rows:
            raise ValueError("NAV pagination returned an empty page")
        for row in rows:
            day, nav = row["FSRQ"], number(row["DWJZ"])
            if start <= day <= end and nav is not None and nav > 0:
                event = " ".join(
                    str(row[key]) for key in ("FHFCZ", "FHFCBZ", "DTYPE", "FHSP") if row.get(key)
                )
                observations.append((day, code, float(nav), event, source, stamp))
        if page * 20 >= count:
            return observations
        page += 1


def date_windows(start, end, days=85):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    while first <= last:
        stop = min(last, first + timedelta(days=days - 1))
        yield first.isoformat(), stop.isoformat()
        first = stop + timedelta(days=1)


def run_jobs(jobs, workers=6):
    """Yield each target's rows or the error with the target's identity."""
    def collect(job):
        key, call, args = job
        try:
            return key, call(*args), None
        except (OSError, ValueError, TypeError, KeyError, IndexError) as error:
            return key, [], f"{type(error).__name__}: {error}"
    with ThreadPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(collect, jobs)
