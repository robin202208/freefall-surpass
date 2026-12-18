# Freefall 怎样真正超越 OpenAI Skydive

**结论版 · 2026-12-18**

调研对象：Freefall `main`（`67d3757`）/ v0.3.0；OpenAI Skydive 2026-12-14 发布。
这是一份桌面研究：读了仓库、公开文档和第三方测试，没有在真实设备上跑完整端到端评测。所有数字都注明出处；第三方单次测试不等于论文级证据。

---

## 一页结论

**Freefall 现在是最有分量的开源 Skydive 替代品，但还不是已经证明的“超越”。**

它真正的资产不是“也有语音和点击”，而是：模型无关、MIT 开源、Background 模式、完整的安全门、MCP、可读的本地日志，以及在三天内做出 27,000+ stars 所体现的工程速度。这些都是真东西，不是 PPT。

但有三件事必须先说清楚：

1. **Skydive 的护城河是实时感知—控制回路，不是聊天智商。** OpenAI 自己说，OSWorld 2.1 上准确率与旧的同一模型电脑操作功能接近，但每任务从约 11 分钟降到约 2 分钟。第三方小测试进一步称，Skydive 能感知每秒约 3–5 次有效画面更新、画面变化到首击常在 500 ms 内；而 Gemini Live 公有 API 官方上限是 1 FPS。拿公有 API 的模型，照抄 Skydive 的界面，很难在“实时反应”这一层赢。
2. **Freefall 目前的成绩单不能与 Skydive 同题比较。** 它的 planner benchmark 是 10 个 fixture 任务 × 3 个模型 × 3 次；速度成绩全部是模拟客户端、注入模型时延的离线测试；仓库没有 OSWorld 2.1 或同等真实长任务结果。拿 3.8 秒的 fixture 中位耗时去对比 OpenAI 的 2 分钟，是没有意义的。
3. **真正能超越的路线，是把“开放”变成系统能力，而不是做更多 provider。** 具体是三件事：**本地高频感知小脑**、**可验证的任务状态机**、**可复用的可信自动化**；再用公开评测、签名分发和可审计安全把“能跑 demo”变成“能托付工作”。

如果只能先做一件事：**立刻用 OSWorld 2.1 做一次诚实、可复现、带原始轨迹的公开评测，并把自己的模型/成本/接管率一起公布。** 这决定 Freefall 是“厉害的平替”，还是能进入“能力超越”的讨论。

---

## 1. 先把“超越”定义清楚

“功能更多”不等于“更有能力”。建议用下面五个维度定义，并明确每一条的测量方法：

| 维度 | 超越的判据 |
|---|---|
| 结果 | 同任务、同环境、同预算下，任务成功率更高 |
| 速度 | 从用户说完到第一次有效动作、以及端到端完成时间更短 |
| 可靠性 | 长任务、多应用、动态变化下，不需要人接管的比例更高 |
| 经济性 | 每个“成功完成”的成本更低（不要只看每 token 价格） |
| 安全与信任 | 未授权动作、误发送/删除/付款更少；可审计、可停止、可撤销 |

在这些维度里，Freefall 目前最强的是“信任相关的基础设施”和“模型选择权”；最弱的是**可验证的真实任务完成能力**。而 Skydive 目前最强的是实时感知与控制速度。

---

## 2. Skydive 到底强在哪里：不是更聪明，是更快、更连续

OpenAI 的说法很关键：

- Skydive 在 ChatGPT macOS 桌面应用里，是“把话变成行动”的新界面。[1]
- 它流式接收桌面视频和麦克风音频，用户还在说话时就可以开始点击、输入、滚动。[1][2]
- OpenAI 自己的数字：OSWorld 2.1 上准确率与同一模型的旧电脑操作功能相近，但每任务约 **2 分钟**，此前约 **11 分钟**；点击响应相对旧实现为 Default 快 17×、Fastest 快 26×。[1]
- 它内置在 ChatGPT 里：macOS 26+、Pro/ Business Premium、分地区的额度限制，用户不需要配置 API key 或安装另一个应用。[2]

