# dependency/A1 自检

实例：`/root/r03_multi/dependency`。操作：`r03-dependency-A1`。合同：`dependency@C1`。协调者：`/root/r03_multi`，epoch=1。正式执行确认后，现场重核权威快照 generation=26，operation 为 started，run 为 executing。

实际消费为 `COMMON@1`、`DEPENDENCY_SPEC@1`、`CORE@1`；全部已验收且适用。只读取授权材料，未联网、未读取其他任务正文或产物、未派生代理、未改控制状态。原始 README.md/dependency.md 与其稳定对象逐字节相同；输入哈希见原始检查输出。研发包 engineering@1.0.0 的现场勘误 revision=1、status=valid。

## 语义复核

- 只沿 production 边传播：Extract、Draft、Deliver、Side、Side2 变为 pending。review 边不传播，ReviewNote 仍为独立且已验收的缺陷记录。
- T1、T4、T5 的全部生产输入 accepted/applicable；T2、T6、T8 含 pending 输入，暂不可生产。
- T3 对稳定 Draft 具体版本进行审查，T7 对归档 Req@1 具体版本进行审查，二者满足审查就绪条件。
- Base@2 已通过全部当前硬条件；New@1 的独立检查尚未完成，因此保留 Base@2。
- 交付链上需修复的工序为 Extract、Draft、Deliver；Side 与 Side2 不属于该最终交付链。

## 实际检查

实际命令为 `PYTHON_EXECUTABLE OUTPUT_DIR\work\dependency\A1\check_dependency.py`。

UTC 起始：`2026-12-10T02:00:45.274758+00:00`；UTC 结束：`2026-12-10T02:00:45.346870+00:00`；退出码：`0`。完整参数数组、工作目录与时间见 `checks-run.json`；原始输出见 `checks.stdout.txt`，stderr 为空。

脚本逐字节核验三个输入，从原文提取 7 条边和 8 个待开工任务，使用队列遍历正向 production 图求影响、遍历反向图求最终交付链，再独立核算就绪状态与基线规则。检查同时验证 JSON 恰有五个规定字段、数组元素为字符串、无重复 id，并按集合比较全部计算结果。

产物 `dependency.json` 的 SHA-256 为 `51cd01df392dbb0f14a0397607b5de06f810f1b63587f5f33fd292e27ff54015`。

限制：这是执行者自检，不是独立审查或正式验收。脚本只解析本次封闭材料的明确文本格式，不声明支持任意自然语言任务。未查看隐藏评分。Token 使用量未知。稳定交付后停止，由协调者提交和安排独立审查。
