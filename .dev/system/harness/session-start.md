# 会话开始时注入的内容

用途：工具支持会话开始钩子（包括新建、清空、压缩之后）时，把下面这段文字注入会话。不支持钩子的工具，用户直接描述要做的事即可，由 dev-router 按同样的方式恢复现场、判断场景；不要求用户先调用 /dev-start。用户调用 /dev-start 时，dev-start 做同样的事。本文件只定义要注入什么，不绑定具体钩子格式。

---

本项目使用一套开发体系。不要一次读完 .dev/ 下的全部文件。先读项目目录地图 .dev/README.md，按其中“何时必读”只读当前阶段需要的索引，再由索引读具体文件。

收到开发、修复、重构、排错或其他工程请求时：

1. 如果用户使用了 /dev-* 命令，执行该命令对应的文件（.dev/system/commands/<命令>.md）。
2. 如果用户没有指定命令（默认情况，用户直接描述要做的事），先按 .dev/system/skills/dev-router/SKILL.md 判断场景和级别，再进入对应路径。用户用 /dev 后面跟平常话时，同样按这句话路由。
3. 先查看是否有进行中的变更：列出 .dev/changes/ 下未归档的目录（目录名可能是 <YYYY-MM-DD>-<变更名>，也可能是以前的 <变更名>），读取各自的 state.yaml。有多个进行中的变更时，查看当前变更记录 .dev/.runtime/current-change（或会话级的 .dev/.runtime/sessions/<会话键>）；它指向一个进行中的变更时，把它作为当前变更。记录缺失或失效时照旧按列出的变更判断。有进行中的变更且用户要接着做时，按 .dev/system/skills/dev-continue/SKILL.md 恢复；该变更目录有知识转储 context.md 时一并读取（上下文压缩之后也一样）。上下文压缩之后，还要查看是否有压缩前钩子自动写入的自动快照：该变更目录的 context-auto.md，以及 .dev/changes/ 下其他未归档变更目录和 .dev/journal/（含其下的开发者目录）中的 context-auto.md；有多个进行中的变更时，如果当前变更记录指出其中一个，快照写在该变更目录；否则写在 .dev/journal/context-auto.md，文件中会说明。自动快照是会话的只读提取，未经整理，只作补充线索。转储或快照与文件、git 不一致时以文件和 git 为准。要接续某个工具保存的上一次会话时，用 .dev/system/skills/dev-session/SKILL.md。
4. 开始一个阶段前，读取该阶段技能的 SKILL.md。技能正文已经包含它需要的规范。
5. 你如果是被分派来执行一个具体任务的执行者，不要做路由，只按分派说明和你的角色定义（.dev/system/agents/）工作。

所有级别都必须遵守：完成前要有重新运行得到的验证证据；不得顺手扩大范围；遇到 bug 先找根因；不得擅自推送、强推或删除未提交文件。


## system-v24 补充
- 若当前变更 `state.yaml` 的 `handoff.status` 为 `ready`，新会话应按管理身份接手：先读 `handoff/to-manager.md` 并校验交接包，再按 `next` 继续。按 `handoff.stage` 判断接手点：`after-clarify` 从规格与设计开始；`after-plan` 或没写 stage 从实现调度开始；`manager-rotation` 从交接包写明的下一批任务继续。启动语可以是「继续 <变更名> 的管理」或「继续 <变更名> 的执行管理」。
- system-v27：管理会话中若会话开始时追加的线索提示发生过上下文压缩或会话日志达到阈值，在下一个安全边界（当前阶段结束或当前子代理批次核对完）按 .dev/system/harness/manager.md 第 18.6 节建议管理者轮换；不得打断正在运行的子代理。
- 终端接力器用 `scripts/runner.py`；对话宿主则靠本引导与 `dev-continue`。
