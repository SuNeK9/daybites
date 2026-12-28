import { z } from "zod";

export const levels = [25, 50, 75] as const;
const level = z.union([z.literal(25), z.literal(50), z.literal(75)]);
export const estimateSettingsSchema = z.object({ kcal: level, protein: level });
export type EstimateSettings = z.infer<typeof estimateSettingsSchema>;
export const defaultEstimates: EstimateSettings = { kcal: 50, protein: 50 };
export const recommendedEstimates: EstimateSettings = { kcal: 75, protein: 25 };

const value = z.number().nonnegative().max(100_000);
export const estimateSchema = z.union([
  value,
  z.tuple([value, value]).refine(([low, high]) => low <= high),
]);

export function resolveEstimate(input: z.infer<typeof estimateSchema> | null, percent: typeof levels[number]) {
  if (!Array.isArray(input)) return input;
  const [low, high] = input;
  if (low === high) return low;
  return Math.round(low * (100 - percent) + high * percent) / 100;
}
