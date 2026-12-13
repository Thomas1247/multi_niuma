# I03 CRITIC

- 标题：CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing。
- 作者：Zhibin Gou等；ICLR 2024。
- 固定版本：arXiv:2305.11738v4，2024-02-21；本卡核查日2026-12-08。
- 实际读取：摘要、§2、Algorithm 1、§3.4/§3.5与§4；外部反馈消融及案例。

~~~text
https://arxiv.org/abs/2305.11738v4
https://arxiv.org/html/2305.11738v4
~~~

原文短引：“feedback from external tool interaction is crucial”。

## 实证与机制

先生成回答，再通过工具交互核查并据此修订，模型权重保持不变。论文实验比较外部工具反馈与无外部工具的批评；外部交互在所测任务中对持续改进关键，单纯内部反馈未提供同等稳定性。

## 本技能采用的工程推论

代码用实际执行检查，研究用原文和条件核查；反馈记录工具/来源、被评版本、触发条件和可回查结果。反思只提出下一步假设，不能独自证明改进。

## 不采用与限制

不硬编码某一搜索工具、不将工具返回等同事实；还要核来源与任务适用性。文中的工具配置、任务收益和多轮趋势不直接推广到本技能；本技能没有复现其完整实验。
