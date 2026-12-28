import { nextAmount, type Food } from "./journal";
import { normalized } from "./food-library";

type Ratio = {name:string; scoops:number; grams:number};
export type ScoopContext = {name:string; intake?:number; ratio?:Ratio};

export function priorScoopRule(rule:string, habits:string[]){
  const key=(s:string)=>normalized(s).match(/^(.+)每\d+(?:\.\d+)?勺是\d+(?:\.\d+)?克$/)?.[1];
  const name=key(rule);
  return name ? habits.find(h=>key(h)===name && normalized(rule)!==normalized(h)) : undefined;
}

// Only calculate when a single product is identifiable. More complex language stays with the model.
export function scoopHabit(raw:string, foods:Food[], habits:string[], prior?:ScoopContext){
  if(foods.length!==1 || foods[0].unit!=="g" || !foods[0].amount)return;
  const food=foods[0], name=food.name;
  const text=normalized(raw);
  if(/[?？]|多少|是不是|别人|朋友|他吃|她吃|没吃|不吃|换了|另外|剩下/.test(text))return;
  const previous=prior?.name===name ? prior : undefined;
  const conversion=/(\d+(?:\.\d+)?)勺(?:约|是|为|=|等于|有|重|共|约为)?(\d+(?:\.\d+)?)(?:克|g)/;
  const match=text.match(conversion);
  const rest=text.replace(conversion,"");
  if(/\d+(?:\.\d+)?(?:克|g)|[~至到\-]/.test(rest))return;
  const counts=[...rest.matchAll(/(\d+(?:\.\d+)?)勺/g)];
  if(counts.length>1 || (!match&&!counts.length))return;
  const intake=counts.length ? Number(counts[0][1]) : previous?.intake;
  const saved=habits.filter(h=>normalized(h).startsWith(normalized(name)+"每")).map(h=>normalized(h).match(conversion)).filter(Boolean);
  const source=match ?? (previous?.ratio ? undefined : saved.length===1?saved[0]:undefined);
  const ratio=source ? {name,scoops:Number(source[1]),grams:Number(source[2])} : previous?.ratio;
  const context={name,intake,ratio};
  if(!ratio || !ratio.scoops || !ratio.grams || !Number.isFinite(ratio.grams/ratio.scoops))return {context};
  const rule=name+"每"+ratio.scoops+"勺是"+ratio.grams+"克";
  const offer=match && !/^(食物|未知|未识别|其他)$/.test(name) && rule.length<=120 && !/今天|这次|这顿|别记|不.*(?:记|存|入库)|仅限|试算/.test(text) &&
    !habits.some(h=>normalized(h)===normalized(rule)) ? rule : undefined;
  const grams=intake && Math.round(intake*ratio.grams/ratio.scoops*10)/10;
  if(!grams || grams>50000)return {context,offer};
  const note=rule+"，这次 "+intake+" 勺约 "+grams+" 克。";
  return {context,offer,food:{...nextAmount(food,grams),note}};
}
