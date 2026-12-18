# 视角：产品 / 落地效率

- **日期**：2026-12-18（Asia/Shanghai）
- **问题（简述）**：引擎侧 AI 参与与前瞻 AI 世界模型，各有哪些一手事实能直接支撑——或明显错位——已确认目标（全面培养虚拟世界；学玩一体；RP 探索；孩子自汇总；系统成长/反馈/下一任务；背后知识体系化）？对落地有何硬约束与可推翻假设？须含零新增/复用现状基线。

---

## 方法说明（本视角打开的来源）

**本仓库（一手）**

- `/agent/repos/chinese_learning/package.json`
- `/agent/repos/chinese_learning/src/App.tsx`
- `/agent/repos/chinese_learning/src/pages/Home.tsx`
- `/agent/repos/chinese_learning/src/pages/Chat.tsx`、`CharacterLearning.tsx`、`ChineseIdiomGame.tsx`、`ChineseIdiomPuzzle.tsx`
- `/agent/repos/chinese_learning/src/services/openRouterService.ts`、`chatService.ts`、`ollamaService.ts`、`config/config.ts`
- `/agent/repos/chinese_learning/README.md`、`requirement.md`
- 共同 brief：`.dev/changes/2026-12-18-phase1-bff-ai-modes/research/brief.md`
- 已确认目标：同变更 `proposal.md`（仅目标/内容批次）

**引擎 / 平台官方或厂商一手**

- Unity Muse Behavior 文档（行为图 + 生成式分支）：https://docs.unity3d.com/Packages/com.unity.muse.behavior@0.11/manual/index.html ；gen-ai branch：同包 `gen-ai-behavior-graph.html`
- Unity AI（Muse 日落、Assistant / Generators / Inference Engine）：https://store.unity.com/cn/configure-plan/unity-muse
- Unreal MCP / Assistant / PCG+LLM：https://dev.epicgames.com/documentation/unreal-engine/unreal-mcp-in-unreal-editor ；AI Features 总览同站
- MetaHuman Animator：https://dev.epicgames.com/documentation/metahuman/metahuman-animator
- Roblox Text Generation API（DevForum 公告）：https://devforum.roblox.com/t/beta-introducing-text-generation-api/3556520 ；扩展访问与「extended interactions → Restricted」：https://devforum.roblox.com/t/text-generation-api-beta-expanding-access/3952348 ；RDC 2025 TTS/STT+NPC：https://about.roblox.com/newsroom/2025/09/roblox-rdc-2025
- Valve AI Director（Mike Booth，AIIDE/GDC 材料，Valve CDN）：https://cdn.akamai.steamstatic.com/apps/valve/2009/ai_systems_of_l4d_mike_booth.pdf
- Duolingo Birdbrain 官方博文：https://blog.duolingo.com/learning-how-to-help-you-learn-introducing-birdbrain/ ；IEEE Spectrum 技术说明：https://spectrum.ieee.org/duolingo ；Method whitepaper：https://duolingo-papers.s3.amazonaws.com/reports/Duolingo_whitepaper_duolingo_method_2023.pdf

**论文 / 官方研究技术说明**

- Park et al. Generative Agents，arXiv:2304.03442：https://arxiv.org/abs/2304.03442
- Bruce et al. Genie（ICML 2024）：https://proceedings.mlr.press/v235/bruce24a.html
- DeepMind Genie 2 官方博客：https://deepmind.google/blog/genie-2-a-large-scale-foundation-world-model/
- Oasis（Decart/Etched 项目页）：https://oasis-model.github.io/
- Stealth literacy via games（iSTART，Computers 2023）：https://www.mdpi.com/2073-431X/12/7/130
- CDKVMN reading-game KT（LAK 2024 DOI）：https://doi.org/10.1145/3657604.3664674
- TLSQKT literacy tracing，arXiv:2510.22488：https://arxiv.org/pdf/2510.22488
- LLMKT dialogue KT，arXiv:2409.16490；LKT，arXiv:2406.02893；LLM learner performance，arXiv:2403.14661；conversation tutoring + student modeling，arXiv:2403.14071
- Chi & Wylie ICAP（self-explaining = constructive）：https://csi.asu.edu/wp-content/uploads/2018/01/ChiWylie2014ICAP.pdf
- 儿童自我解释与编码（Calin-Jageman & Ratner 类实验 PDF 线索）：自解释效应在幼儿加法游戏中的编码优势（一手 PDF 可读摘要）

