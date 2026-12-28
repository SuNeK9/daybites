import { unitSchema, type Product, type Proposal } from "./journal";
import type { AnalysisMode } from "./contracts";
import { matches, normalized, useReference, type OfficialLookup } from "./food-library";
import { trialIntent } from "./shortcuts";

const digits: Record<string, number> = { 零: 0, 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 半: 0.5 };
function quantity(value: string) {
  if (value.includes("十")) {
    const [tens, ones] = value.split("十");
    return (tens ? digits[tens] : 1) * 10 + (ones ? digits[ones] : 0);
  }
  return digits[value] ?? Number(value);
}
const units = "桶|听|支|枚|只|" + unitSchema.options.map(u => u.toLowerCase()).join("|");
const count = "(\\d+(?:\\.\\d+)?|[一二三四五六七八九]?十[一二三四五六七八九]?|[零一二两三四五六七八九半])(克|毫升|" + units + ")";
const prefix = new RegExp("^" + count + "(.+)$");
const suffix = new RegExp("^(.+?)" + count + "$");
function parseQuantity(text: string) {
  const before = prefix.exec(text);
  const after = before ? null : suffix.exec(text);
  if (!before && !after) return { name: text };
  const [name, value, rawUnit] = before ? [before[3], before[1], before[2]] : after!.slice(1);
  const unit = unitSchema.parse(/^(桶|听|支|枚|只)$/.test(rawUnit) ? "份" : rawUnit === "克" ? "g" : /^(ml|毫升)$/.test(rawUnit) ? "mL" : rawUnit);
  return { name, amount: quantity(value), unit };
}

export function relevantProducts(products: Product[], text: string) {
  const input = normalized(text);
  return products.filter(p => [p.name, ...p.aliases].some(name => normalized(name).length >= 2 && input.includes(normalized(name))))
    .slice(0, 12).map(({ name, aliases, basis }) => ({
      name, aliases, unit: basis.unit, portion: basis.portion,
    }));
}

export function ambiguous(name: string, found: Product[]): Extract<Proposal, { kind: "clarify" }> {
  return { kind: "clarify", question: "「" + name + "」对应多个食品，请写全名：" + found.slice(0, 3).map(p => p.name).join("、") + "。" };
}

export async function lookupSingle(raw: string, mode: AnalysisMode, products: Product[], official?: OfficialLookup, canEstimate = false): Promise<Proposal | null> {
  const text = normalized(raw).replace(/[。!]+$/, "")
    .replace(/^(早餐|早饭|午餐|午饭|中午|晚餐|晚饭|加餐|夜宵)[:,]?/, "");
  const query = /^(?:查一下|查查|查询)|(?:多少(?:热量|大卡|千卡)|热量多少|营养成分|\?)\??$/.test(text);
  const dish = text.replace(/^(?:查一下|查查|查询|如果|假如|假设|试算|帮我算算|算一下):?/, "")
    .replace(/^我?(?:又|刚刚|刚)?(?:吃了?|喝了?)/, "")
    .replace(/(?:的?热量多少|有?多少(?:热量|大卡|千卡)|的?营养成分)\??$/, "").replace(/\?$/, "");
  const { name, amount, unit } = parseQuantity(dish);
  if (!name || name.length > 100 || /[,+、。?!]|改成|改为|换成|不吃|没吃|每\d/.test(name)) return null;
  const found = matches(products, name);
  if (found.length > 1) return ambiguous(name, found);
  const ref = found[0] ?? await official?.(name);
  if (!ref) return null;
  if (canEstimate && unit && unit !== "g" && unit !== "mL" && !ref.basis.portion &&
    (ref.basis.unit === "g" || ref.basis.unit === "mL")) return null;
  const assumed = !unit && (ref.basis.unit === "g" || ref.basis.unit === "mL") ? null : 1;
  const food = useReference(ref, amount ?? assumed, unit ?? ref.basis.unit, !!unit);
  if ("kind" in food) return food;
  const status = query || mode === "trial" || trialIntent(text) ? "trial" : "recorded";
  return { kind: "save", status, changes: [{ food, entryId: null }] };
}

// For mixed meals the model identifies the items. Apply exact, trusted references
// after that step so the model cannot silently replace their numeric values.
export async function enrichMeal(proposal: Proposal, official?: OfficialLookup): Promise<Proposal> {
  if (proposal.kind !== "save" || !official) return proposal;
  const changes = [];
  for (const change of proposal.changes) {
    const { food } = change;
    if (food.source !== "estimate" || food.fromLibrary || change.entryId) {
      changes.push(change);
      continue;
    }
    const ref = await official(food.name);
    if (!ref) {
      changes.push(change);
      continue;
    }
    const item = useReference(ref, food.amount, food.unit, food.explicitAmount);
    if ("kind" in item) return item;
    if (food.research) item.research = food.research;
    changes.push({ ...change, food: item });
  }
  return { ...proposal, changes };
}
