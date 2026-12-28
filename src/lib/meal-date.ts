import { daySchema, offsetDay, meals, type Meal } from "./journal";

const marker = /早餐|早饭|早上|早晨|今早|昨早|午餐(?!肉)|午饭|中午|晚餐|晚饭|晚上|今晚|昨晚|加餐|夜宵|宵夜|下午茶|练后|训练后|健完身(?:之后|后)?|健身后|吃完饭又|饭后又|饭后加餐/g;
export function mentionsMeals(text: string) {
  return (text.match(marker)?.length ?? 0) > 1;
}

export function localDay(now = new Date()) {
  return [now.getFullYear(), String(now.getMonth()+1).padStart(2,"0"), String(now.getDate()).padStart(2,"0")].join("-");
}

const relative: Record<string, number> = { 今天:0, 昨天:-1, 前天:-2, 大前天:-3, 明天:1, 后天:2 };
const digits = (n: string) => n.padStart(2,"0");

export function mealDate(raw: string, today = localDay()) {
  let day: string | undefined;
  const normalized = raw.normalize("NFKC").replace(/(昨|今|明)(晚|早|夜)/g, "$1天$2")
    .replace(/天晚(?!上|餐|饭)/g,"天晚上").replace(/天早(?!上|餐|饭)/g,"天早上")
    .replace(/天夜(?!宵)/g,"天晚上");
  // A reference meal is a source for copying, not the date of the new entry.
  const dates = /(?<!跟|照|像)(?:大前天|前天|昨天(?!同款)|今天|明天|后天|(?:上周|这周|本周|周|星期)[一二三四五六日天]|\d{4}[-/]\d{1,2}[-/]\d{1,2}|(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]?|(?<![\d.])\d{1,2}\/\d{1,2}(?!\d)|\d{1,2}[号日])/g;
  const text = normalized.replace(dates, (token, pos) => {
    if (normalized[pos-1]==="和" && (!day || /一样|同款/.test(normalized.slice(pos+token.length)))) return token;
    if (/^\d+\/\d+$/.test(token)) {
      const before = normalized.slice(0,pos);
      const after = normalized.slice(pos+token.length);
      // Slash notation also represents a unit price or a share of a meal.
      if (/^\s*(?:碗|杯|包|份|块|斤|个|根|袋|瓶|盒|片|克|千克|公斤|毫升|两|g\b|kg\b|ml\b)/i.test(after)
        || /(?:总量|整单|整餐|总共|占|吃了|喝了|分到|分摊)(?:的|约|大约)?\s*$/.test(before)
        || /\d+\/\d+\s*[~〜至到-]\s*$/.test(before) && /总量|整单|吃了|喝了|比例|分摊/.test(before)
        || /^\s*[~〜至到-]\s*\d+\/\d+/.test(after) && /总量|整单|吃了|喝了|比例|分摊/.test(before)) return token;
    }
    let target: string;
    if (token in relative) target = offsetDay(today,relative[token]);
    else if (/周|星期/.test(token)) {
      const weekday = (new Date(today).getUTCDay()+6)%7;
      const delta = "一二三四五六日".indexOf(token.slice(-1).replace("天","日")) - weekday;
      target = offsetDay(today,delta-(token.startsWith("上周") || (delta>0 && /^(周|星期)/.test(token)) ? 7 : 0));
    } else {
      const parts = token.match(/\d+/g)!;
      const d = digits(parts.at(-1)!);
      const m = digits(parts.at(-2) ?? today.slice(5,7));
      const year = parts.length===3 ? parts[0] : today.slice(0,4);
      target = year+"-"+m+"-"+d;
      if (parts.length===1 && target>today) target=offsetDay(today.slice(0,7)+"-01",-1).slice(0,7)+"-"+d;
      if (parts.length===2 && target>today && today.slice(5,7)==="01" && m==="12")
        target=(Number(year)-1)+"-"+m+"-"+d;
    }
    if (!daySchema.safeParse(target).success || target>today) throw Error("请填写有效的日期，只能记今天或更早的餐。");
    if (day && day!==target) throw Error("请按日期分开发送，每次记一天。");
    day=target;
    return "";
  }).replace(/^(?:帮我|补记|补录|记一下|我|的|[ ,:])+/,"").trim();
  return { day, text };
}

