import { displayNumber, estimatedPortion, meals, sumNutrition, type Entry, type Food, type LedgerView, type Meal, type Nutrition } from "./journal";

export function mealName(meal: Meal) {
  return meals.find(item => item.id === meal)!.label;
}
export function amountText(food: Food) {
  return food.amount === null ? "份量未知" : displayNumber.format(food.amount) + " " + food.unit;
}
export function numberText(value: number | null, fallback = "未知") {
  return value === null ? fallback : displayNumber.format(value);
}
// Round for display only, after summing full-precision food values.
const calories = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });
export function nutritionText(key: keyof Nutrition, value: number | null, fallback = "未知") {
  return key === "kcal" && value !== null ? calories.format(value) : numberText(value, fallback);
}
export function weekday(day: string) {
  return new Intl.DateTimeFormat("zh-CN", { weekday: "long", timeZone: "UTC" }).format(new Date(day));
}
export function summary(items: Entry[]) {
  const { totals, missing } = sumNutrition(items);
  return {
    totals, missing, estimated: items.some(item => item.source === "estimate" || estimatedPortion(item)),
    value: (key: keyof Nutrition) => !items.length ? "0" : nutritionText(key, totals[key] ?? null) + (missing.some(k => k === key) && totals[key] != null ? "*" : ""),
  };
}
export function dailyRecords(view: LedgerView) {
  const recorded = view.entries.filter(entry => entry.status === "recorded");
  const trials = new Map<string, Entry[]>();
  for (const entry of view.entries) {
    if (entry.status !== "trial") continue;
    const group = trials.get(entry.groupId);
    if (group) group.push(entry);
    else trials.set(entry.groupId, [entry]);
  }
  const groups = meals.map(({ id, label }) => ({
    id, label, items: recorded.filter(item => item.meal === id), skipped: view.skipped.some(item => item.meal === id),
  }));
  return { recorded, trials: Array.from(trials.values()), groups };
}
export type MealGroup = ReturnType<typeof dailyRecords>["groups"][number];
