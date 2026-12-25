# BUILDUP · 训练复盘与教练台

基于 **intervals.icu API v1** 的本地训练工作台：把每天的计划、完成、恢复信号与主观复盘放在同一页，用 PMC 体能曲线和长线目标追踪「下一场比赛」，再用一个**本地、确定性、可审计的自行车 FTP 混合周期教练模型**，把恢复状态与可用时间翻译成今日处方与完整周一至周日训练周。

**两种使用方式**：

- **纯前端直连（推荐日常使用）**：直接双击根目录 [`index.html`](index.html)，无需启动本地服务。页面直接请求 `https://intervals.icu/api/v1/...`，API Key 与复盘/目标/教练数据保存在浏览器 `localStorage`；原有 Python 教练/分析模型通过 **Pyodide（WebAssembly Python，首次使用时从 CDN 加载）**在浏览器内运行。本地 CSS/字体/Chart.js/前端脚本/模型源码全部内联，无本地 `/api` 请求。详见「不想启动服务？直接双击 `index.html`」。
- **本地服务模式（开发 / API 测试 / 演示）**：Python 本地代理（FastAPI + httpx）+ 原生 HTML/CSS/ES Modules 单页前端；API Key 保存在本机 `.env`，由后端代理访问 intervals.icu，不会进入浏览器代码或接口响应；服务模式下无外部 CDN。**教练模型完全在本机计算，不调用任何外部大模型或付费 API**；只有在你明确二次确认后，才会将骑行课程写入 intervals.icu 日历。

> 下文截图为内置演示模式生成的示例数据（运动员「林澈」为虚构人物），不代表任何真实用户数据。

![每日训练复盘](docs/screenshots/daily-desktop.png)

![长线目标与 PMC](docs/screenshots/goals-desktop.png)

![教练中心](docs/screenshots/coach-desktop.png)

![每日复盘 · 本地教练今日推荐](docs/screenshots/daily-coach.png)

---

## 核心功能

### 01 · 每日训练复盘（Daily Debrief）

- **日期切换**：日期选择器、前一天 / 回到今天 / 后一天；首次进入自动加载今天，若今天没有计划、训练或 wellness 记录，会自动定位到最近 30 天内最近一个有数据的日期并提示。
- **计划 vs 实际**：左侧展示当日 intervals.icu 日历中的计划训练、赛事、备注与目标负荷/时长/距离；右侧展示实际完成的活动明细，同一天多次训练以多张卡片呈现（含时长、距离、负荷、IF、标准化功率 NP、平均心率、活动 RPE、计划匹配与吻合度）。计划/实际总负荷与完成率在顶部汇总。
- **本地教练推荐兜底**：当 intervals.icu 当日没有任何日历事件时，「今日计划」自动切换为本地教练处方（名称、目的、分段结构、%FTP 与瓦数、时长、预计 TSS；若安排力量课则附带力量卡）。顶部「计划完成率」以教练当日处方负荷（骑行 + 力量估算 TSS）为分母，与 `ACTUAL` 实际总负荷联动；对比芯片标记为 `COACH`。若当天只有休息/比赛安排，则显示恢复日/比赛日卡片，完成率显示 `--`。
- **骑后精准拉伸处方**：当天每完成一次骑行活动，就在「计划与完成」下方自动展开一张 10–15 分钟拉伸卡（基础 5 项 + 高强度/长距离动态加练）；每个动作配有 45s/60s 倒计时按钮，可多计时器并行。此卡只针对骑行活动生成，不打断复盘自动保存。
- **恢复快照**：CTL（体能）、ATL（疲劳）、TSB / Form（状态）、静息心率、HRV、睡眠时长、体重；TSB 带渐变区间与位置标记，并给出状态解读。
- **复盘与评分**：RPE / 疲劳度 / 心情 1–5 星；今日亮点、存在问题、明日调整三个结构化文本框。输入自动保存（约 1.3 秒防抖）并可手动保存，刷新页面后仍在；支持一键复制 Markdown 和下载 `.md` 文件。
- **缺省兜底**：任何运动类型字段缺失时均显示 `--`，不会因单个字段缺失导致页面报错；力量、瑜伽等无功率/距离数据的活动可正常展示。

### 02 · 长线目标与周期追踪（Long Game & PMC）

- **下一目标 Hero**：合并本地目标与 intervals.icu 日历中的未来赛事 / TARGET 事件，选取最近目标显示名称、优先级、日期、倒计时与当前能力基线（FTP / 阈值配速 / CTL / 阈值心率）。
- **本地长线目标**：新增 / 编辑 / 删除；支持优先级 A/B/C、目标日期、目标 FTP、目标阈值配速（`mm:ss`）、目标 CTL、每周训练时长与负荷、备注。自动计算当前进度百分比（详见「计算口径」）。
- **PMC 组合图**：基于 Chart.js 的「柱状 + 多折线 + 双 Y 轴」图：每日训练负荷柱、CTL 体能线、ATL 疲劳线、TSB 状态面积/折线（左轴负荷/CTL/ATL，右轴 TSB）；支持 30 / 90 / 180 天切换，悬浮显示当日数值，TSB 零线参考。
- **本周负荷**：本周累计负荷、训练时长（周一到今天），与上周同期比较、并展示上周全周负荷；根据当前焦点目标显示周负荷 / 周时长目标完成率。焦点目标 = 最近一个设置了周目标的本地未过期目标。
- **风险与赛前提示**：结合 Ramp Rate（周 CTL 变化）和 TSB 给出「负荷增长过快 / 提升节奏偏快 / 疲劳累积 / 深度疲劳 / 状态新鲜 / 恢复平衡」等提示；下一目标进入 14 天减量窗口后附加赛前提示（含 TSB 偏低时的恢复提醒）。
- **日历自动同步**：自动读取未来 12 个月的 `RACE_A/B/C` 与 `TARGET` 事件，展示名称、日期、倒计时、优先级、描述；本地目标与日历事件同时保留，互补而不互相覆盖。

### 03 · 教练中心（Coach Lab）

- **教练画像**：当前 FTP 自动读取 intervals.icu 骑行 FTP，支持手动覆盖（手动值优先，所有瓦数立即按有效 FTP 重算）；目标 FTP；目标赛事日期与名称，或「无特定赛事 · 持续提升」模式；训练阶段自动识别或手动指定；周一至周日每天可支配骑行分钟数（0 或 20–360）；3:1 周期锚点。画像在服务模式保存到本机 `data/coach.json`，直连模式保存到浏览器 `localStorage`。
- **动态排课引擎**：综合 CTL / ATL / TSB / Ramp Rate、HRV 与 RHR 相对近 7 天基线的偏离、睡眠、昨日复盘疲劳度/RPE、此前 7 天实际强度分布、可用时间，生成本周模型、今日处方与完整周一至周日周计划（默认下一训练周）。
  - **金字塔 ⇄ 极化**：低/中训练量（≤10 小时/周，且非 Build/Peak）走金字塔（Z2 + Sweet Spot + Threshold）；>10 小时/周或 Build/Peak 向极化倾斜（Z2 为主，Threshold + VO2max，不安排甜区灰区）。Recovery 周与低 CTL 保护有独立分支。
  - **San Millán Zone 2**：Z2 处方 62–72% FTP（区间定义 56–75%），用于线粒体/脂肪氧化/乳酸清除底座；长距离与补给提醒。
  - **Kolie Moore TTE**：阈值课按周期周次渐进 `3×12 → 2×20 → 1×40 分钟 @ 95–100% FTP`；可用时间不足时自动缩放工作时长。
  - **3:1 周期**：每 3 周渐进负荷后，第 4 周自动 Recovery（全部 Z2、70% 时长、无质量课，总负荷为常规周约 60–70%）。
  - **疲劳熔断**：`TSB < -20`、`Ramp Rate > +7`、HRV ≤ 近 7 天均值 80%、RHR ≥ 基线 +7 bpm、昨日疲劳 5/5、睡眠 <5 小时任一触发时，今日高强度降级为 Z1 主动恢复（30–45 分钟 @50–58% FTP）或纯休息；严重时次日继续恢复；原因全部展示。
  - **低 CTL 保护**：`CTL < 25` 且 `TSB < -15` 时取消质量课，仅 Z2 有氧积累 + 两次自重力量激活，防止负荷骤增。
  - **前瞻 TSB**：生成今日处方/当前周计划时按标准 CTL/ATL 投影逐日评估；预计 TSB 低于 -20/-25 时提前降级质量课为 Z2/恢复。周计划（下一周）作为周期目标结构，不叠加今日急性疲劳/睡眠/近期强度/前瞻修正。
  - **Peak / 赛后**：目标赛事 14 天内进入赛前减量（90 分钟质量课最多 1 节、赛前 2 天不排质量课、比赛日不叠加训练）；赛后 48 小时自动恢复。
