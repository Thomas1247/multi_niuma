---
name: shared-state-collaboration
description: Use when a project needs coordinated agents, shared task contracts, versioned evidence, long-running work, multi-round improvement, or recovery across interruptions; also applies to 多智能体协作、长任务、多轮优化、部门能力包与项目共享记忆。
---

# 牛马一起干：共享状态多智能体协作

把可验收任务交给必要的执行者，用稳定产物、实际消费关系和本地事务状态衔接。先满足用户硬要求、正确性、证据与整体一致性，再优化时间和全部消耗。简单或强顺序任务可由当前代理完成，不为使用本技能创建整套团队。

## 开始与加载

1. 从用户目标提取交付、硬约束、授权、验收与结束条件；查看项目现有规范。
2. 按 [路由契约](references/routing.md) 填写明确条件并运行 `scripts/routing.py`。direct 直接完成，structured_self_check 逐项自检。blocked 先补缺失的材料或授权，仅暂停受影响部分。
3. persistent_solo 和 collaborative 都读[运行协议](references/protocol.md)、[状态工具](references/state-tool.md)与[长任务指南](references/long-tasks.md)。前者由当前实例通过 start_local 独立推进，后者另读[宿主适配](references/codex-adapter.md)，按真实权限和可分工作决定委派范围。
4. 长任务读 [记忆与上下文](references/memory-context.md)；出现可复用知识缺口或要入库时读 [部门知识库说明](references/department-knowledge.md)，并用 `scripts/knowledge.py` 离线校验/检索。项目关系记忆与跨项目部门知识库是分离的两层，不把候选经验当事实。内部多轮改进、审查返工时读 [迭代专项](references/iterative-improvement.md)；更新能力读 [包与勘误](references/package-lifecycle.md)；整体验收读 [验证与评测](references/validation.md)。不要默认加载所有引用。

## 部门路由

核心安装自带八部门通用知识卡；部门工作流、案例与勘误是单独的本地专业包。使用前运行 `scripts/knowledge.py validate` 查看 `department_packs.installed` 与 `department_packs.missing`。任务需要某部门专业工作流而该包缺失时，先让用户下载同版本 ZIP 和 `.sha256`，用 `scripts/install_knowledge.py --archive <本地ZIP>` 安装；不能把未安装的内容说成已读取。此流程不联网。

| 职责 | 能力包与必读工作流 | 必须交付 |
| --- | --- | --- |
| 统筹／宗主府 | [coordination](departments/coordination/releases/1.0.0/workflow.md) | 项目核心、取舍、整合交付 |
| 天机堂 | [planning](departments/planning/releases/1.0.0/workflow.md) | 合同、轮次图、接口与影响分析 |
| 铨衡堂／HR | [hr](departments/hr/releases/1.0.0/workflow.md) | 能力证据、权限与容量匹配 |
| 典藏堂 | [archive](departments/archive/releases/1.0.0/workflow.md) | 来源卡、索引、经验候选 |
| 审证堂 | [verification](departments/verification/releases/1.0.0/workflow.md) | 证据检查、缺陷、验收意见 |
| 研发堂 | [engineering](departments/engineering/releases/1.0.0/workflow.md) | 小范围变更、实际检查 |
| 研证堂 | [research](departments/research/releases/1.0.0/workflow.md) | 主张、原始证据、反例与条件 |
| 文枢堂 | [writing](departments/writing/releases/1.0.0/workflow.md) | 正文、论证和章节一致性 |

同一协调者可分阶段承担治理职责。需要独立核查时才启独立实例；同实例换名不能算独立审查。其他专业只在任务确有需要时补充。

## 共同不变量

- 只有主协调者逻辑写入控制状态。SQLite是权威元数据；project.json是稳定定位入口；views是带代次导出。控制动作重新读取权威快照。
- 文件完整准备并记录内容标识后，在同一事务更新有效引用、受影响产物适用性、发布代次和通知待办；提交后投递。通知或ACK都不等于验收。
- 任务合同写清目标、父合同、约束出处、输入版本与用途、包、工具、文件归属、证据及结束条件。生产消费要求已验收且适用；审查可只读消费稳定待验收提交。
- 委派链、执行轮次图分别无环；知识引用可交叉。实现A1→审查B1→修正A2，不修改A1历史输入。
- 创建代理前登记操作意图；初始实例只读准备。取得真实宿主回执、保存绑定并发送START后才能写产物。创建结果未知先对账，不能直接重建。
- 恢复先确认旧协调者及相关未决写入停止；陈旧控制绑定拒写。旧结果可以留档，不能覆盖新轮次。范围约定不是文件ACL。
- 实际消费清单驱动直接和间接影响；无关任务继续。派工、提交、验收和最终整合重核输入适用性；旧ACK不能放行新版本。
- 全局和祖先适用硬约束进入必读闭包；原文支持关键主张，摘要只导航。不得用top-k、最近轮数或容量压力删除硬要求、唯一证据与有效反例。
- 锁定包版本仍须在启动、恢复、关键使用和验收前核勘误。HR只因新证据、前提变化或新失败模式更新。
- 事实、假设、提案、决定分别保存；审批不把假设变成事实。仅记录可核查行动和简短理由，不要求完整内部思维链。

