# 从用户要求到整体验收

用演练熟悉流程。在 Skill 根目录运行 `python -X utf8 -B scripts/long_task_demo.py`。临时项目从两份口径不同的统计结果生成摘要，重新打开数据库并接手，验证完整交付，撤回表格的唯一检查记录，再确认旧摘要无法交付。演练不启动其他实例。实现可在 [long_task_demo.py](../scripts/long_task_demo.py) 中直接查看。

## 先冻结全局要求

把[清单模板](../assets/delivery-plan.json)中的例子换成用户的真实要求。每条至少写清归属任务 task、生产产物的稳定 ID output、与合同逐字相同的验收条件 condition，以及唯一的要求 id。同一产物可对应多项要求。integration 是独立的整合产物和跨任务验收条件。每个任务仍需完整通过自身合同的全部条件。

按[状态工具](state-tool.md)准备并发布 `kind=core`、`id=delivery-plan` 的文件。硬要求变化时，发布同 ID 的新版本，并同步变更相关合同和约束。未登记的要求不能由程序自动发现。只有协调者根据用户授权维护清单。

## 执行与交接

1. 让原始材料和约束形成有版本的项目对象，按真实依赖写入合同。可确定使用的依据须为 `scope=project` 的 fact 或 decision。其他项目的材料先独立核实并形成本项目的稳定引用。带 conditions 或非默认 authority 的依据还须在准备时填写 `qualification`，说明来源与适用条件已如何核实。文字说明的正确性由责任人核查。假设可留档和作为研究对象，不能直接当确定依据。
2. 单人持久任务在 contract、run 后提交 `{"action":"start_local","run":"Data/A1","operation":"data-1","granted_tools":[]}`，仅可用于生产轮次。协调者即执行人，许可直接供 submit 使用。不要伪造宿主回执。需要接手时先核实原实例停止，使用 reconcile 记录未完操作，再 recover。
3. 协作任务按宿主实际接口执行 dispatch、bind、activate 和 start_ack。需要独立核查的生产合同声明 `independent_review:true`。授权和独立性来自真实宿主。审查合同中 purpose=review 绑定稳定目标，允许历史受审版本留档。
4. 提交产物时登记所有实际输入。采用正式选择时，登记选择决定和所选产物两个版本。新候选用独立 ID。取得新的硬要求时，旧合同仍生效的所有轮次、正式基线和消费者都要重新判断。若父合同继承条款或父级改变，沿层级重建受影响的合同。
5. 如果失效的只是检查依据，先核对正文能否复用。新轮次可以复用同一份内容文件，重新登记版本和验收。不要用旧 ACK 或未经复查的摘要放行。

### 引用已发布的核心知识卡

作为正式依据时，先用 knowledge.py validate 核实本地发布包，按[包与勘误规则](package-lifecycle.md)锁定对应部门版本和实际勘误入口。缺少入口时仍可检索通用卡，但不能声称已核查勘误。

索引用 kind=package、scope=skill-release，卡片用 kind=knowledge、scope=shared。保留发布文件原始字节。卡片 dependencies 指向索引版本，authority 为部门标识加 @ 和包版本，conditions 与卡片 applies_to 一致。填写 qualification 说明实际适用性，合同的 packages 和 must_read 分别绑定包与卡片。项目私有卡按项目来源独立核查。共享知识不是其他项目的通用事实。

## 证据如何登记

普通自检先在实际版本上运行检查，再将原始输出作为 `kind=evidence` 对象保存。以下是 prepare 所需 metadata 示例。targets 记录被检查的确切版本，不要把待验收产物加入该证据的生产 dependencies。

~~~json
{
  "kind": "evidence",
  "verification": {
    "condition": "两种分母分别计算",
    "targets": ["table@1"],
    "method": "按原始分子分别除以完成随访人数和登记人数",
    "observed": "合成样本中甲为 80% 和 48%，乙为 70% 和 63%",
    "passed": true
  }
}
~~~

用 publish 登记证据，再由 accept 的 checks 引用其版本。每项条件必须覆盖本次验收的所有对象。作为依据登记的证据共同支撑该次验收。替换或撤回任一必要依据都会触发重验。不要把备选参考资料当成必要证明。工具不自动推断多份材料能否相互替代。

独立审查先让核查者仅看任务、原始资料与验收标准。绑定审查操作后、activate 前提交预期，示例如下。

~~~json
{
  "action": "expect",
  "operation": "review-1",
  "instance": "reviewer-1",
  "expectations": {"两种分母分别计算": "两组的差值应分别为 +10 和 -15 个百分点"}
}
~~~

随后打开对应产物，按[审查报告结构](state-tool.md)提交 findings。每条 expected 必须与启动前登记的文字一致，另外记录实际 method、observed、targets 和 passed。审查工作本身也须有普通检查记录。对审查报告的验收仅证明完成了审查。核查失败仍须明确记录。工具能校验登记先后及内容，无法证明审查人此前从未接触答案。

## 对比方案与跨任务验收

- 研发任务先冻结真实端到端输入。分页按时间降序且同一时间按 ID 升序时，令 A、C、B 同时出现，D 的时间较早，页大小为 2。翻完应为 A B C D。新版改为 ID 降序后应为 C B A D。用原始返回次序核查导出文件，同时回归旧客户端与跨版本游标拒绝行为。只在每页内部重排无法保证结果正确。
- 研究写作先固定主张的分母和范围。甲乙各登记 100 人，分别随访 60 和 90 人，确认达标 48 和 63 人。甲在随访样本高 10 个百分点，按全部登记人数计算已确认占比则低 15 个百分点。失访者结局未知。标题、表格、摘要与建议都不能据此断定全部人群的真实排序。
- 对有实质分歧的方案，先写能区分两种解释的输入、反例或证据义务。按[迭代专项](iterative-improvement.md)比较完整候选，硬条件优先。没有新证据时转入补证或停止追加改写。

整合产物必须直接登记当前 `delivery-plan@版本` 和所有要求对应的实际产物版本作为生产依赖。对合并后的代码、文本或清单本身运行跨模块或跨章节检查，验收时指定 `integrate:true`。项目级检查在 Skill 根目录运行。

~~~powershell
python -X utf8 -B scripts/team_state.py delivery --project $project
~~~

返回码 0 表示当前快照中的登记条件通过，1 表示交付阻塞，2 表示命令或状态错误。先看 issues，再查 coverage、integration 中的版本、证据和限制。出现未完操作时先对账。发布前核对代次、文件哈希、未决通知、当前授权与语义。检查本身不对外发布。

向用户先说明能否交付、影响范围和仍缺少什么，再附产物与证据。不要让读者从内部任务列表推断结论。
