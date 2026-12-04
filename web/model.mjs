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
