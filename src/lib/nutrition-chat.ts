// Only force read-only mode for questions. Other ambiguous requests are
// classified by the assistant so explicit meal edits still work.
export function isNutritionQuestion(raw: string) {
  const text = raw.trim();
  // A polite instruction can still request an editable preview.
  if (/^(?:能不能|可不可以|可以|能否)(?:帮我|请你|麻烦你)?(?:把|将|帮我改)/.test(text) &&
      /换成|替换|改成|改为|移到|移至|删掉|删除/.test(text) &&
      !/如果|假设|要是|怎么样|差多少|多少热量|合适|建议|会不会/.test(text)) return false;
  if (/^(?:如果|假如|假设|要是|要不要|建议|能不能|可不可以|可以把|考虑|打算)/.test(text)) return true;
  if (/[，,。：: ](?:如果|假如|假设|要是)/.test(text) && !/实际吃了|帮我记/.test(text)) return true;
  if (/没吃|没喝|只吃了|只喝了|实际吃了|实际喝了|删掉|删除|移除|清空草稿|放弃草稿/.test(text) && !/如果|假如|假设|要是|是不是/.test(text)) return false;
  if (/帮我记|记一[笔下]|记入|补记|录入|更新草稿/.test(text)) return false;
  if (/(?:你自己|直接|按图|按照片)估(?:算)?(?:一下)?[吧啊呀呢啦？?！!。]*$/.test(text) && !/不要估|别估|不用估|不用你|不要你|不想|能不能|可以吗|能否/.test(text)) return false;
  return /饮食总结|总结今天|总结这周|周报|五种营养素|营养成分有|营养素含量|怎么吃|怎么选|如何吃|怎么安排|吃什么|吃点啥|吃啥|怎么搭配|如何搭配|搭配建议|够不够|合不合理|能不能吃|可不可以吃|怎么补|如何补|还能吃|吃多了吗|均衡吗|合理吗|够吗|够了[吗没]|达标[了没吗]|还差|还缺|缺什么|有何建议|建议吃|推荐|建议|评价|点评|分析一下|营养分析|食谱|饮食建议|减脂建议|增肌建议|适合我|多少热量|多少卡路里|多少蛋白质|蛋白质.{0,6}(?:多少|够|超|不足)|[?？]$/.test(text)
    && !/(?:改成|改为|减到|加到|减半|去掉|加上|换成|再加|高估|低估|偏高估|偏低估)/.test(text);
}

export function needsDaySummary(text: string) {
  return isNutritionQuestion(text) && !/明天|后天|明早|明晚|下周/.test(text) &&
    /今天|今日|五种营养素|营养素含量|昨[天晚]|前天|这一天|已吃|吃了|还差|还缺|还能吃|达标|够不够|够吗|我的目标|这[顿餐]|刚才|下一餐|晚[饭餐]|午[饭餐]/.test(text);
}

// Only the ledger write can confirm a meal. Analysis returns a draft.
export function draftReply(reply: string) {
  return /(?:已|成功).{0,16}(?:记入|记录|记下|入账|记上|保存|入库|登记)|(?:记录|保存|入账|入库)成功/.test(reply)
    ? "草稿已更新，确认后才会记入账本。" : reply;
}
