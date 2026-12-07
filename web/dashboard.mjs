import {DAY_MS, active, alignedReturn, archivedCapHistory, completeWindow, contrarianSubscription, etfCapHistory, exposure, flowSignalEvents,
  flowSignalWindows, groupFunds, historyStart, periodStart, shareHistory, signalGroup, signalLookback,
  signalPercentile, sumFlows} from "./model.mjs?v=3";
import {drawCapComparison, drawHistory} from "./chart.mjs?v=3";
import {additionAnnouncements, holderFund, holderLimits, reportedHolders} from "./holder-evidence.mjs";

const by = id => document.getElementById(id);
const number = new Intl.NumberFormat("zh-CN", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const clock = new Intl.DateTimeFormat("zh-CN", {timeZone: "Asia/Shanghai", year: "numeric",
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
const format = value => value == null ? "—" : number.format(Math.abs(value) < .005 ? 0 : value);
const signed = (value, suffix = "") => value == null ? "—" : (value >= .005 ? "+" : "") + format(value) + suffix;
const yi = value => value == null ? null : value / 1e8;
const signClass = value => value > 0 ? "positive" : value < 0 ? "negative" : "";
const periodLabels = {"1": "单日", "5": "近 5 日", "20": "近 20 日", ytd: "年初至今"};
const historyLabels = {"1": "1 个月", "3": "3 个月", "6": "6 个月", "12": "1 年", ytd: "年初至今"};
const capHistoryLabels = {...historyLabels, "60": "5 年", "180": "15 年"};
const stamp = value => value ? clock.format(Date.parse(value)) : "未披露";
const quality = {estimated: "估算", missing_input: "缺份额或净值",
  outside_membership: "未上市或未纳入", unverified_share_conversion: "份额折算待核",
  confirmed_split_adjusted: "已按折算调整"};

const exposureCache = new Map();
let requestedExposure = 0;
let data, end, group = signalGroup, selected = group, period = "1", range = "1", historyMode = "flow";
let signalWindows, signalEvents, openSignalHistory;
let capIndexes, capRange = "12";
let comparisonHistory, historyRequest;
function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text != null) element.textContent = text;
  return element;
}

function link(text, href) {
  const a = node("a", "", text);
  if (/^https:\/\//.test(href ?? "")) a.href = href;
  a.target = "_blank";
  a.rel = "noreferrer noopener";
  return a;
}

function btn(text, cb, className, pressed) {
  const button = node("button", className, text);
  button.type = "button";
  if (pressed != null) button.setAttribute("aria-pressed", String(pressed));
  button.addEventListener("click", cb);
  return button;
}

function segments(id, labels, initial, cb) {
  const host = by(id);
  const buttons = new Map();
  function select(key) {
    for (const [value, button] of buttons) button.setAttribute("aria-pressed", String(value === key));
    cb(key);
  }
  for (const [key, label] of Object.entries(labels)) {
    const button = btn(label, () => select(key), "", key === initial);
    buttons.set(key, button);
    host.append(button);
  }
  return select;
}

function tile(label, value, detail, polarity = null, lead = false) {
  const element = node("article", "metric" + (lead ? " lead" : ""));
  element.append(node("span", "label", label), node("strong", signClass(polarity), value),
    node("small", "", detail));
  return element;
}

function decideCoverage(entry) {
  if (!entry.count) return "待披露";
  return entry.count === entry.expected ? "已覆盖" : "部分覆盖";
}

function bar(value, max) {
  const track = node("div", "bar-track");
  track.setAttribute("aria-hidden", "true");
  if (value != null && value !== 0 && max > 0) {
    const fill = node("span", "bar-fill " + signClass(value));
    const width = Math.min(50, Math.abs(value) / max * 50);
    fill.style.width = width + "%";
    fill.style.left = (value > 0 ? 50 : 50 - width) + "%";
    track.append(fill);
  }
  return track;
}

const signalLabel = direction => direction > 0 ? "异常净申购" : "异常净赎回";
const daysLabel = (from, to) => data.days[from] + " 至 " + data.days[to];

function renderSignals() {
  signalEvents = flowSignalEvents(signalWindows, end);
  const current = signalWindows[end];
  by("signal-window").textContent = current ? daysLabel(current.start, end) : data.days[end] + " · 需满 5 个交易日";
  by("signal-metrics").replaceChildren(
    tile("估算净申赎 · 亿元", signed(yi(current?.amount)),
      current ? "覆盖 " + current.count + " / " + current.expected + " 基金-交易日" : "窗口历史不足", current?.amount),
    tile("占期初规模", signed(current?.strength, "%"),
      current?.threshold == null ? "需 " + signalLookback + " 个早于本区间的完整窗口"
        : "历史绝对强度第 " + signalPercentile + " 百分位 " + format(current.threshold) + "%", current?.strength),
    tile("沪深 300 指数同期涨跌", signed(current?.indexReturn, "%"),
      "其余 " + (data.funds.length - groupFunds(data, signalGroup).length) + " 只合计 "
      + (current?.peerAmount == null ? "—" : signed(yi(current.peerAmount), " 亿元")), current?.indexReturn));
  const status = by("signal-status");
  if (current?.direction) status.textContent = signalLabel(current.direction) + " · " + current.aligned + " / " + current.members + " 只同向";
  else if (current?.strength != null && current.threshold != null) status.textContent = "本窗口绝对强度在历史阈值内";
  else if (current && current.strength == null) status.textContent = "5 日强度待补齐基金申赎或期初规模";
  else status.textContent = "历史样本尚不足以判定异常";

  const events = signalEvents.slice(0, 5).map(({start, end, direction, peak}) => {
    const card = node("article", "signal-event");
    const title = node("h4", signClass(direction), signalLabel(direction));
    const dates = node("span", "subtle", daysLabel(start, end));
    const values = node("p", "signal-values " + signClass(direction),
      signed(yi(peak.amount), " 亿元") + " · " + signed(peak.strength, "%"));
    const details = node("p", "subtle", "峰值窗口 " + daysLabel(peak.start, peak.end)
      + " · 指数 " + signed(peak.indexReturn, "%") + " · " + peak.aligned + " / " + peak.members + " 只同向");
    const peers = node("p", "subtle", "其余 " + (data.funds.length - peak.members) + " 只合计 "
      + signed(yi(peak.peerAmount), " 亿元"));
    const open = btn("查看历史图", () => openSignalHistory(peak.end, end), "fund-select");
    open.setAttribute("aria-label", "查看 " + dates.textContent + " " + title.textContent + " 的历史图");
    card.append(title, dates, values, details, peers, open);
    return card;
  });
  by("signal-events").replaceChildren(...(events.length ? events : [node("p", "subtle", "截至该交易日，暂无可标记的异常区间。") ]));
}

function setCapFunds() {
  const index = capIndexes[by("cap-index").value];
  const monitored = groupFunds(data, index.name);
  const scope = by("cap-selection");
  scope.replaceChildren(new Option("监测的 " + monitored.length + " 只合计", "monitored"));
  if (index.source) scope.add(new Option("全部境内被动 ETF（" + index.funds.length + " 只）", "all"));
  for (const fund of index.funds) scope.add(new Option(fund.code + " · " + fund.manager, fund.code));
  scope.value = "monitored";
  by("cap-metric").value = "ratio";
}

async function selectCapRange(range) {
  capRange = range;
  renderCapComparison();
  if (!(Number(range) > 12) || comparisonHistory || historyRequest) return;
  by("cap-coverage").textContent += " · 正在读取长周期历史";
  try {
    historyRequest = fetch("./comparison-history.json?v=4", {cache: "no-cache"}).then(response => {
      if (!response.ok) throw new Error("comparison archive " + response.status);
      return response.json();
    });
    comparisonHistory = await historyRequest;
    renderCapComparison();
  } catch (error) {
    if (Number(capRange) > 12) by("cap-coverage").textContent += " · 长周期数据暂未载入，重新选择区间可重试";
    console.error(error);
  } finally {
    historyRequest = null;
  }
}

function renderCapComparison() {
  const indexId = by("cap-index").value;
  const index = capIndexes[indexId];
  const selected = by("cap-selection").value;
  const metric = by("cap-metric").value;
  const showAum = metric === "aum";
  const codes = selected === "monitored" ? groupFunds(data, index.name)
    : selected === "all" ? index.funds.map(fund => fund.code) : [selected];
  const rosterCutoff = selected === "all" && index.catalogChanged
    ? index.checkedAt?.slice(0, 10) ?? data.comparison.asOf : null;
  const start = historyStart(data.days, end, capRange);
  let series = etfCapHistory(data, codes, start, end, indexId, rosterCutoff);
  if (Number(capRange) > 12 && comparisonHistory) {
    series = archivedCapHistory(comparisonHistory[indexId], codes, selected, data.days[start]).concat(series);
    series = series.slice(historyStart(series.map(row => row.day), series.length - 1, capRange));
  }
  const covered = series.filter(row => row[metric] != null);
  const capUrl = row => row.capUrl ?? (row.capSource && data.sources[row.capSource[0]]);
  const reconstructedCap = row => capUrl(row)?.endsWith("#成分股总市值重建");
  const monthly = row => showAum ? row.aumMonthly : row.monthEnd;
  const capPercent = value => value.toFixed(indexId === "000688" ? 2 : 3) + "%";
  const capName = index.name === signalGroup ? "沪深 300" : index.name === "科创50" ? "科创 50" : index.name;
  const metricName = showAum ? "规模" : "占比";
  by("cap-title").textContent = capName + " ETF " + (showAum ? "规模" : "规模占比") + " × 指数点位";
  by("cap-index-label").textContent = "左轴 · " + capName + " 收盘点位";
  by("cap-metric-label").textContent = showAum ? "右轴 · ETF 规模（亿元）" : "右轴 · ETF 规模占成分股总市值（%）";
  by("cap-window").textContent = series[0].day + " 至 " + series.at(-1).day;
  let coverage = covered.length
    ? metricName + "覆盖 " + covered.length + " / " + series.length + " 个交易日 · 最新可算 " + covered.at(-1).day
    : showAum ? "所选区间没有齐备的当日 ETF 规模" : "所选区间没有可计算占比的同日 ETF 规模和成分股总市值";
  if (Number(capRange) > 12 && covered.length) coverage += " · 最早可算 " + covered[0].day;
  if (!showAum && covered.length < series.length) {
    coverage += " · 成分股总市值 " + series.filter(row => row.totalCap != null).length + " / " + series.length + " 日";
  }
  if (covered.some(monthly)) coverage += showAum ? " · 虚线连接历史月度观测" : " · 早期部分为月末观测";
  if (!showAum && covered.some(reconstructedCap)) coverage += " · 部分市值按当日成分股汇总";
  if (selected === "all") coverage += rosterCutoff ? " · 跟踪基金清单有变动，待核对" : " · 清单核对至 "
    + (index.checkedAt?.slice(0, 10) ?? data.comparison.asOf);
  by("cap-coverage").textContent = coverage;
  const observations = by("cap-observations");
  observations.hidden = showAum || !covered.length || covered.length > 5 || covered.length === series.length;
  observations.textContent = observations.hidden ? "" : "区间内已核验占比 · "
    + covered.map(row => row.day + " " + capPercent(row.ratio)).join(" · ");
  drawCapComparison(by("cap-chart"), series, row => {
    by("cap-tip").textContent = row.day + " · 指数 " + (row.close == null ? "—" : format(row.close) + " 点")
      + " · ETF 规模 " + (row.aum == null ? "—" : format(yi(row.aum)) + " 亿元")
      + (!showAum || row.ratio != null ? " · ETF 规模占比 " + (row.ratio == null ? "—" : capPercent(row.ratio)) : "")
      + (!showAum || row.totalCap != null ? " · 成分股总市值 " + (row.totalCap == null ? "—" : format(row.totalCap / 1e12) + " 万亿元") : "")
      + (reconstructedCap(row) ? "（逐股汇总）" : "")
      + (codes.length > 1 && row.expected ? " · ETF 覆盖 " + row.count + " / " + row.expected + " 只" : "")
      + (monthly(row) && row[metric] != null ? (showAum ? " · 月度归档观测" : " · 月末观测") : "");
    const links = [];
    const capSourceUrl = capUrl(row);
    const indexUrl = row.indexUrl ?? (row.indexSource && data.sources[row.indexSource[0]]);
    if (capSourceUrl) links.push(link("当日成分股总市值", capSourceUrl +
      (index.name === signalGroup ? "#page=2" : "")));
    if (indexUrl) links.push(link("当日指数来源", indexUrl));
    const shareUrls = new Set();
    for (const [code, [shareUrl, navUrl]] of row.aumSources ?? []) {
      if (!shareUrls.has(shareUrl)) links.push(link(code + " 份额来源", shareUrl));
      shareUrls.add(shareUrl);
      links.push(link(code + " 净值来源", navUrl));
    }
    if (index.source) links.push(link("跟踪 ETF 清单来源", index.source));
    by("cap-sources").replaceChildren(...links);
  }, {showAum});
}

function periodStats(codes, start, selectedPeriod) {
  const stats = sumFlows(data, codes, start, end);
  if (!completeWindow(data, start, end, selectedPeriod)) return {...stats, truncated: true};
  return stats;
}

function selectFund(code) {
  selected = code;
  by("selection").value = code;
  renderHistory();
  by("history").scrollIntoView({block: "start"});
}

function overview() {
  const day = data.days[end];
  const pool = data.funds.filter(fund => active(fund, day)).map(fund => fund.code);
  const metrics = sumFlows(data, pool, end, end);
  const coveredAum = pool.map(code => data.flows[code][end][3]).filter(value => value != null);
  const benchmark = Object.fromEntries(["上证综指", "深证成指", "创业板指"].map(name => {
    const id = data.indexes[name];
    return [name, {close: data.quotes[id][end][0], ret: alignedReturn(data, id, end, end)}];
  }));
  const positive = Object.keys(data.groups).map(name => ({name, ...sumFlows(data, groupFunds(data, name), end, end)}))
    .filter(item => item.total > 0).sort((a, b) => b.total - a.total);
  const leader = positive[0];
  const amount = coveredAum.reduce((sum, value) => sum + value, 0);
  const denominator = data.denominators?.[day]?.pool;
  const marketCoverage = denominator > 0 && coveredAum.length === pool.length ? 100 * amount / denominator : null;
  by("metrics").replaceChildren(
    tile("监测池净申赎 · 亿元", signed(yi(metrics.total)), decideCoverage(metrics) + " · " +
      metrics.count + " / " + metrics.expected + " 只", metrics.total, true),
    tile("基金数据覆盖", metrics.count + " / " + pool.length, "可估算规模 " + coveredAum.length + " / " + pool.length + " 只"),
    tile("上证综指 · 点", format(benchmark["上证综指"].close), "涨跌 " + signed(benchmark["上证综指"].ret, "%")),
    tile("宽基市场规模覆盖", marketCoverage == null ? "—" : format(marketCoverage) + "%",
      marketCoverage == null ? "同日市场分母未核实" : "已核验同口径分母"),
    tile("深证成指", signed(benchmark["深证成指"].ret, "%"), format(benchmark["深证成指"].close) + " 点", benchmark["深证成指"].ret),
    tile("创业板指", signed(benchmark["创业板指"].ret, "%"), format(benchmark["创业板指"].close) + " 点", benchmark["创业板指"].ret),
    tile("最大已观察净流入组", leader?.name ?? "—", leader ? signed(yi(leader.total)) + " 亿元" : "无可显示净流入", leader?.total),
    tile("已观测监测池规模 · 亿元", coveredAum.length ? format(yi(amount)) : "—", "挂牌份额 × 单位净值")
  );
  const stale = data.publicationStatus === "delayed"
    || Date.now() - Date.parse(data.checkedAt) > 90 * 3600 * 1000
    || Date.now() - Date.parse(data.days[data.latest]) > 5 * DAY_MS;
  const benchmarkMissing = Object.values(benchmark).some(item => item.ret == null);
  const pending = data.latest < data.latestIndex;
  const partial = metrics.count < metrics.expected || benchmarkMissing;
  const status = by("status");
  status.textContent = stale ? "更新延迟 · 显示上次数据" : pending ? "最新交易日份额待核" :
    partial ? "来源部分覆盖" : "来源已更新";
  status.classList.toggle("warn", stale || pending || partial);
  by("timestamp").textContent = "采集检查 " + stamp(data.checkedAt) + "（上海时间）";
}

function renderFlows() {
  const start = periodStart(data.days, end, period);
  const valid = completeWindow(data, start, end, period);
  const groups = Object.keys(data.groups).map(name => {
    const stats = periodStats(groupFunds(data, name), start, period);
    return {name, ...stats, ret: valid ? alignedReturn(data, data.groups[name], start, end) : null};
  });
  if (by("sort").value === "flow") groups.sort((a, b) => (b.total ?? -Infinity) - (a.total ?? -Infinity));
  const max = Math.max(0, ...groups.map(item => Math.abs(item.total ?? 0)));
  by("flow-window").textContent = data.days[start] + " 至 " + data.days[end] +
    (valid ? " · 分组可展开" : " · 历史区间不完整，已显示可用片段");
  by("flow-rows").replaceChildren(...groups.map(item => {
    const row = node("div", "flow-grid flow-row" + (item.name === group ? " selected" : ""));
    const button = btn(item.name, () => {
      group = item.name;
      selected = historyMode === "shares" ? groupFunds(data, group)[0] : group;
      by("selection").value = selected;
      renderFlows();
      renderHistory();
      by("flow-rows").querySelector('[aria-pressed="true"]')?.focus({preventScroll: true});
    }, "group-button", item.name === group);
    button.setAttribute("aria-controls", "group-detail");
    const flow = node("div", "flow-cell");
    const partial = item.count !== item.expected || item.truncated;
    const value = node("span", "flow-value " + signClass(item.total),
      signed(yi(item.total)) + (partial && item.count ? "*" : ""));
    value.title = decideCoverage(item) + " · " + item.count + " / " + item.expected + " 基金-交易日";
    flow.append(bar(item.total, max), value);
    row.append(button, flow, node("span", "index-value " + signClass(item.ret), signed(item.ret, "%")));
    return row;
  }));
  const members = data.funds.filter(fund => fund.group === group);
  const totals = periodStats(members.map(fund => fund.code), start, period);
  const groupDenominator = data.denominators?.[data.days[end]]?.[group];
  const groupAums = members.map(fund => data.flows[fund.code][end][3]);
  const groupCoverage = groupDenominator > 0 && groupAums.every(value => value != null)
    ? 100 * groupAums.reduce((sum, value) => sum + value, 0) / groupDenominator : null;
  by("group-detail").replaceChildren(node("strong", "", group),
    node("span", "", totals.count + " / " + totals.expected + " 基金-交易日"),
    node("span", "subtle", "同指数市场覆盖 " + (groupCoverage == null ? "—" : format(groupCoverage) + "%")),
    ...members.map(fund => {
      const result = periodStats([fund.code], start, period);
      return btn(fund.code + " " + fund.manager + " · " + signed(yi(result.total)),
        () => selectFund(fund.code));
    }));
  const complete = groups.filter(item => item.count && item.count === item.expected && !item.truncated && item.ret != null);
  const contrarian = complete.filter(item => item.total > 0 && item.ret < 0).map(item => item.name);
  const selling = complete.filter(item => item.total < 0 && item.ret > 0).map(item => item.name);
  const highest = complete.toSorted((a, b) => b.total - a.total)[0];
  const lowest = complete.toSorted((a, b) => a.total - b.total)[0];
  const insight = [];
  if (contrarian.length) insight.push(contrarian.join("、") + "指数下跌、ETF 净申购");
  if (selling.length) insight.push(selling.join("、") + "指数上涨、ETF 净赎回");
  if (highest?.total > 0 && lowest?.total < 0) insight.push("净流入以" + highest.name + "较多，净流出以" + lowest.name + "较多");
  by("interpretation").textContent = (insight.length ? insight.join("。") + "。" : "完整观测组未出现可概括的反向申赎。") +
    " * 表示区间或份额覆盖不全；空白值保留为缺失。";
}

function renderHistory(inspectDay = null) {
  const fund = data.funds.find(item => item.code === selected);
  const start = historyStart(data.days, end, range);
  const label = fund ? fund.code + " " + fund.manager + " · " + fund.group : selected;
  const truncated = start === 0 && (range === "ytd"
    ? !completeWindow(data, start, end, range)
    : Date.parse(data.days[end]) - Date.parse(data.days[0]) < Number(range) * 30 * DAY_MS);
  by("history-window").textContent = label + " · " + data.days[start] + " 至 " + data.days[end]
    + (truncated ? " · 已显示可用历史" : "");
  const showShares = historyMode === "shares";
  by("history-title").textContent = showShares ? "ETF 场内份额 × 指数走势" : "历史资金流 × 指数走势";
  by("flow-legend").hidden = showShares;
  by("share-legend").hidden = !showShares;
  const showSignals = !showShares && selected === signalGroup;
  by("signal-legend").hidden = !showSignals;
  by("history-observation-sources").hidden = !showShares;
  if (showShares) {
    renderShareChart(fund, start);
    return;
  }

  const codes = fund ? [fund.code] : groupFunds(data, selected);
  const indexId = data.groups[fund?.group ?? selected];
  const baseline = data.quotes[indexId].slice(start, end + 1).find(row => row[0] != null)?.[0];
  let total = 0, observed = 0, expected = 0;
  const series = data.days.slice(start, end + 1).map((day, offset) => {
    const i = start + offset;
    const daily = sumFlows(data, codes, i, i);
    const close = data.quotes[indexId][i][0];
    total += daily.total ?? 0;
    observed += daily.count;
    expected += daily.expected;
    return {day, daily: {...daily, value: daily.total}, cumulative: daily.count ? total : null,
      holderEvidence: showSignals && holderLimits.find(item => item.asOf === day),
      index: baseline > 0 && close > 0 ? 100 * close / baseline : null};
  });
  by("history-coverage").textContent = "覆盖 " + observed + " / " + expected
    + " 基金-交易日。累计线仅叠加已观测申赎，缺失交易日断开；浅色柱表示部分覆盖。指数按区间首个可用收盘重设为 100。";
  const bands = showSignals ? signalEvents.filter(event => event.end >= start)
    .map(event => ({start: Math.max(0, event.start - start), end: event.end - start, direction: event.direction})) : [];
  drawHistory(by("history-chart"), series, (row, offset) => {
    const window = showSignals ? signalWindows[start + offset] : null;
    by("history-tip").textContent = row.day + " · 日度 " + signed(yi(row.daily.value)) + " · 累计 "
      + signed(yi(row.cumulative)) + " · 指数 " + format(row.index) + " · 覆盖 "
      + row.daily.count + "/" + row.daily.expected
      + (window?.strength != null ? " · 5 日 " + signed(yi(window.amount), " 亿元") + " / " + signed(window.strength, "%") : "")
      + (window?.direction ? " · " + signalLabel(window.direction) : "")
      + (row.holderEvidence ? " · 510300 持仓核验截至日" : "");
  }, {bands, initialPoint: inspectDay == null ? undefined : inspectDay - start});
}

function renderShareChart(fund, start) {
  const series = shareHistory(data, fund, start, end);
  const limits = fund.code === holderFund ? holderLimits : [];
  for (const row of series) row.holderEvidence = limits.find(item => item.asOf === row.day);
  by("holder-legend").hidden = !series.some(row => row.holderEvidence);
  const observed = series.filter(row => row.shares != null).length;
  const expected = series.filter(row => active(fund, row.day)).length;
  by("history-coverage").textContent = "份额覆盖 " + observed + " / " + expected
    + " 个交易日。场内总份额包含所有持有人。二级市场成交可转移持有人，持有人身份以基金定期报告等公开披露为准。已标记的份额折算及缺失日期断线显示。";
  drawHistory(by("history-chart"), series, row => {
    const shares = row.shares == null ? "—" : format(yi(row.shares)) + " 亿份";
    const change = row.change == null ? "—" : signed(row.change / 1e4, " 万份");
    const close = row.close == null ? "—" : format(row.close) + " 点";
    by("history-tip").textContent = row.day + " · 场内总份额 " + shares
      + " · 日变动 " + change + (row.conversion ? "（份额折算）" : "")
      + " · " + fund.group + " " + close + "（" + signed(row.dailyReturn, "%") + "）"
      + (row.contrarian ? " · 逆势申购" : "")
      + (row.holderEvidence ? " · 截至该日的持仓核验" : "");
    const sources = [];
    if (row.shareSource) sources.push(link("当日份额来源", data.sources[row.shareSource[0]]));
    if (row.indexSource) sources.push(link("当日指数来源", data.sources[row.indexSource[0]]));
    by("history-observation-sources").replaceChildren(...sources);
  }, {showShares: true});
}

function renderHolderEvidence(openShareHistory) {
  const initial = Object.values(reportedHolders.holders).reduce((total, units) => total + units, 0);
  const announcement = node("article", "evidence-item");
  announcement.append(node("strong", "", "中央汇金公开确认买入"));
  for (const item of additionAnnouncements) {
    const line = node("p", "", item.published + " · " + item.summary + " ");
    line.append(link(item.sourceLabel, item.source));
    announcement.append(line);
  }
  const bounds = node("article", "evidence-item");
  bounds.append(node("strong", "", holderFund + " · 汇金两家账户持仓减少的时间范围"),
    node("p", "", reportedHolders.asOf + " 年报列出的中央汇金投资与中央汇金资管合持 "
      + format(yi(initial)) + " 亿份。年报披露日为 " + reportedHolders.published + "。"));
  for (const item of holderLimits) {
    const text = item.asOf + "，" + item.basis + "为 " + format(yi(item.cap))
      + " 亿份。据此推算，两家合计较年末至少减少约 " + format(yi(initial - item.cap))
      + " 亿份。" + (item.published ? "中报披露日为 " + item.published + "。" : "");
    bounds.append(node("p", "", text));
  }
  bounds.append(node("p", "subtle", "两次比较均以 2025 年末为起点。图上标示证据截至日，具体交易日、交易方式及各账户的实际变动仍待披露。"));
  const links = node("div", "source-links");
  links.append(link("2025 年报第 75 页", reportedHolders.source),
    ...holderLimits.map(item => link(item.sourceLabel, item.source)));
  bounds.append(links, btn("在份额图上查看", openShareHistory, "fund-select"));
  by("holder-evidence-items").replaceChildren(announcement, bounds);
}

async function getExposure(day) {
  if (!exposureCache.has(day)) {
    const request = fetch("./exposure/" + day + ".json").then(response => {
      if (!response.ok) throw new Error("exposure " + response.status);
      return response.json();
    }).catch(error => {
      exposureCache.delete(day);
      throw error;
    });
    exposureCache.set(day, request);
  }
  return exposureCache.get(day);
}

async function renderExposure() {
  const request = ++requestedExposure;
  const day = data.days[end];
  const start = periodStart(data.days, end, period);
  const scope = by("exposure-scope").value;
  by("exposure-window").textContent = (scope === "all" ? "监测池" : scope) + " · " +
    data.days[start] + " 至 " + data.days[end] + " · 亿元" +
    (completeWindow(data, start, end, period) ? "" : " · 区间不完整");
  const host = by("exposure-charts");
  host.replaceChildren(node("p", "subtle", "正在读取披露权重估算"));
  by("weight-links").replaceChildren();
  let ranks;
  try {
    ranks = await getExposure(day);
  } catch {
    if (request === requestedExposure) host.replaceChildren(node("p", "empty", "暂时无法读取该日敞口数据。"));
    return;
  }
  if (request !== requestedExposure) return;
  const cards = [], links = [];
  for (const [kind, title] of [["industries", "行业敞口"], ["stocks", "个股敞口"]]) {
    const result = exposure(ranks[scope][period], data.exposureDisclosures, kind);
    const card = node("div", "exposure-card");
    card.append(node("h3", "", title));
    const allocation = result.coverage == null ? "—" : format(result.coverage * 100) + "%";
    card.append(node("p", "rank-caption", "绝对申赎金额权重覆盖 " + allocation +
      " · 已配权 " + result.weighted + "/" + result.known + " 基金-交易日"));
    if (!result.weighted) {
      card.append(node("p", "empty", "该区间缺少可用于估算的申赎或权重。"));
    } else {
      const max = Math.max(0, ...[...result.inflows, ...result.outflows].map(item => Math.abs(item.amount)));
      for (const [label, rows] of [["净流入最多", result.inflows], ["净流出最多", result.outflows]]) {
        card.append(node("p", "rank-caption", label));
        if (!rows.length) card.append(node("p", "subtle", "暂无该方向的估算额"));
        for (const item of rows) {
          const row = node("div", "rank-row");
          const name = node("span", "", item.name);
          name.title = item.security;
          row.append(name, bar(item.amount, max), node("span", "amount " + signClass(item.amount), signed(yi(item.amount))));
          card.append(row);
        }
      }
      card.append(node("p", "rank-caption", "未分配净额 " + signed(yi(result.netResidual)) + " 亿元"));
    }
    cards.push(card);
    for (const report of result.reports) {
      const item = node("p");
      item.append(node("strong", "", report.code + " · " + title), document.createElement("br"),
        link("权重 " + report.asOf, report.source), " · ", link("披露 " + report.published, report.disclosure));
      links.push(item);
    }
  }
  by("exposure-charts").replaceChildren(...cards);
  by("weight-links").replaceChildren(...(links.length ? links :
    [node("p", "subtle", "所选区间暂无可用披露记录。")]));
}

function individual() {
  const periods = Object.keys(periodLabels);
  return data.funds.map(fund => {
    const values = periods.map(key => periodStats([fund.code], periodStart(data.days, end, key), key));
    const row = data.flows[fund.code][end];
    const dailyReturn = alignedReturn(data, data.groups[fund.group], end, end);
    return {fund, values, row, dailyReturn,
      contrarian: contrarianSubscription(row[1], dailyReturn, row[4]),
      ratio: row[0] != null && row[2] > 0 ? 100 * row[0] / row[2] : null};
  });
}

function renderTable() {
  const table = by("fund-table");
  const rows = individual();
  if (by("fund-sort").value === "flow") rows.sort((a, b) => (b.row[0] ?? -Infinity) - (a.row[0] ?? -Infinity));
  const covered = rows.filter(({row}) => row[0] != null).length;
  const watched = rows.filter(row => row.contrarian).length;
  by("fund-day").textContent = data.days[end] + " · 净申赎覆盖 " + covered + " / " + rows.length
    + " 只 · 逆势申购 " + watched + " 只";
  table.replaceChildren();
  for (const {fund, values, row, dailyReturn, contrarian, ratio} of rows) {
    const tr = table.insertRow();
    const head = node("th");
    head.scope = "row";
    const label = btn(fund.code + " " + fund.manager, () => selectFund(fund.code), "daily-name");
    const meta = node("span", "daily-meta", fund.group);
    if (contrarian) meta.append(node("span", "watch-label", "逆势申购"));
    head.append(label, meta);
    tr.append(head);
    for (const [value, unit] of [[yi(row[0]), ""], [yi(row[1]), ""], [dailyReturn, "%"]]) {
      const cell = tr.insertCell();
      cell.textContent = signed(value, unit);
      cell.className = signClass(value);
    }
    for (const item of values.slice(1)) {
      const cell = tr.insertCell(), mark = item.count && (item.count !== item.expected || item.truncated) ? "*" : "";
      cell.textContent = signed(yi(item.total)) + mark;
      cell.className = "extended-col " + signClass(item.total);
      cell.title = item.count + "/" + item.expected + " 基金-交易日";
    }
    for (const value of [format(yi(row[2])), signed(ratio, "%")]) {
      const cell = tr.insertCell();
      cell.textContent = value;
      cell.className = "extended-col";
    }
    const details = node("details");
    details.append(node("summary", "", "来源"),
      link("产品档案", fund.source), document.createElement("br"),
      node("span", "subtle", quality[row[4]] ?? row[4]));
    for (const [index, label] of [[5, "当日份额"], [6, "前日份额"], [7, "当日净值"], [8, "前日净值"]]) {
      const item = row[index];
      if (!item) continue;
      const a = link(label, data.sources[item[0]]);
      a.title = "采集 " + stamp(item[1]) + " / 发布时间 " + stamp(item[2]);
      details.append(" ", a);
    }
    const cell = tr.insertCell();
    cell.className = "extended-col";
    cell.append(details);
  }
}

function downloadCsv() {
  const columns = ["交易日", "基金代码", "公司", "指数", "单日净申赎(元)", "5日净申赎(元)",
    "20日净申赎(元)", "年初以来净申赎(元)", "各区间覆盖(已观测/应有)", "份额变化(份)", "前日规模(元)",
    "申赎占规模(%)", "质量", "当日份额来源", "当日净值来源", "份额采集时间", "净值采集时间",
    "跟踪指数涨跌(%)", "观察标记"];
  const rows = individual().map(({fund, values, row, ratio, dailyReturn, contrarian}) => [data.days[end], fund.code, fund.manager,
    fund.group, ...values.map(item => item.total == null ? null : item.total.toFixed(2)),
    values.map(item => item.count + "/" + item.expected + (item.truncated ? "*" : "")).join(" "),
    row[1], row[2], ratio, quality[row[4]], row[5] && data.sources[row[5][0]],
    row[7] && data.sources[row[7][0]], row[5]?.[1], row[7]?.[1],
    dailyReturn?.toFixed(6), contrarian ? "逆势申购" : ""]);
  const quote = value => '"' + String(value ?? "").replaceAll('"','""') + '"';
  const csv = [columns, ...rows].map(row => row.map(quote).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff", csv], {type: "text/csv;charset=utf-8;"}));
  const a = node("a");
  a.href = url;
  a.download = "china-etf-flow-" + data.days[end] + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function render() {
  overview();
  renderSignals();
  renderFlows();
  renderCapComparison();
  renderHistory();
  renderExposure();
  renderTable();
}

async function start() {
  try {
    const response = await fetch("./dashboard.json", {cache: "no-cache"});
    if (!response.ok) throw new Error("snapshot " + response.status);
    data = await response.json();
    if (data.schema !== 1 || !data.days.length) throw new Error("unsupported dataset");
    end = data.latest;
    signalWindows = flowSignalWindows(data);
    const sessions = by("session");
    for (let i = data.days.length - 1; i >= 0; i--) sessions.add(new Option(data.days[i], String(i)));
    sessions.value = String(end);
    sessions.disabled = false;
    sessions.addEventListener("change", event => {
      end = Number(event.target.value);
      render();
    });
    const indexOptions = node("optgroup");
    indexOptions.label = "指数分组";
    for (const name of Object.keys(data.groups)) {
      indexOptions.append(new Option(name, name));
      by("exposure-scope").add(new Option(name, name));
    }
    by("selection").append(indexOptions);
    const funds = node("optgroup");
    funds.label = "单只 ETF";
    for (const fund of data.funds) funds.append(new Option(fund.code + " · " + fund.manager, fund.code));
    by("selection").append(funds);
    by("selection").value = selected;
    by("exposure-scope").add(new Option("全部监测池", "all"), 0);
    by("exposure-scope").value = "all";
    by("selection").addEventListener("change", event => {
      selected = event.target.value;
      renderHistory();
    });
    by("sort").addEventListener("change", renderFlows);
    by("fund-sort").addEventListener("change", renderTable);
    capIndexes = data.comparison?.indexes ?? {[data.groups[signalGroup]]: {
      name: signalGroup, funds: data.funds.filter(fund => fund.group === signalGroup),
    }};
    const capIndex = by("cap-index");
    for (const [code, index] of Object.entries(capIndexes)) capIndex.add(new Option(index.name, code));
    capIndex.value = data.groups[signalGroup];
    capIndex.hidden = Object.keys(capIndexes).length < 2;
    setCapFunds();
    capIndex.addEventListener("change", () => { setCapFunds(); renderCapComparison(); });
    by("cap-selection").addEventListener("change", renderCapComparison);
    by("cap-metric").addEventListener("change", renderCapComparison);
    segments("cap-range", data.hasComparisonHistory ? capHistoryLabels : historyLabels, capRange, selectCapRange);
    by("table-details").addEventListener("click", event => {
      const expanded = by("daily-table").classList.toggle("expanded");
      event.currentTarget.setAttribute("aria-expanded", String(expanded));
    });
    by("exposure-scope").addEventListener("change", renderExposure);
    by("download").addEventListener("click", downloadCsv);
    segments("period", periodLabels, period, key => { period = key; renderFlows(); renderExposure(); });
    const chooseRange = segments("range", historyLabels, range, key => { range = key; renderHistory(); });
    const chooseMode = segments("history-mode", {flow: "净申赎", shares: "场内份额"}, historyMode, key => {
      historyMode = key;
      indexOptions.disabled = key === "shares";
      const constituents = groupFunds(data, selected);
      if (key === "shares" && constituents.length) {
        selected = constituents[0];
        by("selection").value = selected;
      }
      renderHistory();
    });
    openSignalHistory = (peak, eventEnd) => {
      selected = signalGroup;
      by("selection").value = selected;
      if (peak < historyStart(data.days, end, "12")) {
        end = eventEnd;
        sessions.value = String(end);
        render();
      }
      chooseRange("12");
      chooseMode("flow");
      renderHistory(peak);
      by("history").scrollIntoView({block: "start"});
      by("history-chart").focus({preventScroll: true});
    };
    renderHolderEvidence(() => {
      selected = holderFund;
      by("selection").value = selected;
      chooseRange("12");
      chooseMode("shares");
      by("history").scrollIntoView({block: "start"});
    });
    by("market-links").append(link("上海证券交易所", "https://www.sse.com.cn/"),
      link("深圳证券交易所", "https://www.szse.cn/"), link("中证指数", "https://www.csindex.com.cn/"),
      link("天天基金", "https://fund.eastmoney.com/"), link("国证指数", "https://www.cnindex.com.cn/"),
      link("腾讯证券", "https://gu.qq.com/"),
      link("新浪财经", "https://finance.sina.com.cn/"));
    by("dashboard").hidden = false;
    render();
    if (location.hash === "#etf-index") by("etf-index").scrollIntoView({behavior: "instant"});
    for (const [id, redraw] of [["history-chart", renderHistory], ["cap-chart", renderCapComparison]]) {
      const chart = by(id);
      let measured = chart.clientWidth;
      new ResizeObserver(() => {
        const width = chart.clientWidth;
        if (width !== measured) { measured = width; redraw(); }
      }).observe(chart);
    }
  } catch (error) {
    by("dashboard").hidden = true;
    by("status").textContent = "数据未载入";
    by("status").classList.add("warn");
    by("alert").textContent = "暂时无法读取已验证数据。请稍后刷新。";
    by("alert").hidden = false;
    console.error(error);
  }
}
start();
