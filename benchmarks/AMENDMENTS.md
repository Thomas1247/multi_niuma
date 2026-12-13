# 冻结修订

2026-12-08，首个单智能体运行进行中、任何机器评分或答案语义检查之前，独立发布审查以临时非法输入发现：极深JSON触发RecursionError而非ValueError，评分器意外退出。

已先用10000层JSON复现两项错误，再只在证据/图JSON读取处加入RecursionError捕获，保留19项自测且全部通过。任务、oracle、分值、条件及模型提示未更改。四次交付全部使用同一修复版评分器。修复没有根据被测结果调整标准。

原清单保留为 frozen-manifest-v1.json；当前 frozen-manifest.json 是 v2，仅 score.py、test_score.py 两个hash变化。这是执行基础设施修订，非严格意义上完全无变更的预注册实验。正式报告须披露。
