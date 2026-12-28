import { estimatedPortion, nutritionFields, sourceLabels, type Entry, type Food, type Nutrition } from "./journal";
import { amountText, numberText, nutritionText, summary } from "./presentation";
import { referenceText } from "./food-library";

export function foodSource(food: Food) {
  const source = food.fromLibrary ? "食品库 · " + sourceLabels[food.source] : sourceLabels[food.source];
  return source + (estimatedPortion(food) ? " · 单重估算" : "");
}

export function calculation(food: Food) {
  const { basis, amount, unit, nutrition } = food;
  if (!basis || amount === null) return "";
  if (food.official && amount === basis.amount && unit === basis.unit) return "";
  const prefix = food.source === "label" ? "标签" : food.source === "official" ? "官网" : "按";
  const size = basis.portion?.unit === unit ? basis.portion.size : null;
  const converted = size ? " × " + numberText(size) + " " + basis.unit + "/" + unit + " = " + numberText(amount * size) + " " + basis.unit : "";
  const energy = nutrition.kcal === null ? "" : "，折合 " + nutritionText("kcal", nutrition.kcal) + " 千卡";
  return prefix + referenceText(basis) + "。本次 " + amountText(food) + converted + energy + "。";
}

// Calculate the explanation from the same snapshots as the table, including edits.
export function mealAnalysis(items: Entry[], goals: Nutrition) {
  const { totals, missing } = summary(items);
  const sentences: string[] = [];
  const kcal = totals.kcal;
  let leadingItem: Entry | undefined;
  const partial = missing.includes("kcal");
  if (kcal === null) sentences.push("热量数据不足，暂时无法计算这餐的总热量。");
  else {
    const target = goals.kcal ? "，占每日目标的 " + numberText(kcal / goals.kcal * 100) + "%" : "";
    sentences.push((partial ? "已知热量" : "这餐共") + " " + nutritionText("kcal", kcal) + " 千卡" + target + "。");
    if (items.length > 1 && kcal > 0) {
      const highest = items.reduce((a, b) => (a.nutrition.kcal ?? 0) >= (b.nutrition.kcal ?? 0) ? a : b);
      leadingItem = highest;
      sentences.push(highest.name + "占" + (partial ? "已知" : "本餐") + "热量的 " + numberText(highest.nutrition.kcal! / kcal * 100) + "%。");
    }
  }
  if (totals.protein) {
    const main = items.reduce((a, b) => (a.nutrition.protein ?? 0) >= (b.nutrition.protein ?? 0) ? a : b);
    const contribution = "提供 " + numberText(main.nutrition.protein) + " g 蛋白质。";
    if (leadingItem === main) sentences[1] = sentences[1].slice(0, -1) + "，" + contribution;
    else sentences.push(main.name + contribution);
  }
  const estimates = items.filter(i => i.source === "estimate" || estimatedPortion(i) || !i.explicitAmount && !i.official);
  const uncertainty = estimates.length ? estimates.slice(0, 2).map(i => i.name).join("、") +
    (estimates.length > 2 ? "等 " + estimates.length + " 项" : "") + "含估算值，可点表格核对份量。" : "";
  const missingFields = nutritionFields.filter(f => missing.includes(f.key)).map(f => f.label);
  const gaps = missing.length ? missingFields.join("、") + "有缺项。— 表示未知，* 仅含已知小计。" : "";
  return { insight: sentences.join(""), uncertainty, gaps };
}
