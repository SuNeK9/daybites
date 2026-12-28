export type GoalMode = "增肌" | "维持体重" | "减脂";

export function goalPlan(height: number, weight: number, age: number, sex: string, activity: number, mode: GoalMode) {
  if (![height, weight, age].every(Number.isFinite) || height < 100 || height > 250 ||
      weight < 30 || weight > 350 || !Number.isInteger(age) || age < 18 || age > 100 ||
      !["男", "女"].includes(sex) || ![1.5, 1.75, 2.1].includes(activity)) return;
  // Mifflin–St Jeor, Endotext Table 12. Resting expenditure is not a daily target.
  const resting = 9.99 * weight + 6.25 * height - 4.92 * age + (sex === "男" ? 5 : -161);
  if (resting <= 0) return;
  const maintenance = Math.round(resting * activity);
  const maintain = mode === "维持体重";
  const grams = (n: number) => Math.round(n * 10) / 10;
  const carbs = grams(maintain ? maintenance * .55 / 4 : weight * (mode === "增肌" ? 4 : 2));
  const protein = grams(maintain ? maintenance * .2 / 4 : weight * 2);
  const fat = maintain ? grams(maintenance * .25 / 9) : 60;
  const kcal = maintain ? maintenance : Math.round(4 * (carbs + protein) + 9 * fat);
  return { resting: Math.round(resting), maintenance, goals: { kcal, carbs, protein, fat } };
}
