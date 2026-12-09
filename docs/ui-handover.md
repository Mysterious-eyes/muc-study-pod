# 界面交接文档

写给接手修改「民大智学舱（Study Pod）」界面的同学，或者帮忙改界面的 AI 模型。

**最重要的一条：网页版（`web/`）和微信小程序（`miniprogram/`）是同一个产品的两个界面，改一边就要改另一边。** 配色、圆角、阴影、字体来自同一份设计变量，改一次两端都会变；页面和组件的样式则要在两端分别改，第 4 节有对照表。

---

## 1. 先读这些文件

| 文件 | 作用 | 能不能手改 |
| --- | --- | --- |
| `design/tokens.json` | **设计变量的唯一来源**：颜色、按用途的变量、课程配色、圆角、阴影、字体 | 改这里 |
| `scripts/sync-tokens.mjs` | 从 `tokens.json` 生成两端的变量文件，也能检查和审计 | 一般不用改 |
| `web/src/tokens.css` | 网页版的 `:root { --sp-* }` | 生成的，**不要手改** |
| `web/src/styles.css` | 网页版全部组件样式（`sp-` 前缀的类名） | 改这里 |
| `web/src/pages/*.tsx`、`web/src/components/*.tsx` | 网页版页面和组件 | 改这里 |
| `miniprogram/styles/tokens.wxss` | 小程序的 `page { --sp-* }`（尺寸用 rpx） | 生成的，**不要手改** |
| `miniprogram/utils/tokens.js` | 小程序 JS 里要用的颜色值 | 生成的，**不要手改** |
| `miniprogram/app.json` | 小程序页面、底部标签栏；导航栏和标签栏的颜色由脚本写入 | 颜色字段别手改，其他可以改 |
| `miniprogram/app.wxss` | 小程序公共组件样式（卡片、按钮、标签、色块等） | 改这里 |
| `miniprogram/pages/<页面>/*.wxss / .wxml / .js` | 小程序各页面 | 改这里 |
| `miniprogram/utils/theme.js` | 小程序 JS 取颜色的入口，以及课程配色算法 | 改这里 |
| `scripts/check-miniprogram.mjs` | 小程序静态检查（不用开发者工具也能跑） | 一般不用改 |
| `papernest/frontend/src/theme.css` | 论文模块（PaperNest）自己的样式，变量前缀 `--pn-*` | 见第 6 节 |

---

## 2. 设计变量怎么组织

`design/tokens.json` 分三层，组件只引用最后的 `var(--sp-*)`，不直接写颜色值：

1. **调色板 `palette`**：具体的颜色，比如 `ink`（砚墨）、`primary`（藏青）、`accent`（鎏金，装饰用）和 `accent-ink`（鎏金文字用，更深）、`yellow`（暖金）、`sky`（雾蓝）、`red`、`green`……
2. **按用途的变量 `role`**：说明“用在哪”，值引用调色板。组件优先用这一层：

   | 变量 | 用在哪 |
   | --- | --- |
   | `inverse` / `on-inverse` | 深色区域的背景 / 上面的文字（首页顶部卡片、登录页左侧、选中的导航和筛选标签、手机底栏） |
   | `hero-mid` / `hero-end` | 深色区域渐变的中段和末端（首页问候卡、主按钮、选中的标签页、头像） |
   | `on-inverse-muted` / `on-inverse-faint` | 深色区域上的次要文字（由上面两个颜色按比例混合算出，会跟着变） |
   | `inverse-overlay-soft` / `inverse-overlay` / `inverse-overlay-strong` | 深色区域里的半透明底色、边框 |
   | `inverse-raised` | 深色区域里比背景稍亮的一块（登录页的标志底色） |
   | `on-primary` | 主色按钮、选中标签页上的文字 |
   | `on-strong` | 强调色、红色小标记上的文字 |
   | `tone-accent` / `tone-info` / `tone-danger`（及对应的 `on-tone-*`、渐变末端 `tone-*-end`） | 三种提示语气：强调（暖金）、提示（雾蓝）、警告（浅红）。生活舱大数字、天气卡、校园卡面都用它们 |
   | `star-gold`、`star-glow`、`star-cool`、`star-arc` | 星图装饰：星点、光晕、冷色光晕、星轨虚线（首页问候卡、登录页） |
   | `astrolabe-bg-1/2`、`astrolabe-sun`、`astrolabe-arc` | 天气卡的“浑仪”线描插画（`web/src/components/WeatherSketch.tsx`） |
   | `card-border`、`card-border-hover`、`surface-glass`、`glass-border`、`ambient-top` | 卡片细边框及悬停边框、半透明卡片、页面右上角的淡淡环境光 |
   | `surface-soft`、`glass`、`glass-soft` | 卡片上更浅的一层、浅色卡片上的“白玻璃” |
   | `scrim`、`lift`、`focus`、`hero-ring` | 弹层遮罩、小阴影、输入框聚焦光圈、首页顶部的装饰圆环 |

