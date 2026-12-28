import { test } from "node:test";
import assert from "node:assert/strict";
import { applyMutation } from "./python-ledger";
import {
  mutationSchema,
  type Entry,
  type LedgerView,
} from "../src/lib/journal";

const day = "2026-12-16";
function entry(name: string, meal: Entry["meal"] = "snack"): Entry {
  return {
    id: crypto.randomUUID(),
    groupId: crypto.randomUUID(),
    day,
    meal,
    name,
    amount: 100,
    unit: "g",
    weight: "unknown",
    note: "",
    category: "food",
    source: "estimate",
    explicitAmount: false,
    status: "recorded",
    createdAt: new Date().toISOString(),
    nutrition: {
      kcal: 100,
      protein: 10,
      carbs: 12,
      fat: 2,
      sodiumMg: 30,
      fiberG: 1,
    },
  };
}
const view: LedgerView = {
  entries: [
    entry("FoYes 蛋白粉"),
    entry("米饭"),
    entry("牛肉水饺"),
    entry("鸡蛋", "breakfast"),
  ],
  skipped: [],
  day,
  analysisEnabled: true,
  undoToken: null,
  goals: { kcal: 1800, protein: 100, carbs: 200, fat: 60 },
};
import {
  quickQuestions,
  sanityCheck,
} from "../src/lib/meal-assist";
test("habits are stored by explicit confirmation only", () => {
  const rice = entry("米饭");
  const text = "午餐吃鸡腿去皮";
  const op = {
    kind: "habit" as const,
    text,
    requestId: crypto.randomUUID(),
    remove: false,
  };
  const next = applyMutation(view, op);
  assert.deepEqual(next.habits, [text]);
  assert.deepEqual(applyMutation(next, { ...op, remove: true }).habits, []);
  assert.ok(quickQuestions(view).includes("今日饮食总结"));
  assert.ok(
    sanityCheck({ ...rice, nutrition: { ...rice.nutrition, kcal: 800 } }),
  );
});

import { progressResponse } from "../src/client/recognition-response";
test("progress handles split UTF-8 and rejects a stream without final data", async () => {
  const input = new TextEncoder().encode(
    '{"stage":"复核中"}\n{"status":200,"data":{"foods":[]}}\n',
  );
  const headers = { "Content-Type": "application/x-ndjson" };
  const response = new Response(
    new ReadableStream({
      start(c) {
        for (const x of input) c.enqueue(Uint8Array.of(x));
        c.close();
      },
    }),
    { headers },
  );
  const stages: string[] = [];
  assert.deepEqual(await progressResponse(response, (s) => stages.push(s)), {
    foods: [],
  });
  assert.deepEqual(stages, ["复核中"]);
  await assert.rejects(
    progressResponse(new Response("", { headers }), () => {}),
    /连接中断/,
  );
});
