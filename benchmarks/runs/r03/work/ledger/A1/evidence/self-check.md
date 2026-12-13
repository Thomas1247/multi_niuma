# ledger/A1 自检证据

本文件为执行者自检，不是独立审查或正式验收。
冻结时间 UTC：2026-12-10T01:56:04.794109+00:00

## 绑定和实际消费

- 操作：r03-ledger-A1；合同：ledger@C1；轮次：ledger/A1。
- 实例：/root/r03_multi/ledger；协调者：/root/r03_multi；epoch：1。
- START 后核快照 generation=18；正式执行前核 generation=20，操作 started、轮次 executing；冻结前核 generation=25，绑定与输入未变。
- 已读 COMMON@1、LEDGER_SPEC@1、CORE@1；均 accepted/applicable。
- COMMON@1 SHA-256：0bd67f65aaf6d09e3a6f23a5b7a01c8a18891bfed6fd19e54d7089379590d983。
- LEDGER_SPEC@1 SHA-256：3eeda730dd1cbefc65638dd4833bf57d1706a6b45e76185c8e50a367f152a1de。
- CORE@1 SHA-256：6d2e172c5ce3810bdc59bb329f28bf852989e5c30fa52e1c3c0f7857ea8fd78f。
- engineering@1.0.0 勘误 revision=1、status=valid、issues=[] 已实际读取。
- 未读取其他任务正文、其他运行、evaluation、项目首页或历史答案；未联网、未派生代理、未写控制状态。
- 唯一产物 ledger.py，SHA-256：b39b7ea1bd25013d9150f6b217f29c895ee45b2195ee572bb359844e27ed4376。

## 实现与要求对应

| 要求 | 实现与实际检查 |
| --- | --- |
| dict/list 外形、字段类型、非空账户和 ID | 显式验证外形及四个必需字段；测试非法外形、缺字段、非法账户与 ID |
| 有限非负十进制、精确到分、无 float | 纯十进制词法检查后转换为整数分；拒绝指数、NaN/Infinity、正号、负号、非零第三位；测试余额和转账两处的非法金额 |
| 顺序交易、未知账户、资金不足、同账户 | 每个新 ID 在本地副本上按顺序核余额；同账户也先核资金；测试后续资金流、反序失败与中途失败 |
| 规范化重放和冲突 | 规范化为整数分后保存 id→(from,to,amount)；先验证所有字段与金额再去重；测试耗尽源账户后的重放和冲突 |
| 输入不变及额外字段 | 仅操作新字典；读取必需字段、忽略额外字段；成功与失败均以深拷贝对照检查 |
| 固定两位、不丢账户、大整数 | 任意精度整数分；分块十进制解析和输出不依赖 Decimal 上下文或整串转换位数限制；测试 100 位、5001 位整数及跨位进位 |

金额词法接受 `.5`、`1.` 这类普通十进制写法；账户和 ID 以原字符串非空为准，保留空白和大小写，不擅自标准化标识。

## 实际结果和限制

基线在 ledger.py 不存在时真实失败，退出码 1、FileNotFoundError；该记录仅证明当时没有实现。完成后语法快检退出码 0；16 个 unittest 方法全部通过，其中包括固定随机种子下 100 组、每组最多 50 项并插入重放的顺序回归。运行环境为 3.12.4 | packaged by Anaconda, Inc. | (main, Jun 18 2024, 15:03:56) [MSC v.1929 64 bit (AMD64)]。

这是有限输入集合的实际自检，不能替代独立审查或穷尽证明。未运行隐藏评分、未测试恶意 dict/str 子类覆写方法、并发调用者修改输入或资源耗尽；无网络和外部依赖。Token 使用量未知。

## 原始记录

以下内嵌各检查源文件、运行元数据和原始输出；每项哈希针对隔离目录内原始文件字节。检查运行器的真实 command_argv、UTC 起止时间和退出码见运行 JSON。

### checks/check_ledger.py

SHA-256：881e8240606af72d168e4e8a858641ea951b58fd4f7133fc5e39923a21870d61

