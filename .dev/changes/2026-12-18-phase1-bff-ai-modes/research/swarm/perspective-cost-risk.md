# 蜂群视角：成本与风险边界

- **视角**：Cost and risk boundaries（算力/API 成本、儿童安全、叙事可控性、合规/运维）
- **日期**：2026-12-18（Asia/Shanghai）
- **问题（简述）**：为支撑已确认的「儿童全面培养虚拟世界」目标，引擎侧 AI 参与 vs 前瞻 AI 世界模型各有哪些**一手成本/风险事实**？硬约束与可推翻假设是什么？必须含**零新增/复用现状**基线。

> 角色边界：只写可核查事实与边界；**不选引擎、不定架构、不拍板产品规格**。

---

## 方法说明（本视角打开的来源）

### 仓库一手

| 路径 | 用途 |
|------|------|
| `package.json` | 依赖栈；有无引擎运行时 |
| `src/App.tsx` | 路由表 |
| `src/pages/Home.tsx` | 首页入口是否突出 Chat |
| `src/config/config.ts`、`src/env.d.ts` | Key / Ollama URL 注入方式 |
| `src/services/openRouterService.ts`、`chatService.ts`、`ollamaService.ts`、`types/models.ts` | 浏览器侧调用、模型 ID、重试、token 上限 |
| `vite.config.ts` | 有无同源代理 / BFF |
| `README.md`、`requirement.md` | 产品定位与待开发（成就/后端等） |
| 同变更 `proposal.md`（仅已确认目标/反目标/内容） | 对照反目标「Chat 首页当主产品」 |

### 外源一手（官方文档 / 论文 / 厂商技术说明）

| 来源 | 用途 |
|------|------|
| OpenRouter Limits 文档 <https://openrouter.ai/docs/api-reference/limits>；Pricing FAQ <https://openrouter.ai/pricing> | `:free` 配额与计费边界 |
| Roblox Creator Hub《Games with Generative AI》 <https://create.roblox.com/docs/generative-AI>；Support「Age-Restricted Content」「Content Maturity Ratings」 | 平台年龄分级与扩展 AI 交互规则 |
| Minecraft Education Lesson Crafter Responsible AI FAQ <https://education.minecraft.net/en-us/lesson-crafter-ai>；Microsoft Learn《AI in Microsoft 365 Education》application card | 教育场景 AI 受众、语言/课标限制、未成年人生成式 AI 策略 |
| Unity Sentis / Inference Engine《Supported models》 <https://docs.unity3d.com/Packages/com.unity.ai.inference@2.4/manual/supported-models.html>；Meta「Unity Inference Engine」Quest 指南 | 端侧推理能力边界与大生成模型不宜性 |
| NVIDIA ACE for Games <https://developer.nvidia.com/ace-for-games> | 引擎侧 NPC 云/端 AI 套件定位 |
| DeepMind Genie 论文 arXiv:2402.15391；Genie 2 官方博文 2024-12-04 | 世界模型延迟、幻觉、一致性窗口、蒸馏代价 |
| Decart Oasis 技术博文 + oasis页 <https://decart.ai/publications/oasis-interactive-ai-video-game-model>、<https://oasis-model.github.io/> | 实时世界模型延迟、分辨率、Serving 成本瓶颈、可控性缺陷 |
| GameNGen（Valevski et al.）arXiv:2408.14837 / ICLR 2025 | 神经游戏引擎记忆窗、相关假象、不可轻易「造新游戏」 |

**未用**：其他 `perspective-*.md`；Project store ad-hoc 文作一手出处。Context7 本轮配额耗尽，Unity/OpenRouter 以官方 Web 文档为准。

标注约定：**【事实】**可追溯；**【推断】**由事实推出、可证伪；**【不确定】**需现场复测或用户拍板。

---

## 1. 零新增 / 复用现状基线（成本与风险）

### 1.1 架构与运维成本画像

