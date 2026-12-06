import assert from "node:assert/strict";
import test from "node:test";
import {alignedReturn, archivedCapHistory, completeWindow, contrarianSubscription, etfCapHistory, flowSignalEvents, flowSignalWindows, historyStart,
  periodStart, shareHistory, signalGroup, sumFlows} from "../web/model.mjs";

const data = {
  days: ["2025-12-31", "2026-01-05", "2026-01-06"],
  previousDate: "2025-12-30",
  funds: [{code: "1", group: "A"}, {code: "2", group: "A", listed_on: "2026-01-05"}],
  baseline: {index: 80},
  quotes: {index: [[100], [102], [101]]},
  flows: {"1": [[75], [null], [10]], "2": [[null], [-10], [0]]},
};

test("combines only observed daily values and counts zeros", () => {
  assert.deepEqual(sumFlows(data, ["1", "2"], 1, 2), {total: 0, count: 3, expected: 4});
  assert.deepEqual(sumFlows(data, ["1"], 1, 1), {total: null, count: 0, expected: 1});
});

test("matches returns to the previous trading close", () => {
  assert.ok(Math.abs(alignedReturn(data, "index", 1, 2) - 1) < 0.000001);
  assert.ok(Math.abs(alignedReturn(data, "index", 0, 0) - 25) < 0.000001);
  assert.equal(periodStart(data.days, 2, "ytd"), 1);
  assert.equal(completeWindow(data, 1, 2, "ytd"), true);
  assert.equal(completeWindow(data, 0, 2, "5"), false);
});

test("clips month boundaries without inventing trading sessions", () => {
  assert.equal(historyStart(["2026-02-27", "2026-03-02", "2026-03-31"], 2, 1), 1);
});

test("share history aligns closes, preserves gaps and marks unit conversions", () => {
  const fund = data.funds[0];
  const shareSource = [0, "2026-01-07T01:00:00Z", null];
  const input = {...data, groups: {A: "index"}, shareLevels: {"1": [1000, null, 2300]},
    flows: {"1": [[75, 15, 0, 0, "estimated", shareSource], [null, null],
      [null, null, 0, 0, "unverified_share_conversion", shareSource]]}};
  const rows = shareHistory(input, fund, 0, 2);
  assert.deepEqual(rows.map(row => row.shares), [1000, null, 2300]);
  assert.deepEqual(rows.map(row => row.change), [15, null, null]);
  assert.equal(rows[2].conversion, true);
  assert.equal(rows[1].index, 102);
  assert.ok(Math.abs(rows[1].dailyReturn - 2) < 0.000001);
  assert.deepEqual(rows[2].shareSource, shareSource);
  delete input.shareLevels;
  assert.equal(shareHistory(input, fund, 0, 2).every(row => row.shares === null), true);
});

test("flags only a verified share increase on a down index day", () => {
  assert.equal(contrarianSubscription(1, -.01, "estimated"), true);
  assert.equal(contrarianSubscription(1, -.01, "confirmed_split_adjusted"), true);
  assert.equal(contrarianSubscription(1, null, "estimated"), false);
  assert.equal(contrarianSubscription(null, -1, "estimated"), false);
  assert.equal(contrarianSubscription(0, -1, "estimated"), false);
  assert.equal(contrarianSubscription(1, 0, "estimated"), false);
  assert.equal(contrarianSubscription(1, -1, "unverified_share_conversion"), false);
});

test("compares same-date ETF AUM with constituent total cap and preserves gaps", () => {
  const input = {...data, funds: [{code: "1"}, {code: "2"}], groups: {[signalGroup]: "index"},
    indexMarketCaps: {index: [[10000, [0]], [20000, [1]], null]},
    flows: {"1": [[0, 0, 99, 100], [null, null, 100, 180], [2, 2, 180, 200]],
      "2": [[0, 0, 99, 200], [null, null, 200, null], [2, 2, 180, 200]]}};
  const group = etfCapHistory(input, ["1", "2"], 0, 2);
  assert.deepEqual(group.map(row => row.close), [100, 102, 101]);
  assert.deepEqual(group.map(row => row.aum), [300, null, 400]);
  assert.deepEqual(group.map(row => row.ratio), [3, null, null]);
  assert.deepEqual(group[0].capSource, [0]);
  assert.deepEqual(etfCapHistory(input, ["1"], 0, 2).map(row => row.ratio), [1, .9, null]);
});

