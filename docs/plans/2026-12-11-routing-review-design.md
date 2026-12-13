# 路由与独立审查改进 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 让 shared-state-collaboration 对简单任务保持单智能体基线行为，并让真正协作时的独立审查具备可追溯的独立推导要求。

**Architecture:** 入口 Skill 采用明确的三档路由：direct、structured_self_check、collaborative。路由依据用户目标中可观察的交付结构、依赖、恢复/交接和独立性要求，不初始化共享状态。协作协议继续由 TeamState 负责版本、提交和验收；审查报告增加独立推导记录的结构约束，但不把字段存在误当成语义正确。

**Tech Stack:** Markdown Skill 文档、Python 3.10+ 标准库、unittest、SQLite 状态工具。

---

### Task 1: 固化当前证据与路由契约

**Files:**
- Create: `docs/plans/2026-12-11-routing-review-design.md`
- Modify: `task_plan.md`, `findings.md`, `progress.md`

**Steps:**
1. 写入历史对照限制、失败样例和批准的三档路由。
2. 明确“单文件/单目标/强顺序/短交付”默认 direct；并行拆分、跨轮恢复、持久共享状态、明确独立审查或单实例无法可靠覆盖时进入 collaborative。
3. 记录审查字段只能证明审查过程留证，语义仍须从原文与实际计算验证。

### Task 2: 先写路由和审查回归测试

**Files:**
- Create: `skills/shared-state-collaboration/tests/test_routing_contract.py`
- Modify: `skills/shared-state-collaboration/tests/test_acceptance.py`

**Steps:**
1. 写出路由决策表测试，覆盖 direct、structured_self_check、collaborative 三档以及“只有复杂词汇但无协作条件仍 direct”的反例。
2. 写出依赖任务的独立推导记录缺失/空值拒绝测试。
3. 运行目标测试，确认新增行为在实现前失败。

### Task 3: 实现最小路由和独立审查约束

**Files:**
- Create: `skills/shared-state-collaboration/references/routing.md`
- Modify: `skills/shared-state-collaboration/SKILL.md`
- Modify: `skills/shared-state-collaboration/references/protocol.md`
- Modify: `skills/shared-state-collaboration/references/state-tool.md`
- Modify: `skills/shared-state-collaboration/scripts/team_state.py`

**Steps:**
1. 增加路由契约及各档所需最低动作。
2. 审查报告的每条 finding 要求记录 `expected`、`method`、`observed`，并绑定 review_dependencies；缺少独立预期或方法观察时拒绝验收。
3. 保留状态工具对语义正确性的边界说明，不用字符串技巧判断领域答案。
4. 运行目标测试并修正最小实现。

### Task 4: 更新技能测试与文档一致性

**Files:**
- Modify: `skills/shared-state-collaboration/tests/test_skill_layout.py`
- Modify: `README.md`
- Modify: `benchmarks/README.md` 或 `benchmarks/REPORT.md`（仅记录实际完成的后测）

**Steps:**
1. 检查入口包含路由引用且路由文档存在。
2. 更新使用说明，说明简单任务不初始化状态，协作收益和开销均须按分层任务实测。
3. 不改写历史成绩，只新增修复后证据。

### Task 5: 验证、分层对照与打包

**Files:**
- Create: `benchmarks/REPAIR.md`（如不存在）
- Generate: `dist/niumazong-0.1.0.zip`, `dist/niumazong-0.1.0.zip.sha256`

**Steps:**
1. 运行最快目标测试。
2. 运行技能、仓库和评测全量 unittest。
3. 运行 replay、install/package 检查；若没有真实宿主可重复对照证据，明确标记为未完成，不声称优于单智能体。
4. 只有所有门槛通过才生成包并核对包内 MANIFEST。