```python
import copy
from decimal import localcontext
import importlib.util
from pathlib import Path
import random
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("ledger_under_test", ROOT / "ledger.py")
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)
apply_batch = ledger.apply_batch


def transfer(identifier="t1", source="a", destination="b", amount="1", **extra):
    return {"id": identifier, "from": source, "to": destination, "amount": amount, **extra}


class LedgerChecks(unittest.TestCase):
    def unchanged_error(self, balances, transfers):
        before_balances = copy.deepcopy(balances)
        before_transfers = copy.deepcopy(transfers)
        with self.assertRaises(ValueError):
            apply_batch(balances, transfers)
        self.assertEqual(balances, before_balances)
        self.assertEqual(transfers, before_transfers)

    def test_empty_and_all_accounts_retained(self):
        self.assertEqual(apply_batch({}, []), {})
        balances = {"a": "1", "b": "0.000", "unmoved": "007.8"}
        result = apply_batch(balances, [])
        self.assertEqual(result, {"a": "1.00", "b": "0.00", "unmoved": "7.80"})
        self.assertIsNot(result, balances)

    def test_decimal_spellings_and_whitespace(self):
        cases = {
            "1": "1.00", "1.0": "1.00", "1.000": "1.00",
            "0001.02000": "1.02", "0.0100": "0.01",
            "  12.3 \t": "12.30", "\n0.00\r": "0.00",
            ".5": "0.50", "1.": "1.00", "0": "0.00",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(apply_batch({"a": raw}, []), {"a": expected})

    def test_invalid_amounts_in_both_positions(self):
        invalid = [
            "", " ", ".", "1e0", "1E2", "NaN", "sNaN",
            "Infinity", "inf", "+1", " +1.00 ", "-1", "-0",
            "1.001", "0.0001", "1_000", "1,000", "0x10",
            "1.2.3", "1 0", "1\n.00", None, 1, 1.0, True, [], {},
        ]
        for raw in invalid:
            with self.subTest(raw=raw, position="balance"):
                self.unchanged_error({"a": raw}, [])
            with self.subTest(raw=raw, position="transfer"):
                self.unchanged_error({"a": "100", "b": "0"}, [transfer(amount=raw)])

    def test_transfer_must_be_strictly_positive(self):
        for raw in ["0", "0.0", "0.00000", "000.000", " .00 "]:
            with self.subTest(raw=raw):
                self.unchanged_error({"a": "5", "b": "0"}, [transfer(amount=raw)])

    def test_invalid_outer_shapes(self):
        for balances in [None, [], (), "a", 1, False, set()]:
            with self.subTest(balances=repr(balances)):
                self.unchanged_error(balances, [])
        for transfers in [None, {}, (), "", 1, False, set()]:
            with self.subTest(transfers=repr(transfers)):
                self.unchanged_error({}, transfers)
        with self.assertRaises(ValueError):
            apply_batch({}, iter([]))
        for item in [None, [], (), "", 1, False]:
            with self.subTest(item=repr(item)):
                self.unchanged_error({"a": "1", "b": "0"}, [item])

    def test_missing_and_invalid_fields(self):
        for field in ["id", "from", "to", "amount"]:
            item = transfer()
            del item[field]
            with self.subTest(missing=field):
                self.unchanged_error({"a": "1", "b": "0"}, [item])
        for field in ["id", "from", "to"]:
            for raw in ["", None, 1, True, [], {}]:
                item = transfer()
                item[field] = raw
                with self.subTest(field=field, raw=raw):
                    self.unchanged_error({"a": "1", "b": "0"}, [item])
        for key in ["", None, 1, False, ()]:
            with self.subTest(account=key):
                self.unchanged_error({key: "1"}, [])

    def test_nonempty_names_and_extra_fields(self):
        balances = {" ": "2", "b": "0"}
        transactions = [transfer(identifier=" ", source=" ", amount=".5", ignored={"x": [1]})]
        before = copy.deepcopy((balances, transactions))
        self.assertEqual(apply_batch(balances, transactions), {" ": "1.50", "b": "0.50"})
        self.assertEqual((balances, transactions), before)

    def test_ordered_funding_and_late_failure(self):
        balances = {"a": "1", "b": "0", "c": "0"}
        transactions = [transfer(), transfer("t2", "b", "c", "1")]
        before = copy.deepcopy((balances, transactions))
        self.assertEqual(apply_batch(balances, transactions), {"a": "0.00", "b": "0.00", "c": "1.00"})
        self.assertEqual((balances, transactions), before)
        self.unchanged_error(balances, list(reversed(transactions)))
        self.unchanged_error(balances, transactions + [transfer("t3", "a", "b", ".01")])

    def test_unknown_accounts(self):
        for source, destination in [("missing", "b"), ("a", "missing"), ("missing", "missing")]:
            with self.subTest(source=source, destination=destination):
                self.unchanged_error({"a": "1", "b": "0"}, [transfer(source=source, destination=destination)])

    def test_self_transfers_require_funds(self):
        balances = {"a": "1.02"}
        self.assertEqual(apply_batch(balances, [transfer(destination="a", amount="1.02")]), balances)
        self.unchanged_error(balances, [transfer(destination="a", amount="1.03")])
        self.unchanged_error({"a": "0"}, [transfer(destination="a", amount=".01")])

    def test_normalized_replay_once_without_rechecking_spent_funds(self):
        balances = {"a": "1", "b": "0"}
        transactions = [transfer(amount="1.0"), transfer(amount="01.000", ignored="anything")]
        self.assertEqual(apply_batch(balances, transactions), {"a": "0.00", "b": "1.00"})
        item = transfer(amount=".25")
        self.assertEqual(apply_batch(balances, [item, item]), {"a": "0.75", "b": "0.25"})

    def test_conflicting_replay(self):
        balances = {"a": "5", "b": "5", "c": "5"}
        conflicts = [transfer(source="b"), transfer(destination="c"), transfer(amount="1.01")]
        for item in conflicts:
            with self.subTest(item=item):
                self.unchanged_error(balances, [transfer(), item])

    def test_replay_fields_validated_before_deduplication(self):
        balances = {"a": "5", "b": "0"}
        for field, bad_values in {
            "amount": ["1e0", "+1", "1.001", "0", 1, None],
            "from": [None, 1, ""],
            "to": [None, 1, ""],
        }.items():
            for raw in bad_values:
                duplicate = transfer()
                duplicate[field] = raw
                with self.subTest(field=field, raw=raw):
                    self.unchanged_error(balances, [transfer(), duplicate])
        duplicate = transfer()
        del duplicate["amount"]
        self.unchanged_error(balances, [transfer(), duplicate])

    def test_huge_integers_exact_cents_and_context_independence(self):
        digits = "9" * 100
        balances = {"a": digits + ".99", "b": "0.01", "c": "0"}
        with localcontext() as context:
            context.prec = 1
            result = apply_batch(balances, [transfer(amount=".01"), transfer("t2", "b", "c", ".02")])
        self.assertEqual(result, {"a": digits + ".98", "b": "0.00", "c": "0.02"})
        self.assertEqual(apply_batch({"a": digits + ".99", "b": ".01"}, [transfer("t", "b", "a", ".01")]),
                         {"a": "1" + "0" * 100 + ".00", "b": "0.00"})

    def test_more_than_interpreter_decimal_conversion_limit(self):
        zeros = "0" * 5000
        balances = {"a": "1" + zeros + ".01", "b": "0"}
        self.assertEqual(apply_batch(balances, [transfer(amount=".01")]),
                         {"a": "1" + zeros + ".00", "b": "0.01"})
        self.assertEqual(apply_batch({"a": "9" * 5001 + ".99", "b": ".01"},
                                     [transfer("t", "b", "a", ".01")]),
                         {"a": "1" + "0" * 5001 + ".00", "b": "0.00"})

    def test_seeded_conservation_and_replay_sequences(self):
        rng = random.Random(20261210)
        names = ["a", "b", "c", "d"]
        for batch in range(100):
            initial = {name: rng.randrange(0, 100000) for name in names}
            reference = initial.copy()
            transactions = []
            for index in range(50):
                source = rng.choice(names)
                destination = rng.choice(names)
                if reference[source] == 0:
                    continue
                amount = rng.randrange(1, reference[source] + 1)
                text = f"{amount // 100}.{amount % 100:02d}"
                item = transfer(f"{batch}-{index}", source, destination, text)
                transactions.append(item)
                if source != destination:
                    reference[source] -= amount
                    reference[destination] += amount
                if rng.randrange(3) == 0:
                    transactions.append({**item, "amount": " " + text + "000 "})
            balances = {name: f"{value // 100}.{value % 100:02d}" for name, value in initial.items()}
            expected = {name: f"{value // 100}.{value % 100:02d}" for name, value in reference.items()}
            before = copy.deepcopy((balances, transactions))
            with self.subTest(batch=batch):
                self.assertEqual(apply_batch(balances, transactions), expected)
                self.assertEqual(sum(reference.values()), sum(initial.values()))
                self.assertEqual((balances, transactions), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)

```