- **每节课的精确处方**：热身 → 主体（区间 %FTP、当前 FTP 折算瓦数、持续分钟、组数、组间休息、踏频）→ 冷身；预计时长与 TSS；并给出执行要点、补给/踏频/RPE 提醒。
- **无器械力量（每周 2 次，20–25 分钟）**：Routine A「核心抗伸展 + 臀肌激活」与 Routine B「单腿力量 + 后链稳定」，包含死虫式、鸟狗式、前臂/侧平板、臀桥/单腿臀桥、保加利亚分腿蹲、后撤弓箭步、单腿罗马尼亚硬拉；优先放在非高强度骑行日或休息日，避开质量课及质量课前一天、比赛日/赛前关键日。展示动作名称、组×次数/秒数、目标、骨盆中立与呼吸要点；勾选动作即保存打卡进度。
- **整周训练课表（周一 → 周日）**：每次生成完整 7 天；今天是周一时为本周，否则为下一周（页面上标「本周」/「下周」与日期范围）；`focus` 今日处方单独取本周的今天。每日展示阶段、骑行/力量/休息/比赛状态、负荷与原因，可展开完整结构。周中重排后重新推送会覆盖更新已有课表。
- **一键推送 intervals.icu 并同步 Zwift**：确认弹窗列出周计划/今日的骑行课程、固定 `external_id` 与跳过原因；服务模式走 `POST /api/coach/push`，直连模式由浏览器直接 `POST /athlete/{id}/events/bulk?upsert=true...`，两者都要求 `confirmed: true`。使用批量 upsert；`description` 为纯 intervals.icu 标准 Workout 文本（自动解析区间并同步 Zwift）；固定 `external_id = buildup_coach_YYYY-MM-DD`，重复推送覆盖更新而不产生重复。只推送骑行课程；非 BUILDUP 计划、比赛日、已过去日期跳过，不覆盖用户自己的计划。需要真实上游连接；失败会明确提示，不会假成功。
- **可解释性**：页面展示今日身体信号、模型选择依据、计划/实际强度分布、调整原因与数据提示；完整规则见 [COACH_MODEL.md](COACH_MODEL.md)，应用内也可通过 `/coach-model` 在线阅读。

### 04 · 连接与设置

- 右上角「设置」弹窗显示当前连接状态、脱敏 API Key（仅末 4 位）、Athlete ID、API Base；可测试连接、更新 API Key / Athlete ID / API Base，并即时擦除缓存、重新同步。
- 弹窗内显示运动员档案（FTP、LTHR、阈值配速、最大心率、体重、静息心率）与可展开的功率/心率区间。
- **直连模式**：设置弹窗底部额外提供「导出备份 (JSON) / 导入备份 (JSON)」，并明确标注「纯前端直连模式」；页面底部也会显示直连模式标识。API Key 只保存在当前浏览器 `localStorage`。
- **无 Key / 错误状态友好提示**：未填 Key 时页面仍可完整使用本地复盘与目标，显示「配置连接」引导；API Key 无效、超时、限流、Athlete ID 不存在时显示明确错误与重试 / 检查设置按钮，不会崩溃或白屏。

### 05 · 界面与适配

- **Slate Dark 护眼主题**：页面 `#0f172a`、卡片 `#1e293b`、边框 `#334155`、正文 `#e2e8f0`、次要 `#94a3b8`、强调青蓝 `#38bdf8`；状态色采用低饱和半透明底 + 柔和文字（good `#34d399`、warn `#fbbf24`、danger `#f87171`）。已清除纯黑底与荧光黄绿/亮黄色块、亮底黑字状态标签；Chart.js、品牌标记与 favicon 同步。Barlow Condensed（数字/英文标签）+ Manrope（正文）本地字体。
- 桌面侧边导航「01 每日复盘 / 02 长线目标 / 03 教练中心」；移动端底部三 Tab、单列卡片、底部弹层；支持 `prefers-reduced-motion`。
- 无障碍基础：语义化按钮/标签、键盘可达、可见焦点、`aria-*`、星标可按、日期原生控件、对话框原生 `<dialog>` 焦点管理。
- 服务模式无构建步骤、无运行时第三方 JS/字体请求；直连模式使用构建后的内联 `index.html`，运行时仅加载 Pyodide CDN 与 intervals.icu API。

---

## 截图

| 每日复盘（已填写复盘） | 无 API Key 时的引导 |
| --- | --- |
| ![每日复盘](docs/screenshots/daily-desktop.png) | ![未配置状态](docs/screenshots/daily-setup.png) |

| 长线目标 / PMC（本地目标 + 日历赛事） | API Key 无效时的错误状态 |
| --- | --- |
| ![长线目标](docs/screenshots/goals-desktop.png) | ![错误状态](docs/screenshots/daily-error.png) |

| 教练中心（今日 Base / 金字塔 + 下周 Build / 极化） | 今日无日历事件 · 教练推荐 + 骑后拉伸 |
| --- | --- |
| ![教练中心](docs/screenshots/coach-desktop.png) | ![每日教练推荐](docs/screenshots/daily-coach.png) |

| 推送确认弹窗（下周计划） | 设置弹窗 | 移动端 · 每日复盘 |
| --- | --- | --- |
| ![推送确认](docs/screenshots/coach-push-dialog.png) | ![设置](docs/screenshots/settings-modal.png) | ![移动端每日复盘](docs/screenshots/daily-mobile.png) |

| 移动端 · 教练中心 | 移动端 · 长线目标 | 移动端 · 教练推荐 |
| --- | --- | --- |
| ![移动端教练中心](docs/screenshots/coach-mobile.png) | ![移动端长线目标](docs/screenshots/goals-mobile.png) | ![移动端教练推荐](docs/screenshots/daily-coach-mobile.png) |

---

## 快速开始

### 环境要求

- **Python 3.10+**（在 Windows / Python 3.14.6 上开发与验证；FastAPI / Pydantic 使用当前版本）
- 无需 Node.js、无需前端构建工具
- 网络可访问 `https://intervals.icu`

### 1. 安装依赖

