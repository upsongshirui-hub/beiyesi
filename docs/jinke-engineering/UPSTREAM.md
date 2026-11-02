# pstack 方法在津课中的适配

参考项目为 [cursor/plugins/pstack](https://github.com/cursor/plugins/tree/c742dd61706fbacc1b95f1a20b7b988cf096ce6c/pstack)，作者 Lauren Tan（poteto），上游使用 MIT 许可。调研日期：2026-10-28；此处记录的上游修订为 `c742dd61706fbacc1b95f1a20b7b988cf096ce6c`，用于溯源，不是自动更新源。

津课采用其“可验证的小改动、先复现再修改、功能地图、真实操作证据、独立审查、按实测比较性能”的方法，编写本项目的技能和 CLI。没有将完整 Cursor 插件及其模型默认设置、自动合并、Slack 自动化或供应商特定命令装入平台运行链路。

主要参考：

- [项目验证技能与功能地图](https://github.com/cursor/plugins/blob/c742dd61706fbacc1b95f1a20b7b988cf096ce6c/pstack/skills/create-verification-skill/SKILL.md)。
- [先复现与验证修复](https://github.com/cursor/plugins/blob/c742dd61706fbacc1b95f1a20b7b988cf096ce6c/pstack/skills/poteto-mode/playbooks/bug-fix.md)。
- [性能基线与比较](https://github.com/cursor/plugins/blob/c742dd61706fbacc1b95f1a20b7b988cf096ce6c/pstack/skills/poteto-mode/playbooks/perf-issue.md)。

`jinke-engineering` 是项目适配技能，不宣称拥有上游所有功能。TLA+/TLC 状态模型检查尚未接入；现有暂停、重试和发布限制由当前代码与回归测试验证。未来若采用形式化模型，需要把模型状态、代码转换和不变量对应，并分别报告模型检查与实现测试结果。
