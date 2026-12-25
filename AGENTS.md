# AGENTS.md

> 跨会话上下文索引。新开对话先读本文件，按需再读目标文件；每次改动后覆盖更新“当前状态”，并在第 6 节追加一条变更记录（保留最近 10 条）。

## 1. 项目概览

- **项目**：BUILDUP v1.2.0 · 本地训练复盘与教练台。
- **GitHub**：<https://github.com/bigfere/ftp_builder>（public · `main`；已含 MIT LICENSE；`.env`、`data/*.json`、`.env.*`（`.env.example` 除外）、`.venv`、`.tmp*` 已被忽略）。
- **目标**：本地优先的 intervals.icu 训练工作台：每日复盘、长线目标/PMC、本地确定性自行车 FTP 教练（周一–周日整周计划、今日处方、力量打卡、骑后拉伸、批量 upsert 推送日历并同步 Zwift）。
- **技术栈**：Python 3.10+（3.14.6 验证）/ FastAPI + httpx + Pydantic；原生 HTML/CSS/ES Modules，无构建；Chart.js 4.4.7 与 Barlow Condensed/Manrope 本地化；JSON 原子存储。
- **启动**：`.\.venv\Scripts\python.exe run.py --port 8000` → `http://127.0.0.1:8000`（当前正式服务运行中，连接真实账户；只读使用）。
- **离线单文件**：`BUILDUP.html`（根目录，gitignore）可直接双击打开，无需服务；由 `scripts/export_standalone.py` 从运行中的服务导出，`static/js/standalone-shim.js` 拦截 `/api/*`。含当前账户数据时切勿提交/分享；本地复盘/目标/力量打卡写入浏览器 `localStorage`，实时同步、画像重算、推送与设置修改需本地服务。
- **演示**：`.\.venv\Scripts\python.exe scripts\demo.py --port 8010 --mock-port 8766 --scenario normal|coach|fatigue|lowctl`；演示数据隔离在 `data/demo/` 与 `.env.demo`。
- **测试**：`python -m unittest discover -s tests`（44 项）；`python scripts/coach_api_test.py`（82 项，隔离 mock+TestClient+临时目录）；`python scripts/smoke_test.py --base-url ...`（运行实例；本次连接 mock 44 项、无 Key 32 项通过）。
- **模型文档**：`COACH_MODEL.md`（v1.1）；应用内 `/coach-model` 可读；README 有完整说明与截图。

## 2. 目录与关键文件地图

- `run.py`：uvicorn 启动入口（`--host/--port/--reload`）。
- `app/main.py`：FastAPI 路由与聚合：day/planning/coach/profile/strength/push/coach-model、错误处理、静态托管。
- `app/config.py`：`.env`/环境读取、脱敏状态、配置写回。
- `app/intervals.py`：intervals.icu 异步客户端（Basic Auth、缓存、错误映射、GET、单事件 POST、`bulk_create_events`）。
- `app/normalize.py`：上游字段白名单与空值兜底；事件归一化含 `externalId`、`uid`、`tags`。
- `app/analytics.py`：日汇总、PMC、周统计、TSB/风险、自动选日期。
- `app/coach.py`：纯本地教练模型：画像、阶段/模型、周一–周日周计划、今日处方、疲劳/低 CTL/前瞻保护、3:1、力量库、拉伸库、标准 Workout 文本与日历事件载荷。
- `app/coach_service.py`：教练数据读取、双轨计划（周计划+今日处方）、画像/打卡、批量推送（upsert/冲突）、每日复盘教练兜底、离线降级。
- `app/storage.py`：`LocalStore`（reviews/goals/coach 原子写入、损坏隔离、线程锁）。
- `app/models.py`：Pydantic 请求模型（设置、复盘、目标、教练画像/打卡/推送）。
- `app/errors.py`：统一 `AppError`。
- `static/index.html`：应用外壳、SVG sprite、侧边栏/移动导航、三视图、设置/目标/推送/确认弹窗；品牌标记已改青蓝/深色。
- `static/css/styles.css`：完整 Slate Dark 设计系统与响应式。
- `static/js/app.js`：外壳状态/导航/设置/Toast/弹窗；挂载 daily/goals/coach 控制器。
- `static/js/api.js`：fetch 封装与错误；教练 API 方法。
- `static/js/daily.js`：每日复盘、计划/实际、恢复、复盘自动保存、教练兜底（今日/下周/静态周）、骑后拉伸计时器。
- `static/js/goals.js`：长线目标、PMC、周负荷、风险。
- `static/js/coach.js`：教练中心控制器（画像表单、整周课表、今日处方、力量打卡、动态推送确认）。
- `static/js/coach-ui.js`：课程结构、教练卡片、徽标共享渲染。
- `static/js/standalone-shim.js`：离线快照 `/api/*` 拦截、localStorage 复盘/目标/打卡、静态模式提示与只读限制。
- `static/js/charts.js`：Chart.js PMC；Slate Dark 配色（CTL 青蓝、ATL 珊瑚、TSB 绿）。
- `static/js/utils.js` / `static/js/markdown.js`：格式化、日期、运动类型、复盘 Markdown。
- `scripts/mock_intervals.py`：mock intervals.icu（动态数据、POST `/events` 与 `/events/bulk?upsert=`、场景 `normal/coach/fatigue/lowctl`）。
- `scripts/demo.py`：一键启动 mock + app 演示；`--scenario` 透传。
- `scripts/smoke_test.py`：运行实例端到端冒烟（不写真实账户）。
- `scripts/export_standalone.py`：从运行中的 BUILDUP 导出单文件离线快照 `BUILDUP.html`（内联 CSS/字体/Chart.js/前端 bundle/快照数据，需要 Node/esbuild）。
- `scripts/coach_api_test.py`：隔离环境的教练 API/边界测试（82 项）。
- `tests/test_core.py`：原核心 17 项；`tests/test_coach.py`：教练 27 项。
- `data/`：`reviews.json`、`goals.json`、`coach.json`（真实数据，勿误删）；`data/demo/` 为演示隔离。
- `BUILDUP.html`：本地离线快照（gitignore；含真实账户数据；打开即用）。
- `docs/screenshots/`：README 截图（已全部更新为 Slate Dark / 三 Tab / 整周课表）；`COACH_MODEL.md`、`README.md`、`THIRD_PARTY_NOTICES.md`、`AGENTS.md`。

