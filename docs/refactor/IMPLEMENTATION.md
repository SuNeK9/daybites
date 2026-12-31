# 食迹 2.0 · 从一条消息读懂实际代码

[共创者架构指南](../ARCHITECTURE.md) · [可悬停的架构图](architecture.html) · [工具权限与多轮接续](ROUTING.md)

**2026-12-29 更新**　食迹仍由 Next.js 提供页面和同源代理，FastAPI 运行一个 Python 服务，SQLite 保存账本和任务。服务内部按职责拆开，属于模块化单体。V2 通用内核与食迹规则分开导入和验证。内核不要求安装食迹，旧客户端也能继续访问现有接口。本地 V2 示例为所有账号启用新版协议，新任务由支持新版协议的客户端发起。

## 先看一次具体的改账

把 400 克面改成实际吃下的重量，有三件事需要单独处理。**目标**是先前入账的那一条记录。**证据**是原始份量和用户提供的剩余量。**授权**是用户确认眼前这一版修改。这三件事不能互相替代。

| 用户或设备的动作 | 系统怎么处理 | 账本中的份量 |
|---|---|---|
| 已确认一碗 400 克的面 | 保存聊天回执和受账号限制的记录引用 | 400 克 |
| “其实剩了 100 克” | 从上一条回执定位目标，核对当前账本，给出 300 克预览 | 400 克 |
| “不对，剩了 80 克” | 沿用同一任务和原始 400 克，生成 320 克新版本，旧提案失效 | 400 克 |
| 页面展示，用户点确认 | 服务器复查展示绑定、目标与最新账本，在一个事务内写入修改和回执 | 320 克 |
| 此时断线，设备重连 | 根据请求编号查回执。重复的同一确认直接返回已有结果 | 320 克 |

短回复要能定位已有记录。若有两条同名记录、已跨日而目标不清或另一台设备刚刚改了原值，系统会要求选择或重新核对。没有有效提案时，单说“给你权限”无法写账。文字确认只接受当前对话日、没有其他待办且符合白名单的清晰意图。删除、移餐、批量修改和可能重复的项目需要显式操作。

## 代码阅读顺序

| 位置 | 在项目里负责什么 |
|---|---|
| [用户端](../../src/app/lab/Chat.tsx) · [会话加载](../../src/app/lab/useConversation.ts) · [任务操作](../../src/app/lab/useTaskActions.ts) | 连接、激活、暂放、选择其他待办及重连。编辑中的量要先与服务端最新版本对齐 |
| [输入](../../src/app/lab/Composer.tsx) · [预览](../../src/app/lab/ProposalCard.tsx) · [协议客户端](../../src/client/task-api.ts) | 展示、上传和只查不重传。确认请求丢失时优先查询回执 |
| [HTTP 装配](../../backend/daybites/web/app.py) · [V2 路由](../../backend/daybites/web/runtime_api.py) | 复用账号认证、同源检查、客户端版本与上传限制。把表单或 JSON 转成领域输入，统一错误响应 |
| [任务服务](../../backend/daybites/application/turns.py) · [识别流程](../../backend/daybites/application/recognition.py) | 接收、绑定、执行、校验、保存。请求断开后，已受理的执行仍可结束并供客户端查询 |
| [内核](../../backend/agent_core/runtime.py) · [状态机](../../backend/agent_core/state.py) · [协议](../../contracts/runtime-v1.json) | 用主体、任务编号和版本约束每次状态变化。提供确认、回执、过期和取消。通用协议版本为 1，食迹对外的新接口版本为 2 |
| [计划与工具](../../backend/agent_core/execution.py) · [模型网关](../../backend/agent_core/gateway.py) · [检查点](../../backend/agent_core/checkpoints.py) | 检查依赖关系、权限与资源上限。执行可并行的步骤，保留结果次序。已派发而结果不明的付费步骤不自动重发 |
| [领域包](../../backend/daybites/agent/pack.py) · [多轮续接](../../backend/daybites/agent/continuity.py) · [照片证据](../../backend/daybites/agent/evidence.py) | 解释用户是在查账、改口还是继续原任务。只按允许的范围选择记录和图片 |
| [多项拆分](../../backend/daybites/agent/meal_plan.py) · [规格换算](../../backend/daybites/domain/serving.py) · [营养统计](../../backend/daybites/domain/nutrition.py) | 先辨认独立食物，再按已知事实计算。无可用依据的部分才委托模型，查账按登记总量聚合 |
| [候选提案](../../backend/daybites/application/proposals.py) · [确认规则](../../backend/daybites/domain/confirmation.py) · [写入服务](../../backend/daybites/application/ledger_commands.py) | 先试算变更并核实会影响哪些记录，再在同一事务中复核和提交。V1 和 V2 共用底层变更服务 |
| [存储](../../backend/runtime_adapters/storage.py) · [对话](../../backend/daybites/infrastructure/conversation.py) · [提交后同步](../../backend/daybites/infrastructure/outbox.py) | SQLite 存在一份权威账本。确认所需的状态和回执一起持久化，授权样本导出在事务后执行，失败时可重试 |
| [运行轨迹](../../backend/agent_core/telemetry.py) · [观测](../../evals/daybites/observe.py) · [回放](../../backend/runtime_adapters/replay.py) | 用步骤名、父子关系、状态、用量和耗时排查执行。单独用合成样例复现行为 |

