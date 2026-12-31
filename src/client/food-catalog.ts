import { z } from "zod";
import { foodSchema, nutritionSchema, type CatalogPortion } from "@/lib/journal";
import { withDeadline } from "./request-deadline";

const reference = z.object({
  id: z.string(), name: z.string(), source: z.string(), detail: z.string(),
  state: z.enum(["unknown", "raw", "cooked"]), waste: z.number().nullable(),
  per100: nutritionSchema, additions: z.boolean(),
});
const results = z.object({ items: z.array(reference), match: z.string().nullable() });
const serving = z.object({ food: foodSchema, item: reference });
export type Reference = z.infer<typeof reference>;

async function post(data: object, cancel?: AbortSignal) {
  return withDeadline(8000, async signal => {
    const response = await fetch("/api/food-catalog", {
      method: "POST", headers: { "Content-Type": "application/json" },
      credentials: "same-origin", body: JSON.stringify(data), signal,
    });
    if (!response.ok) {
      if (response.status === 401) throw Error("登录已失效，请重新登录。");
      if (response.status === 422) throw Error("请核对重量及配料，成品无需再加油。");
      throw Error("食物库暂不可用，请稍后再试或手动填写。");
    }
    return response.json() as Promise<unknown>;
  }, cancel);
}

export async function searchFoods(query: string, signal: AbortSignal) {
  return results.parse(await post({ query }, signal));
}

export async function calculatePortion(portion: CatalogPortion, signal?: AbortSignal) {
  return serving.parse(await post({ portion }, signal));
}