## 3. 核心接口与数据结构

### 后端 API（当前）

- `GET /api/health`、`GET /api/status`、`POST /api/settings`、`POST /api/connection/test`。
- `GET /api/athlete|activities|wellness|events`、`GET /api/day?date=&today=&refresh=`、`GET /api/planning?days=&today=&refresh=`。
- `GET/PUT/DELETE /api/reviews/{date}`；`GET/POST/PUT/DELETE /api/goals`。
- `GET /api/coach?today=&refresh=`：`focus`（今日处方）、`schedule`（周一→周日周计划，默认下一训练周；今天为周一时为本周）、`weekStart/weekEnd/weekLabel`、`weekly`（含 `phaseKey/modelKey/isUpcoming`）、`strengthSessions`、`push`、`dataStatus`、`meta`；离线仍返回本地计划。
- `PUT /api/coach/profile?today=`：`ftpOverride`、`targetFtp`、`targetEventDate`、`targetEventName`、`phaseMode(auto|manual)`、`manualPhase`、`availability[7]`（周一→周日，0 或 20–360 分钟）、可选 `cycleAnchorDate`；返回完整总览 + `saved:true`。
- `PUT /api/coach/strength/{date}`：`{routineId:"A"|"B", completed:[exerciseId...]}`；非法动作 422 且不落盘。
- `POST /api/coach/push`：`{scope:"today"|"week", today?, confirmed:true}`；`today` 推 `focus`，`week` 推 `schedule`；返回 `created`（全部写入记录，含 `updated` 标记）/`updated`/`updatedCount`/`skipped`/`errors`/`message`/`weekStart`/`weekEnd`/`weekLabel`；未确认 400，未配置/上游失败 503/上游错误。
- `GET /coach-model`：纯文本 `COACH_MODEL.md`。
- `/api/day`：`planSource`（calendar/coach/none）、`coachPlan`（无 events 时：今天=今日处方；下一周=周计划；本周其它日期=当前周计划；更远=静态周计划）、`mobilityPlans`；无 events 时按教练当日负荷联动 `totals.plannedLoad/completionPct`。
- 错误统一 `{ok:false,error:{code,message}}`；日期参数 `YYYY-MM-DD`。

### intervals.icu 约定