```powershell
# 在项目根目录
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

> 如果系统同时存在 `py` 启动器，也可以用 `py -m venv .venv`。本仓库已经创建好 `.venv`（不纳入版本控制），可直接使用。

### 2. 配置 intervals.icu

1. 登录 intervals.icu → **Settings → Developer Settings → API Key**，复制 API Key。
2. Athlete ID 可填 `0`（当前 API Key 所属运动员）；也可以填 intervals.icu URL 中的 `i12345` 形式 ID。
3. 复制配置模板并填写：

```powershell
Copy-Item .env.example .env
# 编辑 .env，填入 INTERVALS_API_KEY
```

macOS / Linux：`cp .env.example .env`。

`.env` 示例：

```dotenv
INTERVALS_API_KEY=你的API_KEY
INTERVALS_ATHLETE_ID=0
```

也可以在启动后通过网页右上角「设置」弹窗填写、测试并保存（会写回 `.env`，并立即刷新页面数据）。**API Key 不会返回前端**；设置页只显示脱敏后的末 4 位。

4. 启动：

```powershell
.\.venv\Scripts\python.exe run.py
# 或：.\.venv\Scripts\python.exe run.py --port 8010
# 开发自动重载：.\.venv\Scripts\python.exe run.py --reload
```

打开 **http://localhost:8000**（默认绑定 `127.0.0.1`）。

- API 交互文档：http://localhost:8000/api/docs
- 健康检查：http://localhost:8000/api/health

### 3. 没有 API Key？一行命令看演示

```powershell
.\.venv\Scripts\python.exe scripts\demo.py
```

这会启动一个内置的 mock intervals.icu 服务（8765）和 BUILDUP（8000），使用动态生成的示例训练、恢复与赛事数据。演示模式**完全隔离**：

- 配置写入 `.env.demo`，不修改你的 `.env`
- 复盘与目标写入 `data/demo/`，不污染 `data/*.json`
- mock 数据随当前日期动态生成，所以赛事倒计时与本周负荷总是相对「今天」
- 如 8000 被占用：`python scripts/demo.py --port 8010 --mock-port 8766`
- 可选场景：`--scenario normal`（默认，今天有日历计划）、`coach`（隐藏今天的日历事件，用于查看每日复盘里的教练推荐与骑后拉伸）、`fatigue`（TSB=-25 疲劳熔断边界）、`lowctl`（CTL 22 / TSB -17 低 CTL 保护）；例：`python scripts/demo.py --port 8010 --mock-port 8766 --scenario coach`
- 演示模式下推送只写入内存中的 mock 日历，不会触达真实 intervals.icu 账户；重启 mock 即恢复
- 可加 `--open` 自动打开浏览器
- 重置演示：停止服务后删除 `data/demo/` 与 `.env.demo`

演示模式里，设置页的 API Base 会显示 `http://127.0.0.1:8765/api/v1`；正常模式默认是官方 `https://intervals.icu/api/v1`。

### 4. 不想启动服务？直接双击 `index.html`（纯前端直连模式）

仓库根目录的 **`index.html`** 是纯前端直连版本（约 1.07 MiB，构建产物已提交）：本地 CSS、字体、Chart.js、前端脚本与教练 Python 模型全部内嵌，**双击即可用浏览器打开，不需要启动任何本地服务**。页面直接请求 `https://intervals.icu/api/v1/...`；首次需要联网加载 Pyodide CDN 与 intervals.icu 数据。**没有本地后端、没有本地 `/api` 请求**。

- **首次使用**：自动弹出设置（也可以点右上角设置）→ 填写 intervals.icu API Key；Athlete ID 默认 `0`；API Base 默认 `https://intervals.icu/api/v1`。保存后实时读取活动 / wellness / 日历。未填 Key 或上游返回 401 时会自动回到设置弹窗。
- **计算方式**：原有 `normalize`、`analytics`、`coach`、`coach_service`、`storage` 逻辑通过 **Pyodide**（WebAssembly Python）在浏览器内运行；首次计算时从 jsDelivr CDN 加载 Pyodide（约 12 MB，需联网，之后由浏览器缓存；不可用时回退到 fastly.jsdelivr.net）。这是直连模式唯一的外部运行时依赖；本地 JS/CSS/字体/模型源码全部内联，唯一业务网络目标是 intervals.icu。
- **本地持久化**：`localStorage` 键 `buildup.direct.v1`，包含 API Key、Athlete ID / API Base、每日复盘、长线目标、教练画像、力量打卡、推送记录、最近一次完整周课表与动态调休状态。上一版离线快照的 `buildup.static.v1` 中复盘/目标/打卡会在首次加载时自动迁移。
- **备份与恢复**：设置弹窗底部有「导出备份 (JSON)」与「导入备份 (JSON)」。备份包含复盘、目标、教练画像、力量打卡、推送记录、周课表与动态状态，**不包含 API Key**；导入后重新填 Key 即可。清除浏览器数据或换电脑前请先导出。
- **旧数据迁移**：本机真实 `data/*.json` 已另外生成 `BUILDUP-backup.json`（本地文件，已 gitignore，含个人数据）；在直连模式设置里导入一次即可恢复既有复盘、目标、画像、打卡、推送记录与课表。备份文件请勿提交或分享。
- **保留的功能**：每日复盘 / 力量与骑后拉伸、长线目标 / PMC、教练画像与动态重排、整周课表、今日/周批量推送（`POST /athlete/{id}/events/bulk?upsert=true...`）全部可用；推送仍需确认，旧版 `buildup-coach-*` 课程会跳过并提示先清理，避免重复。
- **隐私与安全（重要）**：直连模式会把 API Key 明文保存在当前浏览器 `localStorage`，并以 Basic Auth 直接从浏览器发送给 intervals.icu。任何能访问该浏览器配置或用户目录的人都可能读到 Key；请勿在共享/无磁盘加密的电脑上使用。备份文件不含 Key，请妥善保管。
- **CORS 实测**（`file://` → `Origin: null`）：`OPTIONS https://intervals.icu/api/v1/athlete/0` 返回 200，`access-control-allow-origin: null`，允许 `authorization` 与 GET/HEAD/POST/PUT/DELETE/OPTIONS；带 Basic Auth 的 `GET /athlete/0` 返回 200；`OPTIONS /athlete/0/events/bulk` 返回 200；`GET /events` 返回 200。因此浏览器可直连（读取与批量推送）。
- **重建**：`.\\.venv\\Scripts\\python.exe scripts/build_direct_index.py`（需要 Node/esbuild；无需服务运行）。构建会把 Python 源码、前端 bundle、字体、图标与模型文档内联进根 `index.html`；修改 `static/` 或 Python 模型后请重新构建并提交 `index.html`。
- **服务模式仍保留**：`run.py` + `static/index.html` 用于本地服务/API 测试与演示，服务版 UI 通过 import map 加载 `/static/js/api.js`；**直接通过 file:// 打开 `static/index.html` 不是受支持的用法**。旧的 `BUILDUP.html` 离线快照与 `scripts/export_standalone.py` / `static/js/standalone-shim.js` 已移除。

---

## 配置项

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `INTERVALS_API_KEY` | 空 | intervals.icu API Key（必填，才能同步远端数据） |
| `INTERVALS_ATHLETE_ID` | `0` | 运动员 ID；`0` 表示当前 Key 所属运动员 |
| `INTERVALS_API_BASE` | `https://intervals.icu/api/v1` | 可选；本地 mock 或自建代理时使用 |
| `APP_HOST` | `127.0.0.1` | `run.py` 绑定地址；局域网访问可设为 `0.0.0.0`（注意本应用无登录鉴权） |
| `APP_PORT` | `8000` | `run.py` 端口 |
| `BUILDUP_ENV_FILE` | `<项目>/.env` | 高级 / 测试：指定配置文件路径 |
| `BUILDUP_DATA_DIR` | `<项目>/data` | 高级 / 测试：指定复盘、目标、教练画像/打卡/推送记录的数据目录 |

**优先级**：进程环境变量 > 项目 `.env` > 默认值。通过设置弹窗保存时，程序会写回 `.env` 并同步更新当前进程环境，立即生效；如果你在系统层面显式导出了同名变量，重启后系统变量仍会优先，请在系统侧修改或取消导出。

`.env` 为明文文件，已被 `.gitignore` 忽略；请勿把真实 Key 提交到版本库或分享给他人。需要停用连接时，清空 `.env` 中的 `INTERVALS_API_KEY` 并重启（或调用 `POST /api/settings` 并传 `clear_api_key: true`）。

---

## 目录结构

```text
.
├── app/                         # Python 后端
│   ├── main.py                  # FastAPI 路由、聚合接口、错误处理、静态托管
│   ├── config.py                # .env 读取/写入、配置校验、脱敏
│   ├── intervals.py             # intervals.icu 异步客户端（Basic Auth、缓存、错误映射）
│   ├── normalize.py             # 上游字段白名单与空值兜底
│   ├── analytics.py             # 日汇总、PMC 序列、周统计、风险提示、自动选日期
│   ├── coach.py                 # 本地教练模型（纯逻辑：阶段/模型、课程、力量、拉伸）
│   ├── coach_service.py         # 教练数据读取、画像/打卡、日历推送、每日复盘兜底
│   ├── direct_bridge.py         # 直连模式桥接：在 Pyodide 中复用上述纯 Python 逻辑
│   ├── storage.py               # 本地 JSON 原子存储、损坏文件隔离
│   ├── models.py                # Pydantic 请求模型
│   └── errors.py
├── static/                      # 原生单页前端（无需构建）
│   ├── index.html               # 应用外壳、SVG 图标、弹窗
│   ├── favicon.svg
│   ├── css/styles.css           # 设计系统、响应式、动效
│   ├── js/
│   │   ├── app.js               # 状态/导航/设置/Toast/弹窗
│   │   ├── api.js               # 服务模式 fetch 封装与错误类型
│   │   ├── api-direct.js        # 直连构建时替换 api.js（仅导出 directApi）
│   │   ├── direct-engine.js     # 浏览器直连 intervals.icu + localStorage + Pyodide 桥
│   │   ├── daily.js             # 每日复盘控制器
│   │   ├── goals.js             # 长线目标、PMC、周负荷、风险控制器
│   │   ├── coach.js             # 教练中心控制器（画像、课表、力量打卡、推送）
│   │   ├── coach-ui.js          # 教练课程结构/卡片共享渲染
│   │   ├── charts.js            # Chart.js PMC 组合图
│   │   ├── markdown.js          # 复盘 Markdown 生成
│   │   └── utils.js             # 日期/数字/运动类型/评级格式化
│   ├── fonts/                   # Barlow Condensed / Manrope 本地字体 + OFL
│   └── vendor/                  # Chart.js 4.4.7 本地文件 + MIT
├── scripts/
│   ├── demo.py                  # 一行命令演示模式（mock + app）
│   ├── mock_intervals.py        # 本地 mock intervals.icu API（动态示例数据；支持 POST events 与场景）
│   ├── smoke_test.py            # 对运行中实例的端到端冒烟测试
│   ├── build_direct_index.py    # 构建纯前端直连版根 index.html（内联资源 + Python 源码）
│   └── coach_api_test.py        # 隔离环境下的教练 API 边界测试（mock + TestClient）
├── tests/
│   ├── test_core.py             # 17 个原有纯逻辑单元测试
│   └── test_coach.py            # 27 个教练模型/周计划/力量/拉伸/存储单元测试
├── data/                        # 本地数据（gitignore；首次启动自动创建）
│   ├── reviews.json
│   ├── goals.json
│   └── coach.json               # 教练画像、力量打卡、已推送记录
├── docs/screenshots/            # README 截图
├── index.html                   # 纯前端直连版（构建产物，双击即用；不含账户数据）
├── BUILDUP-backup.json          # 本机真实数据迁移备份（gitignore；含个人数据）
├── run.py                       # 启动入口（支持 --host/--port/--reload）
├── requirements.txt
├── .env.example / .env
├── THIRD_PARTY_NOTICES.md
├── AGENTS.md                    # 跨会话上下文索引
├── COACH_MODEL.md               # 教练模型完整规则、科学依据与验收矩阵
├── LICENSE                      # MIT（GitHub 初始提交保留）
└── README.md
```

---

## 本地持久化

| 文件 | 内容 | 结构（简化） |
| --- | --- | --- |
| `data/reviews.json` | 每日复盘，按日期索引 | `{ "version": 1, "reviews": { "YYYY-MM-DD": { "ratings": { "rpe": 4, "fatigue": 3, "mood": 5 }, "highlights": "...", "issues": "...", "adjustments": "...", "createdAt": "...", "updatedAt": "..." } } }` |
| `data/goals.json` | 长线目标数组 | `{ "version": 1, "goals": [ { "id": "g_…", "name": "...", "eventDate": "YYYY-MM-DD", "priority": "A", "targetFtp": 285, "targetPaceSecs": 260, "targetCtl": 72, "weeklyHours": 8, "weeklyLoad": 450, "notes": "...", "createdAt": "...", "updatedAt": "..." } ] }` |
| `data/coach.json` | 教练画像 + 力量打卡 + 推送历史 | `{ "version": 1, "profile": { "ftpOverride": null, "targetFtp": 280, "targetEventDate": "2027-02-01" \| null, "targetEventName": "...", "phaseMode": "auto", "manualPhase": null, "availability": [60,0,60,0,60,180,120], "cycleAnchorDate": "YYYY-MM-DD", ... }, "strengthCheckins": { "YYYY-MM-DD": { "routineId": "A", "completed": ["dead-bug", "..."], "updatedAt": "..." } }, "pushedEvents": [ { "date": "YYYY-MM-DD", "eventId": 123, "name": "...", "estTss": 70.1, "externalId": "buildup_coach_YYYY-MM-DD", "updated": false, "weekStart": "...", "weekEnd": "...", "weekLabel": "下周", "scope": "week", "pushedAt": "..." } ] }` |

- 写入使用临时文件 + `os.replace` 原子替换；进程内加锁。
- 启动时若文件不存在会自动创建；若 JSON 损坏，会把损坏文件重命名为 `*.corrupt-YYYYMMDD-HHMMSS.bak` 后以空结构继续，并在后端日志中记录，不会让页面崩溃。
- 复盘自动保存与手动保存都走 `PUT /api/reviews/{date}`；日期切换 / 切换页面 / 刷新前会先等待未保存内容落盘，保存失败时会阻止切换以防丢失。
- 页面右上角「导出」：复制当前（含未保存草稿）的 Markdown 或下载 `buildup-review-YYYY-MM-DD.md`。导出内容包含当日概览、计划、实际、恢复、评分与三段复盘。
- 教练画像默认在首次打开教练中心 / 首次触发每日教练兜底时自动创建（3:1 周期锚点 = 当周周一）；保存画像不会清空力量打卡或推送历史。已推送记录用于防止重复写入日历，最多保留最近 120 条。

---

## API 一览

所有接口均为本地同源接口，响应为 JSON；错误统一为：

```json
{ "ok": false, "error": { "code": "upstream_auth", "message": "……" } }
```

### intervals.icu 代理 / 聚合

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/athlete?refresh=1` | 运动员档案（白名单字段；**不返回** `icu_api_key`、邮箱等） |
| `GET` | `/api/activities?oldest=&newest=` | 已完成训练（规范化）；默认最近 30 天；单次范围 ≤ 400 天 |
| `GET` | `/api/wellness?oldest=&newest=` | 每日 wellness（CTL/ATL/TSB/rampRate/RHR/HRV/睡眠/体重等） |
| `GET` | `/api/events?oldest=&newest=` | 日历事件（计划、赛事、备注等）；默认今天起 30 天 |
| `GET` | `/api/day?date=&today=&refresh=1` | 日聚合：`athlete + activities + events + wellness + form + totals + planSource + coachPlan + mobilityPlans`。省略 `date` 时自动选今天或最近有数据的日期（30 天回看）。当日无 events 时 `planSource="coach"`，`totals.plannedLoad/completionPct` 按教练处方联动；有骑行活动时返回骑后拉伸处方 |
| `GET` | `/api/planning?days=90&today=&refresh=1` | 长线聚合：`series`（30/90/180 日 PMC）、`weekly`、`current`、`form`、`alerts`、`goalEvents`（未来 365 天）。`days` 支持 7–365 |

上游鉴权：`Authorization: Basic base64("API_KEY:" + api_key)`，Base URL 默认 `https://intervals.icu/api/v1`。请求带自定义 User-Agent，超时 22 秒；401/403、404、429、5xx、超时与网络错误分别映射为中文可读错误（`upstream_auth`、`upstream_not_found`、`rate_limited`、`upstream_error`、`upstream_timeout`、`upstream_unreachable` 等）。运动员档案缓存 180 秒，刷新 / 保存配置会绕过或清空缓存。除日历推送外，所有上游调用均为只读 GET。

### 连接与配置

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查 |
| `GET` | `/api/status` | 配置状态（`configured`、脱敏 Key、Athlete ID、API Base、配置错误） |
| `POST` | `/api/settings` | 更新配置并写入 `.env`；`api_key` 留空表示保持原 Key；支持 `clear_api_key: true`；`athlete_id`、`api_base` 可选 |
| `POST` | `/api/connection/test` | 用表单中的（或已保存的）凭据读取 `/athlete/{id}`，返回运动员摘要与延迟；不落盘、不改变当前配置 |

### 本地持久化

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/reviews/{date}` | 读取某日复盘（不存在时返回空结构与 `updatedAt: null`） |
| `PUT` | `/api/reviews/{date}` | 保存复盘；评分 1–5 或 `null`，每段文本 ≤ 4000 字符 |
| `DELETE` | `/api/reviews/{date}` | 删除某日复盘（204） |
| `GET` | `/api/goals` | 列出本地目标（按日期排序） |
| `POST` | `/api/goals` | 新建目标；返回 201 与完整目标 |
| `PUT` | `/api/goals/{id}` | 更新目标 |
| `DELETE` | `/api/goals/{id}` | 删除目标（204） |

### 本地教练（Coach Lab）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/coach?today=&refresh=1` | 教练总览：画像、有效 FTP、当前阶段与模型、动态输入/熔断/保护标志、今日处方（`focus`）、完整周一至周日周计划（`schedule`，默认下一训练周）、`weekStart/weekEnd/weekLabel`、周汇总、力量课、打卡、推送可用性、数据状态。上游未配置或失败时仍返回本地离线课表（`dataStatus` 说明）；失败不会抛 500 |
| `PUT` | `/api/coach/profile?today=` | 保存教练画像（FTP 覆盖、目标 FTP、赛事/持续提升、阶段模式、7 天可用分钟、可选 `cycleAnchorDate`）；校验后立即重新排课并返回完整教练总览（`saved: true`） |
| `PUT` | `/api/coach/strength/{date}` | 保存某日力量打卡：`{ routineId: "A" \| "B", completed: ["dead-bug", ...] }`；只接受对应 routine 的动作 ID；无效动作 422，不落盘 |
| `POST` | `/api/coach/push` | 推送骑行课程到 intervals.icu 日历。`{ scope: "today" \| "week", today, confirmed: true }`；未确认返回 400 `confirmation_required`；未配置/上游失败返回 503/上游错误；`week` 对应 `schedule`（默认下一周），`today` 对应 `focus`；自有课程重复推送按 `external_id` upsert 覆盖更新，非 BUILDUP 计划/比赛日/过去日期跳过；返回 `created`（含 `updated` 标记）/`updated`/`updatedCount`/`skipped`/`errors`/`message` |
| `GET` | `/coach-model` | 在线查看根目录 `COACH_MODEL.md`（纯文本） |

**日期校验**：所有日期参数必须是有效的 `YYYY-MM-DD`；非法日期返回 400 `invalid_date`；`oldest > newest` 或范围超限返回 400。

---

## 计算口径与容错

### 每日

- **实际负荷** = 当日所有活动 `icu_training_load` 的有效值之和；无有效值时显示 `--`。
- **计划负荷（日历模式）** = 当日事件 `load_target`（缺失时回落 `icu_training_load`）的有效值之和；`NOTE` 等无目标负荷事件不参与。
- **计划负荷（教练模式）**：当日无任何日历 events 时，使用教练当日处方的预计负荷：`Σ session.estTss`（骑行 + 力量估算 TSS）。休息日/目标赛事日为 0 → 显示 `--`。
- **完成率** = 实际负荷 ÷ 计划负荷 × 100%（计划负荷为 0 或缺失时显示 `--`，允许超过 100%）。日历模式与教练模式都使用同一实际负荷（当日全部活动负荷之和）。
- **骑后拉伸触发**：每一条骑行活动生成一份；基础必选 5 项；IF > 0.85 或「TSS ≥ 85 且名称/描述含阈值/间歇/爬坡/VO2 等关键词」→ 加小腿/比目鱼肌 + 足底；时长 > 2.5h → 加颈肩 + 胸椎旋转。长距离 Z2 即使 TSS 较高，也不会仅因 TSS 被误判为高强度。
- **训练时长**：活动优先 `moving_time`，缺失/为 0 时使用 `elapsed_time`；计划时长优先 `time_target`，缺失时使用事件 `moving_time`。
- **IF**：`icu_intensity` 视为百分比（如 86 → 0.86），若上游已给小数则直接保留。**标准化功率 NP**：优先 `icu_weighted_avg_watts`（Intervals 的加权平均功率），兼容 `icu_normalized_watts`；无功率数据的运动显示 `--`。
- **TSB**：优先读取 wellness 的 `form` / `tsb` 字段；否则用 `ctl − atl`。Ramp Rate 缺失时以当前 CTL 与 7 天前 CTL 的差值估算。
- **自动选日期**：回看最近 30 天，将「有训练、有 wellness、或事件开始/覆盖今天」的日期作为候选；今天有信号则选今天，否则选最近的候选日；若完全无数据则选今天。跨天事件按 `start_date_local <= day < end_date_local` 判断（Intervals 的 `end_date_local` 为排他边界）。
- 所有空字段在前端渲染为 `--`；数值格式化、时长、距离、配速、睡眠均有统一兜底。

### 长线目标

| 指标 | 当前值来源 | 进度估算 |
| --- | --- | --- |
| FTP | 运动员档案骑行设置 `ftp`，缺失时回落最近活动 `icu_ftp` | 当前值 ÷ 目标值 |
| 阈值配速 | 跑步设置 `threshold_pace`（m/s → 秒/km），缺失时回落最近活动 | 目标配速 ÷ 当前配速（越低越好；当前比目标快时 >100%） |
| CTL | 最新 wellness 的 `ctl` | 当前值 ÷ 目标值 |
| 每周训练时长 | 本周一至今天的活动时长合计 | 当前值 ÷ 目标值 |
| 每周训练负荷 | 本周一至今天的活动负荷合计 | 当前值 ÷ 目标值 |

- 进度百分比显示可为 >100%；进度条宽度封顶 100%。
- **本周**按周一至周日、当前只统计到「今天」；「较上周同期」对比上周一至上周同一天；「上周全周」独立展示完整上一周。
- **焦点目标**：最近一个设置了周负荷或周时长目标的本地未过期目标；用于「本周负荷」的完成率与来源提示。目标过期后不再自动作为焦点，但仍保留在列表中。
- **下一目标**：本地未过期目标与日历中未来 `RACE_*` / `TARGET` 事件合并，取日期最近者；同日期按 A/B/C 优先级、再本地目标优先。
- **日历中的未来赛事**：未来 365 天内的 `RACE_A/B/C` 与 `TARGET` 事件（自动列出，不需要手动录入）；本地目标与日历目标可以并存。
- 已过期的本地目标保留在列表底部并标记「目标日期已过去」，不会被自动删除。

### 教练模型与排课

完整规则、科学依据、边界与验收矩阵见 [COACH_MODEL.md](COACH_MODEL.md)；这里只列实现口径摘要：

| 主题 | 实现口径 |
| --- | --- |
| 有效 FTP | `ftpOverride ?? 运动员骑行 FTP ?? 最近活动 icu_ftp ?? 200 W（警告）`；所有瓦数 = `round(有效 FTP × %FTP / 100)` |
| 阶段自动识别 | 目标赛事 0–14 天 → Peak；3:1 第 4 周 → Recovery；CTL <35 → Base；目标 15–42 天 → Build；持续提升：第 1 周 Base，第 2–3 周 Build；赛后 48h 强制 Recovery |
| 模型切换 | Recovery → recovery；低 CTL 保护 → pyramidal（仅 Z2）；>10 小时/周 或 Build/Peak → polarized；否则 pyramidal |
| 质量课数量 | 按骑行日数：≥4 天 → 2 节；3 天 → 金字塔 2 节 / 极化 1 节；2 天 → 1 节；1 天 → 仅 Build 且 ≥45 分钟时 1 节；Peak → 1 节；Recovery / 低 CTL 保护 → 0。另受近期强度偏高（此前 7 天中高强度 >35% 或高强度 >20%）、睡眠 5–6h、熔断程度修正 |
| 课程长度 | 常规 100%；Peak 75%；Recovery 70%；低 CTL 保护 90%；按 5 分钟取整且不超过可用时间（最低 20 分钟）；质量课需 ≥45 分钟可用 |
| TSS 估算 | 每个 power block 用目标区间中点作为 IF：`Σ(分钟/60 × IF² × 100)`；力量固定估算约 10–11 |
| TTE | 第 1 周 3×12、第 2 周 2×20、第 3 周 1×40 @95–100% FTP；可用时间不足时保持组数、缩短单组 |
| 疲劳熔断 | 硬触发：TSB<-20、Ramp>+7、HRV≤近 7 天基线×0.80、RHR≥基线+7、昨日疲劳=5、睡眠<5h。严重（TSB<-25 / HRV+RHR / 疲劳5+睡眠<6h / ≥3 项）→ 今日休息 + 次日 Z1；否则今日 Z1 30–45 分钟。本周质量课目标 -2/-1 |
| 前瞻保护 | 从当前 CTL/ATL 按 `CTL += (TSS-C)/42`、`ATL += (TSS-A)/7` 投影；当日开始时预计 TSB < -25 → 恢复/休息，< -20 → Z2 |
| 3:1 Recovery | 第 4 周：全部 Z2、容量 70%、无质量课、保持 2 次力量；默认画像下总计划负荷约为常规周的 60–70% |
| 力量 | 一次训练 20–25 分钟（A 约 22、B 约 24），纯自重；每周 2 次，优先避开质量课、质量课前一天、赛前 2 天与比赛日、赛后 48 小时、以及疲劳熔断保护日；赛事周/候选不足时逐级回退到休息/低强度日并显示调整说明。打卡按日期保存 |
| 拉伸计时器 | 动作时长 45/60 秒；点击开始/停止；完成有轻提示音；切换日期/离页会停止计时器 |
| 周计划 / 今日处方 | 周计划固定周一→周日（7 天）；今天是周一时为本周，否则为下一周；今日处方取当前周的今天。周计划是周期目标结构，不叠加今日急性疲劳/睡眠/近期强度/前瞻修正；低 CTL 保护与 Recovery 仍生效。今日处方/当前周计划叠加全部实时保护。每日兜底：今天→今日处方；下一周→周计划；本周其它日期→当前周计划；更远→所选日期所在周静态计划 |
| 推送 | 仅骑行课；`WORKOUT`/`Ride`；`description` 为纯标准 Workout 文本；`load_target` + `time_target` + `tags` + 固定 `external_id=buildup_coach_YYYY-MM-DD`；`POST /athlete/{id}/events/bulk?upsert=true&upsertOnUid=false&updatePlanApplied=false`；自有课程 upsert 覆盖更新；非 BUILDUP 计划/比赛日/过去日期跳过；不覆盖用户自己的计划 |

### 推送协议与 Zwift 同步

- **批量 upsert**：`POST /api/v1/athlete/{id}/events/bulk?upsert=true&upsertOnUid=false&updatePlanApplied=false`，body 为 `EventEx[]`。`upsert=true` 按 `external_id` 更新自有事件（OpenAPI 标 `upsertOnUid` / `updatePlanApplied` 为必填，但 upsert 路径下前者被忽略）。
- **固定 external_id**：`buildup_coach_YYYY-MM-DD`；周中重排后再次推送会覆盖更新同一事件，不产生重复。
- **事件字段**：`category=WORKOUT`、`type=Ride`、`start_date_local=YYYY-MM-DDT00:00:00`、`name`、`description`、固定 `external_id`、`load_target`（整数 TSS）、`time_target`（秒）、`tags=["BUILDUP","coach"]`、`indoor=false`。
- **description 只放标准 Workout 文本**（无中文说明/prose），intervals.icu 会解析成结构化区间并同步到 Zwift。热身/冷身使用 `ramp`，主体使用区间；例如阈值课：

```
- 10m ramp 55-68% 85-95rpm

- 20m 95-100% 85-95rpm
- 4m 50-58% 80-90rpm
- 20m 95-100% 85-95rpm

- 6m ramp 58-50% 80-90rpm
```

- 组间歇按显式步骤展开而非 `Nx` 块：若用 `2x` 包裹“工作+恢复”，恢复段会在最后一组后重复一次，导致最后多出 4 分钟，与课表估算时长/TSS 不一致；当前实现优先精确匹配。若未来改用 `Nx`，需同步调整时长/TSS 估算。
- 冲突策略：已有新版 BUILDUP 自有事件（`buildup_coach_*`）→ 允许 upsert 更新；已有非 BUILDUP 计划（WORKOUT/RACE_*/TARGET）→ 跳过并在确认弹窗/结果中说明；旧版 BUILDUP 课程（`buildup-coach-*` / 仅 BUILDUP tag）→ 跳过并提示先清理，避免新旧重复；比赛日、休息日、已过去日期不推送；力量与拉伸永不推送。

