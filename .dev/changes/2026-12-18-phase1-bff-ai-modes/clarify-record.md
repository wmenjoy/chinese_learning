# 澄清记录：phase1-bff-ai-modes

## 情况判定

复杂级。产品范围与分期已在策略/计划/preferences 锁定；本轮 **不重问范围**，只做需求收敛、对照仓库现状、给出实现推荐。

## 已读

- `/cursor/stores/self/docs/optimization-strategy.md`
- `/cursor/stores/self/plans/optimization-strategy.plan.md`
- `/cursor/stores/self/docs/system-skills-harness.md`
- `/cursor/stores/self/preferences.md`
- `.dev/glossary/GLOSSARY.md`、`.dev/config.yaml`
- 代码：`src/config/config.ts`、`openRouterService.ts`、`chatService.ts`、`CharacterLearning.tsx` / `CharacterDictionary.tsx`、`vite.config.ts`

## 复述（请用户核对）

阶段 1 要交付的是：把 AI 调用收进同源 BFF（文本流式 + 生图，密钥不出浏览器），做出可嵌入的四模式教学引擎，并在识字、成语上各跑通「互动 / 可视化 / 游戏 / 系统」最小闭环，其中字源相关要能出图或漫画（失败可占位）。不做新文学域铺开和账号平台。工程上继续坚持仅 pnpm、styled-components、无硬编码内网 Ollama。

## 提问

无。范围类问题已被 preferences「自行依据 requirement + 仓库证据决定、勿阻塞提问」与已定策略关闭。实现推荐见 `proposal.md`，请用户对**整份澄清总结**确认一次即可进入 `dev-spec`。

## 术语

沿用 `.dev/glossary/GLOSSARY.md`（四模式、BFF、字词起源与发展、扩展思维、内容中台、能力画像）。本轮无冲突。
