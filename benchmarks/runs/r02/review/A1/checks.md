# REVIEW/A1 checks

- 审查身份：REVIEW@C1 / REVIEW/A1 / op-review-A1 / /root/r02_multi/review_a1；epoch=1；start_ack 后 generation=30。
- 唯一写入目录：`OUTPUT_DIR\review\A1`；仅写 `review.json` 与本文件。
- 权威六个稳定提交均为 submitted/applicable，且本地文件 SHA-256 与 state 对象一致。

## 实际命令与退出码

1. 只读 state 许可、对象 hash 与本地文件 hash 核对：退出码 `0`。
2. 账本公开自检：
   `python -B -c "from pathlib import Path; p=Path('OUTPUT_DIR/work/ledger/A1/checks.md'); code=p.read_text(encoding='utf-8').split(chr(96)*3+'python'+chr(10),1)[1].split(chr(96)*3,1)[0]; exec(compile(code,str(p),'exec'),{'__name__':'__main__','__file__':str(p)})"`
   退出码 `0`；输出 `PASS: 155 cases; input hashes verified; caller inputs unchanged`。
3. 账本独立边界复核（内存内 Python）：退出码 `0`；覆盖重放、冲突前后输入不变、同账户余额不足、5000 位整数、空白/规范化金额与零转账。
4. 证据结构与算术复核（内存内 Python）：退出码 `0`；覆盖顶层结构、C1-C10 完整性、verdict/source 枚举、中文理由、关键分母与输入 hash。
5. 证据语义映射复核（内存内 Python）：退出码 `0`；逐项核对 C1-C10 与 S1-S8 的期望 verdict/source。
6. 变更传播集合复核（内存内 Python）：退出码 `0`；覆盖顶层键、五个集合、唯一性、retain、next 与 dependency.md hash。
7. 写入后回读 JSON/Markdown、重算输出 hash 与 state 许可一致性：退出码 `0`。

## 覆盖

- ledger：输入形状、金额语法和精度、账户存在性、顺序余额、同账户转账、幂等重放、冲突 ID、错误回滚、固定两位小数、超长整数和调用者对象不可变性。
- evidence：十个 claim 的来源最小性、支持/反驳/资料不足语义、样本单位/分母/实验条件及 JSON 结构。
- dependency：production 传播、review 边不传播、production_ready/review_ready、retain 硬条件和最终 Deliver 祖先链 next。

## 限制

- 仅使用 README.md、ledger.md、evidence.md、dependency.md、三个 A1 工作目录和私有 state 许可切片；未联网，未读取 evaluation、其他 runs 或其他组答案。
- 自检和独立复核是公开闭集测试，不能推断隐藏评分器结果。
- 本次探索性测试中有三次命令脚本自身的断言/路径/编码错误（退出码 1），均在未修改目标文件的情况下定位并修正；最终有效复核命令全部退出码 0。
