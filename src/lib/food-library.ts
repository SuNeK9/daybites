import { basisFactor, displayNumber, foodSchema, trackedFields, productSchema, scaleNutrition,
  type Basis, type Food, type Product, type ProductDraft, type Proposal } from "./journal";
import { LedgerError } from "./errors";

export function normalized(value: string) {
  return value.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
}

export function matches(products: Product[], name: string) {
  const key = normalized(name);
  const exact = products.filter(p => normalized(p.name) === key);
  return exact.length ? exact : products.filter(p => p.aliases.some(alias => normalized(alias) === key));
}

// An explicit edit can rename the product or remove an alias. A fresh label
// replaces the old values as a set, without filling gaps from the old label.
export function remember(products: Product[], draft: ProductDraft, id?: string, initialId?: string): Product[] {
  const existing = id ? products.find(p => p.id === id) : products.find(p => normalized(p.name) === normalized(draft.name));
  if (id && !existing) throw new LedgerError("食品库已更新，请刷新后再试。", 409);
  if (id && products.some(p => p.id !== id && normalized(p.name) === normalized(draft.name))) {
    throw new LedgerError("已有同名食品，请补充口味或规格。");
  }
  const names = new Map<string, string>();
  for (const alias of [...(!id && existing ? existing.aliases : []), ...draft.aliases]) {
    if (normalized(alias) !== normalized(draft.name)) names.set(normalized(alias), alias);
  }
  const product = {
    ...draft, id: existing?.id ?? initialId ?? crypto.randomUUID(), aliases: Array.from(names.values()).slice(0, 10),
  };
  return [product, ...products.filter(p => p.id !== product.id)];
}

export function labelDraft(food: Food, aliases: string[] = []) {
  if (food.source !== "label" || food.fromLibrary || !food.basis) return;
  return productSchema.safeParse({ ...food, aliases }).data;
}

// Keep repeated counts consistent. Estimates may supplement a label with an
// explicitly flagged serving weight, but may never replace its nutrient data.
export function learnServing(products: Product[], food: Food, aliases: string[]) {
  const basis = food.basis;
  if (!basis || !food.explicitAmount || food.amount === null || food.unit === "g" || food.unit === "mL") return products;
  const found = matches(products, food.name);
  const product = found[0];
  if (food.fromLibrary && found.length === 1 && basis.portion &&
      (!product.basis.portion || product.basis.portion.estimated && !basis.portion.estimated) &&
      product.basis.unit === basis.unit && product.basis.amount === basis.amount &&
      trackedFields.every(({ key }) => product.basis.nutrition[key] === basis.nutrition[key])) {
    return products.map(p => p.id === product.id ? { ...p, basis: { ...p.basis, portion: basis.portion } } : p);
  }
  // Research attached to an individual meal must not silently become a permanent reference.
  if (food.research || food.source !== "estimate" || food.fromLibrary || found.length || !aliases.length || basis.unit !== food.unit) return products;
  const draft = productSchema.safeParse({ ...food, aliases });
  return draft.success ? remember(products, draft.data) : products;
}

export function standardBasis(basis: Basis): Basis {
  if (basis.unit !== "g" && basis.unit !== "mL") return basis;
  return { ...basis, amount: 100, nutrition: scaleNutrition(basis.nutrition, 100 / basis.amount) };
}

export function referenceText(basis: Basis) {
  const portion = basis.portion;
  const value = basis.nutrition.kcal;
  return "每 " + basis.amount + " " + basis.unit + (value === null ? "" : " " + displayNumber.format(value) + " 千卡")
    + (portion ? "，每" + portion.unit + (portion.estimated ? "估计约 " : " ") + displayNumber.format(portion.size) + " " + basis.unit : "");
}

export type Reference = Pick<Food, "name" | "category" | "source" | "official"> & { basis: Basis };
export type OfficialLookup = (name: string) => Promise<Reference | null>;

export function referenceUnit(ref: Reference, unit: Food["unit"]) {
  const target = ref.basis.portion?.unit ?? ref.basis.unit;
  if (ref.source === "label" && !ref.official && target === "份" && unit !== "g" && unit !== "mL") return "份";
  if (["颗", "粒", "个"].includes(unit) && ["颗", "粒"].includes(target)) return target;
  if (target === "个" && /糖|丸/.test(ref.name) && (unit === "颗" || unit === "粒")) return target;
  if (ref.official && unit === "份" && target === "个") return target;
  return unit;
}

export function useReference(ref: Reference, amount: number | null, unit: Food["unit"], explicitAmount: boolean):
  Food | Extract<Proposal, { kind: "clarify" }> {
  const { basis, name, category, source, official } = ref;
  unit = referenceUnit(ref, unit);
  if (amount === null) return { kind: "clarify", question: name + " 吃了多少？请补一下份量和单位。" };
  const factor = basisFactor(basis, amount, unit);
  if (factor === null) {
    const tip = (basis.unit === "g" || basis.unit === "mL") && unit !== "g" && unit !== "mL"
      ? "请在「我的食品库」补上每" + unit + "的" + (basis.unit === "g" ? "克数" : "毫升数") + "，或直接按 " + basis.unit + " 记录。"
      : "请按 " + basis.unit + " 补充实际份量。";
    return { kind: "clarify", question: "「" + name + "」按 " + basis.unit + " 标注。" + tip };
  }
  const note = official ? official.explanation
    : "沿用我的食品库" + (source === "estimate" ? "的估算" : "") + "，" + referenceText(basis) + "。";
  const food = foodSchema.safeParse({
    name, category, source, basis, amount, unit, explicitAmount, weight: "unknown", note, official,
    fromLibrary: !official, nutrition: scaleNutrition(basis.nutrition, factor),
  });
  return food.success ? food.data : { kind: "clarify", question: "请核对「" + name + "」的份量和单位。" };
}