**未读**：其他 `perspective-*.md`；store ad-hoc 文档不作一手出处。

---

## 1. 零新增 / 复用现状基线

> 仅陈述本仓库一手事实，对照 `proposal.md` 已确认目标/反目标；**不**据此拍板工程。

### 1.1 技术形态（事实）

| 信号 | 路径 / 证据 | 与目标的关系 |
|------|-------------|--------------|
| Web 工具栈，无游戏引擎依赖 | `package.json`：React 18、Vite 6、TS；依赖含 `hanzi-writer`、`pinyin-pro`、`framer-motion`、MUI；**无** Unity/Unreal/Godot/Roblox/Three/Phaser 等 | 【事实】现状不是「引擎内虚拟世界」；【推断】任何引擎侧 AI 层都是**新增能力面**，不是零成本复用 |
| 路由为工具+对话+两款成语玩法 | `src/App.tsx`：`/` `/character` `/pinyin` `/dictionary` `/chat` `/game` `/idiom-puzzle` | 【事实】入口是功能导航，不是统一世界场景 |
| AI 仅浏览器直连 LLM | `openRouterService.ts` → OpenRouter Chat Completions；`ollamaService.ts` → 局域网 Ollama；`config.ts` 含 API Key / Ollama URL | 【事实】无独立游戏运行时、无服务端成长状态机；AI = 对话/释义生成 |
| 无进度持久化符号 | `src/` 内未检出 `localStorage`/`sessionStorage`/成就/成长体系实现；`README.md`「待实现」列用户账户、学习进度、数据统计 | 【事实】「成长体系 + 反馈 + 下一阶段任务」在代码层基本为空 |

### 1.2 页面 ↔ 已确认目标映射

| 已确认目标簇 | 现状已有（可复用线索） | 明显缺口 / 错位 |
|--------------|------------------------|-----------------|
| **全面培养虚拟世界**（语文入口，多维素养） | 汉字书写（`CharacterLearning.tsx` + hanzi-writer）、词典/拼音工具、成语玩法 | 【事实】产品自称「汉字学习助手」（`README.md`/`Home.tsx` 标题）；无德智体美劳/情商等维度承载物；无共享世界状态 |
| **学玩一体 · 反学玩隔离** | 同应用内并存「练习页」与「游戏页」 | 【事实】`Home.tsx` 用分卡片把「汉字学习 / 词典 / 拼音 / 智能对话 / 成语游戏 / 拼图」并列——结构上是**学一块、玩一块、聊一块**；【推断】与反「学玩隔离」张力大 |
| **RP 带动主动探索** | 无角色扮演场景、无 NPC、无任务叙事 | 【事实】空白；Chat 是通用中文教学助手提示词（`chatService.ts` `THINKING_PROMPT`），非角色世界 |
| **孩子自己汇总知识** | 无孩子侧归纳/作品夹/反思出口 | 【事实】Chat/释义由模型**直接给出**结构化答案；成语正确后系统弹出 `explanation`（`ChineseIdiomGame.tsx`）——偏「系统交卷式结论」 |
| **系统：辅助 + 成长 + 反馈 + 下一任务** | 游戏内即时对错反馈；拼图有「第 N 关 / 跳过 / 下一关」（`ChineseIdiomPuzzle.tsx`） | 【事实】关卡推进是**本地题库门禁**（`idiom_map.json`），非成长体系；无跨页熟练度、无下一阶段任务编排；`requirement.md` 成就/进度仍为待开发 |
| **一花一世界 · AI 开放推挑战 · 熟练度按需** | 无 | 【事实】无开放挑战导演；拼图关卡序列接近「程式化刷门」形态——与已确认**反目标**「程式化刷门」存在产品张力（基线事实，非方案） |
| **反目标：Chat 不当主产品** | `Home.tsx` 仍有「智能对话」入口；`/chat` 路由完整 | 【事实】与反目标并存——brief 已标为基线冲突，须产品层决定主入口叙事，而非默认强化 Chat |

