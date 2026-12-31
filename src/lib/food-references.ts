import type { Nutrition } from "./journal";

// DayBites' default energy for plain cooked rice. The other nutrients are unchanged.
export const cookedRicePer100g = { kcal: 150, carbs: 28.2, protein: 2.7, fat: 0.3 } as const satisfies Nutrition;
export const cookedRiceNote = `按无盐白米饭每 100 克 ${cookedRicePer100g.kcal} 千卡估算。`;
