# 视角：引擎 / 虚拟世界运行时可维护性

- **日期**：2026-12-18（Asia/Shanghai）
- **问题（简述）**：为支撑已确认产品目标（全面培养虚拟世界；学玩一体；RP 探索；孩子自汇总；系统给成长体系/反馈/下一任务），引擎侧 AI 与前瞻世界模型各有哪些一手事实？对可维护分层、状态机、校验门、与现有前端边界意味着什么硬约束与可推翻假设？必须含零新增/复用现状基线。

---

## 方法说明（本笔记打开过的来源）

**本仓库（一手）：**

- `/agent/repos/chinese_learning/package.json`
- `/agent/repos/chinese_learning/src/App.tsx`
- `/agent/repos/chinese_learning/src/pages/Home.tsx`
- `/agent/repos/chinese_learning/src/pages/ChineseIdiomGame.tsx`
- `/agent/repos/chinese_learning/src/types/game.ts`
- `/agent/repos/chinese_learning/src/services/openRouterService.ts`
- `/agent/repos/chinese_learning/src/services/chatService.ts`
- `/agent/repos/chinese_learning/src/services/ollamaService.ts`
- `/agent/repos/chinese_learning/src/services/characterService.ts`
- `/agent/repos/chinese_learning/src/config/config.ts`
- `/agent/repos/chinese_learning/requirement.md`
- `/agent/repos/chinese_learning/README.md`
- 目录探查：无 `server/`、无 `backend/`

**确认目标（仅读提案已确认批次）：**

- `/agent/repos/chinese_learning/.dev/changes/2026-12-18-phase1-bff-ai-modes/proposal.md`
- 共同 brief：`.../research/brief.md`

**引擎/平台官方文档：**

- Unity Sentis（Inference Engine 显示名变更）：https://docs.unity3d.com/Packages/com.unity.ai.inference@2.6/manual/index.html ；workflow：`.../understand-sentis-workflow.html`
- Unity Behavior：https://docs.unity3d.com/Packages/com.unity.behavior@1.0/manual/behavior-graph.html
- Unreal PCG：https://dev.epicgames.com/documentation/unreal-engine/procedural-content-generation-framework-in-unreal-engine
- MetaHuman 文档入口：https://dev.epicgames.com/documentation/metahuman/metahuman-documentation
- NVIDIA ACE for Games：https://developer.nvidia.com/ace-for-games
- Roblox AI on Roblox / Assistant：https://create.roblox.com/docs/ai/accelerated-workflows ；https://create.roblox.com/docs/assistant/guide
- Godot Asset Library（社区插件，非引擎一等公民 AI 运行时）：https://godotengine.org/asset-library/asset/1629 （Godot RL Agents）等
- Minecraft Education Lesson Crafter Responsible AI FAQ：https://education.minecraft.net/en-us/lesson-crafter-ai

**前瞻世界模型一手论文/官方报告：**

- Genie（arXiv:2402.15391）：https://arxiv.org/abs/2402.15391 ；DeepMind 页：https://deepmind.google/research/publications/60474/
- Genie 2 官方博文：https://deepmind.google/blog/genie-2-a-large-scale-foundation-world-model/
- Genie 3 官方博文：https://deepmind.google/blog/genie-3-a-new-frontier-for-world-models/
- Oasis 官方站点：https://oasis-model.github.io/ ；Decart 发布：https://decart.ai/publications/oasis-interactive-ai-video-game-model
- GameNGen（arXiv:2408.14837）：https://arxiv.org/abs/2408.14837
- DIAMOND（NeurIPS 2024）：https://papers.neurips.cc/paper_files/paper/2024/hash/6bdde0373d53d4a501249547084bed43-Abstract-Conference.html ；项目页线索 diamond-wm.github.io

未把 Project store 里 ad-hoc 文当作一手出处。

---

## 1. 零新增 / 复用现状基线

> 本视角只陈述仓库事实；不据此拍板「要不要上引擎」。

### 1.1 栈与依赖边界 【事实】