3. **课程配色 `course`、尺寸 `size`、阴影 `shadow`（`shadow` / `shadow-md` / `shadow-lg` 三档）、字体 `font`**。尺寸和阴影分 `web`（px）和 `mini`（rpx）两套写法。

`tokens.json` 里的写法：

- `{名字}` 引用别的变量，例如 `"primary": "{ink}"`；
- `mix(颜色A, 颜色B, 比例)` 按比例混合，比例是 A 的占比，例如 `mix({on-inverse}, {inverse}, 0.82)`；
- `alpha(颜色, 透明度)` 生成半透明色，例如 `alpha({ink}, 0.38)`。

这些都由脚本算成最终的颜色值，写进两端的文件（小程序不支持 `color-mix()` 等较新的 CSS 函数，所以不在样式里现算）。

课程配色：第 i 门课的色相 = `hue-start` + i × 137.508°（黄金角，课再多也不重复），饱和度和明度统一在 `course` 里调。网页版在 `styles.css` 的 `.sp-cc` 里用 CSS 计算，小程序在 `utils/theme.js` 的 `courseStyle()` 里用 JS 计算，**算法两处要保持一致**。课程顺序两端也一样：先按同步到的课表顺序，课表里没有的课按名字排在后面。

---

## 3. 现在的视觉风格：书院宣纸 × 砚墨星穹

- **底色**是带一点暖意的宣纸白（`bg`），内容放在更白的卡片上（网页 `.sp-panel`，小程序 `.card`），卡片有一圈很淡的细边框（`card-border`）和轻阴影；页面右上角有一层淡淡的环境光。
- **主色是藏青**（`primary`），深色区域是砚墨（`inverse`）到藏青（`hero-end`）的渐变：主按钮、选中的标签页、头像、首页问候卡都用它。
- **点缀色是鎏金**（`accent`、`star-gold`）：只用在星形符号（✦）、星图、日期标签、重点数字这些装饰上，不大面积铺色；鎏金色的文字用 `accent-ink`。
- **首页**：网页版是左右两栏，左边是问候卡（带星图装饰、提问框、三个数字）、生活舱三张小卡、重点通知；右边是天气卡（浑仪线描插画、穿衣建议、三天预报）、近期日程、论文入口。手机宽度下变成一栏。
- **色块**：暖金、雾蓝、浅红三种语气（带轻微渐变）突出重要数字（生活舱、天气、校园卡面），一页里最多用两三块。
- **形状**：按钮和标签页是小圆角（网页约 10px，小程序 18rpx），筛选标签小圆角，卡片大圆角（网页 18px，小程序 28rpx），相关度是圆环，头像是圆形。
- **字体**：系统中文字体（苹方、鸿蒙、微软雅黑）。网页正文 15px，小程序正文 28rpx（约 14px）。
- **语义色**：红 = 截止 / 欠费 / 电量低，琥珀 = 提醒，绿 = 正常 / 课程，蓝 = 通知来源 / 链接，青 = 活动。
- **对比度**：正文、辅助文字、各色块上的文字都在 4.5:1 以上；改颜色后可以照第 6 节检查。

---

## 4. 两端对照表

### 页面

| 功能 | 网页版 | 小程序 |
| --- | --- | --- |
| 首页 | `web/src/pages/Home.tsx` | `pages/index` |
| 校园通知 | `Notices.tsx`（列表和详情抽屉） | `pages/notices`（列表）、`pages/notice`（详情） |
| 日程 | `Schedule.tsx` | `pages/schedule`（从首页进入） |
| 生活舱 | `Life.tsx` | `pages/life` |
| 论文研读 | `Papers.tsx`（嵌入 PaperNest） | `pages/papers`（列表）、`pages/paper`（详情） |
| 校园智能体 | `Agent.tsx` | `pages/agent` |
| 我的 | `Me.tsx` | `pages/me`（从首页头像进入） |
| 管理后台（仅管理员） | `Admin.tsx`（侧栏金色虚线入口，或“我的”页顶部入口） | `pages/admin`（从“我的”页进入） |
| 论文模块的大模型 | PaperNest 的“模型与设置”（`papernest/frontend/src/Settings.tsx`） | `pages/papermodel`（从“论文”页顶部进入） |
| 登录 | `Login.tsx` | `pages/login` |

网页版左侧是侧边栏，宽度 ≤ 860px 时变成底部标签栏；小程序底部固定 5 个标签：首页、通知、论文、生活舱、智能体。

