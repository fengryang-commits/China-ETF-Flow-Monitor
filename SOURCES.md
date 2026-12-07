# 数据来源核验

核验以中国交易日标记。首版采集区间为 2025-11-07 至 2026-12-02，共 260 个交易日。首日用作前值，展示 2025-11-10 起的 259 个交易日。14 只基金共 3,640 个份额观测、3,640 个单位净值观测及 3,626 个日度净申赎估算，10 条指数各有 260 个收盘观测。固定基金清单和上市日见 [data/funds.json](data/funds.json)。

| 数据 | 实测结果与处理 |
| --- | --- |
| [上交所 ETF 规模](https://www.sse.com.cn/assortment/fund/list/etfinfo/scale/) | 官网查询接口 `query.sse.com.cn/commonQuery.do`，按 `STAT_DATE` 取收市清算份额。验证 11 只沪市基金，返回 `TOT_VOL` 单位万份。无需账户。范围内均有数据；更早覆盖未在本次全量核验中确认。 |
| [深交所基金专区](https://fund.szse.cn/) | `ShowReport` 的 `fund_jjgm` 分页区间报告，`size_date` 与 `current_size` 分别是日期和万份。采集 3 只深市基金，每个日期窗口最长 85 个自然日。验证过分页和含空格基金代码。未实测十年边界。 |
| [天天基金历史净值](https://fundf10.eastmoney.com/jjlsjz_510300.html) | `f10/lsjz` 每页实际为 20 条，按净值日 `FSRQ` 和未复权单位净值 `DWJZ` 采集，记录分红或折算事件字段。只使用单位净值，遇份额单位可能变化且无已确认比例时停止计算。 |
| [中证指数](https://www.csindex.com.cn/) 和 [国证指数](https://www.cnindex.com.cn/module/index-detail.html?act_menu=1&indexCode=399006) | 中证官网历史收盘提供 8 条指数，采用沪深300共同交易日。国证官网历史行情提供深证成指与创业板指，其收盘与腾讯证券的抽样值在报价精度内相符。若国证请求失败，按顺序尝试腾讯证券与新浪财经，并保留来源。 |
| [沪深 300 市场日报](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/researches/files/zh_CN/csiindexdailyreport20261204.pdf#page=2) | 读取 `000300` 行的成分股总市值，单位为人民币亿元。逐日核验报告封面日期与官网历史收盘。用于估算监测 ETF 的规模占比。初始观测与采集时间见 `data/csi300-market-caps.csv`，后续在交易日更新中采集。 |
| [上交所科创 50 重点指数数据](https://query.sse.com.cn/commonQuery.do?isPagination=false&sqlId=COMMON_SSE_SJ_SZZS_ZDZSJYBBXXX) 和 [国证指数创业板指市场数据](https://www.cnindex.com.cn/zh_indices/sese/scale/index.html?act_menu=0&index_type=100) | 科创 50 取 `TOTAL_VALUE`，单位万亿元。创业板指取 `totalMarketValue`，单位元，由国证上一交易日接口标记日期。两者都与历史收盘核对，各日快照持续积累。科创 50 另有中证指数单张 2026-11-30 的总市值。 |
| [中证指数跟踪基金](https://www.csindex.com.cn/csindex-home/index-list/queryByIndexCode/000300) 和 [国证指数跟踪基金](https://www.cnindex.com.cn/info/fund?indexCode=399006&pageNum=1&rows=250) | 对照图使用 2026-12-04 交叉核验的沪深 300、创业板指和科创 50 境内被动 ETF 清单，共 25、15、17 只。逐日用同一日期交易所份额乘单位净值计算规模。全组须在册成员齐备，缺失日期留空。每日核对清单变动并在页面提示。 |
| [沪深 300 日收盘历史](https://www.csindex.com.cn/csindex-home/perf/index-perf?indexCode=000300&startDate=20111201&endDate=20261204) · [创业板指日收盘历史](https://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat?indexCode=399006&startDate=2011-12-01&endDate=2026-12-04&frequency=day) · [科创 50 基日](https://etf.sse.com.cn/fund/learning/introduce/c/5704326.shtml) | 长周期收盘从 2011 年 12 月或相应指数基日开始。历史占比补录使用 2022-12-30 至 2025-10-31 的 35 个沪深 300 月末实际日报、交易所场内份额和同日基金净值，仅覆盖有核验数据的四只监测 ETF。历史月末值之间保留日度缺口。 |
| [基金定期报告](https://fundf10.eastmoney.com/jjgg_510300_3.html) | 使用天天基金转录的真实报告持仓和行业配置，按相同报告期与公告日期连接。核验 14 只基金的 196 个股票/行业权重快照。报告从披露后首个交易日起用于估算，避免前视。行业按披露一级分类代码，个股按交易所后缀和六位代码合并。 |
| 同口径市场规模 | 沪深市场统计的范围和估算口径不统一。未确认每日全市场及每个指数的同口径规模分母，保持空值。 |

## 成分股总市值重建

创业板指和科创 50 的占比回填覆盖 2025-12-04 至 2026-12-04，各 243 个交易日。创业板样本取官方国证调样文件中的纳入及留任成员，调样记录的结束日仍采用当期名单。科创 50 以 2026-12-04 中证官方名单为起点，按上交所公告逐次还原四次季度调整，收盘后调样从下一交易日开始生效。[创业板官方调样文件](https://www.cnindex.com.cn/sample-detail/download-adjustment?indexcode=399006) · [科创 50 官方名单](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/cons/000688cons.xls)

科创 50 调样附件按生效时间依次为 2025-12-15、2026-03-16、2026-06-15、2026-09-14。倒推只使用公告列出的调入和调出名单。逐日要求全部 50 或 100 只实际样本均有数据。[2025 年 12 月](https://www.sse.com.cn/market/sseindex/diclosure/c/c_20251128_10800153.shtml) · [2026 年 3 月](https://www.sse.com.cn/market/sseindex/diclosure/c/c_20260227_10810439.shtml) · [2026 年 6 月](https://www.sse.com.cn/market/sseindex/diclosure/c/c_20260529_10820183.shtml) · [2026 年 9 月](https://www.sse.com.cn/market/sseindex/diclosure/c/c_20260828_10830242.shtml)

重建值为当日成分证券未复权收盘价乘境内总股数之和。逐股收盘价和当日总股本取东方财富个股估值历史 `RPT_VALUEANALYSIS_DET`。以已生效的 `RPT_F10_EH_EQUITY` 股本记录扣除境外及非 A 股份，存托凭证使用境内计价单位。逐日只保留合计市值、核验时间及同日官方指数收盘点位。独立核对中，创业板指在 2026-11-30 与国证样本市值合计相差约 0.0004%，在 12-04 与官方快照相差约 0.04%。科创 50 在 2026-11-30 和 12-04 与现有官方快照分别相差约 0.43% 和 0.09%。可用官方总值优先，483 个其余观测保存在 `data/index-cap-reconstructed.csv`。[东方财富个股估值](https://data.eastmoney.com/gzfx/detail/300750.html) · [股本结构示例](https://emweb.securities.eastmoney.com/PC_HSF10/CapitalStockStructure/PageAjax?code=SH688981) · [国证样本市值文件](https://www.cnindex.com.cn/sample-detail/download-history?indexcode=399006)

为使「全部境内被动 ETF」也覆盖这一年，另补录创业板九只 ETF 合计 481 个规模缺口。每笔由深交所场内份额和同日未复权单位净值计算，估算及逐笔来源保存在 `data/comparison-aum-backfill.csv.gz`。[深交所基金专区](https://fund.szse.cn/) · [单位净值历史](https://fundf10.eastmoney.com/jjlsjz_159205.html)

## 监测 ETF 历史规模

七只监测 ETF 的规模用交易所场内份额乘同日未复权单位净值。沪市历史按月取样，保留上市日。深市使用可获取的日频份额，早期月报份额对应的日期以月内倒数第二个交易日单位净值逐条核对。归档保存每笔规模估算、采集时间、份额和净值来源。虚线上每个观测点对应一个实际有数据的交易日。[上交所 ETF 历史规模](https://www.sse.com.cn/assortment/fund/list/etfinfo/scale/) · [深交所 ETF 统计月报样例](https://www.szse.cn/market/periodical/documents/P020180328477577679027.html) · [深交所基金专区](https://fund.szse.cn/) · [单位净值历史](https://fundf10.eastmoney.com/jjlsjz_159915.html)

`data/monitored-etf-history.csv.gz` 可通过 `python3 -m monitor.backfill_comparison --shanghai-monthly --cache /tmp/etf-history.sqlite --output /tmp/monitored-etf-history.csv.gz` 复核。命令缓存交易所已返回的记录，重复运行时继续检查失败的查询。

## 独立交叉核对

- 2026-12-01 至 2026-12-02，510300 基金份额从 5,610,288.77 万份变为 5,562,408.77 万份。前日单位净值 4.1591 元，推算净赎回 19.91 亿元。上交所基金档案显示相同份额；新浪独立列报当日单位净值 4.1529 元。[上交所 510300 档案](https://www.sse.com.cn/assortment/fund/list/etfinfo/basic/index.shtml?FUNDID=510300) · [新浪历史净值](https://stock.finance.sina.com.cn/fundInfo/view/FundInfo_LSJZ.php?symbol=510300)
- 2026-11-30，对 510300 的估算为净赎回 81.71 亿元，与《中国证券报》同日净流出超过 81 亿元相符。不同估算可能采用当日单位净值或收盘价；本项目固定使用前日单位净值。[中国证券报](https://epaper.cs.com.cn/zgzqb/images/2026-12/02/A05/zqDB0502.pdf)
- 2026-12-02，行业和个股对已观测绝对申赎金额的分配覆盖率分别为 97.39% 和 27.28%。个股季报仅覆盖披露的重仓股，排名代表已分配敞口。估算于网站发布时亦保留净额未分配项。
- 510300 的 2026 年第三季度报告披露日 2026-10-27，与上交所公告页相符。其 2026-09-30 报告权重从下一交易日使用。[上交所基金公告](https://www.sse.com.cn/assortment/fund/list/etfinfo/basic/index.shtml?FUNDID=510300)

## 访问、时效与授权边界

- 上海和深圳交易所公示了非商业浏览和下载条件。公开端点无可用性承诺，且可能调整路径、分页或回补内容。东方财富网站声明限制转发其网站内容。发布包保存本项目的估算和核验所需的基准、来源链接及日期，不附上游原始响应、单位净值序列或完整权重表。衍生研究输出保持非商业用途。[上交所声明](https://www.sse.com.cn/home/legal/) · [深交所声明](https://www.szse.cn/application/laws/) · [东方财富声明](https://about.eastmoney.com/home/disclaimer)
- 交易所在收市清算后公布份额。以次日上午检查为主，工作日午后及晚间复查；基金规模和净值可能异步发布。日度接口未给出精确发布日期或时间的明细保留空值。定期报告权重记录可核验的公告日。
- [Tushare ETF份额和规模](https://tushare.pro/document/2?doc_id=408) 有独立接口、积分门槛和次日上午发布说明。当前未开通，历史数据及使用授权未实测，未作为生产后备。交易所份额或基金净值临时缺失时保留上一次成功记录及其来源，缺少有效观测的交易日保持空值。