**【事实】** `package.json` 为 React 18 + Vite 6 + TypeScript 前端应用；依赖含 `hanzi-writer`、`pinyin-pro`、axios、MUI 等；**无** Unity / Unreal / Godot / Roblox / 服务端框架依赖。仓库根目录无 `server/`、`backend/`、`api/`；`vite.config.ts` 仅静态开发服务器（port 3000），**无** API 代理或同源 BFF。

**【事实】** `requirement.md`「待开发」仍列：进度保存、成就系统、**后端数据存储**、用户认证、数据同步、错误监控等——即零新增路径下**无**账号体系、无服务端审核流水线、无成长体系持久化。

**【推断 · 成本】** 零新增基线的**边际算力成本**≈（静态托管）+（用户侧浏览器）+（可选本机 Ollama）+（OpenRouter 调用按配额/付费）。**无**自建 GPU 推理集群运维项。引入游戏引擎或世界模型会新增授权、构建管线、GPU/云推理与内容审核运维面——相对基线是数量级跃迁，而非微调。

### 1.2 客户端 Key 与「免费模型」成本/安全画像

**【事实】** `src/config/config.ts` 将 `import.meta.env.VITE_OPENROUTER_API_KEY` 写入前端配置；`openRouterService.ts` 在浏览器 `fetch('https://openrouter.ai/api/v1/chat/completions')` 时设置 `Authorization: Bearer ${config.openrouterApiKey}`（密钥形态不在此复述）。Vite 的 `VITE_*` 会打进客户端包 → **Key 对终端用户可提取**。

**【事实】** 仓库硬编码的 OpenRouter 模型标识均为 `:free` 变体（`types/models.ts` / `MODEL_API_IDENTIFIERS`）：`deepseek/deepseek-chat:free`、`deepseek/deepseek-r1:free`、`google/gemini-2.0-flash-lite-preview-02-05:free`；默认模型 `deepseek/deepseek-chat:free`。单请求 `max_tokens: 1000`，`temperature: 0.7`，失败指数退避最多 3 次。

**【事实】** OpenRouter 官方 Limits：`:free` 模型在「累计购入 credits &lt; 10」时为 **20 req/min、50 req/日**；「至少购入 10」后为 **20 req/min、1000 req/日**；负余额时连 free 也可返回 `402`（见 OpenRouter Limits / Pricing FAQ）。

**【不确定】** 仓库内具体 `:free` 模型 ID 在 2026-12 是否仍有 upstream 供应——第三方目录曾报告部分 DeepSeek `:free` 下线；**须以** `GET https://openrouter.ai/api/v1/models` **现场核对**，本笔记不断言当前可用性。配额规则本身以官方 Limits 为准。

**【事实】** 可选路径：浏览器直连本机/局域网 Ollama（`VITE_OLLAMA_API_URL`，代码默认回落为局域网 IP + `/api`）；`chatService` / `ollamaService` 调用 `/generate`。算力与电费在用户设备侧；应用侧无计量。

**【推断 · 风险】** 客户端明文 Key + 无服务端限流/审计 → 盗用风险、不可控账单、无法做儿童会话留存合规审计。零新增复用该模式时，**安全与合规成本被外部化到 Key 持有者与终端环境**，而非产品可控的安全边界。

### 1.3 Chat 路由 vs 已确认反目标

**【事实】** `App.tsx` 注册 `/chat` → `Chat`；`Home.tsx` 首页网格含「智能对话」卡片链到 `/chat`，文案为与 AI 助手进行中文学习对话。

**【事实】** `proposal.md` 已确认反目标含「**把 Chat 首页当主产品**」。

**【事实】** `Chat.tsx` / 相关 service **无**年龄门、家长同意、输出审核、敏感话题路由或危机资源注入（检索仅命中 CSS `backdrop-filter`，无 safety/moderation 逻辑）。系统提示为通用「Chinese language learning assistant」。