### 组件

| 网页版 | 小程序 | 说明 |
| --- | --- | --- |
| `.sp-panel` | `.card` | 白色大圆角卡片 |
| `.sp-btn`、`.sp-btn.primary` | `.btn`、`.btn.primary` | 小圆角按钮，主按钮是砚墨到藏青的渐变 |
| `.sp-tabs button.on` | `.tabs .tab.on` | 选中的标签页：砚墨渐变底、白字；计数用暖金小胶囊 |
| `.sp-chips button.on` | `.chip.on` | 选中的筛选标签：深色区域配色 |
| `.sp-stat-tile.tone-*` | `.tile.tone-*` | 大数字色块，语气类名两端相同 |
| `.sp-hero` | `pages/index` 的 `.hero` | 首页问候卡（砚墨渐变 + 星图） |
| `.sp-weather` | `pages/index` 的 `.weather` | 天气卡（雾蓝，网页版带浑仪线描插画） |
| `.sp-score`、`.sp-ring` | `pages/notices` 的 `.score` | 相关度：圆环，70 分以上用主色强调 |
| `.sp-avatar` | `pages/me` 的 `.avatar` | 头像：深色圆形底、金色字 |
| `.sp-admin-hero`、`.sp-admin-badge`、`.sp-admin-entry` | `pages/admin` 的 `.hero`、`.admin-badge`，`pages/me` 的 `.admin-entry` | 管理员专用的地方统一用金色描边和金色徽章，和普通页面区分开 |
| `.sp-cc`（`--cc-i` 序号） | `theme.courseStyle(i)` | 课程配色 |
| `.sp-life-tickets`、`.sp-ticket` | `pages/index` 的生活舱卡片 | 首页生活舱小卡 |
| `.k-<类型>` | `.k-<类型>` | 日程类型标签，类名两端相同 |

---

## 5. 改界面的步骤

1. **只改配色、圆角、阴影、字体**：编辑 `design/tokens.json`，然后运行

   ```bash
   node scripts/sync-tokens.mjs
   ```

   两端的变量文件和 `app.json` 的导航栏、标签栏颜色会一起更新。

2. **改页面或组件**：按第 4 节的对照表，网页改 `styles.css` 和对应的 `.tsx`，小程序改对应页面的 `.wxss` / `.wxml` / `.js`，两边一起改。需要新颜色时先加进 `tokens.json`（能放进“按用途”那一层就放那一层），再运行上面的命令。

3. **检查**（都要通过）：

   ```bash
   node scripts/sync-tokens.mjs --check
   ```

   ```bash
   node scripts/sync-tokens.mjs --audit
   ```

   ```bash
   node scripts/check-miniprogram.mjs
   ```

   ```bash
   python -m pytest -q tests
   ```

   - `--check`：生成的文件是不是最新的。
   - `--audit`：有没有写死的颜色、有没有用了却没定义的 `--sp-*` 变量（多半是拼错了）。
   - `check-miniprogram.mjs`：页面文件齐不齐、事件函数在不在、跳转写法对不对、JS 语法。
   - 测试里包含上面三项。

4. **看效果**：
   - 网页：构建（`npm run build`；项目放在不能执行程序的挂载盘上时用 `bash scripts/build-web.sh`），启动后端，看桌面宽度和手机宽度（≤ 860px）两种布局。
   - 小程序：用微信开发者工具导入 `miniprogram/`，逐个看首页、通知、论文、生活舱、智能体、日程、我的；最好再用手机预览一次。

5. **提交**：同一个提交里包含两端的改动，PR 描述分别写网页版和小程序改了什么，最好附两端的截图。

---

## 6. 规则和容易踩的坑

**通用**

- 不写死颜色，一律用 `var(--sp-*)`；测试会检查。
- 深色区域上的文字用 `on-inverse` 系列，不要写 `#fff`；彩色块上的文字用对应的 `on-tone-*`。
- 生成的文件（`web/src/tokens.css`、`miniprogram/styles/tokens.wxss`、`miniprogram/utils/tokens.js`）不要手改，下次生成会被覆盖。
- 文字和背景的对比度：正文和小字至少 4.5:1，只做装饰的图标、星点不受这个限制。改 `faint`、`red`、`amber`、`inverse`、`tone-*` 这些颜色时要检查（可以用浏览器开发者工具或任何对比度计算器）。
- 示例和截图里不要出现真实的学号、姓名、宿舍号；需要演示数据时用生活舱的“看看示例”和本地演示账号。
- 界面改动不需要改后端接口。需要新数据时先看后端已有的接口（`/api/docs`）。

**小程序特有**