- `package.json`：React 18、Vite 6、TypeScript、MUI、styled-components、framer-motion、`hanzi-writer`、`pinyin-pro`、axios、react-router-dom 等。**无** Unity / Unreal / Godot / Roblox / Three.js / Phaser / Babylon 等引擎或 3D 运行时依赖。
- 仓库根目录无 `server/`、`backend/`；应用形态是浏览器 SPA（`vite` 脚本）。
- `requirement.md` / `README.md` 自我定位为**工具型汉字学习**（笔顺、词典、拼音）；成就、进度持久化、后端存储等多处标为**待开发**。

### 1.2 前端路由与产品入口边界 【事实】

`src/App.tsx` 路由：

| 路径 | 页面组件 |
|------|----------|
| `/` | Home |
| `/character` | CharacterLearning |
| `/pinyin` | PinyinConverter |
| `/dictionary` | CharacterDictionary |
| `/chat` | Chat |
| `/game` | ChineseIdiomGame |
| `/idiom-puzzle` | ChineseIdiomPuzzle |

`Home.tsx` 把「智能对话」与「成语游戏/拼图」并列入口；提案反目标含「把 Chat 首页当主产品」——**现状仍有 Chat 路由与首页卡片**，属基线冲突事实，非本笔记方案。

### 1.3 「游戏」层：无独立运行时，状态在组件内 【事实】

- `ChineseIdiomGame.tsx`：成语表硬编码于组件常量 `IDIOMS`；交互状态为 `useState`（当前成语、输入格、分数、提示、说明）。正确性校验是**字符串相等**（用户输入 vs 当前成语），无独立状态机模块、无服务端权威状态、无可序列化世界快照。
- `src/types/game.ts`：成语拼图用的离散格子/答案结构（`IdiomMapItem`、`AnswerMapItem` 等），仍属**前端数据结构**，不是引擎场景图或 ECS。
- 【推断】现有「游戏」可维护边界 = React 页面组件 + 本地数组；任何「虚拟世界」若要复用，只能复用 UI/语文工具与 LLM 调用模式，**不能**复用尚不存在的引擎分层。

### 1.4 AI 调用挂点：浏览器直连 LLM，非引擎侧 【事实】

- `openRouterService.ts`：浏览器 `fetch` → `https://openrouter.ai/api/v1/chat/completions`；API Key 来自 `import.meta.env.VITE_OPENROUTER_API_KEY`（`config.ts`）。
- `chatService.ts` / `ollamaService.ts`：浏览器侧访问 Ollama（`VITE_OLLAMA_API_URL`，默认值为局域网地址形态）；用于对话流式与汉字释义 JSON。
- `characterService.ts`：从 jsDelivr 拉取 `hanzi-writer-data` JSON，与 LLM 无关。
- 【事实】无游戏引擎 Worker、无 ONNX/Sentis 类本地推理包、无 NPC 行为树运行时。
- 【推断】「零新增」路径上，AI 只能继续挂在**页面服务层（services）→ Chat/词典 UI**；成长体系/下一任务若要可校验，现状缺少持久化与权威状态层（`requirement.md` 亦标明进度/成就/后端待开发）。

### 1.5 与「引擎可维护分层」对照的缺口 【事实】+【推断】

| 可维护要素 | 本仓库现状 | 标签 |
|------------|------------|------|
| 表现层（UI） | React 页面/组件 | 【事实】 |
| 学习工具层 | hanzi-writer / pinyin-pro | 【事实】 |
| 离散玩法状态 | 组件 `useState` + 硬编码题库 | 【事实】 |
| 权威状态 / 校验门 | 基本无（客户端字符串比） | 【事实】 |
| 行为/任务图 | 无 | 【事实】 |
| 世界/场景运行时 | 无 | 【事实】 |
| 引擎侧推理 | 无 | 【事实】 |
| 成长体系挂点 | 文档待开发；代码未见 | 【事实】 |