### 1.3 基线结论（产品落地效率视角）

【事实】零新增前提下，可复用的是：**汉字交互书写组件、拼音/词典工具、浏览器 LLM 调用管道、成语交互玩法原型、儿童向视觉主题**。  
【事实】不可复用为「虚拟世界」的：统一世界状态、RP、自汇总回路、成长/下一任务编排、引擎运行时。  
【推断】若以确认目标衡量「落地效率」，最大杠杆不是先换引擎栈，而是**先消解 Home 的工具目录心智**与**学/玩/聊割裂**——否则任何引擎 AI 都会被装进「又一个工具入口」。

---

## 2. 引擎侧 AI 参与 → 产品目标映射

分层仅作**事实分类**（编辑器生成 / PCG / 运行时 NPC / AI Director / 教育平台自适应），**不**选栈。

### 2.1 全面培养虚拟世界（开放入口 · 成就 · 收尾 · 体系随演进夯实）

| 层 | 【事实】一手证据 | 【推断】对目标 | 【不确定】 |
|----|------------------|----------------|------------|
| **编辑器生成** | Unity Muse Behavior：可用自然语言生成行为图分支以控制 NPC/编排场景事件（官方包文档）；Unity AI 将 Muse 能力收拢为 Assistant + Generators（资源生成）+ Inference Engine（原 Sentis，本地推理）；UE Unreal MCP：编辑器内 MCP 工具可驱动 Actor/Blueprint/PCG/Sequencer；MetaHuman Animator：音视频驱动角色表演 | 利于**快速填充世界内容与角色表演**，支撑「开放入口」的内容密度 | 编辑器 AI ≠ 儿童教育世界；内容质量与文化/年龄适宜性无官方教育保证 |
| **PCG + LLM** | UE 文档明确「Working with PCG and LLMs Using Unreal MCP」工作流条目 | 可支撑「一花一世界」的**场景多样性**制作效率 | 程序多样性 ≠ 素养多维覆盖；无证据说明 PCG 自动对齐德智体美劳 |
| **运行时 NPC** | Roblox Text Generation API：运行时 LLM 驱动 NPC 对话/任务给予/教程问答；官方强调安全审核与内容分级；RDC 2025 叠加 TTS/STT 可做声文 NPC | 直接支撑**探索中的对话伙伴**体验 | 早期 API **英文限定**（2025-03 公告）；「extended interactions」体验须 Restricted 评级——与儿童产品受众可能冲突 |
| **教育平台（非引擎但同类「系统职责」）** | Duolingo Birdbrain：估计题目难度与学习者能力，驱动 Session Generator 组课；白纸写明个性化、反馈、合适难度 | 支撑「反馈 + 下一任务」的**产业级先例**，但产品形态是**课程/练习流**，不是开放虚拟世界 | 迁移到「全面培养世界」需重定义知识组件；儿童中文素养专用证据弱（见 §3） |

### 2.2 学玩一体 · 潜移默化 · 反学玩隔离