- 鉴权：`Authorization: Basic base64("API_KEY:" + api_key)`；默认 Base `https://intervals.icu/api/v1`；凭据只读后端，前端仅见脱敏串。
- **推送实现**：`POST /athlete/{id}/events/bulk?upsert=true&upsertOnUid=false&updatePlanApplied=false`；body 为 `EventEx[]`。`upsert=true` 按 `external_id` 更新同一应用创建的已有事件（OpenAPI 标 `upsertOnUid`/`updatePlanApplied` 为必填；upsert 路径下前者被忽略）。
- 固定 `external_id = buildup_coach_YYYY-MM-DD`；重新推送/周中重排后重推覆盖更新，不重复。
- 事件字段：`category:"WORKOUT"`、`start_date_local:"YYYY-MM-DDT00:00:00"`、`type:"Ride"`、`name`、`description`、固定 `external_id`、`load_target`、`time_target`、`tags:["BUILDUP","coach"]`、`indoor:false`；不写 `end_date_local`。
- **`description` 只能是标准 Workout 文本**：`- 10m ramp 55-68% 85-95rpm`、`- 20m 95-100% 85-95rpm`、`- 4m 50-58% 80-90rpm`、空行分段；不得含中文/prose。组间恢复按显式步骤展开（优先精确匹配课时/TSS，而非 `Nx`；若用 `Nx` 需同步修正估算）。Zwift 可解析并同步。
- 冲突：新版自有事件（`buildup_coach_*`）允许 upsert 更新；已有非 BUILDUP 计划（WORKOUT/RACE_*/TARGET）跳过并说明；旧版（`buildup-coach-*` / 仅 BUILDUP tag）跳过并提示先清理，绝不重复创建；比赛日/休息日/已过去日期不推送；只推骑行课。
- 运动员缓存 180 秒；刷新/保存配置绕过；错误映射 `upstream_auth/not_found/rate_limited/timeout/unreachable/...`。

### 本地持久化 JSON

- `data/reviews.json`：`{version, reviews:{date:{ratings:{rpe,fatigue,mood},highlights,issues,adjustments,createdAt,updatedAt}}}`。
- `data/goals.json`：`{version, goals:[{id,name,eventDate,priority,targetFtp,targetPaceSecs,targetCtl,weeklyHours,weeklyLoad,notes,createdAt,updatedAt}]}`。
- `data/coach.json`：`{version, profile:{ftpOverride,targetFtp,targetEventDate,targetEventName,phaseMode,manualPhase,availability[7],cycleAnchorDate,createdAt,updatedAt}, strengthCheckins:{date:{routineId,completed[],updatedAt}}, pushedEvents:[{date,eventId,name,estTss,sessionType,pushedAt,externalId,updated,weekStart,weekEnd,weekLabel,scope}]}`。
- 写入原子替换；损坏文件隔离为 `*.corrupt-*.bak`；`coach.json` 保存画像不清空打卡/推送历史。`pushedEvents` 仅作审计/界面状态，不再阻止重推。

## 4. UI 与业务硬性约束

### 配色（已落地）

- Slate Dark：页面 `#0f172a`、卡片 `#1e293b`、边框 `#334155`、主文字 `#e2e8f0`、次要 `#94a3b8`、主强调 `#38bdf8`（`--volt` 已映射青蓝）。
- 状态：good `#34d399` / bg `rgba(52,211,153,.12)`；warn `#fbbf24` / bg `rgba(251,191,36,.12)`；danger `#f87171` / bg `rgba(248,113,113,.12)`；状态标签一律半透明底/边框 + 柔和文字，禁止亮底黑字。`btn--primary` 为青蓝主按钮（深色字），其余控件保持半透明；成功/保存/连接/完成态使用绿色。
- 不允许回退到纯黑底、纯白字、荧光黄绿/亮黄（旧 `--volt:#d8ff52`、`rgba(216,255,82,...)` 等已清除）；改色必须同步 CSS、Chart.js、favicon、品牌标记、`theme-color`、README 与截图。
- 视觉：桌面侧边栏 01 每日复盘 / 02 长线目标 / 03 教练中心；移动端三 Tab；390/360 无横向溢出；`prefers-reduced-motion` 保留。

### 教练模型与周计划（已落地）

