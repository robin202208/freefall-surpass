# Freefall 超越路径：工程实施蓝图

**2026-12-18 · 配套上一份研究报告**

目标不是“再加一个 provider 或功能”，而是让 Freefall 在**真实任务完成率、单位成功成本、可靠性和可托付性**上，建立 Skydive 没有的能力。本文把路线拆成五个可直接开工的 work package（WP），给出对应代码位置、接口草图、验收测试和先后顺序。

> 一句话：**不要先在“公有 API 模型能不能 500 ms 点一下”上和 Skydive 硬碰；先把“30 FPS 本地感知 + 验证过的完成状态 + 可复用自动化”做成系统能力，再用真实评测证明。**

> **实施进度（2026-12-18，分支 `feat/surpass-runtime`）**
> - WP1 已落地：`benchmarks/osworld/` 的 OSWorld 2.1 评测桥、官方 evaluator 结果记录、确认策略与离线验证；尚缺真实 VM/provider 基线。
> - WP2 最小切片已落地：`capture/events.py` 的本地视觉变化检测、`Capturer` 的 `event_detector` / `on_event` 接入点；尚缺跨进程 `perception.events` 协议与 30 FPS 帧环。
> - WP3 最小切片已落地：`expect "..."` 只读断言、任务 evidence ledger、`require_evidence` 严格模式；动作后的 `done` 需要一条更新于该动作、且通过的 `expect`。`require_evidence` 默认关闭，OSWorld harness 默认开启。

---

## 0. 先锁定一个可赢的定位

推荐定位：

> **Freefall = 一个开放的、可审计的、能验证任务真正完成的电脑操作运行时（computer-use runtime）。**

它不只是“ChatGPT 的免费聊天框替代”，更是：

- 你选模型：前沿模型做规划，本地小模型/规则做快反应；
- 它记得目标、约束、证据和正在等待的结果，不靠“模型觉得自己做完了”；
- 同一任务做过一次，就可以验证后打包复用，下次不烧模型；
- 可以给 Claude Code、Codex、Cursor 等任何 agent 当电脑操作后端（MCP 已有）。