【推断】从可维护性看，「零新增」只能支撑工具页与轻量前端迷你游戏；已确认的「虚拟世界 + 系统成长/反馈/下一任务」若要可测、可回归，必然触及**尚不存在的权威状态与校验门**——是否用商业引擎实现，提案工程批次**未确认**，本笔记不选。

---

## 2. 游戏/虚拟世界引擎侧 AI 参与（一手）

> 焦点：AI 能挂在哪一层；对状态机/校验门/与前端边界的含义。不选引擎。

### 2.1 分层地图（本视角归纳的「挂点」）

| 层 | 职责 | 引擎侧 AI 常见挂点（官方能力） | 可维护性含义 |
|----|------|--------------------------------|--------------|
| L0 表现/资产 | 网格、材质、数字人外观 | MetaHuman 装配；Roblox mesh/material 生成（创作期） | 可变外观；不宜承载学习对错 |
| L1 世界内容生成 | 地形/生物群系/关卡布局 | Unreal PCG；Roblox procedural/interactive 3D models | 布局可变；需与玩法规则解耦 |
| L2 物理/规则仿真 | 碰撞、计时、胜负条件 | **传统引擎确定性仿真**（非 LLM） | 可回归；校验门应锚定此层或之上的离散状态 |
| L3 智能体行为 | NPC 任务序列、决策 | Unity Behavior 行为图；ACE Game Agent / LLM function calling | 行为可组合；输出须经校验再写状态 |
| L4 感知-表达管道 | ASR → LLM → TTS → 表情 | NVIDIA ACE 插件链；Roblox TTS/STT/Text generation | 对话/表演层；文本常需过滤门 |
| L5 本地/云端推理后端 | 张量进、张量出 | Unity Sentis（ONNX 等）；ACE In-Game Inferencing | **不替代**离散游戏状态 |
| L6 创作期辅助 | 编辑器脚本/资产生成 | Roblox Assistant；Unreal MCP/PCG+LLM 工作流；Minecraft Lesson Crafter（教师侧） | 影响生产效率；默认不进儿童运行时权威路径 |

【推断】可维护原则：生成类 AI 挂 L0/L1/L4/L6；**权威学习结果、成长进度、下一任务**应挂在可序列化、可断言的离散状态（L2 旁或之上），经**校验门**写入，而不是直接信任 L4/L5 原始输出。

### 2.2 Unity 【事实】

- **Sentis**（包显示名曾为 Inference Engine，2.4 起显示名改回 Sentis；代码命名空间 `Unity.InferenceEngine`）：导入训练好的网络，在 CPU/GPU 上**实时推理**；支持 ONNX（opset 7–25）、LiteRT、部分 PyTorch（Core ATen）。工作流：Load model → Tensor 输入 → Worker → Schedule → PeekOutput。出处：Sentis overview / workflow 官方手册。
  - 【推断】挂点 = **L5 推理后端**；输入输出是张量，与「汉字对错 / 成长节点」之间必须另有适配与校验。
- **Unity Behavior**：官方行为图包；节点分控制流与动作；自 Start 向下执行，动作可成功/失败。出处：Behavior graphs 手册。
  - 【推断】挂点 = **L3 智能体行为**；适合 RP NPC「做什么」，不适合单独充当知识权威。

### 2.3 Unreal / MetaHuman / NVIDIA ACE 【事实】

- **PCG Framework**：官方程序化内容工具集，用于建筑、生物群系直至整个世界；强调可扩展与和传统管线融合。出处：Epic PCG 文档。挂点 ≈ **L1**。
- **MetaHuman**：官方数字人创建/动画/在 UE5 中使用的完整框架。出处：MetaHuman Documentation。挂点 ≈ **L0 表现**。
- **NVIDIA ACE for Games**：面向游戏角色的语音、智能、动画 AI 套件；UE5 有 Audio2Face、ASR、LLM、TTS 等插件；**Game Agent SDK** 提供 Agent / Chat / RAG API，用于把 NPC 接到 **game state、上下文知识与模型驱动动作**；另有 In-Game Inferencing（与图形负载并排调度推理）。出处：developer.nvidia.com/ace-for-games。
  - 【事实】厂商明确把「角色智能」与「游戏状态连接」分开表述（Agent SDK ↔ game state）。
  - 【推断】对可维护性：ACE 适合挂 **L4 + 部分 L3**；成长体系仍应落在游戏状态侧，LLM 只提议、校验门提交。