test("counts only listed ETF members and leaves an incomplete all-ETF window empty", () => {
  const input = {...data, groups: {[signalGroup]: "index"},
    indexMarketCaps: {other: [[10000, [0]], [10000, [1]], [10000, [2]]]},
    quotes: {...data.quotes, other: [[200], [190], [180]]},
    flows: {"1": [[0, 0, 99, 100], [null, null, 100, 180], [2, 2, 180, 200]]},
    comparison: {indexes: {other: {funds: [{code: "1"}, {code: "3", listed_on: "2026-01-05"}]}},
      aum: {"3": [null, null, 120]}},
  };
  const rows = etfCapHistory(input, ["1", "3"], 0, 2, "other");
  assert.deepEqual(rows.map(row => row.expected), [1, 2, 2]);
  assert.deepEqual(rows.map(row => row.count), [1, 1, 2]);
  assert.deepEqual(rows.map(row => row.ratio), [1, null, 3.2]);
  assert.equal(etfCapHistory(input, ["1", "3"], 2, 2, "other", "2026-01-05")[0].ratio, null);
});

test("monthly observations can support monitored ETFs while requiring a complete census for all ETFs", () => {
  const archive = {source: "index", quotes: [["2022-12-30", 3800], ["2023-01-03", 3810], ["2023-01-04", 3820]],
    snapshots: {"2022-12-30": {cap: 10000, source: "report", monthEnd: true, aums: {"1": 350, "2": 150}},
      "2023-01-03": {members: ["1", "2"], aums: {"1": 300, "2": 150}},
      "2023-01-04": {cap: 10000, source: "report", members: ["1", "2", "3"], aums: {"1": 350, "2": 150, "3": 50}}}};
  const before = "2023-01-05";
  assert.deepEqual(archivedCapHistory(archive, ["1", "2"], "monitored", before).map(row => row.aum), [500, 450, 500]);
  assert.deepEqual(archivedCapHistory(archive, ["1", "2"], "monitored", before).map(row => row.ratio), [5, null, 5]);
  assert.deepEqual(archivedCapHistory(archive, ["1", "2"], "all", before).map(row => row.ratio), [null, null, 5.5]);
  assert.equal(archivedCapHistory(archive, ["1"], "single", "2023-01-04").length, 2);
});

test("historical monitored totals require only listed members and preserve the observation cadence", () => {
  const archive = {source: "index", quotes: [["2012-05-30", 2700], ["2012-05-31", 2680], ["2013-03-25", 2580]],
    listed: {"1": "2012-05-28", "2": "2013-03-25"}, snapshots: {
      "2012-05-30": {aums: {"1": 150}, monthlyAum: ["1"], aumSources: {"1": ["shares", "nav"]}},
      "2013-03-25": {aums: {"1": 200}}}};
  const rows = archivedCapHistory(archive, ["1", "2"], "monitored", "2013-03-26");
  assert.deepEqual(rows.map(row => row.aum), [150, null, null]);
  assert.deepEqual(rows.map(row => row.aumMonthly), [true, false, false]);
  assert.deepEqual(rows[0].aumSources, [["1", ["shares", "nav"]]]);
  assert.deepEqual(archivedCapHistory(archive, ["1", "2"], "all", "2013-03-26").map(row => row.aum), [null, null, null]);
});

test("5-day strength compares only complete windows ending before its start", () => {
  const days = Array.from({length: 131}, (_, i) => new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10));
  const input = {days, groups: {[signalGroup]: "index"}, baseline: {index: 100},
    funds: [{code: "main", group: signalGroup}, {code: "other", group: "other"}],
    quotes: {index: days.map(() => [100])}, flows: {
      main: days.map((_, i) => [i === 125 ? 80 : i === 130 ? null : 1, null, 100, 200]),
      other: days.map(() => [2]),
    }};
  const windows = flowSignalWindows(input);
  assert.equal(windows[127].threshold, null);
  assert.equal(windows[128].threshold, 5);
  assert.equal(windows[128].amount, 84);
  assert.equal(windows[128].strength, 84);
  assert.equal(windows[128].direction, 1);
  assert.equal(windows[128].peerAmount, 10);
  assert.equal(windows[130].count, 4);
  assert.equal(windows[130].amount, null);
  assert.equal(windows[130].strength, null);
  assert.equal(windows[130].direction, 0);
});

test("merges overlapping windows in the same direction up to the selected date", () => {
  const windows = Array(16).fill(null);
  windows[5] = {start: 1, end: 5, direction: 1, strength: 26};
  windows[8] = {start: 4, end: 8, direction: 1, strength: 30};
  windows[9] = {start: 5, end: 9, direction: -1, strength: -35};
  windows[15] = {start: 11, end: 15, direction: 1, strength: 28};
  assert.deepEqual(flowSignalEvents(windows, 8), [{start: 1, end: 8, direction: 1, peak: windows[8]}]);
  assert.deepEqual(flowSignalEvents(windows, 15).map(event => [event.start, event.end, event.direction]),
    [[11, 15, 1], [5, 9, -1], [1, 8, 1]]);
});
