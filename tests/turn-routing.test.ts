import assert from "node:assert/strict";
import { test } from "node:test";
import { planTurn } from "../src/client/turn-routing";

const current = { managing: true, features: ["nutrition", "routing"] };
const reply = "能不能把午餐米饭调到80克？";

test("咨询线索不截断礼貌请求，旧任务保留旧协议", () => {
  const fresh = planTurn(reply, current, [], []);
  assert.ok(fresh.consult && !fresh.localCommand);
  assert.equal(fresh.consultField, "consultHint");
  const old = planTurn(reply, {
    ...current, selected: { status: "waiting_input", result: { display: { reply: "哪一份？" } } },
  }, [], []);
  assert.ok(!old.routed && old.consult);
  assert.equal(old.consultField, "consult");
});

test("回退后未结束的任务仍能接续，插问不能停放上轮任务", () => {
  const pending = {
    managing: true, features: [],
    selected: { status: "waiting_input", result: { display: { reply: "哪一份？", routingVersion: 1 } } },
  } as const;
  assert.ok(planTurn("第二份", pending, [], []).contextual);
  const aside = planTurn("今天吃了什么", pending, [], []);
  assert.ok(aside.routed && !aside.localRead);
  assert.ok(planTurn("算了，不改了", pending, [], []).cancel);
  assert.ok(!planTurn("算了，不改了，晚餐另记蛋糕", pending, [], []).cancel);
});

test("草稿和入账同名时交给服务端澄清，单独的草稿可走快捷操作", () => {
  const draft = [{ name: "米饭" }];
  const edit = "米饭改成80克";
  assert.ok(planTurn(edit, current, draft, []).localCommand);
  const conflict = planTurn(edit, current, draft, [{ name: "米饭", status: "recorded" }]);
  assert.ok(conflict.contextual && !conflict.localCommand);
  assert.ok(!planTurn("先别改，米饭按80克试算", current, draft, []).localCommand);
});
