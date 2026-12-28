import type { Entry, Food, FoodChange, Meal } from "./journal";
import { LedgerError } from "./errors";

function canonical(name: string) {
  return name.normalize("NFKC").toLowerCase()
    .replace(/\d+(?:\.\d+)?\s*(?:kg|ml|克|毫升|g|大卡|千卡|kcal)/g, "")
    .replace(/[\s\p{P}\p{S}]/gu, "")
    .replace(/^(?:一|半|两|\d+)(?:大|小|中)?(?:碗|份|杯|个|盒|盘)/, "")
    .replace(/去皮|带皮|去骨|带骨|可食部|熟重|生重|大份|小份|大碗|小碗/g, "")
    .replace(/^(?:白米饭|熟米饭|白饭)$/, "米饭")
    .replace(/^(?:水煮蛋|水煮鸡蛋|煮鸡蛋)$/, "鸡蛋")
    .replace(/水饺/g, "饺子");
}

export function similarDish(a: string, b: string) {
  const [short, long] = [canonical(a), canonical(b)].sort((x,y) => x.length - y.length);
  if (!short) return a.trim() === b.trim();
  if (short === long) return true;
  if (short.length < 2) return false;
  // Allow a brand, region or cooking method, but not 鸡蛋 vs 鸡蛋炒饭.
  if (long.endsWith(short) && (short.length >= 3 || long.length <= short.length + 3)) return true;
  if (short.length < 4 || short.at(-1) !== long.at(-1) || long.length - short.length > 2) return false;
  // Match small spelling differences and insertions while preserving the dish type.
  let prefix = 0, suffix = 0;
  while (prefix < short.length && short[prefix] === long[prefix]) prefix++;
  while (suffix < short.length - prefix && short.at(-1-suffix) === long.at(-1-suffix)) suffix++;
  return prefix + suffix === short.length ||
    (prefix > 0 && short.length >= 5 && prefix + suffix === short.length - 1);
}

function summary(food: Food) {
  return { name: food.name, amount: food.amount, unit: food.unit, kcal: food.nutrition.kcal };
}
export type DuplicatePair = {
  meal?: Meal;
  index: number;
  recorded: boolean;
  previous: ReturnType<typeof summary>;
  incoming: ReturnType<typeof summary>;
};
export class DuplicateWarning extends LedgerError {
  constructor(readonly pairs: DuplicatePair[], readonly token: string) {
    super("同一餐有相似菜品，请确认是否重复计入。", 409);
  }
}

export function checkMeal(entries: Entry[], day: string, meal: Meal, changes: FoodChange[]) {
  const replacing = new Set(changes.map(change => change.entryId));
  const existing = entries.filter(e => e.day === day &&
    e.status === "recorded" && !replacing.has(e.id));
  const pairs: DuplicatePair[] = [];
  const kept: Food[] = [];
  changes.forEach(({food}, index) => {
    const slot = food.mealHint ?? meal;
    const recorded = existing.find(e => e.meal === slot && similarDish(food.name, e.name));
    const previous = recorded ?? kept.find(e => (e.mealHint ?? meal) === slot && similarDish(food.name, e.name));
    if (previous) pairs.push({ index, meal: slot, recorded: !!recorded, previous: summary(previous), incoming: summary(food) });
    else kept.push(food);
  });
  return pairs;
}

export function duplicateIds(entries: Entry[]) {
  const ids = new Set<string>();
  entries.forEach((item, i) => {
    if (item.status !== "recorded") return;
    for (let j = 0; j < i; j++) {
      const other = entries[j];
      if (other.day === item.day && other.meal === item.meal && other.status === "recorded" &&
          similarDish(item.name, other.name)) {
        ids.add(item.id);
        ids.add(other.id);
      }
    }
  });
  return ids;
}