**不构成医疗/训练处方**：模型阈值是可调的产品启发式；身体不适、疾病恢复期或伤病时请先咨询专业人士。

### 状态与风险（简单启发式，不构成训练/医疗建议）

| 条件 | 提示 |
| --- | --- |
| Ramp Rate > +8 | 负荷增长过快（danger） |
| Ramp Rate > +5 | 提升节奏偏快（warn） |
| Ramp Rate < −8 | 体能回落明显（info） |
| TSB < −30 | 深度疲劳（danger） |
| −30 ≤ TSB < −10 | 疲劳累积（warn） |
| −10 ≤ TSB ≤ +10 | 恢复与负荷平衡（good） |
| +10 < TSB ≤ +25 | 状态新鲜（good） |
| TSB > +25 | 减量较深 / 高度减量（info） |
| 距下一目标 ≤ 14 天 | 附加赛前减量提示；TSB < −10 时提示「赛前恢复不足」（warn） |

阈值集中在 `app/analytics.py`（`tsb_zone`、`build_tsb_form`、`build_alerts`）与 `static/js/goals.js`（赛前提示），可按个人情况调整。

---

## 验证

### 单元测试（44 项）

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

覆盖：

- `tests/test_core.py`（17 项）：运动员字段白名单与私密字段剔除、缺失字段兜底、活动字段换算、TSB 回退、事件优先级/目标判定、计划 vs 实际汇总、自动选日期规则、周统计、无 wellness 时的 planning 安全性、存储 CRUD、损坏 JSON 隔离与 UTF-8 BOM 兼容。
- `tests/test_coach.py`（27 项）：FTP 来源与瓦数换算、TTE 渐进、金字塔/极化/Peak/Recovery 阶段、周一→周日周计划与今日焦点、3:1 负荷比例、质量课/力量排布、低 CTL 保护、TSB=-25 疲劳熔断、近期强度修正、骑后拉伸触发与时长、力量动作内容、标准 Workout 推送载荷、教练存储生命周期。

