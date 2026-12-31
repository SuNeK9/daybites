import { beijingDate, offsetDay, nextAmount, type Food, type Meal, type Proposal, type Entry } from "./journal";
import type { AnalysisMode } from "./contracts";
import { cookedRiceNote, cookedRicePer100g } from "./food-references";

export function trialIntent(text: string) {
  return /^(如果|假如|假设|试算|先算|估算一下|帮我算|帮我估|算算|算一下|能不能算|想知道|有多少热量|这份.*多少)/.test(text.trim());
}

export function explicitMeal(text: string): Meal | undefined {
  if (/^(早餐|早饭)(?![店])/.test(text)) return "breakfast";
  if (/^(午餐|午饭|中午)/.test(text)) return "lunch";
  if (/^(晚餐|晚饭)/.test(text)) return "dinner";
  if (/^(加餐|夜宵)/.test(text)) return "snack";
}

const referenceRice: Food = {
  name: "熟米饭", amount: 100, unit: "g", weight: "cooked", category: "food",
  nutrition: cookedRicePer100g,
  source: "estimate", explicitAmount: true, note: cookedRiceNote,
};

export function interpretShortcut(
  raw: string, entries: Entry[], day: string, mode: AnalysisMode, today = beijingDate(),
): Proposal | null {
  const normalized = raw.normalize("NFKC").trim().replace(/[。！!]$/, "");
  const meal = explicitMeal(normalized);
  const text = meal ? normalized.replace(/^(早餐|早饭|午餐|午饭|中午|晚餐|晚饭|加餐|夜宵)[：:,，\s]*/, "") : normalized;
  if (/^结算\s*(今天|昨天)$/.test(text)) return { kind: "view", day: text.endsWith("昨天") ? offsetDay(today, -1) : today };
  if (mode !== "trial" && meal && /^(没吃|没有吃|不吃了)$/.test(text)) return { kind: "skip", meal };
  if (mode !== "trial" && /^(我)?(已经)?吃了$|^确认(入账)?$/.test(text)) {
    const trials = [...new Map(entries.filter((entry) => entry.status === "trial" && entry.day === day)
      .map((entry) => [entry.groupId, entry.id])).values()];
    if (trials.length === 1) return { kind: "confirm", entryId: trials[0] };
    return { kind: "clarify", question: trials.length ? "请在下方试算里选要入账的一笔。" : "这一天还没有待确认的试算。" };
  }

  const correction = text.match(/^(.{1,30}?)(?:改成|更正为|改为|改到)\s*(\d+(?:\.\d+)?)\s*(克|g|毫升|ml|份|杯|瓶|个|碗|颗|勺|片|块|袋|包|根|条|盒|粒|罐)$/i);
  if (correction && mode === "trial") return { kind: "clarify", question: "试算不会修改账本，请输入想试算的食物和份量。" };
  if (correction) {
    const [, name, rawAmount, rawUnit] = correction;
    const amount = Number(rawAmount);
    const unit = rawUnit === "克" ? "g" : /^(ml|毫升)$/i.test(rawUnit) ? "mL" : rawUnit.toLowerCase();
    const match = entries.filter((entry) => entry.day === day && entry.status === "recorded"
      && (!meal || entry.meal === meal)
      && (entry.name === name.trim() || entry.name.replace(/^[生熟]/, "") === name.trim()) && entry.unit === unit);
    if (amount <= 0 || amount > 50_000) return { kind: "clarify", question: "请确认要改成多少份量。" };
    if (match.length > 1) return { kind: "select", question: "当天有多笔同名记录，请选要修改的那一笔。", amount, entryIds: match.map((entry) => entry.id) };
    if (match.length === 1) {
      return { kind: "save", status: "recorded", changes: [{ entryId: match[0].id, food: nextAmount(match[0], amount) }] };
    }
    return { kind: "clarify", question: "这一天未找到同单位的对应记录。可以在账本里选中要改的食物。" };
  }
  const status = mode === "trial" || trialIntent(text) ? "trial" : "recorded";
  const dishText = text.replace(/^((如果|假如|假设)我?吃|试算[：:]?|帮我算算|算一下|我又吃了|又吃了|吃了)\s*/, "")
    .replace(/^(\d+(?:\.\d+)?\s*(?:g|克))\s*(.+)$/i, "$2$1");
  const rice = dishText.match(/^(?:(?:熟白|熟|白|大)?米饭|白饭)\s*(\d+(?:\.\d+)?)\s*(?:g|克)$/i);
  if (rice) {
    const amount = Number(rice[1]);
    if (amount <= 0 || amount > 5000) return { kind: "clarify", question: "请确认米饭的实际份量（克）。" };
    return { kind: "save", status, changes: [{ entryId: null, food: nextAmount(referenceRice, amount) }] };
  }
  if (/^(一杯|大杯|中杯|小杯)?(冰|热)?(?:美式|美式咖啡|黑咖啡)$/.test(dishText)) {
    const size = dishText.match(/^[大中小]杯/)?.[0];
    const coffee: Food = {
      name: size ? `${size}美式` : "美式咖啡", amount: 1, unit: "杯", weight: "unknown", category: "drink",
      nutrition: { kcal: 5, carbs: 0, protein: null, fat: 0 }, source: "estimate",
      explicitAmount: true, note: "按一杯无糖无奶美式粗估。蛋白质随配方变化，暂留空。",
    };
    return { kind: "save", status, changes: [{ entryId: null, food: coffee }] };
  }
  if (/^(一瓶|一杯)?(白开水|白水|纯净水|矿泉水)(一瓶|一杯)?$/.test(dishText)) {
    const water: Food = {
      name: "饮用水", amount: 1, unit: dishText.includes("瓶") ? "瓶" : "杯", weight: "unknown", category: "drink",
      nutrition: { kcal: 0, carbs: 0, protein: 0, fat: 0 },
      source: "estimate", explicitAmount: true, note: "按无添加的水记录，份量未给时默认一杯。",
    };
    return { kind: "save", status, changes: [{ entryId: null, food: water }] };
  }
  return null;
}