- 不支持 `color-mix()` 等较新的 CSS 函数：需要的派生颜色加到 `tokens.json` 里让脚本算。
- 尺寸用 rpx（屏幕宽度 = 750rpx，约等于网页 px × 2）。
- `app.json` 不能用变量，导航栏和标签栏颜色由脚本写入。
- 组件属性（`progress` 的 `activeColor`、`wx.showModal` 的 `confirmColor`）和 `rich-text` 的行内样式都不能用 CSS 变量，要从 `utils/theme.js` 取颜色（智能体回答的富文本在 `utils/md.js`）。
- WXML 的 `wx:if` 里不要写 `<`、`>`，比较放到 JS 里算好再给页面。
- 底部标签最多 5 个；`navigateTo` 不能跳到标签页，`switchTab` 只能跳标签页。
- `wx.request` 不支持 PATCH，`utils/api.js` 已经改成 POST 加 `X-HTTP-Method-Override` 头，直接用 `api.call(路径, 'PATCH', 数据)` 即可。

**网页版特有**

- 论文研读页嵌入的是舍友的 PaperNest（`papernest/` 子模块，另一个仓库）。平台在 `styles.css` 的 `.sp-papers .pn-root` 里把 `--pn-*` 映射到 `--sp-*`，所以平台换配色论文页会跟着变。论文页**内部**的组件样式在 `papernest/frontend/src/`，要改得在那个仓库提交、走它的 PR。
- 论文模块的样式在构建时会自动加上 `.pn-root` 前缀（`vite.config.ts` 里的 `scopePaperNest`），只在论文区域里生效。以前它的 `button`、`input` 这类全局写法会在进过论文页之后影响平台其他页面（截止提醒的内容被居中、复选框被拉宽）。所以：
  - 在 `papernest/frontend/src/` 里写样式照常写，不用自己加前缀；
  - 平台的样式不要依赖论文模块的样式，平台自己的按钮、列表要把 `justify-content`、`text-align` 这些写全；
  - 想覆盖论文模块里的某个样式，选择器要写成 `.sp-papers .pn-root .xxx`，否则优先级不够。
  - PDF 阅读器自带的 `pdf_viewer.css`（来自 pdfjs-dist）不加前缀，它有几个通用类名，其中 `.dialog` 会把字体设成系统字体，**系统深色模式下把文字设成近白色**。论文模块的弹窗在 `theme.css` 里写明了 `color` 和 `font-family`（`.dialog[role="dialog"]`）。以后在论文模块里新加弹窗、浮层，也要自己写文字颜色，别依赖继承，否则 Mac 开深色模式时会看不见字。
- 宽度 ≤ 860px 是手机布局，≤ 1100px 有一些两列变一列的调整，改布局时两个断点都要看。

---

## 7. 想让页面更好看，可以从这些地方下手

- **小程序底部标签栏加图标**：现在只有文字。`app.json` 的 `tabBar.list` 支持 `iconPath` / `selectedIconPath`（81×81 的 PNG），网页版用的是 lucide 图标，可以导出同款。
- **小程序卡片标题加图标**：网页版卡片标题前有 lucide 图标，小程序没有，可以用 SVG 转成的图片。
- **加载状态**：网页首页有骨架屏，小程序目前只显示“加载中”文字，可以加同样的骨架屏。
- **点按反馈**：小程序可以给可点的卡片加 `hover-class`，对应网页的 hover 效果。
- **空状态**：两端的“没有数据”都只是一行字，可以配一个简单的插图和下一步按钮。
- **深色模式**：现在只有一套变量。要做的话，在 `tokens.json` 增加一套 `dark` 值，并扩展 `sync-tokens.mjs`（网页用 `prefers-color-scheme`，小程序用 `theme.json`）。

---

## 8. 交给 AI 模型时可以直接用的说明

> 你要修改「民大智学舱」的界面，网页版在 `web/`，微信小程序在 `miniprogram/`，两端要同步修改。
>
> 开始前先读 `docs/ui-handover.md`。要求：
> 1. 颜色、圆角、阴影只用 `var(--sp-*)`，新颜色先加到 `design/tokens.json` 再运行 `node scripts/sync-tokens.mjs`，不要手改生成的文件。
> 2. 按文档第 4 节的对照表，网页版和小程序做同样的修改。
> 3. 改完运行 `node scripts/sync-tokens.mjs --check`、`node scripts/sync-tokens.mjs --audit`、`node scripts/check-miniprogram.mjs` 和 `python -m pytest -q tests`，全部通过。
> 4. 说明两端分别改了哪些文件，附改动前后的截图（网页桌面宽度、网页手机宽度、小程序）。
>
> 这次要改的是：（在这里写具体需求）