**【推断】** 零新增下继续放大 Chat 入口，与反目标**产品冲突**；从风险视角，开放式 LLM 对话是**最高暴露面**（不可控叙事 + 儿童安全 + 配额耗尽），却正是现状主 AI 通道。

### 1.4 基线成本/风险一句话

| 维度 | 零新增画像 |
|------|------------|
| 金钱成本 | 极低（静态站 + free 配额或自备 Ollama）；free 日限额紧（50→1000） |
| 运维成本 | 极低；无后端 SLA |
| 密钥/合规风险 | **高**（浏览器 Key、无审核、无年龄分层） |
| 叙事可控性 | **低**（开放 chat；成语游戏等为本地规则，非 AI 世界） |
| 与目标对齐 | 工具型汉字学习；缺成长体系/反馈/下一任务持久化；Chat 入口与反目标张力 |

---

## 2. 引擎侧 AI 参与 — 成本与风险一手事实

> 「薄」模式：确定性引擎状态机 + 可选 LLM/端侧小模型挂接（NPC 对话、内容过滤、教师工具），**不以**像素级世界模型替换物理/规则。

### 2.1 平台年龄分级与生成式 AI（Roblox）

**【事实】** Roblox《Games with Generative AI》：凡允许玩家以触发模型响应的方式与生成式 AI 交互，须在 Content Ratings Questionnaire 中披露。

**【事实】** **扩展 AI 交互（Extended interactions）**定义为满足任一：① 游戏主旨为与生成式 AI bot/角色**无时限连续对话**；② AI 组件含**跨会话记忆**（保存并在后续会话加载先验交互）。满足则须答「Yes」→ 需要 **Restricted** 成熟度分级 → **对未满 18 岁用户不可用**（同页及 Support「Age-Restricted Content / Content Maturity Ratings」）。

**【事实】** 使用 Roblox 自有 GenerationService / TextGenerator：输入输出经文本过滤、图像与资产审核。使用**第三方** AI：**创作者对送达用户的内容负责**；文本须走 `TextChatService`，不得绕过平台安全措施。

**【推断 · 对本产品】** 若「AI 开放推挑战」+「孩子自汇总」做成**连续开放对话 + 长期记忆**，在 Roblox 类平台上可能直接撞上 **18+ Restricted**，与「儿童全面培养」受众冲突。薄引擎侧 AI 若做成**有时限、无跨会话记忆、输出对齐年龄描述符**的有限交互，成本主要是创作者侧过滤与评级问卷，而非强制成人区。

### 2.2 教育平台 moderation / 受众（Minecraft Education / M365 Education）

**【事实】** Minecraft Education Lesson Crafter：仅**教育者**可访问；年龄输入限 **8–17**；基于 Azure OpenAI；明确**不得**替代对儿童的直接监护；局限含**仅英文内容分类、仅对齐美国 Common Core**；有 red-teaming 与举报入口（Responsible AI FAQ）。

**【事实】** Microsoft Learn《AI in Microsoft 365 Education》application card：生成式 AI 功能对 **13 岁以下学生不可用**（Reading Coach 例外）；13–18 须管理员手动启用；承认自动化审核仍可能漏过不适内容。

**【推断】** 「学玩一体」若落在教育发行通道，合规模板是**教师/家长闸门 + 年龄开关 + 领域约束**，而非儿童直接面对开放世界模型。中文课标/中文内容分类**不在** Lesson Crafter 已声明能力内 → 中文儿童产品不能默认复用该栈的内容安全结论。

### 2.3 端侧 vs 云侧（Unity Inference Engine / NVIDIA ACE）

**【事实】** Unity Sentis（包名 Inference Engine）官方：多数 ONNX **opset 7–15**；不支持 &gt;8 维张量、稀疏张量、**string / complex** 张量等（Supported models）。

**【事实】** Meta Quest 文档（Unity Inference Engine）：大生成模型与 **LLM 在 Quest 类设备表现不佳**；推理跑在应用主线程会冲击渲染；当前**不用 NPU/硬件加速**；大模型带来加载时间、首帧卡顿、内存挤压；建议最小模型与量化。

