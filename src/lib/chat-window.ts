import { nextAmount, type Food } from "./journal";

export type Turn = { id?:string; photoCount?:number; photoText?:string; day: string; ask: string; answer: string; snapshot?: string };
// Older turns include the provider name in the stored reply.
export function replyText(answer: string) {
  return answer.replace(/^((?:\d{4}-\d{2}-\d{2} · |拟修改 · )?)(?:DeepSeek|DayBites)\s*·\s*/i, "$1");
}
export const contextLimit = 144000;

export function mergeTurns(saved: Turn[], recent: Turn[], day:string) {
  const seen=new Set<string>();
  return [...saved,...recent].filter(t=>{
    if(t.day!==day || (t.id && seen.has(t.id))) return false;
    if(t.id) seen.add(t.id);
    return true;
  });
}

export function snapshot(items: Food[]) {
  return items.map(f => {
    const { kcal, protein, carbs, fat, sodiumMg, fiberG } = f.nutrition;
    return [f.name, f.amount == null ? "" : f.amount + f.unit, kcal, protein, carbs, fat, sodiumMg, fiberG, f.mealHint??"", f.note].join("/");
  }).join("；");
}

// Keep complete exchanges, including local matches and confirmations. Never replay old files.
export function windowContext(turns: Turn[], day: string) {
  const lines: string[] = [];
  let size = 0;
  for (let i = turns.length - 1; i >= 0; i--) {
    const t = turns[i];
    if (t.day !== day) continue;
    const line = JSON.stringify({ 用户: t.ask, 回复: t.answer, 照片解析: t.photoText, 当时明细: t.snapshot });
    size += line.length + 1;
    if (size > contextLimit) break;
    lines.push(line);
  }
  return lines.reverse().join("\n");
}

// Only edit an unambiguous target. More complex corrections go to the model.
export function editDraft(raw: string, foods: Food[]) {
  if (!foods.length) return;
  const text = raw.normalize("NFKC").replace(/\s+/g, "").replace(/[。!]+$/, "").replace(/^(?:帮我|请)?把?/, "");
  if (/^(?:清空草稿|放弃草稿|取消草稿|不要这顿了|这顿不记了|全部删掉|都没吃|全删了)$/.test(text)) return [];
  const remove = /^(?:去掉|删掉|删除|移除|没吃|不要)(.+)$/.exec(text) ?? /^(.+?)(?:没吃|不要了|删掉|去掉|不记了)$/.exec(text);
  const grams = /^(.+?)?(?:改为|改成|改到|调整到|只吃了|实际吃了|是)(\d+(?:\.\d+)?)(?:克|g)$/i.exec(text);
  if (!remove && !grams) return;
  const name = (remove ?? grams)![1];
  const hits = foods.filter(f => !name || f.name === name);
  if (hits.length !== 1) return;
  if (remove) return foods.filter(f => f !== hits[0]);
  const amount = Number(grams![2]);
  if (hits[0].unit === "g" && amount >= 0.001 && amount <= 50000)
    return foods.map(f => f === hits[0] ? nextAmount(f, amount) : f);
}

// Only resume an unresolved photo estimate across consecutive clarifications.
export function photoRetry(turns: Turn[], day: string, raw: string) {
  const clarification = /第[一二三123]张|图[一二三123]|餐前|餐后|吃完后|按图|看图|按照片|你.{0,4}(估|判断)|再估|重新估|自己估|目测/;
  for (let i = turns.length - 1; i >= Math.max(0, turns.length - 4); i--) {
    const turn = turns[i];
    const follow = turns[i + 1]?.ask ?? raw;
    if (turn.day !== day || turn.snapshot || !clarification.test(follow) ||
        /另记|新的一餐|下一顿|不要估|不用估|别估|取消|放弃|不记了/.test(follow)) return;
    if (!turn.photoCount) continue;
    if (!turn.id || !/份量证据不一致|没能核对餐前|实际吃下|餐前.*餐后|餐后.*剩/.test(turn.answer)) return;
    const caption = turn.ask.replace(/^\d+ 张照片(?: · )?/, "");
    const text = [caption, ...turns.slice(i + 1).map(t => t.ask), raw].filter(Boolean).join("\n");
    return { id: turn.id, caption, text: text.length <= 2400 ? text : [caption, raw].join("\n") };
  }
}

// A new meal or an ambiguous reference needs an explicit photo selection.
export function reviewPhoto(turns: Turn[], day: string, raw: string) {
  if (!/再看[看下]|重新看|再仔细看|复查原图|核对原图|看[一下看]*[原照图]|回看照片|按图再估/.test(raw) ||
      /别看|不要看|不用看|不看|不需要看|不要再看|不用再看|不必|不查|不复查/.test(raw)) return;
  const groups = turns.filter(t => t.day === day && t.id && t.photoCount);
  const meal = raw.match(/早餐|午餐|晚餐|加餐/)?.[0];
  const matches = groups.filter(t => {
    const index = turns.indexOf(t);
    const receipt = turns.slice(index + 1, index + 6).find(u => u.photoCount || u.answer.startsWith("已记入 "));
    const info = [t.ask, t.snapshot, receipt?.photoCount ? "" : receipt?.answer].join(" ");
    return (!meal || info.includes(meal)) &&
      (t.snapshot?.split("；").some(line => line.split("/")[0].length >= 2 && raw.includes(line.split("/")[0])) || !!meal);
  });
  if (matches.length === 1) return matches[0].id;
  if (meal || matches.length > 1 || /之前|上次|前一|第一组|上一组/.test(raw)) return;
  const latest = groups.at(-1);
  if (latest && turns.slice(-6).includes(latest) && !turns.slice(turns.indexOf(latest)+1)
      .some(t => t.snapshot && !t.answer.startsWith("已记入 "))) return latest.id;
}

export function feedbackDraft(raw:string) {
  if (/不想反馈|不要反馈|不用反馈|不反馈/.test(raw)) return;
  const request = /(?:^|[，,。!！\s])(?:我想要?|我要|帮我|我来|我想提个)?(?:提个|提交|打开)?(?:意见)?反馈[。！!\s]*$/;
  if (request.test(raw)) return raw.replace(request, "").trim();
  const prefix = /^(?:我要|我想|提交)?(?:意见)?反馈[：:]\s*/;
  if (prefix.test(raw)) return raw.replace(prefix, "").trim();
}

export function missingPhotoFood(turn?:Turn) {
  return !!turn?.photoCount && /补齐图中食物|未计入|没计入|未算入|还没记入|没有计入/.test(turn.answer)
    && !/只记|只算|不记|不要|不用|没吃|不吃|订单|只看/.test(turn.ask);
}
