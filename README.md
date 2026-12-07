# A股 ETF 资金流向监测 | China ETF Flow Monitor

## Goal
An independent online dashboard for daily A-share market flow research. Compare broad-based ETF net subscriptions/redemptions with same-session index returns, track historical divergences, and estimate industry/stock exposure changes. Not a trading recommendation or proof of 国家队 activity.

## Approved UI
1. Header: trade date, retrieval time (Asia/Shanghai), source status, fund coverage (count and verified AUM share), pool net subscriptions, Shanghai Composite level and return, Shenzhen Component and ChiNext return, largest inflow group. No unrelated market totals presented as pool totals.
2. Main chart: eight index groups, diverging horizontal net-flow bars, aligned index return column. Click group for its constituent ETFs; sort by flow or index category. Toggle daily/5 trading days/20 trading days/YTD; returns must use matching intervals. Shanghai Composite is a benchmark, not a ninth ETF group. 
3. Historical chart: select group or fund, 1m/3m/6m/1y/YTD; two vertically aligned panels with shared dates: daily net flow bars and cumulative flow, rebased index level (base 100) separately. Tooltips, date range, missing-data gaps and coverage. Do not sum overlapping cumulative windows; use daily observations.
   The 场内份额 view uses each ETF’s exchange-reported total listed units alongside its tracked index. Inspect a date for the absolute share level, verified adjacent-session change, index close and return, and observation sources. Listed units cover all holders. Named holders are reported as of disclosure periods in fund reports and cannot be inferred from daily unit changes.
4. Exposure: diverging industry and stock top five inflow/outflow, selectable pool/group. Aggregate overlapping securities by stable identifiers, disclose weight date and coverage. Use actual disclosed weights or valid PCF basket estimates; no fabrication when weights unavailable.
5. The ETF daily table shows all 14 funds by default with estimated net subscriptions, share changes and tracked-index returns. Additional columns show 5d/20d/YTD, prior AUM, flow/AUM and sources. Export CSV. The 逆势申购 marker requires a verified share increase and negative tracked-index return on the same session.

The history panel links named Huijin disclosures and documented holding bounds for 510300. Report and exchange dates are evidence cutoffs. The reduction lower bound is the combined holdings of the two named entities reported at 2025 year-end less the later maximum supportable by exchange or report data.

## Universe and data
`data/funds.json` defines the initial 14 products (8 groups). Confirm each code, manager and index on exchange/fund issuer sources. In particular 563360 is confirmed as 华泰柏瑞中证A500ETF on https://www.sse.com.cn/assortment/fund/list/etfinfo/basic/index.shtml?FUNDID=563360 .

First investigate actual usable sources: SSE https://www.sse.com.cn/ , SZSE https://www.szse.cn/ , fund issuers, CSI https://www.csindex.com.cn/ , public market data and reputable reported net-subscription data. Inspect actual endpoints, terms, history depth, and timezone/release lag; these are starting points, not verified machine-readable APIs. Prefer official sources, then documented permissible alternatives. Avoid relying on fragile undocumented endpoints without a fallback. Store source URLs and publication times at observation level. Never use screenshots, prior chat numbers or synthetic data as production observations.

Daily schema: trade_date, fund_code, shares_outstanding (units), nav_cny, aum_cny, flow_cny, flow_method, published_at, retrieved_at, source_url, quality_flag. Index schema: trade_date, index_id, close, daily_return, source_url, retrieved_at. Weights: as_of, fund_code or index_id, security_id, security_name, industry_scheme, industry, weight, source_url, type. Maintain point-in-time fund-universe membership, exchange calendar, changes and corrections.

Net flow estimate = (shares_t - shares_previous_session) × NAV_previous_session; adjust for splits and corporate actions, require comparable share units and adjacent sessions; otherwise null. Prefer explicitly disclosed reliable flows with documented definition. Aggregate only observed values, show coverage, never represent partial sums as full totals. Convert yuan to 亿元 at presentation (divide by 1e8). Do not equate change in AUM, turnover or secondary-market order imbalance with net creations. Pool coverage = selected fund AUM / relevant total domestic broad-based ETF AUM on same date and scope; also per-index share. No denominator means unknown. Not a census of all funds or policy investors.

Exposure estimate = net flow × dated constituent weight; PCF is a creation/redemption basket and may differ from portfolio; document valuation, cash substitution, coverage, residual/unallocated exposures. Map industries consistently. Not stock trade flow; in-kind creation can be securities transfer. Avoid hindsight weights. No national-team attribution without credible investor disclosures.

## Engineering plan / milestones
- M1: Verify sources, metadata, access, historical coverage and 14 ETF daily sample. Build Python collectors with retries, source auditing, trading-calendar checks and tests. Backfill at least 1 year if reliable; otherwise show actual available period. Persist normalized local SQLite or versioned Parquet/CSV, export compact JSON for static frontend. Make ingestion idempotent; handle missing values, late releases and revisions.
- M2: Implement charts and interactive drill-down against verified data; finish mobile layout. Use lightweight SVG/JS or bundled chart library; avoid runtime dependencies on CDNs inaccessible in mainland China. Include data source and freshness panel. The starter HTML currently only has empty-state UI and group selection; do not treat it as a complete dashboard.
- M3: Add exposure methodology, coverage and history, tests for share units, aggregate totals, corporate actions, returns and weights. Keep unverified data out of production. Validate end-to-end on real observations and compare independently.
- M4: Create a separate GitHub repository `China-ETF-Flow-Monitor` if the user authorizes it, publish on GitHub Pages or another agreed host. Add GitHub Actions scheduled daily after mainland trading and retry when publication is delayed; calendar-aware, skip duplicates and nontrading sessions, retain last successful dataset with visible stale warning if ingestion fails. Verify link and desktop/mobile. GitHub Pages accessibility from mainland China is not guaranteed; test or document alternative hosting. No secrets in repository; use environment/Actions secrets if needed. Keep deployment separate from China Indicators unless user explicitly requests integration.