**【事实】** NVIDIA ACE for Games：面向中间件/游戏开发者的语音、智能、动画套件；提供 **云与端上**模型，以及 UE5 插件（ASR / LLM / TTS / Audio2Face 等）——定位是**角色对话与表现管线**，不是替换游戏世界仿真器。

**【推断 · 成本】** 引擎侧「薄 AI」：端侧适合分类/小策略/表情驱动（设备算力与电池成本，无按 token 账单）；开放对话与长上下文仍倾向云 API（按量费用 + 延迟 + 审核责任）。相对世界模型，运维面仍是「一次请求一次文本/音频」，而非每帧 GPU 视频合成。

### 2.4 引擎侧 AI — 风险摘要

| 风险 | 一手锚点 |
|------|----------|
| 儿童不可达 / 评级锁死 | Roblox Extended AI → Restricted 18+ |
| 第三方绕过过滤 | Roblox：创作者全责；须走平台文本通道 |
| 教育通道语言/课标错位 | Lesson Crafter 英文 + US CC；非中文 RCT 证据 |
| 端侧幻觉/性能 | Unity/Meta：LLM 端侧不适配；主线程卡顿 |
| 叙事可控性 | 薄模式可用脚本+校验门约束输出；仍依赖模型与过滤器漏检 |

---

## 3. 前瞻 AI 世界模型 — 成本与风险一手事实

> 「厚」模式：用生成模型按动作逐步合成可玩观测（像素/潜空间），部分或全部替代经典物理与内容管线。

### 3.1 算力、延迟与 Serving 经济性

**【事实 · Genie 1】** Parker-Holder et al., *Genie: Generative Interactive Environments* (arXiv:2402.15391)：终版动力学约 **10.1B** 参数、合计约 **10.7B**；训练使用 **256×TPUv5**，动力学 FLOPs 约 **6.6×10²²**；作者写明当前约 **1 FPS**，需未来进展才能达到可交互帧率；承认会 **hallucinate unrealistic futures**；时空记忆约 **16 frames**，长时程一致性困难。

**【事实 · Genie 2】** DeepMind 官方博文（2024-12-04）：可自单图生成可玩 3D 环境；一致性世界「**最长约一分钟**」，展示样例多数 **10–20 秒**；博文样例来自**未蒸馏**基座以展示上限；**蒸馏版可实时游玩但质量下降**。定位为研究/agent 训练环境，非儿童教育产品说明。**未**公开完整参数量与 Serving 单价。

**【事实 · Oasis】** Decart 博文 + 项目页：动作条件自回归 DiT；**约 20 FPS**；单帧推理约 **47 ms**；今日在 **NVIDIA H100** 上约 **360p@20fps**；作者写明要使模型再快一个数量级并 **cost-efficient at scale 需要新硬件（Etched Sohu）**；同价同功耗相对 H100 宣称可服务约 **10×** 用户；并写「**serving 价格是量产生成视频的隐藏瓶颈**」。公开本地权重约 **500M**；更大 checkpoint 靠托管 demo。

**【事实 · GameNGen】** Valevski et al., *Diffusion Models Are Real-Time Game Engines* (arXiv:2408.14837)：在单 TPU 上约 **20 FPS** 交互仿真 DOOM；上下文约 **3 秒多**历史；局限含：上下文不足时状态臆造（例：反复射击可能因训练相关而「刷出」敌人）；难以像传统引擎一样**轻易制作新游戏**。

**【推断 · 成本对照零新增】** 世界模型 Serving 以 **每用户持续 GPU 占用**计（实时帧生成），与现状「偶发 chat completion / 本机笔画动画」差多个数量级。零新增无 GPU 账单；世界模型路径在未获专用 ASIC/大幅降价前，**单位儿童·小时成本**很难与 free-tier 文本 API 或静态前端同档（具体美元单价依赖云报价与并发复用，**【不确定】**须报价单；定性瓶颈有厂商自述）。

