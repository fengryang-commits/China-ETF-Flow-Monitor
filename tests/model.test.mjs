import assert from "node:assert/strict";
import test from "node:test";
import {alignedReturn, completeWindow, contrarianSubscription, historyStart, periodStart, shareHistory, sumFlows} from "../web/model.mjs";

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
