import test from "node:test";
import assert from "node:assert/strict";
import { goalPlan } from "../src/lib/goal-plan";
import { estimateSchema, levels, resolveEstimate } from "../src/lib/estimate-settings";
import { fast } from "../src/lib/lab";
import { emptyNutrition } from "../src/lib/journal";

test("估算区间按温度线性插值，保留确定值与缺项", async () => {
  assert.deepEqual(levels.map(n => resolveEstimate([400,600], n)), [450,500,550]);
  assert.equal(resolveEstimate([6,10],25),7);
  assert.equal(resolveEstimate(123.456,75),123.456);
  assert.equal(resolveEstimate(null,25),null);
  assert.equal(estimateSchema.safeParse([600,400]).success,false);
  assert.equal(await fast("炒饭400-600大卡","lunch",{day:"2026-12-16",undoToken:null,analysisEnabled:true,goals:emptyNutrition,entries:[],skipped:[]}),undefined);
});
test("成人目标计算区分静息、维持和两种克数模板", () => {
  const gain = goalPlan(175,70,30,"男",1.5,"增肌")!;
  assert.equal(gain.resting,1650);
  assert.deepEqual(gain.goals,{kcal:2220,carbs:280,protein:140,fat:60});
  const cut = goalPlan(175,70,30,"女",1.5,"减脂")!;
  assert.equal(cut.resting,1484);
  assert.deepEqual(cut.goals,{kcal:1660,carbs:140,protein:140,fat:60});
  assert.equal(goalPlan(175,70,30,"男",1.5,"维持体重")?.goals.kcal,gain.maintenance);
  assert.equal(goalPlan(175,70,17,"男",1.5,"增肌"),undefined);
});