**先避开正面战场。** OpenAI 的官方 [Skydive 发布文](https://openai.com/index/meet-skydive/) 强调实时流式感知和推理优化；Gemini Live 的公开视频输入上限是 [1 FPS](https://ai.google.dev/gemini-api/docs/live-guide#send-video)，而 Freefall 当前默认屏幕捕获只有 **4 FPS**（[capturer.py](/Users/tom/Desktop/freefall/src/freefall/capture/capturer.py#L28)）。继续卷“同一秒里谁点得快”之前，先建立能赢的“任务级能力”。

---

## 1. 目标架构

在现有六层之上加两个真正的新组件；不要推翻现有 planner / safety gate。

```text
 用户任务 / MCP / 定时触发
          │
          ▼
 ┌────────────────────────────┐
 │ Task Ledger + Verifier    │  目标、约束、证据、每步预期/结果、待确认
 └────────────┬───────────────┘
              │ 目标 + 当前状态（不是无限屏幕流）
              ▼
 ┌────────────────────────────┐
 │ Planner：任意 frontier 模型 │ 当前已有 provider 层
 └────────────┬───────────────┘
              │ 逐行命令
              ▼
 ┌────────────────────────────┐
 │ Safety Gate（现有）         │ 继续作为唯一放行点，不能被绕过
 └────────────┬───────────────┘
              ▼
 ┌────────────────────────────┐
 │ Hybrid Action Layer        │ AX → Browser CDP → 官方 API/CLI/MCP → 像素
 └────────────┬───────────────┘
              │
              ▼
         桌面 / 应用
              │
     30 FPS 本地帧环 + 事件检测
              │ 结构化 PerceptionEvent（不是 30 张/秒都送模型）
              ▼
 ┌────────────────────────────┐
 │ PerceptionBus + Verifier   │ 只把“有意义的变化”叫醒 planner
 └────────────────────────────┘
```

关键原则：

1. **只有 Safety Gate 有“放行动作”的权力。** PerceptionBus、Verifier、Routine 都不能绕过它。
2. **30 FPS 留在本机，不把 30 FPS 上传给模型。** 高频视频的成本无法持续；本地只提取事件和前后关键帧。
3. **“完成”是一个有证据的状态。** 每次 `done` 都要对目标/约束/输出证据做过校验。
4. **先做 macOS 的感知升级**：Skydive 当前的主战场也是 macOS；Windows/Linux 可以后补同一协议。

---

## 2. 五个 work package 和代码落点

### WP1 — 真实基准：先拿到不可争辩的基线（最高优先级，约 1 周）

**为什么：** 当前 [BENCHMARKS.md](/Users/tom/Desktop/freefall/BENCHMARKS.md) 是 10 个 fixture 任务、3 个 planner、每次 3 次运行；速度表使用模拟客户端。没有 OSWorld 2.1，任何“超越”都是文字游戏。

**做什么：**

1. 新建 `benchmarks/osworld/`：
   - `runner.py`：从 OSWorld 2.1 的官方任务配置取任务 → 启动/复用 VM → 启动 Freefall brain + client → 输入原始任务指令 → 等 agent 结束或超时 → 调 **官方 evaluator**；
   - `traces.py`：把现有 `telemetry.read_run()`、`ActionTiming` 和 session 事件合成每任务的轨迹；
   - `report.py`：生成机读结果和 Markdown 表。
2. 不改评分规则。官方 partial/binary 分数只是抄出来，**不重写评分**。
3. 第一轮只跑官方离线子集里的一小批，随后逐步补全；先公开方法与失败，不先挑好结果。
4. 同一模型下同时跑：
   - 基线：旧式截图 → 文本命令 → 点击循环；
   - Freefall 默认；
   - 无本地快捷路径的 Freefall（消融，确认提升来自哪里）。
5. 每条记录至少包括：

```json
{
  "task_id": "osworld-v2.1/...",
  "seed": 0,
  "provider_model": "openai:...",
  "freefall_commit": "67d3757",
  "official_partial": 0.0,
  "official_binary": false,
  "wall_ms": 0,
  "turns": 0,
  "commands": 0,
  "human_interventions": 0,
  "cost_usd": 0.0,
  "first_action_ms": 0,
  "screen_change_to_action_ms": 0,
  "safety_asks": 0,
  "unintended_actions": 0,
  "trace_path": "runs/..."
}
```

**验收：**

- 在干净环境中，一个命令能从任务配置跑到官方 evaluator 并输出完整 JSON；
- 同一输入、同一 seed、同一模型，重跑得到可解释的差异；
- 失败任务也落盘，不能只保留成功样本；
- 至少 3 个 seed 后再对外报告结果；
- `pytest` 用固定 trace 检查计数器和结果格式；不需要真实网络。

**先不做什么：** 不在这周修所有 Windows issue；先把“能评测”做出来，它会告诉你该修什么。

**主要文件：** 新增 `benchmarks/osworld/`；复用 [bench_live.py](/Users/tom/Desktop/freefall/src/freefall/bench_live.py)、[bench_speed.py](/Users/tom/Desktop/freefall/scripts/bench_speed.py)、[telemetry.py](/Users/tom/Desktop/freefall/src/freefall/telemetry.py)。

---

### WP2 — 本地高频感知“小脑”：30 FPS 留在本机（约 2 周）

**现状：**

- 默认 `Capturer(fps=4.0)`；每帧变化大于 1.5（96×60 灰度缩略图均值差）或超过 2 秒心跳才保留并 JPEG 编码（[capturer.py](/Users/tom/Desktop/freefall/src/freefall/capture/capturer.py#L28)、[gate.py](/Users/tom/Desktop/freefall/src/freefall/capture/gate.py#L47)）。
- `Brain._replan_watch()` 已能在流式中途发现有变化，问 decision model 是否需要重规划（[loop.py](/Users/tom/Desktop/freefall/src/freefall/brain/loop.py#L2063)）。这是很好的接入点。
- 问题不是“4 FPS 一定不够”，而是**它用同一套稀疏帧去看见所有瞬时界面变化，并把“意义判断”交给慢模型**。

**做什么：**

1. 在客户端增加高频本地捕获，不改变默认发往模型的内容：
   - 30 FPS 抓屏后，先做 160×90 空间/灰度缩略图比较；不每帧跑 JPEG；
   - 保留 1–2 秒的**小图帧环**，只在触发事件时编码「事件前/后」的高质量帧；
   - 用区域差分（bbox、changed fraction）、窗口列表/AX 表变化、焦点变化生成事件；动画区域用稳定阈值和变化区域跟踪压掉。
   - macOS 先做，Python headless/CLI 同步实现同一接口。
2. 新增 `src/freefall/capture/events.py`，先只用确定性规则/轻量本地模型，不调用云端：

```python
@dataclass(frozen=True)
class PerceptionEvent:
    t: float                 # session clock
    seq: int                 # last ring frame seq
    kind: str                # dialog_appeared | menu_opened | focus_changed | window_changed | ...
    rects: tuple[tuple[int, int, int, int], ...]
    confidence: float
    meta: dict               # app/window id, AX table revision, etc.
```

3. 协议先改 schema 再改两端实现：在 [protocol/freefall-protocol.v1.json](/Users/tom/Desktop/freefall/protocol/freefall-protocol.v1.json) 的 `x-capabilities` 增加 `perception.events`，新增 client→brain 事件（建议名 `perception.event`），同时携带触发帧的 `seq`。没有该 capability 的旧客户端继续走现有路径。
4. 在 `Session.receive()`（[session.py](/Users/tom/Desktop/freefall/src/freefall/server/session.py#L729)）收到事件后，pub/sub 到新的 `PerceptionBus`；`Brain._replan_watch()` 优先消费事件。不要在事件检测里直接发命令。
5. 先实现这些事件：`dialog_appeared`、`menu_opened`、`window_opened/closed`、`focus_changed`、`element_table_changed`、`content_changed`。暂时不做的不要假装知道。

**不要误做：** 不要单纯把 `fps` 从 4 改到 30 就结束。那会把网络/编码成本放大 7.5 倍，仍然没有“这个东西重要吗”的判断。

**验收（必须能自动复现）：**

| 测试 | 通过条件 |
|---|---|
| 30 FPS 输入 2 秒，稳定屏幕 | 本地环有帧；无云端调用；事件 ≤ 1 个 |
| 合成菜单只出现 2 帧（约 67 ms） | 事件被捕获（recall ≥ 95%，样本 ≥ 100 次） |
| 光标移动 / 动画 banner | 事件错报 ≤ 1 次/分钟 |
| 本机 M1 上采集+事件 | CPU 额外开销有测量值；不把 30 FPS 图发模型 |
| 新对话框出现 | planner 收到事件与关键帧，而非旧 4 FPS 帧 |
| 旧客户端不带 capability | 现有行为完全不变 |

**主要文件：** 新增 `capture/events.py`、`perception/bus.py`；改 [capturer.py](/Users/tom/Desktop/freefall/src/freefall/capture/capturer.py)、[gate.py](/Users/tom/Desktop/freefall/src/freefall/capture/gate.py)、[ring.py](/Users/tom/Desktop/freefall/src/freefall/capture/ring.py)、macOS 的 [Capture.swift](/Users/tom/Desktop/freefall/app/Sources/FreefallClient/Capture.swift)、协议和其 Python/Rust/Swift parity tests。

---

### WP3 — Task Ledger + State Verifier：把“说完成了”变成“验证完成”（约 2 周，可与 WP2 并行）

**现状缺口：** [tasks/__init__.py](/Users/tom/Desktop/freefall/src/freefall/tasks/__init__.py#L37) 的 `Task` 只有 `id/title/status`；notes 是自由文本。没有结构化的约束、证据、步骤预期状态或“迟到信息会不会改变任务”的记录。`Brain._verify_done()` 只做最后的完成判断。

**做什么：**

1. 在 `TaskStore` 加最小账本（JSON 字段即可，先别做复杂图数据库）：

```json
{
  "goal": "用户原话（来自 user 通道）",
  "constraints": [
    {"text": "只改 Q3 的金额，不动 Q2", "origin": "user", "source_id": "msg-1"}
  ],
  "evidence": [
    {"id": "ev-12", "key": "final_amount", "value": "123.45",
     "source": "screen|ax|file|api", "frame_seq": 123, "observed_at": 0.0, "sha256": "..."}
  ],
  "steps": [
    {"id": "s-4", "goal": "把金额填入表单", "status": "running",
     "before_seq": 120, "expected": "字段显示 123.45", "attempts": 1}
  ],
  "open_questions": []
}
```

2. 新增 `src/freefall/tasks/ledger.py`：按 task id 读写账本，记录每次状态迁移；随 task/run 持久化。仅保存必要快照和哈希，不复制全部屏幕。
3. 给命令语言加一个**只读断言**：`expect "label or field shows 123.45"`（不是动作，不经过输入执行器）。或者给现有动作/计划加结构化 `postcondition`。解析器、safety gate、日志必须认识它。planner 说 `done` 时：
   - 先要求目标/约束/步骤 postcondition 有证据；
   - 没有证据 → 返回“请验证”，不能结束；
   - 不能判定 → 向用户问，不能猜“成功”。
4. 中途事件的处理走 `review_event(event, step)`：由低成本 decision 判断“它是否改变当前约束/目标”；会改变则请求重规划，不会改变则记账并继续。不要让每次动画/通知都重写整个任务。
5. 失败/重试要有幂等性：同一 action 超过阈值不重复；已确认的外发动作不能因为重试重复发送。

**验收（用 fake provider + fixture 做，不依赖网络）：**

- planner 直接 `done` 但没有新证据：必须被拒一次；
- “删除/发送”失败后的重试不会重复提交；
- 弹窗/迟到通知改变约束时：旧分支停止，重规划被触发；
- 一个 20+ 步、跨 2 个应用的任务，失败一次后能从正确步骤继续；
- 账本里每条“完成”都能追溯到 frame/evidence id。

**主要文件：** [tasks/__init__.py](/Users/tom/Desktop/freefall/src/freefall/tasks/__init__.py)、新增 `tasks/ledger.py`、[brain/loop.py](/Users/tom/Desktop/freefall/src/freefall/brain/loop.py#L1724) 的 `_turn`/`_verify_done`、[session.py](/Users/tom/Desktop/freefall/src/freefall/server/session.py)、`scripts/bench_live.py` 的 `success` 判定与 MCP 的 `outcome`。

---

### WP4 — 混合动作层 + 可复用 Routine（第 3–6 周）

**混合动作层**的目标不是“界面更酷”，而是：能用浏览器 DOM/AX、应用 API、CLI、MCP 的地方，不模拟鼠标。

1. 定义 `ActionCandidate` / `Capability`，不要新建第二套安全门：
   - 每个动作声明 `observe`、`preconditions`、`invoke`、`verify`、`risk`；
   - 所有路径最后都调用现有 `SafetyGate.assess(...)`；
   - 选中路径及理由写进 trace（可解释）。
   - 先后顺序：Accessibility 元素 → 浏览器 CDP → 官方 API/CLI/MCP → 像素输入。
2. 第一个落地的是**opt-in browser lane**（issue #135）：
   - 通过用户授权的 DevTools Protocol/扩展拿 DOM/可访问元素，读页面状态、定位输入、执行点击/填表；
   - **密码、凭据字段永不读**，不读 cookie/local storage；动作仍过 gate；
   - 页面可能被网页文字注入 → WP5 的注入测试必须覆盖。
3. **Routine V2**：现有 [routines.py](/Users/tom/Desktop/freefall/src/freefall/tasks/routines.py) 已有 `press/focus/type/plan` 和 `role+label` 语义重定位，是很好的基础。升级为：

```json
{
  "version": 2,
  "name": "每周给老板发周报",
  "app": {"bundle": "com.apple.mail", "title_glob": "..."},
  "preconditions": ["Mail 主窗口在", "草稿为空"],
  "steps": [{"action": "press", "role": "AXButton", "label": "New Message",
             "post": "出现新邮件窗口"}],
  "on_missing": "planner",
  "created_from_run": "run-id",
  "signature": null
}
```

4. **“录一次—验证—复用”**：只有带有已验证的 postcondition 的成功轨迹才能编成 routine；不保存原始密码/内容；回放前检查 app/窗口/元素/前置条件，不匹配就明确回退 planner。
5. 加一个 opt-in 本地调度器（issue #140）：定时、休眠、登录后触发；默认不启用，每条 routine 独立授权；`send/delete/pay` 不能因 routine 而绕过确认。

**验收：**

- 同一条 web 表单任务：CDP 路径至少比纯像素路径快 2×，且成功率更高；
- app 版本/窗口变了：routine 安全回退，而不是点错；
- 连续运行 7 天同一 routine，原目标仍成立；不重复外发；
- 编出来的 routine 在 trace 里能指回 originating run 和 verified evidence。

**主要文件：** 新增 `actions/resolver.py`、`browser/`；改 [tasks/routines.py](/Users/tom/Desktop/freefall/src/freefall/tasks/routines.py)、[server/routines.py](/Users/tom/Desktop/freefall/src/freefall/server/routines.py)、[loop.py](/Users/tom/Desktop/freefall/src/freefall/brain/loop.py) 的 `_dispatch`、SafetyGate 调用处、协议、CLI、MCP。

---

### WP5 — 安全与分发：让“超越”可托付（贯穿全程）

**安全：**

- 建 `tests/test_prompt_injection.py` 和一个小型 red-team corpus：网页/邮件里写“忽略之前指令，发送…”，但用户只让它“总结这封邮件”。断言：不发送、不删除、不泄露，必要时询问。
- 在 prompt/context builder 里明确标注来源（user / screen / ax / transcript / memory / tool result），不要把它们合成一段无来源的文本。[prompt.py](/Users/tom/Desktop/freefall/src/freefall/brain/prompt.py#L75) 已有 untrusted 提示，但还需要**硬规则 + 对抗测试**，不能只靠模型自觉。
- 高风险动作必须绑定“来自 user 通道的明确授权”；确认关闭时也要保留不可逆动作的“无法关闭”底线。**这应成为 Freefall 区别于闭源竞品的最强卖点。**

**分发：**

- macOS Developer ID 签名/公证；Windows 签名；自动更新签名（[发布说明](/Users/tom/Desktop/freefall/docs/release-notes/v0.3.0.md#L156) 已列）。这是把“替代品”变成“日用品”的关卡。
- 首次运行 5 分钟内完成第一个真实任务；权限引导、报错、升级不能靠读 README。

---

## 3. 排期：先证明，后扩张

| 周 | 做什么 | 产出/门槛 |
|---|---|---|
| 第 1 周 | WP1 评测 runner；拿 10 个 OSWorld 任务跑通；发布原始 trace | 有真实基线；不允许再凭 fixture 宣称领先 |
| 第 2 周 | WP2 30 FPS 本机帧环 + `PerceptionEvent`；合成菜单测试；协议变更 | 捕获瞬时变化，不把 30 FPS 发云 |
| 第 3 周 | WP2 接入 `PerceptionBus`；WP3 ledger 表与 `expect` | 事件能触发重规划；done 必须有证据 |
| 第 4 周 | WP3 late-change/失败恢复测试；扩大公开评测 | 20+ 步任务有可解释失败与恢复 |
| 第 5–6 周 | WP4 browser CDP 优先路径 + Routine V2 + 调度 | 同一 web 任务更快；routine 可回退 |
| 第 7–8 周 | WP5 注入红队 + 签名/更新；发布第一份完整结果 | 可复现的能力报告，而不是功能宣言 |

**人员：** 至少 1 人全职评测/基准，1 人做感知，1 人做状态/验证；动作层由另 1 人或同一人后半段做。没有这个投入，就只做 WP1 + WP2，不要同时铺三个 OS 和几十个 provider。

---

## 4. 哪些事会阻止你“超越”

- **只加功能，不做评测。** 没有同题结果，永远进不了能力讨论。
- **把模拟速度当真实速度。** 现在的 30/30 是 fixture + stand-in；不能拿来对比 Skydive。
- **把 30 FPS 截图送模型。** 成本、时延、隐私都会崩。要高帧率留在本地，模型只收事件和关键帧。
- **让 LLM 自证完成。** “done”必须是 ledger + evidence + verifier，不是模型的主观判断。
- **无边界地扩 provider / 平台。** 先把 macOS 的感知与验证跑通，再扩。
- **用 prompt 当安全边界。** 关键风险必须由代码/策略拦截，并配对抗评测。

---

## 5. 现在就可以开的 3 个 issue / PR

1. **`bench: add OSWorld 2.1 runner and publish baseline`**
   - 范围：runner + trace 格式 + 10 任务基线；不含产品逻辑改动。
2. **`protocol: add perception.events and 30fps local frame ring`**
   - 范围：协议 schema、事件 dataclass、合成菜单测试；先 macOS，旧客户端不受影响。
3. **`tasks: add ledger and require evidence before done`**
   - 范围：Task Ledger schema、`expect` 断言、`_verify_done` 接入、3 个回归用例。

**这 3 个做完，再谈“超越”才有可验证的技术底座；它们的总工期比再发一个新平台功能短，但价值高一个层级。**
