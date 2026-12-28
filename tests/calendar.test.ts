import test from "node:test";
import assert from "node:assert/strict";
import { monthGrid, summarizeMonth } from "../src/lib/calendar";
import { emptyNutrition, type Entry } from "../src/lib/journal";
import { beforePhotos } from "../src/client/photos";

test("月历从星期一开始，支持跨年和闰年", () => {
  const feb = monthGrid("2024-02");
  assert.equal(feb.dates[3], "2024-02-01");
  assert.equal(feb.dates.filter(Boolean).length, 29);
  assert.equal(monthGrid("2026-12").next, "2027-01");
  assert.equal(monthGrid("2026-01").previous, "2025-12");
  assert.equal(monthGrid("2026-03").dates.length, 42);
});

test("月汇总按最新入账值分组，区分未知、部分缺失和零摄入", () => {
  const food = (day: string, kcal: number | null, status: Entry["status"] = "recorded"): Entry => ({
    day, meal: "lunch", name: "食物", amount: 1, unit: "份", category: "food", source: "manual",
    weight: "unknown", explicitAmount: true, status, id: "id", groupId: "g", note: "", createdAt: day,
    nutrition: { ...emptyNutrition, kcal },
  });
  assert.deepEqual(summarizeMonth("2026-12", [
    food("2026-11-30", 1000), food("2026-12-01", 150), food("2026-12-01", 23.5),
    food("2026-12-01", null), food("2026-12-02", 0), food("2026-12-03", null), food("2026-12-04", 10, "trial"),
  ]).days, {
    "2026-12-01": { kcal: 173.5, partial: true },
    "2026-12-02": { kcal: 0, partial: false },
    "2026-12-03": { kcal: null, partial: false },
  });
});

test("按模型判断的图序保留餐前照，不缓存营养表或已经结算的前后图", () => {
  const photos = ["a", "b", "c"].map(name => new File([], name));
  assert.deepEqual(beforePhotos(photos, ["label", "before", "other"]).map(f => f.name), ["b"]);
  assert.deepEqual(beforePhotos(photos, ["after", "label", "before"]), []);
});