### 教练 API / 边界数据测试（mock + TestClient，隔离环境）

```powershell
.\.venv\Scripts\python.exe scripts\coach_api_test.py
```

脚本在临时数据目录中启动独立 mock 与 FastAPI TestClient，不接触真实 `.env`、`data/` 或 intervals.icu 账户，覆盖：

- 周计划固定周一→周日；今天不是周一时周计划为下一周，`focus` 为今天；下一周日期的每日兜底复用周计划；
- 默认画像今日 Base / 金字塔；手动 Base 下的周计划为 Threshold + Sweet Spot / 2 次力量；目标 38 天 → Build / 极化；FTP 248 → 285 W 手动覆盖与瓦数重算；
- 每日复盘无日历事件时回退到今日处方，计划负荷与完成率联动，骑后拉伸动态触发；
- 力量打卡持久化与非法动作拒绝；
- 推送未确认 400、确认后批量写入 mock 日历、固定 `external_id`、纯 Workout 文本、重复推送覆盖更新且不重复、非 BUILDUP 冲突跳过且不覆盖、已推送日期的每日复盘优先展示日历；
- 3:1 第 4 周 Recovery（周计划无质量课、全 Z2、总负荷 60–70%）；
- 低 CTL 保护（CTL 22 / TSB -17 → 无质量课、Z2 + 2 次力量）；
- 疲劳熔断边界（TSB=-25、Ramp=7.5、HRV/RHR/睡眠异常 → 今日休息/恢复、熔断告警；周计划保持完整目标结构）；
- 未配置 API Key 时本地离线排课、默认 200 W 警告、推送友好 503。

