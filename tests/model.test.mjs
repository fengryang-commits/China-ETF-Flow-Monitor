import assert from "node:assert/strict";
import test from "node:test";
import {alignedReturn, completeWindow, historyStart, periodStart, sumFlows} from "../web/model.mjs";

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
