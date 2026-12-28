import { test } from "node:test";
import assert from "node:assert/strict";
import { draftReply, isNutritionQuestion, needsDaySummary } from "../src/lib/nutrition-chat";

test("营养建议和未来饮食计划只回答，不替换草稿",()=>{
  for(const q of ["明天吃什么","这顿怎么搭配","蛋白质够吗","帮我分析一下营养","今天还能吃多少？"])
    assert.equal(isNutritionQuestion(q),true,q);
  for(const q of ["午餐一个鸡腿","把米饭改成120克","热量按相对高值算，蛋白质按相对低值算","补记昨天吃的面"])
    assert.equal(isNutritionQuestion(q),false,q);
});
test("仅在需要时提供当日统计",()=>{
  assert.ok(needsDaySummary("今天蛋白质够吗"));
  for(const q of ["酸奶怎么选？","苹果","明天晚餐吃什么","昨天午餐一碗米饭"])
    assert.equal(needsDaySummary(q),false,q);
});

import { editDraft, windowContext, contextLimit } from "../src/lib/chat-window";
import { foodSchema } from "../src/lib/journal";

test("同窗口按发送日期隔离，保留多轮与确认后的上下文", () => {
  const today = "2026-12-16";
  const history = [
    { day:"2026-12-15", ask:"旧对话", answer:"旧回复" },
    { day:today, ask:"昨天吃了面", answer:"已记入", snapshot:"面/100g" },
    { day:today, ask:"今天吃了水果", answer:"待确认" },
  ];
  const context = windowContext(history, today);
  assert.doesNotMatch(context,/旧对话/);
  assert.match(context,/面\/100g/);
  assert.ok(context.indexOf("昨天吃了面") < context.indexOf("今天吃了水果"));
  assert.equal(windowContext([],today),"");
  const long = windowContext(Array(400).fill({day:today,ask:"餐".repeat(700),answer:"回复"}),today);
  assert.ok(long.length <= contextLimit && long.length > 90000);
  long.split("\n").forEach(line => assert.equal(JSON.parse(line).回复,"回复"));
});

test("更正实时更新草稿，不误删重名食物或把假设算入", () => {
  const rice = foodSchema.parse({name:"米饭",amount:100,unit:"g",weight:"cooked",category:"food",source:"estimate",
    nutrition:{kcal:120,protein:3,carbs:26,fat:0.5},note:"",explicitAmount:true});
  const egg = {...rice,name:"鸡蛋"};
  const next = editDraft("把米饭改为150克",[rice,egg])!;
  assert.equal(next[0].nutrition.kcal,180);
  assert.equal(next[1],egg);
  assert.deepEqual(editDraft("鸡蛋没吃",next),[next[0]]);
  assert.deepEqual(editDraft("删掉米饭",[rice]),[]);
  assert.equal(editDraft("去掉鸡蛋",[egg,egg]),undefined);
  assert.equal(isNutritionQuestion("如果去掉鸡蛋呢？"),true);
  assert.equal(isNutritionQuestion("鸡蛋没吃，蛋白质还够吗？"),false);
});

test("餐次后的假设保持只读，明确修改加追问可更新草稿", () => {
  assert.equal(isNutritionQuestion("午餐，如果把米饭换成红薯，热量差多少？"), true);
  assert.equal(isNutritionQuestion("鸡肉减到60克，现在蛋白质够吗？"), false);
});

test("识别结果不能提前确认入账", () => {
  assert.match(draftReply("已按可食熟重记入午餐。"), /确认后/);
  assert.equal(draftReply("按熟重估算。"), "按熟重估算。");
});