### 端到端冒烟测试（对运行中实例）

先启动一个实例（真实配置或演示模式均可），再运行：

```powershell
.\.venv\Scripts\python.exe scripts\smoke_test.py --base-url http://127.0.0.1:8000
```

脚本会验证静态资源、健康检查、错误封装、配置状态与脱敏、本地复盘和目标 CRUD；有 API Key 时进一步验证 athlete/activities/wellness/events/day/planning、教练总览、无事件时的教练兜底、推送必须确认、非法力量动作不写入；未配置 Key 时验证 `/api/day`、`/api/planning`、`/api/athlete` 返回友好的 503，同时教练中心仍能离线排课。测试用的复盘（2099-12-31）与目标会在结束时删除，不会留下数据；推送只测试「未确认」和「未配置」路径，不写真实账户。

### 本次交付实际验证记录

- **直连模式 CORS 实测（真实账户，只读）**：`OPTIONS` / `GET` 带 `Origin: null` + Basic Auth 访问 `https://intervals.icu/api/v1/athlete/0` → 200（`access-control-allow-origin: null`）；`OPTIONS /athlete/0/events/bulk` → 200；`GET /events` → 200。仅做读取，未向真实账户写入。
- **纯前端直连 `index.html`（Playwright + 系统 Chrome，`file://`）**：
  - 无 Key 首次打开自动弹出设置；填写真实 Key 后读取真实数据，`day`/`planning`/`coach` 与本地服务的同源计算关键字段一致（教练 FTP、阶段/模型、周课表、负荷、当前 CTL/ATL/TSB 等；`coach` 对象比较为 `True`）。
  - 错误 Key → 上游 401 → 自动重新打开设置并显示明确错误；改为正确 Key 后恢复同步。
  - 直连页面的网络请求只出现 `intervals.icu` 与 `cdn.jsdelivr.net`（Pyodide）；无本地 `/api/...` 请求；构建后的根 `index.html` 中不再包含服务端 `api.js` 的 `/api/*` 调用。
  - 本地复盘自动保存并刷新后保留；日期前后切换；显式日期（下周、未来静态周）走教练兜底；长线目标创建/更新/列表 + PMC 图表；力量打卡、画像保存/重排均正常。
  - 推送只对 mock：确认弹窗 → `POST .../events/bulk?upsert=true...` 写入 5 节；重推 5 节为覆盖更新、`external_id` 不重复；真实账户读取到的旧版课程被标记为不可推送（跳过并提示先清理）。
  - 备份导出：包含 reviews/goals/coachProfile/strengthCheckins/pushedEvents/weeklyPlan/dynamicState，**不含 API Key**；在新浏览器上下文导入后全部恢复，刷新后仍存在。另用本机真实数据生成 `BUILDUP-backup.json` 并导入验证成功。
  - 390px 移动端无横向溢出；控制台无错误。