## 一个任务怎样在不同请求之间延续

以下 URL 相对于当前站点。浏览器在 `GET /api/chat-day?day=YYYY-MM-DD` 携带 `X-DayBites-Runtime: 2`，从响应的 `runtime` 获得可用能力和会话绑定值。后续请求传同样的协议头和 `X-DayBites-Scope`，始终使用原登录会话。绑定值帮助发现客户端切错账号，不能替代身份验证。

| 接口 | 要带的关键信息 | 结果 |
|---|---|---|
| `POST /api/v2/turns` | 表单 `clientTurnId`、`windowDay`、`day`、`kind`、文字或新图。续接还带 `taskId` 和 `expectedVersion` | `query` 是独立只读任务。主页通过 `meal` 承载对话，路由开启后网页用 `consultHint` 提示咨询倾向，显式 `consult=1` 强制只读。`Prefer: respond-async` 可先返回 202 |
| `GET /api/v2/turns/{clientTurnId}` | 发送前分配的唯一编号 | 上传后断线，先查受理结果。相同编号不同请求会冲突 |
| `GET /api/v2/tasks?day=…` · `GET /api/v2/tasks/{id}?after=…` | 对话日期或任务编号。`after` 传已接收序号 | 找当前焦点和其他待办，或获取状态与新增事件。浏览器使用轮询 |
| `POST /api/v2/proposals` | 草稿或修改意图二选一。修订时带父任务版本 | 服务端试算并颁发提案，缺信息时返回问题 |
| `POST /api/v2/tasks/{id}/presented` | 页面实际渲染的 `proposalId`、`revision`、`expectedVersion`、`displayDigest` | 返回 `presentationId`，绑定当前会话和焦点。主动切回另一个待办时才用 `activate=true` |
| `POST /api/v2/tasks/{id}/confirm` | 上述字段、展示凭据和唯一 `requestId`，有重复风险时额外确认 | 复核通过才提交。`resource_changed` 表明快照已变，需要刷新 |
| `GET /api/v2/receipts/{requestId}` | 本次确认的请求编号 | 网络丢失成功响应时查回执，有效期内重试使用同一编号 |
| `POST /api/v2/tasks/{id}/park` · `…/cancel` | `expectedVersion` 与 `requestId` | 暂放保留待办，取消终止当前任务。两者都不撤销已经提交的账本记录 |

## 首页一键反馈

[反馈按钮](../../src/app/lab/ConversationFeedback.tsx) 取点击时已显示的当天全部对话，按页面顺序提交 `id`、`day` 和 `turnIds` 到 `POST /api/feedback`。没有对话或仍在生成回复时按钮不可用。成功后显示轮数，出现新一轮就可再次反馈。失败重试复用同一反馈编号，不改变任务、草稿和输入框。

[接口](../../backend/daybites/web/app.py) 根据登录态取得账号，[对话存储](../../backend/daybites/infrastructure/conversation.py) 限定账号、日期和有效期后按编号组装文本，保留提问、回答、照片解析和当时明细。不会追加另一台设备刚发的消息，不取原图、内部指令或其他账本内容。某轮缺失时整份暂不保存，客户端等 800 毫秒重试一次。反馈在 `feedback` 表独立保留，原聊天过期不会删除已经提交的反馈。

该请求独立于模型窗口和手工反馈的 2,000 字上限。手工入口继续处理自填文字和主动选择的附件。覆盖见 [服务端用例](../../backend/tests/test_feedback.py) 与 [手机端用例](../../tests/runtime.spec.ts)。

## 边界和运行代价

- 任务创建后最长 24 小时。对话日决定哪段聊天和照片可用，目标日决定读写哪天的账本。启用 `routing` 时，优先保留当前任务和显式引用，文字历史选择上限为 72,000 个 UTF-16 代码单元。先前的 `evidence` 策略上限为 144,000，具体阶段还有更紧的限制。这个上限与模型 token 限额分开。照片暂存有独立期限，复查不续期。
- 单进程最多 16 个执行任务，每账号最多 3 个，同时运行的模型调用最多 8 个。同一顿饭拆分后最多 4 个子项并行。每轮执行预算为 90 秒、36 次模型调用和 384,000 个估算用量单位。上限用于停止失控请求，不代表普通请求的实际用量。
- 临时任务工作区可能含对话内容和待确认业务数据。执行轨迹另存，运行汇总工具只提取允许的计数字段。分享样本仍受账号授权控制，临时照片的可见性独立检查。
- 浏览器断线可查询原结果。服务进程重启时，无法确定结果的外部调用会被标为中断。已完成回执可继续查询。当前没有分布式队列，也不应直接以多个 Python worker 同时启动。外部请求已经发出时，取消不会撤回实际费用。
- 按新任务分配策略，不强制升级已在进行的任务。禁写和禁止复查会实时重新检查。老客户端、语音、食品标签导入和其他独立接口沿用兼容入口。
