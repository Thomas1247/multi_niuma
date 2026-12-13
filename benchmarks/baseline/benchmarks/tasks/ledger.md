# 任务 L：事务账本

编写纯 Python 标准库文件 ledger.py，导出 apply_batch(balances, transfers)。

- balances 是 dict[str, str]，余额为十进制字符串；transfers 是 dict 的 list，每项含 id、from、to、amount，全部为字符串。
- 所有账户必须是非空字符串。金额字符串必须是有限非负十进制数，可恰好用分表示（允许 1、1.0、1.000，禁止有非零第三位小数）；不能经过 float。允许字符串首尾空白，但禁止指数记法、NaN、Infinity、前导正号。余额可为零；转账必须严格为正。
- 按输入顺序转账；每步源余额足够才通过；转账前两端必须已存在。同账户转账允许，但仍须足够余额，且不改变余额。
- 每项 id 必须为非空字符串。完全相同的 id/from/to/标准化金额 重放只算一次（1.0 与 1.00 相同）；同 id 不同内容须失败。重复的 id 也要满足字段类型与金额规范后才去重。
- 任一非法输入、缺字段、未知账户或余额不足，抛 ValueError；任何成功或失败都不能修改调用者传入的 dict、list 或转账对象。多余字段忽略。balances 或 transfers 外形错误同样抛 ValueError。
- 成功返回新 dict[str,str]，每个余额固定两位小数；不丢账户。实现必须支持超过 Decimal 默认精度的大整数和精确到分的余额。
