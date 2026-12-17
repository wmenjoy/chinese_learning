# 指南索引

做某类事前先看这里，再进入具体约定或规格。

| 时机 | 先读 | 说明 |
|---|---|---|
| 任何会话开始 | [.dev/README.md](../../README.md)、本文件 | 目录地图；不要一次读完 `.dev/` |
| 改路由 / 页面拆分 / 懒加载 | 待建：knowledge 前端约定 | 现状：`src/App.tsx` 同步注册路由；计划 S1 懒加载 |
| 改 AI 调用 / Key / 生图 | 产品策略中的 BFF 约束；待建 specs/ai-bff | **不得**在前端暴露明文 Key；文本与生图均走同源 BFF |
| 改教学模式 / 教练嵌入 | 策略「四模式」；待建 specs/ai-teaching | 互动 / 可视化 / 游戏 / 系统可组合 |
| 改样式 / 依赖 | 已定：仅 pnpm、styled-components、去死 Tailwind | 同时存在双 lockfile，收敛前勿只改一边 |
| 宣称完成前 | quality_gates（config.yaml） | 至少 `pnpm run build`；有行为变化时补测试后再验 |

## 开发前检查（通用）

- [ ] 当前变更的 `state.yaml` / `tasks.md` 已读
- [ ] 相关能力若已有 `.dev/specs/`，先对齐规格再改代码
- [ ] 不触及 `.env` 与密钥文件

## 质量检查（通用）

- [ ] 按改动区域回读本索引指向的约定
- [ ] 运行项目约定的验证命令（见 `.dev/config.yaml` → `quality_gates`）