### 3.2 不可控叙事、幻觉与一致性

**【事实】** Genie 1 论文自述幻觉与短记忆；Genie 2 官方出take 含无操作时花园「出现鬼魂」等失控样例；Oasis 自述：远景模糊、长程记忆有限、库存/物体精细控制困难、域外初始图结果不清、自回归误差可雪崩；GameNGen 自述相关假象与短上下文。

**【推断】** 「一花一世界」若依赖世界模型即时生成，**成就感/收尾/下一任务**所依赖的稳定目标态（关卡是否可重复、知识汇总是否可校验）缺乏确定性状态机保证 → 教育反馈与防「假学真玩」审计成本上升。

### 3.3 儿童 · 中文 · 教育 RCT 缺口

**【事实】** 检索范围内：Genie / Oasis / GameNGen **均非**儿童中文教育产品技术报告；无宣称中文课标对齐或儿童安全红队结果。

**【事实】** 存在中国场景的**生成式辅导**RCT/准实验（如农村数学辅导 RCT 注册 AEA RCT 20058；初中生成式 AI 角色范式准实验等），对象是**文本辅导范式**，不是可玩世界模型。Minecraft Lesson Crafter 明确英文 + US 课标。中文教育期刊存在「世界模型驱动未来教育」机制阐释类文章（概念/规范讨论），**不是**儿童中文世界模型有效性 RCT。

**【不确定 / 缺口】** **缺乏**「前瞻 AI 世界模型 × 儿童中文学习 × 学玩一体」的已发表 RCT 或监管批准产品证据。将世界模型直接当作儿童培养主引擎，疗效与伤害分布均属未知。

---

## 4. 硬约束 vs 可推翻假设

### 硬约束（在反证出现前应按约束处理）

1. **【事实→约束】** 浏览器暴露 `VITE_OPENROUTER_API_KEY` 时，无法对终端用户保密 Key；任何「儿童安全合规」若要求密钥与审计在服务端，**不能**仅靠零新增前端模式满足。
2. **【事实→约束】** OpenRouter `:free` 有硬性 RPM/RPD；失败请求亦计（官方 FAQ）；高互动 RP/挑战推送不能假设「无限免费」。
3. **【事实→约束】** Roblox 类平台：连续 chatbot 或跨会话 AI 记忆 → Restricted **18+**；与儿童产品目标冲突时，不能「上了平台再改评级」侥幸通过。
4. **【事实→约束】** 教育大厂模板：生成式 AI 对低龄常默认关闭或仅教师侧；Lesson Crafter 不做儿童监护替代，且非中文课标。
5. **【事实→约束】** 公开世界模型：要么亚实时（Genie 1 ~1FPS），要么依赖高端 GPU/专有推理且厂商自认 Serving 成本是量产瓶颈；短一致性窗口与幻觉是论文/博文自述属性，不是调参可彻底消除的营销项。
6. **【事实→约束】** 本仓库零新增**无**成就/进度后端（`requirement.md` 待开发）——「成长体系 + 反馈 + 下一任务」若要可审计落地，需新增持久化与规则层，世界模型像素流**不能**单独充当该体系。
7. **【事实→约束】** 已确认反目标禁止「Chat 首页当主产品」；现状首页含 Chat 入口——复用现状 UI 重心而不改入口结构，会持续违反已确认目标批次。

### 可推翻假设（需证据才能升格为计划前提）

