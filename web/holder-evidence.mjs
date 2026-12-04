// Original fund filings and the exchange's closing share count.
export const holderFund = "510300";
export const reportedHolders = {
  asOf: "2025-12-31",
  published: "2026-03-31",
  holders: {
    "中央汇金投资": 35654598859,
    "中央汇金资管": 37858474974,
  },
  source: "https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-03-31/510300_20260331_W6CZ.pdf#page=75",
};

export const holderLimits = [
  {
    asOf: "2026-01-21",
    cap: 71977987700,
    basis: "上交所收市清算后场内总份额",
    sourceLabel: "上交所历史份额",
    source: "https://etf.sse.com.cn/fundlist/scalelist/index.shtml?code=510300",
  },
  {
    asOf: "2026-06-30",
    published: "2026-08-29",
    cap: 11660211416,
    basis: "中报披露的全部机构持有份额",
    sourceLabel: "基金中报第 60 页",
    source: "https://static.howbuy.com/gkxx/ggfile/2026/2026-8/2026-08-29/5497945.pdf#page=60",
  },
];

export const additionAnnouncements = [
  {
    published: "2023-10-23",
    summary: "中央汇金公告确认当日买入 ETF，未列明基金代码和份数。",
    sourceLabel: "财联社转引公告",
    source: "https://www.cls.cn/detail/1493201",
  },
  {
    published: "2025-04-07",
    summary: "中央汇金公告确认已再次增持 ETF，未列明具体代码、份数和交易日期。",
    sourceLabel: "新华社转引公告",
    source: "https://imgs.xinhuanet.com/fortune/20250407/81777dc25fde47c2b426ffe088fe68c0/c.html",
  },
];
