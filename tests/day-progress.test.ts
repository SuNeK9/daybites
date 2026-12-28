import test from "node:test";
import assert from "node:assert/strict";
import { dayProgress } from "../src/lib/day-progress";
import { emptyNutrition, nextAmount, type Food } from "../src/lib/journal";

const sample: Food = { name:"燕麦",category:"food",unit:"g",amount:100,source:"manual",
  explicitAmount:true,weight:"unknown",note:"",nutrition:{kcal:300,carbs:60,fat:2,protein:10,sodiumMg:100,fiberG:6} };
const old = {...sample, nutrition:{...emptyNutrition,kcal:100}};
test("六项进度区分零、未知、部分及超目标，钠按上限",()=>{
  assert.equal(dayProgress([],emptyNutrition)[4].amount,0);
  assert.equal(dayProgress([old],emptyNutrition)[4].amount,null);
  const rows=dayProgress([sample,old],{...emptyNutrition,kcal:200,sodiumLimitMg:100});
  assert.equal(rows[0].ratio,2);
  assert.equal(rows[1].ratio,null);
  assert.equal(rows[4].atLimit,true);
  assert.equal(rows[4].missing,1);
  assert.equal(rows[5].ratio,6/25);
  assert.equal(dayProgress([sample],{...emptyNutrition,fiberMinimumG:null})[5].ratio,null);
});

import { nutrients, supplement, missingNutrients, completeMeal } from "../src/lib/meal-nutrients";
import { applyMutation } from "./python-ledger";
test("模型返回营养范围时取中值，保留蛋白质范围，拒绝异常区间", () => {
  const row = nutrients.parse({fat:[7,10], carbs:[0,0], protein:[22,26], sodiumMg:[300,200], fiberG:null});
  assert.deepEqual(row, {fat:8.5, carbs:0, protein:[22,26], sodiumMg:null, fiberG:null});
  supplement([row], {foods:[{index:0, fat:[1,2], sodiumMg:[100,200], fiberG:[0.2,0.5]}]});
  assert.deepEqual(row, {fat:8.5, carbs:0, protein:[22,26], sodiumMg:150, fiberG:0.35});
  assert.equal(missingNutrients(nutrients.parse({fat:[-1,3], carbs:[1,2,3], sodiumMg:[0,100001], fiberG:"2g"})).length, 5);
});
test("缺项补算不覆盖确定值、零值和其他菜品",()=>{
  const rows=[nutrients.parse({carbs:0,protein:[3,5],fat:7}),nutrients.parse({})];
  assert.deepEqual(missingNutrients(rows[0]),["sodiumMg","fiberG"]);
  supplement(rows,{foods:[{index:0,carbs:10,sodiumMg:20,fiberG:0,protein:6}]});
  assert.deepEqual(rows[0],{carbs:0,protein:[3,5],fat:7,sodiumMg:20,fiberG:0});
  assert.equal(missingNutrients(rows[1]).length,5);
});
test("估算值随克重调整并入账，不回写到标签",()=>{
  const partial={...sample,source:"label" as const,nutrition:old.nutrition,basis:{amount:100,unit:sample.unit,nutrition:old.nutrition}};
  const filled=nextAmount(completeMeal(partial,sample),50);
  const ledger=applyMutation({entries:[],skipped:[],goals:emptyNutrition},{kind:"save",requestId:crypto.randomUUID(),
    day:"2026-12-16",meal:"lunch",status:"recorded",changes:[{entryId:null,food:filled,askToRemember:true}]});
  assert.equal(ledger.entries[0].nutrition.sodiumMg,50);
  assert.equal(ledger.entries[0].nutrition.kcal,50);
  assert.equal(ledger.suggestions?.[0].basis.nutrition.sodiumMg,undefined);
});