- 有效 FTP：`ftpOverride ?? athlete.ftp ?? 最近活动 icu_ftp ?? 200 W（警告）`；瓦数 `round(FTP×%FTP/100)`。
- 阶段：目标赛事 0–14 天 Peak；3:1 第 4 周 Recovery（优先于 Base/Build，低于 Peak）；CTL<35 → Base；目标 15–42 天 Build；持续提升第 1 周 Base、第 2–3 周 Build；赛后 48h Recovery。
- 模型：Recovery→recovery；低 CTL 保护→pyramidal（仅 Z2）；`>10h/周` 或 Build/Peak→polarized；否则 pyramidal。Pyramidal 质量课 Threshold+Sweet Spot；Polarized Threshold+VO2max。
- TTE：第 1/2/3 周 `3×12 → 2×20 → 1×40` @95–100% FTP。
- 熔断：TSB<-20、Ramp>+7、HRV≤基线×0.80、RHR≥基线+7、昨日疲劳=5、睡眠<5h；严重→今日休息+次日恢复，否则今日 Z1；质量课 -2/-1；5–6h 睡眠软触发。
- 低 CTL：`CTL<25 且 TSB<-15` → Q=0、Z2（0.90）+ 2 次力量。
- 3:1 Recovery：全 Z2、容量 70%、Q=0、力量 2；总负荷约常规 60–70%。
- 力量：固定 A/B 无器械 routine（20–25min，各≥6 动作，含死虫/鸟狗/平板/臀桥等；cues 含骨盆中立/呼吸）；周计划恰好 2 次；避开质量课及其前一天、比赛日/赛前2天/赛后48h；候选不足逐级回退并说明。打卡持久化。
- 骑后拉伸：每条骑行活动生成 10–15min；基础 5 项；IF>0.85 或 TSS≥85+高强度关键词 → 小腿/足底；>2.5h → 颈肩/胸椎；45/60s 计时器。
- **周计划双轨**：`schedule` 固定周一→周日 7 天，默认“即将到来的训练周”（今天周一=本周；否则下周）；`focus` 为今天，取当前周计划的今天。周计划是周期目标结构，不叠加今日急性疲劳/睡眠/近期强度/前瞻 TSB（低 CTL 保护与 Recovery 仍生效）；今日处方/当前周计划叠加全部实时保护。今天为周一时周计划=当前周并叠加实时保护。
- **每日兜底**：无 events 时今天→今日处方；下一周日期→周计划；本周其它日期→当前周计划；更远→所选日期所在周静态计划。
- **离线快照**：`BUILDUP.html` 内嵌当前/指定快照日 ± 范围（默认 45 天前–21 天后，67 天）的 `/api/day`、reviews、goals、planning 30/90/180、coach、status（脱敏）与模型文档；不发起任何网络请求。复盘/目标/力量打卡走 localStorage（键 `buildup.static.v1`）；画像/推送/设置/连接测试返回明确静态只读错误，推送按钮禁用；日期导航只在快照范围内可用，打开日期晚于快照时「回到今天」回落到快照日。重建需服务运行。
- **推送 UI**：确认弹窗含日期范围、课程、固定 `external_id`、将写入/覆盖更新/跳过原因；周按钮按 `weekLabel` 显示「推送本周计划」或「推送下周计划」；确认后 toast 显示数量/覆盖更新；推送后刷新；只推骑行课。旧版 BUILDUP 课程在周计划中显示「旧版教练课」徽标并被标记为不可推送。
- **周中重排**：重新生成周计划后用固定 `external_id` 再次推送即覆盖更新；已有非 BUILDUP 计划不覆盖；日历中自有课程允许 `hasCoachEvent`/`willUpdate`，徽标「已推送」。

### 执行约束

- **禁止使用子代理**（subagent / workflow / Agent Teams）；全程主会话单线程。
- 模型逻辑本地确定性计算，不调用外部大模型/付费 API；规则与阈值写回 `COACH_MODEL.md`。
- **真实账户保护**：本机 `.env` 可能配置真实 intervals.icu Key；不得打印/泄露 Key；不得向真实账户执行写入/推送测试。写入、push、边界场景只用 mock/临时 `BUILDUP_DATA_DIR`/`BUILDUP_ENV_FILE`。**既有真实状态**：真实库 `data/coach.json` 已有 3 条旧格式（`buildup-coach-*`）推送记录，真实日历已有对应 3 个旧版 BUILDUP 课程（记录时间戳早于本轮）；本轮未创建/删除/修改它们，也不会自动清理；不要用真实账户做推送验证，除非用户明确授权。新版推送会跳过旧格式日期，不会重复创建。
- 保留 `data/reviews.json`、`data/goals.json`、`data/coach.json` 既有内容；不要清空真实数据（测试中 `goals.json` 的 corrupt 警告来自临时目录测试，不是真实数据）。
- 不破坏原每日复盘/长线目标/设置/复盘自动保存；每次改动后更新 `AGENTS.md`。

## 5. 已知问题与待办

