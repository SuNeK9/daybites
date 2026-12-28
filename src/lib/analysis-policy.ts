import type { AnalysisRequest } from "./contracts";

// Restrictions may outlive the three exchanges retained on the phone.
// Re-evaluate the user's words on the server, independently of model output.
export function analysisPolicy({ text, conversation = [], queryOnly, noWeb }: Pick<AnalysisRequest,
  "text" | "conversation" | "queryOnly" | "noWeb">) {
  const combined = [...conversation.map(turn => turn.input), text].join("\n");
  const disabled = noWeb || /(?:不要|不用|禁止|别|不许|不)(?:再)?(?:联网|上网|搜网页|在线查)/.test(combined);
  const readOnly = /只查|只(?:是)?(?:问|对比|比较)|(?:不要|不用|别|不)(?:入账|记录|记(?!得))/;
  const save = /(?:帮我|给我|现在|就|确认)(?:记|入账)|记下来|记入|记到|存入|只(?:存|保存|记住|更新)(?:食品库|营养表|标签)/;
  const confirmed = save.test(text) && !readOnly.test(text);
  const remember = /只(?:存入|存|保存|记住|更新)(?:食品库|营养表|标签)/.test(text);
  const question = /^(?:请问|查一下|查查|查询)|(?:多少(?:热量|大卡|千卡)|热量多少|[？?])$/.test(text.trim())
    && !/(?:吃了|喝了|记下|记入|记到|入账|记录|试算)/.test(text);
  const justAsk = !confirmed && Boolean(queryOnly || /只查/.test(text) || !remember && (readOnly.test(combined) || question));
  return { combined, disabled, justAsk, confirmed };
}