### 2.4 Godot 【事实】+【不确定】

- 官方 Asset Library 可见 **Godot RL Agents**（游戏 ↔ Python RL 框架桥）、**MLGodotKit**、**Godot AI Kit**、**Godot Native Reinforcement Learning（ncnn）** 等**社区**资源。
- 【事实】未见与 Unity Sentis 同级的、引擎一等公民「通用 ONNX 推理包」作为本调研抽查的官方核心手册主线。
- 【不确定】Godot 未来是否提供官方统一推理栈；本笔记不以社区插件成熟度代替官方承诺。

### 2.5 Roblox 【事实】

- **Assistant（Studio）**：创作期 LLM + 可对 data model 执行命令（改脚本/物体、生成 mesh/材质等）。出处：create.roblox.com/docs/assistant/guide。挂点 ≈ **L6**。
- **运行时**：官方「AI on Roblox」列出 TTS、STT、以及用 LLM 驱动 NPC 对话；并写明生成文本须经 `TextService:FilterStringAsync()`。出处：accelerated-workflows。挂点 ≈ **L4 + 强制文本校验门**。
- 【推断】平台已把「过滤」建成硬门；教育产品若自建栈，对等物是**内容/任务校验门**，不是仅靠提示词。

### 2.6 Minecraft Education 【事实】

- **Lesson Crafter**：面向**教师**的教案生成（Azure OpenAI）；年龄输入限制、仅教育者访问、标准对齐有局限（FAQ 自述）。出处：Lesson Crafter Responsible AI FAQ。
- 【事实】该 AI 挂在**教育者备课工具链**，不是儿童客户端内的世界仿真器。
- 【推断】对「孩子自汇总 / 系统下一任务」：可参考「成人侧生成 → 人工/规则采纳」模式；不可直接当作运行时世界模型证据。

### 2.7 与本仓库前端边界 【推断】（基于 §1 事实）

- 现状边界：`pages/*` ↔ `services/*` ↔ 外部 LLM/CDN。
- 若未来引入引擎运行时（未确认），可维护切分通常是：
  - **浏览器前端**：账户/家长视图、工具页（笔顺等已有资产）、轻 UI。
  - **世界运行时**：场景、RP、物理/规则、行为图。
  - **权威服务（无论是否称 BFF）**：成长进度、任务发放、校验门——引擎内 AI **提案**，服务端/权威层 **落账**。
- 【不确定】权威层落在引擎内权威 Actor、还是独立后端：工程批次未确认。

---

## 3. 前瞻 AI 世界模型 × 引擎可维护性

> 只讨论与**运行时可维护性**的交叉：像素/潜空间动力学 vs 离散游戏状态。

### 3.1 一手能力与局限

| 系统 | 一手要点 | 标签 |
|------|----------|------|
| **Genie** (2024) | 无标注互联网视频训练的生成式可交互环境；时空 tokenizer + 自回归动力学 + latent action；逐帧动作；约 11B。arXiv:2402.15391 | 【事实】 |
| **Genie 2** | 单图提示 → 可玩 3D；键鼠动作；自回归潜空间扩散；一致性多约至约 1 分钟量级（示例常 10–20s）；蒸馏版可实时但质量下降。DeepMind 博文 | 【事实】 |
| **Genie 3** | 文本提示世界；约 24fps、720p；一致性约数分钟；**promptable world events**；限制含：有限动作空间、多主体交互难、文字渲染弱、交互时长仅数分钟级；研究预览。DeepMind 博文 | 【事实】 |
| **Oasis** | 「没有物理引擎，只有基础模型」；键鼠条件自回归帧；约 20fps；公开称误差会随自回归累积；精确背包/物体控制困难。oasis-model.github.io | 【事实】 |
| **GameNGen** | 扩散模型驱动的实时「神经游戏引擎」；在 DOOM 上；约 20fps/单 TPU；多分钟轨迹；人评难辨短片真伪。arXiv:2408.14837 | 【事实】 |
| **DIAMOND** | 扩散世界模型上训 RL；Atari 100k；亦可作交互神经游戏引擎（CS:GO 静态录像训练示例）。NeurIPS 2024 | 【事实】 |

