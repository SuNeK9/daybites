import { dayProgress } from "./day-progress";
import { dayShortcuts } from "./day-chat";
import { type Food, type LedgerView } from "./journal";

export function quickQuestions(view?: LedgerView, prior?: LedgerView) {
  const entries = view?.entries.filter((e) => e.status === "recorded") ?? [];
  if (!view || !entries.length)
    return [
      dayShortcuts[0],
      prior?.entries.some(
        (e) => e.meal === "breakfast" && e.status === "recorded",
      )
        ? "复制昨天早餐"
        : "今天的饮食目标是什么？",
      "近七天饮食总结",
    ];
  const rows = dayProgress(entries, view.goals);
  const q = rows.some((r) => r.atLimit)
    ? "今天的钠主要来自哪里？"
    : entries.some((e) => e.meal === "dinner")
      ? "今天还能加餐吗？"
      : "下一餐怎么搭配？";
  return [
    dayShortcuts[0],
    dayShortcuts[1],
    q,
    "今日饮食总结",
    "近七天饮食总结",
  ];
}
export function foodBasis(f: Food) {
  const source = f.catalog ? (f.catalog.code.startsWith("recipe:") ? "家常示例" : "食物库") : f.official ? "官网数据" : f.note.startsWith("按固定做法") ? "固定做法" : f.fromLibrary
    ? "个人食品库"
    : f.source === "label"
      ? "营养标签"
      : f.source === "official"
        ? "官网数据"
        : f.source === "manual"
          ? "手动输入"
          : "估算";
  const range = f.estimateRange;
  return (
    source +
    (range && source === "估算" && range[1] > range[0]
      ? " · " + Math.round(range[0]) + "–" + Math.round(range[1]) + " kcal"
      : "")
  );
}
export function sanityCheck(f: Food) {
  const { kcal, carbs, protein, fat } = f.nutrition;
  if (kcal == null || carbs == null || protein == null || fat == null)
    return "";
  const estimated = 4 * (carbs + protein) + 9 * fat;
  if (Math.abs(estimated - kcal) > Math.max(45, kcal * 0.28))
    return "热量与碳蛋脂换算差异较大，请核对份量";
  if (f.unit === "g" && f.amount && carbs + protein + fat > f.amount * 1.1 + 2)
    return "营养素合计超过食物重量，请核对";
  return "";
}
