import { normalized, matches } from "./food-library";
import { scaleNutrition, nutritionSchema, type Food, type Ledger, type Product, type Nutrition } from "./journal";

export type Serving = import("zod").infer<typeof import("./journal").dishServingSchema>;
export type Dish = {name:string; serving?:Serving; recipe?:string; sampleId?:string; fixed?:Nutrition};
export type DishView = Dish & {sample?:{id:string;day:string;grams:number;nutrition:Nutrition}};

export function dishSample(food:Food){
  if(food.unit!=="g" || !food.amount || food.nutrition.kcal===null || food.official || food.source==="label")return;
  const value=nutritionSchema.safeParse(scaleNutrition(food.nutrition,100/food.amount)).data;
  if(value && value.kcal!==null && value.kcal<=950)return value;
}

export function dishViews(ledger:Ledger):DishView[]{
  const latest=new Map<string, NonNullable<DishView["sample"]>>();
  const samples=new Map<string, NonNullable<DishView["sample"]>>();
  for(const e of ledger.entries){
    if(e.status!=="recorded" || !e.amount || e.fromLibrary)continue;
    const nutrition=dishSample(e);
    if(nutrition){
      const sample={id:e.id,day:e.day,grams:e.amount,nutrition};
      latest.set(normalized(e.name),sample);
      samples.set(e.id,sample);
    }
  }
  return (ledger.dishes??[]).map(d=>({...d,sample:latest.get(normalized(d.name)) ?? samples.get(d.sampleId??"")}));
}

export function dishCandidates(existing:Dish[],foods:Food[],products:Product[]){
  const keys=new Set(existing.map(d=>normalized(d.name)));
  const fresh:Dish[]=[];
  for(const f of foods){
    const name=f.name.trim(), key=normalized(name);
    if(f.skipDish || !key || keys.has(key) || f.official || f.source==="label" ||
      matches(products,name).length || /[\r\n]|https?:\/\/|^(未知|未识别|其他|食物)$/.test(name))continue;
    keys.add(key);
    fresh.push({name});
  }
  return fresh;
}

export function learnDishes(existing:Dish[],foods:Food[],products:Product[]){
  return [...dishCandidates(existing,foods,products),...existing];
}

export function fixedProducts(dishes:Dish[]=[],products:Product[]=[]):Product[]{
  return dishes.flatMap(d=>d.fixed&&!matches(products,d.name).length?[{
    name:d.name,aliases:[],source:"estimate" as const,id:"dish:"+d.name,category:"food" as const,
    basis:{unit:"g" as const,amount:100,nutrition:d.fixed,
      portion:d.serving && d.serving.unit!=="g"?{unit:d.serving.unit,size:d.serving.grams}:undefined},
  }]:[]);
}