- **服务模式回归**：`static/index.html` 通过 import map 加载 `api.js`；设置/直连备份区保持隐藏；请求仅走本地 `/api/*`；无 Pyodide/CDN 请求；控制台无错误。单元测试 44 项、教练 API 82 项、真实/运行实例 smoke 44 项通过。
- **单元测试**：44 项全部通过（原有 17 + 教练 27）。
- **教练 API / 边界测试**：`scripts/coach_api_test.py` **82 项通过**，覆盖周一→周日周计划与今日焦点、下一周每日兜底、手动 Base 金字塔 / 38 天 Build 极化、FTP 248→285 W、力量打卡、批量 upsert 推送、固定 `external_id`、纯 Workout 文本、重复推送更新不重复、非 BUILDUP 冲突跳过、旧版 BUILDUP 课程跳过不重复、3:1 减量、低 CTL 保护、TSB=-25 熔断与离线模式。
- **冒烟测试**（演示 / 临时实例，不写真实账户）：连接 mock intervals.icu 的实例 **44 项通过**；无 Key 实例 **32 项通过**。
- **真实浏览器（Playwright + 系统 Chrome，headless）走查**：
  - 教练中心：整周课表 7 天且为周一→周日（本次 12.28–01.03「下周」），今日处方仍为 12.25；模型/负载、2 次力量、画像表单与推送按钮正常；控制台无错误。
  - 推送确认弹窗列出 5 节骑行课与固定 `external_id`；确认后 mock 日历写入 5 节；再次打开确认弹窗显示「将覆盖更新已有课表」，确认后更新 5 节且不新增重复事件；日历卡片徽标由「日历已有安排」变为「已推送」；已推送日期的 `/api/day` 自动切为 `calendar` 计划。
  - Slate Dark：浏览器计算值核对 `--bg #0f172a`、`--panel #1e293b`、`--line #334155`、`--text #e2e8f0`、`--muted #94a3b8`、`--volt #38bdf8`、`--good #34d399`、`--amber #fbbf24`、`--coral #f87171`；卡片实际背景 `rgb(30,41,59)`、边框 `rgb(51,65,85)`。
  - 响应式：1440 / 1280 / 1024 / 768 / 390 / 360 宽度下每日复盘、长线目标、教练中心横向溢出均为 0；390 移动端三 Tab 与整周课表正常；无 JS 控制台异常。
  - 每日复盘无日历事件时展示教练处方与骑后拉伸；疲劳/低 CTL/3:1 边界由 API 测试与 mock 场景覆盖（本次未重复做浏览器边界走查）。
- 截图已按 Slate Dark 主题全部重拍（含 `daily-setup`、`daily-error` 的三 Tab 状态）。测试实例、mock 数据与临时配置均已清理。**本机开发环境存在真实 intervals.icu 连接配置（Key 不进入仓库）；本轮正式服务只做只读读取，没有向真实账户新增推送、创建或修改任何日历事件、活动、wellness 或已有计划**——所有写入/推送验证均在 mock 中完成。**需要披露的既有状态**：真实库 `data/coach.json` 中已存在 3 条旧格式（`buildup-coach-*`）推送记录（时间戳早于本轮改造），真实 intervals.icu 日历中也存在对应的 3 个旧版 BUILDUP「低 CTL 保护」课程；本轮没有创建、删除或修改它们，也不会用新 `external_id` 重复创建（新版推送会跳过旧格式日期并提示先清理）。正式服务在 `http://127.0.0.1:8000` 运行并已连接该账户；如需从零开始，清空 `.env` 的 `INTERVALS_API_KEY` 后重启即可进入「配置连接」与离线教练模式。截图使用演示模式数据生成并保存在 `docs/screenshots/`，不代表任何真实账户。

