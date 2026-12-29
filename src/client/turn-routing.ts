import type { Entry, Food } from "../lib/journal";
import { isNutritionQuestion } from "../lib/nutrition-chat";
import type { RuntimeTask } from "./task-api";

type Session = {
  managing: boolean;
  features: readonly string[];
  selected?: Pick<RuntimeTask, "status" | "result">;
};

/** Decide which shortcuts to defer. Only the server can grant capabilities. */
export function planTurn(
  raw: string,
  { managing, features, selected }: Session,
  draft: readonly Pick<Food, "name">[],
  entries: readonly Pick<Entry, "name" | "status">[],
) {
  // A pending task can predate a rollout or rollback.
  const display = selected?.result.display;
  const routed = managing && (display ? display.routingVersion === 1 : features.includes("routing"));
  const summaryRequest = /饮食总结|总结今天|总结这周|周报|近七天/.test(raw);
  const copyRequest = /复制|照旧|老样子|同款|跟昨天一样/.test(raw);
  const nutritionRead = features.includes("nutrition") && /钠|纤维|蛋白质|碳水|脂肪|热量/.test(raw) &&
    /多少|为什么|怎么会|哪里|来源|来自|明细|分析|占比|超标/.test(raw) && !/改成|改为|帮我记|补记|换成|删掉/.test(raw);
  const consult = isNutritionQuestion(raw) || summaryRequest || nutritionRead;
  const cancel = /^(取消|不用了?|不需要|不要了?|算了|不改了|取消修改|放弃草稿|清空草稿)[。！!]*$/.test(raw) ||
    (routed && /^(?:算了[，, ]*)?(?:别动了|不改了|取消这次修改)[。！!]*$/.test(raw));
  const ambiguousDraft = routed && !/草稿/.test(raw) && draft.some(food =>
    raw.includes(food.name) && entries.some(e => e.status === "recorded" && e.name === food.name),
  );
  const contextual = routed && (
    selected?.status === "waiting_input" || display?.operation === "edit" || (!!selected && consult) ||
    /假如|要是|假设|如果|试算|先别|先不|别动|不要|不用|只想|只是想|单价|记住/.test(raw) || ambiguousDraft
  );
  return {
    routed, summaryRequest, copyRequest, consult, cancel, contextual,
    consultField: routed ? "consultHint" : "consult",
    localRead: !routed || !selected,
    localCommand: !contextual && !(routed && consult),
  };
}

type Stage = "input" | "date_blocked" | "shortcut" | "fresh" | "continue" | "switch" | "presented" | "cancel";

/** Local diagnostics only. Never include text, arguments, accounts or task identifiers. */
export function routeEvent(stage: Stage) {
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("daybites:route", { detail: stage }));
}
