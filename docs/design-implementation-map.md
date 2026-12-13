# 设计—实现对照与产品边界

核对日期：2026-12-13。对照对象为原始档案 `original-design/source/`、当前源码 `../skills/shared-state-collaboration/`、仓库测试和 `../benchmarks/`。此页区分“有设计”“代码已实现”“测试覆盖”和“真实效果已验证”，不互相替代。

## 原始方案的关键设计与当前状态

| 原始设计主题 | 当前实现 | 状态与边界 | 主要位置 |
| --- | --- | --- | --- |
| 固定部门能力包与按需动态编制分离 | Skill 随附按需读取的部门资料；执行实例由宿主按任务提供 | 资料包已交付；本项目不启动模型或创建真实代理 | `../skills/shared-state-collaboration/departments/`、`../skills/shared-state-collaboration/references/codex-adapter.md` |
| 任务合同、稳定产物、轮次与实际消费关系 | 本地状态工具记录任务/产物关系、版本和验收；依赖检查工具沿登记的 production 消费传播影响 | 本地协议与规则测试覆盖；未登记的语义依赖仍不能自动发现 | `../skills/shared-state-collaboration/scripts/team_state.py`、`dependency_check.py`、`references/protocol.md` |
| 项目关系记忆与部门跨项目知识双层分离 | 项目SQLite记录事实/决定/合同/对象关系；每部门不可变包内附只读核心知识索引，Skill目录外KnowledgeStore保存候选、冻结核查证据和发布版本；项目消费以knowledge对象和package/index哈希边纳入必读闭包 | 结构、哈希、候选隔离、显式发布、部门检索和跨层关系闭包有测试；不提供ACL/加密/语义检索，候选核查语义仍须人工，项目/知识库之间无跨库事务 | `../skills/shared-state-collaboration/scripts/knowledge.py`、`references/department-knowledge.md`、`tests/test_knowledge.py` |
| SQLite 权威状态与事务化本地更新 | 标准库工具维护本地 SQLite 项目状态和稳定对象流程 | 仅本地边界；不提供跨主机事务、文件系统 ACL 或恶意进程隔离 | `../skills/shared-state-collaboration/references/state-tool.md`、`tests/test_team_state.py` |
| 中断恢复、意图/绑定、通知待办与 ACK | 协议规定先对账、按绑定恢复；工具保存本地状态所覆盖的生命周期字段 | 外部宿主的启动、消息、停止和真实回执仍需宿主能力及人工按协议操作；不宣称 exactly-once | `../skills/shared-state-collaboration/references/protocol.md`、`references/codex-adapter.md` |
| 独立审查与证据验收 | 审查记录校验 `expected`、方法、观察、结论及受审版本；验收工具检查结构和状态条件 | 结构/版本校验有回归测试；检查器不能证明语义判断正确，独立性取决于真实独立实例 | `../skills/shared-state-collaboration/scripts/team_state.py`、`tests/test_acceptance.py` |
| 记忆/部门能力包版本与勘误 | 随附版本化资料和勘误快照，提供采用与核查协议 | 不是联网更新服务；不会自动发现未同步的新勘误或后台周期运行 | `../skills/shared-state-collaboration/departments/`、`references/package-lifecycle.md` |
| 多轮优化保留基线并凭证据选择 | 独立候选、评分标准、选择记录模板及只读结构检查 | 可检查候选记录的结构和条件；不替代外部质量评审，也不自动晋升候选 | `../skills/shared-state-collaboration/references/iterative-improvement.md`、`scripts/iteration_check.py` |
| 按需选择简单、自检或协作路径 | 严格 JSON 输入的确定性路由为 `direct`、`structured_self_check` 或 `collaborative`，且 Skill 入口要求实际调用脚本 | 路由代码和反例有测试；路由本身不是质量预测器，也不能证明协作更优 | `../skills/shared-state-collaboration/references/routing.md`、`scripts/routing.py`、`tests/test_routing_contract.py` |
| 研究依据、故障测试与可复核效果实验 | 研究来源卡、行为测试、公开冻结任务/结果/报告及重放脚本 | 历史实验是小样本 pilot，不是新宿主重复实验或普遍优势证明 | `../skills/shared-state-collaboration/references/sources/`、`../benchmarks/REPORT.md`、`../benchmarks/REPAIR.md` |

## 设计亮点如何准确介绍

1. **最低充分协作路由**：把直接完成、结构化自检与真实协作分开；价值是避免规则强制“所有任务多代理化”，不是已证明节约了多少时间或 token。
2. **版本化证据与真实消费驱动的影响分析**：记录生产消费、审查消费和具体对象版本，减少把普通步骤依赖误当成跨任务版本依赖的风险；前提是实际消费关系被正确登记。
3. **部门能力包与执行实例分离**：稳定保存可复用的工作方法，运行时团队按需要形成；Skill 提供指引，不是代理平台或岗位 API。
4. **本地事务状态、稳定产物和可恢复协议**：在单机工具能力范围内加强可追溯性和故障边界；不代表分布式数据库或宿主操作的原子性。
5. **审查与迭代留下可核查依据**：要求独立预期、检查方法、观察和基线比较；字段齐全只是证据形态，不保证判断正确。

这些是本项目的**工程设计组合和实现特点**。原始创新说明也明确承认其中许多构件已有先例；在完成当前领域系统性新颖性研究前，不称“全球首创”。

## 评测结论与未验证事项

- 历史试验覆盖三个固定闭集任务，每组重复两次；报告记载单智能体两轮为 100%，协作两轮平均 96.67%，且协作耗时更长。任务集、预算和盲法限制见[实验报告](../benchmarks/REPORT.md)。
- 路由、状态、验收、发布和历史冻结重放测试验证的是软件契约/历史材料完整性，不是新模型运行的质量、时延、成本实验。
- 尚未通过新的真实宿主 A/B 试验验证简单任务、并行任务、长任务、恢复场景的适用边界；主代理/执行者/审查者总 token 与成本口径也未充分对齐。
- 因此当前可说“已修复发现的路由执行链与独立审查证据缺口，并提供可复核工具和资料”；不能说“普遍优于单智能体”“更快”“更省”或“必然提高质量”。

## 复核入口

- 完整原始材料与 SHA-256：[原始设计档案](original-design/README.md)、[清单](original-design/SOURCE-MANIFEST.sha256)。
- 当前可调用入口：[Skill](../skills/shared-state-collaboration/SKILL.md)。
- 产品与使用介绍：[产品介绍](产品介绍.md)、[仓库首页](../README.md)。
- 历史效果边界：[报告](../benchmarks/REPORT.md)、[修复记录](../benchmarks/REPAIR.md)。
