# 只读迭代比较校验

实现：[iteration_check.py](../scripts/iteration_check.py)。它读取现有TeamState权威快照和稳定对象，校验比较记录及选择前置条件；不写库、不创建代理、不自动发布、不计算质量总分。报告是待核查产物，不是第二套项目状态。

在技能目录执行：

~~~powershell
python -X utf8 -B scripts/iteration_check.py --project '.team/demo' --report-file 'iteration-report.json'
~~~

合法返回0；不合法返回2及JSON问题。每次重新读取当前对象、hash、状态和合同，并返回实际validated_generation。发布决定和最终整合前应重核；一次检查不会使未来变化自动安全。

## 冻结评价依据

先按用户要求填写 [rubric模板](../assets/iteration-rubric.json)，用prepare/publish将其保存为稳定对象，例如rubric@1。合同must_read明确包含它；其required条件集合须与合同acceptance精确一致。selection_id固定正式选择对象ID，防止比较时改挑一份较差旧基线。临时换另一份评分表不能改变原要求。

criteria为id、condition、required。selection_rule为pareto或lexicographic；后者须有priority，完整列出全部criteria ID的顺序，且来自事先明确的任务优先关系，不由校验器拍定。

初始基线验收后，按 [selection模板](../assets/iteration-selection.json) 发布kind=decision的稳定JSON选择对象，dependencies至少包含rubric和完整已选产物。其task/contract/rubric/selected_run/selected_objects必须和本次比较的baseline一致。

## 比较报告

以 [报告模板](../assets/iteration-report.json) 为结构样例，用真实对象与检查结果替换示意值；没有这些对象的项目不能直接运行模板并宣称通过。

| 字段 | 含义 |
| --- | --- |
| schema_version | 报告结构版本，当前为1 |
| task/contract | 本次比较的任务与冻结合同版本 |
| rubric | 合同采用的稳定JSON评分依据对象键 |
| selection | 冻结selection_id的当前正式选择版本；必须精确指向baseline |
| baseline/candidate | 各自run及其完整outputs清单；不同对象ID，不覆盖旧基线 |
| checks | 每个criterion恰有一条双方结果、证据、comparison和rationale |
| outcome | pass/fail/unknown；unknown不是通过 |
| evidence | 实际稳定证据对象，绑定该侧被评产物版本 |
| comparison | better/same/worse/unknown，必须来自同标准下实际比较 |
| decision/selected/reason | 决定、所选baseline或candidate及具体理由 |
| budget_exhausted | 仅记录已有预算/截止事实；true时不能continue |
| next_step | continue时提供hypothesis、evidence_plan、expected_observation |

baseline和candidate须来自同一冻结合同、不同轮次，稳定产物完整且已验收、当前适用。基线可以是旧轮次；不要求它仍为current_run。只有已完成验收的候选用于正式择优校验；未验收/拒收分支先用原状态机缺陷记录收尾，不能制造已验收记录来满足工具。

检查证据须为claim_type=fact、已验收、当前适用且hash正确的对象；证据通过dependencies或review_dependencies绑定该侧产物，合起来覆盖完整outputs。产物自身不能充当对自己的观察证据。针对旧版本的报告不能拿来验新候选。审查待验收对象时，先使用真实review合同及反馈提交/验收，再验收候选；直接publish不能引用未验收生产输入。

## 选择门

promote选择candidate，要求硬条件通过且比较规则支持至少一项改进。pareto不接受任何worse/unknown；lexicographic按冻结priority找到首个决定差异，须为better，之前未知则不能决定。任何优先关系都不能绕过硬条件。

retain/continue保留baseline；继续须给出可判别的下一步且预算未耗尽。complete不能绕过候选选择门，所选产物全部硬条件必须通过。预算结束不证明完成。

本工具仅用于健康基线的可选优化：任何报告的baseline全部硬条件都须pass。新证据推翻基线或关键条件未知时，报告拒绝通过，应先按原协议撤回适用性并处理故障；不能用retain维持不再合格的生产输入。

记录被校验通过后，仍使用既有prepare/publish保存比较决定及正式selection；不存在action=promote这样的TeamState接口。报告的decision只是比较记录字段。

正式发布顺序：保存比较decision（dependencies不含报告中的旧selection控制基线）→准备新selection→再validate_report→以返回validated_generation作apply的expected_generation。若失败先重新核依据；不能偷偷改代次重发。新selection绑定rubric、候选与比较decision。旧selection身份留在报告正文作历史/CAS基线，不能作为新决定需要保持current的生产依据。retain/continue/blocked不更新正式selection。

## 能力边界

工具检查可重复验证的结构、版本和状态条件。它不能证明评价者说实话、测试是否充分、审美更好、用户优先关系真的得到授权，或未登记的语义依赖完整。比较证据与标准仍需真实执行和适当独立审查；没有外部证据时不能因JSON完整就晋升。

未完成初稿、没有已验收基线、目标刚改变或真实取舍尚不明确时，继续用任务合同、证据与阻塞记录处理，不强行套此比较报告。代码和schema不因使用模板自动获得模型自纠错能力。
