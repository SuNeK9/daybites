import { test } from "node:test";
import assert from "node:assert/strict";
import { feedbackDraft, missingPhotoFood, reviewPhoto, photoRetry, replyText, mergeTurns, snapshot, windowContext } from "../src/lib/chat-window";
import { isNutritionQuestion } from "../src/lib/nutrition-chat";
import { applyMutation } from "./python-ledger";
import { mutationSchema, type Entry, type Ledger } from "../src/lib/journal";
import { previewChange } from "../src/lib/day-chat";

const day = "2026-12-18";
const row: Entry = {
  day,
  meal: "lunch",
  id: crypto.randomUUID(),
  groupId: crypto.randomUUID(),
  createdAt: new Date().toISOString(),
  name: "米饭",
  weight: "cooked",
  amount: 120,
  unit: "g",
  status: "recorded",
  category: "food",
  source: "estimate",
  note: "熟重",
  explicitAmount: true,
  nutrition: {
    kcal: 156,
    protein: 3,
    carbs: 33,
    fat: 0.4,
    sodiumMg: null,
    fiberG: 1,
  },
};

test("换菜只更改指定行，保留原餐次，拒绝过期预览和多行替换", () => {
  const other = { ...row, id: crypto.randomUUID(), name: "青菜" };
  const ledger: Ledger = {
    entries: [row, other],
    skipped: [],
    goals: { kcal: null, protein: null, carbs: null, fat: null },
  };
  const food = {
    ...row,
    name: "红薯",
    amount: 120,
    unit: "g" as const,
    source: "estimate" as const,
    nutrition: { ...row.nutrition, kcal: 112 },
  };
  const op = { op: "replace" as const, food };
  const plan = previewChange(
    day,
    ledger.entries,
    [row],
    op,
    crypto.randomUUID(),
  );
  assert.match(plan.reply, /米饭.*红薯/);
  assert.equal(
    previewChange(day, ledger.entries, [row, other], op, crypto.randomUUID())
      .change,
    undefined,
  );
  const parsed = mutationSchema.parse(plan.change);
  if (parsed.kind !== "reviseDay") throw Error();
  const next = applyMutation(ledger, parsed);
  assert.equal(next.entries.length, 2);
  assert.equal(next.entries[0].name, "红薯");
  assert.equal(next.entries[0].meal, row.meal);
  assert.equal(next.entries[0].id, row.id);
  assert.deepEqual(next.entries[1], other);
  assert.equal(row.name, "米饭");
  assert.throws(() => applyMutation(next, parsed), /账本已变动/);
  assert.equal(isNutritionQuestion("能不能帮我把米饭换成红薯？"), false);
  assert.equal(isNutritionQuestion("如果换成红薯差多少？"), true);
});

test("旧对话隐藏署名，保留复核状态和正文里的模型名称", () => {
  assert.equal(replyText("DeepSeek · 已复核 · 你好"),"已复核 · 你好");
  assert.equal(replyText("DayBites · 你好"),"你好");
  assert.equal(replyText("2026-12-19 · DeepSeek · 你好"),"2026-12-19 · 你好");
  assert.equal(replyText("回复使用 DeepSeek 分析"),"回复使用 DeepSeek 分析");
});

test("只在连续澄清未解决的份量时带回原图和原餐次", () => {
  const first = {day, id:"p", photoCount:3, ask:"3 张照片 · 昨天晚餐", answer:"份量证据不一致，请补充实际吃下的克数。"};
  const second = {day, ask:"第三张是餐后", answer:"请补充份量"};
  assert.deepEqual(photoRetry([first, second], day, "不要，你自己估"), {
    id:"p", caption:"昨天晚餐", text:"昨天晚餐\n第三张是餐后\n不要，你自己估",
  });
  assert.equal(photoRetry([first], day, "别估了"), undefined);
  assert.equal(photoRetry([first, {...second, snapshot:"已出草稿"}], day, "按图再估"), undefined);
  assert.equal(photoRetry([first, {...second, ask:"别的事情"}], day, "自己估"), undefined);
  assert.equal(photoRetry([first], "2026-12-19", "按图再估"), undefined);
});

test("已入账后按需复查同日原图，普通追问不发送图片引用", () => {
  const photo = {day, id:"meal", photoCount:2, ask:"猪肉50g", answer:"请核对", snapshot:"肉沫茄子擂饭/620g"};
  const turns = [photo, {day, ask:"",answer:"已记入 "+day+" 午餐 · 肉沫茄子擂饭 · 830 kcal"}];
  assert.equal(reviewPhoto(turns, day, "你再看看米饭到底有多少，以及那个不是酸菜是擂椒"), "meal");
  assert.equal(reviewPhoto(turns, day, "米饭多少克"), undefined);
  assert.equal(reviewPhoto(turns, day, "不用再看图"), undefined);
  assert.equal(reviewPhoto(turns, day, "再看看早餐"), undefined);
  assert.equal(reviewPhoto(turns, "2026-12-19", "再看看"), undefined);
});

test("反馈只预填用户的文字，区分普通提问和补估", () => {
  assert.equal(feedbackDraft("图里的水果漏了。我要反馈"), "图里的水果漏了");
  assert.equal(feedbackDraft("我要反馈"), "");
  assert.equal(feedbackDraft("不用反馈"), undefined);
  assert.equal(feedbackDraft("反馈：图片太小"), "图片太小");
  assert.equal(isNutritionQuestion("你自己估算一下啊？"),false);
  assert.equal(isNutritionQuestion("能不能按图估算一下？"),true);
  const photo = {day, ask:"还有三个鸡蛋", answer:"图中水果未计入", photoCount:1};
  assert.equal(missingPhotoFood(photo), true);
  assert.equal(missingPhotoFood({...photo,ask:"只记鸡蛋"}),false);
});