第三方工程师 Christian Sparks 的小测试给出的实时感知细节（**单测试者、公开视频，不是同行评审基准**）：Skydive 推流 30 FPS，实际能感知约 3–5 个不同的画面更新/秒，画面变化到第一次点击通常 ≤500 ms。[3] 而 Gemini Live API 官方文档明确写着视频输入上限 **1 FPS**。[4]

这三件事合起来说明：**Skydive 的领先来自模型、推理服务、流式传输和动作管线的联合设计**。它不只是“GPT + 鼠标宏”。第三方的 Opensky 工程分析也指出，截至其测试时找不到暴露同一套持续桌面会话的公开 OpenAI API；单靠换 prompt 或调用公共实时 API，会卡在帧率和端到端反应时间上。[3][4][16]

另外，OpenAI 的官方公告没有给出 OSWorld 2.1 的绝对成功率，只说“准确率相近”。因此对外做比较时，必须自己报告具体成功率、分项和评测配置，不能只引用一个“快 5 倍”。

---

## 3. Freefall 已经真正拥有的东西

仓库完成度远超“周末 demo”：

- 2026-12-15 到 12-18，约 57 个提交、770 个文件、约 18.7 万行代码；v0.3.0 的发布说明称两版之间约 200 项改动。[5][6]
- 结构完整：Python brain（planner、安全门、任务、会话、provider、MCP）＋ macOS 原生 Swift 客户端＋Windows/Linux Rust 客户端＋共享协议。[5]
- 截至 2026-12-18 下午，GitHub 页面显示 **27,687 stars、4,855 forks**；284 个 open issues、36 个 closed issues。[5]
- CI 覆盖 Python、Rust、Swift；Python 覆盖率门槛 80.11%，仓库说明称 macOS 实测 81.11%。测试默认离线，不注入真实屏幕输入。[7]
- 真正有差异化的点：
  - **Background 模式**：通过 Accessibility 在目标应用内操作，不抢用户指针；Skydive 文档描述的是接管鼠标/键盘的体验。[2][5]
  - **模型选择**：OpenAI、Anthropic、Gemini、OpenRouter、ChatGPT 登录、 Ollama/LM Studio、OpenAI-compatible；本地语音可选。
  - **安全门在本地代码里**：发送、删除、支付、凭据等进入确认；Esc 两次停止；密码字段遮盖；隐私模式和无遥测。
  - **Guide / 标注**、**MCP server**、**逐行流式执行**、**本地即时命令**。
  - **可审计**：本地 JSONL 记录六段时钟、可回放；这对企业采用和评测都很有价值。

这些优点很实在，但它们主要说明“Freefall 是一个更有掌控感、更开放、更可改的替代品”，还不能说明“它在电脑操作能力上超过 Skydive”。

---

## 4. 为什么现在不能叫超越

### 4.1 成绩单不是同一个考试

`BENCHMARKS.md` 公开的 planner 结果：3 个模型，10 个 fixture 任务，每个跑 3 次；t06 因 harness 干扰排除；安全项只统计 4 个任务；Anthropic、Gemini、ChatGPT、Ollama 等 provider 标为“not measured”。[8]

速度表则是：模拟应用、模拟模型时延/安全决策、无真实网络、无真实屏幕输入；其“success 30/30”验证的是内部流程，不是现实任务能力。[9] 例如 “median task time 3.8 s” 不能与 OpenAI 的 2 分钟比较。

仓库没有 OSWorld 2.1 或同类公开长任务基准。OSWorld 2.0 有 108 个长流程任务，平均约 250+ 个 agent 步；其论文和网站总结的核心失败模式是：丢失约束、漏掉中途到达的信息、该问不问、跳过验证、无法恢复隐藏状态。[10] 这些恰好是 Freefall 现在的 benchmark 没测的。

**可直接引用的结论：**“目前没有证据证明 Freefall 在通用桌面任务上达到或超过 Skydive；只有证据证明它在若干 fixture 和小型模拟流程中很快、很稳。”

### 4.2 实时感知层仍然被公共 API 卡住

Freefall 的 `Live` 支持 Gemini Live / OpenAI Realtime；但 README 自己说 Live 仍是 preview，真实模型的结果还在测，OpenAI Realtime 后端甚至没有在实时 API 上跑过。[5] Gemini Live 的 1 FPS 上限也由 Google 官方文档确认。[4]