| 层 | 【事实】 | 【推断】 | 【不确定】 |
|----|----------|----------|------------|
| **AI Director** | Valve L4D AI Director：按玩家「情绪强度」在 Build-up / Peak / Relax 间调节威胁与节奏，目标是可重玩戏剧节奏而非固定刷怪表（Booth 幻灯） | **机制类比**「AI 开放推挑战」：挑战由情境导演触发，而非死板题库门；可把「学习挑战」嵌进节奏波谷/波峰 | L4D 是生存射击；无一手证据证明同一算法直接提升语文学习；误用易变成「娱乐节奏包装刷题」→ 撞反目标「假学真玩」 |
| **运行时 NPC + 关卡内任务** | Roblox 公告示例：quest giver 动态对话、interactive tutorial | 挑战可发生在**玩的过程中**，减少「学完再玩」割裂 | 若首页仍是工具目录 + Chat，引擎内学玩一体会被外层 IA 抵消（对照本仓库 Home） |
| **编辑器生成** | 行为图/生成资源加速内容 | 缩短「玩法内嵌知识点」的制作周期 | 不自动保证学玩一体设计；可能加速生产出更多隔离小游戏 |

### 2.3 RP 探索（角色扮演带动主动探索）

| 层 | 【事实】 | 【推断】 | 【不确定】 |
|----|----------|----------|------------|
| **运行时 NPC** | Roblox Text Gen / Studio Assistant（创作侧）+ TTS/STT：官方明确 NPC 对话与沉浸交互用例 | 最接近「RP 伙伴」的**引擎产品化能力** | 儿童中文 RP、文化安全、幻觉导致错误字词——平台安全层是否足够，一手未证明教育场景 |
| **编辑器行为 AI** | Muse Behavior 控制多角色交互、触发情境事件 | 支撑脚本化 RP 事件图 + AI 辅助编写 | 运行时可信度取决于是否脱离编辑器、是否接 LLM |
| **MetaHuman 等表演管线** | 官方：实时/离线驱动面部与身体动画 | 提高 RP **临场感** | 临场感 ≠ 主动探索动机；无学习目标对齐证据 |

### 2.4 孩子自己汇总知识

| 层 | 【事实】 | 【推断】 | 【不确定】 |
|----|----------|----------|------------|
| 引擎 AI 各层 | 官方材料几乎全部描述 **系统/NPC 生成内容或行为**，而非「引导儿童产出自己的知识归纳」 | 引擎侧 AI **默认错位**于「孩子自汇总」——更易做成 AI 替孩子总结 | 可用引擎 UI 承载「孩子写/说/画总结」但那是**产品交互设计**，非引擎 AI 卖点；无厂商一手教育案例 |
| 对照本仓库 | `chatService` / 成语正确后系统给 `explanation` | 现状已偏向系统交付结论 | — |

→ **产品效率含义**【推断】：自汇总必须作为**独立交互目标**设计；不能指望「上了引擎 NPC」自然出现。

### 2.5 系统成长 / 反馈 / 下一阶段任务 · 背后知识体系化

| 层 | 【事实】 | 【推断】 | 【不确定】 |
|----|----------|----------|------------|
| **教育平台自适应** | Birdbrain + Session Generator：正确率预测 → 选合适难度练习；A/B 显示学习与参与同时提升（Duolingo 博文 / IEEE） | 与「反馈 + 下一任务 + 熟练度按需」**高度同构** | 体系是「语言技能组件」，不是「全面素养虚拟世界」本体 |
| **AI Director** | 按强度调节内容投放 | 可作「下一挑战时机」的节奏器，**不是**知识追踪器 | 与 KT/熟练度模型如何接合无一手标准 |
| **引擎编辑器/PCG** | 内容生产加速 | 支撑「体系在变化中夯实」的**内容供给速度** | 不提供学习者模型 |

### 2.6 本节总表（支撑 / 错位）

| 目标簇 | 相对直接支撑的引擎/平台层 | 明显错位风险 |
|--------|---------------------------|--------------|
| 虚拟世界密度与开放入口 | 编辑器生成、PCG+LLM、MetaHuman | 做成「炫技沙盘」无收尾/成就结构 |
| 学玩一体 | AI Director 类节奏、玩法内 NPC 任务 | 外层工具目录 + 内层刷关仍隔离 |
| RP 探索 | 运行时 NPC 文本/语音 | Chat 首页化；儿童分级限制（Roblox extended） |
| 孩子自汇总 | （引擎层弱） | NPC/LLM **替答** |
| 成长·反馈·下一任务 | Birdbrain 类学生模型 + 任务编排；Director 作节奏 | 纯引擎无 KT；拼图关卡式「下一关」≠ 成长体系 |
| 背后知识体系化 | 教育平台/KT 传统（见 §3） | 世界模型/生成视频不编码课标知识图 |