- 当前无阻塞性 TODO；本次改造已完成。后续可选：周计划“本周含今天”的切换/历史周浏览；Workout 采用 `Nx` 时同步调整时长/TSS；推送失败时逐事件回滚/重试；删除已推送课程；多用户/鉴权。
- 周计划为下一训练周时，今日处方与周计划可以处于不同阶段/模型（页面分别标注「今天」「下周」），这是设计行为；如需同一视图的“本周剩余”，需新增周切换并重做调度/推送/测试。
- Workout 组间歇当前用显式步骤而非 `Nx`；若用户明确要求描述中出现 `Nx`，必须同时修正课时/TSS 与 Zwift 最后一组恢复语义。
- 周中重排只更新周计划；已推送过的旧课程若用户手动在 intervals.icu 修改/删除，本地 `pushedEvents` 仍保留历史记录（仅审计），实际以日历 `external_id` 为准。
- 真实账户既有 3 个旧版 BUILDUP 课程和本地 3 条旧记录（具体日期见真实日历），无法被新版 upsert 匹配；需用户在 intervals.icu 手动删除旧事件后，才能用新版推送这些日期。正式服务只读，不要用于 push 测试。
- 真实账户初始服务可能触发低 CTL/疲劳保护；正式服务不要用于 push 测试。
- 截图使用演示 mock 数据（运动员「林澈」虚构）；真实账户数据不会出现在截图。
- 离线快照是冻结视图：不自动刷新，不含实时同步/画像重算/日历推送；本地编辑保存在当前浏览器与该文件路径，换浏览器/移动文件不共享；`BUILDUP.html` 含真实数据时仅限本机使用，已 gitignore。
- 通过 API 可改 `cycleAnchorDate`（UI 不暴露）；`targetEventDate` 过期后不自动清除。

## 6. 变更日志（最近 10 次）

- `[2026-12-25]` 新增离线单文件快照：`scripts/export_standalone.py` 导出 `BUILDUP.html`（约 1.36 MiB，内联字体/Chart.js/前端 bundle/67 天数据）；`static/js/standalone-shim.js` 拦截 `/api/*`，支持本地复盘/目标/力量打卡、禁用画像重算/推送/设置；Chrome `file://` 验证自动保存与刷新持久化、目标 CRUD、PMC 图表、整周课表、日期导航、移动端无溢出、无网络请求与无控制台错误；`BUILDUP.html` 已加入 `.gitignore`。涉及 `scripts/export_standalone.py`、`static/js/standalone-shim.js`、`.gitignore`、`README.md`、`AGENTS.md`。
- `[2026-12-25]` 初始化本地 Git 仓库并推送至 GitHub `bigfere/ftp_builder`（`main`，保留远端初始 MIT LICENSE）；公开文档已去除真实账户名与具体旧课程日期；确认 `.env`、真实 `data/*.json`、`.venv`、临时文件未入库。验证：远端 HEAD `47d6965`（首次推送）、GitHub 页面 HTTP 200、跟踪树无敏感文件。
- `[2026-12-25]` v1.2.0：Slate Dark 全站配色（CSS tokens/硬编码色、Chart.js、favicon、品牌、theme-color、README/截图）；周一–周日周计划（默认下一训练周）+ 独立今日处方/每日兜底；批量推送 `/events/bulk?upsert=true`、固定 `buildup_coach_`、纯标准 Workout 描述、非 BUILDUP 冲突跳过、旧版课程跳过防重复、重推覆盖更新、mock 支持；测试与文档更新。涉及 `app/coach.py`、`app/coach_service.py`、`app/intervals.py`、`app/normalize.py`、`scripts/mock_intervals.py`、`scripts/coach_api_test.py`、`scripts/smoke_test.py`、`tests/test_coach.py`、`static/css/styles.css`、`static/js/charts.js`、`static/js/coach.js`、`static/index.html`、`static/favicon.svg`、`COACH_MODEL.md`、`README.md`、`docs/screenshots/*`、`AGENTS.md`。验证：单元 44、API 82、smoke 44/32、浏览器配色/推送/覆盖/响应式全通过；真实账户既有 3 条旧格式推送记录未被本轮修改，本轮无真实写入。
- `[2026-12-25]` 初始化 AGENTS.md；记录 v1.1 教练系统与本次改造启动状态。涉及 `AGENTS.md`。
- `[2026-12-25]` v1.1 交付：本地教练模型/服务、`03 教练中心`、今日无事件教练兜底、骑后拉伸计时器、力量打卡、推送确认、mock 场景与测试；文档 `COACH_MODEL.md`/README/截图。涉及 `app/coach.py`、`app/coach_service.py`、`static/js/coach*.js`、`static/js/daily.js`、`scripts/*coach*`、`tests/test_coach.py` 等。验证：43 单元、57 API、smoke 43/32、Playwright 主流程/边界/响应式通过；真实账户只读，无推送。