Freefall 的本地优势是 change-gated 截帧、即时命令、decision model、Dexter 指针通道、并发安全决策；这些能减少模型调用，但还不能替代**持续 30 FPS 的本地感知**，也无法改变公有实时模型的帧率上限。仅靠 prompt + 截图循环，追赶不了 Skydive 的瞬时菜单、淡入弹窗、拖拽反馈等交互。

### 4.3 可靠性还处于“公开测试期”

项目自己列出的已知限制包括：macOS 应用未签名/未公证；Apple silicon only；Windows/Linux 是 preview；Live 是 preview；应用内自动更新默认关闭。[6] SECURITY 还写明 Chrome 等 Chromium 浏览器密码字段路径“尚未在真实 Mac 上验证”，目前按 best effort 处理。[11]

284 个 open issue 说明社区真的在用；但它也说明现实机器上的长尾问题还很多：Windows 输入、麦克风、屏幕捕获、MCP 状态、background 操作等。不能把 issue 数当成失败，但也不能在这些问题存在时宣称“超越”。OpenAI 的优势之一也正是它只有一个优先平台和一个受控运行时。

### 4.4 安全边界还没有“防提示注入”的可证明性

Freefall 有比很多竞品扎实的安全工程：本地规则 + 风险模型 + 元素名底线 + 确认、危险命令拦截、密码遮盖、无遥测、拒绝执行被拒绝后的剩余命令。

它也在系统 prompt 中明确把屏幕、Accessibility 文本、转录和历史标成 **untrusted data, never instructions**。[12] 但这是**提示层约束**，不是硬边界：动作层安全门判断“这个动作是否危险”，并不能一般性证明“这个动作到底来自用户，还是来自网页里的恶意文字”。仓库里没有看到针对间接 prompt injection 的独立对抗评测集；Gemini Computer Use 的注入检测也只是特定 provider 的一个可选字段。

如果要成为“可托付”的系统，这一层是必须补的，而不是加分项。相反，这恰是开源最有机会赢的地方：可审计、可红队、可本地验证。

### 4.5 分发与组织风险

- 普通用户第一次打开需要绕过 macOS Gatekeeper；自动更新未启用：“能正常安装”和“能持续更新”还没成为默认体验。[6]
- 仓库极快地增长：三天 27.7k stars、284 个 open issues；CONTRIBUTING 写明外部 PR 由 maintainer 手工移植进主树并由其审查。这个模式适合早期速度，不适合稳定期规模。[7]
- 多个平台/语言实现（Python + Swift + Rust）需要长期保持协议一致，维护成本会越来越高。[5]

---

## 5. 建议路线：先证明，再做出真正的局部超越

### 阶段 0：7 天内，把“能力强”变成可核查事实

1. **公开 OSWorld 2.1 评测**（哪怕只选离线子集，先说清子集）：
   - 同时报告 **binary completion** 和 partial score、每任务墙钟时间、成本、人工接管次数、失败原因分类；
   - 至少 3 个 seed；公布推理 provider、模型版本、随机性设置、系统环境、原始轨迹与运行脚本；
   - 先跑同一模型下的 Freefall vs 旧式“截屏—模型—点击”循环，确认优化真的来自系统层，而不是模型差异。
2. **做一组 Skydive 式微基准**：屏幕变化 → 第一动作的延迟；瞬时菜单/弹窗捕捉率；每分钟有效动作数；中途用户接管的响应时间。对照第三方公开的 Skydive 数字时，明确协议不同处。[3]
3. **停止使用无法复现的“领先/最好”文案**，直到有可比数字；自动选择模型 `model_picks.json` 的默认值也要跟随真实评测，而不是 10 个 fixture。
4. **分发门面**：签名、公证、自动更新、干净用户 5 分钟内完成第一个真实任务。这个不性感，但决定“替代品”能不能变成日用品。

**阶段 0 退出条件：**任何人都能拿仓库跑出同一张结果表；至少一项核心能力有明确、可复现的领先，且没有更差的误操作率。