1. **【可推翻】** 「把现有 OpenRouter `:free` 模型 ID 当作长期零成本产能」——供应名单可变；须定期查 Models API。
2. **【可推翻】** 「引擎侧挂一层 LLM NPC 就等于学玩一体且儿童安全」——平台规则与过滤器漏检表明安全是**持续运维成本**，非一次集成。
3. **【可推翻】** 「世界模型蒸馏/ASIC 后成本将自然落到消费级教育可接受区间」——Oasis/Etched 为前瞻宣称；无对中文儿童产品的公开单位经济验证。
4. **【可推翻】** 「世界模型的视觉一致性足够支撑可评分的语文/多维素养任务」——现有评测偏短视频/人类难辨短片，非教育测量学效度。
5. **【可推翻】** 「Ollama 本机大模型可替代云端成为默认儿童通道」——依赖家庭硬件、模型安全对齐与家长运维；无仓库内安全层。
6. **【可推翻】** 「不做 BFF 也能靠客户端防护达到合规」——与 Key 暴露事实冲突，除非改密钥架构（工程批次未确认，此处不设计方案）。

---

## 5. 风险视角认为「不该做的事」

1. **不该**在零新增前提下，把开放 Chat + 浏览器 Key 默认为儿童虚拟世界的主交互与主成本模型。
2. **不该**把「跨会话记忆的陪伴式 AI」直接部署到会触发 **18+ Restricted** 的平台形态，却仍声称儿童产品。
3. **不该**用前瞻世界模型样片（10–60 秒一致性、已知幻觉）代替可回归的关卡状态机，却承诺「成就感 / 收尾 / 下一任务」的可验证交付。
4. **不该**将英文教育 AI FAQ 或美国 K-12 开关策略，外推为中文儿童内容安全已解决。
5. **不该**在未单列 GPU Serving 预算与红队预算前，把世界模型写成「与复用现状同级」的默认工程选项。
6. **不该**为追求「AI 感」恢复或强化 Chat 首页主入口（与已确认反目标直接冲突）。

（以上为风险视角的**避坑清单**，不是产品选型决议。）

---

## 6. 只有用户能决定的问题

1. **预算上限**：可接受的单位儿童·日 API/GPU 成本？是否允许从「近零（free/Ollama）」跃迁到「持续 GPU」档？
2. **风险胃口**：儿童开放生成内容的最高容忍——仅预审题库、有限 LLM、还是开放世界模型？事故时的责任主体（家庭 / 学校 / 产品方）？
3. **安全栏杆高度**：是否要求服务端密钥、会话审计、年龄门、家长同意、危机话术——以及是否对标某一司法辖区（中国未成年人保护 / COPPA 等）的明示标准？
4. **平台策略**：是否进入 Roblox/教育商店等有**强制评级与 Extended AI 规则**的生态；若否，自建分发如何自证年龄适宜？
5. **叙事所有权**：挑战与知识点由确定性内容图生成，还是允许模型即兴？「孩子自汇总」的评分/纠错是否允许模型幻觉进入成绩单？
6. **工程批次未决项**（proposal 已标未确认）：是否引入 BFF/后端——用户确认前，调研不得当作已定。

---

## 7. 供第 2 轮互挑的隐含假设（3–5 条）

1. **隐含假设 A**：在儿童安全与可控叙事优先时，「薄引擎 + 受限 AI」的综合风险与成本，系统性地低于「前瞻世界模型主路径」——直到 Serving 单价与幻觉率有公开数量级改善。
2. **隐含假设 B**：零新增前端 + `:free`/Ollama 只能支撑**工具型**体验的成本曲线；「全面培养虚拟世界」一旦要持久成长体系，必然出现**非零**后端/审计成本，与是否采用世界模型无关。
3. **隐含假设 C**：平台年龄分级规则（尤其「连续对话 / 跨会话记忆 → 成人区」）对产品机制的约束，强于模型能力叙事；机制设计若忽略分级定义，会在分发阶段失败。
4. **隐含假设 D**：中文儿童场景不能默认移植 Minecraft Education / M365 的 AI 开关与课标对齐结论；本地化安全与课标是**额外**成本项。
5. **隐含假设 E**：Chat 式开放对话是成本与风险的「尖峰」形态；即使引擎侧引入 AI，也应假设**互动时长与记忆范围**是一级成本/合规旋钮，而非越开放越好。

---

*本笔记结束。等待管理者抽取假设清单做第 2 轮互挑；不在此综合定案。*
