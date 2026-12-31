<p align="center">
  <img src="public/icon-192.png" width="80" alt="食迹图标">
</p>

<h1 align="center">食迹 · DayBites</h1>

<p align="center">用中文对话记餐，随时补充份量，确认后再入账。</p>

<p align="center">
  <a href="#快速开始">自己部署</a> ·
  <a href="docs/NUTRITION.md">草稿和热量查询</a> ·
  <a href="#3-配置我的模型">配置模型</a> ·
  <a href="https://daybites.rzhou.dpdns.org/?apply=1">申请使用官方版</a> ·
  <a href="android/README.md">Android</a><br>
  <a href="#一条消息如何变成账本记录">系统架构</a> ·
  <a href="#参与共创">参与共创</a> ·
  <a href="ROADMAP.md#可以从这里开始">入门任务</a> ·
  <a href="LICENSE">MIT</a>
</p>

食迹是一个可以自己部署的饮食记录助手，支持文字、照片和语音。你可以拍下餐前和餐后的盘子，补一句「米饭只吃了一半」，核对食物、份量和营养估算，再把这顿饭记进账本。网页和 Android 客户端连接同一服务时共享账号和账本。

**自己部署**　账本保存在你的服务器上。登录后就能查热量、手动记餐和编辑草稿。要使用识图和自由对话，管理员可在“我的 → 配置我的模型”填入模型名称和 API Key（调用模型服务的密钥）。

