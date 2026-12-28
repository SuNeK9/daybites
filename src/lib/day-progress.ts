import { trackedFields, type DailyGoals, type DayMetrics, type Food } from "./journal";

export const defaultLimits = { sodiumLimitMg: 2000, fiberMinimumG: 25 };

export function dayProgress(items: Food[], goals: DailyGoals, metrics?: DayMetrics) {
  const targets = { ...defaultLimits, ...goals };
  return trackedFields.map(({ key, label, unit }) => {
    const goal = key === "sodiumMg" ? targets.sodiumLimitMg :
      key === "fiberG" ? targets.fiberMinimumG : targets[key];
    let known = 0, sum = 0;
    for (const item of items) {
      const value = item.nutrition[key];
      if (value != null) { known++; sum += value; }
    }
    const projected = metrics?.count === items.length ? metrics : undefined;
    const amount = projected ? projected.totals[key] : !known && items.length ? null : Math.round(sum * 100) / 100;
    const missing = projected ? projected.missing[key] : items.length - known;
    const ratio = goal != null && goal > 0 && amount != null ? amount / goal : null;
    const atLimit = key === "sodiumMg" && goal != null && amount != null && amount >= goal;
    return { key, label, unit, goal, amount, missing, ratio, atLimit };
  });
}
