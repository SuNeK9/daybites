// Reference sizes describe one count unit. Keep the original nutrition basis
// so repeatedly editing grams never compounds rounding.
export const servingGrams: Readonly<Record<string, number>> = {
  鸡腿: 100,
  鸡蛋: 50,
  米饭: 150,
  香蕉: 120,
  苹果: 180,
  美式: 250,
  馒头: 100,
};