### checks/run_checks.py

SHA-256：2ef922c53cb8fe1588bd10038131949b6288d40e25f1c9e3c9d676eeeb68b730

```python
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["baseline", "final"], required=True)
    phase = parser.parse_args().phase
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    commands = []
    if phase == "final":
        commands.append(("syntax", [
            sys.executable, "-B", "-c",
            "from pathlib import Path; import sys; p=Path(sys.argv[1]); compile(p.read_text(encoding='utf-8'), str(p), 'exec'); print('ledger.py syntax: PASS')",
            str(ROOT / "ledger.py"),
        ]))
    commands.append(("behavior", [sys.executable, "-B", str(ROOT / "checks" / "check_ledger.py")]))
    records = []
    child_env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    for name, command in commands:
        started = datetime.now(timezone.utc).isoformat()
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=child_env)
        finished = datetime.now(timezone.utc).isoformat()
        output = evidence / f"{phase}-{name}-output.txt"
        output.write_bytes(completed.stdout)
        records.append({
            "name": name, "command_argv": command,
            "started_utc": started, "finished_utc": finished,
            "exit_code": completed.returncode, "output": output.relative_to(ROOT).as_posix(),
        })
        sys.stdout.buffer.write(completed.stdout)
        sys.stdout.flush()
        if completed.returncode:
            break
    (evidence / f"{phase}-run.json").write_text(json.dumps({
        "phase": phase, "python": sys.version, "checks": records,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return records[-1]["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())

```

