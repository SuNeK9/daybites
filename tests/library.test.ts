import test from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { emptyNutrition, mutationSchema, nextAmount, type Product, type ProductDraft } from "../src/lib/journal";
import { relevantProducts, lookupSingle } from "../src/lib/food-lookup";
import { remember, standardBasis } from "../src/lib/food-library";

const day = "2026-12-12";
const request = { text: "四个测试糖果", mode: "record", meal: "lunch", day } as const;
const candy: Product = {
  id: randomUUID(), name: "测试牌软糖", aliases: ["测试糖果", "测试牌"], source: "estimate", category: "snack",
  basis: { amount: 1, unit: "颗", nutrition: { ...emptyNutrition, kcal: 23 } },
};
const powder: ProductDraft = {
  name: "测试乳清粉", aliases: ["TEST"], source: "label", category: "supplement",
  basis: { amount: 30, unit: "g", portion: { unit: "勺", size: 25 }, nutrition: { ...emptyNutrition, protein: 21, kcal: 120, fat: 0 } },
};

test("口语计数沿用个人估算，多个口味有同一别名时先问，试算不误记", async () => {
  for (const text of ["四颗测试牌", "我吃了四个测试糖果", "加餐 测试糖果4粒"]) {
    const p = await lookupSingle(text, "record", [candy]);
    assert.ok(p?.kind === "save" && p.status === "recorded");
    assert.equal(p.changes[0].food.nutrition.kcal, 92);
    assert.equal(p.changes[0].food.nutrition.fat, null);
    assert.equal(p.changes[0].food.source, "estimate");
  }
  const trial = await lookupSingle("如果我吃半颗测试糖果", "record", [candy]);
  assert.ok(trial?.kind === "save" && trial.status === "trial");
  assert.equal(trial.changes[0].food.nutrition.kcal, 11.5);
  const others = remember([candy], { ...candy, name: "测试牌芒果糖" });
  assert.equal((await lookupSingle("测试牌4个", "record", others))?.kind, "clarify");
  assert.equal(await lookupSingle("没吃测试糖果", "record", others), null);
});

test("每份、每百克和每勺互换，克与毫升不可互换，不把 0 当作未知", async () => {
  const products = remember([], powder);
  const p = await lookupSingle("两勺 test", "record", products);
  assert.ok(p?.kind === "save");
  const item = p.changes[0].food;
  assert.equal(standardBasis(item.basis!).nutrition.protein, 70);
  assert.equal(item.nutrition.protein, 35);
  assert.equal(item.nutrition.fat, 0);
  assert.equal(nextAmount(item, 1).nutrition.kcal, 100);
  assert.equal((await lookupSingle("test 30mL", "record", products))?.kind, "clarify");
  assert.equal((await lookupSingle("test 2瓶", "record", products))?.kind, "clarify");
});

const menu = '<a href="/product/Test"><span class="name">样例堡</span></a><a href="https://invalid.example/"><span class="name">其他堡</span></a>';
const page = '<h3>样例堡</h3><div class="classified-table"><h4>营养成分</h4><li>1个</li><tbody>' +
  [["能量", 1255.2, "千焦"], ["脂肪", 12, "克"], ["蛋白质", 20, "克"], ["碳水化合物", 30, "克"]]
    .map(([key, amount, unit]) => '<span>' + key + '</span><strong>' + amount + '<i>' + unit + '</i></strong>').join("") + "</tbody></div>";