---

## 3. 前瞻世界模型 → 产品目标映射

仅列有一手出处者；**明确儿童中文素养证据缺口**。

### 3.1 Generative Agents（社会模拟代理）

- 【事实】Park et al. (arXiv:2304.03442)：LLM + memory stream + reflection + planning；沙盒小镇中涌现邀约、约会、聚会等社会行为；评估侧重**可信行为**，非学习收益。
- 【推断】可支撑「RP 世界里他者持续存在、开放探索」的**架构意象**；reflection 记忆与「体系随时间夯实」有弱类比。
- 【不确定 / 证据缺口】**无**儿童受试、**无**中文素养、**无**学玩一体或自汇总指标；长程一致性与成本问题在原文亦承认挑战。
- **错位**：若把 generative agents 当主产品，易滑向「和 AI 角色聊天」——撞反目标「Chat 首页当主产品」。

### 3.2 基础世界模型（Genie / Genie 2 / Oasis）

- 【事实】Genie（Bruce et al., ICML 2024）：从无标注视频学可控交互环境（tokenizer + latent action + dynamics）。
- 【事实】Genie 2（DeepMind 2024-12 官方博客）：单图提示生成可玩 3D；人类或智能体键鼠操控；一致性多约数十秒至约一分钟；定位为**智能体训练/评估与原型**，非儿童教育产品。
- 【事实】Oasis（oasis-model.github.io）：实时约 20fps 的交互视频世界，无传统物理引擎，依赖大模型帧生成。
- 【推断】对「一花一世界」有**极强视觉叙事吸引力**；对「开放入口」原型验证 theoretically 快。
- 【不确定】**可控教学、汉字笔顺/字义正确性、成就收尾、知识体系**均无一手证据；短时程一致性与幻觉场景对儿童安全是开放风险。
- **错位**：世界模型优化的是「下一帧逼真/可控」，不是「下一学习任务」或「孩子归纳」；与「背后知识体系化」**目标函数不对齐**。

### 3.3 Stealth assessment（隐形测评）

- 【事实】Fang et al., *Stealth Literacy Assessments via Educational Games*（Computers 2023）：iSTART 游戏表现可预测标准化阅读测验分数；样本为 MTurk **成人**；强调测评嵌入玩法、降低「被考」感。
- 【推断】与「学玩一体 + 系统背后做评估/反馈」**同向**；可支撑「熟练度按需」而不强迫刷熟练度 UI。
- 【不确定 / 证据缺口】非儿童中文；非汉字书写；迁移到本产品的构念（字词句/文化/情商等）未验证。

### 3.4 Knowledge Tracing + LLM / Literacy Tracing

- 【事实】CDKVMN（LAK’24）：阅读策略游戏 Map Conquest，上下文嵌入 KT，追踪 paraphrasing/bridging 等策略掌握。
- 【事实】TLSQKT（arXiv:2510.22488）：将任务重定义为 Literacy Tracing，Transformer 双通道；实验含 literacy 相关私有数据，但**非**公开儿童中文课标场景。
- 【事实】LLMKT（arXiv:2409.16490）：对话辅导中 LLM 标注知识组件并做 KT，优于多种传统 KT；场景为 tutor–student **对话**。
- 【事实】LKT（arXiv:2406.02893）、Towards Modeling Learner Performance with LLMs（arXiv:2403.14661）、conversation tutoring + IRT 选题（arXiv:2403.14071）：证明 LLM 可参与学生建模与自适应出题/对话。
- 【推断】对「成长体系 + 反馈 + 下一任务 + 背后体系化」是**最直接的前瞻技术簇**；对话式 KT 与本仓库已有 Chat 管道有接口亲近性——但亲近性也可能强化 Chat 主产品风险。
- 【不确定 / 证据缺口】**儿童中文读写**、多维素养（德智体美劳等）标签体系、开放世界中的稀疏交互能否支撑稳定 KT，均缺一手。