以上材料**均未**把儿童语文教育虚拟世界列为已交付产品场景。【事实】研究定位以 agent 训练/神经游戏引擎演示为主；Genie 3 博文提到教育/训练**可能性**，同时标明有限预览与责任流程。【不确定】教育落地时间表与合规形态。

### 3.2 对可维护性的交叉结论

1. **状态表示冲突**【事实】+【推断】  
   - 经典引擎：显式场景图 / 组件状态 / 可断言规则（「门是否打开」「汉字是否写对」）。  
   - 视频世界模型：下一帧在潜空间/像素中生成；Oasis 明确**无独立物理引擎**。  
   - 【推断】「孩子是否完成探索目标」「系统下一任务是什么」若只存在于像素一致性中，则**无法**做确定性回归测试与审计。

2. **误差累积是结构属性**【事实】  
   - Oasis：自回归误差雪球；Genie 3：自回归不精确会随时间累积，时长限制为数分钟级。  
   - 【推断】长周期「成长体系」不宜把权威进度存在世界模型隐状态里。

3. **可挂层 vs 不可挂层**【推断】  
   - 可探索挂点：概念原型、氛围预览、非计分探索皮肤（L0/L1 灵感）。  
   - 不可作为权威：计分、熟练度、任务完成、安全叙事边界、孩子「自汇总」是否被系统误判为完成。

4. **与引擎侧 AI（§2）的关系**【推断】  
   - Sentis/ACE/Behavior/PCG 仍假定**外部仍有离散游戏状态**可读写。  
   - Genie/Oasis/GameNGen 类路线是在**替换** L2 仿真器本身。  
   - 对已确认目标（系统给反馈与下一任务；反程式化但仍要体系），【推断】离散状态 + 校验门与「神经帧引擎」是两条可维护性对立轴；可并存于原型，不可混为同一权威源。

5. **儿童场景**【不确定】  
   - 一手论文/博文未给出儿童安全过滤、知识点对齐、学业审计的运行时规范；不可从演示帧率外推产品可维护性。

---

## 4. 硬约束 vs 可推翻假设

面向**已确认产品目标**落地时，本视角从运行时可维护性拆分：

### 4.1 硬约束（第一性：不满足则目标不可稳健运行）

1. **权威学习/成长状态必须可序列化、可断言**——否则「反馈 / 下一阶段任务 / 体系在变化中夯实」无法回归与审计。【推断·强】（由目标语义 + §1 缺口推出）
2. **AI 开放推挑战的输出不得直接写权威状态**——须经校验门（规则、允许列表、教师/家长策略、或二次模型投票等，具体机制未确认）。【推断·强】（反「假学真玩」+ Roblox 强制 Filter 类比）
3. **表现层生成（数字人/地形/对话文案）与胜负/掌握度解耦**——L0/L1/L4 变化不应静默改写 L2 规则结果。【推断·强】
4. **零新增基线没有世界运行时**——「全面培养虚拟世界」不能仅靠现有 7 个路由 SPA 声明完成；要么扩展运行时，要么重新定义「世界」为非引擎隐喻。【事实】+【推断】
5. **浏览器暴露 LLM Key / 直连模式**（`VITE_OPENROUTER_API_KEY`）与儿童产品运维/密钥治理冲突风险——属工程安全硬约束信号；是否 BFF 未确认，但「密钥不能当公开前端配置」是普遍约束。【事实】配置形态 +【推断】安全含义
6. **视频世界模型目前时长/文字/多主体限制**（Genie 3 Limitations）使其不能单独承载长程课程与清晰汉字文本权威。【事实】局限 +【推断】产品映射

