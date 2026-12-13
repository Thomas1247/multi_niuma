# 独立前向样例

本目录全部是明确模拟的数据和实例，无真实代理。

保留 report-baseline@1 及 chapter@1；拒收包含无依据提速50%的 draft-A1@1。
result.json 是结果索引，actions.json 保存实际状态动作，actual-checks.json 保存原文检查。
iteration-report-diagnostic-only.json 不是通过验收的正式比较；iteration-check-result.json 记录预期拒绝。
state-final.json 是快照，SQLite 仍是权威状态。backup 只含状态库及稳定对象；materials 需一起保存。

重跑：python -X utf8 -B "F:\杂七杂八\多智能体协同Skill方案-2026-12-07\验证记录\iteration-forward\run_forward.py"
每次重跑创建新的 runs 子目录，不覆盖既有运行证据。