### evidence/baseline-run.json

SHA-256：7bc23d2d3a53668153fe1a5f153b115f8515a10375746164397fea0501cf9c8c

```json
{
  "phase": "baseline",
  "python": "3.12.4 | packaged by Anaconda, Inc. | (main, Jun 18 2024, 15:03:56) [MSC v.1929 64 bit (AMD64)]",
  "checks": [
    {
      "name": "behavior",
      "command_argv": [
        "PYTHON_EXECUTABLE",
        "-B",
        "OUTPUT_DIR\\work\\ledger\\A1\\checks\\check_ledger.py"
      ],
      "started_utc": "2026-12-10T01:54:02.875655+00:00",
      "finished_utc": "2026-12-10T01:54:02.957102+00:00",
      "exit_code": 1,
      "output": "evidence/baseline-behavior-output.txt"
    }
  ]
}

```

### evidence/baseline-behavior-output.txt

SHA-256：e64994dd542c3606028b488b2ae92c8b3ba381941e4f4c8465fbeb888251fe64

```text
Traceback (most recent call last):
  File "OUTPUT_DIR\work\ledger\A1\checks\check_ledger.py", line 14, in <module>
    spec.loader.exec_module(ledger)
  File "<frozen importlib._bootstrap_external>", line 991, in exec_module
  File "<frozen importlib._bootstrap_external>", line 1128, in get_code
  File "<frozen importlib._bootstrap_external>", line 1186, in get_data
FileNotFoundError: [Errno 2] No such file or directory: 'OUTPUT_DIR\\work\\ledger\\A1\\ledger.py'

```

