import test from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import {
  beijingDate, emptyNutrition, nextAmount, offsetDay, sumNutrition, type Entry, type Food, type Mutation,
} from "../src/lib/journal";
import { interpretShortcut } from "../src/lib/shortcuts";

const day = "2026-12-12";
const dish: Food = {
  name: "米饭", amount: 100, unit: "g", weight: "cooked", category: "food",
  nutrition: { kcal: 130, carbs: 28.2, fat: 0.3, protein: 2.7 },
  explicitAmount: true, source: "manual", note: "",
};
const save = (food: Food = dish): Extract<Mutation, { kind: "save" }> => ({
  kind: "save", day, meal: "lunch", requestId: randomUUID(), status: "recorded", changes: [{ entryId: null, food }],
});

test("北京零点与跨年，结算昨天使用真实今天而非当前浏览日", () => {
  assert.equal(beijingDate(new Date("2026-12-31T15:59:59Z")), "2026-12-31");
  assert.equal(beijingDate(new Date("2026-12-31T16:00:00Z")), "2027-01-01");
  assert.equal(offsetDay("2024-03-01", -1), "2024-02-29");
  assert.deepEqual(interpretShortcut("结算昨天", [], day, "record", "2027-01-01"), { kind: "view", day: "2026-12-31" });
});

test("新吃一次、同餐更正和假设试算互不混淆", () => {
  const entry: Entry = { ...dish, id: randomUUID(), groupId: randomUUID(), status: "recorded", day, meal: "lunch", createdAt: "a" };
  const another: Entry = { ...entry, id: randomUUID(), meal: "dinner" };
  const shortcut = (text: string) => interpretShortcut(text, [entry, another], day, "record");
  assert.equal(shortcut("米饭改成105g")?.kind, "select");
  const correction = shortcut("晚餐米饭改成105g");
  assert.ok(correction?.kind === "save");
  assert.equal(correction.changes[0].entryId, another.id);
  assert.equal(correction.changes[0].food.nutrition.kcal, 136.5);
  const added = shortcut("我又吃了100g米饭");
  assert.ok(added?.kind === "save");
  assert.equal(added.changes[0].entryId, null);
  const trial = shortcut("假如我吃米饭80克");
  assert.ok(trial?.kind === "save" && trial.status === "trial");
  assert.equal(interpretShortcut("米饭改成105g", [entry], day, "trial")?.kind, "clarify");
  assert.equal(interpretShortcut("确认", [{ ...entry, status: "trial" }], day, "trial"), null);
});

test("未知、已知小计和 0 各自保留，连续改量使用原始基准", () => {
  const water = { ...dish, nutrition: { ...emptyNutrition, kcal: 0 } };
  assert.equal(sumNutrition([water]).totals.kcal, 0);
  assert.equal(sumNutrition([water]).totals.protein, null);
  const { totals, missing } = sumNutrition([dish, water]);
  assert.equal(totals.protein, 2.7);
  assert.ok(missing.includes("protein") && !missing.includes("kcal"));
  assert.deepEqual(nextAmount(nextAmount(dish, 1), 100).nutrition, dish.nutrition);
});