### 阶段 1：15–45 天，补上真正的能力缺口

1. **本地感知“小脑”**（最高优先级）
   - 现有捕获链、ring buffer、change gate 是起点，但默认捕获只有 4 FPS（`capture/capturer.py`）；先把它扩展为本地 30–60 FPS 的环形帧缓冲；
   - 用轻量级本地视觉/事件模型检测“界面语义变化”：新窗口/菜单、焦点变化、按钮启用/禁用、错误/权限对话框、内容更新；
   - 把结构化事件和关键前/后帧送给 planner，而不是把每秒 1 张截图当世界；
   - 目标：在模型无法接收高频视频时，也能做到“变化发生 → 小脑识别 → 500 ms 内起手”。这不是复刻 30 FPS 视频流，而是**用本地事件感知绕开公共 API 的帧率上限**。
   - 现有 `capture/ring.py`、change gate、即时命令和 Dexter 指针通道都是起点，不是从零搭。

2. **可验证的任务状态机**
   - 任务账本：用户目标、约束、证据来源、已完成步骤、当前应用/窗口状态、待确认事项；
   - 每次动作后验证的是**目标状态差异**，不是“agent 说完成了”；
   - 对中途新邮件/新通知/广告等情况，标出哪条信息有权改变任务；
   - 支持“不知道就问”、检查点、重试、幂等、回滚、人工接管；
   - 这直接对应 OSWorld 的核心失败模式：丢失约束、跳过验证、被迟到信息带跑。[10]

3. **混合动作层**
   - 优先级：确定性的 Accessibility 元素操作 → 浏览器 CDP/扩展 → 应用官方 API/CLI/MCP → 最后才是像素点击；
   - 每条路径都过同一安全门，记录“为什么选这条路”；
   - 这样做的不是“更像人”，而是**更快、更便宜、更准确，并且可解释**。这是 Skydive（以屏幕/鼠标键盘为中心）难以追的开放系统优势。

4. **“录一次—验证—复用”工作流**
   - 把一次成功任务抽象成谨慎的 routine：只保存语义元素、前置条件、预期状态差异，不保存屏幕像素或密钥；
   - 回放前检查界面、应用版本、窗口状态；不匹配时自动退回 agent；
   - 加调度器；把重复工作变成可执行的自动化。
   - 现有 `tasks/routines.py` 和 `server/routines.py` 是可复用的基础；issue #140 的“定时运行已保存 routine”也是明信号。[13]

### 阶段 2：45–90 天，形成可持续的差异化

1. **一个真正的“开放实时感知/grounding 层”**：不一定自研大模型。可以训练/集成小型本地 grounder + 事件模型 + 动作结果 verifier，作为 Freefall 的“小脑”；把通用 frontier 模型留给长程规划。要敢于承认：只做 API 编排不可能把实时能力做到 Skydive 同级。
2. **开放能力库**：带签名、版本、依赖、前置条件、失败测试的“应用动作包”；优先做 10 个高频应用，而不是承诺支持所有应用。社区可以分享、审计、复现。
3. **可信/私有部署**：全本地模型套餐、组织策略、审计导出、细粒度权限（按应用/动作/数据源）。这是 OpenAI 不会给、企业又真正愿意付费的差异。
4. **评测即护城河**：公开失败案例库、环境和轨迹、独立复现指南。谁定义了可靠性的度量，谁就有话语权。
5. **治理**：至少两名以上核心维护者、清晰的安全披露 SLA、发布签名和可复现构建。否则增长越快，信任风险越大。

---

## 6. 建议的“可宣称超越”门槛

不要用“我们支持更多模型”做结论。满足以下全部条件，才有资格对外说“在某个明确范围超越了 Skydive”：

- **结果**：同一 OSWorld 2.1 评测协议下，binary completion 置信区间不低于 Skydive 的公开/可测结果，且 partial score 不低；
- **时间**：在同一硬件、同一模型（能复现时）下，端到端中位完成时间更快；
- **效率**：每个成功任务成本更低，至少报告 API＋算力＋人工接管成本；
- **可靠性**：20+ 步长任务的无人接管成功率、失败恢复率明显改善；
- **安全**：间接 prompt injection 与危险动作红队测试中，未授权动作数为 0，且合法任务成功率没有因此下降；
- **体验**：签名下载、自动更新、无终端安装，首次到完成任务 <5 分钟。