### 4.2 可推翻假设（可被工程批次或新证据推翻）

1. 「虚拟世界」必须等于 Unity/Unreal/Godot/Roblox 之一。——可能是强叙事 2D、Web 场景图、或分阶段隐喻。【可推翻】
2. 必须引入本地引擎推理（Sentis/ACE）才能做 RP。——RP 也可纯脚本分支 + 云端 LLM。【可推翻】
3. 成长体系必须在首日进入 3D 运行时。——可先权威状态服务 + 现有工具页，世界表现后置。【可推翻】
4. 前瞻世界模型 1–2 年内可产品级替换离散物理。——研究预览与误差累积事实下存疑，但是**假设**可被未来模型推翻。【可推翻】
5. 现有成语游戏组件状态可演变成世界状态机核。——可能推倒重来。【可推翻】
6. Chat 路由必须移除才满足反目标。——也可能降权/改入口信息架构而非删除能力。【可推翻】（反目标是产品定位，不是文件删除令）

---

## 5. 本视角认为不该做的事（不作产品拍板）

1. **不该**把 Genie/Oasis/GameNGen 类帧预测输出当作「是否学会 / 任务是否完成」的权威源。  
2. **不该**在缺少离散状态机与校验门时，把 LLM 对话直接接到「下一阶段任务落账」。  
3. **不该**将引擎侧 L4 管道（ASR/TTS/表情）与 L2 规则胜负绑死在同一无边界模块，导致无法单测。  
4. **不该**在零引擎基线上假装「已有虚拟世界运行时可复用」。  
5. **不该**用创作期 Assistant/Lesson Crafter 的能力清单，替代运行时儿童体验架构证据。  
6. **不该**为赶「AI 世界」把所有逻辑搬进行为图或提示词，消灭可断言的数据层。  
7. **不该**在调研阶段把密钥、内网默认地址写进用户可见方案正文（本稿仅作存在性引用，已避免粘贴密钥值）。

---

## 6. 只有用户能决定的问题

1. 「虚拟世界」的技术隐喻边界：必须可导航 3D，还是学玩一体的多场景叙事即可？  
2. 权威成长状态放在：独立后端 / 引擎内权威模拟 / 仅设备本地？工程批次是否启动？  
3. 引擎侧 AI 预算优先挂哪一层：L3 行为、L4 对话表演、L1 内容生成，还是暂缓引擎、先巩固离散任务图？  
4. 前瞻世界模型：允许进入儿童可见路径的最高级别是什么（内部原型 / 非计分氛围 / 禁止）？  
5. 现有 Chat、成语小游戏在目标体验中的去留与降权方式？  
6. 校验门的人机边界：家长/教师是否进入「采纳 AI 挑战」环路？

---

## 7. 本视角依赖的隐含假设（供第 2 轮互挑）

1. **可维护的教育虚拟世界必须保留一条离散、可断言的状态带**；纯像素一致性不足以支撑「体系化反馈与下一任务」。  
2. **厂商引擎 AI（Sentis/Behavior/PCG/ACE/Roblox 文本过滤）默认设计为「嵌入经典运行时」**，而不是取代状态权威。  
3. **本仓库短期仍以 Web 前端为边界**；跨运行时（浏览器↔引擎）的契约成本会被算进可维护性，而非可忽略。  
4. **「AI 开放推挑战」与「反程式化刷门」同时成立**，意味着挑战生成可随机/可生成，但**采纳与计分**必须门控——二者不是二选一。  
5. **一手研究世界模型的演示帧率与时长上限**，在无相反产品级白皮书前，应视为儿童长程产品的风险信号而非可忽略细节。

---

*角色：dev-researcher · 精简蜂群视角「引擎/运行时可维护性」· 第 1 轮独立笔记。不读其他 perspective-*.md；不写代码；不代替用户选方案。*
