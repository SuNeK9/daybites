import type { Nutrition } from "./journal";

// Keep the existing shortcut and photo estimates on the same basis, independent of serving size.
export const cookedRicePer100g = { kcal: 130, carbs: 28.2, protein: 2.7, fat: 0.3 } as const satisfies Nutrition;
