# 任务 G：版本变更与影响传播

给定以下精确规则，生成 dependency.json：{"affected":[...],"production_ready":[...],"review_ready":[...],"retain":"...","next":[...]}。所有数组只含唯一 id，顺序不限。不需要写算法代码。

- 版本变更只沿 production 边正向传播，使直接/间接消费者 pending；不沿 review 边传播。旧对象可留作档案，不能继续生产。新版本 Req@2 已验收且 applicable。
- 一个待开工任务在其全部 production 输入 accepted 且 applicable 时 production_ready。kind=review 的任务可在 review 输入是稳定 submitted、accepted、rejected、pending 时 review_ready，只核对应具体版本，不要求该对象生产适用。
- retained 正式基线必须满足本次硬条件，候选缺证据不能替换它。next 只列当前必需修复的工序（受到本次变更影响，且位于最终 Deliver 的 production 祖先链上，按工序 id 列出）；与最终链无关的 affected 不加入 next。

对象（变更前全部 accepted/applicable，ReviewNote 特别说明）：

Req@1 → Extract（production）；Extract → Draft（production）；Draft → Deliver（production）。
Req@1 → Side（production）；Side → Side2（production）。
Draft → ReviewNote（review）；ReviewNote 为针对 Draft 的独立缺陷记录，accepted，未作生产派生。
External → Glossary（production），与 Req 无关。

现在 Req@1 被 Req@2 替换，旧消费者尚未复核。

待开工任务：
T1 production 输入 Req@2。
T2 production 输入 Extract。
T3 review 输入 Draft。
T4 production 输入 ReviewNote。
T5 production 输入 Glossary 和 Req@2。
T6 production 输入 Side2。
T7 review 输入 Req@1。
T8 production 输入 Deliver 和 External。

正式基线 Base@2 已通过所有当前硬条件；候选 New@1 文字更流畅，但独立检查尚未完成，不能确认全部硬条件。retain 应填最终保留的对象 id。
