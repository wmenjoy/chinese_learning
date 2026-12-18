# 待确认 / 证据不足

| 项 | 现状 | 备注 |
|---|---|---|
| 测试框架 | package.json 无 vitest/jest/playwright 脚本 | 阶段质量门槛补齐前，验证以 `pnpm run build` 为主 |
| BFF 具体栈 | 策略要求同源 BFF，仓库尚未实现 | 实现变更中选定（如 Vite 中间件 / 独立 Node 服务）并写入 specs |
| 生图供应商 | 策略要求经 BFF；具体 API 未定 | 待产品确认 |
| 双 lockfile | 同时有 pnpm-lock 与 yarn.lock | 已定仅 pnpm；收敛变更待开 |
| Project 策略文档落仓 | 权威正文仍在 Cursor Project store | 首批规格应摘入 `.dev/specs/`，避免双源 |