**想直接使用**　[申请使用食迹官方版](https://daybites.rzhou.dpdns.org/?apply=1)。自建首页也有这个入口。官方站与自建站各自管理账号、登录码和账本，申请时不会从自建站带走这些数据。

## 在输入框里改好这顿饭

<p align="center">
  <img src="docs/images/food-search.png" width="30%" alt="按烤制和带皮情况选择鸡腿">
  <img src="docs/images/food-portion.png" width="30%" alt="扣除骨重，单独加入实际吃下的油">
  <img src="docs/images/meal-draft.png" width="30%" alt="在输入区编辑食物、份量、日期与餐次，确认后入账">
</p>

试试「午餐带骨烤鸡腿180克、米饭150克」。点 **核对做法** 选带皮或去皮，再扣除骨头和剩下的部分。点菜名可以改整份营养，直接改克重会按比例重算。接着发消息时，食迹会带上最新草稿。改乱了点 **重置**，就能回到第一次解析的结果。

首页 **查热量 · 手动记** 提供 10,006 条中英文食物资料和 15 份家常做法示例。查询和换算在自己的服务器上完成，无需模型密钥或第三方营养接口。[查看计算方法、覆盖范围和数据来源](docs/NUTRITION.md)

<details>
<summary>查看记餐、补记、查账和食品库操作指南</summary>

![食迹操作指南](public/guides/features.png)

</details>

## 已经记错了，怎么改？

假设午餐已经记了一碗 400 克的面。连续更正两次，账本只需要改一次。

| 你说或做的事 | 食迹显示的结果 | 账本里的份量 |
| --- | --- | --- |
| 「刚才那碗面剩了 100 克」 | 预览 400 − 100 = 300 克 | 400 克 |
| 「看错了，只剩 80 克」 | 从原记录重算为 320 克，上一版预览失效 | 400 克 |
| 确认最新预览 | 核对原记录，保存修改并返回回执 | **320 克** |

用日常说法也可以更正。比如「能不能把午餐的面调到 280 克？」会尝试给出预览，「如果调到 280 克，热量差多少？」只做试算。

如果当天有两碗同名的面，先选要改的那一碗。中途可以问「今天吃了多少？」，再回复「后面那份」。已经说过的目标份量会随追问保留。若另一台设备已修改这笔记录，确认时要重新核对。[查看多轮更正示例和判断规则](docs/refactor/ROUTING.md)

<details>
<summary><strong>更多用法 · 拍照、语音、合餐分摊、跨日补记和食品库</strong></summary>

| 场景 | 操作和结果 |
| --- | --- |
| 拍照记餐 | 一次最多添加 3 张照片，发送前可以裁剪。可组合餐前、餐后照片和文字说明，核对实际吃下的份量。 |
| 语音输入 | 最长录制 60 秒，转写后可以编辑，再由用户发送。需要配置语音服务。 |
| 多人合餐 | 按账单分项估算，补充“我吃了 15% 到 20%”时复用整单估值。结果是估计值。 |
| 补记与更正 | 可以补记昨天的午餐、修改草稿或预览已入账记录的变化。同名菜品可按餐次或序号区分。 |
| 查账与目标 | 按日期查看每餐明细和六项营养，查看热量与蛋白质目标进度，追问营养来源。 |
| 食品库与习惯 | 导入包装营养表，确认常用份量换算、固定做法或饮食习惯。 |

### 食品库与个人记忆

- **本地食物库**随应用提供。查不到合适的做法时可手填。包装数据和个人固定做法优先使用。
- **个人营养库**支持上传包装营养表或粘贴文字。对话里识别到可用的营养标签或官网标准份，会单独询问是否入库。拒绝不影响本次记餐。比如一袋 120 克、共 6 块，下次输入食品名和「两块」就能按 40 克换算。
- **菜名词表**在草稿中选择仅记本餐、加入词表或加入并固定做法。固定后可按每 100 克参考值复用。
- **饮食习惯**由你确认后记住。某一餐吃法不同，可以直接在对话里说明。

</details>

## 快速开始

以下命令适用于 macOS 和 Linux。根据你想体验的功能，选择做到哪一步。

| 想体验什么 | 所需环境 | 需要 API 密钥吗？ |
| --- | --- | --- |
| ① 在终端回放一次改餐 | Python 3.12 | 不需要，示例已包含模型响应 |
| ② 登录、查热量、编辑草稿和记餐 | 再安装 Node.js 24 和 pnpm 11.25.0 | 不需要，管理员登录码由本机生成 |
| ③ 自由对话、照片识别和语音转写 | 由管理员在网页配置服务商 | 需要，调用可能产生费用 |

### 1. 离线回放一条更正

```sh
git clone https://github.com/iur33/daybites.git
cd daybites/backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
.venv/bin/python -m daybites < examples/rice.json
```

示例使用预设的模型响应，把 120 克米饭改成 100 克。输出应包含 `"action":"update"` 和 `"kcal":150.0`。普通熟米饭默认每 100 克 150 千卡，一碗按 150 克估算为 225 千卡。已有账本保留原值，手填、标签和个人食品库数据优先。此回放不发起模型请求。

### 2. 启动本地 V2 服务

**终端 A** 继续在 `backend/` 目录执行。新站首次运行第一行，创建管理员并妥善保存仅展示一次的登录码。重启或已有管理员时只运行第二行。已有旧账号请先看[升级说明](#自建站与旧版本升级)。

```sh
.venv/bin/python -m daybites.web.admin init admin
DAYBITES_PUBLIC_ORIGIN=http://127.0.0.1:3000 .venv/bin/python -m uvicorn local_v2:create_local_app --factory --host 127.0.0.1 --port 8199
```

**终端 B** 在仓库根目录执行。

```sh
pnpm install --frozen-lockfile
DAYBITES_CHAT=1 pnpm dev --webpack
```

打开 [本地首页](http://127.0.0.1:3000)，用刚才的管理员登录码登录。本地账号与在线版相互独立，账本保存在 `backend/.lab/`。点击 **查热量 · 手动记** 就能完成第一笔记录。只使用本地查询和手动记餐时，可以跳过模型配置。

<details>
<summary>登录返回 403，或想更改端口？</summary>

- 浏览器地址要与后端的 `DAYBITES_PUBLIC_ORIGIN` 完全一致。`localhost` 和 `127.0.0.1` 属于不同来源。更换域名或前端端口后，同步修改此变量并重启后端。
- Next.js 会把 `/api` 请求转发到本机的 8199 端口。更换后端端口时，给前端设置相同的 `DAYBITES_API_PORT`。

</details>

### 3. 配置我的模型

1. 以本站管理员登录，打开 **我的 → 配置我的模型**，选择 Paratera、OpenAI 或 DeepSeek。
2. 填入所选服务商的模型名称和 API Key，点击 **保存并启用**。本站所有成员共用这套配置，调用由该密钥的持有人付费。请使用支持工具调用的聊天模型，照片识别还需要视觉能力。
3. 保存只检查格式。可以发送一条需要模型回答的问题确认接入成功。模型费用以服务商账单为准。更换服务商或模型需重新输入密钥。**清除配置并关闭识别** 保留账本。

密钥只在本机地址或 HTTPS 站点提交。服务端加密保存，不向网页回传。请保护并分别备份数据库和[凭据密钥](backend/README.md#站点模型配置)。只在自己信任的站点填写密钥。未配置模型可跳过这一步。

<details>
<summary>保留环境变量部署或开启语音转写</summary>

| 后端变量 | 用途 |
| --- | --- |
| `DAYBITES_PY_LIVE` | 不设置时由网页配置。设为 `0` 强制关闭，设为 `1` 使用下面的 Paratera 环境配置。环境配置期间网页只读 |
| `DAYBITES_PY_MODEL`、`DAYBITES_PY_KEY` | 使用环境配置时填写模型标识和密钥。移除 `DAYBITES_PY_LIVE` 并重启后，将重新加载原先保存在本站的配置 |
| `DAYBITES_TENCENT_SECRET_ID`、`DAYBITES_TENCENT_SECRET_KEY` | 选择 Paratera 后可以优先使用腾讯云转写，未配置或资源耗尽时走 Paratera GLM 转写。其他模型服务商的密钥不会用于转写 |

</details>

本地入口读取 [V2 示例](backend/examples/local-v2.json)，启用查询、记餐、保存和修改。示例使用[新版对话策略](docs/refactor/ROUTING.md)，包括同名菜选择、插问和连续改口。需要对照旧接口时，将启动命令中的 `local_v2:create_local_app` 换成 `daybites.web.app:create_app`。开发服务仅供本机使用。对外部署请配置 HTTPS 和正确的 `DAYBITES_PUBLIC_ORIGIN`，保留单个 API 工作进程，并定期备份数据。

## 申请注册与名单管理

官方站和自建站的账号、登录码与账本相互独立。自建站默认关闭申请。个人使用时，完成上面的快速开始就能直接记账。

1. 在开放审批的自建站登录页选择 **申请本站账号**（隐藏官方链接时为 **申请注册**），填昵称和简短说明。请勿提交敏感信息。
2. 提交后立即保存随机生成的登录码。它只展示一次，管理员也看不到明文。审批期间可用它查询进度，批准后用同一个码登录。原邀请码继续有效。
3. 管理员登录后进入 **我的 → 注册审批与成员名单**。可修改批准昵称、通过或拒绝申请，也可按原名或当前昵称搜索成员、改显示昵称、停用或恢复账号。停用会注销服务端会话并保留账本。管理员账号不在可编辑名单中。

### 自建站与旧版本升级

管理员权限绑定到账号的固定标识，改昵称不会改变权限。每天默认可识别 20 次，首次初始化可用 `--limit` 指定 1 至 100 次，或 `--unlimited` 取消上限。

**已有站点升级**时先暂停写入，备份数据目录、配置与密钥。原管理员名为「本人」的旧站在启动新版本前执行下面两条命令，核对返回的管理员与预期相符。重复迁移会保留已有绑定。没有旧管理员时用 `set-admin` 指定已有账号的原始名称。该命令也会转交已有管理权限，旧管理员将失去权限。旧版本按名称授权，转交后不可直接降级。

```sh
.venv/bin/python -m daybites.web.admin migrate-legacy
.venv/bin/python -m daybites.web.admin status
```

后端启动时读取以下变量，修改后重启。**原本开放申请的站点升级时请显式设置** `DAYBITES_REGISTRATION_MODE=approval`。

| 后端配置 | 行为 |
| --- | --- |
| `DAYBITES_REGISTRATION_MODE=closed`（默认） | 关闭新申请，保留登录、待审申请和成员管理 |
| `DAYBITES_REGISTRATION_MODE=approval` | 有有效管理员时接受新申请。管理员缺失或停用时暂停收件 |
| `DAYBITES_OFFICIAL_URL=off` | 隐藏独立的官方申请按钮。也可以设置其他 HTTPS 地址 |

网页不能创建管理员。自建站可以独立工作。前置代理应覆盖客户端转发头，后端只信任实际代理。如果所有请求都来自同一个代理地址，访客会共用申请频率上限。详见[管理命令](backend/README.md#注册与审批)。

## 一条消息如何变成账本记录

Next.js 提供网页和同源 API 转发。FastAPI 负责组装上下文、调用模型和校验结果。模型可以提出改动，服务端负责检查用户确认的是哪一版、原记录是否仍然有效。

```mermaid
flowchart TD
    A["网页 / Android"] --> B["FastAPI · 识别账号与目标日期"]
    B --> C["组装当天对话、草稿和目标日账本"]
    C --> D["快捷处理或模型与工具 · 理解请求、核对份量"]
    D --> E{"需要写账吗？"}
    E -->|否| F["直接回答或追问缺项"]
    E -->|是| G["展示草稿或修改预览"]
    G -->|继续更正| C
    G -->|用户确认| H["复核版本与原记录"]
    H -->|已变化| G
    H -->|一致| I[("SQLite · 保存账本和回执")]
```

| 想了解的问题 | 从哪里读起 |
| --- | --- |
| 今天补记昨天的午餐，模型会看到哪天的账本？ | [上下文组装](backend/daybites/context.py) 分开处理对话日期与目标日期，每轮重新读取已入账记录。 |
| 手改后再发消息，哪份草稿会被使用？ | [草稿同步](src/app/lab/useTaskActions.ts)先保存本页修改，再把当前任务编号和版本交给下一轮。[首次快照](backend/daybites/domain/draft.py)单独保留，供重置使用。 |
| 每轮都会重发照片吗？ | [历史照片查询](backend/daybites/infrastructure/photo_lookup.py) 优先使用解析文字，需要时再检查原图的归属和有效期。 |
| 模型可以调用哪些工具？ | [路由策略](backend/daybites/agent/routing.py) 区分查询、改账预览和新增草稿。[工具循环](backend/daybites/agent/tool_loop.py) 处理调用和重试，提交由用户确认。 |
| 确认后断网，重试会重复记账吗？ | [任务内核](backend/agent_core/runtime.py) 管理提案版本与回执。同一确认请求重试时可查回已有结果。 |

[交互架构图](docs/refactor/architecture.html) 可下载后用浏览器离线打开。想跟踪一次改账的完整过程，可以从[两份米饭的例子](docs/ARCHITECTURE.md#一条消息怎样变成一笔账)读到 [V2 接口](docs/refactor/IMPLEMENTATION.md)。

## 数据与隐私

- 启用识别后，本轮图文以及必要的对话、草稿、习惯、账本和食品库信息可能发送给模型服务。语音转写会向所配置的语音服务发送音频。请先去除无关的个人信息。营养值和照片份量均为估算。
- “反馈今日对话”会提交当前页面当天已同步的全部问答、照片解析文字和当时的餐食明细，供本站维护者排查。反馈不含原图或未发送的文字。只反馈个别问题时可用“我的 → 意见反馈”。
- “我的 → 记餐样本共享”默认关闭。单独同意后，本站新建并确认的记餐可用于内部评测和训练，可能包括原图、原话、修正和最终营养标签。公开仓库不提供线上账本、反馈或共享样本。

## 参与共创

“能不能把午餐米饭调到 80 克？”和“如果调到 80 克呢？”只差几个字，前一句可能需要预览更正，后一句只想试算。你可以从这样一对说法开始，帮食迹区分不同意图。用虚构数据即可，无需官方账号或付费模型。

| 你想做什么 | 从这里开始 |
| --- | --- |
| 描述识别错误或营养估算偏差 | [提交对话与估算案例](https://github.com/iur33/daybites/issues/new?template=example.yml)，写清输入前的草稿、已记内容和期望结果 |
| 第一次贡献文档或代码 | 从[任务清单](ROADMAP.md#可以从这里开始)选一项，按[贡献指南](CONTRIBUTING.md)验证并提交 |
| 了解设计或参与算法改进 | 看[架构导读](docs/ARCHITECTURE.md)和[小模型实验计划](ROADMAP.md#小模型实验计划) |
| 反馈其他问题 | [报告故障](https://github.com/iur33/daybites/issues/new?template=bug.yml) · [提出建议](https://github.com/iur33/daybites/issues/new?template=feature.yml) · [私下报告安全问题](SECURITY.md) |

请勿公开真实照片、饮食记录、聊天导出、登录码或密钥。

## 开发与验证

[后端与离线回放](backend/README.md) · [任务协议](contracts/runtime-v1.json) · [自动检查结果](https://github.com/iur33/daybites/actions/workflows/verify.yml)

在仓库根目录执行以下命令。测试使用合成数据与模拟响应，无需生产凭据。

```sh
pnpm test
pnpm typecheck
DAYBITES_CHAT=1 pnpm exec next build --webpack
(cd backend && .venv/bin/python -m pytest -q tests)
```

针对工具权限和多轮对话，可单独运行 `(cd backend && .venv/bin/python -m pytest -q tests/test_routing.py)`。更多用例和排查步骤见[路由和接续指南](docs/refactor/ROUTING.md)。

V2 将任务、提案和回执保存在 SQLite。服务中断后可查询已有结果，运行中的模型调用不会自动从任意步骤续跑。Android 目录提供 WebView 客户端源码，构建时[指定自建站的 HTTPS 地址并自行签名](android/README.md#构建)。

## 许可证

程序代码采用 [MIT 许可证](LICENSE)。内置的食品營養成分資料集和 USDA FoodData Central 数据各有许可，详见[来源与署名声明](NOTICE.md)。第三方依赖及外部服务遵循各自的许可和使用条款。