## Acceptance
A real, working website with same-date verified flow/return comparisons for the 14 ETF universe (missing coverage explicit), selectable charts and source links, historical data, exposure estimates where supportable, automated daily refresh and documented failures. A mockup alone is not completion. Provide repository and actual live URL only after verified. Report exact limitations.

## 运行与维护

[打开线上仪表盘](https://fengryang-commits.github.io/China-ETF-Flow-Monitor/)

本仓库保存 14 只基金的静态网页、Python 数据采集和 GitHub Pages 工作流。采集与发布均无需常驻电脑或第三方图表 CDN。[数据核验、来源与覆盖边界](SOURCES.md)

首页的「沪深 300 ETF · 5 日净申赎强度」同时显示金额、占期初规模比例、同期指数涨跌及其余基金的合计。异常以当前窗口开始前的最近 120 个完整 5 日窗口的绝对强度第 95 百分位判定。同向重叠窗口合并，历史图标出异常区间和 510300 持仓披露的可核验截至日。

「ETF 对照」支持沪深 300、创业板指和科创 50。左轴为实际收盘点位，右轴默认显示监测组的 ETF 规模占对应指数成分股总市值（%），也可切换 ETF 规模（亿元）。可选监测组、当前核验的全部境内被动 ETF 或单只产品。完整清单按中证指数和国证指数的跟踪基金分类核对，剔除联接、LOF、增强及境外基金。历史按已核验上市日期纳入，规模或成分股总市值缺失时占比留空。[数据来源](SOURCES.md)

沪深 300 使用中证指数日度报告。创业板指和科创 50 已回填 2025-12-04 至 2026-12-04 的 243 个交易日，按当日指数样本汇总成分股市值，并在已取得官方同日总市值的日期优先采用官方值。公开市值接口继续为盘后更新提供最近交易日快照。ETF 对照的扩展基金单独计算规模，日表和净申赎信号仍按原有监测池计算。

对照图区间可选 5 年和 15 年。沪深 300 与创业板指的收盘从 2011 年 12 月开始，科创 50 从 2019 年 12 月 31 日基日开始。沪深 300 的四只监测基金及其单只选项还覆盖 2022 年 12 月至 2025 年 10 月的已核验月末占比。对照图按需加载长历史，发布时分别归档新增收盘、可核验的 ETF 规模和成分股总市值。

15 年区间内选择「监测的 ETF」与右轴「ETF 规模（亿元）」可查看七只监测基金的上市以来规模。历史沪市份额按月取样，深市保留可获取的日频份额并以早期交易所月报补充。虚线连接实际月度观测，鼠标或方向键查看各点日期与来源。当日合计覆盖当天已上市的全部监测 ETF。占比仍要求同日成分股总市值。[历史数据来源](SOURCES.md)

```bash
python3 -m pip install -r requirements.txt
python3 -m monitor.update
python3 -m monitor.build --check
python3 -m http.server 8000 --directory dist
```

Python 3.11+，使用 pypdf 解析中证指数日报。更新将观测、查询审计和修订保存在 `state/observations.sqlite`，输出经校验的 `dist/market.json`。构建将页面摘要与按日期读取的敞口估算分开，以减少首屏下载。浏览器打开 <http://localhost:8000>。首次回填约 390 个自然日，受上游速率和访问地区影响。命令支持 `--start`、`--end`、`--db`、`--refresh-all` 和 `--export-only`。

```bash
python3 -m unittest discover -s tests
node --test tests/model.test.mjs
```

### 自动更新与故障处理

- GitHub Actions 在北京时间工作日 23:45 尝试更新当日数据，并在工作日 09:17 和 13:47 补采前一交易日及修订。上交所 ETF 总规模的公告更新时间为交易日 23:00。以官方沪深300历史行情为共同交易日历，排除误报的周末记录。回查最近 12 个自然日。深市当日份额缺失时发起新查询，基金专区返回空结果时尝试深交所主站。定期报告权重约一周复查一次，失败目标留到后续运行。[上交所 ETF 数据](https://etf.sse.com.cn/)
- 新数据必须通过发布检查才替换现有网站。相同数据版本跳过部署。成功发布后将日期和指纹记录到 `data/published.json`，保留发布记录并避免 GitHub 因仓库闲置停用定时任务。采集失败或缺少已发布的观测时保留上次数据并发布延迟提示，Actions 同时标记失败。浏览器也会在数据长时间未更新时显示延迟。
- 任一时间可从 `Actions → Refresh ETF monitor → Run workflow` 手动运行。Actions 的失败步骤列出来源、日期和基金。构建缓存可重新生成，且首次部署含 259 个已验证交易日的压缩快照。
- Pages Source 设置为 GitHub Actions。站点通过 HTTPS 提供，尚未专门安排中国大陆网络连通性测试；`dist/` 可按同样方式部署于其他静态 HTTPS 主机。