> 说明：本仓库没有引入测试框架依赖——单元测试用标准库 `unittest`，冒烟测试用已安装的 `httpx`；浏览器走查为本次开发验证步骤，未作为 CI 脚本提交。

---

## 安全与隐私

- **服务模式 API Key 不进入前端**：页面与 `/api/status` 只拿到脱敏串；Key 仅在后端读取 `.env` / 进程环境变量，用于向 intervals.icu 发送 Basic Auth。
- **直连模式 API Key 保存在浏览器**：根 `index.html` 使用 `localStorage` 保存 Key，并由浏览器直接向 intervals.icu 发送 Basic Auth。浏览器扩展、共享电脑或其他能读取该浏览器配置/用户目录的人可能取得 Key；请只在可信设备使用，并注意备份文件与浏览器数据的保管。直连模式不经过本地后端，也不会把 Key 上传到其他服务器。
- **上游响应白名单**：`GET /athlete/{id}` 的响应包含 API Key 本身及邮箱等私密字段；`normalize.py` 只保留所需的少量字段，返回前剔除全部未列入白名单的内容。测试中专门验证了 `icu_api_key`、邮箱不会出现在接口响应中。
- **写入范围严格受限**：除 `POST /api/coach/push` 外，所有 intervals.icu 调用都是只读 GET。推送仅在用户二次确认后批量创建/更新 `WORKOUT / Ride` 日历事件；通过固定 `external_id` 仅更新 BUILDUP 自有课程，不修改/删除用户已有计划、赛事、活动或 wellness；同一天已有非 BUILDUP 计划时跳过。测试绝不向真实账户写入，推送路径只对 mock 验证。
- **模型本地运行**：教练排课、力量/拉伸处方、疲劳熔断与周计划全部在 `app/coach.py` 中确定性计算，不调用任何外部大模型或付费 API；规则与阈值公开在 [COACH_MODEL.md](COACH_MODEL.md)。没有隐藏遥测或云端推理。
- **本地服务**：默认只绑定 `127.0.0.1`，没有登录/多用户隔离；请不要直接暴露到公网或不可信局域网。若要局域网使用请自行增加反向代理与访问控制。
- **CORS**：服务模式不启用跨域，前端与 API 同源（`http://localhost:8000`），避免任意网页调用本地代理。直连模式由浏览器直接请求 intervals.icu；已实测 `Origin: null` 下的 CORS 允许 `Authorization` 与批量 POST（读取与推送）。不要将 API Base 指向不受信任的跨域端点，否则 Key 会发送给该端点。
- **`data/`、`.env` 与本地备份**：均为本地明文；`.gitignore` 已忽略真实 `.env`、`data/*.json`、`data/demo/` 与 `BUILDUP-backup*.json`。服务模式下教练画像、力量打卡与已推送记录保存在本机 `data/coach.json`；直连模式保存在浏览器 `localStorage`。`.env.example` 是空 Key 模板，真实 `.env`、含个人数据的 `BUILDUP-backup.json` 与含真实数据的旧快照请勿提交或分享。
- **安全响应头**：`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Permissions-Policy`；API 响应 `Cache-Control: no-store`。
- **无遥测**：服务模式下 Chart.js、字体、样式与脚本全部由本地提供，除 intervals.icu 外不向第三方发起请求。直连模式的本地 JS/CSS/字体/模型源码全部内联，仅首次运行时从 jsDelivr/fastly CDN 加载 Pyodide（WebAssembly Python），并直接访问 intervals.icu；不向其他第三方发送数据。

---

## 已知限制与后续可扩展

- **写入仅限日历推送**：BUILDUP 不修改 intervals.icu 的已有计划、赛事、wellness 或活动，也不支持在应用内删除/编辑已推送的日历事件；只写/更新带 BUILDUP 固定 `external_id` 的自有骑行课程，非 BUILDUP 计划会跳过。周中重排后需要再次点击推送（覆盖更新）才会更新日历；目标与复盘仍只保存在本地。
- **旧版推送兼容**：v1.1 写入的 `buildup-coach-*` 或仅带 `BUILDUP` tag 的课程无法被新版 `external_id` upsert 匹配；新版会跳过这些日期并提示先清理，避免同一天出现新旧两份课表。
- **直连模式依赖网络与浏览器存储**：实时读取、重排与推送需要能访问 intervals.icu 与 Pyodide CDN（首次加载约 12 MB，之后浏览器缓存）；完全离线不能重新读取数据。API Key、复盘、目标、画像、打卡、周课表与动态状态只保存在当前浏览器 `localStorage`，换浏览器/清缓存会丢失；必须用「导出备份 (JSON)」迁移。API Key 为浏览器端明文存储，共享设备请谨慎；如需重新生成备份/换用其它设备，导入后重新填写 Key。
- **无后台常驻同步**：数据在打开页面 / 刷新 / 切换范围时拉取；没有本地长周期数据库缓存（仅运动员档案 180 秒内存缓存）。适合作为每日打开的工作台，而非长期数据仓库。
- **字段差异**：不同运动类型、设备与 Strava 来源可能缺少功率、心率、距离、RPE 或负荷；缺失字段统一显示 `--`，部分汇总会显示「无数据」而非 0。
- **自动选日期**：只回看 30 天；如果你希望默认永远停在今天，可以修改 `app/main.py` 的 `DAY_LOOKBACK_DAYS` 与 `static/js/daily.js` 的加载逻辑。
- **赛前提示 / 风险阈值** 是简单的经验规则，不构成医疗或训练处方；身体不适时请咨询专业人士。
- **教练模型是启发式，不是医学/生理测量**：3:1 周期以画像锚点为起点，不会自动检测你的历史训练周；周计划固定周一→周日并保证 2 次力量（下一周计划全部是未来日期）；今日处方才叠加实时熔断；HRV/RHR 基线只用此前最多 7 天有效值（至少 3 天），睡眠不足与疾病/受伤恢复仍需人工判断；目标赛事日不会被疲劳熔断自动取消，只给出风险提示。
- **力量/拉伸为通用模板**：无器械力量作为骑行之外的 20–25 分钟附加模块，不占用可用骑行分钟数；动作不替代专业 bike fit、康复或医疗评估。出现疼痛、眩晕、胸闷等情况请立即停止并咨询专业人士。
- **每日兜底的范围**：无日历 events 时，今天用今日处方；下一周日期用周计划；本周其它日期用当前周计划；更远或用日期选择器查看的其它日期使用同一模型的静态周计划，不套用今日实时 HRV/TSB 熔断。未配置 API Key 时每日复盘仍不展示训练推荐（没有实际训练数据），但教练中心可离线排课。
- **多用户 / 鉴权** 未实现；一个实例对应一个 intervals.icu 账户。需要多用户时可在外层加认证与独立数据目录。
- **预览截图** 来自虚构的 mock 数据；实际界面会按你的真实数据与字段完整度呈现。

---

## 第三方组件

- [Chart.js](https://www.chartjs.org/) v4.4.7 — MIT
- [Barlow Condensed](https://fonts.google.com/specimen/Barlow+Condensed) / [Manrope](https://fonts.google.com/specimen/Manrope) — SIL Open Font License 1.1（仅打包 Latin 子集，中文使用系统中文字体）

许可证全文与来源见 `static/vendor/LICENSE-Chart.js.md`、`static/fonts/OFL-*.txt` 与 `THIRD_PARTY_NOTICES.md`。
