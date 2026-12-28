import { z } from "zod";
import { estimateSchema, resolveEstimate } from "./estimate-settings";
import { trackedFields, type Food, type Nutrition } from "./journal";

// Some models return ranges even for nutrients requested as point estimates.
// Only kcal and protein have user-selectable percentiles.
const midpoint = estimateSchema.nullable().catch(null).transform(value => resolveEstimate(value, 50));
export const nutrients = z.object({
  protein: estimateSchema.nullable().catch(null),
  carbs: midpoint,
  fat: midpoint,
  sodiumMg: midpoint,
  fiberG: midpoint,
});

type Values = z.infer<typeof nutrients>;
export const nutrientKeys = ["carbs", "protein", "fat", "sodiumMg", "fiberG"] as const;
export function missingNutrients(item: Partial<Values>) {
  return nutrientKeys.filter(key => item[key] == null);
}

// Patches can only populate absent nutrients of the indicated dish.
export function supplement<T extends Values>(items: T[], raw: unknown) {
  const patches = z.object({ foods: z.array(nutrients.extend({ index: z.number().int().nonnegative() })).max(20) }).parse(raw);
  for (const patch of patches.foods) {
    const item = items[patch.index];
    if (!item) continue;
    for (const key of missingNutrients(item)) {
      if (patch[key] != null) Object.assign(item, { [key]: patch[key] });
    }
  }
}

// Keep the original label basis intact so model estimates never become label data.
export function completeMeal(reference: Food, estimate: Food): Food {
  if (reference.official || !reference.amount || reference.amount !== estimate.amount || reference.unit !== estimate.unit) return reference;
  const nutrition: Nutrition = { ...reference.nutrition };
  const added: string[] = [];
  for (const { key, label } of trackedFields) {
    if (nutrition[key] == null && estimate.nutrition[key] != null) {
      nutrition[key] = estimate.nutrition[key];
      added.push(label);
    }
  }
  if (!added.length) return reference;
  return { ...reference, nutrition, note: (added.join("、") + "为估算值。" + reference.note).slice(0,300) };
}
