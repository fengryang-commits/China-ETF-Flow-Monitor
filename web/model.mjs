export const DAY_MS = 86400000;

export function groupFunds(data, group) {
  return data.funds.filter(fund => fund.group === group).map(fund => fund.code);
}

export function active(fund, day) {
  return day >= (fund.listed_on ?? "") && (!fund.ended_on || day <= fund.ended_on);
}

export function periodStart(days, end, period) {
  if (period !== "ytd") return Math.max(0, end + 1 - Number(period));
  const first = days.findIndex(day => day.slice(0, 4) === days[end].slice(0, 4));
  return Math.max(0, first);
}

export function historyStart(days, end, months) {
  if (months === "ytd") return periodStart(days, end, months);
  const cutoff = new Date(days[end] + "T00:00:00Z");
  const dayOfMonth = cutoff.getUTCDate();
  cutoff.setUTCDate(1);
  cutoff.setUTCMonth(cutoff.getUTCMonth() - Number(months));
  const monthEnd = new Date(Date.UTC(cutoff.getUTCFullYear(), cutoff.getUTCMonth() + 1, 0));
  cutoff.setUTCDate(Math.min(dayOfMonth, monthEnd.getUTCDate()));
  return Math.max(0, days.findIndex(day => day >= cutoff.toISOString().slice(0, 10)));
}

export function sumFlows(data, codes, from, to) {
  let total = 0, expected = 0, count = 0;
  for (const code of codes) {
    const fund = data.funds.find(item => item.code === code);
    for (let i = from; i <= to; i++) {
      if (!active(fund, data.days[i])) continue;
      expected++;
      const flow = data.flows[code][i][0];
      if (flow != null) {
        total += flow;
        count++;
      }
    }
  }
  return {total: count ? total : null, count, expected};
}

export function alignedReturn(data, code, from, to) {
  const start = from > 0 ? data.quotes[code][from - 1][0] : data.baseline[code];
  const end = data.quotes[code][to][0];
  return start > 0 && end > 0 ? (end / start - 1) * 100 : null;
}

export const signalGroup = "沪深300";
export const signalLookback = 120;
export const signalPercentile = 95;
const signalDays = 5;

export function etfCapHistory(data, codes, start, end, indexId = data.groups[signalGroup], rosterCutoff = null) {
  const caps = data.indexMarketCaps?.[indexId];
  const catalog = data.comparison?.indexes[indexId]?.funds ?? [];
  const funds = codes.map(code => catalog.find(fund => fund.code === code)
    ?? data.funds?.find(fund => fund.code === code) ?? {code});
  return data.days.slice(start, end + 1).map((day, offset) => {
    const i = start + offset;
    const [close, indexSource] = data.quotes[indexId][i];
    const [totalCap, capSource] = caps?.[i] ?? [];
    const members = funds.filter(fund => active(fund, day));
    const aums = members.map(({code}) => data.flows[code]?.[i][3] ?? data.comparison?.aum[code]?.[i])
      .filter(value => value > 0);
    const aum = members.length && aums.length === members.length && (!rosterCutoff || day <= rosterCutoff)
      ? aums.reduce((sum, value) => sum + value, 0) : null;
    return {day, close, aum, totalCap, capSource, indexSource, count: aums.length, expected: members.length,
      ratio: aum != null && totalCap > 0 ? 100 * aum / totalCap : null};
  });
}

export function archivedCapHistory(history, codes, scope, before) {
  if (!history) return [];
  return history.quotes.filter(([day]) => day < before).map(([day, close]) => {
    const snapshot = history.snapshots[day];
    const members = scope === "all" ? snapshot?.members ?? []
      : codes.filter(code => day >= (history.listed?.[code] ?? ""));
    const aums = members.map(code => snapshot?.aums[code]).filter(value => value > 0);
    const aum = members.length && aums.length === members.length
      ? aums.reduce((sum, value) => sum + value, 0) : null;
    const totalCap = snapshot?.cap ?? null;
    return {day, close, aum, totalCap, indexUrl: history.source, capUrl: snapshot?.source,
      aumMonthly: aum != null && members.some(code => snapshot?.monthlyAum?.includes(code)),
      aumSources: members.filter(code => snapshot?.aumSources?.[code])
        .map(code => [code, snapshot.aumSources[code]]),
      count: aums.length, expected: members.length, monthEnd: Boolean(snapshot?.monthEnd),
      ratio: aum != null && totalCap > 0 ? 100 * aum / totalCap : null};
  });
}

