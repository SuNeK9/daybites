import {test} from "node:test";
import assert from "node:assert/strict";
import {foodSchema,mutationSchema,type Food} from "../src/lib/journal";

const day="2026-12-18";
const food:Food=foodSchema.parse({name:"香煎鸡排",amount:120,category:"food",weight:"unknown",unit:"g",nutrition:{kcal:240,carbs:3,protein:24,fat:12},note:"",source:"estimate",explicitAmount:true});

import {scoopHabit} from "../src/lib/scoop-habit";

test("换算纠正保留实际勺数，按品名复用，单次例外不提议",()=>{
  const bowl={...food,name:"曲奇米糊"};
  const start=scoopHabit("3.5勺米糊",[bowl],[])!;
  const correction=scoopHabit("3勺50克啊，好好看图行不行",[bowl],[],start.context)!;
  assert.equal(correction.offer,"曲奇米糊每3勺是50克");
  assert.equal(correction.food?.amount,58.3);
  assert.equal(correction.food?.nutrition.kcal,116.6);
  assert.equal(scoopHabit("吃了3.5勺",[bowl],[],correction.context)?.food?.amount,58.3);
  const saved=[correction.offer!];
  assert.equal(scoopHabit("6勺米糊",[bowl],saved)?.food?.amount,100);
  assert.equal(scoopHabit("6勺",[food],saved)?.food,undefined);
  assert.equal(scoopHabit("这次3勺50克",[bowl],[])?.offer,undefined);
  assert.equal(scoopHabit("3勺50克",[food,bowl],[]),undefined);
  assert.equal(scoopHabit("3勺实际40克",[bowl],saved),undefined);
});
