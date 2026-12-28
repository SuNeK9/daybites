import type { Food } from "./journal";

export const soupNotice = "汤未喝完，实际钠摄入未知。";

// A short reply to a serving question changes only the broth, not the solids.
const broth = /(?:汤(?:只|就|还|我|也)?(?:喝了?|剩了?)?(?:一半|半碗|没喝(?:完)?|几口)|没喝汤|不喝汤|只喝了?半碗汤)/;

// Apply after reference matching as well as recognition. Never mutate the catalogue.
export function withoutSoupSodium(food: Food): Food {
  return {
    ...food,
    partialSoup: true,
    skipDish: true,
    note: soupNotice,
    nutrition: { ...food.nutrition, sodiumMg: null },
    basis: food.basis && {
      ...food.basis,
      nutrition: { ...food.basis.nutrition, sodiumMg: null },
    },
  };
}

export function applySoupStatus(foods: Food[], draft: Food[], text: string) {
  const message = text.replace(/\s/g, "").replace(/^补充这餐[:：]?/, "").replace(/[。!！]$/, "");
  const mention = foods.length === 1 && message.match(broth)?.[0];
  const finished = foods.length === 1 && /汤(?:也|都|全部|全)?喝完了?|汤全喝了/.test(message);
  for (const [i, food] of foods.entries()) {
    const previous = draft.filter(f => f.name === food.name && f.mealHint === food.mealHint);
    const prior = previous.length === 1 ? previous[0] : undefined;
    if (finished) {
      food.partialSoup = false;
      continue;
    }
    const solid = food.category !== "drink" && !/汤$/.test(food.name);
    if (solid && mention && mention === message && prior) {
      foods[i] = withoutSoupSodium(prior);
    } else if ((solid && mention) || (food.partialSoup ?? prior?.partialSoup)) {
      foods[i] = withoutSoupSodium(food);
    }
  }
  return foods.some(food => food.partialSoup);
}