export type MealSection = { meal: Meal; text: string; skipped: boolean; photo: boolean };

export function mealSections(text: string): MealSection[] {
  const markers = [...text.matchAll(marker)];
  return markers.flatMap((match,i) => {
    const start = match.index!;
    const before = text.slice(0,start);
    const part = text.slice(start + match[0].length,markers[i+1]?.index).replace(/^[\s，,:：。]+|[\s，,:：。]+$/g,"");
    const skipped = /(?:没吃|没喝|跳过|不吃)了?$/.test(before) ||
      /^(?:我|都|也)?(?:没吃|没喝|不吃|没有吃|没用餐|跳过|没吃饭|没吃东西|空腹|无)(?:了|的)?$/.test(part);
    if (!part && !skipped) return [];
    const meal: Meal = /早/.test(match[0]) ? "breakfast" : /午/.test(match[0]) && match[0] !== "下午茶" ? "lunch" :
      /晚/.test(match[0]) ? "dinner" : "snack";
    return [{meal, skipped, text:skipped ? "没吃" : part, photo:/图|照片|拍的/.test(part)}];
  });
}

export function mealBreakdown(sections: MealSection[], foods: {name:string;mealHint?:Meal}[]) {
  return meals.map(({id,label}) => {
    const parts = sections.filter(s=>s.meal===id);
    const names = foods.filter(f=>f.mealHint===id).map(f=>f.name);
    const source = parts.some(s=>s.photo) ? "图片 · " : "";
    const original = parts.filter(s=>!s.skipped && !s.photo).map(s=>s.text).join("，");
    const line = names.length ? (original && !source ? original : source + names.join("、")) : parts.some(s=>s.skipped) ? "没吃" : "未提及";
    return (id==="snack" ? "加餐/夜宵" : label) + "：" + line;
  }).join("\n");
}

// A food named in just one clause belongs there. Repeated staples must
// retain the separate portions identified by the model.
export function anchorMeals(sections: MealSection[], items: {name:string;meal?:Meal|null}[]) {
  for (const item of items) {
    const name = item.name.replace(/[（(].*?[)）]/g,"").replace(/^(?:熟|白)(?=米饭)/,"").trim();
    if (name.length < 2 || items.some(other=>other!==item && other.name.includes(name))) continue;
    const hits = sections.filter(s=>!s.skipped && s.text.includes(name));
    if (hits.length===1) item.meal = hits[0].meal;
  }
}

// A blank draft date requires an explicit choice. Preserve it across edits,
// even when the clock passes 02:00 while a draft is open.
export function draftDate(today:string, hour:number, explicit?:string, previous?:string) {
  return explicit ?? previous ?? (hour < 2 ? "" : today);
}

// Restrict local date edits to standalone answers, never a new food or query.
export function dateAnswer(raw:string) {
  const text = raw.normalize("NFKC").replace(/[\s,。!]/g,"");
  return /^(?:我说|其实|刚才|刚刚|上一次|上一笔|上次|上一餐|上顿|刚记的|刚才记的|这顿|这餐|这一餐|这一顿|这个|这笔|这次|这|那顿|那餐|那个|它|是|算作|算|记到|记在|记入|改成|改到|改为|移到|挪到|的|早餐|午餐|晚餐|早饭|午饭|晚饭|加餐|夜宵|宵夜)*(?:今天|昨天|前天|昨晚|今晚|昨夜|今早|昨早|\d{4}-\d{1,2}-\d{1,2}|(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]?|\d{1,2}[日号])(?:的|早上|中午|晚上|凌晨|早餐|午餐|晚餐|早饭|午饭|晚饭|加餐|夜宵|宵夜|吃|喝|用的|了|吧)*$/.test(text);
}
