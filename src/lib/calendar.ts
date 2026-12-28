import { offsetDay, sumNutrition, type Entry } from "./journal";

export type CalendarTotal = { kcal: number | null; partial: boolean };
export type MonthView = { month: string; days: Record<string, CalendarTotal> };

export function summarizeMonth(month: string, entries: readonly Entry[]): MonthView {
  const groups = new Map<string, Entry[]>();
  for (const entry of entries) {
    if (entry.status !== "recorded" || !entry.day.startsWith(month + "-")) continue;
    const items = groups.get(entry.day);
    if (items) items.push(entry);
    else groups.set(entry.day, [entry]);
  }
  const days: MonthView["days"] = {};
  for (const [day, items] of groups) {
    const { totals, missing } = sumNutrition(items);
    days[day] = { kcal: totals.kcal, partial: missing.includes("kcal") && totals.kcal !== null };
  }
  return { month, days };
}

// Monday first. Keep empty cells outside the month so their totals are never ambiguous.
export function monthGrid(month: string) {
  const first = month + "-01";
  const previous = offsetDay(first, -1).slice(0, 7);
  const next = offsetDay(first, 31).slice(0, 7);
  const length = Number(offsetDay(next + "-01", -1).slice(-2));
  const leading = (new Date(first).getUTCDay() + 6) % 7;
  const dates = Array.from({ length: Math.ceil((leading + length) / 7) * 7 }, (_, index) =>
    index < leading || index >= leading + length ? null : offsetDay(first, index - leading));
  return { previous, next, dates };
}
