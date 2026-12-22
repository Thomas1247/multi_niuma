# 路由契约

先根据用户目标与可验证的硬约束填写结构化路由输入，再运行 `scripts/routing.py`。脚本只执行显式条件的判定，不会从自然语言关键词推断任务类型，也不预测产出质量。

CLI 对重复的 JSON 字段返回退出码 2，调用方应先修正输入再路由。

## 判定字段

输入必须包含 `goal`、非空 `deliverables`，以及以下布尔字段：

- `requires_cross_task_production_dependency`：只有不同工作单元之间存在需版本化消费与影响传播的 production 产物依赖时为 `true`。同一任务内的步骤顺序、普通代码依赖、文件依赖不算。
- `needs_persistence`：任务明确要求可跨独立运行访问的持久共享状态；普通本地文件交付不算。
- `needs_recovery`：明确要求中断后恢复/交接，而不只是任务耗时较长。
- `needs_independent_review`：用户或硬性验收要求由作者以外的独立实例审查。
- `parallel_execution_required`：用户明确要求并行，或并行是满足明确时延/资源约束所必需。仅仅“存在可并行工作”不算。
- `single_agent_coverage`：当前实例在现有上下文、工具和约束下能否覆盖全部硬要求。任务看起来复杂不能单独作为 `false` 的理由。
- `structured_acceptance`：结果需要多字段/多条件逐项核对，但仍可由当前实例完成时为 `true`；可省略，默认 `false`。

含糊的通用 `dependencies` 字段会被拒绝，避免把普通依赖误判为协作需求。自然语言判断字段应先由任务事实支持；不确定时不能仅以不确定性触发完整协作流程。

可选布尔字段 `missing_prerequisites` 默认为 false。已有工具和所有获授权参与者都无法补足必要证据、权限或输入时设为 true，并列出缺口。它优先于其他条件。

## 路由

- **direct**：没有强制协作条件，且不需要结构化逐项验收。当前实例执行、自检并交付，不初始化 TeamState。
- **structured_self_check**：没有强制协作条件，但需要逐项结构化核对。当前实例按原文检查，不创建审查实例，也不称为独立审查。
- **persistent_solo** 适用于当前实例可覆盖全部硬要求，且需要持久记录、恢复或跨任务版本管理。使用 `start_local`，不调用宿主派工。
- **collaborative** 用于需要独立审查、明确并行或单人无法覆盖但获授权团队能解决的任务。明确分工和接口后才发起真实委派。
- **blocked** 表示已确认存在无法通过分工解决的前提缺口。先取得所需材料或权限，再对受影响的任务重新路由。

## 执行

从 Skill 根目录调用脚本。建议将下列对象保存为 UTF-8 `route-request.json`，再执行 `python scripts/routing.py --input route-request.json`；也可通过标准输入传入 JSON。示例输入：

```json
{
  "goal": "实现并交付一个模块",
  "deliverables": ["src/module.py", "tests/test_module.py"],
  "requires_cross_task_production_dependency": false,
  "needs_persistence": false,
  "needs_recovery": false,
  "needs_independent_review": false,
  "parallel_execution_required": false,
  "single_agent_coverage": true,
  "structured_acceptance": true
}
```

成功时脚本输出 `{"route":"..."}`；无效 JSON、缺失字段、未知字段或错误类型会返回非零状态，不得猜测性地改用 collaborative。

协作流程本身的时间、通信、审查和状态维护成本必须计入评测。路由器与协议测试不能证明协作普遍优于单智能体。