export function flowSignalWindows(data) {
  const codes = groupFunds(data, signalGroup);
  const peers = data.funds.filter(fund => fund.group !== signalGroup).map(fund => fund.code);
  const index = data.groups[signalGroup];
  const windows = [];
  for (let end = 0; end < data.days.length; end++) {
    const start = end - signalDays + 1;
    if (start < 0 || !codes.length) {
      windows.push(null);
      continue;
    }
    const flows = codes.map(code => sumFlows(data, [code], start, end));
    const count = flows.reduce((sum, row) => sum + row.count, 0);
    const expected = codes.length * signalDays;
    const amount = count === expected ? flows.reduce((sum, row) => sum + row.total, 0) : null;
    const openingAums = codes.map(code => data.flows[code][start][2]);
    const openingAum = openingAums.every(aum => aum > 0)
      ? openingAums.reduce((sum, aum) => sum + aum, 0) : null;
    const strength = amount != null && openingAum != null ? 100 * amount / openingAum : null;
    const magnitudes = windows.slice(0, start).filter(window => window?.strength != null)
      .slice(-signalLookback).map(window => Math.abs(window.strength)).sort((a, b) => a - b);
    const rank = Math.ceil(signalPercentile / 100 * signalLookback) - 1;
    const threshold = magnitudes.length === signalLookback ? magnitudes[rank] : null;
    const direction = strength != null && threshold != null && Math.abs(strength) > threshold
      ? Math.sign(strength) : 0;
    const peer = sumFlows(data, peers, start, end);
    windows.push({start, end, amount, strength, threshold, direction, count, expected,
      aligned: amount ? flows.filter(row => Math.sign(row.total) === Math.sign(amount)).length : null,
      members: codes.length, indexReturn: alignedReturn(data, index, start, end),
      peerAmount: peer.count === peer.expected ? peer.total : null});
  }
  return windows;
}

export function flowSignalEvents(windows, asOf) {
  const events = [], lastByDirection = new Map();
  for (const window of windows.slice(0, asOf + 1)) {
    if (!window?.direction) continue;
    const last = lastByDirection.get(window.direction);
    if (last && window.start <= last.end) {
      last.end = window.end;
      if (Math.abs(window.strength) > Math.abs(last.peak.strength)) last.peak = window;
    } else {
      const event = {start: window.start, end: window.end, direction: window.direction, peak: window};
      events.push(event);
      lastByDirection.set(window.direction, event);
    }
  }
  return events.sort((a, b) => b.end - a.end);
}

export function contrarianSubscription(change, dailyReturn, quality) {
  return change > 0 && dailyReturn < 0
    && (quality === "estimated" || quality === "confirmed_split_adjusted");
}

export function shareHistory(data, fund, start, end) {
  const indexCode = data.groups[fund.group];
  const quotes = data.quotes[indexCode];
  const baseline = quotes.slice(start, end + 1).find(row => row[0] != null)?.[0];
  const levels = data.shareLevels?.[fund.code];
  return data.days.slice(start, end + 1).map((day, offset) => {
    const i = start + offset;
    const flow = data.flows[fund.code][i];
    const shares = levels?.[i] ?? null;
    const [close, indexSource] = quotes[i];
    const conversion = Boolean(fund.share_conversions?.[day])
      || ["confirmed_split_adjusted", "unverified_share_conversion"].includes(flow[4]);
    const change = shares == null ? null : (flow[1] ?? null);
    const dailyReturn = alignedReturn(data, indexCode, i, i);
    return {day, shares, close, conversion,
      change, dailyReturn, contrarian: contrarianSubscription(change, dailyReturn, flow[4]),
      index: baseline > 0 && close > 0 ? 100 * close / baseline : null,
      shareSource: shares == null ? null : flow[5],
      indexSource: close == null ? null : indexSource};
  });
}

export function completeWindow(data, from, to, period) {
  if (period !== "ytd") return to - from + 1 >= Number(period);
  const prior = data.days[from - 1] ?? data.previousDate;
  return prior?.slice(0, 4) < data.days[to].slice(0, 4);
}

export function exposure(ranks, disclosures, kind) {
  const kindIndex = kind === "industries" ? 0 : 1;
  const [inflow, outflow, coverage, netResidual, weighted, known, reportIds] =
    ranks[kindIndex];
  const decode = rows => rows.map(([security, name, amount]) => ({security, name, amount}));
  const reports = reportIds.map(id => {
    const [code, , asOf, published, source, disclosure] = disclosures[id];
    return {code, asOf, published, source, disclosure};
  });
  return {inflows: decode(inflow), outflows: decode(outflow), coverage, netResidual, weighted,
    known, reports};
}