### 3.5 自我解释 / 孩子自汇总（学习科学一手）

- 【事实】Chi & Wylie ICAP：self-explaining 属 **Constructive**——学习者生成超出材料的新信息；预测学习优于被动/浅层主动。
- 【事实】教育游戏中的自解释提示研究（如分数游戏 self-explanation prompts；物理游戏 self-explanation vs explanatory feedback）表明：提示设计好坏会**帮助或伤害**游戏进程与学习；并非「有提示即赢」。
- 【推断】与已确认「孩子自己汇总」**同向**；系统职责应是**提示与支架**，而非代为汇总（对照反「系统交卷式灌输」）。
- 【不确定】中文儿童、虚拟世界 RP 情境下的自汇总 UX 无直接 RCT 一手可引。

### 3.6 前瞻技术 × 目标：支撑度速览

| 目标簇 | 较直接 | 弱/错位 |
|--------|--------|---------|
| 虚拟世界 | Genie/Oasis 原型；Generative Agents 社会层 | 短时程、非教育目标函数 |
| 学玩一体 | Stealth assessment | 世界模型本身不保证「学」 |
| RP 探索 | Generative Agents；运行时 LLM NPC（引擎侧） | Chat 化风险 |
| 孩子自汇总 | ICAP / 自解释文献 | 生成式代理与世界模型默认「系统说」 |
| 成长·反馈·下一任务 | Birdbrain；KT+LLM；Literacy Tracing | Genie 类不提供学习者状态 |
| 知识体系化 | KT/Literacy Tracing 显式建模知识组件 | Generative Agents 记忆 ≠ 课标知识图谱 |

---

## 4. 硬约束 vs 可推翻假设（产品落地）

### 4.1 硬约束（第一性：现状 + 法规/平台/目标冲突，短时难假装不存在）

1. 【事实】本仓库**没有**游戏引擎运行时与持久成长后端；「虚拟世界」不能从零新增依赖中「假装已存在」。
2. 【事实】已确认反目标禁止 **Chat 当主产品** 与 **程式化刷门**；现状 Home 含 Chat 入口、拼图为关卡门——任何落地须**显式处理**该张力，否则效率归零（做了也算失败）。
3. 【事实】已确认内容要求 **孩子自汇总** 且反对系统灌输结论；现状 LLM/游戏解释路径相反——产品交互契约必须改，单靠换模型不够。
4. 【事实】Roblox 等平台对 **extended AI NPC 互动** 有内容分级约束；儿童向 + 长时 AI 对话存在平台政策摩擦（一手：DevForum 2025-09）。
5. 【事实】前瞻世界模型公开材料定位于研究/原型/智能体训练；**一致性时间尺度短**（Genie 2 博客：多数示例 10–20s，最长约 1 分钟量级）——不足以单独承载「收尾完整」的儿童会话产品而不另建状态层。
6. 【事实】工程实现（含 BFF 等）**用户未确认**（`proposal.md`）——本调研不得把某架构写成既定约束；但「浏览器直连 Key」的安全/配额现实会在工程批次变成约束候选。

### 4.2 可推翻假设（可被下一轮证据或用户决定推翻）

1. 「必须先引入 3D 引擎才能叫虚拟世界」——可用 2D/Web 场景+强 RP 叙事达到体验目标（待用户定义「世界」最小体验）。
2. 「AI Director 类节奏可直接迁移为语文挑战导演」——仅机制类比，缺教育实证。
3. 「KT+LLM 可在开放世界稀疏数据下稳定驱动下一任务」——论文多在练习/对话日志密集场景。
4. 「Stealth assessment 可同时服务多维素养（情商/审美等）」——现有一手偏阅读词汇/策略。
5. 「Generative Agents 的 reflection 可替代孩子自汇总」——与 ICAP「学习者生成」可能冲突，宜当可证伪假设而非默认。
6. 「学玩一体 = 去掉工具页只留大世界」——也可能是世界内嵌工具；IA 方案未定。
7. 「熟练度按需 = 不需要显式进度 UI」——可能仍需家长/教师可见层。