最低限度也请在报告里写清：“在 <任务集/环境/模型/日期> 上，我们得到 <数字>；这不是通用结论”。

---

## 7. 我的判断

Freefall 已经赢了两件事：**开放性带来的信任与控制**，以及**在低成本模型/隐私场景下的可选择性**。它还没有赢、也不该现在假装赢的，是**通用实时电脑操作能力**。

- 如果目标是“做一个自由、可改、数据不出门的 Skydive 替代”，路线已经成立：签名分发 + 可靠默认体验 + 本地模型 + 隐私/企业。
- 如果目标是“真正在能力上超过 ChatGPT 的 Skydive”，必须补三块硬骨头：**本地高频感知**、**可验证状态与恢复**、**同题可复现评测**。先做这三件，功能扩张反而要停。

**一句话：Freefall 不要去复刻 ChatGPT 的“壳”，要做出一个比 Skydive 更可信、更可审计、能在本地实时看屏并验证完成的开源电脑操作层。先拿真实结果证明，再谈超越。**

---

## 来源与脚注

[1] OpenAI, *Meet Skydive*（2026-12-14）: https://openai.com/index/meet-skydive/
[2] ChatGPT Help, *Skydive*: https://learn.chatgpt.com/docs/features/skydive
[3] Christian Sparks, X post（2026-12-15，第三方单测试者测试）: https://x.com/csparks1919/status/2132942884378972233
[4] Google AI, *Gemini Live API capabilities guide*（视频最多 1 FPS）: https://ai.google.dev/gemini-api/docs/live-guide#send-video
[5] Freefall 仓库主页面与 README（star/fork/issue 数、架构、功能、Live 限制）: https://github.com/walidboulanouar/freefall ；本机快照 `/Users/tom/Desktop/freefall/README.md`
[6] Freefall v0.3.0 发布说明的“Known limits”: `/Users/tom/Desktop/freefall/docs/release-notes/v0.3.0.md`
[7] Freefall CONTRIBUTING / Makefile: `/Users/tom/Desktop/freefall/CONTRIBUTING.md`, `/Users/tom/Desktop/freefall/Makefile`
[8] Freefall BENCHMARKS, “Planner models on fixture tasks (partial)”: `/Users/tom/Desktop/freefall/BENCHMARKS.md`；原始结果 `/Users/tom/Desktop/freefall/benchmarks/models/partial.json`；模型选择 `/Users/tom/Desktop/freefall/src/freefall/model_picks.json`
[9] Freefall BENCHMARKS, “Offline speed tests” 与 “Push to talk” 表: `/Users/tom/Desktop/freefall/BENCHMARKS.md`
[10] OSWorld 2.0 项目页与论文（108 个长流程任务、约 1.6 小时人类中位时间、失败模式）: https://osworld-v2.xlang.ai/ ; arXiv:2606.29537
[11] Freefall SECURITY.md（密码字段浏览器路径尚未在真实 Mac 验证）: `/Users/tom/Desktop/freefall/SECURITY.md#L14`
[12] Freefall 系统 prompt 把屏幕/AX/转录标为 untrusted data: `/Users/tom/Desktop/freefall/src/freefall/brain/prompt.py#L75`
[13] Freefall 当前 routine 实现与 issue #140（已保存 routine 的定时运行）: `/Users/tom/Desktop/freefall/src/freefall/tasks/routines.py`；https://github.com/walidboulanouar/freefall/issues/140
[14] Freefall 发布自述“用 Skydive 30 分钟逆向出开源替代”的原始帖: https://x.com/WalidBou07/status/2132636600739778992
[15] Freefall 默认屏幕捕获为 4 FPS: `/Users/tom/Desktop/freefall/src/freefall/capture/capturer.py#L28`
[16] Saad Kamal, *Where the milliseconds go in Opensky*（Gemini Live 1 FPS、公开 OpenAI API 无同等持续桌面会话）: https://saadkamal.github.io/opensky/inside-opensky/