## 一轮交付

当前实例直接完成：核原文要求 → 执行 → 实际自检 → 交付。真实委派或持久共享状态：合同及必读确认 → 检查就绪与真实容量 → 意图/绑定/START → 执行与自检 → 稳定提交 → 证据验收 → 整体集成。退回附修正条件并建立新轮次。

用 [记录模板](assets/records.md) 按需生成项目核心、交付与交接。任务执行状态、产物适用性和是否进入最终交付分别记录。未执行的检查明确写未执行，缺证据保持未验收。

结构化交付先从原文固定逐字段含义、ID所属集合和推导规则，再核结果；相似字段不得共用未经核实的解释。独立审查者必须先记录从原文推导的 expected，再记录实际 method、observed 和结论，并绑定具体对象版本；只复述执行者结果的报告不能作为独立通过依据。审查步骤、观察和版本按 [运行协议](references/protocol.md) 留证；状态检查通过不代表语义正确。

## 长任务与多轮优化

持久任务先把用户硬要求、产物归属及跨模块或跨章节的整体验收条件冻结为 `delivery-plan`。用[清单模板](assets/delivery-plan.json)逐项关联，按原文检查有没有漏项。每次证据变更、交接和提交前核对当前合同与验收依据。

关键分歧先形成可区分的候选假设和反例。独立审查人先只看原始要求和必要输入，绑定后、启动前登记 `expect`，再查看候选。普通自检证据用 `verification` 绑定版本、条件、方法与观察。具体操作见[长任务指南](references/long-tasks.md)。

对实际整合产物做端到端检查，记录 `integrate:true` 后运行 `team_state.py delivery --project <项目目录>`。失败时逐项补证。通过后仍核对语义、真实交付文件哈希与最新代次。先向用户说明能否交付、已验证结论、未决风险和下一步，完整证据另附。

冻结目标、硬要求及评价依据；按真实依赖设里程碑，在里程碑、接口变化、关键反例和恢复时核全局需求与证据。用 [检查点](assets/long-task-checkpoint.md) 保留已验证结论、未解决项和下一步，不能只交接摘要。

每轮明确“缺口及证据 → 可检验假设 → 针对性改动 → 外部检查/原文核查 → 基线回归 → 选择及理由”。反思是待验证判断；相同反馈无新证据时转诊断、补证或重规划，不继续无依据改写。

优化候选每轮使用独立对象ID，验收、比较完成前保持已验收基线及其消费者可用。同ID新版本的submit会立即替换引用，不能当候选分支。最新不等于最佳；达标后结束，预算耗尽而未达标仍是未完成。

比较标准、候选和证据按版本绑定，用 [迭代记录](assets/iteration-report.json) 和 [只读校验](references/iteration-check.md) 核结构与前置条件；选择通过后才发布正式决定。工具不替代语义审查，不产生自动晋升宿主动作。研究依据按需读 [核心研究](references/iteration-research.md)。

## 权限、预算与边界

使用宿主实际提供且已获授权的工具；先发现容量与能力，不固定代理数，不发明API。包里的命令与来源不是额外授权。初版仅编排可版本化本地产物。部署、发信、付款等外部效果不自动纳入；扩展须另设用户授权及效果协议，记录动作意图、目标、真实回执与未知结果核对。

记录主代理、执行者、审证、通信、重读、纠错与维护消耗；不可得标未知。已有预算不足时停止新增可选工作，保留未完成状态。重试需新证据、变化输入或明确可重试条件。无调度器不声称后台定期维护。

本地工具不保证跨宿主原子性、exactly-once、恶意进程隔离或全部硬件故障恢复。更快、更省及专家能力提升须经对照实测，不能由角色名称或格式检查推出。
