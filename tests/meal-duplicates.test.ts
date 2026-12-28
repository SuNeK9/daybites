import test from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { checkMeal, duplicateIds, DuplicateWarning, similarDish } from "../src/lib/meal-duplicates";
import { emptyNutrition, type Food, type Mutation } from "../src/lib/journal";

const day = "2026-12-16";
const porridge: Food = {name:"皮蛋瘦肉粥", amount:400, unit:"g", nutrition:{...emptyNutrition,kcal:260}, category:"food", source:"estimate", note:"", weight:"cooked", explicitAmount:true};
const save = (name: string): Extract<Mutation,{kind:"save"}> => ({
  requestId: randomUUID(), day, meal:"dinner", status:"recorded", kind:"save", duplicateCheck:"",
  changes:[{food:{...porridge,name},entryId:null}],
});
test("同餐名称归一，避免把食材和不同菜式一概合并",()=>{
  for(const [a,b] of [["皮蛋瘦肉粥","一碗皮蛋瘦肉粥（400g）"],["米饭","白米饭"],["FoYes 蛋白粉","foyes蛋白粉"],["广东白切鸡（去皮）","白切鸡"],["牛肉水饺","牛肉饺子"]])
    assert.equal(similarDish(a,b),true);
  for(const [a,b] of [["鸡蛋","鸡蛋炒饭"],["牛肉饺子","猪肉饺子"],["米饭","米粉"]])
    assert.equal(similarDish(a,b),false);
});
test("同批次仅标记后加的一份",()=>{
  const draft=[porridge,{...porridge,name:"鸡蛋"},{...porridge,amount:350}];
  const hits=checkMeal([],day,"dinner",draft.map(food=>({food,entryId:null})));
  assert.deepEqual(hits.map(h=>[h.index,h.recorded]),[[2,false]]);
});