---

## 5. 不该做的事（产品错位风险 · 不选栈）

1. **用 Chat 首页或「更强聊天」冒充虚拟世界主路径**——直接违反已确认反目标；也浪费引擎/世界模型投入。
2. **把关卡成语门 / 刷熟练度做成主循环**——形似「下一关」，实为程式化刷门；与「AI 开放推挑战」「熟练度按需」相悖。
3. **让 NPC/世界模型/LLM 替孩子输出「知识总结」当成就**——表面有收尾，实为系统交卷，伤害「孩子自汇总」。
4. **先上 Genie/Oasis 级生成视频世界当学习主场**——目标函数是帧/可控性，不是素养与体系；短时程 + 内容不可控易「假学真玩」或「炫技无成就」。
5. **把编辑器生成资产数量当产品成功**——内容膨胀 ≠ 开放入口·成就·收尾；无学习者模型则「下一任务」随机化。
6. **外层保持工具目录心智，内层单独堆引擎**——学玩隔离从信息架构层锁死，引擎 AI 无法救。
7. **尚未澄清儿童安全/分级前，默认长时开放 AI NPC 对话为儿童主玩法**——平台先例显示「extended interactions」会触发更严评级。

---

## 6. 只有用户能决定的问题

1. 「虚拟世界」的**最小可感知体验**是什么？（统一场景探索 / 章节沙盘 / 仍是 Web 工具但叙事包裹？）
2. 主入口若不能是 Chat，**第一屏**应是世界、今日冒险、作品夹，还是别的？
3. 「孩子自汇总」的合格产出形态：口述、手写、画画、选卡片结构化，还是作品展？系统允许提示到什么程度？
4. 「全面培养」在一期是否**真的**要多素养并行，还是语文入口做深后再扩？多维素养的成功信号是什么？
5. 「AI 开放推挑战」的主导权：更像 Director 节奏、更像教师任务、还是孩子点选探索？
6. 反「程式化刷门」之后，是否仍保留**可选**的短练习关作为辅助（熟练度按需的载体）？
7. 家长/教师是否需要可见的成长体系？若需要，与孩子侧「无刷感」如何共存？
8. 前瞻世界模型：接受为**研发原型/内容工具**，还是期望进**儿童日活路径**？（后者改变风险与成本量级）

---

## 7. 第 2 轮用：隐含假设（3–5 条）

供管理者抽取、交其他视角互挑；本视角**不**自行定案。

1. **假设 A**：在未改变「Home = 工具卡片目录」信息架构前，任何引擎侧 AI 或世界模型都无法高效兑现「学玩一体 / 非 Chat 主产品」。
2. **假设 B**：「系统成长 + 反馈 + 下一任务」的技术最短路径更接近 **学生模型（Birdbrain/KT+LLM）+ 任务编排**，而非生成式世界模型；世界模型最多加速场景原型。
3. **假设 C**：引擎运行时 NPC 能支撑 RP 探索，但**默认损害**「孩子自汇总」，除非产品强制把归纳出口设计为儿童产出、AI 仅支架。
4. **假设 D**：Valve 式 AI Director 的「强度波」可类比为「开放推挑战」的节奏层，但必须与知识组件模型解耦——否则易退化成娱乐难度调节（假学真玩）。
5. **假设 E**：儿童中文素养上的 stealth assessment / literacy tracing **尚无足够一手**，因此一期不宜把「隐形测评精度」写成已确认成功标准；更稳的是先定义可观察的自汇总与任务完成行为。

---

*本笔记为精简蜂群 · 产品落地效率视角独立成文；不含实现代码与方案拍板。*