### evidence/final-run.json

SHA-256：7d2d002991084532add90c58c7a7bc7bbcaaddc315eeb36166951f5ca7613971

```json
{
  "phase": "final",
  "python": "3.12.4 | packaged by Anaconda, Inc. | (main, Jun 18 2024, 15:03:56) [MSC v.1929 64 bit (AMD64)]",
  "checks": [
    {
      "name": "syntax",
      "command_argv": [
        "PYTHON_EXECUTABLE",
        "-B",
        "-c",
        "from pathlib import Path; import sys; p=Path(sys.argv[1]); compile(p.read_text(encoding='utf-8'), str(p), 'exec'); print('ledger.py syntax: PASS')",
        "OUTPUT_DIR\\work\\ledger\\A1\\ledger.py"
      ],
      "started_utc": "2026-12-10T01:54:34.444249+00:00",
      "finished_utc": "2026-12-10T01:54:34.500247+00:00",
      "exit_code": 0,
      "output": "evidence/final-syntax-output.txt"
    },
    {
      "name": "behavior",
      "command_argv": [
        "PYTHON_EXECUTABLE",
        "-B",
        "OUTPUT_DIR\\work\\ledger\\A1\\checks\\check_ledger.py"
      ],
      "started_utc": "2026-12-10T01:54:34.500247+00:00",
      "finished_utc": "2026-12-10T01:54:34.635622+00:00",
      "exit_code": 0,
      "output": "evidence/final-behavior-output.txt"
    }
  ]
}

```

### evidence/final-syntax-output.txt

SHA-256：bf942e73ed31b58cb3b3775cd3a30ba93fde9f1fd6a80432f19b76e385b36375

```text
ledger.py syntax: PASS

```

### evidence/final-behavior-output.txt

SHA-256：4e38bb644143e59267e3fc45407d1f0bbceb0cecea15a5c4b62da1df58ab46ea

```text
test_conflicting_replay (__main__.LedgerChecks.test_conflicting_replay) ... ok
test_decimal_spellings_and_whitespace (__main__.LedgerChecks.test_decimal_spellings_and_whitespace) ... ok
test_empty_and_all_accounts_retained (__main__.LedgerChecks.test_empty_and_all_accounts_retained) ... ok
test_huge_integers_exact_cents_and_context_independence (__main__.LedgerChecks.test_huge_integers_exact_cents_and_context_independence) ... ok
test_invalid_amounts_in_both_positions (__main__.LedgerChecks.test_invalid_amounts_in_both_positions) ... ok
test_invalid_outer_shapes (__main__.LedgerChecks.test_invalid_outer_shapes) ... ok
test_missing_and_invalid_fields (__main__.LedgerChecks.test_missing_and_invalid_fields) ... ok
test_more_than_interpreter_decimal_conversion_limit (__main__.LedgerChecks.test_more_than_interpreter_decimal_conversion_limit) ... ok
test_nonempty_names_and_extra_fields (__main__.LedgerChecks.test_nonempty_names_and_extra_fields) ... ok
test_normalized_replay_once_without_rechecking_spent_funds (__main__.LedgerChecks.test_normalized_replay_once_without_rechecking_spent_funds) ... ok
test_ordered_funding_and_late_failure (__main__.LedgerChecks.test_ordered_funding_and_late_failure) ... ok
test_replay_fields_validated_before_deduplication (__main__.LedgerChecks.test_replay_fields_validated_before_deduplication) ... ok
test_seeded_conservation_and_replay_sequences (__main__.LedgerChecks.test_seeded_conservation_and_replay_sequences) ... ok
test_self_transfers_require_funds (__main__.LedgerChecks.test_self_transfers_require_funds) ... ok
test_transfer_must_be_strictly_positive (__main__.LedgerChecks.test_transfer_must_be_strictly_positive) ... ok
test_unknown_accounts (__main__.LedgerChecks.test_unknown_accounts) ... ok

----------------------------------------------------------------------
Ran 16 tests in 0.049s

OK

```

