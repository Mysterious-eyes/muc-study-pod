# 民大智学舱 · MUC Study Pod

面向中央民族大学学生的学习平台（**非官方学生项目**，信息以学校各部门官网为准）。

| 模块 | 做什么 |
| --- | --- |
| **学号登录** | 用学号 + 统一身份认证密码登录（也保留本地账号）。密码按学校登录页的方式 SM2 加密后直接交给统一认证，平台不保存密码，只加密保存学校返回的登录状态；需要验证码时把图片交给本人输入 |
| **校园通知** | 汇总信息门户登录后的通知栏（教学、学工、办公、科研通知，公示公告，就业信息）和教务处、研究生院、就业网、国际合作处、信息化处、学校主站的公开通知；用可解释的规则判断“值不值得学生看”，过滤采购、招聘、职称、项目申报等教职工公告；按身份/年级/校区/学院个性化排序；识别截止日期并导出日历（.ics） |
| **生活舱**（网费 · 电费 · 校园卡） | 校园网余额、状态、本期流量（默认免费 70 GB 用圆环、已购流量包分开显示）；丰台宿舍剩余电量（缴费平台自动查询，读数记入历史，估算日均用电和还能用几天，低于提醒线时推送；其他校区可手动记读数）；校园卡余额、本月消费/入账和流水。页面打开时刷新过期数据，之后每 15 分钟一次；没绑定校园账号也能看示例效果 |
| **天气穿衣** | 按校区取实时天气、未来三天预报和空气质量（按国标 HJ 633 折算 AQI），给出穿衣和出行建议，首页展示 |
| **论文研读** | 嵌入舍友开发的 [知阅 PaperNest](https://github.com/2513177689/papernest)：每日论文、搜论文、经典必读、PDF 精读、划词翻译、笔记、专题导图；AI 功能默认共用平台统一配置的大模型，同学不用各自填密钥；也可以在论文模块的“模型与设置”里单独配自己的接口，清除密钥后回到平台模型 |
| **日程中心** | 研究生课表（从研究生教育管理系统同步，精确到日期和节次）、自己的待办、作业、考试、读论文计划，以及你在通知上点“加入日程”选中的截止 / 活动时间（不再自动塞进所有通知），放进同一个月历；整体导出 .ics，前一天提醒 |
| **问答知识库** | 学生相关的通知正文自动入库（信息门户的通知也收录，但只有绑定校园账号的同学检索得到），管理员可上传学生手册、管理办法（txt/md/pdf/docx）；按中文二元组做 BM25 检索，回答“条件、流程、材料、时间”类问题时引用原文并注明出处 |
| **订阅推送** | 学生选关心的分类、关键词、最低相关度；新通知到达时汇总成一条站内提醒（铃铛），可选邮件（部署者配 SMTP）和企业微信群机器人 |
| **微信小程序** | `miniprogram/`：照着网页版做的手机版——首页、通知、论文、生活舱、智能体五个标签，日程和“我的”从首页进入，AI 功能全部保留；调用同一个后端，用会话令牌登录，大模型密钥只在服务器上。课堂演示用体验版，步骤见 [miniprogram/README.md](miniprogram/README.md) |
| **管理后台** | 只有管理员看得到（侧栏金色虚线的“管理后台”，或“我的”页顶部入口）：填写或更改整个平台的大模型接口（保存后立即生效，密钥加密存库，优先于 `.env`）；论文模块数据存储（每位同学的论文、笔记、PDF 数量和占用，导出单人数据、清空单人数据、在服务器上备份全部）；问答知识库文档管理 |
| **校园智能体** | 调用以上所有模块的“工具”：查通知、问政策（引用原文）、记待办（“提醒我下周三下午 3 点交作业”）、看日程和课表（“明天有什么课”）、问天气穿衣、查网费电费和校园卡、找自己的论文和笔记；每日简报。配置大模型时走函数调用，没配置时走离线规则路由，答案都来自真实数据 |

## 本地一键启动（课程验收用）

只需要 Python 3.10 或更高版本。压缩包里已经带了构建好的网页（`web/dist`），不用装 Node.js；从 Git 克隆的要先按下一节构建前端。

| 系统 | 做法 |
| --- | --- |
| Windows | 双击 `start-windows.bat` |
| macOS / Linux | `bash start-mac-linux.sh` |

脚本会新建 `.venv`、安装依赖、初始化本地账号和示例数据，然后启动服务并打开 `http://127.0.0.1:8780`。登录页选“本地账号”：

| 账号 | 密码 | 身份 |
| --- | --- | --- |
| `teacher` | `Teacher2026` | 管理员，可进“管理后台” |
| `student` | `Student2026` | 普通同学 |

这两个账号只用于本机演示，不要用在公网服务器上。小程序端用同样的账号，导入步骤见 [miniprogram/README.md](miniprogram/README.md)；手机真机预览时用 `python start.py --lan` 启动。

一键验证（临时目录里起全新服务，跑通端到端流程并实测质量属性，不联网、不碰 `data/`）：

```bash
.venv/bin/python scripts/verify.py          # Windows: .venv\Scripts\python scripts\verify.py
```

## 从源码开始

需要 Python 3.10+、Node.js 20+。

```bash
git clone --recurse-submodules https://github.com/Mysterious-eyes/muc-study-pod.git
cd muc-study-pod                                   # papernest/ 是子模块：舍友仓库的 embeddable-redesign 分支
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows: .venv\Scripts\pip
npm install && npm run build                       # 构建前端到 web/dist
.venv/bin/python -m server.main                    # http://127.0.0.1:8780
```

第一个注册的账号自动成为管理员，可以进“管理后台”。启动后会立刻抓一轮通知（约 1–2 分钟），之后每 2 小时一次。

**部署到服务器**：一条命令 `bash scripts/deploy.sh root@服务器IP`，装好 systemd 服务和 Nginx，数据在服务器的 `/var/lib/studypod`。步骤、小程序怎么连、以后怎么加 HTTPS 见 [docs/deploy.md](docs/deploy.md)。

### 别人部署这份代码

`.env` 不在仓库里，所以别人克隆后用的是自己的配置：大模型接口填他自己的 Key（不填就走规则模式，平台照样能用）；`data/` 里的数据库、加密密钥也都是新生成的。如果别人是用你部署的网站或小程序，那调用的是你服务器上的 Key，Key 不会发到浏览器或手机上。

### 接入大模型（可选）

最简单的办法：用管理员账号登录，在“管理后台 → 平台大模型接口”里填接口地址、模型名和 API Key，点“保存并生效”，不用重启。后台保存的配置优先于 `.env`；点“恢复 .env 配置”回到 `.env`。

也可以写在配置文件里：把 `.env.example` 复制为同目录的 `.env`，去掉下面三行开头的 `#` 并填上你的接口，然后重启平台：

```ini
STUDYPOD_LLM_BASE_URL=https://api.deepseek.com
STUDYPOD_LLM_API_KEY=sk-你的密钥
STUDYPOD_LLM_MODEL=deepseek-chat
```

任何 OpenAI 兼容接口（`/chat/completions`，支持函数调用）都可以，如通义千问 `https://dashscope.aliyuncs.com/compatible-mode/v1` + `qwen-plus`、Kimi `https://api.moonshot.cn/v1` + `moonshot-v1-8k`、智谱 `https://open.bigmodel.cn/api/paas/v4` + `glm-4-flash`。也可以不用 `.env`，直接设成环境变量（环境变量优先）。配好后“我的 → 平台状态”会显示“已接入”。同一个模型全平台共用：校园智能体改用函数调用回答，通知抓取后自动做大模型复核，通知详情里可以生成 AI 要点，论文研读（PaperNest）的翻译、概览、全文解读和导图也用它；`.env` 已在 `.gitignore` 里，密钥不会被提交。

> 本机开发记录：项目放在挂载盘 `/d` 上时该盘不能执行二进制、不支持符号链接，所以 venv 放在 `~/.venvs/muc-study-pod`，前端用 `scripts/build-web.sh` 在 `~/.cache/muc-study-pod-build` 里构建后拷回。本地测试账号见 `.env.example` 末尾注释。

### 配置（环境变量，或写进项目根目录的 `.env`）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `STUDYPOD_DATA` | `./data` | 数据目录（SQLite、PaperNest 的 PDF 与个人库） |
| `STUDYPOD_PORT` / `STUDYPOD_HOST` | `8780` / `127.0.0.1` | 监听地址 |
| `STUDYPOD_PUBLIC_ORIGIN` | 空 | 部署到域名时填 `https://你的域名`（开启 Secure Cookie、放行该 Origin） |
| `STUDYPOD_MODULES` | `notices,schedule,utilities,weather,papers,agent,knowledge,alerts` | 启用哪些模块，去掉某项即可裁剪 |
| `STUDYPOD_SECRET_KEY` | 自动生成 | 加密保存学校登录状态的 Fernet 密钥；不设则在数据目录生成 `secret.key`（权限 600）。多机部署时设成同一个值 |
| `STUDYPOD_PERIOD_TIMES` | 空 | 节次对应的上课时间，如 `1=08:00,2=08:50,3=10:00`；不设则课表只显示“第几节” |
| `STUDYPOD_SMTP_HOST` / `_PORT` / `_USER` / `_PASSWORD` / `_SENDER` | 空 | 订阅推送的邮件渠道（不配则只有站内提醒和企业微信） |
| `STUDYPOD_CRAWL_MINUTES` | `120` | 抓取间隔；`0` 表示只在手动刷新时抓 |
| `STUDYPOD_LLM_BASE_URL` / `_API_KEY` / `_MODEL` | 空 | 任意 OpenAI 兼容接口，如 DeepSeek `https://api.deepseek.com` + `deepseek-chat`，通义千问 `https://dashscope.aliyuncs.com/compatible-mode/v1` + `qwen-plus` |
| `STUDYPOD_PAPERNEST_FEATURES` | 见 `.env.example` | 论文模块开启的功能；默认关掉 Zotero、备份恢复、科研小组 |

## 架构

一个系统里用了三种体系结构风格：

| 风格 | 体现在哪 |
| --- | --- |
| **微内核（插件）** | 内核只管身份、校园统一认证会话、配置、事件总线、模型网关和模块装配；通知、日程、生活舱、天气、论文、智能体、知识库、推送都是插件，`STUDYPOD_MODULES` 增删即可 |
| **管道-过滤器** | 通知抓取：列表页 → 解析 → 去重 → 详情页 → 规则打分 → 截止日期抽取 → 入库 → 发布事件 →（可选）大模型复核，每一步可单独替换、可拆下 |
| **事件驱动（发布-订阅）** | 通知模块只发布 `notices.new`，订阅推送和问答知识库各自订阅；同学用学号登录时内核发布 `campus.linked`，通知（读门户）、日程（同步课表）、生活舱（查网费、电量、校园卡）各自响应；生活舱发 `notify`（电量低、网费欠费、校园卡余额不足），由订阅推送投递。模块之间互不 import |

另外两处值得讲：通知的“学生相关度”是**可解释的规则引擎**（每条通知的加减分明细之和等于最终分，有测试保证）；智能体是**工具调用**模式，模块把能力注册成工具，智能体只通过内核的工具表跨模块办事。

```text
web/  React 外壳：首页（天气）· 通知 · 日程 · 生活舱 · 论文研读 · 智能体 · 我的（校园账号、铃铛提醒）
      └─ 论文研读 → @papernest/embed（直接复用 PaperNest 前端源码）

server/kernel/   auth · campus(统一认证会话) · config · db · bus(事件总线) · llm(模型网关) · module(插件契约 SPI)
server/modules/
  notices/    sources(配置) → crawler(管道) → extract → classify(规则引擎) → store ──发布──▶ notices.new
              portal(信息门户通知栏，借已绑定同学的会话读取，仅绑定者可见)
  utilities/  network(校园网) · power(宿舍电量) · ecard(校园卡) · demo(示例数据)；读数历史 + 预估 ──发布──▶ notify
  weather/    Open-Meteo 天气 + 空气质量 → 国标 AQI → 穿衣建议
  alerts/     订阅 notices.new、notify → 按分类/关键词/相关度匹配 → 站内 / 邮件 / 企业微信
  knowledge/  订阅 notices.new + 上传文档 → 切块 → BM25 检索 → 引用原文
  schedule/   研究生课表(timetable) + 自己的待办 + 通知截止日期（经内核调用 notices 的工具）→ 月历 / .ics
  papers/     适配器：平台身份交给 PaperNest，挂载其路由，论文库包装成智能体工具
  agent/      工具调用循环（有模型）/ 离线规则路由（无模型）/ 每日简报

papernest/  舍友的独立仓库，可单独运行
  backend/core.py   论文接口（APIRouter）     backend/embed.py  嵌入适配（身份 / 隔离 / 功能开关）
  frontend/src/embed.tsx  <PaperNestModule/>
```

- **模块契约**（`server/kernel/module.py`）：`router`（挂到 `/api/<id>`）、`tools`（给智能体的函数）、`brief`（每日简报片段）、`startup/shutdown`。新增功能 = 新增一个模块包，不改内核。
- **界面样式**：网页版和小程序共用一份设计变量 `design/tokens.json`（颜色、圆角、阴影、字体），运行 `node scripts/sync-tokens.mjs` 生成 `web/src/tokens.css` 和 `miniprogram/styles/tokens.wxss`；组件样式在 `web/src/styles.css` 和小程序各页面的 `.wxss`，只引用 `--sp-*` 变量。改界面前先看 [界面交接文档](docs/ui-handover.md)，网页版和小程序要一起改。
- **模块间不互相 import**：智能体和日程只通过内核的工具表调用其他模块；推送和知识库只通过事件总线收到新通知。事件主题列在 `server/kernel/bus.py`。
- **通知流水线**：列表页 → 通用解析（博达 CMS 的 `line_uN_M` 条目 + 就业网 `<li>`）→ 去重 → 详情页（只取正文容器，跳到公众号的不取）→ 分类打分 → 截止日期抽取 → 入库。同一主机串行且间隔 1.5 秒。

### 通知怎么判断“与学生有关”

1. 基础分 50 + 来源先验（教务处 +18，学校主站 −12……）
2. 标题/正文里的学生信号（选课、奖学金、竞赛、实习、讲座/讲堂/讲坛……）加分，教职工信号（比选、采购、职称、经费、课酬、教学管理……）减分，标题权重 ×2
3. 称呼语：正文开头“全体教职工：”“各单位、各部门：”强烈减分，“各位同学：”强烈加分
4. 个人画像：本科生看研究生院通知减分、研究生看本科生事务减分；“2027届/2023级”与本人匹配加分；其他校区减分；兴趣词出现在标题里加分；发布超过 4 个月降权
5. **大模型复核**（可选，`server/modules/notices/review.py`）：规则分落在 30–75 之间、规则拿不准的通知，每轮抓取后按 8 条一批交给大模型，返回“对在校学生的价值” 0–100、面向对象和一句理由。查询时作为单独一条明细：`修正 = (模型分 − 规则分) × 0.6`，限制在 ±25 分；模型判断“面向教职工”的会被过滤，判断“面向学生”的可以纠正规则的误判。规则决定大局，模型只在拿不准的地方纠偏，课堂上可以先讲规则、再看模型改了多少、为什么改。没配大模型时跳过这一步；管理员可用 `POST /api/notices/review` 手动触发
6. 相关度 ≥ 55 且不是教职工通知 → “为你筛选”。每条都能看到加减分明细（含模型那一行），用户可以标“有用 / 与我无关”纠正

新增一个部门网站：在 `server/modules/notices/sources.py` 加一行配置即可，多数部门网站用同一套 CMS，无需写解析代码。

### 学号登录与学校系统

统一身份认证在 `ca.muc.edu.cn`（正方 CAS），信息门户、校园网自助服务、研究生教育管理系统、校园卡、宿舍电费缴费平台都通过它单点登录。内核的 `server/kernel/campus.py` 负责：

1. 打开统一认证登录页，取 `flowId` 和页面公布的 SM2 公钥；按学校前端同样的格式（C1C3C2、base64）加密密码后提交。随机数用 `secrets`，测试里用学校前端的同款 JS 库验证过能解密。
2. 学校要求图形验证码时，把图片原样交给同学本人输入（平台不识别验证码）；要求滑块或短信二次验证时提示同学先在学校网页登录。同一学号 10 分钟最多尝试 5 次，避免把账号试到锁定。
3. 登录成功后只保存学校返回的 Cookie（Fernet 加密），密码不落盘；访问学校系统时只跟随 `*.muc.edu.cn` 的跳转（电费缴费平台 `*.mp.sinojy.cn` 单独放行），不读系统代理，连接偶发超时自动重试一次。会话过期后标记“已过期”，等同学自己再登录，不会自动重登。
4. 各模块用 `campus.Session(user_id)` 单点登录各自的系统：

| 系统 | 入口 | 读什么 |
| --- | --- | --- |
| 信息门户 `my.muc.edu.cn` | `/user/simpleSSOLogin` | 通知栏列表接口直接带正文、发布单位；只给绑定过校园账号的同学看，不进共享知识库 |
| 校园网自助 `move.muc.edu.cn` | `/srun/wap/srun/index` | 先按前端方式取 JSON，取不到再解析账户页；余额、状态、本期流量、免费额度、流量包；证件号、手机号等字段丢弃 |
| 研究生系统 `yjsy.muc.edu.cn` | 门户里的单点登录图标 | 学期配置 → 本学期排课明细（日期 + 节次）→ 只保留本人已选的课 |
| 宿舍电费 `zymzdx.mp.sinojy.cn` | `sso.mp.sinojy.cn/commonThirdAuthorize/CAS` | firstInterFace → getUserBaseInfo → typeList / merMapList → selectAndCheckOrder（网页上“输入宿舍号点下一步”那一步），读剩余电量；目前只有丰台校区的电费项目 |
| 校园卡 `ecardvx.muc.edu.cn` | `/home/byCasLoging`（停在带 openid 的那一跳） | openCardPay 取余额，queryCardSelfTradeList 翻页取本月流水 |

电费和校园卡的协议移植自同学用 Gemini 写的 muc-campus-hub（Node.js，同学的本地项目，未公开；协议说明见其 `HANDOVER.md`）：

- **电费**：缴费平台网页给每个请求加签名头，`token = md5(固定串 + md5(rand 后 6 位 + md5(请求体)))`，平台按网页脚本同样的算法生成，签名和发送用同一个 JSON 字符串。只调用上面几个查询接口，从不调用下单、支付接口；缓存 30 分钟、手动刷新至少间隔 1 分钟，频率与在网页上手动查询相当。
- **校园卡**：请求和响应放在 `datajson` 字段里：前 16 位是打乱顺序的随机密钥，后面是 AES-128-ECB 密文；平台按网页同样的规则加解密，明细只缓存给本人看。
- 移植结果与 Node.js 原实现逐字节一致（`tests/test_campus.py` 里有对照向量），测试用的模拟缴费平台会逐个校验签名。
- 相对原实现的改进：统一认证错误按学校返回的错误码解析（原实现按字符串解析，只能报“登录失败”，也不能把验证码交给本人）；校园卡“本月消费”翻页统计全月（原实现只取第一页 50 条）；校园网先取 JSON、失败再解析页面；会话按用户加密保存在数据库里，重启不丢，原实现放在内存里；三个数据源在同一个会话里依次查询，避免并发写坏 Cookie。

部署提醒：学生把统一认证密码交给平台，前提是信任部署者。请只在自己或可信的服务器上部署，务必走 HTTPS（`STUDYPOD_PUBLIC_ORIGIN=https://...`），数据目录里的 `secret.key` 和数据库不要外传。

## PaperNest 的改动（`papernest/`，分支 `embeddable-redesign`）

目标：界面更好看、更容易接入其他平台、不臃肿。改动都在 PaperNest 自己的仓库里，独立运行方式不变（`python run.py`），原有 32 项测试全部通过。

- **后端拆分**：`app.py`（1000 行）→ `core.py`（全部论文接口，`APIRouter`，无账号依赖）+ `app.py`（独立运行：账号、小组、本机保护、静态页）+ `embed.py`（宿主适配：宿主给身份 → 每个用户独立数据空间 `accounts/h-<id>/`；`features` 之外的接口返回 404）。
- **前端可嵌入**：`api.ts` 的接口前缀、令牌请求头、登录失效处理可配置；`embed.tsx` 导出 `<PaperNestModule apiBase tokenHeader user/>`；嵌入时不渲染登录页/侧栏/页脚，导航变成顶部分组标签。
- **按需裁剪**：后端 `bootstrap` 返回 `features`，前端据此隐藏小组、Zotero、备份等入口。
- **共用宿主的大模型**：`create_module(..., llm={...})` 后所有 AI 功能用宿主统一配置的模型，用户侧服务商与密钥设置停用、密钥不外露，设置页只显示模型名和“测试连接”（PR 第二个提交）。
- **视觉第三版**：约 270 处写死的绿色改成 `--pn-*` 主题变量（宿主覆盖变量即可换色）；新增 `theme.css`（圆角、阴影、层次、分组侧栏、胶囊标签、登录页背景）；导航从平铺 11 项改为“发现 / 我的研究 / 成长 / 设置”四组；去掉 Google Fonts（国内加载慢），改用系统中文字体栈。

## 测试

```bash
.venv/bin/python -m pytest -q tests                 # 平台 33 项：解析器、分类、截止日期、鉴权、嵌入隔离、事件驱动、日程、智能体、学号登录、门户通知、网费、课表、电费、校园卡、天气
cd papernest && ../.venv/bin/python -m pytest -q tests   # PaperNest 原有测试
```

平台测试用 `tests/fixtures/` 里保存的学校网页，不联网。学号登录相关的测试用 `tests/fake_school.py` 模拟统一认证、信息门户、校园网自助、研究生系统、电费缴费平台和校园卡（数据全部虚构）：统一认证端用测试私钥真正解密 SM2 密码，缴费平台逐个校验请求签名，校园卡真正解密请求；验证码、会话过期都能开关。
